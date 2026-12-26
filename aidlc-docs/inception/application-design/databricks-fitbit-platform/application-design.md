# Application Design — Consolidated Overview（Databricks Fitbit データ基盤）

本ドキュメントは `aidlc-docs/inception/application-design/databricks-fitbit-platform/` 配下の 4 設計書を統合した全体サマリーである。

## 設計ドキュメント一覧
- [components.md](./components.md) — 6 コンポーネントの責務・モジュール構成
- [component-methods.md](./component-methods.md) — 公開メソッドシグネチャ・入出力型・dbt モデル契約
- [services.md](./services.md) — Lakeflow Workflow DAG・OAuth ローテーション・レート制御パターン
- [component-dependency.md](./component-dependency.md) — 依存マトリクス・3 レイヤー間データ契約・データフロー図

## 確定した主要設計判断（Q1〜Q4）
1. **独立 Ingestion クライアント（Q1: A）**: `databricks/src/ingestion/` は既存 `agent/`・`backend/` から完全独立させ、Serverless Job の疎結合・軽量デプロイを実現
2. **追記型 Volume 契約（Q2: A）**: `/Volumes/fitbit/bronze/raw_landing/{domain}/ingested_dt=YYYY-MM-DD/chunk_{start}_{end}_{run_id}.json` + エンベロープ JSON で Auto Loader と完全整合
3. **Git CSV Seed 由来 SCD Type 2（Q3: A）**: `user_goals_seed.csv` から dbt モデルで `goal_sk` / `effective_to` / `is_current` を算出して `dim_user_goal` を再現可能に構築
4. **Silver 層での事前縦持ち展開（Q4: A）**: LDP Silver 層で 9 日次テーブル + 3 縦持ち明細テーブル（心拍ゾーン・睡眠ステージ・食事明細）を展開・品質検証し、dbt Gold 層はスタースキーマ結合と派生指標算出に専念

## 開発運用方針（ユーザー指定）
- **1 チケット = 1 PR**: 起票済み GitHub Issues（US-DBX-01 〜 US-DBX-08、ラベル `databricks`）を 1 チケットずつ PR 単位で実装・レビューする
- **学習支援**: 実装・設計の各段階で、要望に応じてコード解説・Databricks/Kimball パターン解説を提供する

## Security Baseline 準拠検証（Application Design 時点）
- **SECURITY-01**: Fitbit API / Databricks API は HTTPS のみ、Volume/Delta は UC マネージド暗号化
- **SECURITY-03**: `logging_config.py` にトークン・身体実測値 PII 非出力の JSON 構造化ロガーを独立配置
- **SECURITY-05**: `schemas.py` Pydantic 検証 + LDP Expectations + dbt スキーマテストの多層検証
- **SECURITY-06**: `grants.sql` で `fitbit.gold` 読取最小権限を分離
- **SECURITY-09 / 10 / 12**: `FitbitOAuthManager` に Secrets API 書き戻しを集約、認証情報ハードコードゼロ、単一 `pyproject.toml` + `uv.lock`
- **SECURITY-11 / 13 / 15**: 6 コンポーネント責務分離、追記原本 Volume + Bronze Lineage、Secrets 書き戻し優先の Fail-Closed 設計
- **N/A**: SECURITY-02, 04, 07, 08, 14（LB/API Gateway・HTML Web・VPC・新規 HTTP API・クラウド監視基盤はスコープ外）
- **Blocking Security Findings**: None
