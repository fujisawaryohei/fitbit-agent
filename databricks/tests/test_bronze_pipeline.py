"""Unit 2 PR #3: Bronze 層（定義・LDP 登録層・カタログ初期化 SQL・パイプライン設定）のテスト。

CI には PySpark が無いので、`bronze_tables.py` は偽の `pyspark` モジュールに差し替えて import する。
"""

import fnmatch
import importlib
import re
import sys
import types
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]
from hypothesis import given, settings
from hypothesis import strategies as st

from databricks.src.ingestion.schemas import DEFAULT_VOLUME_ROOT, FitbitDomain, RawPayloadEnvelope
from databricks.src.ingestion.volume_writer import VolumeRawWriter
from databricks.src.pipelines import bronze_specs as specs

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPELINES_DIR = REPO_ROOT / "databricks" / "src" / "pipelines"
PIPELINE_YAML = REPO_ROOT / "databricks" / "resources" / "fitbit_pipeline.yml"
BUNDLE_YAML = REPO_ROOT / "databricks.yml"
SETUP_SQL = PIPELINES_DIR / "setup_catalog.sql"


# ---------------------------------------------------------------------------
# 定義（bronze_specs）と Unit 1 の整合
# ---------------------------------------------------------------------------


def test_domains_match_unit1_fitbit_domains_in_order() -> None:
    assert tuple(domain.value for domain in FitbitDomain) == specs.DOMAINS


def test_volume_root_matches_unit1_write_location() -> None:
    assert specs.VOLUME_ROOT == DEFAULT_VOLUME_ROOT


def test_nine_bronze_tables_all_target_fitbit_bronze() -> None:
    assert len(specs.BRONZE_TABLE_SPECS) == 9
    for spec in specs.BRONZE_TABLE_SPECS:
        assert spec.table_name == f"raw_{spec.domain}"
        assert spec.full_name == f"fitbit.bronze.raw_{spec.domain}"
        assert spec.source_path == f"/Volumes/fitbit/bronze/raw_landing/{spec.domain}/"
        assert spec.comment
    assert len({spec.full_name for spec in specs.BRONZE_TABLE_SPECS}) == 9


def test_schema_hints_cover_every_envelope_field_with_payload_as_variant() -> None:
    # Unit 1 のエンベロープの列が増減したら、ここで気づく
    assert set(specs.ENVELOPE_COLUMN_TYPES) == set(RawPayloadEnvelope.model_fields)
    assert specs.ENVELOPE_COLUMN_TYPES["payload"] == "VARIANT"
    hints = specs.AUTO_LOADER_OPTIONS["cloudFiles.schemaHints"]
    parsed = dict(part.strip().split(" ", 1) for part in hints.split(","))
    assert parsed == dict(specs.ENVELOPE_COLUMN_TYPES)


def test_auto_loader_options() -> None:
    options = specs.AUTO_LOADER_OPTIONS
    assert options["cloudFiles.format"] == "json"
    assert options["multiLine"] == "true"
    assert options["cloudFiles.inferColumnTypes"] == "true"
    assert options["cloudFiles.schemaEvolutionMode"] == "addNewColumns"
    assert options["cloudFiles.partitionColumns"] == "ingested_dt"
    assert options["rescuedDataColumn"] == "_rescued_data"
    assert options["pathGlobFilter"] == "chunk_*.json"
    # パイプラインが管理するので、スキーマの保存先は指定しない
    assert "cloudFiles.schemaLocation" not in options


def test_metadata_columns_for_lineage() -> None:
    assert dict(specs.METADATA_COLUMN_EXPRESSIONS) == {
        "source_file": "_metadata.file_path",
        "source_file_modified_at": "_metadata.file_modification_time",
        "bronze_loaded_at": "current_timestamp()",
    }


def test_definitions_are_immutable() -> None:
    with pytest.raises(TypeError):
        specs.AUTO_LOADER_OPTIONS["multiLine"] = "false"  # type: ignore[index]
    with pytest.raises(TypeError):
        specs.METADATA_COLUMN_EXPRESSIONS["x"] = "y"  # type: ignore[index]
    with pytest.raises(AttributeError):
        specs.BRONZE_TABLE_SPECS[0].full_name = "other"  # type: ignore[misc]


