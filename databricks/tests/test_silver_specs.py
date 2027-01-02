"""Unit 2 PR #4: Silver の定義（silver_specs）が Functional Design と一致することのテスト。"""

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from databricks.src.ingestion.schemas import ACTIVITY_TIME_SERIES_RESOURCES
from databricks.src.pipelines import bronze_specs
from databricks.src.pipelines import silver_specs as specs

LINEAGE = {"ingested_at": "TIMESTAMP", "run_id": "STRING"}

# Functional Design 4 章（D1: 現地時刻の 3 列は TIMESTAMP_NTZ）
EXPECTED_COLUMNS: dict[str, dict[str, str]] = {
    "silver_activities_daily": {
        "metric_date": "DATE",
        "steps": "BIGINT",
        "calories_out": "INT",
        "distance_km": "DOUBLE",
        "floors": "INT",
        "elevation_m": "DOUBLE",
        "minutes_sedentary": "INT",
        "minutes_lightly_active": "INT",
        "minutes_fairly_active": "INT",
        "minutes_very_active": "INT",
    },
    "silver_body_weight": {
        "log_id": "BIGINT",
        "metric_date": "DATE",
        "measured_at": "TIMESTAMP_NTZ",
        "weight_kg": "DOUBLE",
        "bmi": "DOUBLE",
        "fat_pct": "DOUBLE",
        "source": "STRING",
    },
    "silver_heart_rate_daily": {"metric_date": "DATE", "resting_heart_rate": "INT"},
    "silver_heart_rate_zones": {
        "metric_date": "DATE",
        "zone_key": "STRING",
        "zone_name": "STRING",
        "minutes": "INT",
        "calories_out": "DOUBLE",
        "min_bpm": "INT",
        "max_bpm": "INT",
    },
    "silver_nutrition_daily": {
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
    "silver_food_logs": {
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
    "silver_sleep_daily": {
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
    "silver_sleep_stages": {
        "log_id": "BIGINT",
        "stage_key": "STRING",
        "metric_date": "DATE",
        "is_main_sleep": "BOOLEAN",
        "sleep_type": "STRING",
        "minutes": "INT",
        "stage_count": "INT",
    },
    "silver_spo2_daily": {
        "metric_date": "DATE",
        "spo2_avg": "DOUBLE",
        "spo2_min": "DOUBLE",
        "spo2_max": "DOUBLE",
    },
    "silver_hrv_daily": {"metric_date": "DATE", "daily_rmssd": "DOUBLE", "deep_rmssd": "DOUBLE"},
    "silver_breathing_rate_daily": {"metric_date": "DATE", "breathing_rate": "DOUBLE"},
    "silver_skin_temperature_daily": {
        "metric_date": "DATE",
        "nightly_relative_c": "DOUBLE",
        "log_type": "STRING",
    },
}

EXPECTED_KEYS = {
    "silver_body_weight": ("log_id",),
    "silver_heart_rate_zones": ("metric_date", "zone_key"),
    "silver_food_logs": ("log_id",),
    "silver_sleep_stages": ("log_id", "stage_key"),
}

_SQL_WORDS = {"is", "not", "null", "or", "and", "between", "in"}


def test_twelve_silver_tables_in_fitbit_silver() -> None:
    assert [s.table_name for s in specs.SILVER_TABLE_SPECS] == list(EXPECTED_COLUMNS)
    for spec in specs.SILVER_TABLE_SPECS:
        assert spec.full_name == f"fitbit.silver.{spec.table_name}"
        assert spec.comment


def test_columns_match_functional_design_plus_lineage() -> None:
    for spec in specs.SILVER_TABLE_SPECS:
        assert dict(spec.columns) == {**EXPECTED_COLUMNS[spec.table_name], **LINEAGE}


def test_keys_match_functional_design() -> None:
    for spec in specs.SILVER_TABLE_SPECS:
        assert spec.keys == EXPECTED_KEYS.get(spec.table_name, ("metric_date",))
        assert set(spec.keys) <= set(spec.columns)


def test_every_bronze_domain_feeds_silver() -> None:
    assert {s.domain for s in specs.SILVER_TABLE_SPECS} == set(bronze_specs.DOMAINS)
    assert [s.table_name for s in specs.silver_specs_for_domain("sleep")] == [
        "silver_sleep_daily",
        "silver_sleep_stages",
    ]


def test_activity_resources_match_unit1_in_order() -> None:
    assert tuple(specs.ACTIVITY_RESOURCE_COLUMNS) == ACTIVITY_TIME_SERIES_RESOURCES


def test_every_table_drops_rows_without_metric_date() -> None:
    for spec in specs.SILVER_TABLE_SPECS:
        assert spec.expect_or_drop["metric_date_not_null"] == "metric_date IS NOT NULL"


def test_expectation_names_are_unique_and_constraints_use_own_columns() -> None:
    for spec in specs.SILVER_TABLE_SPECS:
        assert not set(spec.expect_or_drop) & set(spec.expect_warn), spec.table_name
        for name, constraint in {**spec.expect_or_drop, **spec.expect_warn}.items():
            assert re.fullmatch(r"[a-z0-9_]+", name), name
            without_literals = re.sub(r"'[^']*'", "", constraint)
            words = set(re.findall(r"[a-z_][a-z0-9_]*", without_literals.lower()))
            assert words - _SQL_WORDS <= set(spec.columns), (spec.table_name, constraint)


@pytest.mark.parametrize(
    ("table", "drop_names", "warn_names"),
    [
        (
            "silver_body_weight",
            {"log_id_not_null", "weight_kg_positive"},
            {"weight_kg_between_20_300"},
        ),
        (
            "silver_heart_rate_zones",
            {"zone_key_not_null", "minutes_non_negative"},
            {"zone_key_known"},
        ),
        (
            "silver_sleep_stages",
            {"log_id_not_null", "stage_key_not_null"},
            {"stage_key_matches_sleep_type"},
        ),
        (
            "silver_spo2_daily",
            {"spo2_avg_between_0_100"},
            {"spo2_min_at_least_80", "spo2_min_avg_max_ordered"},
        ),
        (
            "silver_sleep_daily",
            {"efficiency_between_0_100", "total_minutes_asleep_non_negative"},
            set(),
        ),
        ("silver_skin_temperature_daily", set(), {"nightly_relative_c_between_minus_5_5"}),
    ],
)
def test_key_expectations_from_business_rules(
    table: str, drop_names: set[str], warn_names: set[str]
) -> None:
    spec = specs.silver_spec_for(table)
    assert drop_names <= set(spec.expect_or_drop)
    assert warn_names <= set(spec.expect_warn)


def test_activities_drop_negative_values_and_warn_on_huge_steps() -> None:
    spec = specs.silver_spec_for("silver_activities_daily")
    for column, _ in specs.ACTIVITY_RESOURCE_COLUMNS.values():
        assert spec.expect_or_drop[f"{column}_non_negative"] == f"{column} IS NULL OR {column} >= 0"
    assert spec.expect_warn == {"steps_at_most_100000": "steps IS NULL OR steps <= 100000"}


def test_zone_and_stage_key_contracts_for_unit3() -> None:
    assert tuple(specs.ZONE_KEYS.values()) == ("out_of_range", "fat_burn", "cardio", "peak")
    assert specs.STAGE_KEYS == {
        "stages": ("deep", "light", "rem", "wake"),
        "classic": ("asleep", "restless", "awake"),
    }
    warn = specs.silver_spec_for("silver_heart_rate_zones").expect_warn["zone_key_known"]
    assert warn == "zone_key IN ('out_of_range', 'fat_burn', 'cardio', 'peak')"


def test_zone_key_sql_follows_the_same_steps() -> None:
    sql = specs.zone_key_sql("zone_name")
    assert "lower(zone_name)" in sql
    assert "'[^a-z0-9]+', '_'" in sql
    assert "'^_+|_+$', ''" in sql
    assert "THEN 'unknown'" in sql


def test_definitions_are_immutable_and_unknown_table_raises() -> None:
    spec = specs.SILVER_TABLE_SPECS[0]
    with pytest.raises(TypeError):
        spec.columns["x"] = "INT"  # type: ignore[index]
    with pytest.raises(TypeError):
        spec.expect_or_drop["x"] = "TRUE"  # type: ignore[index]
    with pytest.raises(AttributeError):
        spec.table_name = "other"  # type: ignore[misc]
    with pytest.raises(ValueError, match="Unknown Silver table"):
        specs.silver_spec_for("silver_steps")


# BR-PBT-U2-01: zone_key の正規化
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Out of Range", "out_of_range"),
        ("Fat Burn", "fat_burn"),
        ("Cardio", "cardio"),
        ("Peak", "peak"),
        ("  Custom -- Zone!! ", "custom_zone"),
        ("!!!", "unknown"),
        ("", "unknown"),
    ],
)
def test_normalize_zone_key_examples(name: str, expected: str) -> None:
    assert specs.normalize_zone_key(name) == expected


@given(st.text())
def test_pbt_zone_key_is_always_well_formed_and_deterministic(name: str) -> None:
    key = specs.normalize_zone_key(name)
    assert re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", key)
    assert specs.normalize_zone_key(name) == key
