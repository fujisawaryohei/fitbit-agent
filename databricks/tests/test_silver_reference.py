"""Unit 2 PR #4: 参照実装（reference / reference_extractors）のテスト。

ドメインごとの例のテストと、Functional Design の BR-PBT-U2-02〜05 の Hypothesis PBT。
"""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from databricks.src.pipelines import reference
from databricks.src.pipelines import reference_extractors as extract
from databricks.src.pipelines import silver_specs as specs

D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)


def envelope(
    source: str,
    ingested: datetime,
    start: date,
    end: date,
    payload: Any,
    modified: datetime | None = None,
) -> dict[str, Any]:
    return {
        "run_id": f"run_{source}",
        "start_date": start,
        "end_date": end,
        "ingested_at": ingested,
        "source_file": f"/Volumes/x/{source}.json",
        "source_file_modified_at": modified if modified is not None else ingested,
        "payload": payload,
    }


def at(day: int, hour: int = 6) -> datetime:
    return datetime(2026, 12, day, hour)


def rows(domain: str, envelopes: list[dict[str, Any]], table: str) -> list[dict[str, Any]]:
    return reference.build_silver_rows(domain, envelopes)[table]


# ---------------------------------------------------------------------------
# 値の変換（BR-U2-13）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "sql_type", "expected"),
    [
        ("1234", "INT", 1234),
        (" 12 ", "INT", 12),
        ("12.5", "INT", None),
        (12.0, "INT", None),
        ("1_000", "INT", None),
        ("abc", "BIGINT", None),
        (str(2**31), "INT", None),
        (str(2**31), "BIGINT", 2**31),
        (True, "INT", None),
        ({"x": 1}, "INT", None),
        ("5.25", "DOUBLE", 5.25),
        (70, "DOUBLE", 70.0),
        ("nan", "DOUBLE", None),
        (None, "DOUBLE", None),
        (12, "STRING", "12"),
    ],
)
def test_to_typed(value: Any, sql_type: str, expected: Any) -> None:
    assert extract.to_typed(value, sql_type) == expected


def test_dates_and_local_times() -> None:
    assert extract.to_date("2026-12-01") == D1
    assert extract.to_date("2026-12-32") is None
    assert extract.to_date("2026-12-01T00:00:00") is None
    assert extract.to_timestamp_ntz("2026-12-01T23:30:00.000") == datetime(2026, 12, 1, 23, 30)
    assert extract.to_timestamp_ntz("2026-12-01 23:30:00") is None


# ---------------------------------------------------------------------------
# ドメインごとの例
# ---------------------------------------------------------------------------


def test_activities_partial_404_keeps_older_resource_values() -> None:
    old = envelope("a", at(2), D1, D2, {
        "activities-steps": [{"dateTime": "2026-12-01", "value": "100"}, {"dateTime": "2026-12-02", "value": "200"}],
        "activities-floors": [{"dateTime": "2026-12-02", "value": "3"}],
    })  # fmt: skip
    new = envelope("b", at(3), D2, D3, {
        "activities-steps": [{"dateTime": "2026-12-02", "value": "250"}, {"dateTime": "2026-12-03", "value": "x"}],
    })  # fmt: skip
    result = {
        r["metric_date"]: r for r in rows("activities", [new, old], "silver_activities_daily")
    }
    assert (result[D1]["steps"], result[D1]["run_id"]) == (100, "run_a")
    assert (result[D2]["steps"], result[D2]["floors"], result[D2]["run_id"]) == (250, 3, "run_b")
    assert result[D3]["steps"] is None
    assert result[D2]["distance_km"] is None


def test_body_weight_reflects_deletions_and_keeps_local_time() -> None:
    old = envelope("a", at(1), D1, D1, {"weight": [
        {"logId": 1, "date": "2026-12-01", "time": "07:30:00", "weight": 70.5, "bmi": 22.1, "fat": 18.2, "source": "Aria"},
        {"logId": 2, "date": "2026-12-01", "time": "21:00:00", "weight": 71.0, "bmi": 22.3, "source": "API"},
    ]})  # fmt: skip
    new = envelope("b", at(2), D1, D2, {"weight": [
        {"logId": 1, "date": "2026-12-01", "time": "07:30:00", "weight": 70.4, "bmi": 22.0, "source": "Aria"},
    ]})  # fmt: skip
    result = rows("body_weight", [old, new], "silver_body_weight")
    assert [(r["log_id"], r["weight_kg"], r["fat_pct"]) for r in result] == [(1, 70.4, None)]
    assert result[0]["measured_at"] == datetime(2026, 12, 1, 7, 30)