def test_bronze_spec_for_known_and_unknown_domain() -> None:
    assert specs.bronze_spec_for("spo2").full_name == "fitbit.bronze.raw_spo2"
    with pytest.raises(ValueError, match="Unknown Fitbit domain"):
        specs.bronze_spec_for("steps")


@settings(max_examples=50, deadline=None)
@given(
    domain=st.sampled_from(list(FitbitDomain)),
    start=st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 12, 31)),
    span=st.integers(min_value=0, max_value=364),
    run_id=st.from_regex(r"^[a-zA-Z0-9_-]{1,64}$", fullmatch=True),
    ingested=st.dates(min_value=date(2020, 1, 1), max_value=date(2031, 12, 31)),
)
def test_pbt_unit1_output_path_is_read_by_its_bronze_table(
    domain: FitbitDomain, start: date, span: int, run_id: str, ingested: date
) -> None:
    # BR-U2-02: Unit 1 が書くファイルは、そのドメインの Bronze だけが読み、ファイル名のフィルタに合う
    end = date.fromordinal(start.toordinal() + span)
    writer = VolumeRawWriter(volume_root=DEFAULT_VOLUME_ROOT)
    path = writer.build_output_path(domain, start, end, run_id, ingested_date=ingested)
    spec = specs.bronze_spec_for(domain.value)

    assert str(path).startswith(spec.source_path)
    assert fnmatch.fnmatchcase(path.name, specs.SOURCE_FILE_GLOB)
    others = [s for s in specs.BRONZE_TABLE_SPECS if s.domain != domain.value]
    assert not any(str(path).startswith(other.source_path) for other in others)


@pytest.mark.parametrize(
    "name", [".tmp_fitbit_abc123.json", ".tmp_fitbit_chunk_x.json", "chunk_a.json.tmp", "x.json"]
)
def test_glob_filter_skips_temporary_and_foreign_files(name: str) -> None:
    # Unit 1 は tempfile（prefix=".tmp_fitbit_", suffix=".json"）に書いてから os.replace する
    assert not fnmatch.fnmatchcase(name, specs.SOURCE_FILE_GLOB)


# ---------------------------------------------------------------------------
# LDP 登録層（bronze_tables）: 偽の pyspark で import して、登録内容を確かめる
# ---------------------------------------------------------------------------


@dataclass
class _Column:
    expression: str
    alias_name: str | None = None

    def alias(self, name: str) -> "_Column":
        return _Column(self.expression, name)


@dataclass
class _StreamRead:
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def format(self, value: str) -> "_StreamRead":
        self.calls.append(("format", value))
        return self

    def options(self, **values: str) -> "_StreamRead":
        self.calls.append(("options", values))
        return self

    def load(self, path: str) -> "_StreamRead":
        self.calls.append(("load", path))
        return self

    def select(self, *columns: Any) -> "_StreamRead":
        self.calls.append(("select", columns))
        return self


class _FakeSpark:
    @property
    def readStream(self) -> _StreamRead:
        return _StreamRead()


@dataclass
class _Registered:
    name: str
    comment: str
    function: Any


@pytest.fixture
def registered_tables(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[_Registered]]:
    registered: list[_Registered] = []

    def table(*, name: str, comment: str) -> Any:
        def decorator(function: Any) -> Any:
            registered.append(_Registered(name, comment, function))
            return function

        return decorator

    pyspark = types.ModuleType("pyspark")
    pipelines = types.ModuleType("pyspark.pipelines")
    pipelines.table = table  # type: ignore[attr-defined]
    sql = types.ModuleType("pyspark.sql")
    functions = types.ModuleType("pyspark.sql.functions")
    functions.expr = _Column  # type: ignore[attr-defined]
    session = types.SimpleNamespace(getOrCreate=_FakeSpark)
    sql.SparkSession = types.SimpleNamespace(builder=session)  # type: ignore[attr-defined]
    sql.DataFrame = object  # type: ignore[attr-defined]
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
    monkeypatch.delitem(sys.modules, "databricks.src.pipelines.bronze_tables", raising=False)

    importlib.import_module("databricks.src.pipelines.bronze_tables")
    yield registered
    sys.modules.pop("databricks.src.pipelines.bronze_tables", None)


