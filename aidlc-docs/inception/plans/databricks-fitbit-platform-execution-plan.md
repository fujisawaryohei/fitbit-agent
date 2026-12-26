# Execution Plan — Databricks Fitbit データ基盤構築

## Detailed Analysis Summary

### Transformation Scope (Brownfield)
- **Transformation Type**: Multi-Component Data Platform Addition（既存 `fitbit-agent` リポジトリへの Databricks Lakehouse データ基盤追加）
- **Primary Changes**:
  - `databricks/src/ingestion/` — Fitbit API 9 ドメイン収集 + Databricks Secrets OAuth2 自動ローテーション + レート制御・バックフィル + UC Volume 書込（+ ユニット/PBT テスト）
  - `databricks/src/pipelines/` — Lakeflow Declarative Pipelines（LDP: `fitbit.bronze` Auto Loader → `fitbit.silver` 9 ドメイン正規化・`explode` 展開・Expectations）
  - `databricks/dbt/` — `dbt-databricks` プロジェクト（`fitbit.silver` → `fitbit.gold` スタースキーマ: Dimension 4 + Fact 4 + `dbt seed` + `dbt test` + `COMMENT`/PK/FK）
  - `databricks/resources/` & ルート `databricks.yml` — DABs 単一 Lakeflow Workflow DAG（Ingest → LDP → dbt）および LDP パイプライン定義
  - `databricks/semantic/` & `databricks/ontology/` — Unity Catalog Metric Views（`mv_daily_health_kpis`）・Unity Ontology（Domain / Pages / Ontology Manager）・Genie Space 構築ガイド
  - ルート `pyproject.toml` — `dbt-databricks` 等の必要依存を最小追加（単一 `pyproject.toml` 維持）
- **Related Components**: 既存 `agent/`・`backend/`・`frontend/`・`tools/agent_bridge/` は今回変更せず非影響を維持（既存 5 Tools の Databricks/Genie 接続切替は次イテレーション）

### Change Impact Assessment
- **User-facing changes**: Indirect（Genie Space 経由でのデータ集計が可能になる。チャット UI / 既存 5 Tools の変更は次フェーズ）
- **Structural changes**: Major（`databricks/` 配下に Ingestion / LDP / dbt / Semantic / Ontology / Resources の本格構成を追加）
- **Data model changes**: Major（Unity Catalog `fitbit` 配下に `bronze` / `silver` / `gold` の 3 スキーマ、Star Schema Dimension 4 + Fact 4 + Metric Views を新規構築）
- **API changes**: No（既存 FastAPI / Frontend API 変更なし。Fitbit Web API 呼び出しを 9 ドメインへ拡張した独立 Ingestion モジュールを構築）
- **NFR impact**: Yes — Security Baseline（SECURITY-01, 03, 05, 06, 09, 10, 11, 12, 13, 15）および Property-Based Testing（Hypothesis）を必須適用

### Component Relationships (Brownfield)
- **Primary Components**:
  - `databricks/src/ingestion/`（Major / Critical — データ供給元）
  - `databricks/src/pipelines/`（Major / Critical — LDP Bronze→Silver）
  - `databricks/dbt/`（Major / Critical — dbt Silver→Gold Star Schema）
  - `databricks/semantic/` & `databricks/ontology/` & `databricks/resources/`（Major / Important — Metric Views / Ontology / Workflow DAG）
- **Shared Root Config**: `databricks.yml`, `pyproject.toml`（Minor / Important）
- **Existing App Components**: `agent/`, `backend/`, `frontend/`, `tools/agent_bridge/`（変更なし）

### Module Update Strategy
- **Update Approach**: Sequential（依存関係の上流から下流へユニット単位で構築・検証）
- **Critical Path**: Unit 1（Ingestion & Secrets） → Unit 2（LDP Bronze→Silver） → Unit 3（dbt Silver→Gold Star Schema） → Unit 4（Workflow DAG + Metric Views + Unity Ontology / Genie）
- **Coordination Points**:
  - UC Volume パス規約（`/Volumes/fitbit/bronze/raw_landing/{domain}/dt=YYYY-MM-DD/`）
  - Bronze → Silver スキーマ契約（9 ドメイン + 縦持ち展開テーブル）
  - Silver → Gold FK/PK 契約（`date_key`, `goal_sk`, `zone_key`, `stage_key`）
- **Testing Checkpoints**: 各ユニット完了時に `pytest`（Hypothesis PBT 含む）・`make lint`・`dbt parse`/`dbt test`・`databricks bundle validate`・`uv run pip-audit` で検証

### Risk Assessment
- **Risk Level**: Medium（Fitbit OAuth2 リフレッシュトークンローテーション競合・150 req/h レート制限・LDP/dbt/Metric Views 連携仕様）
- **Rollback Complexity**: Easy（新規 `databricks/` 配下モジュール中心・`fitbit` カタログ分離により既存アプリへ影響なし）
- **Testing Complexity**: Moderate（モック HTTP/Secrets を使ったローカル単体・PBT テスト + Databricks Serverless 上での統合テスト）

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
        AD["Application Design<br/><b>EXECUTE</b>"]
        UG["Units Generation<br/><b>EXECUTE</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE (Per-Unit)"]
        FD["Functional Design<br/><b>EXECUTE</b>"]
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
    WP --> AD
    AD --> UG
    UG --> FD
    FD --> CG
    CG -.->|Next Unit| FD
    CG --> BT
    BT --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style AD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style UG fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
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
- [-] Reverse Engineering (SKIP - 既存コード・AI-DLC ドキュメント確認済み)
- [x] Requirements Analysis (COMPLETED - 要件定義書・構成図・ER 図確定)
- [-] User Stories (SKIP - 単一ペルソナ既存定義済み・バックエンドデータ基盤構築のため)
- [x] Workflow Planning (COMPLETED)
- [ ] Application Design (EXECUTE - コンポーネント責務・層間データ契約・モジュール I/F 定義)
- [ ] Units Generation (EXECUTE - 上流〜下流の 4 ユニット分解と依存関係整理)

