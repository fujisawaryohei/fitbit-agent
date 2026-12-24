# Code Generation Summary — `databricks-vscode-env`

## 変更・作成ファイル一覧

### 既存ファイルの変更（In-Place Modification / 重複ファイルなし）
- `.gitignore` — `.vscode/extensions.json`・`.vscode/settings.json` を Git 管理対象にし、`.databricks/`・`.databrickscfg` を除外追加
- `pyproject.toml` — `[dependency-groups]` に `databricks`（`databricks-connect>=17.3.0,<18.0.0; python_version >= '3.12'`, `pip-audit>=2.9.0`）を追加、`[tool.ruff]`・`[tool.mypy]` に `.databricks` 除外と `databricks.*` / `pyspark.*` の `ignore_missing_imports` を追記（既存設定・`make lint` と完全整合）

### 新規作成ファイル
- `.python-version` — Python 3.12 指定（Databricks Serverless Env v4 / `databricks-connect` 17.3.x 互換）
- `databricks.yml` — ルート配置の DABs 定義（Serverless 前提、`dev` デフォルト、`workspace.profile: DEFAULT` による `~/.databrickscfg` 参照、`prod` 分離、`sync.exclude` による既存アプリ誤同期防止）
- `.vscode/extensions.json` — 公式パブリッシャ 7 拡張（Databricks / Python / Pylance / Mypy / Jupyter / Ruff / oxlint）
- `.vscode/settings.json` — `.venv` インタープリタ・Ruff 自動整形・Mypy 型チェック（Pylance 型チェックオフ）・`.databricks` 除外
- `databricks/README.md` — CLI 導入・OAuth U2M ログイン・`uv sync --group databricks`・VS Code 接続・疎通確認・セキュリティ運用手順

## Security Baseline 準拠検証

| Rule | Status | 検証内容 |
|---|---|---|
| SECURITY-01 | ✅ Compliant | `databricks/README.md`・`databricks.yml` で `https://` のみ使用、非暗号化 URL なし |
| SECURITY-02 | N/A | LB / API Gateway / CDN 等の定義なし |
| SECURITY-03 | N/A | 最小構成の開発環境設定でありデプロイ対象アプリコード未作成 |
| SECURITY-04 | N/A | HTML 配信 Web エンドポイントなし |
| SECURITY-05 | N/A | 新規 API エンドポイント実装なし |
| SECURITY-06 | ✅ Compliant | `databricks.yml` で `dev`（個人ワークスペースパス）と `prod` を分離、本番 Service Principal 最小権限を明記 |
| SECURITY-07 | N/A | クラウドネットワーク（SG / NACL / VPC）定義なし |
| SECURITY-08 | N/A | アプリ層 HTTP コントローラー/ルート実装なし |
| SECURITY-09 | ✅ Compliant | デフォルト認証情報・実ワークスペース URL なし、最新サポート版（Python 3.12 / `databricks-connect` 17.3.x）、不要サンプルなし |
| SECURITY-10 | ✅ Compliant | `pyproject.toml` にバージョン制約 + `pip-audit` を追加、公式 PyPI / Homebrew のみ使用、`uv.lock` 管理手順明記 |
| SECURITY-11 | ✅ Compliant | 認証（`~/.databrickscfg`）と構成（`databricks.yml`）の分離、`.gitignore` + `sync.exclude` による多層防御、`dev` デフォルトによる誤デプロイ防止 |
| SECURITY-12 | ✅ Compliant | OAuth U2M 標準採用、ハードコード認証情報ゼロ、将来の Fitbit API キー向け Databricks Secrets 方針を明記 |
| SECURITY-13 | ✅ Compliant | `.vscode/extensions.json` は公式パブリッシャ ID のみ、Homebrew 公式 Tap / `uv.lock` ハッシュ検証 |
| SECURITY-14 | N/A | 運用監視基盤・アラート設定はスコープ外 |
| SECURITY-15 | ✅ Compliant | `targets.dev.default: true`（`mode: development`）による Fail-Safe Default、未認証時の安全停止 |
