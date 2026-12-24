#!/usr/bin/env bash
# Antigravity の hooks.json 用アダプター。
# 使い方: .agents/hooks/lint.sh <post-tool|pre-invocation|stop>
#
# Antigravity の PostToolUse は `{}` を返すだけで、Claude Code の「exit 2 で違反を返す」に当たる仕組みがない。
# そこで 3 つのイベントを組み合わせて同じ効果を出す:
#   post-tool      : 編集されたファイル（toolCall.args.TargetFile）を scripts/lint/*.sh で自動修正・検査し、
#                    残った違反を会話ごとの一時ディレクトリに記録する
#   pre-invocation : 記録済みの違反を再確認し、残っていればモデルに ephemeralMessage として注入する
#   stop           : 違反が残っていれば decision: continue で作業を続けさせる
set -uo pipefail

mode="${1:-}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
linters=(ruff mypy oxlint)

payload=$(cat)
conversation=$(jq -r '.conversationId // "default"' <<<"$payload" | tr -d '\n' | tr -c 'A-Za-z0-9_-' '_')
state_dir="${TMPDIR:-/tmp}/agy-lint/$conversation"
mkdir -p "$state_dir"

# 記録のキー。mypy はプロジェクト全体を見るので 1 件にまとめる
state_key() {
  local linter="$1" file="$2"
  if [[ "$linter" == mypy ]]; then
    echo "mypy__project"
  else
    echo "${linter}__$(printf '%s' "$file" | shasum | cut -c1-16)"
  fi
}

# 1 つのリンターを実行し、結果に応じて記録を更新する（1 行目にファイルパス、2 行目以降に違反内容）
run_linter() {
  local linter="$1" file="$2" key out
  key=$(state_key "$linter" "$file")
  if out=$("$root/scripts/lint/$linter.sh" "$file"); then
    rm -f -- "$state_dir/$key"
  else
    printf '%s\n%s\n' "$file" "$out" >"$state_dir/$key"
  fi
}

# 記録済みの違反をもう一度検査する（シェルなど編集ツール以外で直された場合に備える）
recheck_pending() {
  local entry linter file
  for entry in "$state_dir"/*; do
    [[ -f "$entry" ]] || continue
    linter="$(basename "$entry")"
    linter="${linter%%__*}"
    file=$(head -n 1 "$entry")
    run_linter "$linter" "$file"
  done
}

pending_report() {
  local entry
  for entry in "$state_dir"/*; do
    [[ -f "$entry" ]] || continue
    tail -n +2 "$entry"
    echo
  done
}

case "$mode" in
  post-tool)
    error=$(jq -r '.error // empty' <<<"$payload")
    file=$(jq -r '.toolCall.args.TargetFile // empty' <<<"$payload")
    if [[ -z "$error" && -n "$file" ]]; then
      [[ "$file" == /* ]] || file="$root/$file"
      for linter in "${linters[@]}"; do
        run_linter "$linter" "$file"
      done
    fi
    echo '{}'
    ;;
  pre-invocation)
    recheck_pending
    report=$(pending_report)
    if [[ -n "$report" ]]; then
      jq -n --arg msg "[lint hook] 自動修正できないリンター違反が残っています。先にコードを直してください（設定の緩和・noqa・type: ignore で通さないこと）。

$report" '{injectSteps: [{ephemeralMessage: $msg}]}'
    else
      echo '{}'
    fi
    ;;
  stop)
    reason=$(jq -r '.terminationReason // empty' <<<"$payload")
    recheck_pending
    report=$(pending_report)
    if [[ "$reason" == NO_TOOL_CALL && -n "$report" ]]; then
      jq -n --arg msg "[lint hook] リンター違反が残っているため、まだ完了にできません。次の違反を直してください。

$report" '{decision: "continue", reason: $msg}'
    else
      echo '{}'
    fi
    ;;
  *)
    echo "[lint hook] 未知のモード: '$mode'（post-tool / pre-invocation / stop のいずれか）" >&2
    echo '{}'
    ;;
esac
