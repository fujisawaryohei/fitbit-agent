# Unit of Work Definitions — Databricks Fitbit データ基盤構築

## 分割方針（確定: Q1=A, Q2=A）
- **4 ユニット構成（1 ユニット = 2 チケット = 2 PR、計 8 PR）**: 各ユニット（技術レイヤー）で 1 回 Functional Design を行い、Code Generation は **1 チケット = 1 PR** で 2 回に分けて実施する。
- **ブランチ運用（Q2: A）**: 各チケット着手前にユーザーが作業ブランチを切り、実装・テスト完了後に PR 作成・マージしてから次チケットへ進む。

---

## ユニット一覧

### Unit 1: Fitbit Ingestion & Secrets Rotation（`dbx-unit1-ingestion`）
- **責務**: Fitbit Web API 9 ドメインの安全・冪等な収集および Databricks Secrets（`fitbit-oauth`）による OAuth2 トークン自動ローテーション書き戻し
- **対象ディレクトリ**: `databricks/src/ingestion/`, `databricks/tests/`
- **PR 分割（2 PR）**:
  - **PR #1（US-DBX-01）**: ブランチ `feat/dbx-01-fitbit-oauth` — 構造化ロガー（トークン/PII 非出力）＋ OAuth2 リフレッシュ & Secrets API 自動書き戻し + テスト
  - **PR #2（US-DBX-02）**: ブランチ `feat/dbx-02-fitbit-collector` — 9 ドメイン収集（期間一括 API・チャンク分割・150 req/h レート制御・429 リトライ）＋ UC Volume 追記書込 ＋ ジョブエントリポイント ＋ ユニット/PBT テスト

### Unit 2: LDP Bronze → Silver Pipeline（`dbx-unit2-ldp`）
- **責務**: `fitbit` カタログ初期化、Auto Loader による Bronze Streaming Tables（9 テーブル）、LDP Expectations・重複排除・縦持ち展開による Silver テーブル（日次 9 + 縦持ち明細 3 = 12 テーブル）
- **対象ディレクトリ**: `databricks/src/pipelines/`, `databricks/resources/fitbit_pipeline.yml`, `databricks/tests/`
- **PR 分割（2 PR）**:
  - **PR #3（US-DBX-03）**: ブランチ `feat/dbx-03-ldp-bronze` — `setup_catalog.sql` + `bronze_tables.py` + `fitbit_pipeline.yml` + テスト
  - **PR #4（US-DBX-04）**: ブランチ `feat/dbx-04-ldp-silver` — `transforms.py`（`explode`・キー正規化・classic 睡眠対応・重複排除）+ `silver_tables.py`（LDP Expectations）+ ユニット/PBT テスト

### Unit 3: dbt Silver → Gold Star Schema（`dbx-unit3-dbt-gold`）
- **責務**: `dbt-databricks` プロジェクト構築、Kimball スタースキーマ（Dimension 4 + Fact 4）、`dbt seed`、`dbt test`（`unique`/`not_null`/`relationships`/`accepted_values`）、`persist_docs` による Unity Catalog `COMMENT`・PK/FK 反映
- **対象ディレクトリ**: `databricks/dbt/`, ルート `pyproject.toml`（`dbt-databricks` 追加）
- **PR 分割（2 PR）**:
  - **PR #5（US-DBX-05）**: ブランチ `feat/dbx-05-dbt-dimensions` — dbt プロジェクト初期化、`dbt seed` 3 種、`dim_date`・`dim_user_goal` (SCD2)、`dimensions.yml` テスト/ドキュメント
  - **PR #6（US-DBX-06）**: ブランチ `feat/dbx-06-dbt-facts` — `fact_daily_health`・`fact_heart_rate_zone_daily`・`fact_sleep_stage_daily`・`fact_food_log`、`facts.yml`（PK/FK/`relationships` テスト・`COMMENT`）

### Unit 4: Workflow DAG, Semantic Layer & Unity Ontology / Genie（`dbx-unit4-workflow-semantic`）
- **責務**: 単一 Serverless Lakeflow Workflow DAG（Ingest → LDP → dbt）、Unity Catalog 最小権限 GRANT、Unity Catalog Metric Views（`mv_daily_health_kpis`）、Unity Ontology（Ontology Manager / Domain / Pages）、Genie Space 構築ガイド
- **対象ディレクトリ**: `databricks.yml`, `databricks/resources/fitbit_workflow.yml`, `databricks/src/pipelines/grants.sql`, `databricks/semantic/`, `databricks/ontology/`
- **PR 分割（2 PR）**:
  - **PR #7（US-DBX-07）**: ブランチ `feat/dbx-07-lakeflow-workflow` — `fitbit_workflow.yml` + ルート `databricks.yml` 統合 + `grants.sql`
  - **PR #8（US-DBX-08）**: ブランチ `feat/dbx-08-metric-views-ontology` — `mv_daily_health_kpis.sql` + Unity Ontology（Domain / 4 Pages）+ Genie 構築ガイド
