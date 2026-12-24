# Requirements Document — Databricks VS Code 開発環境構築

## Intent Analysis

| 項目 | 内容 |
|---|---|
| **ユーザーリクエスト** | このプロジェクトで Databricks の開発を実施するため、Databricks を VS Code で開発するための環境を整えたい |
| **リクエスト種別** | Developer Tooling / New Component Setup（Brownfield プロジェクトへの開発環境追加） |
| **スコープ** | Single Component + Workspace Config（`databricks/` サブプロジェクト + `.vscode/` + `.gitignore` + Multi-Root Workspace + セットアップドキュメント） |
| **複雑度** | Simple〜Moderate（既存 `fitbit-agent` 環境との Python バージョン分離、DABs + Databricks Connect + VS Code 拡張の統合、Security Baseline 準拠） |
| **深度レベル** | Standard |

---

## 背景・将来像

本プロジェクト（`fitbit-agent`）において、将来的に以下を実現するための Databricks 開発基盤を VS Code 上に整備する。

- Fitbit API から個人の身体データを取得し、Databricks（Delta Lake / Unity Catalog）へ格納するデータパイプライン（PySpark / SQL / Python スクリプト / Notebook / 定期ジョブ）の開発
- 既存の Fitbit AI エージェント（LangGraph）から Databricks Genie へ A2A 的に連携するためのデータ基盤の整備

今回のスコープは **最小構成の Databricks VS Code 開発環境の構築** とし、アプリケーション本体（Fitbit ETL や Genie 連携ロジック）の実装は後続イテレーションで行う。

---

## 機能要件（Functional Requirements）

### FR-01: 単一 `pyproject.toml` 構成への統合（既存 `uv` 環境活用）
- `pyproject.toml` はリポジトリルートの既存 1 ファイルのみとし、複数作成しないこと
- ルート `pyproject.toml` の dependency group / optional dependency（例: `databricks`）として `databricks-connect` 等を追加し、単一の `uv.lock`・単一の `.venv` で管理すること
- 既存の `ruff` / `mypy` 設定を Databricks 用 Python コードにもそのまま共通適用すること
- Databricks Serverless Compute（Environment Version 4 / `databricks-connect` 17.3.x）と互換性のある **Python 3.12** で統一する（既存 `requires-python = ">=3.11"` 範囲内）

### FR-02: Databricks Asset Bundles（DABs）設定
- `databricks.yml` をリポジトリルートに配置し、Databricks Asset Bundles（DABs）として構成すること（ソース・リソースは `databricks/` 配下に整理）
- ターゲットとして `dev`（デフォルト、`mode: development`）および `prod`（`mode: production`）のテンプレートを定義すること
- Serverless Compute を前提とした構成とし、Classic Cluster ID のハードコードを不要とすること
- ワークスペースホスト URL 等の環境固有値は、`~/.databrickscfg` のプロファイル参照または変数化により安全に外部化すること

### FR-03: VS Code 拡張機能・ワークスペース設定
- `.vscode/extensions.json` に Databricks 開発およびプロジェクト標準ツールに必要な推奨拡張機能を定義すること：
  - `databricks.databricks`（Databricks 公式拡張機能 — DABs 同期・デプロイ・リモート実行・Databricks Connect 連携）
  - `ms-python.python`（Python 拡張機能）
  - `ms-python.vscode-pylance`（Pylance 補完用・型チェックは `mypy` に委譲）
  - `ms-python.mypy-type-checker`（Mypy 型チェック）
  - `ms-toolsai.jupyter`（Notebook `.ipynb` / Python インタラクティブ実行サポート）
  - `charliermarsh.ruff`（プロジェクト標準の Python Linter / Formatter）
  - `oxc.oxc-vscode`（フロントエンド標準の TypeScript / JS Linter `oxlint`）
- `.vscode/settings.json` を整備し、単一ワークスペースのまま VS Code の Databricks 拡張機能・`.venv`・`ruff`・`mypy`・`oxlint` が競合なく動作するようにすること

### FR-04: Databricks Connect + VS Code 拡張機能の統合動作
- 以下の 3 つの開発ワークフローすべてが VS Code から利用可能な構成とすること：
  1. **DABs ベースの開発**: `databricks.yml` による検証（`databricks bundle validate`）・デプロイ（`databricks bundle deploy`）・ジョブ実行
  2. **VS Code Databricks 拡張機能**: ワークスペース同期・ファイル/Notebook のリモート実行・ターゲット切替
  3. **Databricks Connect（Serverless）**: ローカル VS Code からのインタラクティブ実行・ブレークポイントデバッグ

