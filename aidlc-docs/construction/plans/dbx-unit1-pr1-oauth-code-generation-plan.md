# Code Generation Plan — Unit 1 PR #1（`US-DBX-01`: Fitbit OAuth2 トークン管理 & Secrets 自動ローテーション）

> **Single Source of Truth**: 本計画は **PR #1（`feat/dbx-01-fitbit-oauth` / `US-DBX-01`）** の実装ステップを定義する。1 チケット = 1 PR 方針に基づき、PR #2（`US-DBX-02`）とは分離して実装する。

## Unit & PR Context
- **Unit**: `dbx-unit1-ingestion`（Unit 1: Fitbit Ingestion & Secrets Rotation）
- **Target Issue**: `US-DBX-01`（ラベル: `databricks`, `layer:ingestion`）
- **Target Branch**: `feat/dbx-01-fitbit-oauth`
- **Functional Design**: `aidlc-docs/construction/dbx-unit1-ingestion/functional-design/`

## Execution Steps

- [x] **Step 1**: パッケージ初期化 & `pyproject.toml` の `mypy` テストオーバーライド追加（`"databricks.tests.*"`）
  - Targets: `pyproject.toml`, `databricks/__init__.py`, `databricks/src/__init__.py`, `databricks/src/ingestion/__init__.py`
- [x] **Step 2**: トークン・PII 非出力の JSON 構造化ロガー実装（SECURITY-03 / BR-10）
  - Target: `databricks/src/ingestion/logging_config.py`
- [x] **Step 3**: Fitbit OAuth2 プロアクティブ更新 & Databricks Secrets API 自動書き戻し実装（FR-02, BR-06/07/08/10, SECURITY-01/12/15）
  - Target: `databricks/src/ingestion/auth.py`
- [x] **Step 4**: ユニットテスト & Hypothesis PBT（`BR-PBT-05`）実装
  - Targets: `databricks/tests/__init__.py`, `databricks/tests/test_auth.py`
- [x] **Step 5**: PR #1 サマリー作成・チェックボックス更新・`aidlc-state.md` / `audit.md` 更新
  - Target: `aidlc-docs/construction/dbx-unit1-ingestion/code/pr1-oauth-summary.md`
