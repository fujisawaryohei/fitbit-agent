"""activities ドメインの Activity Time Series API（リソース別・期間一括）取得のテスト。"""

import io
import json
import logging
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
from hypothesis import given, settings
from hypothesis import strategies as st

from databricks.src.ingestion.fitbit_collector import FitbitCollector
from databricks.src.ingestion.logging_config import _JsonLogFormatter
from databricks.src.ingestion.schemas import (
    ACTIVITY_TIME_SERIES_RESOURCES,
    ENDPOINT_SPECS,
    FitbitDomain,
    IngestionJobParams,
)
from databricks.src.ingestion.volume_writer import VolumeRawWriter

_RESOURCE_PATH = re.compile(
    r"^/1/user/-/activities/(?P<resource>[A-Za-z]+)/date/"
    r"(?P<start>\d{4}-\d{2}-\d{2})/(?P<end>\d{4}-\d{2}-\d{2})\.json$"
)
_EXPECTED_RESOURCES = (
    "steps",
    "calories",
    "distance",
    "floors",
    "elevation",
    "minutesSedentary",
    "minutesLightlyActive",
    "minutesFairlyActive",
    "minutesVeryActive",
)


def _timeseries_response(request: httpx.Request) -> httpx.Response:
    match = _RESOURCE_PATH.match(request.url.path)
    assert match is not None, request.url.path
    resource = match["resource"]
    return httpx.Response(
        200,
        json={f"activities-{resource}": [{"dateTime": match["start"], "value": "1"}]},
    )


def _collector(tmp_path: Path, handler: Any) -> FitbitCollector:
    return FitbitCollector(
        access_token="token-activities",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )


def _activities_params(tmp_path: Path, start: date, end: date) -> IngestionJobParams:
    return IngestionJobParams(
        mode="backfill",
        start_date=start,
        end_date=end,
        domains=[FitbitDomain.ACTIVITIES],
        volume_root=str(tmp_path),
    )


def test_activity_resources_cover_required_metrics() -> None:
    # FR-01: 歩数・消費カロリー・距離・アクティブ時間・階層。
    # activityCalories は最大取得期間が 30 日と他より短く、要件にも不要なので含めない
    assert ACTIVITY_TIME_SERIES_RESOURCES == _EXPECTED_RESOURCES
    assert "activityCalories" not in ACTIVITY_TIME_SERIES_RESOURCES
    spec = ENDPOINT_SPECS[FitbitDomain.ACTIVITIES]
    assert spec.max_days == 365
    assert spec.resources == _EXPECTED_RESOURCES


def test_backfill_365_days_uses_one_request_per_resource(tmp_path: Path) -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        return _timeseries_response(request)

    params = _activities_params(tmp_path, date(2026, 1, 1), date(2026, 12, 31))
    summary = _collector(tmp_path, handler).collect(params=params, run_id="run_365")

    assert summary.has_errors is False
    assert len(requested) == len(_EXPECTED_RESOURCES)
    assert all(path.endswith("/date/2026-01-01/2026-12-31.json") for path in requested)
    assert len(summary.chunks) == 1
    assert summary.chunks[0].status == "saved"


def test_resources_are_merged_into_one_envelope(tmp_path: Path) -> None:
    params = _activities_params(tmp_path, date(2026, 4, 1), date(2026, 4, 30))
    summary = _collector(tmp_path, _timeseries_response).collect(params=params, run_id="run_m")

    assert len(summary.chunks) == 1
    output_path = summary.chunks[0].output_path
    assert output_path is not None
    envelope = json.loads(Path(output_path).read_text(encoding="utf-8"))
    assert envelope["domain"] == "activities"
    assert envelope["start_date"] == "2026-04-01"
    assert envelope["end_date"] == "2026-04-30"
    assert set(envelope["payload"]) == {f"activities-{r}" for r in _EXPECTED_RESOURCES}


