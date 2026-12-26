# Execution Plan — Claude Code ↔ Antigravity 共有ローカル MCP サーバー（Agent Bridge）

## Detailed Analysis Summary

### Transformation Scope (Brownfield)
- **Transformation Type**: Single Component / Developer Tooling Addition（ローカル Stdio MCP サーバー + SQLite WAL 共有ストア + 両エージェント向け設定追加）
- **Primary Changes**:
  - `.gitignore` 更新（`.agent-bridge/` ローカル DB・ログ除外）
  - `pyproject.toml` 更新（公式 `mcp` Python SDK 依存追加・`mypy` 整合）
  - `tools/agent_bridge/` 新規実装（`schemas.py`, `storage.py`, `logging_config.py`, `server.py`, `__main__.py`, `README.md`）
  - `tools/agent_bridge/tests/` 新規テスト（ユニットテスト + `hypothesis` PBT テスト + 2 プロセス同時実行/待機テスト）
  - `.mcp.json`（Claude Code 用）および `.agents/plugins/agent-bridge/{plugin.json,mcp_config.json}`（Antigravity ワークスペースプラグイン用）作成
- **Related Components**: 既存の `agent/`, `backend/`, `frontend/`, `databricks.yml` への変更なし（単一 `pyproject.toml` の依存追加のみ）

### Change Impact Assessment
- **User-facing changes**: No（開発者・エージェント間連携用のローカルツールのみ）
- **Structural changes**: Minor（`tools/agent_bridge/`・`.mcp.json`・`.agents/plugins/agent-bridge/` を追加）
- **Data model changes**: Local-only（ローカル `.agent-bridge/messages.db` の単一 `messages` テーブルのみ。既存 PostgreSQL/Alembic への影響なし）
- **API changes**: Local MCP Tool Contract のみ（`send_message`, `read_messages`, `wait_for_message`）
- **NFR impact**: Yes — Security Baseline（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15）および Property-Based Testing（Hypothesis）を必須制約として適用

### Component Relationships (Brownfield)
- **Primary Component**: `tools/agent_bridge/`（新規・Major / Critical）
- **Agent Configs**: `.mcp.json`, `.agents/plugins/agent-bridge/`（新規・Configuration-only / Critical）
- **Shared Root Config**: `pyproject.toml`, `.gitignore`（既存・Minor / Important）
- **Existing App Components**: `agent/`, `backend/`, `frontend/`, `databricks/`（変更なし）

### Module Update Strategy
- **Update Approach**: Sequential（`.gitignore` → `pyproject.toml` → `tools/agent_bridge/` 実装 → テスト → MCP 設定ファイル・README）
- **Critical Path**: `schemas.py` & `logging_config.py` → `storage.py`（SQLite WAL + パラメータ化 SQL + `0o700`/`0o600`） → `server.py`（FastMCP 3 ツール + 例外境界） → テスト & 設定ファイル
- **Testing Checkpoints**: `uv sync --group mcp`、`uv run pytest tools/agent_bridge/tests/`、`make lint`（`ruff` / `mypy --strict` / `oxlint`）、`uv run pip-audit`、Claude Code ↔ Antigravity 実接続疎通

### Risk Assessment
- **Risk Level**: Low（既存アプリから独立したローカル Stdio ツール、ロールバック容易）
- **Rollback Complexity**: Easy（追加ディレクトリ・設定削除と `pyproject.toml`/`.gitignore` 差分復元）
- **Testing Complexity**: Moderate（SQLite WAL 同時読み書き・非同期 `wait_for_message` タイムアウト・Hypothesis PBT・Security バリデーションテスト）

---

## Workflow Visualization

### Mermaid Diagram

```mermaid
flowchart TD
    Start(["User Request"])

    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RE["Reverse Engineering<br/><b>SKIP</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>SKIP</b>"]
        WP["Workflow Planning<br/><b>COMPLETED</b>"]
        AD["Application Design<br/><b>SKIP</b>"]
        UG["Units Generation<br/><b>SKIP</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>SKIP</b>"]
        NFRA["NFR Requirements<br/><b>SKIP</b>"]
        NFRD["NFR Design<br/><b>SKIP</b>"]
        ID["Infrastructure Design<br/><b>SKIP</b>"]
        CG["Code Generation<br/>(Planning + Generation)<br/><b>EXECUTE</b>"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end

    subgraph OPERATIONS["OPERATIONS PHASE"]
        OPS["Operations<br/><b>PLACEHOLDER</b>"]
    end

    Start --> WD
    WD --> RA
    RA --> WP
    WP --> CG
    CG --> BT
    BT --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style AD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style UG fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style FD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRA fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style ID fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style OPS fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style INCEPTION fill:#BBDEFB,stroke:#1565C0,stroke-width:3px,color:#000
    style CONSTRUCTION fill:#C8E6C9,stroke:#2E7D32,stroke-width:3px,color:#000
    style OPERATIONS fill:#FFF59D,stroke:#F57F17,stroke-width:3px,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000

    linkStyle default stroke:#333,stroke-width:2px
```

### Text Alternative

