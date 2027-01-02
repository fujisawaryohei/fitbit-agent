"""Bronze 層の LDP 登録層。`bronze_specs` の定義を読み、9 つの Streaming Table を登録する。

Auto Loader で各ドメインの Raw JSON を読み、来歴のメタデータ列を足すだけで、変換・絞り込みはしない
（BR-U2-03）。定義の値は `bronze_specs.py` にあり、このファイルには持たない。
"""

from collections.abc import Callable

from pyspark import pipelines as dp
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

try:
    # CI・ローカル（リポジトリのルートが sys.path にある）
    from databricks.src.pipelines import bronze_specs as specs
except ImportError:
    # パイプライン実行時はこのフォルダ（パイプラインのルート）が sys.path に入る
    import bronze_specs as specs  # type: ignore[import-not-found,no-redef]

spark = SparkSession.builder.getOrCreate()


def _register_bronze_table(spec: specs.BronzeTableSpec) -> None:
    def _bronze_table() -> DataFrame:
        metadata_columns = [
            F.expr(expression).alias(column)
            for column, expression in specs.METADATA_COLUMN_EXPRESSIONS.items()
        ]
        return (
            spark.readStream.format("cloudFiles")
            .options(**specs.AUTO_LOADER_OPTIONS)
            .load(spec.source_path)
            .select("*", *metadata_columns)
        )

    # `@dp.table(...)` と同じ。PySpark の型が無い CI でも mypy の strict を通すため、型を付けて呼ぶ
    register: Callable[[Callable[[], DataFrame]], object] = dp.table(
        name=spec.full_name, comment=spec.comment
    )
    register(_bronze_table)


for _spec in specs.BRONZE_TABLE_SPECS:
    _register_bronze_table(_spec)
