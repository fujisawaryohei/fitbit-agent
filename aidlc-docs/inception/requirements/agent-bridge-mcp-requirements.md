# Requirements Document — Claude Code ↔ Antigravity 共有ローカル MCP サーバー（Agent Bridge）

## Intent Analysis

| 項目 | 内容 |
|---|---|
| **ユーザーリクエスト** | Claude Code と Antigravity の間でメッセージをインタラクティブにやり取りするための共有ローカル MCP サーバーをこのプロジェクトに作成する |
| **リクエスト種別** | New Feature / Developer Tooling（Brownfield プロジェクトへのローカル MCP サーバー追加） |
| **スコープ** | Single Component + Workspace Config（`tools/agent_bridge/` + ルート `pyproject.toml` + `.mcp.json` + `.agents/plugins/agent-bridge/` + `.gitignore` + ユニット/PBT テスト） |
| **複雑度** | Moderate（Stdio MCP × マルチプロセス同時アクセス SQLite WAL、ブロッキング返信待機、Pydantic バリデーション、Security Baseline + PBT 準拠） |
| **深度レベル** | Standard |

---

## 機能要件（Functional Requirements）

### FR-01: Stdio + 共有 SQLite（WAL モード）アーキテクチャ
- Claude Code と Antigravity がそれぞれ自動的にローカル MCP プロセスを **Stdio トランスポート** で起動し、共通のローカル SQLite データベースファイル（デフォルト: `<workspace>/.agent-bridge/messages.db`）を介してリアルタイムにメッセージを送受信できること
- 常駐 HTTP サーバーの手動起動を不要とすること
- SQLite は **WAL モード（`PRAGMA journal_mode=WAL`）** および **`busy_timeout`**（例: 5000ms）を有効化し、Claude Code と Antigravity の同時読み書きでロック競合エラーが起きにくい構成とすること

### FR-02: MCP ツール群（基本メッセージング + 返信待機）
公式 Python MCP SDK（`mcp` / FastMCP）を用い、以下の 3 つの MCP ツールを提供すること：

1. **`send_message`**
   - 入力: `recipient`（宛先エージェント名、例: `claude`, `antigravity`, `all`）、`body`（メッセージ本文）、`sender`（省略時は環境変数 `AGENT_BRIDGE_AGENT_NAME`）、`thread_id`（任意・デフォルト `"default"`）
   - 動作: メッセージを SQLite に永続化し、採番された `message_id`・`thread_id`・`created_at` を返す
2. **`read_messages`**
   - 入力: `recipient`（省略時は自身のエージェント名）、`thread_id`（任意フィルタ）、`unread_only`（デフォルト `true`）、`mark_as_read`（デフォルト `true`）、`limit`（デフォルト `20`、上限 `100`）
   - 動作: 対象メッセージを作成日時昇順（`id ASC`）で取得し、`mark_as_read=true` の場合は対象レコードに `read_at` を記録する
3. **`wait_for_message`**
   - 入力: `recipient`（省略時は自身のエージェント名）、`thread_id`（任意フィルタ）、`after_id`（任意：指定 ID より新しいメッセージのみ待機）、`timeout_seconds`（デフォルト `30`、範囲 `1..300`）、`mark_as_read`（デフォルト `true`）
   - 動作: 条件に合致する未読/新規メッセージが到着するまで軽量ポーリング（例: 0.2 秒間隔、`asyncio.sleep`）でブロッキング待機し、到着次第メッセージを返す。タイムアウト時は `timed_out: true` と空リストを安全に返す

### FR-03: 単一 `pyproject.toml` 統合と既存品質ツール準拠
- 実装は `tools/agent_bridge/` 配下に配置し、依存パッケージ（公式 `mcp` SDK）はルート `pyproject.toml` の `[dependency-groups]`（例: `mcp` または `dev`）へ統合すること（`pyproject.toml` は複数作成しない）
- 既存の `make lint`（`ruff check` / `ruff format` / `mypy --strict`）および `pytest` + `hypothesis`（PBT）に完全準拠すること

