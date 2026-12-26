# Requirements Clarification Questions — Databricks Fitbit データ基盤構築（Medallion + Genie 対応）

既存の 5 つの Fitbit Tools（`get_steps`, `get_calories_burned`, `get_weight`, `get_heart_rate`, `get_calories_in`）の参照先を将来的に Databricks（および Genie の Text-to-SQL）へ向けるための **Databricks データ基盤** を設計・構築します。

各質問の `[Answer]:` タグの後に、該当する選択肢のアルファベット（A, B, C...）を記入してください。
選択肢に当てはまるものがない場合は、最後の「Other」を選び、`[Answer]:` の後に具体的な内容を記述してください。

---

## Question 1
Databricks へ収集・格納する Fitbit 身体メトリクスの範囲はどれにしますか？

A) 既存 5 ツール相当の 4 ドメイン（活動量: 歩数/消費カロリー/距離/アクティブ時間、体重/BMI/体脂肪、心拍数: 安静時心拍/ゾーン、食事: 摂取カロリー/栄養素）のみ
B) 上記 A に加えて、睡眠・SpO2（血中酸素）・HRV（心拍変動）・呼吸数・皮膚温など Fitbit API で取得可能な主要身体メトリクスを初回からすべて収集する（OAuth スコープ拡張含む）
C) まず既存 4 ドメイン + 睡眠など主要指標を実装しつつ、追加メトリクス（HRV / SpO2 / 呼吸数 等）をプラグイン的に後から追加できる拡張構造で構築する（推奨）
D) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## Question 2
Databricks 側のデータレイヤー設計およびパイプライン実装方式はどれを希望しますか？

A) メダリオンアーキテクチャ（Bronze → Silver → Gold）× DABs Lakeflow Jobs（Python / PySpark タスク）— ローカル Databricks Connect デバッグ・`pytest` 単体テスト・Serverless Jobs すべてと相性が良い（推奨）
B) Lakeflow Declarative Pipelines（旧 Delta Live Tables / DLT）で Bronze → Silver → Gold を宣言的に構築する
C) Silver / Gold の 2 層構成（Raw JSON の Bronze 層を省き、正規化テーブルと集計マートのみ構築）
D) Other (please describe after [Answer]: tag below)

[Answer]: LDPも学びたいため、Lakeflow JobsとLDPどちらも利用する構成を想定。Bronze→SilverまでをLDP。Silver→GoldをLakeflow Jobsで。データの変換にはdbtを利用する形でお願いします。

---

## Question 3
Fitbit OAuth2 トークンの管理・自動更新方式はどれを想定していますか？
（※ Fitbit API はリフレッシュのたびに `refresh_token` がローテーションされ旧トークンが無効になるため、Databricks ジョブからの永続化先が重要になります）

A) Databricks Secrets スコープに `client_id` / `client_secret` / `refresh_token` を保存し、ジョブ実行時のトークン更新時に Databricks Secrets API で `refresh_token` を自動書き戻す（Databricks 単体完結・推奨）
B) AWS Secrets Manager にトークンを集約し、既存の FastAPI アプリと Databricks ジョブの両方から参照・更新する（トークン競合を防止）
C) 既存のローカル PostgreSQL（`users` テーブル）は使わず、まず手動または環境変数/Secrets 経由でトークンを渡す最小方式で検証し、本番運用前にローテーション方式を固める
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 4
データ収集の実行頻度と過去データ（バックフィル）の取り込み要件はどれですか？

A) 日次バッチ（例: 毎朝 JST で前日〜当日分を増分取得・MERGE による冪等更新）+ 初回用の期間指定バックフィル（例: 過去 30〜365 日分の一括取得、レート制限 150 req/h 対応）に対応（推奨）
B) 1 日複数回（例: 1〜3 時間おき）の準リアルタイム増分取得 + 期間指定バックフィルに対応
C) まずは手動・オンデマンド実行（日付/期間パラメータ指定）のみ構築し、定期スケジュールは動作確認後に有効化する
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 5
Unity Catalog のカタログ・スキーマ構成はどうしますか？
（※ お使いの Databricks ワークスペースで新規カタログ作成権限があるか、既存カタログ配下を使うかも含めてご選択ください）

A) 専用カタログ（例: `fitbit_dev` / `fitbit_prod`）を使用し、`bronze` / `silver` / `gold` の 3 スキーマに分離する（推奨・Genie の対象テーブル選定が明確）
B) 既存のカタログ（例: `workspace` や `main` など）配下に `fitbit_bronze` / `fitbit_silver` / `fitbit_gold` スキーマを作成する（カタログ作成権限不要）
C) 1 つのスキーマ（例: `health_data`）内に `bronze_*` / `silver_*` / `gold_*` テーブルをまとめる
D) Other (please describe after [Answer]: tag below)

[Answer]: fitbitカタログのみで良い。その下に、bronze, silver, goldの3スキーマで分離する形で。

---

## Question 6
今回の開発イテレーションのスコープはどこまで含めますか？

A) Databricks データ基盤のみ先行構築（Fitbit 収集ジョブ + Bronze/Silver/Gold テーブル + Genie 向けメタデータ・セットアップガイド）。既存 5 Tools の切替は次のイテレーションで実施
B) Databricks データ基盤 + 既存 5 Tools（`agent/tools/fitbit_tools.py`）の Databricks / Genie 接続切替まで一気通貫で設計・実装する
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 7
Databricks Genie（Text-to-SQL）との連携・精度チューニングはどこまで整備しますか？

A) Gold テーブル（日次健康サマリー・週次集計等）に日本語・英語の明確なテーブル/カラム `COMMENT`・制約を定義し、Genie Space 構築手順（サンプル質問・カスタムインストラクション・代表的な集計 SQL 例）をドキュメント化する（推奨）
B) 上記 A に加えて、Genie Conversation API を Python から呼び出す検証用クライアントコードも含める
C) Delta テーブル構築のみ（Genie 設定は手動で別途実施）
D) Other (please describe after [Answer]: tag below)

[Answer]: セマンティックレイヤとしてメトリクスビューを導入。またコンテキストレイヤーとしてUnity Ontologyを構築する。そのため、Ontlogy Manager、Domain、Pagesも利用想定。

---

## Question 8: Security Extensions
この Fitbit データ基盤構築（個人の健康データ・OAuth2 トークンを取り扱う）において、Security Baseline 拡張ルールを適用しますか？

A) Yes — 適用可能なすべての SECURITY ルールをブロッキング制約として適用する（Databricks Secrets 管理・HTTPS 強制・ログへのトークン/PII 非出力・Unity Catalog 最小権限・入力検証など・推奨）
B) No — 個人開発プロトタイプのため SECURITY 拡張ルールはスキップする
C) Other (please describe after [Answer]: tag below)

[Answer]: A
