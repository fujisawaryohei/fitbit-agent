import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from tools.agent_bridge.schemas import (
    MAX_BODY_LENGTH,
    MAX_READ_LIMIT,
    ReadMessagesInput,
    SendMessageInput,
)
from tools.agent_bridge.storage import MessageStore

_VALID_ID = st.from_regex(r"^[a-zA-Z0-9._-]{1,32}$", fullmatch=True)
_VALID_BODY = st.text(min_size=1, max_size=500)


@settings(max_examples=30)
@given(
    sender=_VALID_ID,
    recipient=_VALID_ID.filter(lambda s: s != "all"),
    thread_id=_VALID_ID,
    bodies=st.lists(_VALID_BODY, min_size=1, max_size=10),
)
def test_pbt_message_roundtrip_preserves_order_and_content(
    sender: str,
    recipient: str,
    thread_id: str,
    bodies: list[str],
) -> None:
    """送信したメッセージ群は欠損なく、厳密な昇順 ID で取得できること。"""
    with tempfile.TemporaryDirectory() as tmp_dir:
        store = MessageStore(db_path=Path(tmp_dir) / "pbt.db")
        sent_ids: list[int] = []
        for body in bodies:
            saved = store.send_message(
                SendMessageInput(
                    sender=sender,
                    recipient=recipient,
                    thread_id=thread_id,
                    body=body,
                )
            )
            sent_ids.append(saved.id)

        fetched = store.read_messages(
            ReadMessagesInput(
                recipient=recipient,
                thread_id=thread_id,
                unread_only=True,
                mark_as_read=True,
                limit=MAX_READ_LIMIT,
            )
        )
        assert [m.id for m in fetched] == sent_ids
        assert [m.body for m in fetched] == bodies

        # 既読化後の再取得（unread_only=True）は常に空になる（べき等性）
        second_read = store.read_messages(
            ReadMessagesInput(
                recipient=recipient,
                thread_id=thread_id,
                unread_only=True,
                mark_as_read=True,
            )
        )
        assert second_read == []


@settings(max_examples=30)
@given(
    bad_id=st.one_of(
        st.just(""),
        st.text(min_size=65, max_size=80, alphabet="abcdef0123456789"),
        st.from_regex(r"^.*[ /;\"'$`\\].*$", fullmatch=True),
    )
)
def test_pbt_invalid_identifiers_always_rejected(bad_id: str) -> None:
    """不正文字または長さ超過の識別子は必ず ValidationError で拒否されること。"""
    try:
        SendMessageInput(sender=bad_id, recipient="claude", body="hello")
    except ValidationError:
        return
    raise AssertionError(f"Expected ValidationError for bad_id={bad_id!r}")


@settings(max_examples=20)
@given(
    limit=st.one_of(
        st.integers(max_value=0),
        st.integers(min_value=MAX_READ_LIMIT + 1, max_value=10_000),
    )
)
def test_pbt_out_of_bounds_limit_always_rejected(limit: int) -> None:
    """範囲外の limit は必ず ValidationError で拒否されること。"""
    try:
        ReadMessagesInput(recipient="claude", limit=limit)
    except ValidationError:
        return
    raise AssertionError(f"Expected ValidationError for limit={limit}")


def test_body_exceeding_max_length_rejected() -> None:
    oversized = "a" * (MAX_BODY_LENGTH + 1)
    try:
        SendMessageInput(sender="claude", recipient="antigravity", body=oversized)
    except ValidationError:
        return
    raise AssertionError("Expected ValidationError for oversized body")