### FR-04: Claude Code / Antigravity 設定ファイルとドキュメント整備
- **Claude Code 用**: リポジトリルートに `.mcp.json` を作成し、`agent-bridge` MCP サーバー（`AGENT_BRIDGE_AGENT_NAME=claude`）を自動認識させること
- **Antigravity 用**: `.agents/plugins/agent-bridge/` に `plugin.json` と `mcp_config.json`（`AGENT_BRIDGE_AGENT_NAME=antigravity`）を作成し、ワークスペースプラグインとして自動検出させること
- **Git 除外**: `.gitignore` に `.agent-bridge/` を追加し、ローカルのメッセージ DB やログが Git コミットされないようにすること
- **ドキュメント**: `tools/agent_bridge/README.md` にセットアップ手順・グローバル登録方法（`~/.gemini/config/mcp_config.json` 例含む）・対話利用例・トラブルシュートを記載すること

---

## 非機能要件（Non-Functional Requirements）

### NFR-01: 応答性・同時実行安全性
- `wait_for_message` のポーリング間隔は 200ms 程度とし、CPU 負荷を抑えつつ 1 秒未満で相手メッセージを受信できること
- SQLite の `WAL` + `busy_timeout` + 短いトランザクション境界により、2 エージェント同時実行時の `database is locked` を回避すること

### NFR-02: テスト品質（Property-Based Testing 拡張準拠）
- 既存プロジェクトの PBT 拡張（Full Enforcement）に従い、`tools/agent_bridge/tests/` に通常のユニットテストに加え、`hypothesis` を用いたプロパティベーステストを実装すること：
  - メッセージ送受信のラウンドトリップ不変条件（送信した内容・順序が欠損なく取得できる）
  - 入力バリデーション境界不変条件（不正識別子・サイズ超過・範囲外 `limit`/`timeout` が常に拒否される）
  - 既読管理のべき等性・未読フィルタ不変条件

---

## セキュリティ要件（Security Baseline Extension 準拠）

### NFR-SEC-01: ストレージ・通信保護（SECURITY-01）
- トランスポートはローカルプロセス間の Stdio パイプのみとし、ネットワークポートを開放しないこと
- `.agent-bridge/` ディレクトリは `0o700`、SQLite DB ファイルは `0o600`（所有者のみ読み書き可）で作成し、macOS FileVault によるディスク暗号化を前提とすること

### NFR-SEC-02: 構造化アプリケーションログ（SECURITY-03）
- 標準 `logging` による JSON 形式の構造化ログを **`stderr` のみ** へ出力すること（`stdout` は MCP JSON-RPC 専用のため一切汚染しない）
- ログには `timestamp`, `correlation_id`, `level`, `event`, `message` を含めること
- **メッセージ本文（`body`）や機密情報・トークンは一切ログに出力しないこと**（メタデータ `message_id`, `sender`, `recipient`, `thread_id`, `body_length` のみ記録）

### NFR-SEC-03: 厳格な入力バリデーションとインジェクション対策（SECURITY-05）
- 全 MCP ツールの入力パラメータを Pydantic モデルで厳格検証すること：
  - `sender` / `recipient` / `thread_id`: 正規表現 `^[a-zA-Z0-9._-]{1,64}$`
  - `body`: 1〜32,768 文字（空文字・過大ペイロード拒否）
  - `limit`: `1..100`、`timeout_seconds`: `1..300`、`after_id`: `>= 0`
- SQLite クエリはすべてプレースホルダ（`?`）によるパラメータ化クエリのみを使用し、文字列連結を禁止すること
- DB パス環境変数指定時はパストラバーサル（`..` 等）を検証し、安全な正規化パスに限定すること

### NFR-SEC-04: 最小権限（SECURITY-06）
- ディレクトリ `0o700` / ファイル `0o600` の最小権限パーミッションを適用すること
- 公開ツールはメッセージング 3 ツールのみとし、シェル実行や任意ファイル読み書き機能を一切持たせないこと

### NFR-SEC-05: エージェントスコープ制御（SECURITY-08）
- `read_messages` / `wait_for_message` は指定 `recipient` 宛（またはブロードキャスト `"all"`）のメッセージのみ取得・既読更新し、他エージェント宛メッセージを誤って既読化しないこと

