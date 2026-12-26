import io
import json
import logging

import httpx
import pytest
import respx
from hypothesis import given, settings
from hypothesis import strategies as st

from databricks.src.ingestion.auth import (
    DEFAULT_SECRETS_SCOPE,
    FITBIT_TOKEN_URL,
    KEY_ACCESS_TOKEN,
    KEY_CLIENT_ID,
    KEY_CLIENT_SECRET,
    KEY_REFRESH_TOKEN,
    FitbitAuthError,
    FitbitOAuthManager,
    OAuthCredentials,
    SecretsPersistenceError,
)
from databricks.src.ingestion.logging_config import _JsonLogFormatter


class InMemorySecretsBackend:
    """テスト用のインメモリ Secrets バックエンド（書込順序も記録）。"""

    def __init__(self, initial: dict[tuple[str, str], str] | None = None) -> None:
        self._store: dict[tuple[str, str], str] = dict(initial or {})
        self.put_calls: list[tuple[str, str, str]] = []
        self.fail_on_key: str | None = None

    def get_secret(self, scope: str, key: str) -> str:
        if (scope, key) not in self._store:
            raise SecretsPersistenceError(f"Missing secret: {scope}/{key}")
        return self._store[(scope, key)]

    def put_secret(self, scope: str, key: str, value: str) -> None:
        if self.fail_on_key == key:
            raise SecretsPersistenceError(f"Simulated write failure on {key}")
        self.put_calls.append((scope, key, value))
        self._store[(scope, key)] = value


def _build_capture_logger() -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    logger = logging.getLogger(f"test_fitbit_auth_{id(stream)}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonLogFormatter())
    logger.addHandler(handler)
    return logger, stream


def _make_initial_secrets() -> InMemorySecretsBackend:
    return InMemorySecretsBackend(
        {
            (DEFAULT_SECRETS_SCOPE, KEY_CLIENT_ID): "fitbit-client-123",
            (DEFAULT_SECRETS_SCOPE, KEY_CLIENT_SECRET): "super-secret-xyz",
            (DEFAULT_SECRETS_SCOPE, KEY_ACCESS_TOKEN): "old-access-token",
            (DEFAULT_SECRETS_SCOPE, KEY_REFRESH_TOKEN): "old-refresh-token",
        }
    )


def test_rejects_non_https_token_url() -> None:
    secrets = _make_initial_secrets()
    with pytest.raises(ValueError, match="HTTPS"):
        FitbitOAuthManager(secrets=secrets, token_url="http://api.fitbit.com/oauth2/token")


def test_refresh_and_persist_writes_refresh_token_before_access_token() -> None:
    secrets = _make_initial_secrets()
    logger, stream = _build_capture_logger()

    with respx.mock:
        respx.post(FITBIT_TOKEN_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "new-access-token-secret",
                    "refresh_token": "new-refresh-token-secret",
                    "expires_in": 28800,
                    "scope": "activity heartrate weight nutrition sleep",
                },
            )
        )
        manager = FitbitOAuthManager(secrets=secrets, logger=logger)
        creds = manager.refresh_and_persist()

    assert creds.access_token == "new-access-token-secret"
    assert creds.refresh_token == "new-refresh-token-secret"
    assert creds.expires_in == 28800

    # BR-07: refresh_token が access_token より先に書き戻されることを保証
    assert [call[1] for call in secrets.put_calls] == [KEY_REFRESH_TOKEN, KEY_ACCESS_TOKEN]
    assert secrets.get_secret(DEFAULT_SECRETS_SCOPE, KEY_REFRESH_TOKEN) == (
        "new-refresh-token-secret"
    )
    assert secrets.get_secret(DEFAULT_SECRETS_SCOPE, KEY_ACCESS_TOKEN) == "new-access-token-secret"

    # SECURITY-03 / SECURITY-12: ログに機密値が一切含まれないこと
    raw_log = stream.getvalue().strip()
    record = json.loads(raw_log)
    assert record["event"] == "oauth_token_refreshed"
    assert record["expires_in"] == 28800
    for forbidden in (
        "super-secret-xyz",
        "old-refresh-token",
        "new-access-token-secret",
        "new-refresh-token-secret",
    ):
        assert forbidden not in raw_log


