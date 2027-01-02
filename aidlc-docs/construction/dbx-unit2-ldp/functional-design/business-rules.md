# Functional Design — Business Rules（`dbx-unit2-ldp`）

## 1. 業務ルール

| ID | ルール | 出典 |
|---|---|---|
| **BR-U2-01** | カタログはどのターゲットでも `fitbit`。スキーマは `bronze` / `silver` / `gold`、Volume は `fitbit.bronze.raw_landing`。作成 SQL は何度流しても結果が変わらない（`IF NOT EXISTS` だけ） | FR-04, Q1: A, Q4: A |
| **BR-U2-02** | Bronze は 9 ドメインそれぞれ 1 テーブル（`fitbit.bronze.raw_<domain>`）。入力パスは `/Volumes/fitbit/bronze/raw_landing/<domain>/` に限る（ほかのドメインのファイルを読まない） | FR-04 |
| **BR-U2-03** | Bronze は追記のみ。変換・絞り込み・更新・削除をしない。`payload` は VARIANT で原本のまま持つ | SECURITY-13, Q2: A |
| **BR-U2-04** | Bronze の各行に `source_file` / `source_file_modified_at` / `bronze_loaded_at` を付ける。エンベロープの `ingested_at` は名前も値も変えない | SECURITY-13, Q3: A |
| **BR-U2-05** | エンベロープに未知のキーや型が合わない値があっても、Bronze は止めずに `_rescued_data` に退避する。エンベロープに列が増えたら `addNewColumns` で追従する | Q2: A |
| **BR-U2-06** | Silver は日付ごと（activities は日付×リソースごと）に「その日付を取得期間に含む最新のエンベロープ」を 1 つ採用し、その日の行はそこからだけ取る。並び順は `ingested_at` → `source_file_modified_at` → `source_file` の降順 | NFR-01, Q6: A |
| **BR-U2-07** | 採用したエンベロープにその日の行が無ければ、Silver にもその日の行を出さない（Fitbit 側の削除を反映する） | NFR-01 |
| **BR-U2-08** | activities で 404 により欠けたリソースは、そのリソースだけ古いエンベロープの値を使う。欠けたリソースを NULL で上書きしない | Unit 1 の部分 404 仕様 |
| **BR-U2-09** | 取得期間（`start_date`〜`end_date`）の外の日付の行は Silver に出さない | NFR-01 |
| **BR-U2-10** | 同じ Bronze の内容から何度計算しても、Silver の結果は同じ（冪等・決定的）。Bronze の行の並び順にも依存しない | NFR-01 |
| **BR-U2-11** | `stage_key` は `levels.summary` のキーをそのまま使い、stages 型（`deep` / `light` / `rem` / `wake`）と classic 型（`asleep` / `restless` / `awake`）を混ぜない | US-DBX-04 |
| **BR-U2-12** | `zone_key` は対応表（4 値）で決める。表に無い名前は「小文字化・英数字以外を `_`・連続と前後の `_` を除去」で作り、Expectation で警告する。結果は空にならない（空になる名前は `unknown`） | US-DBX-04 |
| **BR-U2-13** | Fitbit の数値が文字列で来る項目（activities の `value`）は型変換する。変換できない値は NULL にして Expectations で検出する | FR-04 |
| **BR-U2-14** | LDP は Serverless・triggered モードで動かす（continuous にしない） | NFR-02 |

## 2. Expectations（Q7: A）

### 2.1 除外する（`expect_or_drop`: 構造的に壊れている）

| 対象 | 条件 |
|---|---|
| Silver 全テーブル | `metric_date IS NOT NULL` |
| `silver_body_weight` / `silver_food_logs` | `log_id IS NOT NULL` |
| `silver_heart_rate_zones` | `zone_key IS NOT NULL` |
| `silver_sleep_stages` | `log_id IS NOT NULL AND stage_key IS NOT NULL` |
| `silver_activities_daily` | 各項目が NULL か 0 以上（歩数・カロリー・距離・階数・標高・各 minutes） |
| `silver_body_weight` | `weight_kg > 0` |
| `silver_nutrition_daily` / `silver_food_logs` | 各栄養値が NULL か 0 以上 |
| `silver_heart_rate_zones` / `silver_sleep_stages` | `minutes >= 0` |
| `silver_sleep_daily` | 各 minutes が 0 以上、`efficiency` が NULL か 0〜100 |
| `silver_spo2_daily` | `spo2_avg` / `spo2_min` / `spo2_max` が 0〜100（物理的にありえない値を落とす） |

