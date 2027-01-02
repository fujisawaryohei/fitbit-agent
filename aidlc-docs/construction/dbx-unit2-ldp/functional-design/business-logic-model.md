# Functional Design — Business Logic Model（`dbx-unit2-ldp`）

## 1. 全体の流れ

```text
Unit 1 (Ingest Job)
  │  JSON エンベロープを書く
  ▼
/Volumes/fitbit/bronze/raw_landing/<domain>/ingested_dt=.../chunk_*.json
  │  Auto Loader（新しいファイルだけ読む）
  ▼
fitbit.bronze.raw_<domain>        Streaming Table × 9（追記のみ・原本保持）
  │  Silver 変換（展開・型変換・最新採用）
  ▼
fitbit.silver.silver_*            マテリアライズドビュー × 12
  │
  ▼
Unit 3 (dbt → fitbit.gold)
```

- 1 つの Serverless LDP パイプライン（`databricks/resources/fitbit_pipeline.yml`）に Bronze と Silver の両方を入れる。出力先はテーブル名をカタログ・スキーマ付きで書いて分ける
- 実行モードは **triggered**（1 回ごとに最新まで処理して止まる）。Unit 4 のワークフローが毎朝「Ingest → LDP → dbt」の順に起動する。continuous モードは使わない（待機中の課金を避ける。NFR-02）

## 2. Bronze: Auto Loader 取込（PR #3）

ドメインごとに次を 1 つの Streaming Table として登録する（9 回同じ定義を作る）:

1. `/Volumes/fitbit/bronze/raw_landing/<domain>/` を Auto Loader（`cloudFiles`、JSON、`multiLine`）で読む。設定は `domain-entities.md` の 3 章
2. エンベロープの 5 列は `schemaHints` で型を固定し、`payload` は VARIANT のまま持つ
3. メタデータ列を足す: `source_file` = `_metadata.file_path`、`source_file_modified_at` = `_metadata.file_modification_time`、`bronze_loaded_at` = `current_timestamp()`
4. 変換・絞り込みはしない（Bronze は原本の追記だけ。SECURITY-13）

Auto Loader は読み終えたファイルをチェックポイントで覚えるので、同じファイルを二度取り込まない。Unit 1 が同じ期間を取り直すと **別のファイル**（ファイル名に `run_id` が入る）になるので、Bronze には同じ日付の行が複数入る。どれを使うかは Silver が決める。

## 3. Silver: 「日付ごとに最新のスナップショットを採用」（PR #4、Q6: A）

### 3.1 なぜ行単位ではなく日付単位で選ぶか
Unit 1 は同じ日付を何度も取り直す（daily は前日＋当日を毎日取得。バックフィルとも重なる）。行のキー（`log_id` など）ごとに最新を選ぶと、Fitbit 側で **削除された記録**（消した食事・体重の記録）が古いファイルから拾われて残ってしまう。そこで、日付ごとに「その日付を含む最新のエンベロープ」を 1 つ決め、その日の行はそのエンベロープからだけ取る。

### 3.2 アルゴリズム（全ドメイン共通）

```text
入力: ドメイン D の Bronze 行（= エンベロープ）

1. 各エンベロープ e について、e が取得した日付 d ∈ [e.start_date, e.end_date] を全部並べる
   → (d, e) の組
   ※ activities だけはリソース r ごとに数える: payload に "activities-r" キーがあるエンベロープだけが
     (d, r) を含む（404 で欠けたリソースは、その組を含まない）
2. 日付 d（activities は (d, r)）ごとに、次の順で 1 番目のエンベロープを「採用」とする
     ingested_at DESC → source_file_modified_at DESC → source_file DESC
3. 各エンベロープの payload から行を取り出し、行の metric_date を求める
4. 行は「(metric_date, 自分のエンベロープ)」が採用の組と一致するものだけ残す
   （取得期間の外の日付の行は、ここで自然に落ちる）
5. 型変換・列名の正規化・キーの付与をして Silver の列にする
```

- 2. の並び順は決定的（同じ入力なら必ず同じ結果）。`run_id` はランダムなので順序には使わない
- 採用されたエンベロープにその日の行が 1 件も無ければ、Silver にもその日の行は無い（＝削除が反映される）
- 毎回すべての Bronze 行から計算し直すマテリアライズドビューなので、バックフィルで過去分を取り直すと、その結果が自然に反映される

