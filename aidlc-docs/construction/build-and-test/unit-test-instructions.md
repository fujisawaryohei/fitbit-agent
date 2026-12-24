# Unit Test & Lint Regression Instructions — `databricks-vscode-env`

## 目的
Databricks 開発環境の統合（単一 `pyproject.toml`・`.python-version` 3.12）が、既存の `fitbit-agent` の品質チェックおよびユニットテストに悪影響を与えていないことを確認する。

## 1. 品質チェック（Ruff / Mypy / oxlint）
```bash
make lint
```
- **Expected**: `ruff check .`・`ruff format --check .`・`mypy .`・`oxlint` がすべてエラー 0 件で通過すること

## 2. 既存ユニットテスト回帰確認
```bash
uv run pytest agent/tests/ backend/tests/ --ignore=agent/tests/test_planning_tools_llm.py -q
```
- **Expected**: 既存の全ユニットテストが Python 3.12 環境でもそのまま通過すること（0 failures）

## 3. 失敗時の対応
1. エラー内容を確認し、Python 3.12 起因または依存バージョン衝突か切り分ける
2. `pyproject.toml` の制約や `uv.lock` を調整する
3. 上記 1・2 を再実行して全通過を確認する
