# Execution Plan — Databricks VS Code 開発環境構築

## Detailed Analysis Summary

### Transformation Scope (Brownfield)
- **Transformation Type**: Single Component / Developer Tooling Addition（単一ルート `pyproject.toml` 統合 + VS Code / DABs 設定追加）
- **前提条件**: 別セッション（Claude）による `oxlint` / `mypy` / `ruff` 導入作業の完了後に Code Generation を開始する
- **Primary Changes**:
  - ルート `.gitignore` の更新（共有 `.vscode/` 設定の許可、`.databricks/`・`.databrickscfg` 等の除外）
  - ルート `pyproject.toml` への Databricks 依存グループ（`databricks-connect` 等）および必要最小限の `mypy` 調整の追記（`pyproject.toml` は複数作成しない）
  - ルート `databricks.yml`（DABs / Serverless / `dev` デフォルト）および `databricks/README.md` の作成
  - ルート `.vscode/extensions.json` / `.vscode/settings.json` の作成（Databricks / Python / Mypy / Ruff / Jupyter / oxlint 統一設定）
- **Related Components**: 既存 `fitbit-agent`（FastAPI / LangGraph / Next.js）と単一 `pyproject.toml`・単一 `.venv`（Python 3.12 推奨）で共存

---

## Package Change Sequence (Brownfield)
0. **【開始前ゲート】** 別セッション（Claude）の `oxlint` / `mypy` / `ruff` 導入完了を確認し、最新のルート `pyproject.toml`・`.gitignore` を再読込
1. **`.gitignore`** — 共有 `.vscode/` 設定を許可しつつ、`.databricks/`・`.databrickscfg`・認証キャッシュを除外
2. **ルート `pyproject.toml`** — `databricks` 依存グループ追加・既存 `ruff` / `mypy` 設定との整合
3. **`databricks.yml` & `databricks/README.md`** — DABs（Serverless / `dev` デフォルト）およびセットアップ手順書を作成
4. **`.vscode/extensions.json` & `.vscode/settings.json`** — Databricks + プロジェクト標準（`ruff` / `mypy` / `oxlint`）の統一 VS Code 設定を作成

### Change Impact Assessment
- **User-facing changes**: No（開発者向けのローカル VS Code 環境整備のみ）
- **Structural changes**: Minor（`databricks/` サブディレクトリと Multi-Root Workspace 設定を追加）
- **Data model changes**: No（今回はテーブル・スキーマ定義なし）
- **API changes**: No（既存 FastAPI / Frontend API への変更なし）
- **NFR impact**: Yes — Security Baseline 拡張ルール（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）を必須制約として適用

### Component Relationships (Brownfield)
- **Primary Component**: `databricks/`（新規・Configuration-only / Critical）
- **Workspace Config**: `.vscode/`, `fitbit-agent.code-workspace`, `.gitignore`（Configuration-only / Critical）
- **Existing Components**: `agent/`, `backend/`, `frontend/`, ルート `pyproject.toml`（変更なし・環境分離維持）

### Module Update Strategy
- **Update Approach**: Sequential（`.gitignore` → `databricks/` 設定 → ルート `.vscode/`・Workspace 設定 → セットアップドキュメント）
- **Critical Path**: `.gitignore` 更新（誤コミット防止の先行適用） → `databricks/pyproject.toml` & `databricks/databricks.yml` → VS Code 設定
- **Coordination Points**: Python バージョン分離（ルート Python 3.13 vs `databricks/` Python 3.12）、Multi-Root Workspace によるインタープリタ・DABs 自動認識
- **Testing Checkpoints**: `uv sync`（`databricks/`）、`databricks auth describe`、`databricks bundle validate`、Databricks Connect Serverless 疎通確認、依存脆弱性チェック、既存 `fitbit-agent` テスト回帰確認

### Risk Assessment
- **Risk Level**: Low（既存アプリケーションコードに影響しない独立構成、Git で容易にロールバック可能）
- **Rollback Complexity**: Easy（追加ファイル削除と `.gitignore` 復元のみ）
- **Testing Complexity**: Simple（CLI 検証・VS Code 認識確認・疎通確認が中心）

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
- [-] User Stories (SKIP - 開発環境整備のため)
- [x] Workflow Planning (COMPLETED)
- [-] Application Design (SKIP - アプリ層コンポーネント設計不要)
- [-] Units Generation (SKIP - 単一シンプルユニットのため分割不要)