def test_heart_rate_daily_and_zones() -> None:
    payload = {"activities-heart": [{"dateTime": "2026-12-01", "value": {
        "restingHeartRate": 58,
        "heartRateZones": [
            {"name": "Out of Range", "min": 30, "max": 98, "minutes": 1200, "caloriesOut": 1500.5},
            {"name": "Fat Burn", "min": 98, "max": 137, "minutes": 60, "caloriesOut": 300.0},
            {"name": "My Zone!", "min": 90, "max": 100, "minutes": 5},
        ],
    }}, {"dateTime": "2026-12-02", "value": {"heartRateZones": []}}]}  # fmt: skip
    result = reference.build_silver_rows("heart_rate", [envelope("a", at(3), D1, D2, payload)])
    assert [
        (r["metric_date"], r["resting_heart_rate"]) for r in result["silver_heart_rate_daily"]
    ] == [
        (D1, 58),
        (D2, None),
    ]
    zones = {r["zone_key"]: r for r in result["silver_heart_rate_zones"]}
    assert set(zones) == {"out_of_range", "fat_burn", "my_zone"}
    assert (zones["fat_burn"]["zone_name"], zones["fat_burn"]["minutes"]) == ("Fat Burn", 60)
    assert zones["my_zone"]["calories_out"] is None


def test_nutrition_daily_and_food_logs() -> None:
    payload = {
        "summary": {"calories": 1800, "carbs": 200.5, "fat": 60, "fiber": 20, "protein": 90, "sodium": 2300, "water": 1500},
        "foods": [
            {"logId": 11, "logDate": "2026-12-01", "loggedFood": {"foodId": 5, "name": "Rice", "amount": 1.5, "unit": {"name": "cup"}, "mealTypeId": 1, "calories": 300}, "nutritionalValues": {"carbs": 60, "fat": 1, "fiber": 1, "protein": 6, "sodium": 5}},
            {"logId": 12, "logDate": "2026-12-01", "loggedFood": {"foodId": 6, "name": "Egg", "brand": "Farm", "calories": 80}, "nutritionalValues": {"calories": 78}},
        ],
    }  # fmt: skip
    result = reference.build_silver_rows("nutrition", [envelope("a", at(2), D1, D1, payload)])
    (daily,) = result["silver_nutrition_daily"]
    assert (
        daily["metric_date"],
        daily["calories_in"],
        daily["water_ml"],
        daily["food_log_count"],
    ) == (D1, 1800, 1500.0, 2)
    foods = {r["log_id"]: r for r in result["silver_food_logs"]}
    assert (foods[11]["calories"], foods[11]["unit_name"], foods[11]["carbs_g"]) == (
        300,
        "cup",
        60.0,
    )
    assert (foods[12]["calories"], foods[12]["brand"]) == (78, "Farm")


def test_nutrition_day_without_foods() -> None:
    result = reference.build_silver_rows(
        "nutrition", [envelope("a", at(2), D1, D1, {"summary": {"calories": 0}})]
    )
    assert result["silver_nutrition_daily"][0]["food_log_count"] == 0
    assert result["silver_food_logs"] == []


def _sleep_log(
    log_id: int, main: bool, minutes: int, sleep_type: str = "stages", day: str = "2026-12-02"
) -> dict[str, Any]:
    keys = specs.STAGE_KEYS[sleep_type]
    return {
        "logId": log_id, "dateOfSleep": day, "isMainSleep": main, "type": sleep_type,
        "startTime": "2026-12-01T23:30:00.000", "endTime": "2026-12-02T07:00:00.000",
        "minutesAsleep": minutes, "minutesAwake": 20, "timeInBed": minutes + 20, "efficiency": 90,
        "levels": {"summary": {key: {"count": 2, "minutes": 10 * (i + 1)} for i, key in enumerate(keys)}},
    }  # fmt: skip


def test_sleep_daily_picks_main_sleep_and_sums_naps() -> None:
    payload = {
        "sleep": [
            _sleep_log(1, True, 300),
            _sleep_log(2, True, 400),
            _sleep_log(3, False, 30, "classic"),
        ]
    }
    result = reference.build_silver_rows("sleep", [envelope("a", at(3), D2, D2, payload)])
    (daily,) = result["silver_sleep_daily"]
    assert (daily["main_log_id"], daily["minutes_asleep"]) == (2, 400)
    assert (daily["total_minutes_asleep"], daily["sleep_log_count"]) == (730, 3)
    assert daily["start_time"] == datetime(2026, 12, 1, 23, 30)
    assert len(result["silver_sleep_stages"]) == 4 + 4 + 3


