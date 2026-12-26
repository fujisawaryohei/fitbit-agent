import io
import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from databricks.src.ingestion.auth import (
    KEY_ACCESS_TOKEN,
    KEY_CLIENT_ID,
    KEY_CLIENT_SECRET,
    KEY_REFRESH_TOKEN,
    FitbitAuthError,
)
from databricks.src.ingestion.fitbit_collector import FitbitCollector
from databricks.src.ingestion.job_entrypoint import main, parse_job_params, run_ingestion
from databricks.src.ingestion.logging_config import _JsonLogFormatter
from databricks.src.ingestion.schemas import FitbitDomain, IngestionJobParams
from databricks.src.ingestion.volume_writer import VolumeRawWriter


class InMemorySecretsBackend:
    """テスト用のインメモリ SecretsBackend。"""

    def __init__(self, initial: dict[tuple[str, str], str]) -> None:
        self.store: dict[tuple[str, str], str] = dict(initial)
        self.put_history: list[tuple[str, str, str]] = []

    def get_secret(self, scope: str, key: str) -> str:
        return self.store[(scope, key)]

    def put_secret(self, scope: str, key: str, value: str) -> None:
        self.put_history.append((scope, key, value))
        self.store[(scope, key)] = value


def _make_captured_logger(name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonLogFormatter())
    logger.addHandler(handler)
    return logger, stream


def test_daily_mode_collects_all_9_domains_with_expected_18_requests_and_envelopes(
    tmp_path: Path,
) -> None:
    requested_paths: list[str] = []
    auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        auth_headers.append(request.headers["Authorization"])
        return httpx.Response(200, json={"path": request.url.path, "ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    writer = VolumeRawWriter(volume_root=tmp_path)
    collector = FitbitCollector(
        access_token="token-daily-xyz",
        writer=writer,
        http_client=client,
        sleep_fn=lambda _: None,
    )

    params = IngestionJobParams(mode="daily", volume_root=str(tmp_path))
    summary = collector.collect(params=params, run_id="run_daily_01", today=date(2026, 4, 15))

    assert summary.has_errors is False
    # activities(9 リソース × 1 チャンク) + nutrition(2) + 7 period domains(1 each) = 18 requests
    assert len(requested_paths) == 18
    # activities は 9 リソースを 1 エンベロープに統合するので、チャンクは 1 + 2 + 7 = 10
    assert len(summary.chunks) == 10
    assert all(h == "Bearer token-daily-xyz" for h in auth_headers)

    expected_paths = {
        "/1/user/-/activities/steps/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/calories/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/distance/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/floors/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/elevation/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/minutesSedentary/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/minutesLightlyActive/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/minutesFairlyActive/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/minutesVeryActive/date/2026-04-14/2026-04-15.json",
        "/1/user/-/body/log/weight/date/2026-04-14/2026-04-15.json",
        "/1/user/-/activities/heart/date/2026-04-14/2026-04-15.json",
        "/1/user/-/foods/log/date/2026-04-14.json",
        "/1/user/-/foods/log/date/2026-04-15.json",
        "/1.2/user/-/sleep/date/2026-04-14/2026-04-15.json",
        "/1/user/-/spo2/date/2026-04-14/2026-04-15.json",
        "/1/user/-/hrv/date/2026-04-14/2026-04-15.json",
        "/1/user/-/br/date/2026-04-14/2026-04-15.json",
        "/1/user/-/temp/skin/date/2026-04-14/2026-04-15.json",
    }
    assert set(requested_paths) == expected_paths

    for chunk in summary.chunks:
        assert chunk.status == "saved"
        assert chunk.output_path is not None
        saved_file = Path(chunk.output_path)
        assert saved_file.exists()
        envelope: dict[str, Any] = json.loads(saved_file.read_text(encoding="utf-8"))
        assert envelope["run_id"] == "run_daily_01"
        assert envelope["domain"] == chunk.domain.value
        assert envelope["start_date"] == chunk.start_date.isoformat()
        assert envelope["end_date"] == chunk.end_date.isoformat()
        assert envelope["payload"]["ok"] is True


def test_backfill_mode_chunks_30_days_into_46_requests(tmp_path: Path) -> None:
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    writer = VolumeRawWriter(volume_root=tmp_path)
    collector = FitbitCollector(
        access_token="token-bf-123",
        writer=writer,
        http_client=client,
        sleep_fn=lambda _: None,
    )

    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 30),
        volume_root=str(tmp_path),
    )
    summary = collector.collect(params=params, run_id="run_bf_30")

    assert summary.has_errors is False
    # activities(9 リソース × 1 チャンク) + nutrition(30) + 7 period domains(1 each) = 46 requests
    assert len(requested_paths) == 46
    # チャンクは activities(1) + nutrition(30) + 7 = 38
    assert len(summary.chunks) == 38


