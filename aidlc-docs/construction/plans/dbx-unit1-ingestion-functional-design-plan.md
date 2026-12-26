# Functional Design Plan — `dbx-unit1-ingestion`（Unit 1: Fitbit Ingestion & Secrets Rotation）

## 対象スコープ
- **PR #1（US-DBX-01）**: Fitbit OAuth2 トークン管理・Databricks Secrets 自動ローテーション書き戻し・トークン/PII 非出力 JSON 構造化ロガー
- **PR #2（US-DBX-02）**: Fitbit Web API 9 ドメイン収集（期間一括 API・チャンク分割・150 req/h レート制御・429 リトライ）・UC Volume 追記書込・ジョブエントリポイント

## 生成チェックリスト（回答受領後に作成する必須アーティファクト）

`aidlc-docs/construction/dbx-unit1-ingestion/functional-design/` に以下 3 ファイルを作成します：

- [x] **Step 1**: `domain-entities.md` — ドメインエンティティ（`FitbitDomain`, `EndpointSpec`, `OAuthCredentials`, `IngestionJobParams`, `RawPayloadEnvelope`, `IngestionRunSummary`）と状態・制約定義
- [x] **Step 2**: `business-logic-model.md` — OAuth2 ローテーションシーケンス、9 ドメイン期間一括チャンク分割アルゴリズム、429 レート制御フロー、Volume 追記書込フロー
- [x] **Step 3**: `business-rules.md` — バリデーションルール、エラー分類・Fail-Closed ポリシー、ログ秘匿ルール（SECURITY-03/12）、および Hypothesis PBT 検証プロパティ一覧（BR-PBT-01〜05）

---

## Functional Design 確認質問（Unit 1 業務ルール・エラー処理）

Unit 1 の詳細ロジックとエラー境界を確定するため、以下の 3 点について `[Answer]:` の後に選択肢のアルファベットをご記入ください。

---

### Question 1: ドメイン単位エラー時のジョブ継続・停止ポリシー
9 ドメイン収集中に一部ドメインだけエラー（例: 404 データなし / 5xx 一時障害）が発生した場合の挙動はどれにしますか？

A) 404（データ未存在）は正常スキップ、401（認証失効）・Secrets 書き戻し失敗は即座に Fail-Closed 停止、その他ドメイン単位のリトライ超過エラーは失敗ドメインを記録しつつ他ドメイン収集を完了させ最後に非ゼロ終了する（部分成功の最大化＋異常検知・推奨）
B) 404 以外のエラーが発生した瞬間に即座にジョブ全体を中断する（厳格 Fail-Fast）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 2: OAuth2 トークンリフレッシュのタイミング
ジョブ実行時の Fitbit `access_token` / `refresh_token` 更新タイミングはどちらにしますか？

A) プロアクティブ更新 — ジョブ開始時に必ず 1 回リフレッシュを実行し、新 `refresh_token` / `access_token` を即座に Databricks Secrets へ書き戻してから収集を開始する（実行途中の 8 時間切れを防ぎ挙動が単純・推奨）
B) リアクティブ更新 — まず既存 `access_token` でリクエストし、HTTP 401 が返った時だけリフレッシュ＆Secrets 書き戻しを行って再試行する
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 3: バックフィル最大期間と HTTP 429 レート制限待機の上限
バックフィル 1 回の安全ガードと HTTP 429（`Fitbit-Rate-Limit-Reset`）待機上限はどれにしますか？

A) バックフィル最大 365 日、HTTP 429 時は `Fitbit-Rate-Limit-Reset` に従い最大 3,600 秒（1 時間）待機・最大リトライ 3 回（単体テスト時はモック待機で即時完了・推奨）
B) バックフィル最大 90 日、HTTP 429 時は最大 60 秒まで待機し、超過時は安全に失敗させて次回再実行する（Serverless 課金時間を短く抑える）
C) Other (please describe after [Answer]: tag below)

[Answer]: A
