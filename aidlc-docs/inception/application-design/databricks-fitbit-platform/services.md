# Application Design — Services & Orchestration Patterns

## 1. End-to-End Orchestration Service（Lakeflow Workflow DAG）

単一の DABs Workflow（`fitbit_health_platform_workflow`）が以下の直列 DAG を Serverless Compute 上で制御する：

1. **Task 1 (`ingest_fitbit_data`) — Python Task**
   - 起動時にジョブパラメータ（`mode`, `start_date`, `end_date`, `domains`）を `IngestionJobParams` で検証
   - `FitbitOAuthManager` が `fitbit-oauth` Secrets スコープからトークン取得し、必要時（または実行開始時）にリフレッシュ → 新 `refresh_token` を Secrets API へ即時書き戻し
   - 9 ドメインをチャンク分割取得（150 req/h レート制御＋429 リトライ）し、UC Volume へ追記型 Raw JSON 書込
   - 致命的エラー（認証失効・Secrets 書き戻し失敗）時は非ゼロ終了し、後続タスクを実行しない（Fail-Closed）

2. **Task 2 (`run_bronze_silver_ldp`) — Pipeline Task**（`depends_on: ingest_fitbit_data`）
   - Serverless LDP パイプライン（`fitbit_bronze_silver_pipeline`）をトリガー
   - Auto Loader が Volume 上の新規 JSON ファイルのみ増分検出し、`fitbit.bronze`（9 Streaming Tables）→ `fitbit.silver`（12 Tables + Expectations + 重複排除）を更新

3. **Task 3 (`run_dbt_gold`) — dbt Task**（`depends_on: run_bronze_silver_ldp`）
   - `dbt seed`（固定マスタ & 目標シード反映）→ `dbt build`（Dimension 4 + Fact 4 生成 + `dbt test` 検証 + `COMMENT`/PK/FK 反映）を実行
   - テスト失敗時はジョブ失敗として検知

---

## 2. 認証ローテーション連携パターン（SECURITY-12 / SECURITY-15）

- **原則**: OAuth2 トークン取得・リフレッシュ・Secrets 書き戻しは `FitbitOAuthManager` 1 箇所にカプセル化する（関心分離: SECURITY-11）。
- **耐障害順序**:
  1. Fitbit Token Endpoint から新 `access_token` + 新 `refresh_token` を受領
  2. **API 収集を開始する前に** `put_secret("fitbit-oauth", "refresh_token", new_refresh_token)` を必ず完了させる（収集途中で失敗しても新 `refresh_token` を失わない設計！）
  3. 書き戻しに失敗した場合は即座に例外送出し、後続処理を停止（Fail-Closed）

---

## 3. レート制限 & バックフィル制御パターン

- Fitbit Web API の上限（150 req / hour / user）に対し、各ドメインの最大一括取得日数（1日〜100日）をレジストリ定義し、期間一括 API を優先する。
- HTTP 429 応答時はレスポンスヘッダ `Fitbit-Rate-Limit-Reset` 秒数（上限クランプ付き）を待機して再試行し、指数バックオフと最大リトライ回数を設ける。

---

## 4. Semantic & Context 消費パターン（Genie）

- `fitbit.gold` の Star Schema 更新後、Unity Catalog Metric View（`mv_daily_health_kpis`）はベーステーブルをリアルタイム参照するため追加バッチ不要。
- Databricks Genie は **Metric Views（計算式）** + **Unity Ontology（Domain: `Health & Fitness`, Pages: 業務定義・同義語）** + **Gold テーブル `COMMENT` / PK・FK** を統合参照し、Text-to-SQL を生成する。
