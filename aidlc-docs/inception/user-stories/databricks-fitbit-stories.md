# User Stories & GitHub Issues Draft — Databricks Fitbit データ基盤構築

**対象ペルソナ**: Ryo（[personas.md](./personas.md) — ヘルスコンシャスな自己管理ユーザー）  
**参照要件**: [databricks-fitbit-platform-requirements.md](../requirements/databricks-fitbit-platform-requirements.md)  
**参照構成図 / ER 図**:
- [databricks-fitbit-platform-architecture.drawio](../requirements/databricks-fitbit-platform-architecture.drawio)
- [databricks-fitbit-gold-er.drawio](../requirements/databricks-fitbit-gold-er.drawio)
- [databricks-fitbit-platform-architecture.html](../requirements/databricks-fitbit-platform-architecture.html)

---

## GitHub ラベル設計（Databricks タスク絞り込み用）

| ラベル名 | カラー | 用途 |
|---|---|---|
| `databricks` | `#FF3621` | **全チケット共通**: Databricks 関連タスクを一括絞り込み |
| `layer:ingestion` | `#FB923C` | Fitbit API 収集・Databricks Secrets OAuth2 ローテーション |
| `layer:ldp` | `#D97706` | Lakeflow Declarative Pipelines（Bronze → Silver） |
| `layer:dbt` | `#CA8A04` | dbt-databricks（Silver → Gold スタースキーマ） |
| `layer:workflow` | `#2563EB` | DABs Lakeflow Workflow オーケストレーション |
| `layer:semantic-ontology` | `#7C3AED` | Unity Catalog Metric Views・Unity Ontology・Genie |

---

## Issue 一覧サマリー（全 8 チケット / User Story 単位）

| Story ID | Unit | ラベル | Issue タイトル |
|---|---|---|---|
| US-DBX-01 | Unit 1 | `databricks`, `layer:ingestion` | `feat: Fitbit OAuth2 トークン管理と Secrets 自動ローテーション` |
| US-DBX-02 | Unit 1 | `databricks`, `layer:ingestion` | `feat: Fitbit API 9 ドメイン日次取得・バックフィル Ingestion` |
| US-DBX-03 | Unit 2 | `databricks`, `layer:ldp` | `feat: LDP で fitbit.bronze Streaming Tables を構築` |
| US-DBX-04 | Unit 2 | `databricks`, `layer:ldp` | `feat: LDP で fitbit.silver 9 テーブルと品質制約を構築` |
| US-DBX-05 | Unit 3 | `databricks`, `layer:dbt` | `feat: dbt で fitbit.gold の 4 Dimension テーブルを構築` |
| US-DBX-06 | Unit 3 | `databricks`, `layer:dbt` | `feat: dbt で fitbit.gold の 4 Fact テーブルとテストを構築` |
| US-DBX-07 | Unit 4 | `databricks`, `layer:workflow` | `feat: DABs で単一 Lakeflow Workflow DAG を構築` |
| US-DBX-08 | Unit 4 | `databricks`, `layer:semantic-ontology` | `feat: Metric Views・Unity Ontology・Genie 構成を整備` |

---

## 各 Issue 詳細（`github-issue-create` 出力フォーマット準拠）

