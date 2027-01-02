# Functional Design — Domain Entities（`dbx-unit2-ldp`）

決定事項の出典: `aidlc-docs/construction/plans/dbx-unit2-ldp-functional-design-plan.md`（Q1〜Q7 すべて A）

## 1. カタログ・スキーマ・Volume（Q1: A, Q4: A）

| 種類 | 名前 | 用途 |
|---|---|---|
| カタログ | `fitbit` | dev / prod どちらのターゲットでも同じ。`databricks.yml` の `catalog` 変数の既定値にする |
| スキーマ | `fitbit.bronze` | Raw JSON の取り込み先（Streaming Table 9 個）と着地用 Volume |
| スキーマ | `fitbit.silver` | 正規化テーブル 12 個（日次 9 + 縦持ち明細 3） |
| スキーマ | `fitbit.gold` | Unit 3（dbt）の出力先。Unit 2 では作るだけ |
| Volume | `fitbit.bronze.raw_landing` | Unit 1 の書き込み先（`/Volumes/fitbit/bronze/raw_landing`）。MANAGED |

- 作成は `databricks/src/pipelines/setup_catalog.sql`（`CREATE ... IF NOT EXISTS` だけ）を初回に 1 回手で流す。DABs では管理しない（development モードのスキーマ名の付け替えで Unit 1 の固定パスとずれるため）
- `databricks.yml` の未使用の `schema` 変数（`health_data`）は消す

## 2. 入力: エンベロープ（Unit 1 の契約 A）

`/Volumes/fitbit/bronze/raw_landing/{domain}/ingested_dt=YYYY-MM-DD/chunk_{start}_{end}_{run_id}.json`。1 ファイル = 1 エンベロープ。

| キー | 型 | 意味 |
|---|---|---|
| `run_id` | STRING | Unit 1 の実行 ID |
| `domain` | STRING | 9 ドメインのどれか |
| `start_date` / `end_date` | DATE | このファイルが取得した期間（閉区間） |
| `ingested_at` | TIMESTAMP | Unit 1 が API から取得した時刻（UTC）。Silver の「最新」の基準 |
| `payload` | object または array | Fitbit API の応答そのまま（SpO2 の期間取得だけトップレベルが array） |

Fitbit へのリクエストに `Accept-Language` を付けていないので、単位はメートル法（距離 km、標高 m、体重 kg）になる。

## 3. Bronze: `fitbit.bronze.raw_<domain>`（Streaming Table × 9、Q2: A, Q3: A）

テーブル: `raw_activities`, `raw_body_weight`, `raw_heart_rate`, `raw_nutrition`, `raw_sleep`, `raw_spo2`, `raw_hrv`, `raw_breathing_rate`, `raw_skin_temperature`。
入力パスはそれぞれ `/Volumes/fitbit/bronze/raw_landing/<domain>/`。

| 列 | 型 | 出どころ |
|---|---|---|
| `run_id` | STRING | エンベロープ |
| `domain` | STRING | エンベロープ |
| `start_date` | DATE | エンベロープ |
| `end_date` | DATE | エンベロープ |
| `ingested_at` | TIMESTAMP | エンベロープ（Unit 1 の取得時刻） |
| `payload` | VARIANT | エンベロープ（原本のまま） |
| `ingested_dt` | DATE | パスの `ingested_dt=` から Auto Loader が付ける |
| `_rescued_data` | STRING | 型が合わない値・未知のキーの退避先（Antigravity の補足） |
| `source_file` | STRING | `_metadata.file_path` |
| `source_file_modified_at` | TIMESTAMP | `_metadata.file_modification_time` |
| `bronze_loaded_at` | TIMESTAMP | Bronze に入った時刻（`current_timestamp()`） |

Auto Loader の設定:

| オプション | 値 |
|---|---|
| `cloudFiles.format` | `json` |
| `multiLine` | `true`（1 ファイル = 1 オブジェクト） |
| `cloudFiles.schemaHints` | `run_id STRING, domain STRING, start_date DATE, end_date DATE, ingested_at TIMESTAMP, payload VARIANT` |
| `cloudFiles.schemaEvolutionMode` | `addNewColumns`（エンベロープに列が増えたとき） |
| `cloudFiles.inferColumnTypes` | `true` |
| `cloudFiles.partitionColumns` | `ingested_dt` |
| `rescuedDataColumn` | `_rescued_data` |
| `pathGlobFilter` | `chunk_*.json`（Unit 1 の書きかけの一時ファイル `.tmp_fitbit_*.json` を読まない。PR #3 で追加） |

## 4. Silver: `fitbit.silver.*`（マテリアライズドビュー × 12、Q6: A）

どの Silver テーブルにも来歴として `ingested_at`（採用したエンベロープの取得時刻）と `run_id` を持たせる。`silver_activities_daily` は 1 日の行が複数のエンベロープから来うる（部分 404）ので、その日に採用したエンベロープのうち `ingested_at` が最新のものの値を持つ（PR #4 の D2: A）。

