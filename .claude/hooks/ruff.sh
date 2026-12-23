#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit):
# 編集された Python ファイルを Ruff で整形・自動修正し、自動では直せない違反を exit 2 で Claude に返す。
set -uo pipefail

file=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')
[[ "$file" == *.py && -f "$file" ]] || exit 0

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
case "$file" in
  "$root"/.venv/* | "$root"/frontend/*) exit 0 ;;
  "$root"/*) ;;
  *) exit 0 ;;
esac

ruff="$root/.venv/bin/ruff"
if [[ ! -x "$ruff" ]]; then
  echo "[ruff hook] $ruff が見つかりません。プロジェクトのルートで \`uv sync\` を実行してください。" >&2
  exit 2
fi

cd "$root" || exit 2

# 自動修正（未使用 import の削除など）を先に行い、その跡を format で整える
"$ruff" check --fix --quiet "$file" >/dev/null 2>&1

if ! out=$("$ruff" format --quiet "$file" 2>&1); then
  printf '[ruff hook] ruff format に失敗しました（構文エラーの可能性）: %s\n%s\n' "$file" "$out" >&2
  exit 2
fi

if ! out=$("$ruff" check --output-format concise "$file" 2>&1); then
  printf '[ruff hook] 自動修正できない違反が残っています。コードを直してください（設定を緩めて通さないこと）:\n%s\n' "$out" >&2
  exit 2
fi
