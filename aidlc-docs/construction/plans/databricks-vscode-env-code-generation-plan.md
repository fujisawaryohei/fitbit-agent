# Code Generation Plan — Databricks VS Code 開発環境構築

> **Single Source of Truth**: 本計画は `databricks-vscode-env` ユニットの Code Generation（Part 2）で実行する全ステップを定義する。各ステップ完了直後に `[x]` を記録すること。

## Unit Context

| 項目 | 内容 |
|---|---|
| **Unit Name** | `databricks-vscode-env` |
| **Project Type** | Brownfield（既存 `fitbit-agent` プロジェクトへの統合） |
| **Workspace Root** | `/Users/fujisawaryohei/Development/fitbit-agent` |
| **要件ドキュメント** | `aidlc-docs/inception/requirements/databricks-vscode-env-requirements.md` |
| **実行計画** | `aidlc-docs/inception/plans/databricks-vscode-env-execution-plan.md` |
| **適用拡張ルール** | Security Baseline（SECURITY-01, 06, 09, 10, 11, 12, 13, 15） |
| **既存環境との統合方針** | 単一ルート `pyproject.toml`・単一 `.venv`・単一 `uv.lock`、既存 `ruff` / `mypy` / `oxlint` / `make lint` と統一 |

## Requirements Traceability

| 要件 ID | 対応ステップ |
|---|---|
| FR-01（単一 `pyproject.toml` 統合・Python 3.12・`databricks-connect`） | Step 2, Step 3 |
| FR-02（ルート `databricks.yml` / DABs / Serverless） | Step 4 |
| FR-03・FR-04（VS Code 拡張・設定 / DABs + 拡張 + Connect 統合） | Step 5, Step 6 |
| FR-05（OAuth U2M 認証ワークフロー） | Step 4, Step 7 |
| FR-06（`.gitignore` 調整） | Step 1 |
| FR-07（セットアップ手順ドキュメント） | Step 7 |
| NFR-01・NFR-02（既存環境非影響・最小構成） | Step 1 〜 Step 7 |
| NFR-SEC-01 〜 08（SECURITY-01, 06, 09, 10, 11, 12, 13, 15） | Step 1 〜 Step 8 |

---

## Execution Steps