### US-DBX-01: Fitbit OAuth2 トークン管理と Secrets 自動ローテーション
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:ingestion`
- **タイトル**: `feat: Fitbit OAuth2 トークン管理と Secrets 自動ローテーション`

#### 概要
**As** Ryo, **I want** Databricks ジョブから Fitbit OAuth2 トークンを安全に自動更新・保管してほしい, **so that** 再認証の手間やトークン漏洩リスクなく長期運用できる。  
Fitbit API はリフレッシュのたびに `refresh_token` がローテーションされるため、Databricks Secrets スコープ（`fitbit-oauth`）と Secrets API 書き戻しで安全に永続化する認証モジュールを構築する。

#### 仕様
- Databricks Secrets スコープ `fitbit-oauth` から `client_id` / `client_secret` / `refresh_token` / `access_token` を取得する
- 9 ドメイン対応の拡張 OAuth2 スコープ（`activity heartrate weight nutrition sleep oxygen_saturation respiratory_rate temperature`）をサポートする
- リフレッシュ成功時に返却された新しい `refresh_token` / `access_token` を `WorkspaceClient().secrets.put_secret` で自動書き戻しする
- JSON 構造化ロガー（`timestamp`, `correlation_id`, `level`, `event`）を実装し、トークン・シークレット文字列は一切ログに出力しない（SECURITY-03 / SECURITY-12）
- HTTP 401/5xx や Secrets 書き戻し失敗時は Fail-Closed で明示的例外を送出する（SECURITY-15）

#### TODO
- [ ] `databricks/src/ingestion/logging_config.py` にトークン・PII 非出力の JSON 構造化ロガーを実装する
- [ ] `databricks/src/ingestion/auth.py` に Fitbit OAuth2 リフレッシュ & Databricks Secrets API 自動書き戻しクライアントを実装する
- [ ] `databricks/tests/test_auth.py` にモック HTTP・モック Secrets API を使ったユニットテストと Fail-Closed / ログ非露出テストを追加する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-02, SECURITY-01/03/12/15
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-architecture.drawio` — 全体構成図（Source & Auth 層）

#### 完了条件
- [ ] モック環境でトークンリフレッシュ後に新 `refresh_token` が Secrets API へ書き戻されるテストが通る
- [ ] エラー時および正常時のログ出力にアクセストークン・リフレッシュトークン・クライアントシークレットが含まれないことがテストで検証される
- [ ] `make lint`（`ruff` / `mypy --strict`）および `uv run pytest databricks/tests/test_auth.py` が通る

---

### US-DBX-02: Fitbit API 9 ドメイン日次取得・バックフィル Ingestion
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:ingestion`
- **タイトル**: `feat: Fitbit API 9 ドメイン日次取得・バックフィル Ingestion`

#### 概要
**As** Ryo, **I want** Fitbit API の全 9 身体メトリクスを日次増分および過去バックフィルで UC Volume へ収集してほしい, **so that** 長期トレンド分析の原本データが欠損なく蓄積される。  
レート制限（150 req/h）を考慮した期間一括エンドポイント優先取得と、冪等な UC Volume 保存を行う Python Ingestion タスクを構築する。

#### 仕様
- 対象 9 ドメイン（活動量・体重/BMI・心拍数・食事・睡眠 v1.2・SpO2・HRV・呼吸数・皮膚温）を HTTPS 経由で取得する
- モード 2 種に対応：① 日次増分（前日〜当日の 2 日分）、② 期間指定バックフィル（`start_date`〜`end_date`、30〜365 日等）
- 期間一括 API（30〜100 日チャンク分割）を優先利用し、HTTP 429 時は `Fitbit-Rate-Limit-Reset` 待機・指数バックオフリトライを行う
- ジョブパラメータ（`start_date`, `end_date`, `domains`）を Pydantic モデルで厳格検証する（SECURITY-05）
- 取得した生 JSON を `/Volumes/fitbit/bronze/raw_landing/{domain}/dt=YYYY-MM-DD/payload.json` へ冪等に保存する

#### TODO
- [ ] `databricks/src/ingestion/schemas.py` にジョブパラメータおよび日付チャンク設定の Pydantic モデルを実装する
- [ ] `databricks/src/ingestion/fitbit_collector.py` に 9 ドメイン取得・チャンク分割・レート制御クライアントを実装する
- [ ] `databricks/src/ingestion/volume_writer.py` に UC Volume への冪等 JSON 書込処理を実装する
- [ ] `databricks/src/ingestion/job_entrypoint.py` に Lakeflow Jobs 実行エントリポイントを実装する
- [ ] `databricks/tests/test_collector.py` および `test_collector_properties.py`（Hypothesis PBT：チャンク分割・日付境界・冪等パス生成）を追加する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-01, FR-03, NFR-01, SECURITY-05/11/15
- `agent/fitbit/client.py` — 既存 4 エンドポイント実装の参照

#### 完了条件
- [ ] 9 ドメインすべての取得・チャンク分割・429 リトライ・UC Volume 冪等書込のユニットテストおよび Hypothesis PBT が通る
- [ ] 不正日付・逆転期間・未対応ドメイン指定時に Pydantic 検証で Fail-Closed となることが確認できる
- [ ] `make lint` および `uv run pytest databricks/tests/` が通る

---

### US-DBX-03: LDP で fitbit.bronze Streaming Tables を構築
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:ldp`
- **タイトル**: `feat: LDP で fitbit.bronze Streaming Tables を構築`

