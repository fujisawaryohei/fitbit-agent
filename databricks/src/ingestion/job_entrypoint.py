import argparse
import logging
import time
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import httpx
from pydantic import ValidationError

from databricks.src.ingestion.auth import (
    DEFAULT_SECRETS_SCOPE,
    DatabricksSecretsBackend,
    FitbitAuthError,
    FitbitOAuthManager,
    SecretsBackend,
    SecretsPersistenceError,
)
from databricks.src.ingestion.fitbit_collector import FitbitCollector
from databricks.src.ingestion.logging_config import configure_ingestion_logger
from databricks.src.ingestion.schemas import (
    DEFAULT_VOLUME_ROOT,
    FitbitDomain,
    IngestionJobParams,
    IngestionRunSummary,
)
from databricks.src.ingestion.volume_writer import VolumeRawWriter


def build_arg_parser() -> argparse.ArgumentParser:
    """Lakeflow Jobs / ローカル CLI 共用の引数パーサーを構築する。"""
    parser = argparse.ArgumentParser(
        prog="fitbit-ingestion",
        description="Collect Fitbit Web API metrics into Unity Catalog Volume.",
    )
    parser.add_argument(
        "--mode",
        default="daily",
        help="Execution mode: 'daily' (yesterday..today) or 'backfill'.",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="Inclusive start date in YYYY-MM-DD format (required for backfill).",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="Inclusive end date in YYYY-MM-DD format (required for backfill).",
    )
    parser.add_argument(
        "--domains",
        default="all",
        help="Comma-separated FitbitDomain values or 'all'.",
    )
    parser.add_argument(
        "--secrets-scope",
        default=DEFAULT_SECRETS_SCOPE,
        help="Databricks Secrets scope name holding Fitbit OAuth2 credentials.",
    )
    parser.add_argument(
        "--volume-root",
        default=DEFAULT_VOLUME_ROOT,
        help="Unity Catalog Volume root directory for raw JSON envelopes.",
    )
    return parser


def parse_job_params(argv: Sequence[str] | None = None) -> IngestionJobParams:
    """CLI 引数をパースし、Pydantic モデルで厳格検証する（SECURITY-05）。"""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    raw_domains: str = str(args.domains).strip()
    parsed_domains: list[Any]
    if raw_domains.lower() == "all":
        parsed_domains = list(FitbitDomain)
    else:
        parsed_domains = [item.strip() for item in raw_domains.split(",") if item.strip()]

    return IngestionJobParams.model_validate(
        {
            "mode": args.mode,
            "start_date": args.start_date,
            "end_date": args.end_date,
            "domains": parsed_domains,
            "secrets_scope": args.secrets_scope,
            "volume_root": args.volume_root,
        }
    )


def run_ingestion(
    params: IngestionJobParams,
    *,
    secrets: SecretsBackend | None = None,
    http_client: httpx.Client | None = None,
    logger: logging.Logger | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    today: date | None = None,
) -> IngestionRunSummary:
    """OAuth2 プロアクティブ更新 → 9 ドメイン API 収集 → UC Volume 保存を実行する。"""
    log = logger or configure_ingestion_logger()
    secrets_backend = secrets if secrets is not None else DatabricksSecretsBackend()

    # BR-07: API 収集開始前にトークン更新＆refresh_token 先書き戻しを完了させる
    oauth_manager = FitbitOAuthManager(
        secrets=secrets_backend,
        scope=params.secrets_scope,
        http_client=http_client,
        logger=log,
    )
    credentials = oauth_manager.refresh_and_persist()

    writer = VolumeRawWriter(volume_root=params.volume_root)
    collector = FitbitCollector(
        access_token=credentials.access_token,
        writer=writer,
        http_client=http_client,
        logger=log,
        sleep_fn=sleep_fn,
    )
    summary = collector.collect(params=params, today=today)

    log.info(
        "Fitbit ingestion job finished",
        extra={
            "run_id": summary.run_id,
            "event": "ingestion_completed",
            "chunk_status": "partial_failure" if summary.has_errors else "ok",
            "error_code": "PARTIAL_DOMAIN_FAILURE" if summary.has_errors else None,
        },
    )
    return summary


def main(
    argv: Sequence[str] | None = None,
    *,
    secrets: SecretsBackend | None = None,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    today: date | None = None,
) -> int:
    """Lakeflow Jobs 実行エントリポイント。成功=0、収集/認証失敗=1、入力検証エラー=2。"""
    log = configure_ingestion_logger()
    try:
        params = parse_job_params(argv)
    except (ValidationError, ValueError):
        log.error(
            "Invalid ingestion job parameters",
            extra={
                "event": "ingestion_param_validation_failed",
                "error_code": "INVALID_JOB_PARAMS",
            },
        )
        return 2

    try:
        summary = run_ingestion(
            params,
            secrets=secrets,
            http_client=http_client,
            logger=log,
            sleep_fn=sleep_fn,
            today=today,
        )
    except (FitbitAuthError, SecretsPersistenceError):
        log.error(
            "Fitbit ingestion aborted due to authentication or secrets failure",
            extra={
                "event": "ingestion_aborted",
                "error_code": "AUTH_OR_SECRETS_FAILURE",
            },
        )
        return 1

    return 1 if summary.has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