- [x] **Step 1: `.gitignore` の更新（既存ファイル編集）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/.gitignore`
  - **Action**: 既存の `.vscode/` 全除外を `.vscode/*` + `!.vscode/extensions.json` + `!.vscode/settings.json` に変更し、チーム共有可能な VS Code 設定を Git 管理対象にする。さらに Databricks 関連の除外パターン（`.databricks/`, `.databrickscfg`）を追加して認証情報・同期キャッシュの誤コミットを防止する。
  - **Traceability**: FR-06, NFR-SEC-05 (SECURITY-11), NFR-SEC-06 (SECURITY-12)

- [x] **Step 2: `.python-version` の作成（新規ファイル作成）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/.python-version`
  - **Action**: `3.12` を記載し、単一 `.venv` を Databricks Serverless Compute（Environment Version 4 / `databricks-connect` 17.3.x）互換の Python 3.12 に揃える（既存 `requires-python = ">=3.11"` 範囲内で FastAPI / LangGraph / Alembic とも互換）。
  - **Traceability**: FR-01, NFR-01, NFR-SEC-03 (SECURITY-09)

- [x] **Step 3: `pyproject.toml` の更新（既存ファイル編集）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/pyproject.toml`
  - **Action**: 既存の依存関係・`[tool.ruff]`・`[tool.mypy]`・`[dependency-groups] dev` をすべて保持したうえで、以下を最小限追記する：
    1. `[dependency-groups]` に `databricks` グループを追加（`"databricks-connect>=17.3.0,<18.0.0; python_version >= '3.12'"`, `"pip-audit>=2.9.0"`）
    2. `[tool.ruff]` に `extend-exclude = [".databricks"]` を追加
    3. `[tool.mypy]` の `exclude` に `"^\\.databricks/"` を追加
    4. `[[tool.mypy.overrides]]` の `ignore_missing_imports = true` 対象に `"databricks.*"`, `"pyspark.*"` を追加（`databricks` グループ未導入環境での `make lint` 回帰防止）
  - **Traceability**: FR-01, NFR-01, NFR-SEC-04 (SECURITY-10)

- [x] **Step 4: `databricks.yml` の作成（新規ファイル作成）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/databricks.yml`
  - **Action**: ルート配置の DABs 定義ファイルを作成する：
    - `bundle.name: fitbit-agent-databricks`
    - `sync.exclude` により既存アプリディレクトリ（`frontend/`, `backend/`, `agent/`, `aidlc-docs/`, `.aidlc-rule-details/`, `.agents/`, `.claude/`, `.vscode/`, `Makefile`, `docker-compose.yml` 等）を同期対象から明示除外し、最小同期範囲（Defense-in-Depth）を確保
    - `variables`（`catalog`, `schema` 等、将来の Fitbit データ格納先向けプレースホルダ。実ホスト URL・認証情報は一切記載しない）
    - `targets.dev`（`mode: development`, `default: true`, ユーザー個別 `root_path`）による Fail-Safe デフォルト構成
    - `targets.prod`（`mode: production`, 明示指定必須・最小権限 Service Principal 指針コメント付き）
    - Serverless Compute 前提（Classic Cluster ID 非記載）
  - **Traceability**: FR-02, FR-05, NFR-SEC-01 (SECURITY-01), NFR-SEC-02 (SECURITY-06), NFR-SEC-03 (SECURITY-09), NFR-SEC-05 (SECURITY-11), NFR-SEC-06 (SECURITY-12), NFR-SEC-08 (SECURITY-15)

- [x] **Step 5: `.vscode/extensions.json` の作成（新規ファイル作成）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/.vscode/extensions.json`
  - **Action**: 公式パブリッシャ ID のみで推奨拡張機能一覧を定義する：
    - `databricks.databricks`
    - `ms-python.python`
    - `ms-python.vscode-pylance`
    - `ms-python.mypy-type-checker`
    - `ms-toolsai.jupyter`
    - `charliermarsh.ruff`
    - `oxc.oxc-vscode`
  - **Traceability**: FR-03, FR-04, NFR-SEC-07 (SECURITY-13)

- [x] **Step 6: `.vscode/settings.json` の作成（新規ファイル作成）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/.vscode/settings.json`
  - **Action**: 単一ワークスペース用の VS Code 共有設定を作成する：
    - `python.defaultInterpreterPath`: `${workspaceFolder}/.venv/bin/python`
    - `python.analysis.typeCheckingMode`: `"off"`（型チェックは `mypy` に統一し二重警告を防止）
    - `[python]` デフォルトフォーマッタに `charliermarsh.ruff`・保存時フォーマット & import 整理を有効化
    - `mypy-type-checker` が `.venv` とルート `pyproject.toml` を参照する設定
    - `files.watcherExclude` / `search.exclude` に `**/.databricks/**` を追加
    - 個人環境依存のパス・ワークスペース URL・プロファイル名は一切含めない
  - **Traceability**: FR-03, FR-04, NFR-01, NFR-SEC-03 (SECURITY-09), NFR-SEC-05 (SECURITY-11)

- [x] **Step 7: `databricks/README.md` の作成（新規ファイル作成）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/databricks/README.md`
  - **Action**: 初回セットアップから疎通確認・セキュリティ運用までを網羅した最小・明瞭なガイドを作成する：
    - 前提ツール導入（Databricks CLI 公式 Homebrew Tap、`uv`、VS Code 推奨拡張機能）
    - OAuth U2M ログイン手順（`https://` 必須、静的 PAT 禁止、`~/.databrickscfg` プロファイル設定）
    - 仮想環境構築（`uv sync --group databricks`）と `uv.lock` ピン留め
    - VS Code Databricks 拡張機能の接続・Serverless Compute 選択・Databricks Connect 有効化
    - 疎通・品質・セキュリティ確認コマンド（`databricks auth describe`, `databricks bundle validate`, Databricks Connect 疎通、`uv run pip-audit`, `make lint`）
    - セキュリティ運用方針（Databricks Secrets による将来の Fitbit API キー管理、`prod` 時の Service Principal 最小権限）
  - **Traceability**: FR-05, FR-07, NFR-02, NFR-SEC-01 〜 NFR-SEC-08

- [x] **Step 8: Code Generation サマリー作成 & Security Baseline 最終検証**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/aidlc-docs/construction/databricks-vscode-env/code/implementation-summary.md`
  - **Action**: 生成・変更ファイル一覧、重複ファイルが存在しないことの確認、および全適用 SECURITY ルール（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）のチェック結果を記録する。
  - **Traceability**: Security Baseline Extension 準拠確認