def test_http_404_is_skipped_without_error(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "/spo2/" in request.url.path:
            return httpx.Response(404, json={"errors": [{"errorType": "not_found"}]})
        return httpx.Response(200, json={"summary": {"steps": 8000}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    collector = FitbitCollector(
        access_token="token-404",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=client,
        sleep_fn=lambda _: None,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 15),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.SPO2, FitbitDomain.ACTIVITIES],
        volume_root=str(tmp_path),
    )

    summary = collector.collect(params=params, run_id="run_404")

    assert summary.has_errors is False
    assert len(summary.chunks) == 2
    assert summary.chunks[0].domain == FitbitDomain.SPO2
    assert summary.chunks[0].status == "skipped_404"
    assert summary.chunks[0].output_path is None
    assert summary.chunks[1].domain == FitbitDomain.ACTIVITIES
    assert summary.chunks[1].status == "saved"


def test_http_401_aborts_immediately_fail_closed(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(401, json={"errors": [{"errorType": "expired_token"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    collector = FitbitCollector(
        access_token="expired-token",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=client,
        sleep_fn=lambda _: None,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 15),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.ACTIVITIES, FitbitDomain.SLEEP],
        volume_root=str(tmp_path),
    )

    with pytest.raises(FitbitAuthError, match="401"):
        collector.collect(params=params, run_id="run_401")

    assert len(calls) == 1


def test_http_429_respects_reset_header_and_retries_until_success(tmp_path: Path) -> None:
    sleeps: list[float] = []
    attempt = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            return httpx.Response(429, headers={"Fitbit-Rate-Limit-Reset": "45"})
        if attempt == 2:
            return httpx.Response(429, headers={"Fitbit-Rate-Limit-Reset": "99999"})
        return httpx.Response(200, json={"sleep": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    collector = FitbitCollector(
        access_token="token-429",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=client,
        sleep_fn=sleeps.append,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 14),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.SLEEP],
        volume_root=str(tmp_path),
    )

    summary = collector.collect(params=params, run_id="run_429_ok")

    assert summary.has_errors is False
    assert sleeps == [45.0, 3600.0]
    assert len(summary.chunks) == 1
    assert summary.chunks[0].status == "saved"


def test_http_429_exhausted_records_error_and_continues_remaining_domains(tmp_path: Path) -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "/hrv/" in request.url.path:
            return httpx.Response(429, headers={"Fitbit-Rate-Limit-Reset": "10"})
        return httpx.Response(200, json={"br": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    collector = FitbitCollector(
        access_token="token-429-fail",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=client,
        sleep_fn=sleeps.append,
        max_retries=2,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 14),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.HRV, FitbitDomain.BREATHING_RATE],
        volume_root=str(tmp_path),
    )

    summary = collector.collect(params=params, run_id="run_429_partial")

    assert summary.has_errors is True
    assert sleeps == [10.0, 10.0]
    assert len(summary.errors) == 1
    assert summary.errors[0].domain == FitbitDomain.HRV
    assert summary.errors[0].error_code == "HTTP_429_RATE_LIMIT_EXHAUSTED"
    assert len(summary.chunks) == 1
    assert summary.chunks[0].domain == FitbitDomain.BREATHING_RATE


def test_http_503_retries_with_backoff_and_succeeds(tmp_path: Path) -> None:
    sleeps: list[float] = []
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="service unavailable")
        return httpx.Response(200, json={"tempSkin": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    collector = FitbitCollector(
        access_token="token-503",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=client,
        sleep_fn=sleeps.append,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 15),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.SKIN_TEMPERATURE],
        volume_root=str(tmp_path),
    )

    summary = collector.collect(params=params, run_id="run_503")

    assert summary.has_errors is False
    assert sleeps == [1.0]
    assert len(summary.chunks) == 1


def test_non_fitbit_or_non_https_base_url_rejected(tmp_path: Path) -> None:
    writer = VolumeRawWriter(volume_root=tmp_path)
    with pytest.raises(ValueError, match=r"https://api\.fitbit\.com"):
        FitbitCollector(
            access_token="token",
            writer=writer,
            base_url="http://api.fitbit.com",
        )
    with pytest.raises(ValueError, match=r"https://api\.fitbit\.com"):
        FitbitCollector(
            access_token="token",
            writer=writer,
            base_url="https://evil.example.com",
        )


def test_params_validation_rejects_invalid_inputs() -> None:
    with pytest.raises(ValidationError):
        IngestionJobParams(mode="backfill")

    with pytest.raises(ValidationError):
        IngestionJobParams(
            mode="backfill",
            start_date=date(2026, 4, 15),
            end_date=date(2026, 4, 14),
        )

    with pytest.raises(ValidationError):
        IngestionJobParams(
            mode="backfill",
            start_date=date(2025, 1, 1),
            end_date=date(2026, 1, 1),  # 366 days > 365
        )

    with pytest.raises(ValidationError):
        IngestionJobParams(domains=[])

    with pytest.raises(ValidationError):
        IngestionJobParams.model_validate({"domains": ["invalid_domain"]})

    with pytest.raises(ValidationError):
        IngestionJobParams(volume_root="/Volumes/fitbit/../etc/passwd")

    with pytest.raises(ValidationError):
        IngestionJobParams.model_validate({"unknown_key": "value"})


def test_domains_deduplication_preserves_order() -> None:
    params = IngestionJobParams(
        domains=[FitbitDomain.SLEEP, FitbitDomain.ACTIVITIES, FitbitDomain.SLEEP],
    )
    assert params.domains == [FitbitDomain.SLEEP, FitbitDomain.ACTIVITIES]


def test_volume_writer_rejects_traversal_and_leaves_no_temp_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="path traversal"):
        VolumeRawWriter(volume_root="/Volumes/fitbit/../escape")

    writer = VolumeRawWriter(volume_root=tmp_path)
    with pytest.raises(ValueError, match="run_id"):
        writer.build_output_path(
            domain=FitbitDomain.ACTIVITIES,
            start_date=date(2026, 4, 15),
            end_date=date(2026, 4, 15),
            run_id="../escape",
        )

    saved = writer.write_raw_payload(
        domain=FitbitDomain.ACTIVITIES,
        start_date=date(2026, 4, 15),
        end_date=date(2026, 4, 15),
        run_id="atomic_run_1",
        payload={"steps": 12345},
    )
    assert saved.exists()
    leftover_tmps = list(saved.parent.glob(".tmp_fitbit_*"))
    assert leftover_tmps == []


def test_job_entrypoint_end_to_end_refreshes_tokens_and_handles_exit_codes(
    tmp_path: Path,
) -> None:
    secrets = InMemorySecretsBackend(
        {
            ("fitbit-oauth", KEY_CLIENT_ID): "cid-e2e",
            ("fitbit-oauth", KEY_CLIENT_SECRET): "csec-e2e-secret",
            ("fitbit-oauth", KEY_ACCESS_TOKEN): "old-access-token",
            ("fitbit-oauth", KEY_REFRESH_TOKEN): "old-refresh-token",
        }
    )
    seen_bearer_tokens: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "rotated-access-token",
                    "refresh_token": "rotated-refresh-token",
                    "expires_in": 28800,
                    "scope": "activity sleep",
                },
            )
        seen_bearer_tokens.append(request.headers["Authorization"])
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    exit_code = main(
        [
            "--mode",
            "backfill",
            "--start-date",
            "2026-04-14",
            "--end-date",
            "2026-04-15",
            "--domains",
            "sleep,heart_rate",
            "--volume-root",
            str(tmp_path),
        ],
        secrets=secrets,
        http_client=client,
        sleep_fn=lambda _: None,
    )

    assert exit_code == 0
    assert [key for _, key, _ in secrets.put_history] == [KEY_REFRESH_TOKEN, KEY_ACCESS_TOKEN]
    assert seen_bearer_tokens == [
        "Bearer rotated-access-token",
        "Bearer rotated-access-token",
    ]

    invalid_exit = main(["--mode", "backfill", "--domains", "unknown_domain"])
    assert invalid_exit == 2


