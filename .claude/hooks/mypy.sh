#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit):
# Python ファイルが編集されたら、プロジェクト全体を mypy で型チェックし、エラーを exit 2 で Claude に返す。
# 全体を見るのは、ある型の変更が別のファイルを壊したことも検知するため（キャッシュがあれば 1 秒未満）。
set -uo pipefail

file=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')
[[ "$file" == *.py ]] || exit 0

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
case "$file" in
  "$root"/.venv/* | "$root"/frontend/*) exit 0 ;;
  "$root"/*) ;;
  *) exit 0 ;;
esac

mypy="$root/.venv/bin/mypy"
if [[ ! -x "$mypy" ]]; then
  echo "[mypy hook] $mypy が見つかりません。プロジェクトのルートで \`uv sync\` を実行してください。" >&2
  exit 2
fi

cd "$root" || exit 2

if ! out=$("$mypy" . 2>&1); then
  printf '[mypy hook] 型エラーがあります。コードを直してください（type: ignore や設定の緩和で通さないこと）:\n%s\n' "$out" >&2
  exit 2
fi