#### 概要
**As** Ryo, **I want** UC Volume に着地した 9 ドメインの Raw JSON を Auto Loader で自動取り込みしてほしい, **so that** スキーマ進化や再処理に耐えられる原本 Bronze テーブル層を維持できる。  
Unity Catalog カタログ `fitbit` 配下の `bronze` スキーマに 9 つの Streaming Tables と LDP パイプライン定義を構築する。

#### 仕様
- Unity Catalog 初期化 SQL（カタログ `fitbit`、スキーマ `bronze`/`silver`/`gold`、Volume `fitbit.bronze.raw_landing`）を整備する
- Auto Loader（`cloud_files` / `format("json")` + `cloudFiles.schemaEvolutionMode`）で 9 ドメインの Raw JSON を Streaming Table（`raw_activities` 等 9 テーブル）へ追記取り込みする
- 各レコードに `ingested_at`（取込日時）と `source_file`（メタデータ）を付与しデータ来歴を保持する（SECURITY-13）
- Serverless LDP 定義 `databricks/resources/fitbit_pipeline.yml` を作成する

#### TODO
- [ ] `databricks/src/pipelines/setup_catalog.sql` に `fitbit` カタログ・3 スキーマ・UC Volume 初期化 DDL を作成する
- [ ] `databricks/src/pipelines/bronze_tables.py` に 9 ドメインの Auto Loader Bronze Streaming Tables を実装する
- [ ] `databricks/resources/fitbit_pipeline.yml` に Serverless LDP パイプライン定義を作成する
- [ ] `databricks/tests/test_bronze_pipeline.py` にスキーマ・メタデータ定義の検証テストを追加する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-04, SECURITY-06/13
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-architecture.drawio` — Bronze 層

#### 完了条件
- [ ] `databricks bundle validate` が `fitbit_pipeline.yml` を含めてエラーなく通る
- [ ] 9 ドメインすべての Bronze Streaming Table 定義が `fitbit.bronze` スキーマをターゲットとしている
- [ ] `make lint` および `uv run pytest databricks/tests/test_bronze_pipeline.py` が通る

---

### US-DBX-04: LDP で fitbit.silver 9 テーブルと品質制約を構築
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:ldp`
- **タイトル**: `feat: LDP で fitbit.silver 9 テーブルと品質制約を構築`

#### 概要
**As** Ryo, **I want** 9 ドメインのネスト JSON を品質検証・重複排除・縦持ち展開してクリーンな Silver テーブルにしてほしい, **so that** 下流の dbt 変換や Genie 集計で異常値や重複による誤計算を防げる。  
LDP Expectations と `explode()` 展開を用いた正規化 Silver テーブル群を `fitbit.silver` に構築する。

#### 仕様
- `fitbit.bronze` から 9 ドメインの Silver テーブル（`silver_activities_daily`, `silver_body_weight`, `silver_heart_rate_daily`, `silver_nutrition_daily`, `silver_sleep_daily`, `silver_spo2_daily`, `silver_hrv_daily`, `silver_breathing_rate_daily`, `silver_skin_temperature_daily`）および縦持ち展開用中間ビュー/テーブル（心拍ゾーン・睡眠ステージ・食事明細）を生成する
- 心拍ゾーン（`heartRateZones[].name` → `zone_key`）および睡眠ステージ（`levels.summary` キー: stages 型 4 種 + classic 型 3 種 → `stage_key`）を `explode()` で縦持ち展開する
- 各 Silver テーブルに LDP Expectations（`metric_date IS NOT NULL`、歩数・カロリー非負、SpO2 `0..100` 等の値域チェック）を設定する
- 同一 `metric_date` / `log_id` の再取込時に最新 `ingested_at` で重複排除し冪等性を保証する

