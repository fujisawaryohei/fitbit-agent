# Requirements Clarification Questions — Databricks VS Code 開発環境構築

このプロジェクト（`fitbit-agent`）で Databricks を VS Code で開発するための環境を設計・整備するため、以下の質問にご回答ください。

各質問の `[Answer]:` タグの後に、該当する選択肢のアルファベット（A, B, C...）を記入してください。
選択肢に当てはまるものがない場合は、最後の「Other」を選び、`[Answer]:` の後に具体的な内容を記述してください。

---

## Question 1
このプロジェクトにおける Databricks 開発の主な用途・ワークロードは何ですか？

A) PySpark / SQL によるデータパイプライン開発（ETL・Delta Lake・Lakeflow Declarative Pipelines 等）
B) AI / ML 開発（MLflow・Mosaic AI Agent Framework・モデル学習や評価など、既存エージェントとの連携含む）
C) Python スクリプト・Notebook（`.ipynb` / `.py`）でのアドホック分析と定期ジョブ実行
D) 上記の複合（データパイプライン + AI/ML・エージェント開発の両方）
E) Other (please describe after [Answer]: tag below)

[Answer]: A, C, Fitbit APIで自分の身体データをDatabricksに格納し、開発しているFitbit AgentからGenieへA2A的に連携したい

---

## Question 2
VS Code での Databricks 開発方式・プロジェクト構成として、どれを想定していますか？

A) Databricks Asset Bundles（DABs: `databricks.yml`）+ Databricks Connect の両方を構成する（ローカルデバッグと再現可能なデプロイを両立・推奨）
B) Databricks Asset Bundles（DABs: `databricks.yml`）を中心に構成し、VS Code Databricks 拡張機能から同期・デプロイ・リモート実行を行う
C) Databricks Connect を用いたローカル IDE からのインタラクティブ実行・デバッグをメインにする（DABs は使わない）
D) VS Code Databricks 拡張機能によるファイル同期・リモート実行のみを行う（最小構成）
E) Other (please describe after [Answer]: tag below)

[Answer]: A, B, C

---

## Question 3
接続先の Databricks ワークスペースと認証方式の現状はどれに近いですか？

A) すでにワークスペースがあり、OAuth U2M（ブラウザログイン: `databricks auth login`）で接続する（推奨）
B) すでにワークスペースがあり、Personal Access Token (PAT) または Service Principal（OAuth M2M）で接続する
C) Databricks Free Edition を利用する
D) ワークスペース・認証方式は未確定のため、後から接続情報だけ入れれば使えるテンプレートとセットアップ手順を整備したい
E) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 4
Python 仮想環境・パッケージ管理（現在 `uv` + ルート `pyproject.toml` を使用）を Databricks 用にどう構成しますか？
（※ `databricks-connect` は Databricks Runtime の Python マイナーバージョンと一致させる必要があるため、既存環境との兼ね合いが重要になります）

A) `databricks/` サブディレクトリ配下に独立した `pyproject.toml` / 仮想環境（`uv`）を作成し、既存 `fitbit-agent` の依存関係・Python バージョンと分離する（推奨）
B) ルートの既存 `pyproject.toml` に optional dependency / dependency group（例: `databricks`）として統合する
C) ローカルには Databricks CLI と VS Code 拡張機能のみを導入し、Python 実行は Databricks コンピュート上のみで行う
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 5
利用予定の Databricks コンピュート種別・Runtime はどれですか？

A) Serverless Compute（Serverless Notebook / Jobs / Databricks Connect）
B) Classic Compute（All-Purpose Cluster / Job Cluster — 例: DBR 15.4 LTS / Python 3.11、DBR 16.4 LTS / Python 3.12 等）
C) 両方を併用する（開発時は Serverless / All-Purpose、ジョブ実行時は Job Cluster 等）
D) 未定（汎用的なテンプレート設定にし、後から切り替えやすくする）
E) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 6
VS Code 設定ファイル（`.vscode/`）の Git 管理方針はどうしますか？
（※ 現在の `.gitignore` では `.vscode/` 全体が除外対象になっています）

A) `.gitignore` を調整し、チーム共有可能な設定（`.vscode/extensions.json`, `.vscode/settings.json` 等）は Git 管理に含め、個人設定や `.databricks/` 等の認証・キャッシュファイルは除外する（推奨）
B) `.vscode/` は引き続き `.gitignore` で除外したまま、ローカル環境にのみ作成する
C) Dev Container（`.devcontainer/`）も構成し、VS Code + Databricks CLI + Python 環境をコンテナで完全再現できるようにする
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 7
環境構築の成果物として、どの範囲まで整備したいですか？

A) VS Code 拡張機能推奨・設定・Databricks 構成ファイル・セットアップ手順ドキュメントのみ（最小構成）
B) 上記 A + 開発補助設定（`ruff` / `mypy` / `pytest` 連携、`Makefile` タスク、Notebook / SQL サポート設定）
C) 上記 B + 動作確認用のサンプルコード（サンプル Job / Notebook / PySpark 単体テストのひな形）
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 8: Security Extensions
この作業（Databricks 開発環境構築）において、Security Baseline 拡張ルールを適用しますか？
（※ 既存の `aidlc-state.md` では「No（無効）」になっていますが、Databricks 認証情報や `.databrickscfg` / `.env` の取り扱いに関わるため確認します）

A) Yes — すべての SECURITY ルールをブロッキング制約として適用する（認証情報管理・設定ファイルの安全性を厳格にチェックしたい場合に推奨）
B) No — 現在のプロジェクト設定（無効）を維持する
C) Other (please describe after [Answer]: tag below)

[Answer]: A
