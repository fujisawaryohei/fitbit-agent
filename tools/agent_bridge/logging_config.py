import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from typing import Final

LOGGER_NAME: Final[str] = "agent_bridge"
_ALLOWED_EXTRA_KEYS: Final[tuple[str, ...]] = (
    "correlation_id",
    "event",
    "message_id",
    "sender",
    "recipient",
    "thread_id",
    "body_length",
    "count",
    "timed_out",
    "error_code",
)


class _JsonStderrFormatter(logging.Formatter):
    """MCP Stdio 通信路（stdout）を汚染しない stderr 専用 JSON フォーマッタ。"""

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


def configure_logger(level: int = logging.INFO) -> logging.Logger:
    """構造化ログを stderr へ出力するロガーを初期化して返す。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_JsonStderrFormatter())
        logger.addHandler(handler)
    return logger


def new_correlation_id() -> str:
    """リクエスト追跡用の相関 ID を生成する。"""
    return uuid.uuid4().hex