Phase 2: CONSTRUCTION (Per-Unit Loop)
- [ ] Functional Design (EXECUTE - ユニット別の詳細ビジネスルール・Expectations・変換仕様・PBT プロパティ定義)
- [-] NFR Requirements (SKIP - 技術スタック・PBT・Security Baseline が要件定義で確定済み)
- [-] NFR Design (SKIP - NFR Requirements スキップのため)
- [-] Infrastructure Design (SKIP - 既存 Databricks Serverless + DABs 定義で完結するため)
- [ ] Code Generation (EXECUTE - ユニットごとに Part 1 計画 + Part 2 実装・テスト生成)
- [ ] Build and Test (EXECUTE - 全ユニット統合ビルド・pytest/PBT・dbt test・DABs 検証・セキュリティテスト手順)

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
- [ ] Application Design - **EXECUTE**
  - **Rationale**: Ingestion（9 ドメイン API・OAuth ローテーション）・LDP（Bronze→Silver）・dbt（Silver→Gold スタースキーマ）・Semantic/Ontology・Workflow DAG 間のコンポーネント境界とデータ契約を明確に設計する必要があるため
- [ ] Units Generation - **EXECUTE**
  - **Rationale**: 複数技術レイヤーにまたがるデータ基盤を 4 つの段階的ユニット（Unit 1: Ingestion & Secrets / Unit 2: LDP Bronze→Silver / Unit 3: dbt Silver→Gold Star Schema / Unit 4: Workflow DAG + Metric Views + Unity Ontology & Genie）へ分解して安全に構築・検証するため

### 🟢 CONSTRUCTION PHASE
- [ ] Functional Design - **EXECUTE**（per-unit）
  - **Rationale**: レート制御・期間分割ロジック・OAuth ローテーション（Unit 1）、LDP Expectations・`explode` 展開・重複排除ルール（Unit 2）、SCD Type 2・派生指標・Star Schema 変換ルール（Unit 3）、Metric View 集計式・Ontology Pages ルール（Unit 4）と PBT プロパティを詳細定義するため
- [ ] NFR Requirements - **SKIP**
  - **Rationale**: Python 3.12 / Serverless / LDP / dbt / Hypothesis PBT / Security Baseline（SECURITY-01..15）が Requirements Analysis で確定済みのため
- [ ] NFR Design - **SKIP**
  - **Rationale**: NFR Requirements をスキップするため
- [ ] Infrastructure Design - **SKIP**
  - **Rationale**: 新規クラウドネットワークや IaC 構築はなく、既存 Databricks ワークスペースの Serverless Compute + DABs YAML で完結するため
- [ ] Code Generation - **EXECUTE (ALWAYS, per-unit)**
  - **Rationale**: 各ユニットの実装・ユニット/PBT テスト・dbt モデル・DABs 定義を段階的に生成するため
- [ ] Build and Test - **EXECUTE (ALWAYS)**
  - **Rationale**: 全ユニット統合後の `uv sync`・`pytest`（PBT）・`make lint`・`dbt build`/`dbt test`・`databricks bundle validate`/`deploy`・`uv run pip-audit` 検証手順を整備するため

### 🟡 OPERATIONS PHASE
- [ ] Operations - PLACEHOLDER

---

## Package / Unit Change Sequence (Brownfield)
1. **Unit 1: Fitbit Ingestion & Secrets Rotation**（`databricks/src/ingestion/` + `pyproject.toml` 更新 + ユニット/PBT テスト）
2. **Unit 2: LDP Bronze → Silver Pipeline**（`databricks/src/pipelines/` + `databricks/resources/fitbit_pipeline.yml` + テスト）
3. **Unit 3: dbt Silver → Gold Star Schema**（`databricks/dbt/` — seeds, models, schema/PK/FK/COMMENT, `dbt test`）
4. **Unit 4: Workflow DAG, Metric Views & Unity Ontology / Genie**（`databricks.yml` 更新, `databricks/resources/fitbit_workflow.yml`, `databricks/semantic/`, `databricks/ontology/`）

---

## Estimated Timeline
- **Remaining Stages to Execute**: Application Design → Units Generation → Per-Unit（Functional Design + Code Generation × 4 Units）→ Build and Test
- **Estimated Approach**: 各ユニットごとに設計承認→実装・テスト確認を回しながら着実に進める

---

## Success Criteria
- **Primary Goal**: Fitbit API 9 ドメインを自動収集し、`fitbit.bronze` → `fitbit.silver`（LDP）→ `fitbit.gold`（dbt スタースキーマ）→ Metric Views & Unity Ontology → Genie まで一気通貫で構築・テスト可能にすること
- **Quality & Security Gates**:
  - 全適用 Security Baseline ルール（SECURITY-01, 03, 05, 06, 09, 10, 11, 12, 13, 15）準拠
  - Hypothesis PBT テスト・`dbt test`・`make lint`・`databricks bundle validate` 通過
  - 既存 `fitbit-agent`（`agent/`・`backend/`・`frontend/`）への非影響確認
