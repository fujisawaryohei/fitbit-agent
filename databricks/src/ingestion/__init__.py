"""Fitbit Web API 収集および Databricks Secrets OAuth2 認証パッケージ。"""

from databricks.src.ingestion.auth import (
    DatabricksSecretsBackend,
    FitbitAuthError,
    FitbitOAuthManager,
    OAuthCredentials,
    SecretsBackend,
    SecretsPersistenceError,
)
from databricks.src.ingestion.fitbit_collector import (
    DomainCollectionError,
    FitbitCollector,
    compute_rate_limit_wait,
    split_date_range,
)
from databricks.src.ingestion.job_entrypoint import main, parse_job_params, run_ingestion
from databricks.src.ingestion.schemas import (
    ENDPOINT_SPECS,
    ChunkResult,
    DomainErrorRecord,
    EndpointSpec,
    FitbitDomain,
    IngestionJobParams,
    IngestionRunSummary,
    RawPayloadEnvelope,
)
from databricks.src.ingestion.volume_writer import VolumeRawWriter, VolumeWriteError

__all__ = [
    "ENDPOINT_SPECS",
    "ChunkResult",
    "DatabricksSecretsBackend",
    "DomainCollectionError",
    "DomainErrorRecord",
    "EndpointSpec",
    "FitbitAuthError",
    "FitbitCollector",
    "FitbitDomain",
    "FitbitOAuthManager",
    "IngestionJobParams",
    "IngestionRunSummary",
    "OAuthCredentials",
    "RawPayloadEnvelope",
    "SecretsBackend",
    "SecretsPersistenceError",
    "VolumeRawWriter",
    "VolumeWriteError",
    "compute_rate_limit_wait",
    "main",
    "parse_job_params",
    "run_ingestion",
    "split_date_range",
]
