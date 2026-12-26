import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from tools.agent_bridge.schemas import (
    BROADCAST_RECIPIENT,
    BridgeMessage,
    ReadMessagesInput,
    SendMessageInput,
)

DEFAULT_DB_DIR_NAME: Final[str] = ".agent-bridge"
DEFAULT_DB_FILE_NAME: Final[str] = "messages.db"
SQLITE_BUSY_TIMEOUT_MS: Final[int] = 5_000
# WAL への切り替えは SQLite の busy タイムアウトが効かずに即 "database is locked" になることがあるため、自前で再試行する
WAL_RETRY_ATTEMPTS: Final[int] = 50
WAL_RETRY_INTERVAL_SECONDS: Final[float] = 0.1
_GITDIR_PREFIX: Final[str] = "gitdir:"
_DIR_PERMISSIONS: Final[int] = 0o700
_FILE_PERMISSIONS: Final[int] = 0o600

_CREATE_MESSAGES_TABLE_SQL: Final[str] = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender TEXT NOT NULL CHECK(length(sender) BETWEEN 1 AND 64),
    recipient TEXT NOT NULL CHECK(length(recipient) BETWEEN 1 AND 64),
    thread_id TEXT NOT NULL CHECK(length(thread_id) BETWEEN 1 AND 64),
    body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 32768),
    created_at TEXT NOT NULL
)
"""

_CREATE_MESSAGE_READS_TABLE_SQL: Final[str] = """
CREATE TABLE IF NOT EXISTS message_reads (
    message_id INTEGER NOT NULL,
    reader TEXT NOT NULL CHECK(length(reader) BETWEEN 1 AND 64),
    read_at TEXT NOT NULL,
    PRIMARY KEY (message_id, reader),
    FOREIGN KEY (message_id) REFERENCES messages(id)
)
"""

_CREATE_MESSAGES_INDEX_SQL: Final[str] = """
CREATE INDEX IF NOT EXISTS idx_messages_recipient_thread_id
ON messages (recipient, thread_id, id)
"""

_INSERT_MESSAGE_SQL: Final[str] = """
INSERT INTO messages (sender, recipient, thread_id, body, created_at)
VALUES (?, ?, ?, ?, ?)
"""

_SELECT_MESSAGES_SQL: Final[str] = """
SELECT
    m.id,
    m.sender,
    m.recipient,
    m.thread_id,
    m.body,
    m.created_at,
    r.read_at
FROM messages AS m
LEFT JOIN message_reads AS r
    ON r.message_id = m.id AND r.reader = ?
WHERE (m.recipient = ? OR m.recipient = ?)
    AND (? IS NULL OR m.thread_id = ?)
    AND (? = 0 OR r.read_at IS NULL)
    AND m.id > ?