Fitbit の時刻（体重の `date` + `time`、睡眠の `startTime` / `endTime`）はタイムゾーンを持たない現地時刻なので、`TIMESTAMP_NTZ` で持つ（PR #4 の D1: A。UTC と誤読されないようにする）。

### 4.1 日次 9 テーブル

| テーブル | キー | 主な列（型） | payload の取り出し元 |
|---|---|---|---|
| `silver_activities_daily` | `metric_date` | `steps` BIGINT, `calories_out` INT, `distance_km` DOUBLE, `floors` INT, `elevation_m` DOUBLE, `minutes_sedentary` / `minutes_lightly_active` / `minutes_fairly_active` / `minutes_very_active` INT | `activities-<resource>[].{dateTime, value}`（value は文字列なので型変換） |
| `silver_body_weight` | `log_id` | `metric_date` DATE, `measured_at` TIMESTAMP_NTZ, `weight_kg` DOUBLE, `bmi` DOUBLE, `fat_pct` DOUBLE（NULL 可）, `source` STRING | `weight[]` |
| `silver_heart_rate_daily` | `metric_date` | `resting_heart_rate` INT（NULL 可） | `activities-heart[].value.restingHeartRate` |
| `silver_nutrition_daily` | `metric_date` | `calories_in` INT, `carbs_g` / `fat_g` / `fiber_g` / `protein_g` DOUBLE, `sodium_mg` DOUBLE, `water_ml` DOUBLE, `food_log_count` INT | `summary`（日付はエンベロープの `start_date`。nutrition は 1 日 1 ファイル） |
| `silver_sleep_daily` | `metric_date` | `main_log_id` BIGINT, `sleep_type`（`stages` / `classic`）, `start_time` / `end_time` TIMESTAMP_NTZ, `minutes_asleep` / `minutes_awake` / `time_in_bed` INT, `efficiency` INT, `total_minutes_asleep` INT（昼寝を含む合計）, `sleep_log_count` INT | `sleep[]`（`dateOfSleep` が日付。主睡眠は `isMainSleep = true`） |
| `silver_spo2_daily` | `metric_date` | `spo2_avg` / `spo2_min` / `spo2_max` DOUBLE | トップレベル配列 `[].{dateTime, value.{avg, min, max}}` |
| `silver_hrv_daily` | `metric_date` | `daily_rmssd` / `deep_rmssd` DOUBLE | `hrv[].value.{dailyRmssd, deepRmssd}` |
| `silver_breathing_rate_daily` | `metric_date` | `breathing_rate` DOUBLE | `br[].value.breathingRate` |
| `silver_skin_temperature_daily` | `metric_date` | `nightly_relative_c` DOUBLE, `log_type` STRING | `tempSkin[].value.nightlyRelative`, `tempSkin[].logType` |

### 4.2 縦持ち明細 3 テーブル

| テーブル | キー | 主な列 | 取り出し元 |
|---|---|---|---|
| `silver_heart_rate_zones` | (`metric_date`, `zone_key`) | `zone_name`（原文）, `minutes` INT, `calories_out` DOUBLE, `min_bpm` / `max_bpm` INT | `activities-heart[].value.heartRateZones[]` |
| `silver_sleep_stages` | (`log_id`, `stage_key`) | `metric_date` DATE, `is_main_sleep` BOOLEAN, `sleep_type`, `minutes` INT, `stage_count` INT（classic は NULL のことがある） | `sleep[].levels.summary.<key>.{minutes, count}` |
| `silver_food_logs` | `log_id` | `metric_date`（`logDate`）, `meal_type_id` INT, `food_id` BIGINT, `food_name` / `brand` STRING, `amount` DOUBLE, `unit_name` STRING, `calories` INT, `carbs_g` / `fat_g` / `fiber_g` / `protein_g` / `sodium_mg` DOUBLE | `foods[].loggedFood`, `foods[].nutritionalValues` |

## 5. 下流（Unit 3 / Gold）とのキー契約

### `zone_key`（`heartRateZones[].name` から）

| Fitbit の `name` | `zone_key` |
|---|---|
| `Out of Range` | `out_of_range` |
| `Fat Burn` | `fat_burn` |
| `Cardio` | `cardio` |
| `Peak` | `peak` |

一覧に無い名前は「小文字・英数字以外を `_` に置換・連続と前後の `_` を除去」で作り、Expectation で警告する（BR-U2-12）。

### `stage_key`（`levels.summary` のキーそのまま。stages と classic は混ぜない）

| `sleep_type` | `stage_key` |
|---|---|
| `stages` | `deep`, `light`, `rem`, `wake` |
| `classic` | `asleep`, `restless`, `awake` |

Unit 3 の `dim_heart_rate_zone` / `dim_sleep_stage` の seed は、この 4 値と 7 値をそのまま使う。
