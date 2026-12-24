#!/usr/bin/env bash
# 使い方: scripts/lint/ruff.sh <file>
# Python ファイルを Ruff で自動修正・整形し、自動では直せない違反を報告する。
# Claude Code（.claude/hooks/）と Antigravity（.agents/hooks/）の両方の Hook から呼ばれる共通処理。
# 終了コード: 0 = 問題なし（または対象外のファイル） / 1 = 違反あり（内容は stdout）
set -uo pipefail

file="${1:-}"
[[ "$file" == *.py && -f "$file" ]] || exit 0

root="$(cd "$(dirname "$0")/../.." && pwd)"
case "$file" in
  "$root"/.venv/* | "$root"/frontend/*) exit 0 ;;
  "$root"/*) ;;
  *) exit 0 ;;
esac

ruff="$root/.venv/bin/ruff"
if [[ ! -x "$ruff" ]]; then
  echo "$ruff が見つかりません。プロジェクトのルートで \`uv sync\` を実行してください。"
  exit 1
fi

cd "$root" || exit 1

# 自動修正（未使用 import の削除など）を先に行い、その跡を format で整える
"$ruff" check --fix --quiet "$file" >/dev/null 2>&1

if ! out=$("$ruff" format --quiet "$file" 2>&1); then
  printf 'ruff format に失敗しました（構文エラーの可能性）: %s\n%s\n' "$file" "$out"
  exit 1
fi

if ! out=$("$ruff" check --output-format concise "$file" 2>&1); then
  printf 'Ruff: 自動修正できない違反が残っています。\n%s\n' "$out"
  exit 1
fi
