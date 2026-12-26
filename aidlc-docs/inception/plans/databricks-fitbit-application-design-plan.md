# Application Design Plan — Databricks Fitbit データ基盤構築

## 設計生成チェックリスト

以下の 5 つの必須アーティファクトを `aidlc-docs/inception/application-design/databricks-fitbit-platform/` に作成します：

- [x] **Step 1**: `components.md` — コンポーネント一覧・責務境界・インターフェース定義（Ingestion / LDP / dbt / Semantic & Ontology / Workflow）
- [x] **Step 2**: `component-methods.md` — 各コンポーネントのメソッドシグネチャ・入出力型契約（詳細ビジネスルールは後続 Functional Design で定義）
- [x] **Step 3**: `services.md` — オーケストレーションサービスおよびレイヤー間連携パターン（Lakeflow Workflow DAG・OAuth ローテーション制御・レート制御）
- [x] **Step 4**: `component-dependency.md` — コンポーネント依存マトリクス・データ契約（Volume パス規約・Bronze/Silver/Gold スキーマ契約）・データフロー図
- [x] **Step 5**: `application-design.md` — 上記 4 ドキュメントの統合ビューおよび設計整合性・Security Baseline 準拠検証

---

## Application Design 確認質問

コンポーネント境界とレイヤー間データ契約を確定するため、以下の 4 点について `[Answer]:` の後に選択肢のアルファベットをご記入ください。

---

### Question 1: Fitbit 収集クライアントのコンポーネント分離方針
`databricks/src/ingestion/` における Fitbit API クライアントは既存コード（`agent/fitbit/client.py`）とどう関係づけますか？

A) `databricks/src/ingestion/` 内に Databricks Serverless Job 専用の独立クライアントを実装する（既存 `backend/` スキーマへの依存を断ち、デプロイ・パッケージングを軽量かつ疎結合に保つ・推奨）
B) 既存の `agent/fitbit/client.py` を 9 ドメイン対応へ拡張し、FastAPI アプリと Databricks Job の両方から共有インポートする
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 2: UC Volume のファイル保存契約（Ingestion ↔ LDP Auto Loader）
Ingestion タスクが `/Volumes/fitbit/bronze/raw_landing/` へ Raw JSON を書き込む際のファイル配置・冪等方針はどれにしますか？

A) 追記型ファイル（`/{domain}/ingested_dt=YYYY-MM-DD/chunk_{start}_{end}_{run_id}.json`）— 期間一括 API の応答をそのまま保存し、Auto Loader が新規ファイルを確実に 1 回取り込み、重複排除は LDP Silver 層で行う（Auto Loader の標準ベストプラクティス・推奨）
B) 上書き型ファイル（`/{domain}/dt=YYYY-MM-DD/payload.json`）— 1 日 1 ファイルで保存し、同日再取得時はファイルを上書きする（※ Auto Loader の再検知設定が必要）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 3: `dim_user_goal`（SCD Type 2）の入力ソースと履歴生成方式
目標体重・目標歩数などのユーザー目標データ（`dim_user_goal`）はどう管理しますか？

A) `databricks/dbt/seeds/user_goals_seed.csv` に目標履歴（`effective_from`, `target_weight_kg` 等）を Git 管理し、dbt モデルで `effective_to` / `is_current` / `goal_sk` を自動算出して SCD Type 2 を構築する（個人開発で最も再現性が高く管理しやすい・推奨）
B) Databricks 上のソーステーブルに対して `dbt snapshot` を実行し、変更検知で SCD Type 2 を自動生成する
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 4: 縦持ち展開（心拍ゾーン・睡眠ステージ・食事明細）の責務配置
配列/マップの `explode()` 展開は LDP（Silver 層）と dbt（Gold 層）のどちらの責務にしますか？

A) LDP（Silver 層）で 9 ドメイン日次テーブルに加えて縦持ち明細 3 テーブル（`silver_heart_rate_zones`, `silver_sleep_stages`, `silver_food_logs`）まで展開・品質検査し、dbt（Gold 層）はクリーンな SQL JOIN・マスタ結合・派生指標算出に専念する（推奨）
B) Silver 層は 9 ドメインのネスト構造のまま保持し、縦持ち展開（`LATERAL VIEW EXPLODE`）はすべて dbt Gold 層の SQL 側で行う
C) Other (please describe after [Answer]: tag below)

[Answer]: A