### FR-05: OAuth U2M 認証ワークフロー対応
- 既存の Databricks ワークスペースに対し、ブラウザログインによる **OAuth U2M**（`databricks auth login --host <workspace-url> --profile <profile>`）で接続する手順とプロファイル設定方式を整備すること
- 静的トークン（PAT）をリポジトリ内に一切記述・保存しないこと

### FR-06: Git 管理設定（`.gitignore` 調整）
- ルートの `.gitignore` を更新し、以下を実現すること：
  - チーム共有すべき VS Code 設定ファイル（`.vscode/extensions.json`, `.vscode/settings.json` 等）を Git 管理対象にする
  - 個人の VS Code ローカル設定や Databricks の認証・同期キャッシュ（`.databricks/`, `.databrickscfg`, `databricks/.venv/`, `databricks/.env` 等）を確実に除外する

### FR-07: セットアップ手順ドキュメント
- 開発者が初回セットアップから動作確認まで迷わず実施できるセットアップガイド（例: `databricks/README.md`）を整備すること
- 以下の手順を網羅すること：
  - 前提ツールのインストール（Databricks CLI、`uv`、Python 3.12、VS Code 拡張機能）
  - OAuth U2M ログインとプロファイル設定（`~/.databrickscfg`）
  - `uv sync` による仮想環境構築と VS Code インタープリタ選択
  - VS Code Databricks 拡張機能でのプロジェクト接続・Serverless Compute 選択
  - 接続確認手順（`databricks auth describe`、`databricks bundle validate`、Databricks Connect 疎通確認）

---

## 非機能要件（Non-Functional Requirements）

### NFR-01: 環境分離・互換性
- `databricks/` の依存関係および Python バージョン（3.12）が、既存の `fitbit-agent`（ルート `pyproject.toml`、FastAPI / LangGraph / Next.js）に影響を与えないこと
- 既存のテスト・サーバー起動コマンド（`make server`, `make frontend`, `uv run pytest`）がそのまま動作すること

### NFR-02: 保守性・最小構成の徹底
- Q7 の方針に基づき、不要なサンプルアプリケーションや過剰なタスク定義は含めず、最小限かつ拡張しやすい構成に保つこと
- 将来の Fitbit ETL パイプライン（`databricks/src/`）やジョブ定義（`databricks/resources/`）を追加しやすいディレクトリ構造とすること

---

## セキュリティ要件（Security Baseline Extension 準拠）

Security Baseline 拡張ルールが有効化されているため、本作業に該当するルールを以下の非機能セキュリティ要件として定義する。

### NFR-SEC-01: 通信暗号化の強制（SECURITY-01）
- Databricks ワークスペースへの接続 URL は必ず `https://`（TLS 1.2+）のみを使用し、非暗号化通信を許可しないこと
- 設定テンプレートおよびドキュメント内のホスト例はすべて `https://` 形式で記載すること

### NFR-SEC-02: 最小権限と環境分離（SECURITY-06）
- `databricks/databricks.yml` で `dev` と `prod` ターゲットを明確に分離し、`dev` モードでは開発者個別のワークスペースパス・リソースプレフィックスを使用する設計とすること
- ドキュメントに本番デプロイ時の Service Principal / 最小権限付与の指針を明記すること

### NFR-SEC-03: ハードニング・誤設定防止（SECURITY-09）
- デフォルト認証情報・ダミートークン・実ワークスペース URL（個人情報/組織固有ホスト）をリポジトリにハードコードしないこと
- サポート中の最新バージョン（Python 3.12、Databricks CLI v0.2xx+、`databricks-connect` Serverless 対応版）を使用すること
- 不要なサンプルやデモコードを含めない最小構成とすること

### NFR-SEC-04: ソフトウェアサプライチェーンセキュリティ（SECURITY-10）
- `databricks/pyproject.toml` で依存関係を明示し、`uv.lock` によるバージョンピン留め・チェックサム管理を行うこと
- 公式 PyPI / 公式 Homebrew / 公式 VS Code Marketplace 以外の非公式配布元を利用しないこと
- 依存パッケージの脆弱性チェック手順（例: `uv run pip-audit` 等）をビルド・テスト手順およびドキュメントに含めること

