"""複数プロセスからの同時起動と、worktree をまたいだ DB 共有のテスト。"""

import multiprocessing
from multiprocessing.synchronize import Barrier
from pathlib import Path

from tools.agent_bridge.storage import MessageStore, resolve_shared_workspace_root

_PROCESSES_PER_ROUND = 6
_ROUNDS = 5
_JOIN_TIMEOUT_SECONDS = 30


def _open_store_when_released(db_path: str, barrier: Barrier) -> None:
    barrier.wait()
    MessageStore(db_path=Path(db_path))


def _start_stores_simultaneously(db_path: Path) -> list[int | None]:
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(_PROCESSES_PER_ROUND)
    processes = [
        ctx.Process(target=_open_store_when_released, args=(str(db_path), barrier))
        for _ in range(_PROCESSES_PER_ROUND)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(_JOIN_TIMEOUT_SECONDS)
    return [process.exitcode for process in processes]


def test_stores_opened_simultaneously_on_fresh_db_all_succeed(tmp_path: Path) -> None:
    # Claude Code と Antigravity がまだ DB の無い状態で同時にサーバーを起動しても、
    # どちらも "database is locked" で落ちないこと
    for round_index in range(_ROUNDS):
        db_path = tmp_path / f"round-{round_index}" / "messages.db"
        exit_codes = _start_stores_simultaneously(db_path)
        assert exit_codes == [0] * _PROCESSES_PER_ROUND, f"round {round_index}: {exit_codes}"


def _make_main_checkout(root: Path) -> Path:
    git_dir = root / ".git"
    git_dir.mkdir(parents=True)
    return git_dir


def _make_worktree(main_git_dir: Path, worktree_root: Path, name: str, gitdir_line: str) -> None:
    admin_dir = main_git_dir / "worktrees" / name
    admin_dir.mkdir(parents=True)
    (admin_dir / "commondir").write_text("../..\n")
    worktree_root.mkdir(parents=True)
    (worktree_root / ".git").write_text(f"gitdir: {gitdir_line}\n")


def test_shared_root_of_main_checkout_is_itself(tmp_path: Path) -> None:
    main = tmp_path / "repo"
    _make_main_checkout(main)
    assert resolve_shared_workspace_root(main) == main.resolve()


def test_shared_root_of_worktree_is_main_checkout(tmp_path: Path) -> None:
    main = tmp_path / "repo"
    git_dir = _make_main_checkout(main)
    worktree = main / ".claude" / "worktrees" / "feature"
    _make_worktree(git_dir, worktree, "feature", str(git_dir / "worktrees" / "feature"))

    assert resolve_shared_workspace_root(worktree) == main.resolve()


def test_shared_root_supports_relative_gitdir(tmp_path: Path) -> None:
    main = tmp_path / "repo"
    git_dir = _make_main_checkout(main)
    worktree = tmp_path / "sibling-worktree"
    _make_worktree(git_dir, worktree, "sibling", "../repo/.git/worktrees/sibling")

    assert resolve_shared_workspace_root(worktree) == main.resolve()


def test_shared_root_without_git_falls_back_to_given_root(tmp_path: Path) -> None:
    assert resolve_shared_workspace_root(tmp_path) == tmp_path.resolve()


def test_shared_root_with_malformed_git_file_falls_back_to_given_root(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("this is not a gitdir pointer\n")
    assert resolve_shared_workspace_root(tmp_path) == tmp_path.resolve()


def test_shared_root_with_missing_worktree_admin_dir_falls_back(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text(f"gitdir: {tmp_path / 'gone' / '.git' / 'worktrees' / 'x'}\n")
    assert resolve_shared_workspace_root(tmp_path) == tmp_path.resolve()
