# Functional Design — Domain Entities（`dbx-unit1-ingestion`）

## 1. `FitbitDomain`（列挙型）
Fitbit Web API から収集する 9 つの身体メトリクスドメインを表す列挙型（`StrEnum`）。

| 値 | API バージョン | URL パターン | 1 リクエスト最大日数 (`max_days`) | 備考 |
|---|---|---|---|---|
| `activities` | `1` | `/1/user/-/activities/{resource}/date/{start}/{end}.json` | `365` | Activity Time Series（リソース別・期間一括）。`steps` / `calories` / `distance` / `floors` / `elevation` / `minutesSedentary` / `minutesLightlyActive` / `minutesFairlyActive` / `minutesVeryActive` の 9 リソースを取得し、1 チャンク = 1 エンベロープに統合（`payload` に `activities-<resource>` キー）。404 のリソースは飛ばし、全リソース 404 のときだけ `skipped_404`。API の上限は 1,095 日だが `MAX_BACKFILL_DAYS` で 365 日に抑える。`activityCalories` は上限 30 日のため対象外 |
| `body_weight` | `1` | `/1/user/-/body/log/weight/date/{start}/{end}.json` | `31` | 体重・BMI・体脂肪率（期間一括） |
| `heart_rate` | `1` | `/1/user/-/activities/heart/date/{start}/{end}.json` | `100` | 安静時心拍＋心拍ゾーン配列（期間一括） |
| `nutrition` | `1` | `/1/user/-/foods/log/date/{start}.json` | `1` | 食事明細ログ＋日次栄養サマリー |
| `sleep` | `1.2` | `/1.2/user/-/sleep/date/{start}/{end}.json` | `100` | 睡眠ログ・ステージサマリー（stages/classic 両対応・期間一括） |
| `spo2` | `1` | `/1/user/-/spo2/date/{start}/{end}.json` | `30` | 血中酸素飽和度 avg/min/max（期間一括） |
| `hrv` | `1` | `/1/user/-/hrv/date/{start}/{end}.json` | `30` | 心拍変動 dailyRmssd/deepRmssd（期間一括） |
| `breathing_rate` | `1` | `/1/user/-/br/date/{start}/{end}.json` | `30` | 睡眠中呼吸数（期間一括） |
| `skin_temperature` | `1` | `/1/user/-/temp/skin/date/{start}/{end}.json` | `30` | 皮膚温基準差（期間一括） |

---

## 2. `EndpointSpec`（不変データクラス / Pydantic）
各 `FitbitDomain` の取得仕様を保持する不変エンティティ。
- `domain: FitbitDomain`
- `path_template: str`（`https://api.fitbit.com` 配下のパス）
- `max_days: int`（`>= 1`、`1` の場合は日次単発、`> 1` の場合は期間一括）
- `required_scope: str`

---

## 3. `OAuthCredentials`（機密エンティティ / SECURITY-03, SECURITY-12）
Fitbit OAuth2 認証情報を保持するエンティティ。**`repr=False` およびカスタム `__str__` によりシークレット文字列の偶発的ログ露出を防止する。**
- `client_id: str`（非空）
- `client_secret: str`（非空、`repr=False`）
- `access_token: str`（非空、`repr=False`）
- `refresh_token: str`（非空、`repr=False`）
- `expires_in: int | None`（リフレッシュ応答時の有効秒数）
- `scope: str | None`

---

## 4. `IngestionJobParams`（ジョブ入力パラメータ / SECURITY-05）
Lakeflow Job またはローカル CLI から受け取る実行パラメータ。`ConfigDict(extra="forbid")` で未知引数を拒否する。
- `mode: Literal["daily", "backfill"] = "daily"`
- `start_date: date | None = None`（`backfill` 時は必須）
- `end_date: date | None = None`（`backfill` 時は必須）
- `domains: list[FitbitDomain]`（デフォルト全 9 ドメイン、重複排除）
- `secrets_scope: str = "fitbit-oauth"`（パターン `^[a-zA-Z0-9._-]{1,64}$`）
- `volume_root: str = "/Volumes/fitbit/bronze/raw_landing"`（`..` パストラバーサル禁止）

---

## 5. `RawPayloadEnvelope`（Volume 保存エンベロープ契約）
UC Volume へ書き込む JSON ファイルの統一エンベロープ構造（契約 A）。
- `run_id: str`（UUID hex）
- `domain: FitbitDomain`
- `start_date: str`（`YYYY-MM-DD`）
- `end_date: str`（`YYYY-MM-DD`）
- `ingested_at: str`（UTC ISO 8601）
- `payload: dict[str, Any] | list[Any]`（Fitbit API の生 JSON レスポンス。ほとんどは object だが、SpO2 の期間取得はトップレベルが array。数値・文字列などのスカラーは `INVALID_PAYLOAD_TYPE` で拒否）

---

## 6. `ChunkResult` / `DomainErrorRecord` / `IngestionRunSummary`
実行結果サマリー（ログ・終了コード判定用、身体実測値 PII は含めない）。
- `ChunkResult`: `domain`, `start_date`, `end_date`, `output_path`, `status: Literal["saved", "skipped_404"]`
- `DomainErrorRecord`: `domain`, `start_date`, `end_date`, `error_code`, `message`（トークン・生レスポンス本文非含有）
- `IngestionRunSummary`: `run_id`, `mode`, `started_at`, `finished_at`, `chunks: list[ChunkResult]`, `errors: list[DomainErrorRecord]`
  - 導出プロパティ `has_errors -> bool`（`len(errors) > 0` の場合プロセス終了コード `1`）