def test_parse_job_params_all_domains_default() -> None:
    params = parse_job_params(["--mode", "daily"])
    assert params.mode == "daily"
    assert len(params.domains) == 9


def test_structured_logs_never_contain_tokens_or_pii(tmp_path: Path) -> None:
    secret_client = "SUPER_SECRET_CLIENT_VAL"
    secret_access = "SUPER_SECRET_ACCESS_VAL"
    secret_refresh = "SUPER_SECRET_REFRESH_VAL"
    sensitive_food = "PRIVATE_RAMEN_ENTRY_999"

    secrets = InMemorySecretsBackend(
        {
            ("fitbit-oauth", KEY_CLIENT_ID): "cid-log",
            ("fitbit-oauth", KEY_CLIENT_SECRET): secret_client,
            ("fitbit-oauth", KEY_ACCESS_TOKEN): "old-acc",
            ("fitbit-oauth", KEY_REFRESH_TOKEN): "old-ref",
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/token":
            return httpx.Response(
                200,
                json={
                    "access_token": secret_access,
                    "refresh_token": secret_refresh,
                    "expires_in": 28800,
                },
            )
        return httpx.Response(
            200,
            json={"foods": [{"loggedFood": {"name": sensitive_food, "calories": 850}}]},
        )

    logger, stream = _make_captured_logger("test_collector_no_pii_leak")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 15),
        end_date=date(2026, 4, 15),
        domains=[FitbitDomain.NUTRITION],
        volume_root=str(tmp_path),
    )

    summary = run_ingestion(
        params,
        secrets=secrets,
        http_client=client,
        logger=logger,
        sleep_fn=lambda _: None,
    )
    assert summary.has_errors is False

    logs = stream.getvalue()
    assert logs.strip() != ""
    for forbidden in (secret_client, secret_access, secret_refresh, sensitive_food):
        assert forbidden not in logs