### NFR-SEC-05: セキュア設計原則・ミスユース防止（SECURITY-11）
- 認証情報管理（`~/.databrickscfg` / Databricks Secrets）とプロジェクト設定（`databricks.yml` / `.vscode/`）の関心を明確に分離すること
- 以下のミスユースケースに対する対策を設計・構成に組み込むこと：
  - **ミスユース 1（誤コミット）**: `.databricks/` キャッシュや `.env`・`.databrickscfg` を誤って Git コミットする → `.gitignore` で多層防御
  - **ミスユース 2（本番誤デプロイ）**: 開発中に誤って `prod` ターゲットへ `bundle deploy` する → `dev` を `default: true` に設定し、`prod` は明示指定・個別設定必須とする

### NFR-SEC-06: 認証・認証情報管理（SECURITY-12）
- 静的 PAT ではなく短命トークンを自動更新する **OAuth U2M**（`databricks auth login`）を標準認証方式とすること
- 将来 Fitbit API キー等を Databricks 上で利用する場合はソースコードや YAML に直書きせず、Databricks Secrets スコープを利用する方針をドキュメントに明記すること

### NFR-SEC-07: ソフトウェア整合性検証（SECURITY-13）
- VS Code 拡張機能は公式パブリッシャ ID（`databricks.databricks` 等）で指定すること
- `uv.lock` のハッシュ検証により Python パッケージの改ざんを防止すること

### NFR-SEC-08: Fail-Safe デフォルト（SECURITY-15）
- `databricks/databricks.yml` のデフォルトターゲットは必ず安全な `dev`（`mode: development`）とし、未設定のまま本番環境へ影響が及ばない Fail-Safe 設計とすること
- 未認証状態でコマンドを実行した場合はエラーで安全に停止すること

---

## 想定構成イメージ

### Mermaid 図

```mermaid
flowchart LR
    VSCode["VS Code<br/>(Multi-Root / Extensions)"]
    RootProj["fitbit-agent Root<br/>(.vscode/, .gitignore,<br/>existing Python 3.13 / Next.js)"]
    DbxProj["databricks/ Subproject<br/>(databricks.yml, pyproject.toml,<br/>Python 3.12 .venv)"]
    Auth["Local Auth<br/>(~/.databrickscfg OAuth U2M)"]
    Workspace["Databricks Workspace<br/>(HTTPS / Serverless Compute)"]

    VSCode --> RootProj
    VSCode --> DbxProj
    DbxProj --> Auth
    Auth -->|TLS 1.2+ OAuth U2M| Workspace
    DbxProj -->|DABs deploy / Databricks Connect| Workspace
```

### テキスト代替表現

```text
VS Code (Multi-Root Workspace + Databricks / Python / Jupyter / Ruff 拡張)
├── fitbit-agent Root (.vscode/, .gitignore, 既存 Python 3.13 / Next.js 環境)
└── databricks/ Subproject (databricks.yml, pyproject.toml, Python 3.12 .venv)
      ├── 認証: ~/.databrickscfg (OAuth U2M, Git 対象外)
      └── 接続: Databricks Workspace (HTTPS / Serverless Compute)
            ├── DABs (bundle validate / deploy / run)
            ├── VS Code Databricks 拡張 (sync / remote run)
            └── Databricks Connect (ローカル実行 / デバッグ)
```

---

## 成功基準

- [ ] `databricks/` サブプロジェクトで Python 3.12 の独立 `uv` 環境と `databricks-connect` が構築できること
- [ ] `databricks/databricks.yml` が `databricks bundle validate` で正常検証できること（Serverless・`dev` デフォルト）
- [ ] VS Code で `.vscode/extensions.json` / `.vscode/settings.json` および Multi-Root Workspace により Databricks 拡張機能と Python インタープリタが正しく認識されること
- [ ] `.gitignore` により共有設定は Git 管理され、認証情報・キャッシュ・`.venv` は確実に除外されること
- [ ] OAuth U2M + Serverless Compute でのセットアップ・動作確認手順がドキュメント化されていること
- [ ] 適用可能なすべての Security Baseline ルール（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）を満たしていること