ORDER BY m.id ASC
LIMIT ?
"""

_INSERT_READ_RECEIPT_SQL: Final[str] = """
INSERT OR IGNORE INTO message_reads (message_id, reader, read_at)
VALUES (?, ?, ?)
"""


def resolve_shared_workspace_root(workspace_root: Path) -> Path:
    """DB を置く共有ルート（メインのチェックアウト）を返す。

    git worktree から起動された場合も、すべての worktree で同じ DB を使えるように
    メインのチェックアウトのルートを返す。git の管理下でない・読めない場合は workspace_root を返す。
    """
    root = workspace_root.resolve()
    git_entry = root / ".git"
    if not git_entry.is_file():
        return root
    common_git_dir = _read_common_git_dir(git_entry, root)
    return common_git_dir.parent if common_git_dir is not None else root


def _read_common_git_dir(git_file: Path, root: Path) -> Path | None:
    """worktree の .git ファイル（gitdir: ...）から、共有の .git ディレクトリを辿る。"""
    try:
        lines = git_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if not lines or not lines[0].startswith(_GITDIR_PREFIX):
        return None

    gitdir = Path(lines[0][len(_GITDIR_PREFIX) :].strip())
    admin_dir = (gitdir if gitdir.is_absolute() else root / gitdir).resolve()
    try:
        raw_common_dir = (admin_dir / "commondir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not raw_common_dir:
        return None

    common_dir = Path(raw_common_dir)
    resolved = (common_dir if common_dir.is_absolute() else admin_dir / common_dir).resolve()
    return resolved if resolved.is_dir() else None


def resolve_db_path(raw_path: str | None, workspace_root: Path) -> Path:
    """DB パスを安全に解決し、パストラバーサル（..）を拒否する。"""
    resolved_root = workspace_root.resolve()
    if raw_path is None or raw_path.strip() == "":
        return resolved_root / DEFAULT_DB_DIR_NAME / DEFAULT_DB_FILE_NAME

    candidate = Path(raw_path.strip())
    if ".." in candidate.parts:
        msg = "Invalid database path: parent directory traversal is not allowed."
        raise ValueError(msg)

    resolved = (
        candidate.resolve() if candidate.is_absolute() else (resolved_root / candidate).resolve()
    )
    if resolved.suffix != ".db":
        msg = "Invalid database path: file extension must be '.db'."
        raise ValueError(msg)
    return resolved


def _apply_owner_only_permissions(path: Path, mode: int) -> None:
    """POSIX 環境で所有者限定パーミッション（0700 / 0600）を適用する。"""
    if os.name == "posix" and path.exists():
        os.chmod(path, mode)


def _enable_wal(conn: sqlite3.Connection) -> None:
    """DB を WAL モードにする（設定は DB ファイルに残るので、初期化時に一度だけ行う）。

    複数プロセスが同時に新しい DB を作ると、WAL への切り替えが "database is locked" で
    即座に失敗することがあるため、一定時間だけ再試行する。
    """
    for attempt in range(1, WAL_RETRY_ATTEMPTS + 1):
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == WAL_RETRY_ATTEMPTS:
                raise
            time.sleep(WAL_RETRY_INTERVAL_SECONDS)


class MessageStore:
    """複数 Stdio MCP プロセス間で共有する SQLite WAL メッセージストア。"""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._initialize()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            self._db_path,
            timeout=SQLITE_BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _initialize(self) -> None:
        parent = self._db_path.parent
        parent.mkdir(parents=True, exist_ok=True)
        _apply_owner_only_permissions(parent, _DIR_PERMISSIONS)

        conn = self._connect()
        try:
            _enable_wal(conn)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(_CREATE_MESSAGES_TABLE_SQL)
            conn.execute(_CREATE_MESSAGE_READS_TABLE_SQL)
            conn.execute(_CREATE_MESSAGES_INDEX_SQL)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        _apply_owner_only_permissions(self._db_path, _FILE_PERMISSIONS)

    def send_message(self, payload: SendMessageInput) -> BridgeMessage:
        """メッセージを追記型テーブルに永続化して返す。"""
        created_at = datetime.now(UTC).isoformat()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                _INSERT_MESSAGE_SQL,
                (
                    payload.sender,
                    payload.recipient,
                    payload.thread_id,
                    payload.body,
                    created_at,
                ),
            )
            message_id = cursor.lastrowid
            if message_id is None:
                msg = "Failed to obtain inserted message ID."
                raise RuntimeError(msg)
            conn.execute("COMMIT")
            return BridgeMessage(
                id=int(message_id),
                sender=payload.sender,
                recipient=payload.recipient,
                thread_id=payload.thread_id,
                body=payload.body,
                created_at=created_at,
                read_at=None,
            )
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def read_messages(self, query: ReadMessagesInput) -> list[BridgeMessage]:
        """対象宛先（またはブロードキャスト）のメッセージを取得し、必要に応じ既読化する。"""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE" if query.mark_as_read else "BEGIN")
            rows = conn.execute(
                _SELECT_MESSAGES_SQL,
                (
                    query.recipient,
                    query.recipient,
                    BROADCAST_RECIPIENT,
                    query.thread_id,
                    query.thread_id,
                    1 if query.unread_only else 0,
                    query.after_id,
                    query.limit,
                ),
            ).fetchall()

            read_timestamp = datetime.now(UTC).isoformat()
            messages: list[BridgeMessage] = []
            for row in rows:
                msg_id = int(row["id"])
                existing_read_at: str | None = (
                    str(row["read_at"]) if row["read_at"] is not None else None
                )
                effective_read_at = existing_read_at
                if query.mark_as_read and existing_read_at is None:
                    conn.execute(
                        _INSERT_READ_RECEIPT_SQL,
                        (msg_id, query.recipient, read_timestamp),
                    )
                    effective_read_at = read_timestamp

                messages.append(
                    BridgeMessage(
                        id=msg_id,
                        sender=str(row["sender"]),
                        recipient=str(row["recipient"]),
                        thread_id=str(row["thread_id"]),
                        body=str(row["body"]),
                        created_at=str(row["created_at"]),
                        read_at=effective_read_at,
                    )
                )

            conn.execute("COMMIT")
            return messages
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