### 2.2 警告だけ（`expect`: ありえなくはないが怪しい。行は残す）

| 対象 | 条件 |
|---|---|
| `silver_activities_daily` | `steps <= 100000` |
| `silver_body_weight` | `weight_kg BETWEEN 20 AND 300` |
| `silver_heart_rate_daily` | `resting_heart_rate IS NULL OR resting_heart_rate BETWEEN 30 AND 120` |
| `silver_heart_rate_zones` | `min_bpm` / `max_bpm` が NULL か 20〜250、`zone_key IN ('out_of_range', 'fat_burn', 'cardio', 'peak')` |
| `silver_sleep_stages` | `stage_key` がその `sleep_type` の値のどれか（stages 4 値 / classic 3 値。BR-U2-11 を型ごとに確かめる。PR #4 で具体化） |
| `silver_spo2_daily` | `spo2_min >= 80`、`spo2_min <= spo2_avg <= spo2_max` |
| `silver_hrv_daily` | 各値が NULL か 0〜300 |
| `silver_breathing_rate_daily` | `breathing_rate BETWEEN 4 AND 40` |
| `silver_skin_temperature_daily` | `nightly_relative_c BETWEEN -5 AND 5` |

警告の件数は LDP のイベントログ（Expectations のメトリクス）で見る。アラートは Unit 4 の範囲。

## 3. セキュリティ

| ID | Unit 2 での扱い |
|---|---|
| SECURITY-06 | Bronze / Silver への権限付与（GRANT）は Unit 4 の `grants.sql`。Unit 2 は Genie / Agent 向けの権限を一切付けない |
| SECURITY-09 | 認証情報・トークンを SQL・YAML・コードに書かない。パイプラインは Fitbit API にも Secrets にも触れない |
| SECURITY-13 | JSON と Delta だけを使う（`pickle` を使わない）。Bronze は原本を追記のみで持ち、`source_file` で来歴を追える |
| SECURITY-03 / BR-10 相当 | パイプラインのコードは身体の実測値をログに出さない（件数とテーブル名だけ） |

## 4. テスト方針と Hypothesis PBT（Q5: A）

### 4.1 定義のテスト（CI）
- Bronze 9 テーブルすべてが `fitbit.bronze` を出力先にし、入力パスが `/Volumes/fitbit/bronze/raw_landing/<domain>/` である（Issue #25 の完了条件）
- `schemaHints` に `payload VARIANT` とエンベロープ 5 列の型があり、`addNewColumns` と `multiLine` が設定されている
- メタデータ 3 列の定義がある
- Silver 12 テーブルの名前・キー・Expectations が `domain-entities.md` / 2 章と一致する

### 4.2 PBT（参照実装に対して）

| ID | 対象 | プロパティ |
|---|---|---|
| **BR-PBT-U2-01** | `zone_key` の正規化 | どんな文字列でも結果は `^[a-z0-9]+(_[a-z0-9]+)*$` に合う。同じ入力なら同じ結果。対応表の 4 値は表どおりに変換される |
| **BR-PBT-U2-02** | 日付ごとの最新採用（3.2） | ランダムに期間が重なるエンベロープの集まりに対し: ① 各日付の行は「その日付を含む最新のエンベロープ」の行と一致する ② 入力の並び順を変えても結果は同じ ③ 同じエンベロープを 2 回入れても結果は同じ |
| **BR-PBT-U2-03** | activities の部分 404 | 新しいエンベロープであるリソースが欠けていても、そのリソースの値は古いエンベロープから残り、ほかのリソースは新しい値になる |
| **BR-PBT-U2-04** | 睡眠ステージの展開 | stages 型・classic 型どちらでも、`stage_key` はその型の値だけになり、展開後の `minutes` の合計は `levels.summary` の合計と一致する |
| **BR-PBT-U2-05** | 期間外の行 | エンベロープの取得期間の外の日付を持つ行は、どんな入力でも Silver に出ない |