#### TODO
- [ ] `databricks/src/pipelines/transforms.py` に PySpark/純粋変換関数（正規化・`explode`・キー標準化・重複排除）を実装する
- [ ] `databricks/src/pipelines/silver_tables.py` に LDP Expectations 付き Silver テーブル定義を実装する
- [ ] `databricks/tests/test_silver_transforms.py`（モック/ローカルテスト + Hypothesis PBT：キー正規化・重複排除・classic/stages 睡眠両対応）を追加する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-04, NFR-01
- `aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio` — 下流キー契約（`zone_key`, `stage_key`）

#### 完了条件
- [ ] 9 ドメインの正規化変換および `zone_key` / `stage_key`（classic 型含む）抽出テストがすべて通る
- [ ] 同一日付の重複レコード投入時に最新レコードのみ残る重複排除ロジックがテストで検証される
- [ ] `make lint` および `databricks bundle validate` が通る

---

### US-DBX-05: dbt で fitbit.gold の 4 Dimension テーブルを構築
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:dbt`
- **タイトル**: `feat: dbt で fitbit.gold の 4 Dimension テーブルを構築`

#### 概要
**As** Ryo, **I want** 日付・目標履歴(SCD Type 2)・心拍ゾーン・睡眠ステージの共通ディメンションを整備してほしい, **so that** 月別・平日/休日・目標変更前後・日本語名称などあらゆる切り口で集計できる。  
`dbt-databricks` プロジェクトを立ち上げ、`fitbit.gold` に Kimball スタースキーマの 4 Dimension テーブルを構築する。

#### 仕様
- ルート `pyproject.toml` に `dbt-databricks` 依存を追加し、`databricks/dbt/` に dbt プロジェクト（`dbt_project.yml`, `profiles.yml` テンプレート — 認証情報ハードコードなし）を構築する
- `dim_date`: `date_key`（`YYYYMMDD` Smart Key）, `metric_date`, `year`, `quarter`, `month`, `iso_week`, `day_of_week`, `day_name`, `is_weekend`
- `dim_user_goal`: SCD Type 2（`goal_sk`, `user_id`, `target_weight_kg`, `start_weight_kg`, `target_pace_kg_per_week`, `target_daily_steps`, `target_daily_calories_in`, `effective_from`, `effective_to`, `is_current`）
- `dbt seed` による固定マスタ 2 種：`dim_heart_rate_zone`（4 ゾーン + 日本語名・強度レベル）、`dim_sleep_stage`（stages 4 種 + classic 3 種 + 日本語名・回復区分）
- 全モデルに日/英 `COMMENT`・PK 制約・`dbt test`（`unique`, `not_null`, `accepted_values`）を定義する

#### TODO
- [ ] ルート `pyproject.toml` に `dbt-databricks` を追加する
- [ ] `databricks/dbt/dbt_project.yml`・`sources.yml`・`seeds/`（`dim_heart_rate_zone.csv`, `dim_sleep_stage.csv`, `user_goals_seed.csv`）を作成する
- [ ] `databricks/dbt/models/gold/dim_date.sql` および `dim_user_goal.sql` を実装する
- [ ] `databricks/dbt/models/gold/dimensions.yml` にスキーマテスト・PK 制約・日本語/英語 `description`（`persist_docs` 有効化）を定義する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio` — Dimension 4 テーブル定義
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-05

#### 完了条件
- [ ] `dbt parse` がエラー 0 件で完了する
- [ ] 4 Dimension テーブルすべてに `unique` / `not_null` テストおよび日本語/英語ドキュメント（`persist_docs`）が定義されている
- [ ] `profiles.yml` テンプレートにトークン・実ホスト URL がハードコードされていない（SECURITY-09 / SECURITY-12）