Phase 2: CONSTRUCTION
- [-] Functional Design (SKIP - ビジネスロジック・データモデルなし)
- [-] NFR Requirements (SKIP - 要件定義で技術スタック・Security Baseline 確定済み)
- [-] NFR Design (SKIP - NFR Requirements スキップのため)
- [-] Infrastructure Design (SKIP - クラウドインフラ新規構築なし)
- [ ] Code Generation (EXECUTE - Part 1 計画 + Part 2 ファイル生成)
- [ ] Build and Test (EXECUTE - セットアップ・検証・セキュリティチェック手順書作成)

Phase 3: OPERATIONS
- [-] Operations (PLACEHOLDER)
```

---

## Phases to Execute

### 🔵 INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED)
  - **Rationale**: 既存 `fitbit-agent` の要件・設計ドキュメントが `aidlc-docs/` に存在し、本作業は独立サブプロジェクト・IDE 設定の追加であるため不要
- [x] Requirements Analysis (COMPLETED)
- [x] User Stories (SKIPPED)
  - **Rationale**: 開発ツール・IDE 環境整備であり、エンドユーザー向け機能や複数ペルソナは含まれない
- [x] Workflow Planning (COMPLETED)
- [ ] Application Design - SKIP
  - **Rationale**: 新規サービス・ビジネスロジック・クラス設計を伴わず、設定ファイルとドキュメントの構成のみであるため
- [ ] Units Generation - SKIP
  - **Rationale**: 単一の簡潔な環境構築タスクであり、複数ユニットへの分割によるオーバーヘッドが不要であるため

### 🟢 CONSTRUCTION PHASE
- [ ] Functional Design - SKIP
  - **Rationale**: 最小構成の環境設定であり、新規データモデルや複雑なビジネスルールは含まれないため
- [ ] NFR Requirements - SKIP
  - **Rationale**: Python 3.12 / `uv` / Serverless Compute / OAuth U2M / Security Baseline（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）が Requirements Analysis で確定済みであるため
- [ ] NFR Design - SKIP
  - **Rationale**: NFR Requirements をスキップするため
- [ ] Infrastructure Design - SKIP
  - **Rationale**: 既存の Databricks ワークスペース（Serverless Compute）を利用し、新規クラウドインフラ（VPC / IaC 等）の構築は行わないため
- [ ] Code Generation - EXECUTE (ALWAYS)
  - **Rationale**: Part 1（詳細生成計画の承認）→ Part 2（`.gitignore`, `databricks/`, `.vscode/`, `fitbit-agent.code-workspace`, `databricks/README.md` の生成）を実施
- [ ] Build and Test - EXECUTE (ALWAYS)
  - **Rationale**: 環境構築・認証確認・DABs 検証・Databricks Connect 疎通確認・依存脆弱性チェック・既存環境回帰確認の手順書を作成

### 🟡 OPERATIONS PHASE
- [ ] Operations - PLACEHOLDER
  - **Rationale**: 将来のデプロイ・運用監視ワークフロー用プレースホルダ

---

## Package Change Sequence (Brownfield)
1. **`.gitignore`** — 共有 `.vscode/` 設定を許可しつつ、`.databricks/`・`.databrickscfg`・`databricks/.venv/`・`.env` を除外（誤コミット防止のため最初に適用）
2. **`databricks/` サブプロジェクト** — `.python-version`, `pyproject.toml`, `databricks.yml`, `.vscode/settings.json`, `README.md` を作成
3. **ルート VS Code / Workspace 設定** — `.vscode/extensions.json`, `.vscode/settings.json`, `fitbit-agent.code-workspace` を作成

---

## Estimated Timeline
- **Remaining Stages to Execute**: 2 stages（Code Generation、Build and Test）
- **Estimated Duration**: 短時間（10〜20 分程度）

---

## Success Criteria
- **Primary Goal**: VS Code から DABs・Databricks 拡張機能・Databricks Connect（Serverless）を OAuth U2M で安全に利用できる最小開発環境が整うこと
- **Key Deliverables**:
  - `.gitignore`（更新）
  - `fitbit-agent.code-workspace`
  - `.vscode/extensions.json`, `.vscode/settings.json`
  - `databricks/.python-version`, `databricks/pyproject.toml`, `databricks/databricks.yml`, `databricks/.vscode/settings.json`, `databricks/README.md`
  - `aidlc-docs/construction/build-and-test/` 検証手順書一式
- **Quality & Security Gates**:
  - 適用可能な全 Security Baseline ルール（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）への準拠確認
  - 既存 `fitbit-agent` 環境（Python 3.13 / FastAPI / Next.js）への非影響確認
