"""Silver 層の LDP 登録層。12 個のマテリアライズドビューと Expectations を登録する。

各ビューは Bronze を読み、「日付ごとに最新のエンベロープを採用」して行を作る（Functional Design 3.2・3.3）。
手順は参照実装（`reference.py`）と同じで、列の型・Expectations・zone_key の式は `silver_specs` から読む。
身体の実測値はログに出さない。
"""

from collections.abc import Callable

from pyspark import pipelines as dp
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

try:
    from databricks.src.pipelines import silver_snapshot as snap
    from databricks.src.pipelines import silver_specs as specs
except ImportError:
    import silver_snapshot as snap  # type: ignore[import-not-found,no-redef]
    import silver_specs as specs  # type: ignore[import-not-found,no-redef]

spark = SparkSession.builder.getOrCreate()

Builder = Callable[[], DataFrame]
_ITEM = F.col("item")
_PAYLOAD = F.col("payload")


def _dated(domain: str, path: str, base: Column = _PAYLOAD) -> tuple[DataFrame, DataFrame]:
    """(配列の要素ごとの行, 採用キー) を返す。要素は `item` 列。"""
    bronze = snap.read_bronze(spark, domain)
    return snap.explode_array(bronze, base, path, "item"), snap.envelope_dates(bronze)


def _adopt_by_date(items: DataFrame, keys: DataFrame, *columns: Column) -> DataFrame:
    rows = items.select(*snap.LINEAGE_COLUMNS, *columns)
    return snap.keep_adopted(rows, keys, ["metric_date"])


def _date(path: str = "$.dateTime") -> Column:
    return snap.typed(_ITEM, path, "DATE").alias("metric_date")


def _value(path: str, sql_type: str, alias: str) -> Column:
    return snap.typed(_ITEM, path, sql_type).alias(alias)


def activities_daily() -> DataFrame:
    """(日付, リソース) ごとに採用し、日付ごとに 9 リソースを横に並べる（BR-U2-08）。"""
    bronze = snap.read_bronze(spark, "activities")
    rows, keys = [], []
    for resource, (_, sql_type) in specs.ACTIVITY_RESOURCE_COLUMNS.items():
        path = f"$['activities-{resource}']"
        items = snap.explode_array(bronze, _PAYLOAD, path, "item")
        rows.append(
            items.select(
                *snap.LINEAGE_COLUMNS,
                _date(),
                F.lit(resource).alias("resource"),
                snap.typed(_ITEM, "$.value", sql_type).cast("double").alias("value"),
            )
        )
        present = F.try_variant_get(_PAYLOAD, path, "variant").isNotNull()
        keys.append(
            snap.envelope_dates(bronze.where(present)).withColumn("resource", F.lit(resource))
        )
    adopted = snap.keep_adopted(_union(rows), _union(keys), ["metric_date", "resource"])
    columns = [
        F.max(F.when(F.col("resource") == resource, F.col("value"))).alias(column)
        for resource, (column, _) in specs.ACTIVITY_RESOURCE_COLUMNS.items()
    ]
    daily = adopted.groupBy("metric_date").agg(*columns, snap.latest_lineage().alias("_latest"))
    return daily.select(
        "*",
        F.col("_latest.ingested_at").alias("ingested_at"),
        F.col("_latest.run_id").alias("run_id"),
    )


def _union(frames: list[DataFrame]) -> DataFrame:
    result = frames[0]
    for frame in frames[1:]:
        result = result.unionByName(frame)
    return result


def body_weight() -> DataFrame:
    items, keys = _dated("body_weight", "$.weight")
    measured = F.concat(snap.text(_ITEM, "$.date"), F.lit("T"), snap.text(_ITEM, "$.time"))
    return _adopt_by_date(
        items,
        keys,
        _value("$.logId", "BIGINT", "log_id"),
        _date("$.date"),
        measured.try_cast("timestamp_ntz").alias("measured_at"),
        _value("$.weight", "DOUBLE", "weight_kg"),
        _value("$.bmi", "DOUBLE", "bmi"),
        _value("$.fat", "DOUBLE", "fat_pct"),
        _value("$.source", "STRING", "source"),
    )


def _heart_entries() -> DataFrame:
    items, keys = _dated("heart_rate", "$['activities-heart']")
    return _adopt_by_date(
        items, keys, _date(), _value("$.value.restingHeartRate", "INT", "resting_heart_rate"), _ITEM
    )


