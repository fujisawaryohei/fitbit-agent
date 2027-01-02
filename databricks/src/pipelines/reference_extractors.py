"""参照実装: エンベロープの payload から「エントリ」を取り出す（Functional Design 3.3）。PySpark 非依存。

エントリは API の 1 要素（activities の 1 日分の 1 リソース、体重の 1 記録、睡眠の 1 記録など）を
Silver の列名で表した dict。どのエンベロープを採用するかは `reference.py` が決める。

値の取り出しは Spark 側（`silver_tables.py`）と同じく「文字列として取り出してから型変換し、
変換できなければ None」にする（BR-U2-13）。
"""

import re
from collections.abc import Iterator, Mapping
from datetime import date, datetime
from typing import Any, Final

try:
    from databricks.src.pipelines import silver_specs as specs
except ImportError:
    import silver_specs as specs  # type: ignore[import-not-found,no-redef]

Entry = dict[str, Any]

_INT_PATTERN: Final = re.compile(r"\s*[+-]?\d+\s*")
_DOUBLE_PATTERN: Final = re.compile(r"\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*")
_DATE_PATTERN: Final = re.compile(r"\d{4}-\d{2}-\d{2}")
_NTZ_PATTERN: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?")
_INT_BITS: Final[Mapping[str, int]] = {"INT": 32, "BIGINT": 64}


def as_text(value: Any) -> str | None:
    """JSON の値を文字列にする（Spark の `try_variant_get(..., 'STRING')` に相当）。"""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float | str):
        return str(value)
    return None


def to_integer(value: Any, sql_type: str = "INT") -> int | None:
    text = as_text(value)
    if text is None or not _INT_PATTERN.fullmatch(text):
        return None
    number = int(text)
    limit = 2 ** (_INT_BITS[sql_type] - 1)
    return number if -limit <= number < limit else None


def to_double(value: Any) -> float | None:
    text = as_text(value)
    if text is None or not _DOUBLE_PATTERN.fullmatch(text):
        return None
    return float(text)


def to_date(value: Any) -> date | None:
    if not isinstance(value, str) or not _DATE_PATTERN.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def to_timestamp_ntz(value: Any) -> datetime | None:
    if not isinstance(value, str) or not _NTZ_PATTERN.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def to_boolean(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def to_typed(value: Any, sql_type: str) -> Any:
    """Silver の列の型（`silver_specs` の表記）に変換する。"""
    if sql_type in _INT_BITS:
        return to_integer(value, sql_type)
    if sql_type == "DOUBLE":
        return to_double(value)
    if sql_type == "STRING":
        return as_text(value)
    msg = f"Unsupported type: {sql_type}."
    raise ValueError(msg)


def _get(mapping: Any, *path: str) -> Any:
    current = mapping
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _objects(value: Any) -> Iterator[dict[str, Any]]:
    """JSON 配列のうちオブジェクトの要素だけを返す（配列でなければ何も返さない）。"""
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def activity_resource_key(resource: str) -> str:
    return f"activities-{resource}"


def activities_entries(payload: Any) -> Iterator[Entry]:
    for resource, (_, sql_type) in specs.ACTIVITY_RESOURCE_COLUMNS.items():
        for item in _objects(_get(payload, activity_resource_key(resource))):
            yield {
                "metric_date": to_date(item.get("dateTime")),
                "resource": resource,
                "value": to_typed(item.get("value"), sql_type),
            }


def body_weight_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "weight")):
        day, time = item.get("date"), item.get("time")
        measured = f"{day}T{time}" if isinstance(day, str) and isinstance(time, str) else None
        yield {
            "log_id": to_integer(item.get("logId"), "BIGINT"),
            "metric_date": to_date(day),
            "measured_at": to_timestamp_ntz(measured),
            "weight_kg": to_double(item.get("weight")),
            "bmi": to_double(item.get("bmi")),
            "fat_pct": to_double(item.get("fat")),
            "source": as_text(item.get("source")),
        }


def _zone(item: dict[str, Any]) -> Entry:
    name = as_text(item.get("name"))
    return {
        "zone_key": None if name is None else specs.normalize_zone_key(name),
        "zone_name": name,
        "minutes": to_integer(item.get("minutes")),
        "calories_out": to_double(item.get("caloriesOut")),
        "min_bpm": to_integer(item.get("min")),
        "max_bpm": to_integer(item.get("max")),
    }


def heart_rate_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "activities-heart")):
        value = item.get("value")
        yield {
            "metric_date": to_date(item.get("dateTime")),
            "resting_heart_rate": to_integer(_get(value, "restingHeartRate")),
            "zones": [_zone(zone) for zone in _objects(_get(value, "heartRateZones"))],
        }


