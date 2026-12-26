# Code Generation Plan — Claude Code ↔ Antigravity 共有ローカル MCP サーバー（Agent Bridge）

> **Single Source of Truth**: 本計画は `agent-bridge-mcp` ユニットの Code Generation で実行する全ステップを定義する。各ステップ完了直後に `[x]` を記録すること。

## Unit Context

| 項目 | 内容 |
|---|---|
| **Unit Name** | `agent-bridge-mcp` |
| **Project Type** | Brownfield（既存 `fitbit-agent` への統合・単一 `pyproject.toml`） |
| **Workspace Root** | `/Users/fujisawaryohei/Development/fitbit-agent` |
| **要件ドキュメント** | `aidlc-docs/inception/requirements/agent-bridge-mcp-requirements.md` |
| **実行計画** | `aidlc-docs/inception/plans/agent-bridge-mcp-execution-plan.md` |
| **適用拡張ルール** | Security Baseline（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15）+ Property-Based Testing（Hypothesis Full） |

## Requirements Traceability

| 要件 ID | 対応ステップ |
|---|---|
| FR-01（Stdio + 共有 SQLite WAL） | Step 5, Step 6 |
| FR-02（`send_message`, `read_messages`, `wait_for_message`） | Step 3, Step 5, Step 6 |
| FR-03（単一 `pyproject.toml` 統合・`ruff`/`mypy`/`pytest` 準拠） | Step 2, Step 3 〜 Step 7 |
| FR-04（`.mcp.json`・`.agents/plugins/agent-bridge/`・`.gitignore`・README） | Step 1, Step 8, Step 9 |
| NFR-01・NFR-02（同時実行安全性・Hypothesis PBT） | Step 5, Step 6, Step 7 |
| NFR-SEC-01 〜 NFR-SEC-11（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15） | Step 1 〜 Step 10 |

---

## Execution Steps

