# Unit of Work — Story & GitHub Issue Traceability Map

起票済み全 8 件の User Story / GitHub Issue（ラベル `databricks`）を 4 ユニット・8 PR へ漏れなくマッピングする。

| Story ID | ラベル | 割当 Unit | PR 順番 | 推奨ブランチ名 | 主な要件 (FR/NFR/SEC) |
|---|---|---|---|---|---|
| **US-DBX-01** | `databricks`, `layer:ingestion` | Unit 1: Ingestion & Secrets | PR #1 | `feat/dbx-01-fitbit-oauth` | FR-02, SECURITY-01/03/12/15 |
| **US-DBX-02** | `databricks`, `layer:ingestion` | Unit 1: Ingestion & Secrets | PR #2 | `feat/dbx-02-fitbit-collector` | FR-01, FR-03, NFR-01(PBT), SECURITY-05/11/15 |
| **US-DBX-03** | `databricks`, `layer:ldp` | Unit 2: LDP Bronze → Silver | PR #3 | `feat/dbx-03-ldp-bronze` | FR-04, SECURITY-06/13 |
| **US-DBX-04** | `databricks`, `layer:ldp` | Unit 2: LDP Bronze → Silver | PR #4 | `feat/dbx-04-ldp-silver` | FR-04, NFR-01(PBT) |
| **US-DBX-05** | `databricks`, `layer:dbt` | Unit 3: dbt Gold Star Schema | PR #5 | `feat/dbx-05-dbt-dimensions` | FR-05, NFR-01, SECURITY-09/12 |
| **US-DBX-06** | `databricks`, `layer:dbt` | Unit 3: dbt Gold Star Schema | PR #6 | `feat/dbx-06-dbt-facts` | FR-05, NFR-01 |
| **US-DBX-07** | `databricks`, `layer:workflow` | Unit 4: Workflow & Semantic | PR #7 | `feat/dbx-07-lakeflow-workflow` | FR-07, NFR-02, SECURITY-06/15 |
| **US-DBX-08** | `databricks`, `layer:semantic-ontology` | Unit 4: Workflow & Semantic | PR #8 | `feat/dbx-08-metric-views-ontology` | FR-06, SECURITY-09/12 |

- **Story カバレッジ**: 8 / 8（100% 割当済み・未割当なし）
- **PR 粒度**: 1 チケット = 1 PR（計 8 PR）