def test_sleep_day_with_only_naps_has_no_main_values() -> None:
    result = reference.build_silver_rows(
        "sleep", [envelope("a", at(3), D2, D2, {"sleep": [_sleep_log(3, False, 30)]})]
    )
    (daily,) = result["silver_sleep_daily"]
    assert (daily["main_log_id"], daily["minutes_asleep"], daily["total_minutes_asleep"]) == (
        None,
        None,
        30,
    )


def test_spo2_reads_top_level_array_only() -> None:
    payload = [{"dateTime": "2026-12-01", "value": {"avg": 96.5, "min": 93.0, "max": 99.0}}]
    result = rows("spo2", [envelope("a", at(2), D1, D1, payload)], "silver_spo2_daily")
    assert [(r["spo2_avg"], r["spo2_min"], r["spo2_max"]) for r in result] == [(96.5, 93.0, 99.0)]
    assert (
        rows("spo2", [envelope("b", at(2), D1, D1, {"spo2": payload})], "silver_spo2_daily") == []
    )


@pytest.mark.parametrize(
    ("domain", "table", "payload", "expected"),
    [
        ("hrv", "silver_hrv_daily", {"hrv": [{"dateTime": "2026-12-01", "value": {"dailyRmssd": 35.2, "deepRmssd": 40.1}}]}, {"daily_rmssd": 35.2, "deep_rmssd": 40.1}),
        ("breathing_rate", "silver_breathing_rate_daily", {"br": [{"dateTime": "2026-12-01", "value": {"breathingRate": 14.5}}]}, {"breathing_rate": 14.5}),
        ("skin_temperature", "silver_skin_temperature_daily", {"tempSkin": [{"dateTime": "2026-12-01", "value": {"nightlyRelative": -0.3}, "logType": "dedicated_temp_sensor"}]}, {"nightly_relative_c": -0.3, "log_type": "dedicated_temp_sensor"}),
    ],
)  # fmt: skip
def test_simple_daily_domains(
    domain: str, table: str, payload: Any, expected: dict[str, Any]
) -> None:
    (row,) = rows(domain, [envelope("a", at(2), D1, D1, payload)], table)
    assert {k: row[k] for k in expected} == expected
    assert (row["metric_date"], row["run_id"], row["ingested_at"]) == (D1, "run_a", at(2))


def test_ties_on_ingested_at_fall_back_to_file_time_then_path() -> None:
    def payload(v: float) -> dict[str, Any]:
        return {"br": [{"dateTime": "2026-12-01", "value": {"breathingRate": v}}]}

    a = envelope("a", at(2), D1, D1, payload(10), modified=at(2, 7))
    b = envelope("b", at(2), D1, D1, payload(11), modified=at(2, 8))
    c = envelope("c", at(2), D1, D1, payload(12), modified=at(2, 8))
    assert rows("breathing_rate", [a, b], "silver_breathing_rate_daily")[0]["breathing_rate"] == 11
    assert (
        rows("breathing_rate", [c, b, a], "silver_breathing_rate_daily")[0]["breathing_rate"] == 12
    )


# ---------------------------------------------------------------------------
# PBT
# ---------------------------------------------------------------------------

BASE = date(2026, 12, 1)


@st.composite
def hrv_envelopes(draw: st.DrawFn) -> list[dict[str, Any]]:
    """期間がランダムに重なる HRV のエンベロープ。値には (エンベロープ番号, 日付) を埋め込む。"""
    result = []
    for index in range(draw(st.integers(min_value=1, max_value=6))):
        start = BASE + timedelta(days=draw(st.integers(0, 6)))
        end = start + timedelta(days=draw(st.integers(0, 3)))
        # 取得期間の外の日付も混ぜる（BR-U2-09）
        days = draw(st.lists(st.integers(-2, 12), max_size=8, unique=True))
        payload = {"hrv": [
            {"dateTime": (BASE + timedelta(days=d)).isoformat(), "value": {"dailyRmssd": index * 100 + d}}
            for d in days
        ]}  # fmt: skip
        ingested = datetime(2026, 12, 10) + timedelta(hours=draw(st.integers(0, 3)))
        modified = datetime(2026, 12, 10) + timedelta(minutes=draw(st.integers(0, 2)))
        result.append(envelope(f"e{index}", ingested, start, end, payload, modified))
    return result


