# Agent Bridge MCP Server（Claude Code ↔ Antigravity 共有ローカル MCP）

Claude Code と Antigravity の間で、**常駐サーバーの手動起動なし** にメッセージをインタラクティブに送受信するためのローカル共有 MCP サーバーです。

## 仕組み

- **Stdio トランスポート**: Claude Code と Antigravity がそれぞれ裏側で `python -m tools.agent_bridge` を子プロセスとして自動起動・自動終了します（ネットワークポートは開きません）。
- **共有 SQLite（WAL モード）**: 両方のプロセスが共通のローカルファイル `.agent-bridge/messages.db`（所有者限定 `0o600`・Git 除外済み）を読み書きしてリアルタイムにやり取りします。
  - DB は**メインのチェックアウトのルート**に置きます。Claude Code を git worktree（`.claude/worktrees/...` など）で起動しても、worktree の `.git` ファイルから共有の `.git` を辿って同じ DB を使うので、Antigravity とやり取りできます。
  - 別の場所に置きたいときは、両方の設定の `env` に `AGENT_BRIDGE_DB_PATH`（`.db` で終わるパス）を同じ値で指定します。
  - DB がまだ無い状態で両方が同時に起動しても、WAL への切り替えを再試行するので、片方が `database is locked` で落ちることはありません。

```text
Claude Code (.mcp.json, AGENT_BRIDGE_AGENT_NAME=claude)
  ◀── Stdio JSON-RPC ──▶ agent-bridge Process 1 ─┐
                                                 ├─▶ .agent-bridge/messages.db (SQLite WAL)
Antigravity (.agents/plugins/agent-bridge/)      │
  ◀── Stdio JSON-RPC ──▶ agent-bridge Process 2 ─┘
```

---

## 提供ツール（3 ツール）

| ツール名 | 用途 | 主な引数 |
|---|---|---|
| `send_message` | 相手エージェントへメッセージ送信 | `recipient`（`claude` / `antigravity` / `all`）, `body`, `thread_id`（既定 `"default"`） |
| `read_messages` | 未読または履歴メッセージ取得 | `recipient`（省略時は自身）, `thread_id`, `unread_only`, `mark_as_read`, `after_id`, `limit` |
| `wait_for_message` | 相手からの返信をタイムアウト付きで待機 | `recipient`（省略時は自身）, `thread_id`, `after_id`, `timeout_seconds`（1〜300秒）, `mark_as_read` |

---

## セットアップ手順

### 1. 依存パッケージの同期（公式 `mcp` SDK）

```bash
# リポジトリルートで実行
uv sync --group mcp
```

### 2. Claude Code 側の有効化
リポジトリルートに `.mcp.json` を配置済みです。Claude Code を本リポジトリで再起動し、`agent-bridge` MCP サーバーの有効化を承認してください。

### 3. Antigravity 側の有効化
ワークスペースプラグインとして `.agents/plugins/agent-bridge/`（`plugin.json` + `mcp_config.json`）を配置済みです。

Antigravity を再起動して **Additional Options (...) > MCP Servers** に `agent-bridge` が表示されることを確認してください。
もしグローバル設定（`~/.gemini/config/mcp_config.json`）へ手動登録したい場合は、以下を追記します：

```json
{
  "mcpServers": {
    "agent-bridge": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/Users/fujisawaryohei/Development/fitbit-agent",
        "--group",
        "mcp",
        "python",
        "-m",
        "tools.agent_bridge"
      ],
      "env": {
        "AGENT_BRIDGE_AGENT_NAME": "antigravity"
      }
    }
  }
}
```

---

## インタラクティブ対話の使い方例

1. **Antigravity 側への指示**:
   > `agent-bridge` の `send_message` で `claude` 宛に「`pyproject.toml` のレビュー依頼」を送って、`wait_for_message` で返信を待って
2. **Claude Code 側への指示**:
   > `agent-bridge` の `read_messages` で `antigravity` からのメッセージを確認し、対応後に `send_message` で `antigravity` へ返信して

---

## テスト・品質・セキュリティ検証

```bash
# ユニットテスト + Hypothesis プロパティベーステスト
uv run pytest tools/agent_bridge/tests/ -q

# 既存プロジェクト統一 Linter / Type Checker
make lint

# 依存パッケージ脆弱性チェック（SECURITY-10）
uv run pip-audit
```

---

## セキュリティ仕様（Security Baseline 準拠）

- **ローカル完結（SECURITY-01 / 06）**: ネットワークポート非開放、`.agent-bridge/` は `0o700`・DB ファイルは `0o600`、Git 除外済み
- **構造化ログ（SECURITY-03）**: `stderr` のみへ JSON 出力（`stdout` 非汚染）、メッセージ本文や機密情報は一切ログに記録しない
- **入力検証・SQLi 耐性（SECURITY-05）**: 全引数を Pydantic 厳格検証、全クエリを `?` パラメータ化 SQL のみで実行
- **データ整合性（SECURITY-08 / 13）**: `messages` テーブルは追記専用、`message_reads` でエージェント別に既読状態を分離管理
- **Fail-Closed 例外境界（SECURITY-09 / 15）**: 全 DB 操作でロールバック＆クローズを保証し、スタックトレースを返さない
