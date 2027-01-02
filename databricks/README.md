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

## 6. ディレクトリ構成

```text
fitbit-agent/
├── databricks.yml                 # DABs ルート定義（databricks/resources/*.yml を include）
└── databricks/
    ├── README.md                  # 本ドキュメント
    ├── src/
    │   ├── ingestion/             # Unit 1: Fitbit API → UC Volume（Raw JSON エンベロープ）
    │   └── pipelines/             # Unit 2: LDP（パイプラインのルート。実行時に sys.path に入る）
    │       ├── setup_catalog.sql  # カタログ・スキーマ・Volume の初期化（初回に 1 回）
    │       ├── bronze_specs.py    # Bronze の定義（PySpark 非依存。CI でテスト）
    │       ├── bronze_tables.py   # Bronze 9 テーブルの LDP 登録
    │       ├── silver_specs.py    # Silver 12 テーブルの定義・Expectations・zone_key / stage_key（唯一の原本）
    │       ├── reference*.py      # Silver の参照実装（純粋な Python。CI の PBT で確かめる）
    │       ├── silver_snapshot.py # 「日付ごとに最新のエンベロープを採用」の Spark 版
    │       └── silver_tables.py   # Silver 12 マテリアライズドビューの LDP 登録
    ├── resources/
    │   └── fitbit_pipeline.yml    # Serverless・triggered の LDP パイプライン
    └── tests/
```

---

## 6-1. LDP パイプライン（Bronze / Silver）の初回セットアップと実行

### (1) カタログ・スキーマ・Volume を作る（初回に 1 回）

ワークスペースの **SQL エディタ** で `databricks/src/pipelines/setup_catalog.sql` の中身を実行します。
`CREATE ... IF NOT EXISTS` だけなので、何度実行しても結果は変わりません。

- 作られるもの: カタログ `fitbit`、スキーマ `fitbit.bronze` / `fitbit.silver` / `fitbit.gold`、Volume `fitbit.bronze.raw_landing`
- カタログの作成には、メタストアでの `CREATE CATALOG` 権限が必要です。ワークスペースに既定のストレージが無い場合は、`CREATE CATALOG` に `MANAGED LOCATION` の指定が必要になります
- スキーマと Volume は DABs で管理しません。development モードではスキーマ名に `dev_<ユーザー名>_` が付き、Unit 1 の書き込み先 `/Volumes/fitbit/bronze/raw_landing` とずれるためです

### (2) 検証・デプロイ・実行

```bash
databricks bundle validate             # fitbit_pipeline が含まれていることを確認
databricks bundle deploy               # dev ターゲット（既定）へデプロイ
databricks bundle run fitbit_pipeline  # パイプラインを 1 回実行（triggered）
```

- Bronze は `fitbit.bronze.raw_<domain>`（9 テーブル）に、Auto Loader で `chunk_*.json` だけを追記取り込みします。Unit 1 の書きかけの一時ファイル `.tmp_fitbit_*.json` は読みません
- 実行後の確認例:

```sql
SELECT domain, count(*) AS files, max(ingested_at) AS latest
FROM fitbit.bronze.raw_activities GROUP BY domain;
```

### (3) Silver の確認

- Silver は `fitbit.silver.silver_*`（12 のマテリアライズドビュー）です。毎回すべての Bronze から計算し直し、日付ごと（activities は日付×リソースごと）に「その日付を取得期間に含む最新のエンベロープ」の行だけを使います。取り直しで Fitbit 側の削除も反映されます
- 体重の `measured_at`、睡眠の `start_time` / `end_time` はタイムゾーンを持たない現地時刻（`TIMESTAMP_NTZ`）です
- 壊れた行は除外（`expect_or_drop`）、怪しい値は警告だけ（`expect`）です。件数はパイプラインのイベントログで見られます

```sql
-- 同じ日付が 1 行だけか（キーの重複が無いか）
SELECT metric_date, count(*) FROM fitbit.silver.silver_activities_daily
GROUP BY metric_date HAVING count(*) > 1;

-- Expectations の結果（除外・警告の件数）
SELECT timestamp, details:flow_progress:data_quality:expectations
FROM event_log(TABLE(fitbit.silver.silver_body_weight))
WHERE event_type = 'flow_progress' AND details:flow_progress:data_quality IS NOT NULL
ORDER BY timestamp DESC;
```

- Spark 側の変換は CI で実行できません。dev 環境で同じ Bronze の行を参照実装（`reference.build_silver_rows`）にも通し、結果が一致することを確かめます（手順は `aidlc-docs/construction/dbx-unit2-ldp/code/pr4-silver-summary.md`）

---

## 7. セキュリティ運用ルール（Security Baseline）

- **通信暗号化（SECURITY-01）**: Databricks ホスト URL は常に `https://` を使用すること。
- **認証・シークレット（SECURITY-12）**: PAT や Fitbit API シークレットをコード・YAML・`.vscode/` に直書きしないこと。Databricks 上で Fitbit API キー等を利用する場合は **Databricks Secrets スコープ**（`dbutils.secrets.get(...)`）を使用すること。
- **環境分離と Fail-Safe（SECURITY-06 / SECURITY-15）**: 日常開発はデフォルトターゲット `dev`（`mode: development`）のみを使用すること。`prod` へのデプロイ時は最小権限を付与した Service Principal（OAuth M2M）と専用プロファイルを使用すること。
- **サプライチェーン管理（SECURITY-10 / SECURITY-13）**: パッケージ追加時は `uv.lock` を更新してコミットし、`uv run pip-audit` で脆弱性を確認すること。