def test_refresh_http_401_fails_closed_without_writing_secrets() -> None:
    secrets = _make_initial_secrets()
    logger, stream = _build_capture_logger()

    with respx.mock:
        respx.post(FITBIT_TOKEN_URL).mock(
            return_value=httpx.Response(
                401,
                json={"errors": [{"errorType": "invalid_grant", "message": "old-refresh-token"}]},
            )
        )
        manager = FitbitOAuthManager(secrets=secrets, logger=logger)
        with pytest.raises(FitbitAuthError, match="HTTP 401"):
            manager.refresh_and_persist()

    assert secrets.put_calls == []
    raw_log = stream.getvalue().strip()
    record = json.loads(raw_log)
    assert record["error_code"] == "TOKEN_REFRESH_HTTP_ERROR"
    assert record["status_code"] == 401
    assert "old-refresh-token" not in raw_log
    assert "super-secret-xyz" not in raw_log


def test_refresh_network_error_fails_closed() -> None:
    secrets = _make_initial_secrets()
    logger, stream = _build_capture_logger()

    with respx.mock:
        respx.post(FITBIT_TOKEN_URL).mock(side_effect=httpx.ConnectError("connection refused"))
        manager = FitbitOAuthManager(secrets=secrets, logger=logger)
        with pytest.raises(FitbitAuthError, match="Network error"):
            manager.refresh_and_persist()

    assert secrets.put_calls == []
    record = json.loads(stream.getvalue().strip())
    assert record["error_code"] == "TOKEN_REFRESH_NETWORK_ERROR"


def test_secrets_persist_failure_fails_closed() -> None:
    secrets = _make_initial_secrets()
    secrets.fail_on_key = KEY_REFRESH_TOKEN
    logger, stream = _build_capture_logger()

    with respx.mock:
        respx.post(FITBIT_TOKEN_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "access_token": "new-access",
                    "refresh_token": "new-refresh",
                    "expires_in": 28800,
                },
            )
        )
        manager = FitbitOAuthManager(secrets=secrets, logger=logger)
        with pytest.raises(SecretsPersistenceError):
            manager.refresh_and_persist()

    assert secrets.put_calls == []
    raw_log = stream.getvalue().strip()
    assert "new-refresh" not in raw_log
    assert "new-access" not in raw_log


def test_invalid_token_payload_missing_refresh_token_fails_closed() -> None:
    secrets = _make_initial_secrets()

    with respx.mock:
        respx.post(FITBIT_TOKEN_URL).mock(
            return_value=httpx.Response(200, json={"access_token": "only-access"})
        )
        manager = FitbitOAuthManager(secrets=secrets)
        with pytest.raises(FitbitAuthError, match="missing required fields"):
            manager.refresh_and_persist()

    assert secrets.put_calls == []


_SECRET_TOKEN_ST = st.text(
    min_size=12,
    max_size=64,
    alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-",
)


@settings(max_examples=30)
@given(
    client_secret=_SECRET_TOKEN_ST,
    access_token=_SECRET_TOKEN_ST,
    refresh_token=_SECRET_TOKEN_ST,
)
def test_pbt_br_pbt_05_credentials_never_leak_in_str_repr_or_logs(
    client_secret: str,
    access_token: str,
    refresh_token: str,
) -> None:
    """BR-PBT-05: 任意のシークレット文字列が str()/repr() および構造化ログに露出しないこと。"""
    creds = OAuthCredentials(
        client_id="client-public-id",
        client_secret=client_secret,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=28800,
    )
    rendered = f"{creds!r} | {creds!s}"
    assert client_secret not in rendered
    assert access_token not in rendered
    assert refresh_token not in rendered

    logger, stream = _build_capture_logger()
    logger.info(
        "Audit check",
        extra={
            "event": "oauth_check",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "client_secret": client_secret,
        },
    )
    log_output = stream.getvalue()
    assert client_secret not in log_output
    assert access_token not in log_output
    assert refresh_token not in log_output
