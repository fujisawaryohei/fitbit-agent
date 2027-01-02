"""Unit 2 PR #4: Silver の LDP 登録層（silver_tables）のテスト。

CI には PySpark が無いので、`pyspark` を偽のモジュールに差し替えて import し、
12 個のマテリアライズドビューが正しい名前・コメント・Expectations で登録されることを確かめる。
Spark の変換そのものは dev 環境で参照実装と突き合わせる。
"""

import importlib
import sys
import types
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from databricks.src.pipelines import silver_specs as specs

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPELINES_DIR = REPO_ROOT / "databricks" / "src" / "pipelines"
PIPELINE_YAML = REPO_ROOT / "databricks" / "resources" / "fitbit_pipeline.yml"
_SPARK_MODULES = (
    "databricks.src.pipelines.silver_tables",
    "databricks.src.pipelines.silver_snapshot",
)


@dataclass
class _Wrapped:
    """デコレータが包んだ関数。どの Expectations がどの順に付いたかを覚える。"""

    inner: Any
    kind: str
    constraints: dict[str, str]


@dataclass
class _Recorder:
    views: list[tuple[str, str, Any]] = field(default_factory=list)

    def materialized_view(self, *, name: str, comment: str) -> Any:
        def decorator(function: Any) -> Any:
            self.views.append((name, comment, function))
            return function

        return decorator

    @staticmethod
    def expectation(kind: str) -> Any:
        def factory(constraints: dict[str, str]) -> Any:
            return lambda function: _Wrapped(function, kind, dict(constraints))

        return factory


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Recorder]:
    recorded = _Recorder()
    pyspark = types.ModuleType("pyspark")
    pipelines = types.ModuleType("pyspark.pipelines")
    pipelines.materialized_view = recorded.materialized_view  # type: ignore[attr-defined]
    pipelines.expect_all = _Recorder.expectation("expect_all")  # type: ignore[attr-defined]
    pipelines.expect_all_or_drop = _Recorder.expectation("expect_all_or_drop")  # type: ignore[attr-defined]
    sql = types.ModuleType("pyspark.sql")
    functions = types.ModuleType("pyspark.sql.functions")
    functions.col = lambda name: ("col", name)  # type: ignore[attr-defined]
    builder = types.SimpleNamespace(getOrCreate=lambda: object())
    sql.SparkSession = types.SimpleNamespace(builder=builder)  # type: ignore[attr-defined]
    for name in ("Column", "DataFrame", "Window"):
        setattr(sql, name, object)
    sql.functions = functions  # type: ignore[attr-defined]
    pyspark.pipelines = pipelines  # type: ignore[attr-defined]
    pyspark.sql = sql  # type: ignore[attr-defined]
    for module_name, module in {
        "pyspark": pyspark,
        "pyspark.pipelines": pipelines,
        "pyspark.sql": sql,
        "pyspark.sql.functions": functions,
    }.items():
        monkeypatch.setitem(sys.modules, module_name, module)
    for module_name in _SPARK_MODULES:
        monkeypatch.delitem(sys.modules, module_name, raising=False)

    importlib.import_module("databricks.src.pipelines.silver_tables")
    yield recorded
    for module_name in _SPARK_MODULES:
        sys.modules.pop(module_name, None)


def test_registers_twelve_materialized_views(recorder: _Recorder) -> None:
    assert [name for name, _, _ in recorder.views] == [
        s.full_name for s in specs.SILVER_TABLE_SPECS
    ]
    assert [comment for _, comment, _ in recorder.views] == [
        s.comment for s in specs.SILVER_TABLE_SPECS
    ]


def test_expectations_come_from_silver_specs(recorder: _Recorder) -> None:
    for (_, _, registered), spec in zip(recorder.views, specs.SILVER_TABLE_SPECS, strict=True):
        # 外側が expect_all_or_drop、その内側に（あれば）expect_all、一番内側がビューの関数
        assert isinstance(registered, _Wrapped)
        assert (registered.kind, registered.constraints) == (
            "expect_all_or_drop",
            dict(spec.expect_or_drop),
        )
        inner = registered.inner
        if spec.expect_warn:
            assert isinstance(inner, _Wrapped)
            assert (inner.kind, inner.constraints) == ("expect_all", dict(spec.expect_warn))
            inner = inner.inner
        assert callable(inner)
        assert not isinstance(inner, _Wrapped)


def test_every_spec_has_a_builder(recorder: _Recorder) -> None:
    module = sys.modules["databricks.src.pipelines.silver_tables"]
    assert list(module.BUILDERS) == [s.table_name for s in specs.SILVER_TABLE_SPECS]


def test_spark_layer_keeps_no_pickle_and_no_logging_of_values() -> None:
    for name in ("silver_tables.py", "silver_snapshot.py"):
        source = (PIPELINES_DIR / name).read_text(encoding="utf-8")
        assert "pickle" not in source
        assert "print(" not in source
        assert "logging" not in source


def test_pipeline_runs_bronze_and_silver_sources() -> None:
    loaded = yaml.safe_load(PIPELINE_YAML.read_text(encoding="utf-8"))
    pipeline = loaded["resources"]["pipelines"]["fitbit_pipeline"]
    libraries = [
        (PIPELINE_YAML.parent / lib["file"]["path"]).resolve() for lib in pipeline["libraries"]
    ]
    assert libraries == [PIPELINES_DIR / "bronze_tables.py", PIPELINES_DIR / "silver_tables.py"]
    assert all(path.is_file() for path in libraries)