---

### US-DBX-06: dbt で fitbit.gold の 4 Fact テーブルとテストを構築
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:dbt`
- **タイトル**: `feat: dbt で fitbit.gold の 4 Fact テーブルとテストを構築`

#### 概要
**As** Ryo, **I want** 全 9 ドメインの日次中心ファクトと詳細ファクトをスタースキーマで整備してほしい, **so that** 正確な粒度と派生指標で健康データを多角的に分析できる。  
`fitbit.silver` から `fitbit.gold` の 4 Fact テーブルと `relationships` 外部キーテストを構築する。

#### 仕様
- `fact_daily_health`（中心ファクト・粒度 1日1行）: `date_key` (PK/FK), `goal_sk` (FK — `metric_date` が `effective_from..effective_to` に該当する有効目標と結合), 全 9 ドメイン主要メジャー、`has_food_log`, `calorie_balance_kcal`（`has_food_log=true` 時のみ算出）, `weight_7d_ma_kg`（7日移動平均）
- `fact_heart_rate_zone_daily`（粒度 1日×ゾーン）: `date_key`, `zone_key`, `minutes`, `calories_out`, `min_bpm`, `max_bpm`
- `fact_sleep_stage_daily`（粒度 1日×ステージ）: `date_key`, `stage_key`, `minutes`, `stage_count`, `ratio_pct`
- `fact_food_log`（明細ファクト・粒度 食事ログ1件）: `food_log_id`, `date_key`, `meal_type`, `food_name`, `calories`, PFC, `fiber_g`, `sodium_mg`, `logged_at`
- 全 Fact モデルに `unique` / `not_null` / `relationships`（Dimension 参照整合性）テストおよび `TABLE`/`COLUMN COMMENT` を付与する

#### TODO
- [ ] `databricks/dbt/models/gold/fact_daily_health.sql` を実装する
- [ ] `databricks/dbt/models/gold/fact_heart_rate_zone_daily.sql`・`fact_sleep_stage_daily.sql`・`fact_food_log.sql` を実装する
- [ ] `databricks/dbt/models/gold/facts.yml` に PK/FK 制約・`relationships` テスト・日本語/英語 `description` を定義する
- [ ] 派生指標ロジック（`calorie_balance_kcal`, `has_food_log`, `weight_7d_ma_kg`）の検証 SQL / テストを追加する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio` — Fact 4 テーブル・カーディナリティ定義
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-05, NFR-01

#### 完了条件
- [ ] `dbt parse` がエラー 0 件で完了する
- [ ] 4 Fact テーブルすべてに Dimension への `relationships` テストおよび `COMMENT` が定義されている
- [ ] `has_food_log = false` の日に `calorie_balance_kcal` が `NULL` となり平均計算を歪めない設計になっている

---

