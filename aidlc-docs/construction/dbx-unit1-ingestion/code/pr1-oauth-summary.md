# Code Generation Summary — Unit 1 PR #1（`US-DBX-01`: Fitbit OAuth2 & Secrets Rotation）

## 変更・作成ファイル一覧
- Modified: `pyproject.toml` — `[[tool.mypy.overrides]]` のテスト緩和対象に `"databricks.tests.*"` を追加
- Created: `databricks/__init__.py`, `databricks/src/__init__.py`, `databricks/src/ingestion/__init__.py`
- Created: `databricks/src/ingestion/logging_config.py` — 許可キーのみ直列化する JSON 構造化ロガー（トークン・PII 混入を構造的に防止）
- Created: `databricks/src/ingestion/auth.py` — `OAuthCredentials`（`str`/`repr` 秘匿）, `SecretsBackend` Protocol, `DatabricksSecretsBackend`, `FitbitOAuthManager`（プロアクティブ更新 + `refresh_token` 最優先書き戻し + Fail-Closed）
- Created: `databricks/tests/__init__.py`, `databricks/tests/test_auth.py` — ユニットテスト 6 件 + Hypothesis PBT（`BR-PBT-05`）

## Security Baseline 準拠検証（PR #1）
- **SECURITY-01**: `FITBIT_TOKEN_URL` の HTTPS 強制（非 HTTPS を `ValueError` で拒否）
- **SECURITY-03**: `_JsonLogFormatter` で許可キーのみ出力、正常/異常ログともにトークン・シークレット非出力をテスト済み
- **SECURITY-05**: `OAuthCredentials` Pydantic 検証による空トークン・欠落フィールド拒否
- **SECURITY-11 / 12**: 認証・ローテーション責務を `auth.py` に集約、ハードコード認証情報ゼロ、`refresh_token` を最優先で Secrets API へ書き戻し
- **SECURITY-15**: HTTP 401 / ネットワーク障害 / 不正 JSON / Secrets 書き戻し失敗を明示的例外（`FitbitAuthError` / `SecretsPersistenceError`）で Fail-Closed 停止
- **Blocking Security Findings**: None
