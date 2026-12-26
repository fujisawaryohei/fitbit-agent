import os
import stat
from pathlib import Path

import pytest

from tools.agent_bridge.schemas import ReadMessagesInput, SendMessageInput
from tools.agent_bridge.storage import MessageStore, resolve_db_path


def test_resolve_db_path_default(tmp_path: Path) -> None:
    resolved = resolve_db_path(None, tmp_path)
    assert resolved == tmp_path.resolve() / ".agent-bridge" / "messages.db"


def test_resolve_db_path_rejects_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="traversal"):
        resolve_db_path("../escape.db", tmp_path)


def test_resolve_db_path_rejects_non_db_extension(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"\.db"):
        resolve_db_path("custom/messages.txt", tmp_path)


def test_store_sets_owner_only_permissions(tmp_path: Path) -> None:
    db_path = tmp_path / ".agent-bridge" / "messages.db"
    MessageStore(db_path=db_path)

    if os.name == "posix":
        dir_mode = stat.S_IMODE(db_path.parent.stat().st_mode)
        file_mode = stat.S_IMODE(db_path.stat().st_mode)
        assert dir_mode == 0o700
        assert file_mode == 0o600


def test_send_and_read_preserves_order_and_marks_read(tmp_path: Path) -> None:
    store = MessageStore(db_path=tmp_path / "messages.db")
    first = store.send_message(
        SendMessageInput(
            sender="claude",
            recipient="antigravity",
            body="first message",
            thread_id="design",
        )
    )
    second = store.send_message(
        SendMessageInput(
            sender="claude",
            recipient="antigravity",
            body="second message",
            thread_id="design",
        )
    )

    unread = store.read_messages(
        ReadMessagesInput(recipient="antigravity", thread_id="design", unread_only=True)
    )
    assert [m.id for m in unread] == [first.id, second.id]
    assert [m.body for m in unread] == ["first message", "second message"]
    assert all(m.read_at is not None for m in unread)

    unread_again = store.read_messages(
        ReadMessagesInput(recipient="antigravity", thread_id="design", unread_only=True)
    )
    assert unread_again == []

    history = store.read_messages(
        ReadMessagesInput(recipient="antigravity", thread_id="design", unread_only=False)
    )
    assert [m.id for m in history] == [first.id, second.id]


def test_recipient_isolation_and_independent_broadcast_reads(tmp_path: Path) -> None:
    store = MessageStore(db_path=tmp_path / "messages.db")
    store.send_message(
        SendMessageInput(sender="claude", recipient="antigravity", body="direct to agy")
    )
    store.send_message(SendMessageInput(sender="claude", recipient="all", body="broadcast"))

    agy_msgs = store.read_messages(ReadMessagesInput(recipient="antigravity", unread_only=True))
    assert [m.body for m in agy_msgs] == ["direct to agy", "broadcast"]

    # antigravity が既読にしても claude 側のブロードキャスト未読状態は独立して残る
    claude_msgs = store.read_messages(ReadMessagesInput(recipient="claude", unread_only=True))
    assert [m.body for m in claude_msgs] == ["broadcast"]


def test_sql_injection_payload_stored_safely_as_literal(tmp_path: Path) -> None:
    store = MessageStore(db_path=tmp_path / "messages.db")
    malicious_body = "'); DROP TABLE messages; --"
    saved = store.send_message(
        SendMessageInput(sender="claude", recipient="antigravity", body=malicious_body)
    )

    msgs = store.read_messages(ReadMessagesInput(recipient="antigravity", unread_only=True))
    assert len(msgs) == 1
    assert msgs[0].id == saved.id
    assert msgs[0].body == malicious_body
