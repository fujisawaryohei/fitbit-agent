import asyncio
import io
import json
import logging
from pathlib import Path

import pytest

from tools.agent_bridge.logging_config import _JsonStderrFormatter
from tools.agent_bridge.server import AgentBridgeService
from tools.agent_bridge.storage import MessageStore


def _build_capture_logger() -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    logger = logging.getLogger(f"test_agent_bridge_{id(stream)}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonStderrFormatter())
    logger.addHandler(handler)
    return logger, stream


def test_send_and_read_between_two_agent_services(tmp_path: Path) -> None:
    db_path = tmp_path / "shared.db"
    claude_logger, claude_stream = _build_capture_logger()
    agy_logger, _ = _build_capture_logger()

    claude = AgentBridgeService(
        store=MessageStore(db_path=db_path),
        default_agent_name="claude",
        logger=claude_logger,
    )
    antigravity = AgentBridgeService(
        store=MessageStore(db_path=db_path),
        default_agent_name="antigravity",
        logger=agy_logger,
    )

    secret_like_body = "SECRET_PAYLOAD_SHOULD_NOT_BE_LOGGED"
    sent = claude.send_message(
        recipient="antigravity",
        body=secret_like_body,
        thread_id="review-1",
    )
    assert sent["ok"] is True
    assert sent["sender"] == "claude"
    assert sent["recipient"] == "antigravity"

    # SECURITY-03: 構造化ログに本文が含まれないことを検証
    log_line = claude_stream.getvalue().strip()
    log_record = json.loads(log_line)
    assert log_record["event"] == "send_message"
    assert log_record["body_length"] == len(secret_like_body)
    assert secret_like_body not in log_line

    received = antigravity.read_messages(thread_id="review-1")
    assert received["ok"] is True
    assert received["count"] == 1
    assert received["messages"][0]["body"] == secret_like_body


def test_validation_error_fails_closed_without_stack_trace(tmp_path: Path) -> None:
    logger, _ = _build_capture_logger()
    service = AgentBridgeService(
        store=MessageStore(db_path=tmp_path / "shared.db"),
        default_agent_name="claude",
        logger=logger,
    )

    res = service.send_message(recipient="invalid recipient!", body="hello")
    assert res["ok"] is False
    assert res["error_code"] == "VALIDATION_ERROR"
    assert "Traceback" not in res["message"]
    assert res["correlation_id"]


@pytest.mark.asyncio
async def test_wait_for_message_receives_delayed_reply(tmp_path: Path) -> None:
    db_path = tmp_path / "shared.db"
    claude = AgentBridgeService(
        store=MessageStore(db_path=db_path),
        default_agent_name="claude",
        poll_interval_seconds=0.05,
    )
    antigravity = AgentBridgeService(
        store=MessageStore(db_path=db_path),
        default_agent_name="antigravity",
        poll_interval_seconds=0.05,
    )

    async def delayed_send() -> None:
        await asyncio.sleep(0.12)
        antigravity.send_message(recipient="claude", body="reply from agy", thread_id="sync")

    sender_task = asyncio.create_task(delayed_send())
    result = await claude.wait_for_message(thread_id="sync", timeout_seconds=3)
    await sender_task

    assert result["ok"] is True
    assert result["timed_out"] is False
    assert result["count"] == 1
    assert result["messages"][0]["body"] == "reply from agy"


@pytest.mark.asyncio
async def test_wait_for_message_times_out_safely(tmp_path: Path) -> None:
    claude = AgentBridgeService(
        store=MessageStore(db_path=tmp_path / "shared.db"),
        default_agent_name="claude",
        poll_interval_seconds=0.05,
    )

    result = await claude.wait_for_message(thread_id="empty", timeout_seconds=1)
    assert result["ok"] is True
    assert result["timed_out"] is True
    assert result["count"] == 0
    assert result["messages"] == []