def test_bronze_tables_registers_nine_streaming_tables(
    registered_tables: list[_Registered],
) -> None:
    assert [r.name for r in registered_tables] == [s.full_name for s in specs.BRONZE_TABLE_SPECS]
    assert [r.comment for r in registered_tables] == [s.comment for s in specs.BRONZE_TABLE_SPECS]


def test_each_table_reads_its_domain_with_auto_loader_and_adds_metadata(
    registered_tables: list[_Registered],
) -> None:
    expected_metadata = [
        ("_metadata.file_path", "source_file"),
        ("_metadata.file_modification_time", "source_file_modified_at"),
        ("current_timestamp()", "bronze_loaded_at"),
    ]
    for registered, spec in zip(registered_tables, specs.BRONZE_TABLE_SPECS, strict=True):
        stream = registered.function()
        calls = dict(stream.calls)
        assert calls["format"] == "cloudFiles"
        assert calls["options"] == dict(specs.AUTO_LOADER_OPTIONS)
        assert calls["load"] == spec.source_path
        selected = calls["select"]
        assert selected[0] == "*"
        assert [(c.expression, c.alias_name) for c in selected[1:]] == expected_metadata
        # 変換・絞り込みはしない（BR-U2-03）
        assert [name for name, _ in stream.calls] == ["format", "options", "load", "select"]


def test_bronze_tables_has_no_pickle_or_filtering() -> None:
    source = (PIPELINES_DIR / "bronze_tables.py").read_text(encoding="utf-8")
    assert "pickle" not in source
    assert not re.search(r"\.(filter|where|dropDuplicates|withColumn)\(", source)


# ---------------------------------------------------------------------------
# カタログ初期化 SQL
# ---------------------------------------------------------------------------


def _sql_statements() -> list[str]:
    lines = [
        line
        for line in SETUP_SQL.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("--")
    ]
    return [" ".join(s.split()) for s in "\n".join(lines).split(";") if s.strip()]


def test_setup_sql_is_idempotent_and_creates_catalog_schemas_volume() -> None:
    statements = _sql_statements()
    assert all(re.match(r"^CREATE \w+ IF NOT EXISTS ", s) for s in statements)
    targets = [s.split()[5] for s in statements]
    assert targets == [
        "fitbit",
        "fitbit.bronze",
        "fitbit.silver",
        "fitbit.gold",
        "fitbit.bronze.raw_landing",
    ]
    assert [s.split()[1] for s in statements] == ["CATALOG", "SCHEMA", "SCHEMA", "SCHEMA", "VOLUME"]


def test_setup_sql_has_no_destructive_or_grant_statements() -> None:
    upper = " ".join(_sql_statements()).upper()
    for keyword in ("DROP ", "GRANT ", "REVOKE ", "DELETE ", "TRUNCATE ", "ALTER "):
        assert keyword not in upper


# ---------------------------------------------------------------------------
# パイプラインと bundle の設定
# ---------------------------------------------------------------------------


def _load_yaml(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_pipeline_is_serverless_triggered_and_points_at_existing_files() -> None:
    pipeline = _load_yaml(PIPELINE_YAML)["resources"]["pipelines"]["fitbit_pipeline"]
    assert pipeline["serverless"] is True
    assert pipeline["continuous"] is False
    assert pipeline["channel"] == "CURRENT"
    assert pipeline["catalog"] == "${var.catalog}"
    assert pipeline["schema"] == "bronze"
    assert "clusters" not in pipeline
    assert (PIPELINE_YAML.parent / pipeline["root_path"]).resolve() == PIPELINES_DIR
    libraries = [
        (PIPELINE_YAML.parent / lib["file"]["path"]).resolve() for lib in pipeline["libraries"]
    ]
    # Silver（silver_tables.py）の追加は test_silver_tables.py で確かめる
    assert libraries[0] == PIPELINES_DIR / "bronze_tables.py"
    assert all(path.is_file() for path in libraries)


def test_bundle_includes_resources_and_uses_fitbit_catalog_everywhere() -> None:
    bundle = _load_yaml(BUNDLE_YAML)
    assert "databricks/resources/*.yml" in bundle["include"]
    assert bundle["variables"]["catalog"]["default"] == "fitbit"
    assert "schema" not in bundle["variables"]
    for target in bundle["targets"].values():
        assert "catalog" not in (target.get("variables") or {})
    assert bundle["targets"]["dev"]["default"] is True