def _expected_hrv(envelopes: list[dict[str, Any]]) -> list[tuple[date, float]]:
    """オラクル: 各日付について、その日付を含むエンベロープを並べ替え、最後（最新）の値を使う。"""
    expected = []
    for offset in range(-2, 13):
        day = BASE + timedelta(days=offset)
        covering = [e for e in envelopes if e["start_date"] <= day <= e["end_date"]]
        if not covering:
            continue
        latest = sorted(
            covering,
            key=lambda e: (e["ingested_at"], e["source_file_modified_at"], e["source_file"]),
        )[-1]
        for item in latest["payload"]["hrv"]:
            if item["dateTime"] == day.isoformat():
                expected.append((day, float(item["value"]["dailyRmssd"])))
    return sorted(expected)


def _hrv_result(envelopes: list[dict[str, Any]]) -> list[tuple[date, float]]:
    return sorted(
        (r["metric_date"], r["daily_rmssd"]) for r in rows("hrv", envelopes, "silver_hrv_daily")
    )


@settings(max_examples=200, deadline=None)
@given(envelopes=hrv_envelopes(), data=st.data())
def test_pbt_latest_snapshot_per_date(envelopes: list[dict[str, Any]], data: st.DataObject) -> None:
    """BR-PBT-U2-02 ① 最新のエンベロープと一致 ② 並び順に依存しない ③ 重複に影響されない。"""
    result = _hrv_result(envelopes)
    assert result == _expected_hrv(envelopes)
    assert _hrv_result(data.draw(st.permutations(envelopes))) == result
    duplicated = envelopes + data.draw(st.lists(st.sampled_from(envelopes), max_size=3))
    assert _hrv_result(duplicated) == result


@settings(max_examples=100, deadline=None)
@given(envelopes=hrv_envelopes())
def test_pbt_rows_outside_fetch_period_never_appear(envelopes: list[dict[str, Any]]) -> None:
    """BR-PBT-U2-05: 行の日付は、その行を出したエンベロープの取得期間の中にある。"""
    by_run = {e["run_id"]: e for e in envelopes}
    for row in rows("hrv", envelopes, "silver_hrv_daily"):
        source = by_run[row["run_id"]]
        assert source["start_date"] <= row["metric_date"] <= source["end_date"]


_RESOURCES = list(specs.ACTIVITY_RESOURCE_COLUMNS)


@settings(max_examples=100, deadline=None)
@given(missing=st.sets(st.sampled_from(_RESOURCES)), days=st.integers(0, 3))
def test_pbt_activities_missing_resources_keep_old_values(missing: set[str], days: int) -> None:
    """BR-PBT-U2-03: 新しいエンベロープで欠けたリソースだけ古い値が残る。"""
    period = [BASE + timedelta(days=d) for d in range(days + 1)]

    def payload(value: str, resources: list[str]) -> dict[str, Any]:
        return {
            f"activities-{r}": [{"dateTime": d.isoformat(), "value": value} for d in period]
            for r in resources
        }

    old = envelope("old", at(10), period[0], period[-1], payload("1", _RESOURCES))
    new = envelope(
        "new",
        at(11),
        period[0],
        period[-1],
        payload("2", [r for r in _RESOURCES if r not in missing]),
    )
    for row in rows("activities", [new, old], "silver_activities_daily"):
        for resource, (column, _) in specs.ACTIVITY_RESOURCE_COLUMNS.items():
            assert row[column] == (1 if resource in missing else 2)


@settings(max_examples=100, deadline=None)
@given(
    sleep_type=st.sampled_from(list(specs.STAGE_KEYS)),
    data=st.data(),
)
def test_pbt_sleep_stages_stay_within_type_and_keep_totals(
    sleep_type: str, data: st.DataObject
) -> None:
    """BR-PBT-U2-04: stage_key は型ごとの値だけで、minutes の合計は levels.summary と一致する。"""
    keys = data.draw(st.lists(st.sampled_from(specs.STAGE_KEYS[sleep_type]), unique=True))
    minutes = {key: data.draw(st.integers(0, 600)) for key in keys}
    log = {"logId": 7, "dateOfSleep": "2026-12-02", "isMainSleep": True, "type": sleep_type,
           "levels": {"summary": {key: {"minutes": m, "count": 1} for key, m in minutes.items()}}}  # fmt: skip
    stages = rows("sleep", [envelope("a", at(3), D2, D2, {"sleep": [log]})], "silver_sleep_stages")
    assert {r["stage_key"] for r in stages} <= set(specs.STAGE_KEYS[sleep_type])
    assert sum(r["minutes"] for r in stages) == sum(minutes.values())
