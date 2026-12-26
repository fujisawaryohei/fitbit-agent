import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Any, Final

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from tools.agent_bridge.logging_config import configure_logger, new_correlation_id
from tools.agent_bridge.schemas import (
    DEFAULT_THREAD_ID,
    ErrorResult,
    ReadMessagesInput,
    ReadMessagesResult,
    SendMessageInput,
    SendMessageResult,
    WaitForMessageInput,
    WaitForMessageResult,
)
from tools.agent_bridge.storage import (
    MessageStore,
    resolve_db_path,
    resolve_shared_workspace_root,
)

ENV_AGENT_NAME: Final[str] = "AGENT_BRIDGE_AGENT_NAME"
ENV_DB_PATH: Final[str] = "AGENT_BRIDGE_DB_PATH"
DEFAULT_AGENT_NAME: Final[str] = "agent"
DEFAULT_POLL_INTERVAL_SECONDS: Final[float] = 0.2
SERVER_NAME: Final[str] = "agent-bridge"


def _resolve_workspace_root() -> Path:
    """リポジトリルート（tools/agent_bridge/server.py の 2 階層上）を返す。"""
    return Path(__file__).resolve().parents[2]


class AgentBridgeService:
    """エージェント間メッセージ交換のユースケース層（検証・ログ・例外境界を集約）。"""

    def __init__(
        self,
        store: MessageStore,
        default_agent_name: str = DEFAULT_AGENT_NAME,
        logger: logging.Logger | None = None,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    ) -> None:
        self._store = store
        self._default_agent_name = default_agent_name
        self._logger = logger or configure_logger()
        self._poll_interval_seconds = poll_interval_seconds

    def send_message(
        self,
        recipient: str,
        body: str,
        sender: str | None = None,
        thread_id: str = DEFAULT_THREAD_ID,
    ) -> dict[str, Any]:
        """他エージェントへメッセージを送信して SQLite へ永続化する。"""
        correlation_id = new_correlation_id()
        effective_sender = sender if sender is not None else self._default_agent_name
        try:
            payload = SendMessageInput(
                sender=effective_sender,
                recipient=recipient,
                body=body,
                thread_id=thread_id,
            )
            saved = self._store.send_message(payload)
            self._logger.info(
                "Message sent",
                extra={
                    "correlation_id": correlation_id,
                    "event": "send_message",
                    "message_id": saved.id,
                    "sender": saved.sender,
                    "recipient": saved.recipient,
                    "thread_id": saved.thread_id,
                    "body_length": len(saved.body),
                },
            )
            return SendMessageResult(
                message_id=saved.id,
                sender=saved.sender,
                recipient=saved.recipient,
                thread_id=saved.thread_id,
                created_at=saved.created_at,
            ).model_dump()
        except ValidationError:
            self._logger.warning(
                "Validation failed on send_message",
                extra={
                    "correlation_id": correlation_id,
                    "event": "send_message",
                    "error_code": "VALIDATION_ERROR",
                },
            )
            return ErrorResult(
                error_code="VALIDATION_ERROR",
                message="Invalid send_message parameters.",
                correlation_id=correlation_id,
            ).model_dump()
        except Exception:
            self._logger.error(
                "Unexpected error on send_message",
                extra={
                    "correlation_id": correlation_id,
                    "event": "send_message",
                    "error_code": "INTERNAL_ERROR",
                },
            )
            return ErrorResult(
                error_code="INTERNAL_ERROR",
                message="Failed to store message.",
                correlation_id=correlation_id,
            ).model_dump()

    def read_messages(
        self,
        recipient: str | None = None,
        thread_id: str | None = None,
        unread_only: bool = True,
        mark_as_read: bool = True,
        after_id: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        """指定宛先（省略時は自身のエージェント名）のメッセージを取得する。"""
        correlation_id = new_correlation_id()
        effective_recipient = recipient if recipient is not None else self._default_agent_name
        try:
            query = ReadMessagesInput(
                recipient=effective_recipient,
                thread_id=thread_id,
                unread_only=unread_only,
                mark_as_read=mark_as_read,
                after_id=after_id,
                limit=limit,
            )
            messages = self._store.read_messages(query)
            self._logger.info(
                "Messages read",
                extra={
                    "correlation_id": correlation_id,
                    "event": "read_messages",
                    "recipient": query.recipient,
                    "thread_id": query.thread_id,
                    "count": len(messages),
                },
            )
            return ReadMessagesResult(
                recipient=query.recipient,
                count=len(messages),
                messages=messages,
            ).model_dump()
        except ValidationError:
            self._logger.warning(
                "Validation failed on read_messages",
                extra={
                    "correlation_id": correlation_id,
                    "event": "read_messages",
                    "error_code": "VALIDATION_ERROR",
                },
            )
            return ErrorResult(
                error_code="VALIDATION_ERROR",
                message="Invalid read_messages parameters.",
                correlation_id=correlation_id,
            ).model_dump()
        except Exception:
            self._logger.error(
                "Unexpected error on read_messages",
                extra={
                    "correlation_id": correlation_id,
                    "event": "read_messages",
                    "error_code": "INTERNAL_ERROR",
                },
            )
            return ErrorResult(
                error_code="INTERNAL_ERROR",
                message="Failed to read messages.",
                correlation_id=correlation_id,
            ).model_dump()

    async def wait_for_message(
        self,
        recipient: str | None = None,
        thread_id: str | None = None,
        after_id: int = 0,
        timeout_seconds: int = 30,
        mark_as_read: bool = True,
        limit: int = 20,
    ) -> dict[str, Any]:
        """新規未読メッセージが到着するまでタイムアウト付きで非同期ポーリング待機する。"""
        correlation_id = new_correlation_id()
        effective_recipient = recipient if recipient is not None else self._default_agent_name
        try:
            request = WaitForMessageInput(
                recipient=effective_recipient,
                thread_id=thread_id,
                after_id=after_id,
                timeout_seconds=timeout_seconds,
                mark_as_read=mark_as_read,
                limit=limit,
            )
            query = ReadMessagesInput(
                recipient=request.recipient,
                thread_id=request.thread_id,
                unread_only=True,
                mark_as_read=request.mark_as_read,
                after_id=request.after_id,
                limit=request.limit,
            )

            deadline = time.monotonic() + float(request.timeout_seconds)
            while True:
                messages = await asyncio.to_thread(self._store.read_messages, query)
                if messages:
                    self._logger.info(
                        "Message received while waiting",
                        extra={
                            "correlation_id": correlation_id,
                            "event": "wait_for_message",
                            "recipient": request.recipient,
                            "thread_id": request.thread_id,
                            "count": len(messages),
                            "timed_out": False,
                        },
                    )
                    return WaitForMessageResult(
                        recipient=request.recipient,
                        timed_out=False,
                        count=len(messages),
                        messages=messages,
                    ).model_dump()

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._logger.info(
                        "Wait for message timed out",
                        extra={
                            "correlation_id": correlation_id,
                            "event": "wait_for_message",
                            "recipient": request.recipient,
                            "thread_id": request.thread_id,
                            "count": 0,
                            "timed_out": True,
                        },
                    )
                    return WaitForMessageResult(
                        recipient=request.recipient,
                        timed_out=True,
                        count=0,
                        messages=[],
                    ).model_dump()

                await asyncio.sleep(min(self._poll_interval_seconds, remaining))
        except ValidationError:
            self._logger.warning(
                "Validation failed on wait_for_message",
                extra={
                    "correlation_id": correlation_id,
                    "event": "wait_for_message",
                    "error_code": "VALIDATION_ERROR",
                },
            )
            return ErrorResult(
                error_code="VALIDATION_ERROR",
                message="Invalid wait_for_message parameters.",
                correlation_id=correlation_id,
            ).model_dump()
        except Exception:
            self._logger.error(
                "Unexpected error on wait_for_message",
                extra={
                    "correlation_id": correlation_id,
                    "event": "wait_for_message",
                    "error_code": "INTERNAL_ERROR",
                },
            )
            return ErrorResult(
                error_code="INTERNAL_ERROR",
                message="Failed while waiting for messages.",
                correlation_id=correlation_id,
            ).model_dump()


def create_mcp_server(service: AgentBridgeService | None = None) -> Any:
    """FastMCP サーバーを生成し、3 つのメッセージングツールを登録する。"""
    if service is None:
        # worktree から起動しても、メインのチェックアウトにある同じ DB を使う
        workspace_root = resolve_shared_workspace_root(_resolve_workspace_root())
        db_path = resolve_db_path(os.environ.get(ENV_DB_PATH), workspace_root)
        default_agent_name = os.environ.get(ENV_AGENT_NAME, DEFAULT_AGENT_NAME).strip()
        if not default_agent_name:
            default_agent_name = DEFAULT_AGENT_NAME
        store = MessageStore(db_path=db_path)
        service = AgentBridgeService(
            store=store,
            default_agent_name=default_agent_name,
            logger=configure_logger(),
        )

    mcp: Any = FastMCP(SERVER_NAME)
    mcp.add_tool(service.send_message)
    mcp.add_tool(service.read_messages)
    mcp.add_tool(service.wait_for_message)
    return mcp


def run_stdio_server() -> None:
    """Stdio トランスポートで Agent Bridge MCP サーバーを起動する。"""
    mcp = create_mcp_server()
    mcp.run(transport="stdio")
