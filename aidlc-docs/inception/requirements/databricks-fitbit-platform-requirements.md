# Requirements Document — Databricks Fitbit データ基盤構築（Medallion × LDP × dbt × Unity Ontology × Genie）

## Intent Analysis

| 項目 | 内容 |
|---|---|
| **ユーザーリクエスト** | 既存 5 つの Fitbit Tools の接続先を将来的に Databricks / Genie へ向ける前提で、Fitbit API の全主要身体メトリクスを収集・格納し、Genie（Text-to-SQL）で集計できる Databricks データ基盤を構築する |
| **リクエスト種別** | New Feature / Data Platform Architecture（Brownfield プロジェクトへの Databricks Lakehouse データ基盤追加） |
| **スコープ** | Multiple Components（Lakeflow Jobs Ingestion + UC Volume + LDP Bronze→Silver + dbt Silver→Gold スタースキーマ + Unity Catalog Metric Views + Unity Ontology + Genie 設定ガイド） |
| **複雑度** | Complex（9 ドメイン API 収集、OAuth2 リフレッシュトークン自動ローテーション、150 req/h レート制御・バックフィル、LDP + dbt ハイブリッド、Star Schema + Metric Views + Unity Ontology、Security Baseline + PBT 適用） |
| **深度レベル** | Comprehensive |

---

## 機能要件（Functional Requirements）

### FR-01: Fitbit API 全主要身体メトリクス収集（9 ドメイン）
以下の 9 ドメインを Fitbit Web API（HTTPS）から収集し、Unity Catalog Volume（`/Volumes/fitbit/bronze/raw_landing/{domain}/dt=YYYY-MM-DD/`）へ Raw JSON として保存すること：

| # | ドメイン | 主な取得メトリクス | 必要 OAuth スコープ |
|---|---|---|---|
| 1 | 活動量（Activities） | 歩数、消費カロリー、距離、アクティブ時間、階層 | `activity` |
| 2 | 体重・体組成（Body Weight） | 体重(kg)、BMI、体脂肪率 | `weight` |
| 3 | 心拍数（Heart Rate） | 安静時心拍数、4 心拍ゾーン滞在分・消費カロリー | `heartrate` |
| 4 | 食事・栄養（Nutrition） | 摂取カロリー、PFC、食物繊維、ナトリウム、食事明細ログ | `nutrition` |
| 5 | 睡眠（Sleep v1.2） | 総睡眠時間、睡眠効率、ステージ別時間/回数（deep/light/rem/wake） | `sleep` |
| 6 | 血中酸素（SpO2） | 日次平均 / 最小 / 最大 SpO2 (%) | `oxygen_saturation` |
| 7 | 心拍変動（HRV） | `dailyRmssd`、`deepRmssd` | `heartrate` |
| 8 | 呼吸数（Breathing Rate） | 睡眠中呼吸数（回/分） | `respiratory_rate` |
| 9 | 皮膚温（Skin Temperature） | 基準値からの相対皮膚温変化（℃） | `temperature` |

### FR-02: Fitbit OAuth2 トークン自動ローテーション（Databricks Secrets）
- Databricks Secrets スコープ `fitbit-oauth` に `client_id` / `client_secret` / `refresh_token` / `access_token` を保管すること
- Lakeflow Jobs 実行時にトークンをリフレッシュし、Fitbit API から返却された新しい `refresh_token`・`access_token` を **Databricks Secrets API（`WorkspaceClient().secrets.put_secret`）** で即座に書き戻すこと
- ローテーション失敗時は安全にジョブを失敗させ（Fail-Closed）、再認証手順をエラーメッセージ（秘匿情報なし）で通知すること

### FR-03: 日次バッチ & 期間指定バックフィル（レート制限対応）
- **日次バッチ**: Lakeflow Workflow スケジュール（毎朝 JST、例: 07:00 JST）で前日〜当日分（2 日分）を増分取得すること
- **バックフィル**: パラメータ（`start_date`, `end_date` — 例: 過去 30〜365 日）を指定して過去分を一括取得できること
- **レート制限対策（150 req/h）**: 期間一括エンドポイント（Time Series / Date Range API）を優先利用し、HTTP 429 応答時は `Fitbit-Rate-Limit-Reset` ヘッダに基づく待機・指数バックオフリトライを行うこと

