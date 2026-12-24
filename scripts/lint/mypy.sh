#!/usr/bin/env bash
# 使い方: scripts/lint/mypy.sh <file>
# Python ファイルが渡されたら、プロジェクト全体を mypy で型チェックする。
# 全体を見るのは、ある型の変更が別のファイルを壊したことも検知するため（キャッシュがあれば 1 秒未満）。
# Claude Code（.claude/hooks/）と Antigravity（.agents/hooks/）の両方の Hook から呼ばれる共通処理。
# 終了コード: 0 = 問題なし（または対象外のファイル） / 1 = 型エラーあり（内容は stdout）
set -uo pipefail

file="${1:-}"
[[ "$file" == *.py ]] || exit 0

root="$(cd "$(dirname "$0")/../.." && pwd)"
case "$file" in
  "$root"/.venv/* | "$root"/frontend/*) exit 0 ;;
  "$root"/*) ;;
  *) exit 0 ;;
esac

mypy="$root/.venv/bin/mypy"
if [[ ! -x "$mypy" ]]; then
  echo "$mypy が見つかりません。プロジェクトのルートで \`uv sync\` を実行してください。"
  exit 1
fi

cd "$root" || exit 1

if ! out=$("$mypy" . 2>&1); then
  printf 'mypy: 型エラーがあります。\n%s\n' "$out"
  exit 1
fi