def heart_rate_daily() -> DataFrame:
    return _heart_entries()


def heart_rate_zones() -> DataFrame:
    zones = snap.explode_array(_heart_entries(), _ITEM, "$.value.heartRateZones", "zone")
    zone = F.col("zone")
    return zones.select(
        "*",
        snap.text(zone, "$.name").alias("zone_name"),
        snap.typed(zone, "$.minutes", "INT").alias("minutes"),
        snap.typed(zone, "$.caloriesOut", "DOUBLE").alias("calories_out"),
        snap.typed(zone, "$.min", "INT").alias("min_bpm"),
        snap.typed(zone, "$.max", "INT").alias("max_bpm"),
    ).withColumn("zone_key", F.expr(specs.zone_key_sql("zone_name")))


def nutrition_daily() -> DataFrame:
    """nutrition は 1 ファイル = 1 日。日付は取得日（start_date）。"""
    bronze = snap.read_bronze(spark, "nutrition")
    foods = F.try_variant_get(_PAYLOAD, "$.foods", "array<variant>")
    summary = {
        "calories_in": ("calories", "INT"),
        "carbs_g": ("carbs", "DOUBLE"),
        "fat_g": ("fat", "DOUBLE"),
        "fiber_g": ("fiber", "DOUBLE"),
        "protein_g": ("protein", "DOUBLE"),
        "sodium_mg": ("sodium", "DOUBLE"),
        "water_ml": ("water", "DOUBLE"),
    }
    rows = bronze.select(
        *snap.LINEAGE_COLUMNS,
        F.col("start_date").alias("metric_date"),
        *[snap.typed(_PAYLOAD, f"$.summary.{key}", t).alias(c) for c, (key, t) in summary.items()],
        F.coalesce(F.array_size(foods), F.lit(0)).alias("food_log_count"),
    )
    return snap.keep_adopted(rows, snap.envelope_dates(bronze), ["metric_date"])


def food_logs() -> DataFrame:
    items, keys = _dated("nutrition", "$.foods")
    calories = F.coalesce(
        snap.typed(_ITEM, "$.nutritionalValues.calories", "INT"),
        snap.typed(_ITEM, "$.loggedFood.calories", "INT"),
    )
    nutrients = {"carbs_g": "carbs", "fat_g": "fat", "fiber_g": "fiber", "protein_g": "protein"}
    return _adopt_by_date(
        items,
        keys,
        _value("$.logId", "BIGINT", "log_id"),
        _date("$.logDate"),
        _value("$.loggedFood.mealTypeId", "INT", "meal_type_id"),
        _value("$.loggedFood.foodId", "BIGINT", "food_id"),
        _value("$.loggedFood.name", "STRING", "food_name"),
        _value("$.loggedFood.brand", "STRING", "brand"),
        _value("$.loggedFood.amount", "DOUBLE", "amount"),
        _value("$.loggedFood.unit.name", "STRING", "unit_name"),
        calories.alias("calories"),
        *[_value(f"$.nutritionalValues.{k}", "DOUBLE", c) for c, k in nutrients.items()],
        _value("$.nutritionalValues.sodium", "DOUBLE", "sodium_mg"),
    )


def _sleep_entries() -> DataFrame:
    items, keys = _dated("sleep", "$.sleep")
    return _adopt_by_date(
        items,
        keys,
        _value("$.logId", "BIGINT", "log_id"),
        _date("$.dateOfSleep"),
        _value("$.isMainSleep", "BOOLEAN", "is_main_sleep"),
        _value("$.type", "STRING", "sleep_type"),
        _value("$.startTime", "TIMESTAMP_NTZ", "start_time"),
        _value("$.endTime", "TIMESTAMP_NTZ", "end_time"),
        _value("$.minutesAsleep", "INT", "minutes_asleep"),
        _value("$.minutesAwake", "INT", "minutes_awake"),
        _value("$.timeInBed", "INT", "time_in_bed"),
        _value("$.efficiency", "INT", "efficiency"),
        _ITEM,
    )


_MAIN_SLEEP_COLUMNS = (
    "sleep_type",
    "start_time",
    "end_time",
    "minutes_asleep",
    "minutes_awake",
    "time_in_bed",
    "efficiency",
)


