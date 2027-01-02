"""Silver 層（`fitbit.silver.*`）の定義。PySpark に依存しない。

12 テーブルの名前・キー・列と型・Expectations、`zone_key` / `stage_key` の対応表、
「日付ごとに最新のエンベロープを採用」する並び順をここだけで定義する（唯一の原本）。
`silver_tables.py`（LDP 登録層）と `reference.py`（参照実装）はこれを読むだけにする。
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

CATALOG: Final[str] = "fitbit"
SILVER_SCHEMA: Final[str] = "silver"

# 採用の並び順（すべて降順。BR-U2-06）。run_id はランダムなので使わない
SNAPSHOT_ORDER: Final[tuple[str, ...]] = ("ingested_at", "source_file_modified_at", "source_file")

# どの Silver テーブルにも付ける来歴の列
LINEAGE_COLUMN_TYPES: Final[Mapping[str, str]] = MappingProxyType(
    {"ingested_at": "TIMESTAMP", "run_id": "STRING"}
)

# activities のリソース（Unit 1 の ACTIVITY_TIME_SERIES_RESOURCES と同じ順序）→ (列名, 型)
ACTIVITY_RESOURCE_COLUMNS: Final[Mapping[str, tuple[str, str]]] = MappingProxyType(
    {
        "steps": ("steps", "BIGINT"),
        "calories": ("calories_out", "INT"),
        "distance": ("distance_km", "DOUBLE"),
        "floors": ("floors", "INT"),
        "elevation": ("elevation_m", "DOUBLE"),
        "minutesSedentary": ("minutes_sedentary", "INT"),
        "minutesLightlyActive": ("minutes_lightly_active", "INT"),
        "minutesFairlyActive": ("minutes_fairly_active", "INT"),
        "minutesVeryActive": ("minutes_very_active", "INT"),
    }
)

# heartRateZones[].name → zone_key（下流の dim_heart_rate_zone と同じ 4 値）
ZONE_KEYS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "Out of Range": "out_of_range",
        "Fat Burn": "fat_burn",
        "Cardio": "cardio",
        "Peak": "peak",
    }
)
UNKNOWN_ZONE_KEY: Final[str] = "unknown"

# levels.summary のキー（sleep_type ごと。混ぜない。BR-U2-11）
STAGE_KEYS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "stages": ("deep", "light", "rem", "wake"),
        "classic": ("asleep", "restless", "awake"),
    }
)

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_zone_key(name: str) -> str:
    """ゾーン名を zone_key にする（BR-U2-12）。対応表に無い名前も同じ規則で作る。"""
    if name in ZONE_KEYS:
        return ZONE_KEYS[name]
    normalized = _NON_ALNUM.sub("_", name.lower()).strip("_")
    return normalized or UNKNOWN_ZONE_KEY


def zone_key_sql(column: str) -> str:
    """`normalize_zone_key` と同じ規則の Spark SQL 式（対応表の 4 値も同じ規則で作れる）。

    `lower` は Unicode の大文字も小文字にするが、英数字以外は `_` になるので結果は同じ形になる。
    """
    replaced = f"regexp_replace(lower({column}), '[^a-z0-9]+', '_')"
    trimmed = f"regexp_replace({replaced}, '^_+|_+$', '')"
    return f"CASE WHEN {column} IS NULL THEN NULL WHEN {trimmed} = '' THEN '{UNKNOWN_ZONE_KEY}' ELSE {trimmed} END"


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _non_negative(columns: tuple[str, ...]) -> dict[str, str]:
    return {f"{column}_non_negative": f"{column} IS NULL OR {column} >= 0" for column in columns}


def _between(columns: tuple[str, ...], low: float, high: float) -> dict[str, str]:
    return {
        f"{column}_between_{low:g}_{high:g}".replace("-", "minus_").replace(".", "_"): (
            f"{column} IS NULL OR {column} BETWEEN {low:g} AND {high:g}"
        )
        for column in columns
    }


_DATE_NOT_NULL: Final[dict[str, str]] = {"metric_date_not_null": "metric_date IS NOT NULL"}


@dataclass(frozen=True)
class SilverTableSpec:
    """1 つの Silver マテリアライズドビューの定義。"""

    table_name: str
    domain: str
    keys: tuple[str, ...]
    columns: Mapping[str, str]
    expect_or_drop: Mapping[str, str]
    expect_warn: Mapping[str, str]
    comment: str

    @property
    def full_name(self) -> str:
        return f"{CATALOG}.{SILVER_SCHEMA}.{self.table_name}"


def _spec(
    table_name: str,
    domain: str,
    keys: tuple[str, ...],
    columns: dict[str, str],
    expect_or_drop: dict[str, str],
    expect_warn: dict[str, str],
    comment: str,
) -> SilverTableSpec:
    return SilverTableSpec(
        table_name=table_name,
        domain=domain,
        keys=keys,
        columns=MappingProxyType({**columns, **LINEAGE_COLUMN_TYPES}),
        expect_or_drop=MappingProxyType(expect_or_drop),
        expect_warn=MappingProxyType(expect_warn),
        comment=comment,
    )


_ACTIVITY_COLUMNS = tuple(column for column, _ in ACTIVITY_RESOURCE_COLUMNS.values())
_NUTRIENTS = ("carbs_g", "fat_g", "fiber_g", "protein_g", "sodium_mg")
_SLEEP_MINUTES = ("minutes_asleep", "minutes_awake", "time_in_bed", "total_minutes_asleep")
_SPO2 = ("spo2_avg", "spo2_min", "spo2_max")
_STAGE_KEY_BY_TYPE = " OR ".join(
    f"(sleep_type = '{sleep_type}' AND stage_key IN ({_sql_list(keys)}))"
    for sleep_type, keys in STAGE_KEYS.items()
)

SILVER_TABLE_SPECS: Final[tuple[SilverTableSpec, ...]] = (
    _spec(
        "silver_activities_daily",
        "activities",
        ("metric_date",),
        {"metric_date": "DATE", **dict(ACTIVITY_RESOURCE_COLUMNS.values())},
        {**_DATE_NOT_NULL, **_non_negative(_ACTIVITY_COLUMNS)},
        {"steps_at_most_100000": "steps IS NULL OR steps <= 100000"},
        "日次の活動量（9 リソースを横持ち）。日付×リソースごとに最新のエンベロープを採用する。",
    ),
    _spec(
        "silver_body_weight",
        "body_weight",
        ("log_id",),
        {
            "log_id": "BIGINT",
            "metric_date": "DATE",
            "measured_at": "TIMESTAMP_NTZ",
            "weight_kg": "DOUBLE",
            "bmi": "DOUBLE",
            "fat_pct": "DOUBLE",
            "source": "STRING",
        },
        {
            **_DATE_NOT_NULL,
            "log_id_not_null": "log_id IS NOT NULL",
            "weight_kg_positive": "weight_kg IS NOT NULL AND weight_kg > 0",
        },
        _between(("weight_kg",), 20, 300),
        "体重の記録（1 行 = 1 記録）。measured_at はタイムゾーンを持たない現地時刻。",
    ),
    _spec(
        "silver_heart_rate_daily",
        "heart_rate",
        ("metric_date",),
        {"metric_date": "DATE", "resting_heart_rate": "INT"},
        dict(_DATE_NOT_NULL),
        _between(("resting_heart_rate",), 30, 120),
        "日次の安静時心拍数。",
    ),
    _spec(
        "silver_heart_rate_zones",
        "heart_rate",
        ("metric_date", "zone_key"),
        {
            "metric_date": "DATE",
            "zone_key": "STRING",
            "zone_name": "STRING",
            "minutes": "INT",
            "calories_out": "DOUBLE",
            "min_bpm": "INT",
            "max_bpm": "INT",
        },
        {
            **_DATE_NOT_NULL,
            "zone_key_not_null": "zone_key IS NOT NULL",
            "minutes_non_negative": "minutes IS NOT NULL AND minutes >= 0",
        },
        {
            **_between(("min_bpm", "max_bpm"), 20, 250),
            "zone_key_known": f"zone_key IN ({_sql_list(tuple(ZONE_KEYS.values()))})",
        },
        "日次の心拍ゾーン別の時間（縦持ち）。zone_key は下流の dim_heart_rate_zone と同じ 4 値。",
    ),
    _spec(
        "silver_nutrition_daily",
        "nutrition",
        ("metric_date",),
        {
            "metric_date": "DATE",
            "calories_in": "INT",
            "carbs_g": "DOUBLE",
            "fat_g": "DOUBLE",
            "fiber_g": "DOUBLE",
            "protein_g": "DOUBLE",
            "sodium_mg": "DOUBLE",
            "water_ml": "DOUBLE",
            "food_log_count": "INT",
        },
        {**_DATE_NOT_NULL, **_non_negative(("calories_in", *_NUTRIENTS, "water_ml"))},
        {},
        "日次の摂取栄養の合計（食事記録の summary）。",
    ),
    _spec(
        "silver_food_logs",
        "nutrition",
        ("log_id",),
        {
            "log_id": "BIGINT",
            "metric_date": "DATE",
            "meal_type_id": "INT",
            "food_id": "BIGINT",
            "food_name": "STRING",
            "brand": "STRING",
            "amount": "DOUBLE",
            "unit_name": "STRING",
            "calories": "INT",
            "carbs_g": "DOUBLE",
            "fat_g": "DOUBLE",
            "fiber_g": "DOUBLE",
            "protein_g": "DOUBLE",
            "sodium_mg": "DOUBLE",
        },
        {
            **_DATE_NOT_NULL,
            "log_id_not_null": "log_id IS NOT NULL",
            **_non_negative(("calories", *_NUTRIENTS)),
        },
        {},
        "食事記録の明細（1 行 = 1 記録）。",
    ),
    _spec(
        "silver_sleep_daily",
        "sleep",
        ("metric_date",),
        {
            "metric_date": "DATE",
            "main_log_id": "BIGINT",
            "sleep_type": "STRING",
            "start_time": "TIMESTAMP_NTZ",
            "end_time": "TIMESTAMP_NTZ",
            "minutes_asleep": "INT",
            "minutes_awake": "INT",
            "time_in_bed": "INT",
            "efficiency": "INT",
            "total_minutes_asleep": "INT",
            "sleep_log_count": "INT",
        },
        {
            **_DATE_NOT_NULL,
            **_non_negative(_SLEEP_MINUTES),
            "efficiency_between_0_100": "efficiency IS NULL OR efficiency BETWEEN 0 AND 100",
        },
        {},
        "日次の睡眠。主睡眠（isMainSleep）の値と、昼寝を含むその日の合計。時刻は現地時刻。",
    ),
    _spec(
        "silver_sleep_stages",
        "sleep",
        ("log_id", "stage_key"),
        {
            "log_id": "BIGINT",
            "stage_key": "STRING",
            "metric_date": "DATE",
            "is_main_sleep": "BOOLEAN",
            "sleep_type": "STRING",
            "minutes": "INT",
            "stage_count": "INT",
        },
        {
            **_DATE_NOT_NULL,
            "log_id_not_null": "log_id IS NOT NULL",
            "stage_key_not_null": "stage_key IS NOT NULL",
            "minutes_non_negative": "minutes IS NOT NULL AND minutes >= 0",
        },
        {"stage_key_matches_sleep_type": _STAGE_KEY_BY_TYPE},
        "睡眠ステージ別の時間（縦持ち）。stages 型と classic 型のキーは混ぜない。",
    ),
    _spec(
        "silver_spo2_daily",
        "spo2",
        ("metric_date",),
        {"metric_date": "DATE", "spo2_avg": "DOUBLE", "spo2_min": "DOUBLE", "spo2_max": "DOUBLE"},
        {**_DATE_NOT_NULL, **_between(_SPO2, 0, 100)},
        {
            "spo2_min_at_least_80": "spo2_min IS NULL OR spo2_min >= 80",
            "spo2_min_avg_max_ordered": (
                "spo2_min IS NULL OR spo2_avg IS NULL OR spo2_max IS NULL"
                " OR (spo2_min <= spo2_avg AND spo2_avg <= spo2_max)"
            ),
        },
        "日次の SpO2（平均・最小・最大）。",
    ),
    _spec(
        "silver_hrv_daily",
        "hrv",
        ("metric_date",),
        {"metric_date": "DATE", "daily_rmssd": "DOUBLE", "deep_rmssd": "DOUBLE"},
        dict(_DATE_NOT_NULL),
        _between(("daily_rmssd", "deep_rmssd"), 0, 300),
        "日次の心拍変動（RMSSD）。",
    ),
    _spec(
        "silver_breathing_rate_daily",
        "breathing_rate",
        ("metric_date",),
        {"metric_date": "DATE", "breathing_rate": "DOUBLE"},
        dict(_DATE_NOT_NULL),
        _between(("breathing_rate",), 4, 40),
        "日次の呼吸数（回/分）。",
    ),
    _spec(
        "silver_skin_temperature_daily",
        "skin_temperature",
        ("metric_date",),
        {"metric_date": "DATE", "nightly_relative_c": "DOUBLE", "log_type": "STRING"},
        dict(_DATE_NOT_NULL),
        _between(("nightly_relative_c",), -5, 5),
        "日次の皮膚温の変化（基準からの差、℃）。",
    ),
)


def silver_spec_for(table_name: str) -> SilverTableSpec:
    """テーブル名から Silver の定義を返す。未知の名前は ValueError。"""
    for spec in SILVER_TABLE_SPECS:
        if spec.table_name == table_name:
            return spec
    msg = f"Unknown Silver table: {table_name!r}."
    raise ValueError(msg)


def silver_specs_for_domain(domain: str) -> tuple[SilverTableSpec, ...]:
    """ドメインから作る Silver の定義（1〜2 個）を返す。"""
    return tuple(spec for spec in SILVER_TABLE_SPECS if spec.domain == domain)
