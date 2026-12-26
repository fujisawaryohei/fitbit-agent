"""Fitbit API の応答のトップレベルの形（object / array / その他）の扱いのテスト。"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from databricks.src.ingestion.fitbit_collector import FitbitCollector
from databricks.src.ingestion.schemas import FitbitDomain, IngestionJobParams, RawPayloadEnvelope
from databricks.src.ingestion.volume_writer import VolumeRawWriter

# SpO2 の期間取得はトップレベルが配列で返る
_SPO2_RANGE_BODY: list[dict[str, Any]] = [
    {"dateTime": "2026-04-14", "value": {"avg": 96.5, "min": 93.0, "max": 99.0}},
    {"dateTime": "2026-04-15", "value": {"avg": 97.1, "min": 94.0, "max": 100.0}},
]


def _collect(tmp_path: Path, domain: FitbitDomain, body: Any) -> tuple[Any, list[Path]]:
    def handler(_: httpx.Request) -> httpx.Response:
        # json=None だと空のボディになるので、JSON の null も送れるよう自分でエンコードする
        return httpx.Response(
            200,
            content=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )

    collector = FitbitCollector(
        access_token="token-shapes",
        writer=VolumeRawWriter(volume_root=tmp_path),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )
    params = IngestionJobParams(
        mode="backfill",
        start_date=date(2026, 4, 14),
        end_date=date(2026, 4, 15),
        domains=[domain],
        volume_root=str(tmp_path),
    )
    summary = collector.collect(params=params, run_id="run_shapes")
    return summary, sorted(tmp_path.rglob("*.json"))


def test_spo2_array_response_is_saved_as_is(tmp_path: Path) -> None:
    summary, files = _collect(tmp_path, FitbitDomain.SPO2, _SPO2_RANGE_BODY)

    assert summary.has_errors is False
    assert summary.chunks[0].status == "saved"
    assert len(files) == 1
    envelope = json.loads(files[0].read_text(encoding="utf-8"))
    assert envelope["domain"] == "spo2"
    assert envelope["payload"] == _SPO2_RANGE_BODY


@pytest.mark.parametrize("body", [42, "text", True, None])
def test_scalar_response_is_still_rejected(tmp_path: Path, body: Any) -> None:
    summary, files = _collect(tmp_path, FitbitDomain.SPO2, body)

    assert summary.has_errors is True
    assert summary.errors[0].error_code == "INVALID_PAYLOAD_TYPE"
    assert files == []


def test_resource_domain_rejects_array_response(tmp_path: Path) -> None:
    # activities は 9 リソースを 1 つの object に統合するので、配列の応答は受け付けない
    summary, files = _collect(tmp_path, FitbitDomain.ACTIVITIES, [{"dateTime": "2026-04-14"}])

    assert summary.has_errors is True
    assert summary.errors[0].error_code == "INVALID_PAYLOAD_TYPE"
    assert files == []


def test_envelope_accepts_array_payload() -> None:
    envelope = RawPayloadEnvelope(
        run_id="run_1",
        domain=FitbitDomain.SPO2,
        start_date="2026-04-14",
        end_date="2026-04-15",
        ingested_at="2026-04-15T00:00:00+00:00",
        payload=_SPO2_RANGE_BODY,
    )
    assert envelope.payload == _SPO2_RANGE_BODY