```text
Phase 1: INCEPTION
- [x] Workspace Detection (COMPLETED)
- [-] Reverse Engineering (SKIP - 既存 AI-DLC ドキュメントあり)
- [x] Requirements Analysis (COMPLETED)
- [-] User Stories (SKIP - 開発者向け内部ツールのため)
- [x] Workflow Planning (COMPLETED)
- [-] Application Design (SKIP - 単一モジュールの責務・3 ツール仕様が要件定義で確定済み)
- [-] Units Generation (SKIP - 単一シンプルユニットのため分割不要)

Phase 2: CONSTRUCTION
- [-] Functional Design (SKIP - 単一テーブル + 3 ツールの明確な仕様のため)
- [-] NFR Requirements (SKIP - 要件定義で技術スタック・PBT・Security Baseline 確定済み)
- [-] NFR Design (SKIP - NFR Requirements スキップのため)
- [-] Infrastructure Design (SKIP - Stdio ローカル実行のためクラウドインフラ不要)
- [ ] Code Generation (EXECUTE - Part 1 計画 + Part 2 実装・テスト・設定生成)
- [ ] Build and Test (EXECUTE - ビルド・テスト・PBT・セキュリティ検証・実接続手順書作成)

Phase 3: OPERATIONS
- [-] Operations (PLACEHOLDER)
```

---

## Phases to Execute

### 🔵 INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED)
- [x] Requirements Analysis (COMPLETED)
- [x] User Stories (SKIPPED)
- [x] Workflow Planning (COMPLETED)
- [ ] Application Design - SKIP
  - **Rationale**: `tools/agent_bridge/` の 4 モジュール（`schemas.py`, `storage.py`, `logging_config.py`, `server.py`）と 3 ツール契約が要件定義で十分明確であり、独立した高レベル設計ステージは不要
- [ ] Units Generation - SKIP
  - **Rationale**: 単一ユニット（`agent-bridge-mcp`）であり分割不要

### 🟢 CONSTRUCTION PHASE
- [ ] Functional Design - SKIP
  - **Rationale**: 単一 SQLite テーブル + 3 ツールの明確なロジックであり、PBT プロパティも要件定義 NFR-02 で定義済み
- [ ] NFR Requirements - SKIP
  - **Rationale**: Python FastMCP / SQLite WAL / Hypothesis PBT / Security Baseline（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15）が要件定義で確定済み
- [ ] NFR Design - SKIP
  - **Rationale**: NFR Requirements スキップのため
- [ ] Infrastructure Design - SKIP
  - **Rationale**: ローカル Stdio プロセス + ローカル SQLite ファイルのためクラウドインフラ不要
- [ ] Code Generation - EXECUTE (ALWAYS)
  - **Rationale**: Part 1（詳細実装計画の承認）→ Part 2（`tools/agent_bridge/` 実装 + ユニット/PBT テスト + `.mcp.json` + `.agents/plugins/agent-bridge/` + `pyproject.toml`/`.gitignore` 更新 + `README.md` 生成）を実施
- [ ] Build and Test - EXECUTE (ALWAYS)
  - **Rationale**: `uv sync`・`pytest`（ユニット + PBT）・`make lint`・`pip-audit`・Claude Code ↔ Antigravity 実接続検証手順書を整備

### 🟡 OPERATIONS PHASE
- [ ] Operations - PLACEHOLDER

---

## Package Change Sequence (Brownfield)
1. **`.gitignore`** — `.agent-bridge/` を除外追加（ローカル DB・ログ誤コミット防止）
2. **`pyproject.toml`** — 公式 `mcp` SDK 依存追加および `mypy` 整合確認
3. **`tools/agent_bridge/`** — `schemas.py` → `logging_config.py` → `storage.py` → `server.py` → `__main__.py` → `README.md`
4. **`tools/agent_bridge/tests/`** — ユニットテスト + `hypothesis` PBT テスト + 同時アクセス/待機テスト
5. **エージェント設定ファイル** — `.mcp.json`（Claude Code 用）および `.agents/plugins/agent-bridge/{plugin.json,mcp_config.json}`（Antigravity 用）

---

## Estimated Timeline
- **Remaining Stages to Execute**: 2 stages（Code Generation、Build and Test）
- **Estimated Duration**: 15〜25 分程度

---

## Success Criteria
- **Primary Goal**: Claude Code と Antigravity が常駐サーバー手動起動なしで、共有ローカル SQLite（WAL）経由でインタラクティブにメッセージ送受信・返信待機できること
- **Key Deliverables**:
  - `tools/agent_bridge/` 実装一式 + `README.md`
  - `tools/agent_bridge/tests/`（ユニット + Hypothesis PBT テスト）
  - `.mcp.json` + `.agents/plugins/agent-bridge/{plugin.json,mcp_config.json}`
  - `.gitignore` / `pyproject.toml` 更新
  - `aidlc-docs/construction/build-and-test/` 検証手順書（Agent Bridge 版）
- **Quality & Security Gates**:
  - `make lint`（`ruff` / `mypy --strict` / `oxlint`）通過・`pytest` 全通過
  - Security Baseline 全適用ルール（SECURITY-01, 03, 05, 06, 08, 09, 10, 11, 12, 13, 15）準拠
