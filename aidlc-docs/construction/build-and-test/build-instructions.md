# Build Instructions — `databricks-vscode-env`

## Prerequisites
- **OS**: macOS（Homebrew 利用可能）
- **Package Manager**: `uv`（導入済み）
- **Python**: `3.12`（`.python-version` に従い `uv` が自動管理）
- **Databricks CLI**: `v0.2xx+`（Go 製新版）
- **IDE**: Visual Studio Code

## Build & Setup Steps

### 1. Databricks CLI の確認（未導入・旧版の場合のみインストール）
```bash
databricks --version
# 未導入または 0.18.x 等の旧版の場合:
brew tap databricks/tap && brew install databricks
```

### 2. OAuth U2M ログイン（HTTPS 必須 / SECURITY-01, SECURITY-12）
```bash
# 既存プロファイルの確認（読み取り専用）
databricks auth profiles

# OAuth U2M ログイン（DEFAULT プロファイルを利用する場合）
databricks auth login --host https://<your-workspace-host> --profile DEFAULT
```
※ 別プロファイル名を使う場合は、`databricks.yml` の `targets.dev.workspace.profile` をそのプロファイル名に合わせる。

### 3. 依存パッケージのインストール（単一 `.venv` / `uv.lock` 更新）
```bash
# リポジトリルートで実行
uv sync --group databricks
```

### 4. VS Code 拡張機能のインストールと設定確認
1. VS Code でリポジトリルートを開く
2. `.vscode/extensions.json` の推奨拡張機能（7 種）をインストール
3. `Cmd + Shift + P` → `Python: Select Interpreter` → `./.venv/bin/python`（Python 3.12）を選択
4. サイドバーの **Databricks** 拡張機能で `Target: dev`・`Compute: Serverless` を選択

### 5. Verify Build Success
- **Expected Output**: `uv sync --group databricks` がエラーなく完了し、`uv.lock` に `databricks-connect` 17.3.x と `pip-audit` が記録される
- **Build Artifacts**: `.venv/`（Git 除外）、`uv.lock`（Git 管理対象）

## Troubleshooting
- **VS Code で `Target 'dev' doesn't set workspace.host.` が出る場合**: `~/.databrickscfg` のプロファイル名と `databricks.yml` の `targets.dev.workspace.profile` が一致しているか確認し、`Developer: Reload Window` を実行する
- **Python バージョン不一致エラー**: `uv venv --python 3.12` 後に `uv sync --group databricks` を再実行する
