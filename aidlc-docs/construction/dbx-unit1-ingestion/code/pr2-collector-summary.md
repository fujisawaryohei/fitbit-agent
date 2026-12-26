# Implementation Summary — Unit 1 PR #2（`US-DBX-02` / Issue #24: Fitbit API 9 ドメイン日次取得・バックフィル Ingestion）

## 実装ファイル一覧
| ファイル | 役割 |
|---|---|
| `databricks/src/ingestion/schemas.py` | 9 ドメイン allowlist (`FitbitDomain`)、`ENDPOINT_SPECS`（期間一括 `max_days` 定義）、`IngestionJobParams`（`extra="forbid"`・逆転/365日超過/パストラバーサル拒否）、`RawPayloadEnvelope`（契約 A）、`ChunkResult` / `DomainErrorRecord` / `IngestionRunSummary` |
| `databricks/src/ingestion/volume_writer.py` | `VolumeRawWriter`（`is_relative_to` パストラバーサル防止 + 一時ファイル経由 `os.replace()` によるアトミック追記保存） |
| `databricks/src/ingestion/fitbit_collector.py` | `split_date_range` / `compute_rate_limit_wait`（`[1.0, 3600.0]` クランプ）/ `FitbitCollector`（HTTPS 強制・404 スキップ・401 即時 Fail-Closed・429/5xx リトライ・他ドメイン継続） |
| `databricks/src/ingestion/job_entrypoint.py` | Lakeflow Jobs / CLI 実行エントリポイント（`parse_job_params` → `FitbitOAuthManager.refresh_and_persist()` → `FitbitCollector.collect()`、終了コード `0/1/2`） |
| `databricks/src/ingestion/__init__.py` | パッケージ公開シンボル整理 |
| `databricks/tests/test_collector.py` | 単体・統合テスト 14 件（9 ドメイン 18 リクエスト日次 / 46 リクエスト 30 日バックフィル / 404 / 401 / 429 / 503 / 入力検証 / アトミック書込 / E2E / ログ非漏洩） |
| `databricks/tests/test_collector_properties.py` | Hypothesis プロパティベーステスト 6 件（`BR-PBT-01`〜`BR-PBT-04`） |
| `databricks/tests/test_activities_timeseries.py` | activities の Activity Time Series 化のテスト 7 件（365 日 = 9 リクエスト / 9 リソースを 1 エンベロープに統合 / 一部 404 は飛ばす / 全 404 は skipped_404 / 404 以外の失敗は保存せずエラー記録 / Hypothesis で「どの期間でもリクエスト数 = リソース数」） |

## 検証結果
- `pytest databricks/tests/ --cov=databricks/src/ingestion`: **27 passed**（Unit 1 合計カバレッジ **83%**、`schemas.py` 93%、`job_entrypoint.py` 93%、`fitbit_collector.py` 83%）
- `ruff check .` / `ruff format --check .` / `mypy .` / `uv lock --check`: 全通過

## Security Baseline Compliance（Unit 1 PR #2）
| Rule | Status | Notes |
|---|---|---|
| `SECURITY-01`（HTTPS 強制） | Compliant | `https://api.fitbit.com` のみ許可（`BR-06`） |
| `SECURITY-03`（ログ・PII マスキング） | Compliant | 許可メタデータキーのみ JSON 出力、トークンおよび身体実測値 PII の非出力をテスト検証済み（`BR-10`） |
| `SECURITY-05`（入力検証・allowlist） | Compliant | Pydantic `extra="forbid"`・9 ドメイン allowlist・365 日上限・`..` パストラバーサル拒否（`BR-01`〜`05`, `BR-PBT-02`） |
| `SECURITY-11`（安全なファイル操作） | Compliant | `Path.resolve().is_relative_to(base_dir)` + `run_id` パターン制約 + `os.replace()` アトミック書込（`BR-PBT-04`） |
| `SECURITY-15`（Fail-Closed） | Compliant | 401 Unauthorized / Secrets 失敗で即時停止、部分ドメイン失敗時は終了コード `1`、不正パラメータ時は終了コード `2`（`BR-08`） |
