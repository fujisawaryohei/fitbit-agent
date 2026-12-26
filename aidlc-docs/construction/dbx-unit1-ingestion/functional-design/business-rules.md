# Functional Design — Business Rules & PBT Properties（`dbx-unit1-ingestion`）

## 1. バリデーション & 業務ルール

| Rule ID | 内容 | 準拠要件 |
|---|---|---|
| **BR-01** | `mode == "backfill"` では `start_date` と `end_date` を両方必須とし、`start_date <= end_date` を強制する | FR-03, SECURITY-05 |
| **BR-02** | `backfill` の最大日数は **365 日**（`(end_date - start_date).days + 1 <= 365`）とする。超過時は `ValidationError` で拒否（Q3: A） | FR-03, SECURITY-05 |
| **BR-03** | `mode == "daily"` では `start_date` / `end_date` 未指定時に `[today - 1日, today]`（2 日分）を自動解決する | FR-03 |
| **BR-04** | `domains` は `FitbitDomain` 9 種の allowlist のみ許可し、空リストを拒否・重複は順序保持で除去する | FR-01, SECURITY-05 |
| **BR-05** | `volume_root` に `..` を含むパストラバーサルを禁止し、生成ファイルパスが必ず `volume_root` 配下に収まることを保証する | SECURITY-05, SECURITY-11 |
| **BR-06** | 全 Fitbit API リクエストは `https://api.fitbit.com` のみ許可し、非 HTTPS URL を一切使用しない | SECURITY-01 |
| **BR-07** | ジョブ開始時にプロアクティブ OAuth2 リフレッシュを実行し、API 収集前に必ず `refresh_token` → `access_token` の順で Databricks Secrets へ書き戻す（Q2: A） | FR-02, SECURITY-12, SECURITY-15 |
| **BR-08** | HTTP 404 はデータ未存在として正常スキップ、HTTP 401 および Secrets 書き戻し失敗は即座にジョブ全体を Fail-Closed 停止、その他ドメイン単位の失敗は記録しつつ残ドメイン収集を完了させ終了コード `1` とする（Q1: A） | SECURITY-15 |
| **BR-09** | HTTP 429 待機秒数は `Fitbit-Rate-Limit-Reset` を `[1, 3600]` 秒にクランプし、最大リトライ回数は 3 回とする（Q3: A） | FR-03, SECURITY-15 |
| **BR-10** | 構造化 JSON ログは許可キーのみ出力し、`access_token`, `refresh_token`, `client_secret`, および Fitbit 身体実測値（体重・心拍・食事内容等の PII）を一切記録しない | SECURITY-03, SECURITY-12 |

---

## 2. Hypothesis Property-Based Testing（PBT）検証プロパティ

プロジェクトの PBT 拡張ルール（Full Enforcement）に基づき、Unit 1 で以下の不変条件を `hypothesis` で検証する：

| Property ID | 対象関数 / モデル | 不変条件（Invariant） |
|---|---|---|
| **BR-PBT-01** | `split_date_range(start, end, max_days)` | 任意の有効な `start <= end` と `1 <= max_days <= 365` に対して：① 全チャンクの長さが `1..max_days`、② 隣接チャンクが連続（`prev.end + 1日 == next.start`）で重複・欠損ゼロ、③ 先頭チャンク開始 == `start` かつ末尾チャンク終了 == `end` |
| **BR-PBT-02** | `IngestionJobParams` | 任意の逆転期間（`start > end`）または 366 日以上の期間、および `..` を含む `volume_root` は必ず `ValidationError` で拒否される |
| **BR-PBT-03** | `compute_rate_limit_wait(header_val, attempt)` | 任意のヘッダ文字列（数値・負数・超巨大数・非数値・`None`）と試行回数 `0..10` に対し、返却待機秒数は常に `1.0 <= wait <= 3600.0` に収まり例外を投げない |
| **BR-PBT-04** | `VolumeRawWriter.build_output_path(...)` | 任意の有効ドメイン・日付・英数字 `run_id` に対し、返却パスは必ず `base_dir` 配下にあり `.json` で終わり、`domain` と `ingested_dt=` パーティションを含む |
| **BR-PBT-05** | `OAuthCredentials` & `configure_ingestion_logger` | 任意のランダムトークン文字列を含む `OAuthCredentials` に対し、`str()` / `repr()` およびロガー出力 JSON に `client_secret` / `access_token` / `refresh_token` が一切含まれない |
