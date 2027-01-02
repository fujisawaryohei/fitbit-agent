# Code Generation Plan — Unit 2 PR #4（`US-DBX-04` / Issue #26: LDP で fitbit.silver 12 テーブルと品質制約を構築）

## Unit & PR Context
- **Unit**: `dbx-unit2-ldp`（Unit 2: LDP Bronze → Silver Pipeline）
- **Target Issue**: `#26`（`US-DBX-04`、ラベル: `databricks`, `layer:ldp`）
- **Worktree / Branch**: `/Users/fujisawaryohei/Development/26-ldp-silver`（`feat/26-ldp-silver`、base: `main` `8e55ddc`）
- **Functional Design**: `aidlc-docs/construction/dbx-unit2-ldp/functional-design/`（承認済み。BR-U2-06〜13、Expectations 2 章、BR-PBT-U2-01〜05）
- **前提**: PR #3（#36）の Bronze 9 テーブル `fitbit.bronze.raw_<domain>`
- **対象外**: GRANT（Unit 4）、Gold（Unit 3）、dev ワークスペースでの実行（PR のテスト計画に「未確認」として残す）

## 公式ドキュメントで確かめたこと（2027-01-02、docs.databricks.com）
- `@dp.materialized_view(name=..., comment=..., ...)`。関数はバッチの DataFrame を返す。`@dp.expect*` は `@dp.materialized_view` の後・関数定義の前に重ねる（ldp-python-ref-materialized-view / ldp-python-ref-expectations）
- `@dp.expect(description, constraint)`、`@dp.expect_or_drop(...)`、`@dp.expect_all({description: constraint})`、`@dp.expect_all_or_drop({...})`。説明（名前）は **データセットごとに一意**。制約に Python 関数・外部呼び出し・他テーブルのサブクエリは書けない
- パイプライン内のデータセットは MV の中で `spark.read.table("<name>")` で読む。カタログ・スキーマ付きで書いてよい（python-dev）
- `try_variant_get(v, path, type)` は、見つからないか型が合わなければ NULL。`variant_get` は型が合わないとエラー（`INVALID_VARIANT_CAST`）なので、Silver では `try_variant_get` を使う
- `variant_explode` は生成関数（FROM / LATERAL で使う。SELECT の中では使えない）。列は `pos` / `key` / `value`。NULL や配列・オブジェクト以外は 0 行（`variant_explode_outer` は NULL の 1 行）。DataFrame では `df.lateralJoin(spark.tvf.variant_explode(col.outer()))` が公式の書き方
- ドキュメントに書かれていないこと（dev 環境で確かめる）: `try_variant_get(..., 'ARRAY<VARIANT>')` が使えるか、MV の中のウィンドウ関数の制約、`TIMESTAMP_NTZ` の扱い

## 設計の具体化で決めたいこと（レビューで判断をお願いします）

### D1. 現地時刻の列の型
Fitbit の `weight[].date`+`time`、`sleep[].startTime` / `endTime` はタイムゾーンの無い **現地時刻**（例: `2026-12-01T23:30:00.000`）。
- A) `TIMESTAMP_NTZ` にする（推奨）。壁時計の時刻をそのまま持ち、セッションのタイムゾーンでずれない。Functional Design の `TIMESTAMP` をこの 3 列だけ変える
- B) Functional Design どおり `TIMESTAMP`。UTC として解釈されるので、Genie などで「UTC の時刻」と誤読されうる

### D2. `silver_activities_daily` の来歴列
activities は (日付, リソース) ごとに採用するので、1 日の行が複数のエンベロープから来ることがある（部分 404 のとき）。
- A) その日に採用したエンベロープのうち、`ingested_at` が最新のものの `ingested_at` と `run_id` を持つ（推奨）
- B) リソースごとの来歴列を 9 組持つ（列が 18 増える）

## Execution Steps

- [x] **Step 1**: Silver の定義モジュール（PySpark に依存しない）（BR-U2-11〜12、Expectations 2 章）
  - Target: `databricks/src/pipelines/silver_specs.py`
  - `SilverTableSpec`（frozen dataclass: テーブル名、`fitbit.silver.<name>`、キー列、列と型（変更できない Mapping）、`expect_or_drop` / `expect` の dict、コメント）× 12
  - `ZONE_KEYS`（4 値の対応表）、`STAGE_KEYS`（`stages` 4 値 / `classic` 3 値）、`normalize_zone_key()`（BR-U2-12: 小文字化 → 英数字以外を `_` → 連続・前後の `_` を除去 → 空なら `unknown`）
  - 同じ正規化を Spark で行う SQL 式を返す関数（`zone_key_sql(column)`）。原本は 1 か所にする
  - 採用の並び順 `SNAPSHOT_ORDER = ("ingested_at", "source_file_modified_at", "source_file")`（すべて DESC）
  - Bronze のテーブル名は `bronze_specs` から読む（Unit 1 と同じく、パイプライン実行時の import の分岐を入れる）
