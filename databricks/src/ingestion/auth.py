import logging
from typing import Any, Final, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from databricks.src.ingestion.logging_config import (
    configure_ingestion_logger,
    new_correlation_id,
)

FITBIT_TOKEN_URL: Final[str] = "https://api.fitbit.com/oauth2/token"  # noqa: S105 URL でありパスワードではない
DEFAULT_SECRETS_SCOPE: Final[str] = "fitbit-oauth"
DEFAULT_HTTP_TIMEOUT_SECONDS: Final[float] = 30.0

KEY_CLIENT_ID: Final[str] = "client_id"
KEY_CLIENT_SECRET: Final[str] = "client_secret"  # noqa: S105 Secret キー識別子
KEY_ACCESS_TOKEN: Final[str] = "access_token"  # noqa: S105 Secret キー識別子
KEY_REFRESH_TOKEN: Final[str] = "refresh_token"  # noqa: S105 Secret キー識別子

# 9 ドメイン全量収集に必要な Fitbit OAuth2 スコープ一覧
FITBIT_REQUIRED_SCOPES: Final[tuple[str, ...]] = (
    "activity",
    "heartrate",
    "weight",
    "nutrition",
    "sleep",
    "oxygen_saturation",
    "respiratory_rate",
    "temperature",
)


class FitbitAuthError(RuntimeError):
    """Fitbit OAuth2 トークン取得・リフレッシュに失敗した場合の Fail-Closed 例外。"""


class SecretsPersistenceError(RuntimeError):
    """Databricks Secrets の読込または書き戻しに失敗した場合の Fail-Closed 例外。"""


class OAuthCredentials(BaseModel):
    """Fitbit OAuth2 認証情報。文字列化時に機密値を露出させない。"""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1, repr=False)
    access_token: str = Field(min_length=1, repr=False)
    refresh_token: str = Field(min_length=1, repr=False)
    expires_in: int | None = Field(default=None, ge=1)
    scope: str | None = None

    def __repr__(self) -> str:
        return (
            f"OAuthCredentials(client_id={self.client_id!r}, "
            f"expires_in={self.expires_in!r}, scope={self.scope!r}, "
            "secrets='[REDACTED]')"
        )

    def __str__(self) -> str:
        return self.__repr__()


class SecretsBackend(Protocol):
    """シークレット保管バックエンドの抽象契約（本番: Databricks Secrets / テスト: インメモリ）。"""

    def get_secret(self, scope: str, key: str) -> str: ...

    def put_secret(self, scope: str, key: str, value: str) -> None: ...


class DatabricksSecretsBackend:
    """Databricks SDK を用いた Secrets 読込・書き戻し実装。"""

    def __init__(self, workspace_client: Any | None = None) -> None:
        if workspace_client is None:
            from databricks.sdk import WorkspaceClient

            workspace_client = WorkspaceClient()
        self._client: Any = workspace_client

    def get_secret(self, scope: str, key: str) -> str:
        try:
            raw_value: Any = self._client.dbutils.secrets.get(scope=scope, key=key)
        except Exception as exc:
            msg = f"Failed to read secret key '{key}' from scope '{scope}'."
            raise SecretsPersistenceError(msg) from exc

        if not isinstance(raw_value, str) or raw_value.strip() == "":
            msg = f"Secret key '{key}' in scope '{scope}' is empty."
            raise SecretsPersistenceError(msg)
        return raw_value

    def put_secret(self, scope: str, key: str, value: str) -> None:
        if not value:
            msg = f"Refusing to persist empty secret for key '{key}'."
            raise SecretsPersistenceError(msg)
        try:
            self._client.secrets.put_secret(scope=scope, key=key, string_value=value)
        except Exception as exc:
            msg = f"Failed to persist secret key '{key}' to scope '{scope}'."
            raise SecretsPersistenceError(msg) from exc


