import math
from datetime import date, timedelta
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from databricks.src.ingestion.fitbit_collector import (
    MAX_RATE_LIMIT_WAIT_SECONDS,
    MIN_RATE_LIMIT_WAIT_SECONDS,
    compute_rate_limit_wait,
    split_date_range,
)
from databricks.src.ingestion.schemas import (
    MAX_BACKFILL_DAYS,
    FitbitDomain,
    IngestionJobParams,
)
from databricks.src.ingestion.volume_writer import VolumeRawWriter

_SAFE_DATE = st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 12, 31))
_VALID_RUN_ID = st.from_regex(r"^[a-zA-Z0-9_-]{1,32}$", fullmatch=True)


@given(
    start=_SAFE_DATE,
    span_days=st.integers(min_value=0, max_value=MAX_BACKFILL_DAYS - 1),
    max_days=st.integers(min_value=1, max_value=MAX_BACKFILL_DAYS),
)
def test_pbt_br_pbt_01_split_date_range_contiguous_without_gaps_or_overlap(
    start: date,
    span_days: int,
    max_days: int,
) -> None:
    """BR-PBT-01: 任意有効期間と max_days に対し、重複・欠損なく連続分割される。"""
    end = start + timedelta(days=span_days)
    chunks = split_date_range(start, end, max_days)

    assert len(chunks) >= 1
    assert chunks[0][0] == start
    assert chunks[-1][1] == end

    total_days = 0
    for idx, (chunk_start, chunk_end) in enumerate(chunks):
        length = (chunk_end - chunk_start).days + 1
        assert 1 <= length <= max_days
        total_days += length
        if idx > 0:
            prev_end = chunks[idx - 1][1]
            assert prev_end + timedelta(days=1) == chunk_start

    assert total_days == span_days + 1


@given(
    start=_SAFE_DATE,
    reverse_delta=st.integers(min_value=1, max_value=365),
)
def test_pbt_br_pbt_02_reversed_date_range_always_rejected(
    start: date,
    reverse_delta: int,
) -> None:
    """BR-PBT-02 (1): start_date > end_date は常に ValidationError で拒否される。"""
    end = start - timedelta(days=reverse_delta)
    with pytest.raises(ValidationError):
        IngestionJobParams(mode="backfill", start_date=start, end_date=end)


@given(
    start=_SAFE_DATE,
    excess_days=st.integers(min_value=MAX_BACKFILL_DAYS, max_value=1500),
)
def test_pbt_br_pbt_02_backfill_exceeding_365_days_always_rejected(
    start: date,
    excess_days: int,
) -> None:
    """BR-PBT-02 (2): 366 日以上のバックフィル期間は常に ValidationError で拒否される。"""
    end = start + timedelta(days=excess_days)
    with pytest.raises(ValidationError):
        IngestionJobParams(mode="backfill", start_date=start, end_date=end)


@given(
    prefix=st.from_regex(r"^[a-zA-Z0-9/_-]{0,20}$", fullmatch=True),
    suffix=st.from_regex(r"^[a-zA-Z0-9/_-]{0,20}$", fullmatch=True),
)
def test_pbt_br_pbt_02_volume_root_traversal_always_rejected(
    prefix: str,
    suffix: str,
) -> None:
    """BR-PBT-02 (3): '..' セグメントを含む volume_root は常に拒否される。"""
    malicious_root = f"/{prefix}/../{suffix}"
    with pytest.raises(ValidationError):
        IngestionJobParams(mode="daily", volume_root=malicious_root)


@given(
    reset_header=st.one_of(
        st.none(),
        st.text(max_size=32),
        st.integers(min_value=-100000, max_value=1000000).map(str),
        st.floats(allow_nan=True, allow_infinity=True).map(str),
    ),
    attempt=st.integers(min_value=-5, max_value=50),
)
def test_pbt_br_pbt_03_compute_rate_limit_wait_always_clamped_and_safe(
    reset_header: str | None,
    attempt: int,
) -> None:
    """BR-PBT-03: 任意のヘッダ値と試行回数に対し例外を出さず [1.0, 3600.0] 秒を返す。"""
    wait = compute_rate_limit_wait(reset_header, attempt)
    assert math.isfinite(wait)
    assert MIN_RATE_LIMIT_WAIT_SECONDS <= wait <= MAX_RATE_LIMIT_WAIT_SECONDS


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    domain=st.sampled_from(list(FitbitDomain)),
    start=_SAFE_DATE,
    span=st.integers(min_value=0, max_value=100),
    ingested_date=_SAFE_DATE,
    run_id=_VALID_RUN_ID,
)
def test_pbt_br_pbt_04_volume_writer_output_path_always_contained(
    tmp_path: Path,
    domain: FitbitDomain,
    start: date,
    span: int,
    ingested_date: date,
    run_id: str,
) -> None:
    """BR-PBT-04: 任意の有効入力に対し生成パスは必ず base_dir 配下の .json となる。"""
    writer = VolumeRawWriter(volume_root=tmp_path)
    end = start + timedelta(days=span)
    output_path = writer.build_output_path(
        domain=domain,
        start_date=start,
        end_date=end,
        run_id=run_id,
        ingested_date=ingested_date,
    )

    assert output_path.is_relative_to(writer.base_dir)
    assert output_path.suffix == ".json"
    assert domain.value in output_path.parts
    assert f"ingested_dt={ingested_date.isoformat()}" in output_path.parts
