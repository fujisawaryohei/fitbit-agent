# Integration Test Instructions — `databricks-vscode-env`

## Purpose
ローカル環境（Databricks CLI / DABs / Databricks Connect / VS Code 拡張機能）と Databricks ワークスペース（OAuth U2M / Serverless Compute）の連携動作を検証する。

## Test Scenarios

### Scenario 1: OAuth U2M 認証状態の確認
```bash
databricks auth describe
```
- **Expected**: `Host` が `https://...` で表示され、認証方式が OAuth U2M（有効）であること

### Scenario 2: DABs 定義（`databricks.yml`）の検証
```bash
databricks bundle validate
```
- **Expected**:
  - `Name: fitbit-agent-databricks`
  - `Target: dev`（デフォルト・Fail-Safe 確認）
  - `Validation OK!` と表示されること（ワークスペースへの変更なし）

### Scenario 3: Databricks Connect（Serverless Compute）疎通確認
```bash
uv run python -c "from databricks.connect import DatabricksSession; spark = DatabricksSession.builder.serverless().getOrCreate(); print(spark.range(3).collect())"
```
- **Expected**: `[Row(id=0), Row(id=1), Row(id=2)]` が出力されること

### Scenario 4: VS Code Databricks 拡張機能の認識確認
1. VS Code でリポジトリルートを開く
2. 左サイドバー **Databricks** パネルを開く
- **Expected**:
  - `Workspace connection` がサインイン済みとして認識されること
  - `Target: dev` および `Serverless` コンピュートが選択できること
  - Python インタープリタとして `./.venv/bin/python`（3.12）が自動選択されていること