def nutrition_entries(payload: Any, start_date: date | None) -> Iterator[Entry]:
    """nutrition は 1 ファイル = 1 日。summary は取得日（start_date）の 1 件、明細は foods[] の各記録。"""
    summary = _get(payload, "summary")
    foods = _get(payload, "foods")
    yield {
        "kind": "summary",
        "metric_date": start_date,
        "calories_in": to_integer(_get(summary, "calories")),
        "carbs_g": to_double(_get(summary, "carbs")),
        "fat_g": to_double(_get(summary, "fat")),
        "fiber_g": to_double(_get(summary, "fiber")),
        "protein_g": to_double(_get(summary, "protein")),
        "sodium_mg": to_double(_get(summary, "sodium")),
        "water_ml": to_double(_get(summary, "water")),
        "food_log_count": len(foods) if isinstance(foods, list) else 0,
    }
    for item in _objects(foods):
        logged, values = item.get("loggedFood"), item.get("nutritionalValues")
        # Spark 側の coalesce と同じ: nutritionalValues を優先し、取れなければ loggedFood
        calories = to_integer(_get(values, "calories"))
        yield {
            "kind": "food",
            "log_id": to_integer(item.get("logId"), "BIGINT"),
            "metric_date": to_date(item.get("logDate")),
            "meal_type_id": to_integer(_get(logged, "mealTypeId")),
            "food_id": to_integer(_get(logged, "foodId"), "BIGINT"),
            "food_name": as_text(_get(logged, "name")),
            "brand": as_text(_get(logged, "brand")),
            "amount": to_double(_get(logged, "amount")),
            "unit_name": as_text(_get(logged, "unit", "name")),
            "calories": calories if calories is not None else to_integer(_get(logged, "calories")),
            "carbs_g": to_double(_get(values, "carbs")),
            "fat_g": to_double(_get(values, "fat")),
            "fiber_g": to_double(_get(values, "fiber")),
            "protein_g": to_double(_get(values, "protein")),
            "sodium_mg": to_double(_get(values, "sodium")),
        }


def sleep_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "sleep")):
        summary = _get(item, "levels", "summary")
        yield {
            "log_id": to_integer(item.get("logId"), "BIGINT"),
            "metric_date": to_date(item.get("dateOfSleep")),
            "is_main_sleep": to_boolean(item.get("isMainSleep")),
            "sleep_type": as_text(item.get("type")),
            "start_time": to_timestamp_ntz(item.get("startTime")),
            "end_time": to_timestamp_ntz(item.get("endTime")),
            "minutes_asleep": to_integer(item.get("minutesAsleep")),
            "minutes_awake": to_integer(item.get("minutesAwake")),
            "time_in_bed": to_integer(item.get("timeInBed")),
            "efficiency": to_integer(item.get("efficiency")),
            "stage_summary": summary if isinstance(summary, dict) else None,
        }


def spo2_entries(payload: Any) -> Iterator[Entry]:
    # SpO2 の期間取得だけ、応答のトップレベルが配列
    for item in _objects(payload):
        value = item.get("value")
        yield {
            "metric_date": to_date(item.get("dateTime")),
            "spo2_avg": to_double(_get(value, "avg")),
            "spo2_min": to_double(_get(value, "min")),
            "spo2_max": to_double(_get(value, "max")),
        }


def hrv_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "hrv")):
        yield {
            "metric_date": to_date(item.get("dateTime")),
            "daily_rmssd": to_double(_get(item, "value", "dailyRmssd")),
            "deep_rmssd": to_double(_get(item, "value", "deepRmssd")),
        }


def breathing_rate_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "br")):
        yield {
            "metric_date": to_date(item.get("dateTime")),
            "breathing_rate": to_double(_get(item, "value", "breathingRate")),
        }


def skin_temperature_entries(payload: Any) -> Iterator[Entry]:
    for item in _objects(_get(payload, "tempSkin")):
        yield {
            "metric_date": to_date(item.get("dateTime")),
            "nightly_relative_c": to_double(_get(item, "value", "nightlyRelative")),
            "log_type": as_text(item.get("logType")),
        }


def entries_for(domain: str, envelope: Mapping[str, Any]) -> Iterator[Entry]:
    """ドメインに応じてエンベロープからエントリを取り出す。"""
    payload = envelope.get("payload")
    if domain == "nutrition":
        return nutrition_entries(payload, envelope.get("start_date"))
    extractors = {
        "activities": activities_entries,
        "body_weight": body_weight_entries,
        "heart_rate": heart_rate_entries,
        "sleep": sleep_entries,
        "spo2": spo2_entries,
        "hrv": hrv_entries,
        "breathing_rate": breathing_rate_entries,
        "skin_temperature": skin_temperature_entries,
    }
    if domain not in extractors:
        msg = f"Unknown Fitbit domain: {domain!r}."
        raise ValueError(msg)
    return extractors[domain](payload)