### NFR-SEC-06: ハードニング・誤設定防止（SECURITY-09）
- デフォルト認証情報や不要サンプルエンドポイントを含めないこと
- MCP ツール応答のエラーメッセージにスタックトレースや内部ファイルパスを露出させないこと

### NFR-SEC-07: サプライチェーンセキュリティ（SECURITY-10）
- 公式 PyPI の `mcp` SDK のみを最小依存として追加し、`uv.lock` でバージョン・ハッシュをピン留めすること
- 脆弱性スキャン（`uv run pip-audit`）をビルド・テスト手順に含めること

### NFR-SEC-08: セキュア設計原則・ミスユース対策（SECURITY-11）
- 責務を明確に分離すること（入力検証 `schemas.py` / 永続化 `storage.py` / ログ `logging_config.py` / MCP ハンドラ `server.py`）
- 想定ミスユース対策：
  - 巨大メッセージ連続送信によるディスク圧迫 → `body` 上限 32KB + `limit` 上限 100
  - SQL インジェクション試行 → Pydantic 検証 + パラメータ化クエリの多層防御
  - DB ファイルの誤コミット → `.gitignore` へ `.agent-bridge/` 追加

### NFR-SEC-09: 認証情報管理（SECURITY-12）
- ソースコード・`.mcp.json`・`mcp_config.json` にシークレットやトークンを一切ハードコードしないこと

### NFR-SEC-10: データ整合性（SECURITY-13）
- 安全な JSON / SQLite 型のみを使用し、`pickle` 等の危険なデシリアライズを禁止すること
- メッセージは追記型（`id`, `sender`, `recipient`, `thread_id`, `created_at`, `read_at`）とし、送信済み本文の改ざんを行わないこと

### NFR-SEC-11: 例外処理と Fail-Safe デフォルト（SECURITY-15）
- 全 SQLite 操作を `try / except / finally` で保護し、例外時はロールバックおよびコネクション確実クローズを行うこと
- 全 MCP ツールハンドラにトップレベル例外境界を設け、不正入力・DB 障害時は Fail-Closed（安全エラー応答返却 + 構造化ログ記録）すること

---

## アーキテクチャ概要

### Mermaid 図

```mermaid
flowchart LR
    Claude["Claude Code<br/>(.mcp.json / sender=claude)"]
    Agy["Antigravity<br/>(.agents/plugins/agent-bridge/<br/>sender=antigravity)"]
    McpC["agent-bridge Process 1<br/>(Python FastMCP / Stdio)"]
    McpA["agent-bridge Process 2<br/>(Python FastMCP / Stdio)"]
    DB[("Shared SQLite DB<br/>(.agent-bridge/messages.db<br/>WAL mode / chmod 600)")]

    Claude <-->|Stdio JSON-RPC| McpC
    Agy <-->|Stdio JSON-RPC| McpA
    McpC <-->|Parameterized SQL| DB
    McpA <-->|Parameterized SQL| DB
```

### テキスト代替表現

```text
Claude Code (.mcp.json, AGENT_BRIDGE_AGENT_NAME=claude)
  <-- Stdio JSON-RPC --> agent-bridge Process 1 (Python FastMCP)
                             <-- Parameterized SQL --> .agent-bridge/messages.db (SQLite WAL, 0600)
Antigravity (.agents/plugins/agent-bridge/, AGENT_BRIDGE_AGENT_NAME=antigravity)
  <-- Stdio JSON-RPC --> agent-bridge Process 2 (Python FastMCP)
                             <-- Parameterized SQL --> .agent-bridge/messages.db (SQLite WAL, 0600)
```

---

## 成功基準

- [ ] `tools/agent_bridge/` に Python（FastMCP + SQLite WAL）の共有ローカル MCP サーバーが実装されていること
- [ ] `send_message` / `read_messages` / `wait_for_message` の 3 ツールが動作し、2 プロセス間でメッセージ往復できること
- [ ] `.mcp.json`（Claude Code 用）および `.agents/plugins/agent-bridge/`（Antigravity 用）が整備されていること
- [ ] ユニットテストおよび `hypothesis` プロパティベーステストが整備され、`make lint`（`ruff` / `mypy`）に準拠していること
- [ ] 適用可能なすべての Security Baseline ルール（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15）を満たしていること
