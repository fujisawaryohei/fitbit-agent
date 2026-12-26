import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from typing import Final

LOGGER_NAME: Final[str] = "fitbit_ingestion"

# SECURITY-03 / BR-10: 許可された非機密メタデータキーのみを出力する（トークン・PII 混入を構造的に防止）
_ALLOWED_EXTRA_KEYS: Final[tuple[str, ...]] = (
    "correlation_id",
    "event",
    "run_id",
    "domain",
    "start_date",
    "end_date",
    "status_code",
    "expires_in",
    "scope_name",
    "attempt",
    "wait_seconds",
    "error_code",
    "chunk_status",
    # Activity Time Series のリソース名（allowlist の固定値のみで、身体実測値を含まない）
    "resource",
    "skipped_resources",
)


class _JsonLogFormatter(logging.Formatter):
    """構造化 JSON ログフォーマッタ（許可キーのみを直列化する）。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in _ALLOWED_EXTRA_KEYS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_ingestion_logger(level: int = logging.INFO) -> logging.Logger:
    """Databricks Jobs の標準エラー出力へ構造化 JSON ログを流すロガーを返す。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_JsonLogFormatter())
        logger.addHandler(handler)
    return logger


def new_correlation_id() -> str:
    """1 実行単位の追跡用相関 ID（UUID4 hex）を生成する。"""
    return uuid.uuid4().hex