def test_partial_404_skips_only_missing_resources(tmp_path: Path) -> None:
    # 気圧計の無いデバイスでは floors / elevation が 404 を返す
    def handler(request: httpx.Request) -> httpx.Response:
        if "/activities/floors/" in request.url.path or "/activities/elevation/" in (
            request.url.path
        ):
            return httpx.Response(404, json={"errors": [{"errorType": "not_found"}]})
        return _timeseries_response(request)

    params = _activities_params(tmp_path, date(2026, 4, 1), date(2026, 4, 2))
    summary = _collector(tmp_path, handler).collect(params=params, run_id="run_p404")

    assert summary.has_errors is False
    assert summary.chunks[0].status == "saved"
    output_path = summary.chunks[0].output_path
    assert output_path is not None
    payload = json.loads(Path(output_path).read_text(encoding="utf-8"))["payload"]
    assert "activities-floors" not in payload
    assert "activities-elevation" not in payload
    assert "activities-steps" in payload
    assert len(payload) == len(_EXPECTED_RESOURCES) - 2


def test_all_resources_404_is_skipped_without_writing(tmp_path: Path) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"errors": [{"errorType": "not_found"}]})

    params = _activities_params(tmp_path, date(2026, 4, 1), date(2026, 4, 2))
    summary = _collector(tmp_path, handler).collect(params=params, run_id="run_all404")

    assert summary.has_errors is False
    assert summary.chunks[0].status == "skipped_404"
    assert summary.chunks[0].output_path is None
    assert not list(tmp_path.rglob("*.json"))


def test_resource_failure_records_error_and_writes_nothing(tmp_path: Path) -> None:
    # 1 リソースでも 404 以外の失敗なら、そのチャンクは保存せずエラーとして記録する
    def handler(request: httpx.Request) -> httpx.Response:
        if "/activities/distance/" in request.url.path:
            return httpx.Response(503, json={"errors": [{"errorType": "unavailable"}]})
        return _timeseries_response(request)

    params = _activities_params(tmp_path, date(2026, 4, 1), date(2026, 4, 2))
    summary = _collector(tmp_path, handler).collect(params=params, run_id="run_fail")

    assert summary.has_errors is True
    assert summary.chunks == []
    assert summary.errors[0].domain == FitbitDomain.ACTIVITIES
    assert summary.errors[0].error_code == "HTTP_503_ERROR"
    assert not list(tmp_path.rglob("*.json"))


@settings(max_examples=25, deadline=None)
@given(
    start=st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 1, 1)),
    span_days=st.integers(min_value=1, max_value=365),
)
def test_pbt_activities_requests_equal_resources_times_chunks(start: date, span_days: int) -> None:
    # 不変条件: 365 日以内のどの期間でも、activities はリソース数ちょうどのリクエストで取得できる
    end = start + timedelta(days=span_days - 1)
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        return _timeseries_response(request)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        params = _activities_params(tmp_path, start, end)
        summary = _collector(tmp_path, handler).collect(params=params, run_id="run_pbt")

    assert len(summary.chunks) == 1
    assert len(requested) == len(_EXPECTED_RESOURCES)
    assert {(_RESOURCE_PATH.match(p) or {"resource": ""})["resource"] for p in requested} == set(
        _EXPECTED_RESOURCES
    )


def test_json_logs_include_resource_names(tmp_path: Path) -> None:
    # 一部 404 の飛ばしたリソースと、再試行が起きたリソースを JSON ログから追えること
    stream = io.StringIO()
    logger = logging.getLogger("test_activities_resource_logs")
    logger.handlers.clear()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonLogFormatter())
    logger.addHandler(handler)

    calls: dict[str, int] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls[path] = calls.get(path, 0) + 1
        if "/activities/floors/" in path:
            return httpx.Response(404, json={"errors": [{"errorType": "not_found"}]})
        if "/activities/steps/" in path and calls[path] == 1:
            return httpx.Response(503, json={"errors": [{"errorType": "unavailable"}]})
        return _timeseries_response(request)

    collector = FitbitCollector(
        access_token="token-logs",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=httpx.Client(transport=httpx.MockTransport(handle)),
        logger=logger,
        sleep_fn=lambda _: None,
    )
    params = _activities_params(tmp_path, date(2026, 4, 1), date(2026, 4, 2))
    collector.collect(params=params, run_id="run_logs")

    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    retry = next(r for r in records if r.get("event") == "fitbit_api_retry")
    assert retry["resource"] == "steps"
    partial = next(r for r in records if r.get("event") == "resources_partially_skipped")
    assert partial["skipped_resources"] == ["floors"]
