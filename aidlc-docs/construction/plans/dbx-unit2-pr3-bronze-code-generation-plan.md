# Code Generation Plan — Unit 2 PR #3（`US-DBX-03` / Issue #25: LDP で fitbit.bronze Streaming Tables を構築）

## Unit & PR Context
- **Unit**: `dbx-unit2-ldp`（Unit 2: LDP Bronze → Silver Pipeline）
- **Target Issue**: `#25`（`US-DBX-03`、ラベル: `databricks`, `layer:ldp`）
- **Worktree / Branch**: `/Users/fujisawaryohei/Development/25-ldp-bronze`（`feat/25-ldp-bronze`、base: `main` `b347e89`）
- **Functional Design**: `aidlc-docs/construction/dbx-unit2-ldp/functional-design/`（承認済み）
- **対象外**: Silver（PR #4 / Issue #26）、GRANT（Unit 4）

## 公式ドキュメントで確かめたこと（2026-12-29、docs.databricks.com）
- Python API は `from pyspark import pipelines as dp`。`@dp.table(name=..., comment=...)` の `name` には `catalog.schema.table` の 3 段の名前を書ける（ldp/target-schema）
- パイプライン内の Auto Loader は `cloudFiles.schemaLocation` を省略できる（パイプラインが管理する）
- `cloudFiles.schemaHints` で一部の列だけ VARIANT にできる（JSON は DBR 15.3+、ingestion/variant）
- `_metadata` は隠し列の STRUCT で、`file_path` STRING と `file_modification_time` TIMESTAMP を持つ。明示的に select する（ingestion/file-metadata-column）
- パイプラインのルートフォルダは `sys.path` に追加されるので、同じフォルダのモジュールを import できる（ldp/import-workspace-files）
- VARIANT のハイフン入りのキーは `payload:['activities-steps']`（角かっこ＋単一引用符）。Python は `"$['activities-steps']"`（semi-structured/variant）
- `spark` がグローバルで使えるとは書かれていないので、コードでは `SparkSession.builder.getOrCreate()` で取得する

## Execution Steps

- [x] **Step 1**: Bronze の定義モジュール（PySpark に依存しない）（FR-04, BR-U2-02〜05）
  - Target: `databricks/src/pipelines/__init__.py`, `databricks/src/pipelines/bronze_specs.py`
  - 9 ドメインの `BronzeTableSpec`（frozen dataclass: ドメイン・テーブル名・`fitbit.bronze.raw_<domain>`・入力パス・コメント）
  - Auto Loader の設定（変更できない Mapping）: `cloudFiles.format=json`, `multiLine=true`, `cloudFiles.inferColumnTypes=true`, `cloudFiles.schemaHints`（エンベロープ 5 列 + `payload VARIANT`）, `cloudFiles.schemaEvolutionMode=addNewColumns`, `cloudFiles.partitionColumns=ingested_dt`, `rescuedDataColumn=_rescued_data`, `pathGlobFilter=chunk_*.json`
    - `pathGlobFilter` は Functional Design に追加する防御。Unit 1 は同じディレクトリに一時ファイル `.tmp_fitbit_*.json` を書いてから `os.replace` するので、書きかけのファイルを読まないことを明示的に保証する
  - メタデータ列の定義: `source_file` = `_metadata.file_path`, `source_file_modified_at` = `_metadata.file_modification_time`, `bronze_loaded_at` = `current_timestamp()`
  - パイプライン実行時に `databricks.src` パッケージが import できない（Databricks の `databricks` 名前空間と衝突する）ため、このモジュールは Unit 1 のコードを import しない。整合はテストで確かめる
- [x] **Step 2**: LDP 登録層（BR-U2-02〜04）
  - Target: `databricks/src/pipelines/bronze_tables.py`
  - `bronze_specs` を読み、9 テーブルを `@dp.table` で登録する。Auto Loader で読み、メタデータ 3 列を足すだけで、変換・絞り込みはしない
- [x] **Step 3**: カタログ初期化 SQL（BR-U2-01, Q4: A）
  - Target: `databricks/src/pipelines/setup_catalog.sql`
  - `CREATE CATALOG / SCHEMA / VOLUME ... IF NOT EXISTS` だけ（カタログ `fitbit`、スキーマ `bronze` / `silver` / `gold`、Volume `fitbit.bronze.raw_landing`）。DROP と GRANT は書かない
- [x] **Step 4**: パイプライン定義と bundle 設定（BR-U2-14, Q1: A）
  - Targets: `databricks/resources/fitbit_pipeline.yml`, `databricks.yml`
  - パイプライン: `serverless: true`, `continuous: false`（triggered）, `channel: CURRENT`, `catalog: ${var.catalog}`, `schema: bronze`, `root_path: ../src/pipelines`, `libraries` に `bronze_tables.py`
  - `databricks.yml`: `include: databricks/resources/*.yml` を有効にする。`catalog` 変数の既定値を `fitbit` にし、prod の `prod_fitbit` 上書きと未使用の `schema` 変数を消す
- [x] **Step 5**: テスト（CI で動く。PySpark 不要）
  - Target: `databricks/tests/test_bronze_pipeline.py`
  - 定義: 9 ドメインが 1 対 1 で揃い、すべて `fitbit.bronze` が出力先。`schemaHints` の列がエンベロープ（`RawPayloadEnvelope`）の列と一致し、`payload` が VARIANT。Auto Loader の設定とメタデータ列
  - Unit 1 との整合: `VolumeRawWriter` が実際に作るパスが、そのドメインの入力パスの下にあり、`pathGlobFilter` に合う。一時ファイル名は合わない（Hypothesis PBT）
  - 登録層: `pyspark` を偽物のモジュールに差し替えて `bronze_tables.py` を import し、9 テーブルが正しい名前・入力パス・オプション・メタデータ列で登録されることを確かめる
  - SQL: すべての文が `IF NOT EXISTS` で、DROP・GRANT が無く、必要なカタログ・スキーマ・Volume がそろっている
  - YAML: `fitbit_pipeline.yml` と `databricks.yml` の設定値、`libraries` / `root_path` のパスが実在すること
- [x] **Step 6**: ドキュメント
  - Targets: `databricks/README.md`（初回のカタログ作成・bundle の validate/deploy・パイプライン実行の手順）、Functional Design の VARIANT 記法の修正（`payload:['activities-steps']`）と `pathGlobFilter` の追記
- [ ] **Step 7**: 検証と PR
  - `uv run pytest`、`make lint`、`uv lock --check`、`databricks bundle validate`（ワークスペースの認証が必要。できない場合はその旨を記録する）
  - サマリー `aidlc-docs/construction/dbx-unit2-ldp/code/pr3-bronze-summary.md`、チェックボックス・`aidlc-state.md`・`audit.md` の更新
  - commit・push・PR 作成は **ユーザーに確認してから** 行う
