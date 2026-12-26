# Code Generation Summary — `agent-bridge-mcp`

## 変更・作成ファイル一覧

### 既存ファイルの変更（In-Place Modification / 重複ファイルなし）
- `.gitignore` — `.agent-bridge/`（ローカル共有 SQLite DB・WAL/SHM・ログ）を除外追加
- `pyproject.toml` — `[dependency-groups]` に `mcp = ["mcp>=1.2.0,<2.0.0"]` を追加（`dev` から `{ include-group = "mcp" }` で統合）、`mypy` オーバーライドに `tools.agent_bridge.tests.*` および `mcp.*` を追加

### 新規作成ファイル（実装・テスト・設定・ドキュメント）
- `tools/__init__.py`
- `tools/agent_bridge/__init__.py`
- `tools/agent_bridge/schemas.py` — 全ツール入出力 Pydantic モデル（`extra="forbid"`, 正規表現・長さ・上限検証）
- `tools/agent_bridge/logging_config.py` — `stderr` 専用 JSON 構造化ロガー（`correlation_id` 付き・本文非記録）
- `tools/agent_bridge/storage.py` — SQLite WAL 共有ストア（追記専用 `messages` + エージェント別 `message_reads`・完全パラメータ化 SQL・`0o700`/`0o600`・パス検証・`try/except/finally`）
- `tools/agent_bridge/server.py` — `AgentBridgeService` + `FastMCP("agent-bridge")`（`send_message` / `read_messages` / `wait_for_message`・`asyncio.to_thread`・Fail-Closed 例外境界）
- `tools/agent_bridge/__main__.py` — Stdio エントリポイント（`python -m tools.agent_bridge`）
- `tools/agent_bridge/tests/__init__.py`
- `tools/agent_bridge/tests/test_storage.py` — ストレージ・パーミッション・ブロードキャスト分離・SQLi 耐性テスト
- `tools/agent_bridge/tests/test_server.py` — 2 エージェント間送受信・stderr ログ非露出・非同期 `wait_for_message` 着信/タイムアウト・Fail-Closed テスト
- `tools/agent_bridge/tests/test_properties.py` — Hypothesis プロパティベーステスト（ラウンドトリップ順序・既読べき等性・不正識別子/境界値拒否）
- `.mcp.json` — Claude Code 用 MCP 設定（`AGENT_BRIDGE_AGENT_NAME=claude`）
- `.agents/plugins/agent-bridge/plugin.json` — Antigravity ワークスペースプラグインマニフェスト
- `.agents/plugins/agent-bridge/mcp_config.json` — Antigravity 用 MCP 設定（`AGENT_BRIDGE_AGENT_NAME=antigravity`）
- `tools/agent_bridge/README.md` — セットアップ・グローバル登録例・対話利用例・テスト手順

## Security Baseline 準拠検証

| Rule | Status | 検証内容 |
|---|---|---|
| SECURITY-01 | ✅ Compliant | Stdio パイプ専用（ネットワーク非露出）、`.agent-bridge/` `0o700`・DB `0o600` |
| SECURITY-02 | N/A | LB / API Gateway / CDN 等のネットワーク仲介なし |
| SECURITY-03 | ✅ Compliant | `logging_config.py` で `stderr` 専用 JSON 構造化ログ・`correlation_id`・本文非出力を実装＋テスト済み |
| SECURITY-04 | N/A | HTML 配信 Web エンドポイントなし |
| SECURITY-05 | ✅ Compliant | `schemas.py` Pydantic 厳格検証 + `storage.py` 100% 静的 `?` パラメータ化 SQL + パストラバーサル拒否 |
| SECURITY-06 | ✅ Compliant | `0o700`/`0o600` 最小権限・3 メッセージングツールのみ公開 |
| SECURITY-07 | N/A | ネットワークポート開放・FW 設定なし |
| SECURITY-08 | ✅ Compliant | `recipient` スコープ制御および `message_reads` によるエージェント別既読分離 |
| SECURITY-09 | ✅ Compliant | 認証情報なし・スタックトレース非露出（`ErrorResult`）・最小依存（公式 `mcp` SDK のみ） |
| SECURITY-10 | ✅ Compliant | 公式 PyPI `mcp>=1.2.0,<2.0.0` を `pyproject.toml` に追加、`uv.lock` + `pip-audit` 検証手順あり |
| SECURITY-11 | ✅ Compliant | 4 モジュール責務分離・多層防御（Pydantic + SQLite `CHECK` + パラメータ化 SQL + `.gitignore`） |
| SECURITY-12 | ✅ Compliant | コード・`.mcp.json`・`mcp_config.json` にシークレット直書きなし |
| SECURITY-13 | ✅ Compliant | JSON / SQLite プリミティブ型のみ（`pickle` 不使用）・追記専用 `messages` テーブル |
| SECURITY-14 | N/A | クラウド運用監視・アラート基盤は対象外 |
| SECURITY-15 | ✅ Compliant | 全 DB 操作 `try/except/finally`（ロールバック + クローズ）・全ツールに Fail-Closed 例外境界 |
