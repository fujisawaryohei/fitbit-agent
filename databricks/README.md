# Databricks × VS Code 開発環境セットアップガイド

`fitbit-agent` リポジトリ内で Databricks（DABs / VS Code 拡張機能 / Databricks Connect / Serverless Compute）を安全に開発するための最小セットアップ手順です。

## 前提条件

- macOS（Homebrew 利用可能）
- VS Code
- `uv`（ルート環境で導入済み）
- 接続先の Databricks ワークスペース（HTTPS URL・Serverless Compute 有効）

---

## 1. Databricks CLI のインストール

公式 Homebrew Tap から Databricks CLI（v0.2xx+）をインストールします（SECURITY-10 / SECURITY-13）。

```bash
brew tap databricks/tap
brew install databricks
databricks --version
```

---

## 2. OAuth U2M ログイン（認証設定）

静的トークン（PAT）ではなく、短命トークンを自動更新する **OAuth U2M**（ブラウザログイン）を使用します（SECURITY-01 / SECURITY-12）。
URL は必ず **`https://`** を指定してください。

```bash
databricks auth login --host https://<your-workspace-host> --profile DEFAULT
```

> 複数ワークスペースを使い分ける場合は `--profile fitbit-dev` のようにプロファイル名を分け、コマンド実行時に `-p fitbit-dev` または `DATABRICKS_CONFIG_PROFILE=fitbit-dev` を指定します。

認証状態の確認：

```bash
databricks auth describe
```

> **重要**: 認証情報はホームディレクトリの `~/.databrickscfg` に保存されます。リポジトリ内にコピー・コミットしないでください（`.gitignore` でも `.databrickscfg` / `.databricks/` を除外済み）。

---

## 3. Python 仮想環境の構築（単一 `pyproject.toml` / Python 3.12）

ルートの `.python-version`（`3.12`）および `pyproject.toml` の `databricks` グループを使用して、`databricks-connect`（Serverless Env v4 互換）を含む単一 `.venv` を構築します。

```bash
# リポジトリルートで実行
uv sync --group databricks
```

依存バージョンのピン留め（`uv.lock`）と脆弱性スキャン（SECURITY-10）：

```bash
uv run pip-audit
```

既存の品質チェック（`ruff` / `mypy` / `oxlint`）が通ることを確認します：

```bash
make lint
```

---

## 4. VS Code のセットアップ

1. リポジトリルート（`fitbit-agent/`）を VS Code で開きます。
2. `.vscode/extensions.json` に記載された推奨拡張機能のインストール通知が表示されたら **「すべてインストール」** を選択します。
   - `databricks.databricks`（Databricks 公式拡張）
   - `ms-python.python` / `ms-python.vscode-pylance` / `ms-python.mypy-type-checker`
   - `ms-toolsai.jupyter`
   - `charliermarsh.ruff`
   - `oxc.oxc-vscode`
3. コマンドパレット（`Cmd + Shift + P`）→ **`Python: Select Interpreter`** で `./.venv/bin/python`（Python 3.12）が選択されていることを確認します。
4. 左サイドバーの **Databricks** アイコンを開き、以下を設定します：
   - **Configuration / Auth**: 手順 2 でログインしたプロファイル（`DEFAULT` 等）を選択
   - **Target**: `dev`（`databricks.yml` のデフォルト・Fail-Safe）
   - **Cluster / Compute**: **Serverless** を選択
   - **Databricks Connect**: 有効化（`.venv` の `databricks-connect` を自動認識）

---

## 5. 動作確認

### 5-1. DABs 定義の検証

```bash
databricks bundle validate
```

エラーなく `Validation OK!` と表示されれば、OAuth 認証および `databricks.yml` の構成は正常です。

### 5-2. Databricks Connect（Serverless）疎通確認

```bash
uv run python -c "from databricks.connect import DatabricksSession; spark = DatabricksSession.builder.serverless().getOrCreate(); print(spark.range(3).collect())"
```

`[Row(id=0), Row(id=1), Row(id=2)]` のように返れば、ローカル VS Code から Serverless Compute への実行・デバッグ準備が完了しています。

---

## 6. 今後の開発ディレクトリ構成（予定）

将来の Fitbit API データ取り込みパイプライン・Genie 連携用コードは `databricks/` 配下に追加する想定です：

```text
fitbit-agent/
├── databricks.yml          # DABs ルート定義（既存アプリは sync.exclude で除外済み）
└── databricks/
    ├── README.md           # 本ドキュメント
    ├── src/                # （今後追加）PySpark / Python スクリプト・Notebook
    └── resources/          # （今後追加）DABs Job / Pipeline YAML（databricks.yml の include を有効化）
```

---

## 7. セキュリティ運用ルール（Security Baseline）

- **通信暗号化（SECURITY-01）**: Databricks ホスト URL は常に `https://` を使用すること。
- **認証・シークレット（SECURITY-12）**: PAT や Fitbit API シークレットをコード・YAML・`.vscode/` に直書きしないこと。Databricks 上で Fitbit API キー等を利用する場合は **Databricks Secrets スコープ**（`dbutils.secrets.get(...)`）を使用すること。
- **環境分離と Fail-Safe（SECURITY-06 / SECURITY-15）**: 日常開発はデフォルトターゲット `dev`（`mode: development`）のみを使用すること。`prod` へのデプロイ時は最小権限を付与した Service Principal（OAuth M2M）と専用プロファイルを使用すること。
- **サプライチェーン管理（SECURITY-10 / SECURITY-13）**: パッケージ追加時は `uv.lock` を更新してコミットし、`uv run pip-audit` で脆弱性を確認すること。
