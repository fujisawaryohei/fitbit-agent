# Functional Design — Business Logic Model（`dbx-unit1-ingestion`）

## 1. OAuth2 プロアクティブ更新 & Secrets 自動書き戻しフロー（Q2: A / PR #1）

```text
[Job Start]
  1. SecretsBackend.get_secret(scope, client_id / client_secret / refresh_token)
  2. POST https://api.fitbit.com/oauth2/token
     - Basic Auth: (client_id, client_secret)
     - Form Data: grant_type=refresh_token, refresh_token=<current>
     - HTTP != 200 -> 構造化エラーログ（トークン非出力）-> AuthenticationError で即座に Fail-Closed 停止
  3. 応答 JSON から new_access_token / new_refresh_token を抽出・非空検証
  4. 【最優先】SecretsBackend.put_secret(scope, "refresh_token", new_refresh_token)
     - 失敗時 -> SecretsPersistenceError で即座に Fail-Closed 停止（新 refresh_token 喪失防止）
  5. SecretsBackend.put_secret(scope, "access_token", new_access_token)
     - 失敗時 -> SecretsPersistenceError で即座に Fail-Closed 停止
  6. OAuthCredentials を返却し、以降の全 9 ドメイン API 収集へ供給
```

- **ポイント**: Fitbit の `refresh_token` はリフレッシュ成功時点で旧値が即時失効するため、**API 収集を開始する前に新 `refresh_token` の書き戻し完了を必須ゲート** とする。

---

## 2. 対象期間解決 & チャンク分割アルゴリズム（PR #2）

### 2-1. 対象期間解決（`resolve_date_window`）
- `mode == "daily"` の場合:
  - `end_date = today`（JST 基準の実行日、テスト時は注入可能）
  - `start_date = today - timedelta(days=1)`（前日＋当日の 2 日分）
- `mode == "backfill"` の場合:
  - 入力の `start_date` 〜 `end_date` を検証（`start_date <= end_date`、かつ `(end_date - start_date).days + 1 <= 365`）

### 2-2. ドメイン別チャンク分割（`split_date_range`）
各ドメインの `EndpointSpec.max_days` に従い、閉区間 `[start_date, end_date]` を重複・欠損なく分割する：
- `cur = start_date`
- `while cur <= end_date`:
  - `chunk_end = min(cur + timedelta(days=max_days - 1), end_date)`
  - チャンク `(cur, chunk_end)` を追加
  - `cur = chunk_end + timedelta(days=1)`
- 例:
  - `activities` はチャンクごとに 9 リソースを 1 リクエストずつ取得する（リクエスト数 = 9 × チャンク数、チャンクは最大 365 日）
  - `daily`（2 日間）: `activities`(9 リソース × 1) + `nutrition`(2 チャンク、各 1 日) + 7 ドメイン(各 1) → **合計 18 リクエスト**
  - 30 日バックフィル: `activities`(9) + `nutrition`(30) + 7 ドメイン(各 1) → **合計 46 リクエスト**（150 req/h 以内で 1 回完結）
  - 365 日バックフィル（`activities` のみ）: **9 リクエスト**

---

## 3. HTTP 実行・レート制御（429）・エラー分類フロー（Q1: A, Q3: A / PR #2）

各チャンク `(domain, chunk_start, chunk_end)` の取得ループ（最大試行回数 = `1 + max_retries`、デフォルト `max_retries = 3`）：

1. `GET https://api.fitbit.com{path}`（`Authorization: Bearer <access_token>`、HTTPS 強制、タイムアウト 30 秒）
2. ステータスコード分岐：
   - **200 OK**: JSON パース → `dict` 検証 → `VolumeRawWriter.write_raw_payload()` で UC Volume へ追記保存 → `ChunkResult(status="saved")`
   - **404 Not Found**: 対象日に計測データなしとみなし正常スキップ → `ChunkResult(status="skipped_404")`（ログ記録・エラー扱いしない）
   - **401 Unauthorized**: 認証失効（トークン不正/スコープ不足）→ **即座に `AuthenticationError` を送出しジョブ全体を Fail-Closed 停止**
   - **429 Too Many Requests**:
     - リトライ残あり: `Fitbit-Rate-Limit-Reset` ヘッダ（整数秒）を解析（未設定/不正時は指数バックオフ `min(60 * 2**attempt, 3600)`）、上限 **`3,600` 秒** にクランプして `sleep_fn(wait_seconds)` で待機後リトライ
     - リトライ超過: `DomainCollectionError` として失敗ドメインを記録し、次のドメインへ継続
   - **5xx / ネットワーク例外 / タイムアウト**:
     - リトライ残あり: 指数バックオフ `2**attempt` 秒（最大 30 秒）待機後リトライ
     - リトライ超過: `DomainCollectionError` として失敗ドメインを記録し、次のドメインへ継続
   - **その他の 4xx（400 / 403 等）**: リトライせず `DomainCollectionError` として記録し、次のドメインへ継続
3. 全ドメイン完了後、`summary.has_errors == True` なら終了コード `1`（異常検知）、`False` なら終了コード `0` を返す。

---

## 4. UC Volume 追記書込フロー（Q2: A / PR #2）

- 出力パス: `{volume_root}/{domain}/ingested_dt={ingested_date}/chunk_{start_date}_{end_date}_{run_id}.json`
- 書込手順:
  1. パス正規化・`volume_root` 配下への格納チェック（パストラバーサル防止）
  2. 親ディレクトリ自動作成
  3. 同一ディレクトリ内の一時ファイルへ UTF-8 JSON 書込後、`os.replace()` によるアトミック配置（中途半端な壊れた JSON を Auto Loader が読み込む事故を防止！）