- [x] **Step 1: `.gitignore` の更新（既存ファイル編集）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/.gitignore`
  - **Action**: ローカル共有 SQLite DB・WAL/SHM・ログ格納用ディレクトリ `.agent-bridge/` を除外追加する。
  - **Traceability**: FR-04, NFR-SEC-08 (SECURITY-11)

- [x] **Step 2: `pyproject.toml` の更新（既存ファイル編集）**
  - **Target**: `/Users/fujisawaryohei/Development/fitbit-agent/pyproject.toml`
  - **Action**:
    - `[dependency-groups]` に `mcp = ["mcp>=1.2.0,<2.0.0"]` を追加し、`dev` グループから `{include-group = "mcp"}` で参照する（単一 `pyproject.toml` 維持）
    - `[[tool.mypy.overrides]]` のテスト緩和対象に `"tools.agent_bridge.tests.*"` を追加
    - `[[tool.mypy.overrides]]` の `ignore_missing_imports = true` 対象に `"mcp.*"` を追加
  - **Traceability**: FR-03, NFR-SEC-07 (SECURITY-10)

- [x] **Step 3: パッケージ初期化 & 入力/出力スキーマ作成（`schemas.py`）**
  - **Target**: `tools/__init__.py`, `tools/agent_bridge/__init__.py`, `tools/agent_bridge/schemas.py`
  - **Action**: 全ツールの入出力 Pydantic モデル（`ConfigDict(extra="forbid")`）を定義する。`sender`/`recipient`/`thread_id` に正規表現 `^[a-zA-Z0-9._-]{1,64}$`、`body` に `1..32768`、`limit` に `1..100`、`timeout_seconds` に `1..300`、`after_id` に `>= 0` を強制。
  - **Traceability**: FR-02, NFR-SEC-03 (SECURITY-05), NFR-SEC-08 (SECURITY-11)

- [x] **Step 4: 構造化ロガー作成（`logging_config.py`）**
  - **Target**: `tools/agent_bridge/logging_config.py`
  - **Action**: `sys.stderr` 専用（`stdout` 汚染厳禁）の JSON 構造化ロガーを実装する。`timestamp`, `correlation_id`, `level`, `logger`, `event`, `message` および安全なメタデータのみ記録し、メッセージ本文・トークンを一切出力しない。
  - **Traceability**: NFR-SEC-02 (SECURITY-03)

- [x] **Step 5: SQLite WAL 共有ストレージ実装（`storage.py`）**
  - **Target**: `tools/agent_bridge/storage.py`
  - **Action**:
    - 追記専用 `messages` テーブルとエージェント別既読管理 `message_reads` テーブル（主キー `(message_id, reader)`）を作成（ブロードキャスト `"all"` も各エージェント独立で既読管理可能）
    - `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON` を設定
    - ディレクトリ `0o700`・DB ファイル `0o600` 権限を適用、DB パス正規化・トラバーサル検証を実施
    - 全 SQL を `?` プレースホルダのパラメータ化クエリのみで実装し、全操作を `try/except/finally`（ロールバック + クローズ）で保護
  - **Traceability**: FR-01, FR-02, NFR-01, NFR-SEC-01 (SECURITY-01), NFR-SEC-03 (SECURITY-05), NFR-SEC-04 (SECURITY-06), NFR-SEC-05 (SECURITY-08), NFR-SEC-10 (SECURITY-13), NFR-SEC-11 (SECURITY-15)

- [x] **Step 6: MCP サーバー & エントリポイント実装（`server.py`, `__main__.py`）**
  - **Target**: `tools/agent_bridge/server.py`, `tools/agent_bridge/__main__.py`
  - **Action**:
    - テスト可能なサービス層 `AgentBridgeService` と `FastMCP("agent-bridge")` ラッパーを分離実装
    - `send_message`, `read_messages`, `wait_for_message`（`asyncio.to_thread` + `asyncio.sleep(0.2)` による非ブロッキング待機）を実装
    - 全ツールに `correlation_id` 発行・構造化ログ・トップレベル例外境界（Fail-Closed・スタックトレース非露出）を実装
    - `python -m tools.agent_bridge` で `mcp.run(transport="stdio")` を起動
  - **Traceability**: FR-01, FR-02, NFR-01, NFR-SEC-02, NFR-SEC-06, NFR-SEC-08, NFR-SEC-11

- [x] **Step 7: ユニットテスト & Hypothesis プロパティベーステスト作成**
  - **Target**: `tools/agent_bridge/tests/__init__.py`, `test_storage.py`, `test_server.py`, `test_properties.py`
  - **Action**:
    - ストレージ単体テスト（CRUD、WAL、既読分離、ブロードキャスト `"all"`、SQL インジェクション耐性、パーミッション `0o700`/`0o600`、パストラバーサル拒否）
    - サービス・非同期テスト（`wait_for_message` の着信検知・タイムアウト・エラー境界 Fail-Closed・stderr ログ検証）
    - Hypothesis PBT（ラウンドトリップ不変条件、バリデーション境界不変条件、既読マークべき等性・順序保存）
  - **Traceability**: FR-03, NFR-02 (PBT), NFR-SEC-03, NFR-SEC-05, NFR-SEC-11

- [x] **Step 8: Claude Code & Antigravity 向け MCP 設定ファイル作成**
  - **Target**: `.mcp.json`, `.agents/plugins/agent-bridge/plugin.json`, `.agents/plugins/agent-bridge/mcp_config.json`
  - **Action**:
    - `.mcp.json`: Claude Code が `AGENT_BRIDGE_AGENT_NAME=claude` で `uv run --group mcp python -m tools.agent_bridge` を Stdio 起動する設定
    - `.agents/plugins/agent-bridge/`: Antigravity がワークスペースプラグインとして自動検出し、`AGENT_BRIDGE_AGENT_NAME=antigravity` で Stdio 起動する設定（シークレット直書きなし）
  - **Traceability**: FR-04, NFR-SEC-09 (SECURITY-12)

- [x] **Step 9: セットアップ & 利用ガイド作成（`tools/agent_bridge/README.md`）**
  - **Target**: `tools/agent_bridge/README.md`
  - **Action**: `uv sync --group mcp`、Claude Code / Antigravity 登録方法（グローバル `~/.gemini/config/mcp_config.json` 例含む）、インタラクティブ対話の使い方、セキュリティ仕様、テスト手順を記載する。
  - **Traceability**: FR-04, NFR-SEC-07

- [x] **Step 10: Code Generation サマリー作成 & 進捗・監査ログ更新**
  - **Target**: `aidlc-docs/construction/agent-bridge-mcp/code/implementation-summary.md`, 本計画ファイル, `aidlc-docs/aidlc-state.md`, `aidlc-docs/audit.md`
  - **Action**: 変更/作成ファイル一覧・重複ファイル不在確認・Security Baseline 準拠記録を作成し、全ステップのチェックボックスを `[x]` に更新する。
  - **Traceability**: Security Baseline Extension 準拠確認
