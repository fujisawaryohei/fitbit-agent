#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit):
# 編集された frontend の JS/TS ファイルを Oxlint で自動修正し、自動では直せない違反を exit 2 で Claude に返す。
set -uo pipefail

file=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')
[[ -f "$file" ]] || exit 0
case "$file" in
  *.ts | *.tsx | *.js | *.jsx | *.mjs | *.cjs | *.mts | *.cts) ;;
  *) exit 0 ;;
esac

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
frontend="$root/frontend"
case "$file" in
  "$frontend"/node_modules/* | "$frontend"/.next/*) exit 0 ;;
  "$frontend"/*) ;;
  *) exit 0 ;;
esac

oxlint="$frontend/node_modules/.bin/oxlint"
if [[ ! -x "$oxlint" ]]; then
  echo "[oxlint hook] $oxlint が見つかりません。frontend で \`npm install\` を実行してください。" >&2
  exit 2
fi

# frontend/.oxlintrc.json を読ませるため frontend から実行する
cd "$frontend" || exit 2

"$oxlint" --fix "$file" >/dev/null 2>&1

if ! out=$("$oxlint" "$file" 2>&1); then
  printf '[oxlint hook] 自動修正できない違反が残っています。コードを直してください（設定を緩めて通さないこと）:\n%s\n' "$out" >&2
  exit 2
fi