class FitbitOAuthManager:
    """Fitbit OAuth2 のプロアクティブ更新および Databricks Secrets 自動ローテーション管理。"""

    def __init__(
        self,
        secrets: SecretsBackend,
        scope: str = DEFAULT_SECRETS_SCOPE,
        http_client: httpx.Client | None = None,
        logger: logging.Logger | None = None,
        token_url: str = FITBIT_TOKEN_URL,
    ) -> None:
        if not token_url.startswith("https://"):
            msg = "Token endpoint URL must use HTTPS (SECURITY-01)."
            raise ValueError(msg)
        self._secrets = secrets
        self._scope = scope
        self._http_client = http_client
        self._logger = logger or configure_ingestion_logger()
        self._token_url = token_url

    def load_credentials(self) -> OAuthCredentials:
        """Databricks Secrets から現在の認証情報を読み込む。"""
        client_id = self._secrets.get_secret(self._scope, KEY_CLIENT_ID)
        client_secret = self._secrets.get_secret(self._scope, KEY_CLIENT_SECRET)
        access_token = self._secrets.get_secret(self._scope, KEY_ACCESS_TOKEN)
        refresh_token = self._secrets.get_secret(self._scope, KEY_REFRESH_TOKEN)
        try:
            return OAuthCredentials(
                client_id=client_id,
                client_secret=client_secret,
                access_token=access_token,
                refresh_token=refresh_token,
            )
        except ValidationError as exc:
            msg = "Loaded Fitbit OAuth credentials failed validation."
            raise SecretsPersistenceError(msg) from exc

    def refresh_and_persist(self) -> OAuthCredentials:
        """Fitbit OAuth2 トークンを更新し、新 refresh_token を最優先で Secrets へ書き戻す。"""
        correlation_id = new_correlation_id()
        client_id = self._secrets.get_secret(self._scope, KEY_CLIENT_ID)
        client_secret = self._secrets.get_secret(self._scope, KEY_CLIENT_SECRET)
        current_refresh_token = self._secrets.get_secret(self._scope, KEY_REFRESH_TOKEN)

        response = self._request_token_refresh(
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=current_refresh_token,
            correlation_id=correlation_id,
        )

        credentials = self._parse_token_response(
            response=response,
            client_id=client_id,
            client_secret=client_secret,
            correlation_id=correlation_id,
        )

        # BR-07: Fitbit はリフレッシュ時点で旧 refresh_token を失効させるため、
        # API 収集開始前に必ず refresh_token を最優先で書き戻す。
        try:
            self._secrets.put_secret(self._scope, KEY_REFRESH_TOKEN, credentials.refresh_token)
            self._secrets.put_secret(self._scope, KEY_ACCESS_TOKEN, credentials.access_token)
        except SecretsPersistenceError:
            self._logger.error(
                "Failed to persist rotated OAuth tokens to secrets",
                extra={
                    "correlation_id": correlation_id,
                    "event": "oauth_token_persist",
                    "scope_name": self._scope,
                    "error_code": "SECRETS_PERSIST_FAILED",
                },
            )
            raise
        except Exception as exc:
            self._logger.error(
                "Unexpected error while persisting rotated OAuth tokens",
                extra={
                    "correlation_id": correlation_id,
                    "event": "oauth_token_persist",
                    "scope_name": self._scope,
                    "error_code": "SECRETS_PERSIST_ERROR",
                },
            )
            msg = "Unexpected error while persisting rotated Fitbit OAuth tokens."
            raise SecretsPersistenceError(msg) from exc

        self._logger.info(
            "Fitbit OAuth tokens refreshed and persisted",
            extra={
                "correlation_id": correlation_id,
                "event": "oauth_token_refreshed",
                "scope_name": self._scope,
                "expires_in": credentials.expires_in,
            },
        )
        return credentials

    def _request_token_refresh(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        correlation_id: str,
    ) -> httpx.Response:
        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.Client(timeout=DEFAULT_HTTP_TIMEOUT_SECONDS)
        )
        try:
            return client.post(
                url=self._token_url,
                auth=(client_id, client_secret),
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
        except httpx.HTTPError as exc:
            self._logger.error(
                "Network error during Fitbit OAuth token refresh",
                extra={
                    "correlation_id": correlation_id,
                    "event": "oauth_token_refresh",
                    "scope_name": self._scope,
                    "error_code": "TOKEN_REFRESH_NETWORK_ERROR",
                },
            )
            msg = "Network error while refreshing Fitbit OAuth token."
            raise FitbitAuthError(msg) from exc
        finally:
            if owns_client:
                client.close()

    def _parse_token_response(
        self,
        response: httpx.Response,
        client_id: str,
        client_secret: str,
        correlation_id: str,
    ) -> OAuthCredentials:
        if response.status_code != 200:
            self._logger.error(
                "Fitbit OAuth token refresh returned non-200 status",
                extra={
                    "correlation_id": correlation_id,
                    "event": "oauth_token_refresh",
                    "scope_name": self._scope,
                    "status_code": response.status_code,
                    "error_code": "TOKEN_REFRESH_HTTP_ERROR",
                },
            )
            msg = (
                "Fitbit OAuth token refresh failed "
                f"(HTTP {response.status_code}). Re-authorization may be required."
            )
            raise FitbitAuthError(msg)

        try:
            body: Any = response.json()
        except ValueError as exc:
            msg = "Fitbit OAuth token endpoint returned invalid JSON."
            raise FitbitAuthError(msg) from exc

        if not isinstance(body, dict):
            msg = "Fitbit OAuth token endpoint returned unexpected payload type."
            raise FitbitAuthError(msg)

        try:
            return OAuthCredentials(
                client_id=client_id,
                client_secret=client_secret,
                access_token=str(body.get("access_token", "")),
                refresh_token=str(body.get("refresh_token", "")),
                expires_in=body.get("expires_in"),
                scope=body.get("scope"),
            )
        except ValidationError as exc:
            self._logger.error(
                "Fitbit OAuth token response failed schema validation",
                extra={
                    "correlation_id": correlation_id,
                    "event": "oauth_token_refresh",
                    "scope_name": self._scope,
                    "error_code": "TOKEN_REFRESH_INVALID_PAYLOAD",
                },
            )
            msg = "Fitbit OAuth token response missing required fields."
            raise FitbitAuthError(msg) from exc
