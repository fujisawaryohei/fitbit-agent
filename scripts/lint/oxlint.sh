#!/usr/bin/env bash
# 使い方: scripts/lint/oxlint.sh <file>
# frontend の JS/TS ファイルを Oxlint で自動修正し、自動では直せない違反を報告する。
# Claude Code（.claude/hooks/）と Antigravity（.agents/hooks/）の両方の Hook から呼ばれる共通処理。
# 終了コード: 0 = 問題なし（または対象外のファイル） / 1 = 違反あり（内容は stdout）
set -uo pipefail

file="${1:-}"
[[ -f "$file" ]] || exit 0
case "$file" in
  *.ts | *.tsx | *.js | *.jsx | *.mjs | *.cjs | *.mts | *.cts) ;;
  *) exit 0 ;;
esac

root="$(cd "$(dirname "$0")/../.." && pwd)"
frontend="$root/frontend"
case "$file" in
  "$frontend"/node_modules/* | "$frontend"/.next/*) exit 0 ;;
  "$frontend"/*) ;;
  *) exit 0 ;;
esac

oxlint="$frontend/node_modules/.bin/oxlint"
if [[ ! -x "$oxlint" ]]; then
  echo "$oxlint が見つかりません。frontend で \`npm install\` を実行してください。"
  exit 1
fi

# frontend/.oxlintrc.json を読ませるため frontend から実行する
cd "$frontend" || exit 1

"$oxlint" --fix "$file" >/dev/null 2>&1

if ! out=$("$oxlint" "$file" 2>&1); then
  printf 'Oxlint: 自動修正できない違反が残っています。\n%s\n' "$out"
  exit 1
fi
