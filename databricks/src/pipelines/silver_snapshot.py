"""Silver の Spark 側の共通処理: VARIANT からの値の取り出しと「日付ごとに最新のエンベロープを採用」。

手順は参照実装（`reference.py` / `reference_extractors.py`）と同じにする。
- 値は「文字列として取り出してから `try_cast`」。変換できなければ NULL（BR-U2-13）
- 配列は `try_variant_get(..., 'array<variant>')` を `explode` する（配列でなければ 0 行）
- 採用は `row_number() OVER (PARTITION BY キー ORDER BY SNAPSHOT_ORDER DESC NULLS LAST)` の 1 番
"""

from collections.abc import Sequence

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

try:
    from databricks.src.pipelines import bronze_specs, silver_specs
except ImportError:
    import bronze_specs  # type: ignore[import-not-found,no-redef]
    import silver_specs  # type: ignore[import-not-found,no-redef]

# 採用と来歴に使う Bronze の列
LINEAGE_COLUMNS: tuple[str, ...] = ("run_id", *silver_specs.SNAPSHOT_ORDER)
_ADOPTED_SOURCE = "_adopted_source_file"


def read_bronze(spark: SparkSession, domain: str) -> DataFrame:
    """ドメインの Bronze を読む。同じファイルの行は 1 つにする（参照実装の _dedupe と同じ）。"""
    full_name = bronze_specs.bronze_spec_for(domain).full_name
    return spark.read.table(full_name).dropDuplicates(["source_file"])


def text(base: Column, path: str) -> Column:
    return F.try_variant_get(base, path, "string")


def typed(base: Column, path: str, sql_type: str) -> Column:
    """VARIANT の値を Silver の型で取り出す。BOOLEAN だけは文字列を経由しない。"""
    if sql_type == "BOOLEAN":
        return F.try_variant_get(base, path, "boolean")
    if sql_type == "STRING":
        return text(base, path)
    return text(base, path).try_cast(sql_type.lower())


def explode_array(df: DataFrame, base: Column, path: str, alias: str) -> DataFrame:
    """VARIANT の配列の要素ごとに 1 行にする（配列でない・NULL なら 0 行）。"""
    items = F.try_variant_get(base, path, "array<variant>")
    return df.select("*", F.explode(items).alias(alias))


def envelope_dates(bronze: DataFrame) -> DataFrame:
    """エンベロープが含む日付ごとに 1 行（start_date > end_date や NULL なら 0 行）。"""
    dates = F.when(F.col("start_date") <= F.col("end_date"), F.sequence("start_date", "end_date"))
    return bronze.select(F.explode(dates).alias("metric_date"), *LINEAGE_COLUMNS)


def keep_adopted(rows: DataFrame, keys: DataFrame, key_columns: Sequence[str]) -> DataFrame:
    """行のうち、(キー, 自分のエンベロープ) が採用の組と一致するものだけを残す（BR-U2-06〜09）。"""
    order = [F.col(column).desc_nulls_last() for column in silver_specs.SNAPSHOT_ORDER]
    window = Window.partitionBy(*key_columns).orderBy(*order)
    adopted = (
        keys.withColumn("_rank", F.row_number().over(window))
        .where(F.col("_rank") == 1)
        .select(*key_columns, F.col("source_file").alias(_ADOPTED_SOURCE))
    )
    return (
        rows.join(adopted, on=list(key_columns), how="inner")
        .where(F.col("source_file") == F.col(_ADOPTED_SOURCE))
        .drop(_ADOPTED_SOURCE)
    )


def latest_lineage() -> Column:
    """グループ内で SNAPSHOT_ORDER が最大の行の (ingested_at, ..., run_id) の struct。"""
    return F.max(F.struct(*silver_specs.SNAPSHOT_ORDER, "run_id"))


def select_spec(df: DataFrame, spec: silver_specs.SilverTableSpec) -> DataFrame:
    """Silver の定義の列だけを、定義の順序と型で返す（列の型の原本は silver_specs）。"""
    return df.select(*[F.col(c).cast(t.lower()).alias(c) for c, t in spec.columns.items()])
