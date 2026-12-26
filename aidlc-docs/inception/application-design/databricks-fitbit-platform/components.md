# Application Design — Components（Databricks Fitbit データ基盤）

## コンポーネント設計原則
- **疎結合（Q1: A）**: `databricks/src/ingestion/` は既存 `agent/`・`backend/` から完全独立させ、Serverless Job デプロイ時の依存を最小化する。
- **追記原本（Q2: A）**: UC Volume は追記型ファイル（`ingested_dt=YYYY-MM-DD/chunk_{start}_{end}_{run_id}.json`）とし、Auto Loader との親和性と監査証跡を最大化する。
- **責務分離（Q3: A, Q4: A）**: LDP が JSON パース・`explode()` 縦持ち展開・品質検査・重複排除（Silver 12 テーブル）を担い、dbt がスタースキーマ結合・SCD2（CSV Seed 由来）・派生指標・`COMMENT`/PK/FK テストを担う。
- **開発運用ルール**: User Story 単位の GitHub Issue（US-DBX-01〜08）ごとに **1 チケット = 1 PR** で段階的に実装・レビューする。

---

## コンポーネント一覧

### C1: Ingestion & OAuth Auth Component（`databricks/src/ingestion/`）
- **責務**:
  - Databricks Secrets スコープ `fitbit-oauth` からの認証情報取得と Fitbit OAuth2 トークンリフレッシュ
  - ローテーションされた新 `refresh_token` / `access_token` の Databricks Secrets API 自動書き戻し
  - Fitbit Web API 9 ドメインのデータ取得（期間一括 API 優先・チャンク分割・150 req/h レート制御・429 リトライ）
  - UC Volume（`/Volumes/fitbit/bronze/raw_landing/`）への追記型 Raw JSON 書込
  - トークン・PII 非出力の JSON 構造化ロギング（SECURITY-03 / SECURITY-12）
- **主要モジュール**:
  - `logging_config.py`（構造化 JSON ロガー）
  - `schemas.py`（Pydantic ジョブ引数・トークン・収集結果スキーマ）
  - `auth.py`（`FitbitOAuthManager`, `SecretsStore` Protocol）
  - `fitbit_collector.py`（`FitbitCollector`, 9 ドメインエンドポイントレジストリ, レート制御）
  - `volume_writer.py`（`VolumeRawWriter`）
  - `job_entrypoint.py`（Lakeflow Job CLI/エントリポイント）
- **対応 Issue**: US-DBX-01, US-DBX-02

### C2: LDP Bronze Layer Component（`databricks/src/pipelines/bronze_tables.py`）
- **責務**:
  - `fitbit` カタログ・`bronze`/`silver`/`gold` スキーマ・`raw_landing` Volume の初期化（`setup_catalog.sql`）
  - Auto Loader（`cloud_files` JSON + スキーマ進化）による 9 ドメイン Streaming Tables（`fitbit.bronze.raw_*`）への原本追記取込
  - メタデータ列（`ingested_at`, `source_file`, `domain`）の自動付与
- **対応 Issue**: US-DBX-03

### C3: LDP Silver Layer Component（`databricks/src/pipelines/silver_tables.py`, `transforms.py`）
- **責務**:
  - `fitbit.bronze` から 9 ドメイン日次正規化テーブル + 縦持ち明細 3 テーブル（計 12 Silver テーブル）の生成
  - 心拍ゾーン（`zone_key`）・睡眠ステージ（stages 4 種 + classic 3 種 → `stage_key`）・食事明細の `explode()` 縦持ち展開
  - LDP Expectations によるデータ品質制約（NULL・非負・レンジチェック）
  - `metric_date` / `log_id` 単位の最新 `ingested_at` 優先による重複排除
- **対応 Issue**: US-DBX-04

### C4: dbt Gold Star Schema Component（`databricks/dbt/`）
- **責務**:
  - `dbt seed` による静的マスタ管理（`dim_heart_rate_zone`, `dim_sleep_stage`, `user_goals_seed`）
  - 4 Dimension テーブル生成（`dim_date`, `dim_user_goal` [SCD Type 2], `dim_heart_rate_zone`, `dim_sleep_stage`）
  - 4 Fact テーブル生成（`fact_daily_health`, `fact_heart_rate_zone_daily`, `fact_sleep_stage_daily`, `fact_food_log`）
  - 派生指標算出（`has_food_log`, `calorie_balance_kcal`, `weight_7d_ma_kg`, `ratio_pct`）
  - `dbt test`（`unique`, `not_null`, `relationships`, `accepted_values`）および Unity Catalog `persist_docs`（日/英 `COMMENT`）・PK/FK 制約の自動反映
- **対応 Issue**: US-DBX-05, US-DBX-06

### C5: Lakeflow Workflow & Governance Component（`databricks/resources/`, `databricks.yml`）
- **責務**:
  - 単一 Lakeflow Workflow DAG（`fitbit_workflow.yml`: Task 1 Ingest → Task 2 LDP → Task 3 dbt）と LDP 定義（`fitbit_pipeline.yml`）の DABs 管理
  - 毎朝 JST スケジュール（`dev` デフォルト停止の Fail-Safe）＋ バックフィル用パラメータ定義
  - Unity Catalog 最小権限 GRANT DDL（`grants.sql`：Genie/Agent 向けは `fitbit.gold` 読取のみ）
- **対応 Issue**: US-DBX-07

### C6: Semantic & Unity Ontology / Genie Component（`databricks/semantic/`, `databricks/ontology/`）
- **責務**:
  - Unity Catalog Metric View（`fitbit.gold.mv_daily_health_kpis`）の認定 KPI・スター結合定義
  - Unity Ontology（Domain: `Health & Fitness`、Pages 4 業務定義、Ontology Manager 運用ガイド）の整備
  - Databricks Genie Space の構築手順・サンプル質問集・認定 SQL 集の提供
- **対応 Issue**: US-DBX-08
