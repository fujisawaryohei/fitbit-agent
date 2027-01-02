"""Bronze 層（`fitbit.bronze.raw_<domain>`）の定義。PySpark に依存しない。

テーブル名・入力パス・Auto Loader の設定・メタデータ列をここだけで定義し、
`bronze_tables.py`（LDP 登録層）はこれを読むだけにする。CI ではこのモジュールをテストする。

パイプライン実行時は `databricks.src` パッケージを import できない（Databricks ランタイムの
`databricks` 名前空間とぶつかる）ため、Unit 1（`databricks.src.ingestion`）のコードは import しない。
Unit 1 との整合（ドメイン名・Volume のパス・エンベロープの列）はテストで確かめる。
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

CATALOG: Final[str] = "fitbit"
BRONZE_SCHEMA: Final[str] = "bronze"
VOLUME_ROOT: Final[str] = f"/Volumes/{CATALOG}/{BRONZE_SCHEMA}/raw_landing"

# Unit 1 の FitbitDomain の値と同じ順序・同じ綴り（test_bronze_pipeline.py で一致を確かめる）
DOMAINS: Final[tuple[str, ...]] = (
    "activities",
    "body_weight",
    "heart_rate",
    "nutrition",
    "sleep",
    "spo2",
    "hrv",
    "breathing_rate",
    "skin_temperature",
)

# エンベロープ（Unit 1 の契約 A）の列と Bronze での型。payload は原本のまま VARIANT で持つ
ENVELOPE_COLUMN_TYPES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "run_id": "STRING",
        "domain": "STRING",
        "start_date": "DATE",
        "end_date": "DATE",
        "ingested_at": "TIMESTAMP",
        "payload": "VARIANT",
    }
)

PARTITION_COLUMN: Final[str] = "ingested_dt"
RESCUED_DATA_COLUMN: Final[str] = "_rescued_data"
# Unit 1 は `.tmp_fitbit_*.json` に書いてから os.replace で `chunk_*.json` にする。書きかけを読まない
SOURCE_FILE_GLOB: Final[str] = "chunk_*.json"

AUTO_LOADER_OPTIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "cloudFiles.format": "json",
        "multiLine": "true",
        "cloudFiles.inferColumnTypes": "true",
        "cloudFiles.schemaHints": ", ".join(
            f"{column} {sql_type}" for column, sql_type in ENVELOPE_COLUMN_TYPES.items()
        ),
        "cloudFiles.schemaEvolutionMode": "addNewColumns",
        "cloudFiles.partitionColumns": PARTITION_COLUMN,
        "rescuedDataColumn": RESCUED_DATA_COLUMN,
        "pathGlobFilter": SOURCE_FILE_GLOB,
    }
)

# Bronze に足す来歴の列（列名 → Spark SQL の式）。SECURITY-13
METADATA_COLUMN_EXPRESSIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "source_file": "_metadata.file_path",
        "source_file_modified_at": "_metadata.file_modification_time",
        "bronze_loaded_at": "current_timestamp()",
    }
)


@dataclass(frozen=True)
class BronzeTableSpec:
    """1 ドメイン分の Bronze Streaming Table の定義。"""

    domain: str
    table_name: str
    full_name: str
    source_path: str
    comment: str


def _build_spec(domain: str) -> BronzeTableSpec:
    table_name = f"raw_{domain}"
    return BronzeTableSpec(
        domain=domain,
        table_name=table_name,
        full_name=f"{CATALOG}.{BRONZE_SCHEMA}.{table_name}",
        source_path=f"{VOLUME_ROOT}/{domain}/",
        comment=(
            f"Fitbit {domain} の Raw JSON エンベロープ（Unit 1 の契約 A）を Auto Loader で"
            "追記取り込みした原本。payload は VARIANT のまま保持する。"
        ),
    )


BRONZE_TABLE_SPECS: Final[tuple[BronzeTableSpec, ...]] = tuple(
    _build_spec(domain) for domain in DOMAINS
)


def bronze_spec_for(domain: str) -> BronzeTableSpec:
    """ドメイン名から Bronze の定義を返す。未知のドメインは ValueError。"""
    for spec in BRONZE_TABLE_SPECS:
        if spec.domain == domain:
            return spec
    msg = f"Unknown Fitbit domain: {domain!r}."
    raise ValueError(msg)
