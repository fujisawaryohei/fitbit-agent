# Unit of Work Plan — Databricks Fitbit データ基盤構築

## 生成チェックリスト（Part 2 で生成する必須アーティファクト）

以下の 3 ファイルを `aidlc-docs/inception/application-design/databricks-fitbit-platform/` に作成します：

- [x] **Step 1**: `unit-of-work.md` — ユニット定義・責務・対象ディレクトリ・PR 分割ルール
- [x] **Step 2**: `unit-of-work-dependency.md` — ユニット間依存マトリクス・ビルド/マージ順序・統合テストポイント
- [x] **Step 3**: `unit-of-work-story-map.md` — 8 件の GitHub Issue（US-DBX-01〜08）と各ユニット・PR のトレーサビリティマッピング

---

## Units Decomposition 確認質問

起票済み 8 件の GitHub Issue（1 チケット = 1 PR）と AI-DLC ユニットの対応粒度を確定するため、以下の 2 点について `[Answer]:` の後に選択肢のアルファベットをご記入ください。

---

### Question 1: ユニット分割粒度と 1 チケット = 1 PR の対応
4 つの技術レイヤー（Ingestion / LDP / dbt / Workflow & Semantic-Ontology）と 8 件の Issue をどう対応づけますか？

A) 4 ユニット構成（1 ユニット = 2 チケット = 2 PR）— 各ユニット（技術レイヤー）ごとに Functional Design を 1 回行い、Code Generation は 1 チケット = 1 PR で 2 回に分けて実施する（設計の見通しと PR の小ささを両立・推奨）
B) 8 ユニット構成（1 ユニット = 1 チケット = 1 PR）— US-DBX-01〜08 の 1 件ごとに Functional Design と Code Generation を独立して 8 サイクル回す
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 2: 1 チケット = 1 PR のブランチ・PR 作成タイミング
各チケットの実装開始・PR 作成の進め方はどちらがやりやすいですか？

A) チケット着手前にユーザーがブランチ（例: `feat/dbx-01-fitbit-oauth`）を切ってから実装を開始し、完了後に PR 作成・マージしてから次チケットへ進む（推奨・ブランチが綺麗に分離される）
B) 先に現在の作業ツリーに 1 チケット分を実装し、完了時にブランチ作成・コミット・`gh pr create` コマンドを提示して PR 化してもらう
C) Other (please describe after [Answer]: tag below)

[Answer]: A
