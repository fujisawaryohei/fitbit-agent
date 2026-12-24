#!/usr/bin/env bash
# Claude Code PostToolUse (Edit|Write|MultiEdit) 用のアダプター。
# 使い方: .claude/hooks/lint.sh <ruff|mypy|oxlint>
# 編集されたファイルを scripts/lint/<linter>.sh に渡し、違反が残れば exit 2 で Claude に返す（その場で直させる）。
set -uo pipefail

linter="${1:-}"
case "$linter" in
  ruff | mypy | oxlint) ;;
  *)
    echo "[lint hook] 未知のリンター: '$linter'（ruff / mypy / oxlint のいずれか）" >&2
    exit 1
    ;;
esac

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
file=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')
[[ -n "$file" ]] || exit 0

if ! out=$("$root/scripts/lint/$linter.sh" "$file"); then
  printf '[%s hook] %s\nコードを直してください（設定の緩和・noqa・type: ignore で通さないこと）。\n' "$linter" "$out" >&2
  exit 2
fi