def sleep_daily() -> DataFrame:
    """主睡眠（isMainSleep）の値と、その日の全記録の合計。主睡眠が無い日は主睡眠の列が NULL。"""
    entries = _sleep_entries()
    order = [F.col(c).desc_nulls_last() for c in ("is_main_sleep", "minutes_asleep", "log_id")]
    ranked = entries.withColumn(
        "_rank", F.row_number().over(Window.partitionBy("metric_date").orderBy(*order))
    )
    is_main = F.col("is_main_sleep") == F.lit(True)
    main = ranked.where(F.col("_rank") == 1).select(
        "metric_date",
        F.when(is_main, F.col("log_id")).alias("main_log_id"),
        *[F.when(is_main, F.col(c)).alias(c) for c in _MAIN_SLEEP_COLUMNS],
    )
    totals = entries.groupBy("metric_date").agg(
        F.sum("minutes_asleep").alias("total_minutes_asleep"),
        F.count(F.lit(1)).alias("sleep_log_count"),
        snap.latest_lineage().alias("_latest"),
    )
    return main.join(totals, on="metric_date").select(
        "*",
        F.col("_latest.ingested_at").alias("ingested_at"),
        F.col("_latest.run_id").alias("run_id"),
    )


def sleep_stages() -> DataFrame:
    """levels.summary のキーをそのまま stage_key にして縦に展開する（BR-U2-11）。"""
    summary = F.try_variant_get(_ITEM, "$.levels.summary", "map<string, variant>")
    stages = _sleep_entries().select("*", F.explode(summary).alias("stage_key", "stage"))
    stage = F.col("stage")
    return stages.select(
        "*",
        snap.typed(stage, "$.minutes", "INT").alias("minutes"),
        snap.typed(stage, "$.count", "INT").alias("stage_count"),
    )


def _simple_daily(domain: str, path: str, values: dict[str, tuple[str, str]]) -> Builder:
    def build() -> DataFrame:
        items, keys = _dated(domain, path)
        columns = [_value(p, t, column) for column, (p, t) in values.items()]
        return _adopt_by_date(items, keys, _date(), *columns)

    return build


BUILDERS: dict[str, Builder] = {
    "silver_activities_daily": activities_daily,
    "silver_body_weight": body_weight,
    "silver_heart_rate_daily": heart_rate_daily,
    "silver_heart_rate_zones": heart_rate_zones,
    "silver_nutrition_daily": nutrition_daily,
    "silver_food_logs": food_logs,
    "silver_sleep_daily": sleep_daily,
    "silver_sleep_stages": sleep_stages,
    # SpO2 の期間取得だけ、応答のトップレベルが配列
    "silver_spo2_daily": _simple_daily(
        "spo2",
        "$",
        {
            "spo2_avg": ("$.value.avg", "DOUBLE"),
            "spo2_min": ("$.value.min", "DOUBLE"),
            "spo2_max": ("$.value.max", "DOUBLE"),
        },
    ),
    "silver_hrv_daily": _simple_daily(
        "hrv",
        "$.hrv",
        {
            "daily_rmssd": ("$.value.dailyRmssd", "DOUBLE"),
            "deep_rmssd": ("$.value.deepRmssd", "DOUBLE"),
        },
    ),
    "silver_breathing_rate_daily": _simple_daily(
        "breathing_rate", "$.br", {"breathing_rate": ("$.value.breathingRate", "DOUBLE")}
    ),
    "silver_skin_temperature_daily": _simple_daily(
        "skin_temperature",
        "$.tempSkin",
        {
            "nightly_relative_c": ("$.value.nightlyRelative", "DOUBLE"),
            "log_type": ("$.logType", "STRING"),
        },
    ),
}

Decorator = Callable[[Builder], Builder]


def _register_silver_view(spec: specs.SilverTableSpec, build: Builder) -> None:
    def _materialized_view() -> DataFrame:
        return snap.select_spec(build(), spec)

    # `@dp.materialized_view` の下に `@dp.expect_all_or_drop` / `@dp.expect_all` を重ねるのと同じ。
    # PySpark の型が無い CI でも mypy の strict を通すため、型を付けて呼ぶ
    view: Builder = _materialized_view
    if spec.expect_warn:
        warn: Decorator = dp.expect_all(dict(spec.expect_warn))
        view = warn(view)
    drop: Decorator = dp.expect_all_or_drop(dict(spec.expect_or_drop))
    register: Callable[[Builder], object] = dp.materialized_view(
        name=spec.full_name, comment=spec.comment
    )
    register(drop(view))


for _spec in specs.SILVER_TABLE_SPECS:
    _register_silver_view(_spec, BUILDERS[_spec.table_name])
