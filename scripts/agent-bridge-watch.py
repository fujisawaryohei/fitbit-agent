#!/usr/bin/env python3
"""Agent Bridge SQLite DB の未読メッセージを監視し、到着時に通知して終了するヘルパー。

使用例:
  python3 scripts/agent-bridge-watch.py --reader antigravity
  python3 scripts/agent-bridge-watch.py --reader claude --interval 2
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

QUERY = """
SELECT m.id, m.sender, m.recipient, m.thread_id, m.created_at
FROM messages m
LEFT JOIN message_reads r
  ON r.message_id = m.id AND r.reader = ?
WHERE m.recipient IN (?, 'all')
  AND r.message_id IS NULL
ORDER BY m.id ASC
"""


def resolve_shared_db_path() -> Path:
    """git worktree から実行してもメインチェックアウトの .agent-bridge/messages.db を返す。"""
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        git_entry = candidate / ".git"
        if git_entry.is_dir():
            return candidate / ".agent-bridge" / "messages.db"
        if git_entry.is_file():
            common_dir = _read_common_git_dir(git_entry, candidate)
            root = common_dir.parent if common_dir is not None else candidate
            return root / ".agent-bridge" / "messages.db"
    return cwd / ".agent-bridge" / "messages.db"


def _read_common_git_dir(git_file: Path, root: Path) -> Path | None:
    """worktree の .git ファイル（gitdir: ...）から共有の .git ディレクトリを辿る。"""
    try:
        lines = git_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if not lines or not lines[0].startswith("gitdir:"):
        return None

    gitdir = Path(lines[0][len("gitdir:") :].strip())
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


def watch_once(db_path: Path, reader: str, interval: float) -> int:
    """reader（または all）宛の未読メッセージが 1 件以上届くまで監視し、届いたら出力して終了する。"""
    consecutive_errors = 0
    reported_error = False
    while True:
        if db_path.exists():
            try:
                # WAL モードの SQLite DB は -shm 不在時に mode=ro で開けないため通常接続で SELECT のみ行う
                conn = sqlite3.connect(str(db_path), timeout=2.0)
                try:
                    rows = conn.execute(QUERY, (reader, reader)).fetchall()
                finally:
                    conn.close()
                consecutive_errors = 0
                reported_error = False
                if rows:
                    for row in rows:
                        print(
                            f"NEW_MESSAGE id={row[0]} sender={row[1]} "
                            f"recipient={row[2]} thread_id={row[3]} created_at={row[4]}",
                            flush=True,
                        )
                    return 0
            except sqlite3.OperationalError as exc:
                consecutive_errors += 1
                if consecutive_errors >= 5 and not reported_error:
                    print(f"MONITOR_ERROR {exc}", flush=True)
                    reported_error = True
        time.sleep(interval)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Watch Agent Bridge SQLite DB for unread messages."
    )
    parser.add_argument(
        "--reader",
        required=True,
        help="Agent name to watch for (e.g. 'antigravity' or 'claude').",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Polling interval in seconds (default: 2.0).",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional explicit path to messages.db.",
    )
    args = parser.parse_args()
    db_path = args.db_path if args.db_path is not None else resolve_shared_db_path()
    return watch_once(db_path=db_path, reader=args.reader, interval=max(0.5, args.interval))


if __name__ == "__main__":
    sys.exit(main())