- [x] **Step 2**: 参照実装（純粋な Python。BR-U2-06〜10、13）
  - Targets: `databricks/src/pipelines/reference.py`（3.2 の採用アルゴリズム）、`databricks/src/pipelines/reference_extractors.py`（3.3 のドメイン別の取り出し）
  - 入力はエンベロープの dict のリスト（Bronze の列 + `payload` は JSON の dict / list）。出力は Silver の行の dict のリスト
  - 採用: (日付, エンベロープ) を並べ、日付（activities は (日付, リソース)）ごとに `SNAPSHOT_ORDER` の降順で 1 番目を選ぶ。行は (metric_date, 自分のエンベロープ) が採用の組に一致するものだけ残す（取得期間外の行は自然に落ちる）
  - 取り出し: 12 テーブル分。activities の `value` 文字列の型変換（変換できなければ None）、睡眠の主睡眠の選び方（`isMainSleep` → `minutesAsleep` 最大 → `logId` 最大）、`stage_key` / `zone_key` の付与
  - Expectations は参照実装では評価しない（Spark 側の責務。定義はテストで確かめる）
- [x] **Step 3**: LDP 登録層（PySpark）
  - Targets: `databricks/src/pipelines/silver_snapshot.py`（採用アルゴリズムの Spark 版: `sequence(start_date, end_date)` を展開 → `row_number() OVER (PARTITION BY 日付 ORDER BY SNAPSHOT_ORDER DESC)` → 採用の組と行を join）、`databricks/src/pipelines/silver_tables.py`（12 個の `@dp.materialized_view` と `@dp.expect_all_or_drop` / `@dp.expect_all`）
  - Bronze は `spark.read.table("fitbit.bronze.raw_<domain>")` で読む
  - VARIANT の配列の展開は、公式の `lateralJoin(spark.tvf.variant_explode(...))` を使う。値の取り出しは `try_variant_get` と、ハイフン入りのキーは `$['activities-steps']` の記法
  - 列の型・Expectations・`zone_key` の式は `silver_specs` から読む（二重管理しない）
  - 身体の実測値をログに出さない（SECURITY-03 相当）
- [x] **Step 4**: パイプライン定義
  - Target: `databricks/resources/fitbit_pipeline.yml` の `libraries` に `../src/pipelines/silver_tables.py` を追加
- [x] **Step 5**: テスト（CI で動く。PySpark 不要）
  - `databricks/tests/test_silver_specs.py`: 12 テーブルの名前・キー・列が Functional Design の 4 章と一致、Expectations が 2 章と一致し、説明がテーブル内で一意、`ZONE_KEYS` / `STAGE_KEYS` の値
  - `databricks/tests/test_silver_reference.py`: ドメインごとの実際の応答の形（Functional Design と Unit 1 のテストの形）を使った例のテスト ＋ Hypothesis PBT
    - BR-PBT-U2-01: `normalize_zone_key` の結果の形・決定性・4 値の対応
    - BR-PBT-U2-02: 期間がランダムに重なるエンベロープで、① 各日付の行が「その日付を含む最新のエンベロープ」と一致 ② 入力の並び順に依存しない ③ 同じエンベロープの重複に影響されない
    - BR-PBT-U2-03: activities の部分 404 で、欠けたリソースだけ古い値が残る
    - BR-PBT-U2-04: 睡眠ステージの `stage_key` が型ごとの値だけで、`minutes` の合計が `levels.summary` と一致
    - BR-PBT-U2-05: 取得期間外の日付の行が出ない
  - `databricks/tests/test_silver_tables.py`: 偽の `pyspark` で `silver_tables.py` を import し、12 個の MV が正しい名前・コメントで登録され、Expectations が `silver_specs` と同じ dict で付くこと。`fitbit_pipeline.yml` の `libraries` にファイルがあり実在すること
  - ファイルが 400 行を超えそうなら、ドメインごとに分ける
- [x] **Step 6**: ドキュメント
  - `databricks/README.md`: Silver の説明と、dev 環境での確認手順（Bronze と Silver の件数、Expectations の結果をイベントログで見る SQL）
  - Functional Design: D1・D2 の決定を反映
- [ ] **Step 7**: 検証と PR
  - `uv run pytest`、`make lint`、`uv lock --check`、`databricks bundle validate`
  - サマリー `aidlc-docs/construction/dbx-unit2-ldp/code/pr4-silver-summary.md`、チェックボックス・`aidlc-state.md`・`audit.md` の更新
  - commit・push・PR 作成は **ユーザーに確認してから** 行う

## リスク
- Spark 側の変換（Step 3）は CI で実行できない。参照実装と同じ手順で書き、dev 環境で同じ入力を流して突き合わせる（Build and Test に手順を書く）
- `lateralJoin` / `spark.tvf` は PySpark 4.0 の API。Serverless のパイプラインで使えない場合は、SQL の `LATERAL variant_explode` を `spark.sql` で書く方式に切り替える
