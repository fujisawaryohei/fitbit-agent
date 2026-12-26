# Code Generation Plan — Unit 1 PR #2（`US-DBX-02` / Issue #24: Fitbit API 9 ドメイン日次取得・バックフィル Ingestion）

> **Single Source of Truth**: 本計画は **PR #2（`feat/24-fitbit-collector` / Issue #24）** の実装ステップを定義する。1 チケット = 1 PR 方針に基づき、PR #1（`feat/23-fitbit-oauth`）の上にスタックして実装する。

## Unit & PR Context
- **Unit**: `dbx-unit1-ingestion`（Unit 1: Fitbit Ingestion & Secrets Rotation）
- **Target Issue**: `#24` (`US-DBX-02`, ラベル: `databricks`, `layer:ingestion`)
- **Worktree / Branch**: `/Users/fujisawaryohei/Development/24-fitbit-collector` (`feat/24-fitbit-collector`, base: `feat/23-fitbit-oauth`)
- **Functional Design**: `aidlc-docs/construction/dbx-unit1-ingestion/functional-design/`

## Execution Steps

- [x] **Step 1**: Pydantic ドメインエンティティ・ジョブパラメータ・エンベロープ契約・エンドポイント仕様実装（FR-01, FR-03, BR-01〜05, SECURITY-05）
  - Target: `databricks/src/ingestion/schemas.py`
- [x] **Step 2**: UC Volume へのパストラバーサル防止付き・アトミック追記書込（`os.replace`）実装（FR-01, BR-05, SECURITY-05/11）
  - Target: `databricks/src/ingestion/volume_writer.py`
- [x] **Step 3**: 9 ドメイン期間一括優先取得・チャンク分割・429 レート制御・エラー分類クライアント実装（FR-01/03, BR-06/08/09/10, SECURITY-01/03/15）
  - Target: `databricks/src/ingestion/fitbit_collector.py`
- [x] **Step 4**: Lakeflow Jobs / CLI 実行エントリポイント実装およびパッケージエクスポート整理（FR-01/02/03, BR-07/08, SECURITY-15）
  - Targets: `databricks/src/ingestion/job_entrypoint.py`, `databricks/src/ingestion/__init__.py`
- [x] **Step 5**: ユニットテスト & Hypothesis プロパティベーステスト（`BR-PBT-01`〜`BR-PBT-04`）実装
  - Targets: `databricks/tests/test_collector.py`, `databricks/tests/test_collector_properties.py`
- [x] **Step 6**: テスト・Lint 検証、PR #2 サマリー作成、チェックボックス & `aidlc-state.md` / `audit.md` 更新、コミット・push・PR 作成
  - Target: `aidlc-docs/construction/dbx-unit1-ingestion/code/pr2-collector-summary.md`