### 3.3 ドメイン別の取り出し方（ステップ 3 と 5）

| ドメイン | 行の単位 | `metric_date` | 取り出し方 |
|---|---|---|---|
| activities | (日付, リソース) → 日付ごとに 9 リソースを横に並べる | `dateTime` | `activities-<r>` 配列を展開し、`value`（文字列）を型変換してリソースごとの列にする。欠けたリソースは NULL |
| body_weight | 記録 1 件 | `date` | `weight[]` を展開。`measured_at` = `date` + `time` |
| heart_rate（日次） | 日付 | `dateTime` | `activities-heart[].value.restingHeartRate` |
| heart_rate（ゾーン） | (日付, ゾーン) | `dateTime` | `value.heartRateZones[]` を展開し、`name` から `zone_key` を作る（`domain-entities.md` 5 章） |
| nutrition（日次） | 日付 | エンベロープの `start_date` | `summary` の各値。`food_log_count` = `foods[]` の件数 |
| nutrition（明細） | 食事記録 1 件 | `foods[].logDate` | `foods[]` を展開し、`loggedFood` と `nutritionalValues` から列を作る |
| sleep（明細） | (睡眠記録, ステージ) | `dateOfSleep` | `levels.summary` のキー（stages 4 種 / classic 3 種）を `stage_key` として縦に展開 |
| sleep（日次） | 日付 | `dateOfSleep` | 主睡眠（`isMainSleep = true`）の値＋その日の全記録の `minutesAsleep` 合計と件数。主睡眠が複数あれば `minutesAsleep` が最大のもの、同じなら `logId` が大きいもの。主睡眠が 1 件も無い日は主睡眠の列を NULL にし、合計と件数だけ出す（PR #4 で具体化） |
| spo2 | 日付 | `dateTime` | トップレベル配列を展開し、`value.avg` / `min` / `max` |
| hrv | 日付 | `dateTime` | `hrv[].value.dailyRmssd` / `deepRmssd` |
| breathing_rate | 日付 | `dateTime` | `br[].value.breathingRate` |
| skin_temperature | 日付 | `dateTime` | `tempSkin[].value.nightlyRelative`、`logType` |

`payload` は VARIANT なので、ハイフン入りのキーは `payload:['activities-steps']`（角かっこ＋単一引用符。Python は `"$['activities-steps']"`）のように取り出し、`variant_get` / `try_variant_get` で型を指定して取り出す（型が合わない値は NULL になり、Expectations で検出する）。

### 3.4 データ品質（Expectations、Q7: A）
Silver の各テーブルに `business-rules.md` 2 章の Expectations を付ける。壊れた行は除外（`expect_or_drop`）、怪しい値は警告だけ（`expect`）。どちらも件数は LDP のイベントログに残る。

## 4. テストできる形にする（Q5: A）

CI に PySpark が無いので、ロジックを 2 層に分ける:

| 層 | ファイル（予定） | 中身 | テスト |
|---|---|---|---|
| 定義（純粋な Python） | `databricks/src/pipelines/bronze_specs.py`, `silver_specs.py` | テーブル名・入力パス・Auto Loader の設定・列の型・Expectations・`zone_key` / `stage_key` の対応表 | CI の pytest |
| 参照実装（純粋な Python） | `databricks/src/pipelines/reference.py` | 3.2 のアルゴリズムと 3.3 の取り出し方を、dict のリストに対して計算する関数 | CI の pytest + Hypothesis PBT |
| LDP 登録（PySpark） | `bronze_tables.py`, `silver_tables.py` | 定義を読んで `dp.table` / `dp.materialized_view` と Expectations を登録し、3.2 を Spark で書く | `databricks bundle validate` と dev 環境での実行 |

- Spark 側の変換は参照実装と同じ手順で書き、dev 環境で同じ入力を流して結果を突き合わせる（手順は Build and Test に書く）
- `zone_key` / `stage_key` の対応表と Expectations は定義モジュールが唯一の原本で、Spark 側もそこから読む（二重管理しない）