### US-DBX-07: DABs で単一 Lakeflow Workflow DAG を構築
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:workflow`
- **タイトル**: `feat: DABs で単一 Lakeflow Workflow DAG を構築`

#### 概要
**As** Ryo, **I want** Fitbit 収集・LDP・dbt 変換を 1 本の Serverless Lakeflow Workflow で自動実行してほしい, **so that** 毎朝自動で最新データが更新され、バックフィルもパラメータ指定で安全に再実行できる。  
DABs リソース定義を統合し、最小権限・スケジュール実行・手動バックフィルに対応させる。

#### 仕様
- `databricks/resources/fitbit_workflow.yml` に単一 DAG を定義する：
  - `Task 1: ingest_fitbit_data`（Python Task / Serverless — 日次デフォルト + `start_date`/`end_date` パラメータ対応）
  - `Task 2: run_bronze_silver_ldp`（Pipeline Task — Task 1 完了後に実行）
  - `Task 3: run_dbt_gold`（dbt Task — Task 2 完了後に `dbt seed && dbt build` を実行）
- 毎朝 JST（例: `0 0 7 * * ?` `Asia/Tokyo`）のスケジュールを設定する（`dev` ターゲットでは `pause_status: PAUSED` の Fail-Safe 設定）
- ルート `databricks.yml` の `include` を有効化し、カタログ変数を `fitbit` に統一する
- Unity Catalog 最小権限（Genie / Agent 向けロールは `fitbit.gold` の `SELECT` のみ）の GRANT DDL テンプレートを整備する（SECURITY-06）

#### TODO
- [ ] `databricks/resources/fitbit_workflow.yml` に 3 タスク DAG・Serverless 環境・パラメータ・スケジュールを定義する
- [ ] ルート `databricks.yml` の `include` と `catalog: fitbit` を更新する
- [ ] `databricks/src/pipelines/grants.sql` に最小権限 GRANT DDL テンプレートを作成する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-07, NFR-02, SECURITY-06/15
- `databricks.yml` — 既存 DABs 設定

#### 完了条件
- [ ] `databricks bundle validate` が Workflow + LDP 両リソース込みで `Validation OK!` になる
- [ ] `dev` ターゲットでスケジュールがデフォルト停止（Fail-Safe）になっている
- [ ] `databricks.yml` に認証情報や実ホスト URL が含まれない（SECURITY-09 / SECURITY-12）

---

### US-DBX-08: Metric Views・Unity Ontology・Genie 構成を整備
- **種別**: `feat`
- **ラベル**: `databricks`, `layer:semantic-ontology`
- **タイトル**: `feat: Metric Views・Unity Ontology・Genie 構成を整備`

#### 概要
**As** Ryo, **I want** 認定 KPI（Unity Catalog Metric Views）と業務コンテキスト（Unity Ontology: Ontology Manager / Domain / Pages）を整備して Genie で高精度な Text-to-SQL 集計を行いたい, **so that** 日本語で自然言語質問するだけで正確な健康インサイトを得られる。  
Semantic Layer と Context Layer の定義ファイル・DDL・Genie Space 構築ガイドを一式整備する。

#### 仕様
- **Unity Catalog Metric View**（`fitbit.gold.mv_daily_health_kpis`）を定義する：`source: fitbit.gold.fact_daily_health`、`joins: dim_date, dim_user_goal`、Certified Measures（総歩数・日次平均歩数・平均カロリー収支 [食事記録日限定]・最新体重・7日移動平均体重・平均睡眠効率・平均 HRV・食事記録率）および Dimensions
- **Unity Ontology 定義・ガイド**を整備する：
  - **Domain**: `Health & Fitness`（`fitbit.gold` の Fact/Dimension + `mv_daily_health_kpis` を登録）
  - **Pages**: 「カロリー赤字と減量ペース（7,200 kcal ≒ 1kg）」「食事未ログ日（`has_food_log = false`）の除外ルール」「睡眠・HRV・安静時心拍によるリカバリー解釈」「日本語同義語辞書・Related Assets」
  - **Ontology Manager**: 登録手順・Snippets レビュー・継続改善手順
- **Databricks Genie Space** のセットアップ手順・サンプル質問 15 例・検証用 Certified SQL 集を作成する

#### TODO
- [ ] `databricks/semantic/mv_daily_health_kpis.sql`（または YAML 定義 + 作成 SQL）を作成する
- [ ] `databricks/ontology/domain_health_fitness.md` および `databricks/ontology/pages/`（主要 4 業務定義 Page テンプレート）を作成する
- [ ] `databricks/ontology/genie_setup_guide.md`（Ontology Manager 登録・Genie Space 設定・サンプル質問・Certified SQL）を作成する

#### 参照ドキュメント
- `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md` — FR-06
- `aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio` — Metric View スター結合仕様

#### 完了条件
- [ ] Metric View 定義が `fact_daily_health` ⋈ `dim_date` ⋈ `dim_user_goal` の実カラム名と完全一致している
- [ ] Unity Ontology（Domain / Pages / Ontology Manager）および Genie Space のセットアップ手順がそのまま実行可能な形式で揃っている
- [ ] すべての SQL / サンプルに秘匿情報やハードコードホストが含まれない