### FR-04: Bronze → Silver パイプライン（Lakeflow Declarative Pipelines / LDP）
- Unity Catalog カタログ **`fitbit`** の下に `bronze` / `silver` / `gold` の 3 スキーマを構成すること
- **`fitbit.bronze`**: Auto Loader（`cloud_files`）による Streaming Tables として、UC Volume に着地した Raw JSON を追記取り込み（`ingested_at`, `source_file` 付与、スキーマ進化対応）すること
- **`fitbit.silver`**: LDP により 9 ドメインの正規化テーブル（`silver_activities_daily`, `silver_body_weight`, `silver_heart_rate_daily`, `silver_nutrition_daily`, `silver_sleep_daily`, `silver_spo2_daily`, `silver_hrv_daily`, `silver_breathing_rate_daily`, `silver_skin_temperature_daily`）を生成すること
- **LDP Expectations**: 各 Silver テーブルにデータ品質制約（`metric_date IS NOT NULL`、非負値チェック、妥当レンジチェック等）と `metric_date` 単位の重複排除を実装すること

### FR-05: Silver → Gold スタースキーマ変換（Lakeflow Jobs × dbt）
- Lakeflow Jobs の dbt タスク（`dbt-databricks`）で `dbt build`（変換 + `dbt test` + `COMMENT` / PK・FK 制約反映）を実行すること
- **`fitbit.gold`** に以下の **Star Schema（Dimension 4 + Fact 4）** を構築すること（詳細 ER 図: [databricks-fitbit-gold-er.drawio](file:///Users/fujisawaryohei/Development/fitbit-agent/aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio)）：
  - **Dimensions**:
    - `dim_date`（共通カレンダー軸: `date_key`, `metric_date`, `year`, `quarter`, `month`, `iso_week`, `day_of_week`, `day_name`, `is_weekend`）
    - `dim_user_goal`（SCD Type 2 目標管理: `goal_sk`, `user_id`, `target_weight_kg`, `start_weight_kg`, `target_pace_kg_per_week`, `target_daily_steps`, `target_daily_calories_in`, `effective_from`, `effective_to`, `is_current`）
    - `dim_heart_rate_zone`（心拍ゾーンマスタ: `zone_key`, `zone_name`, `zone_name_ja`, `intensity_level`, `min_hr_pct`, `max_hr_pct`）
    - `dim_sleep_stage`（睡眠ステージマスタ: `stage_key`, `stage_name`, `stage_name_ja`, `recovery_category`）
  - **Facts**:
    - `fact_daily_health`（中心ファクト・粒度 1日1行: `date_key`, `goal_sk`, 全 9 ドメイン主要メジャー、派生指標 `calorie_balance_kcal`, `weight_7d_ma_kg`, `has_food_log`）
    - `fact_heart_rate_zone_daily`（粒度 1日×心拍ゾーン: `date_key`, `zone_key`, `minutes`, `calories_out`, `min_bpm`, `max_bpm`）
    - `fact_sleep_stage_daily`（粒度 1日×睡眠ステージ: `date_key`, `stage_key`, `minutes`, `stage_count`, `ratio_pct`）
    - `fact_food_log`（明細ファクト・粒度 食事ログ1件: `food_log_id`, `date_key`, `meal_type`, `food_name`, `calories`, PFC, `fiber_g`, `sodium_mg`, `logged_at`）

### FR-06: Semantic Layer（Unity Catalog Metric Views）& Context Layer（Unity Ontology）
- **Unity Catalog Metric Views**（`fitbit.gold.mv_daily_health_kpis` 等）を定義し、`fact_daily_health` ⋈ `dim_date` ⋈ `dim_user_goal` のスタースキーマ結合上で認定 KPI（平均歩数・日次カロリー収支・7日移動平均体重・睡眠効率・HRV・食事記録率等）とディメンションを一元管理すること
- **Unity Ontology**（**Ontology Manager** / **Domain: Health & Fitness** / **Pages**）の定義テンプレートおよび設定ガイドを整備すること：
  - **Domain**: `Health & Fitness`（`fitbit.gold` の Fact/Dimension + Metric Views を登録）
  - **Pages**: 「カロリー赤字の定義（7,200 kcal ≒ 1kg）」「食事未ログ日（`has_food_log = false`）の集計除外ルール」「リカバリー指標の解釈」「日本語同義語と Related Assets」を構造化ドキュメント化
- **Databricks Genie Space** のセットアップ手順・サンプル質問集・認定 SQL 例を整備すること

### FR-07: 単一 Lakeflow Workflow オーケストレーション（DABs）
- ルートの `databricks.yml` から `databricks/resources/*.yml` をインクルードし、単一の **Lakeflow Workflow DAG**（`Task 1: Ingest Python Job` → `Task 2: LDP Bronze→Silver` → `Task 3: dbt Silver→Gold`）を Serverless Compute 上でデプロイ・実行できること

### FR-08: スコープ境界
- 本イテレーションのスコープは **Databricks データ基盤（収集〜LDP〜dbt〜Metric Views〜Unity Ontology〜Genie ガイド）の構築** とする
- 既存の 5 つの Fitbit Tools（`agent/tools/fitbit_tools.py`）の接続先を Databricks / Genie Conversation API へ切り替える実装は次イテレーションとする

---

## 非機能要件（Non-Functional Requirements）

### NFR-01: 冪等性・再現性・テスト品質（PBT 準拠）
- Ingestion / LDP / dbt の全層が同一日付の再実行に対して冪等であること
- Ingestion の日付チャンク分割・レート制限計算・JSON パース純粋関数に対して `pytest` + `hypothesis`（PBT）テストを実装すること
- dbt モデルに対し `not_null`, `unique`, `relationships`, `accepted_values` テストを実装すること
- 既存の `make lint`（`ruff` / `mypy --strict`）に準拠すること

### NFR-02: コスト・パフォーマンス（Serverless Compute）
- すべての Jobs / LDP / dbt 実行は Serverless Compute を使用し、アイドルクラスタ課金を発生させないこと

---

## セキュリティ要件（Security Baseline Extension 準拠）

| Rule | 適用要件 |
|---|---|
| **SECURITY-01** | Fitbit API / Databricks API は HTTPS (TLS 1.2+) のみ。Unity Catalog Volume / Delta テーブルはマネージド暗号化（Encryption at Rest）を利用 |
| **SECURITY-03** | Ingestion Python コードに JSON 構造化ロガーを実装（`timestamp`, `correlation_id`, `level`, `event`, `message`）。**OAuth トークンおよび個人の身体実測値（体重・心拍・食事詳細等の PII）は一切ログに出力しない**（日付・ドメイン名・件数のみ記録） |
| **SECURITY-05** | ジョブパラメータ（`start_date`, `end_date`, `domains`）および Fitbit API レスポンスを Pydantic スキーマで厳格検証。SQL はパラメータ化または dbt マクロで安全に生成 |
| **SECURITY-06** | Unity Catalog スキーマ権限を最小権限分離（Genie / Agent 読取は `fitbit.gold` のみ許可し、`bronze` / `silver` / `fitbit-oauth` Secrets への直接アクセスを付与しない） |
| **SECURITY-09** | デフォルト認証情報・ダミートークンのハードコード禁止。サポート中の最新 Serverless 環境 / `dbt-databricks` を使用 |
| **SECURITY-10** | 依存パッケージはルート `pyproject.toml` + `uv.lock` でピン留めし、`uv run pip-audit` で脆弱性検証 |
| **SECURITY-11** | OAuth 認証クライアント・Fitbit API 取得・Volume 書込・変換ロジックをモジュール分離。レート制限超過・トークン競合・欠損日のミスユース対策を組み込む |
| **SECURITY-12** | Databricks Secrets スコープ `fitbit-oauth` + Secrets API ローテーション書き戻しにより、コード・YAML・環境変数へのトークン直書きを禁止 |
| **SECURITY-13** | 安全な JSON / Delta シリアライズのみ使用（`pickle` 禁止）。Bronze Raw JSON 原本保持と Unity Catalog Lineage によりデータ改ざん・来歴を監査可能にする |
| **SECURITY-15** | 全外部 HTTP / Secrets / ファイル I/O に明示的例外処理とリソース解放を実装。HTTP 401/429/5xx および Secrets 書戻し失敗時は Fail-Closed で安全停止 |

---

## 参照資料（構成図・ER 図）

- **全体アーキテクチャ構成図（Draw.io）**: [databricks-fitbit-platform-architecture.drawio](file:///Users/fujisawaryohei/Development/fitbit-agent/aidlc-docs/inception/requirements/databricks-fitbit-platform-architecture.drawio)
- **Gold 層スタースキーマ ER 図（Draw.io）**: [databricks-fitbit-gold-er.drawio](file:///Users/fujisawaryohei/Development/fitbit-agent/aidlc-docs/inception/requirements/databricks-fitbit-gold-er.drawio)
- **インタラクティブ構成図 & 解説 HTML（Canvas タブ切替付き）**: [databricks-fitbit-platform-architecture.html](file:///Users/fujisawaryohei/Development/fitbit-agent/aidlc-docs/inception/requirements/databricks-fitbit-platform-architecture.html)

---

## 成功基準

- [ ] Fitbit API 9 ドメインを日次増分および期間指定バックフィルで UC Volume へ収集できること
- [ ] Databricks Secrets による OAuth2 `refresh_token` 自動ローテーション書き戻しが動作すること
- [ ] LDP パイプラインで `fitbit.bronze` → `fitbit.silver`（9 テーブル + Expectations）が構築できること
- [ ] Lakeflow Jobs × dbt で `fitbit.gold` スタースキーマ（Dimension 4 + Fact 4 + `dbt test` + `COMMENT`）が構築できること
- [ ] Unity Catalog Metric View（`mv_daily_health_kpis`）と Unity Ontology（Domain / Pages / Ontology Manager）および Genie Space 構築ガイドが整備されていること
- [ ] 全適用 Security Baseline ルールおよび Hypothesis PBT テスト・`make lint` を満たしていること
