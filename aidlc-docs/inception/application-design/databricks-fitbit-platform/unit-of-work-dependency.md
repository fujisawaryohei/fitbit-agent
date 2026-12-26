# Unit of Work Dependencies — Databricks Fitbit データ基盤構築

## ユニット依存マトリクス

| Unit | Depends On | 境界データ契約 | マージ順 |
|---|---|---|---|
| **Unit 1: Ingestion & Secrets** | なし（Fitbit API / Secrets はモック検証可） | 出力: 契約 A（UC Volume 追記エンベロープ JSON） | 1 番目（PR #1 → PR #2） |
| **Unit 2: LDP Bronze → Silver** | Unit 1（契約 A: Volume JSON 構造） | 入力: 契約 A / 出力: 契約 B（Silver 12 テーブル） | 2 番目（PR #3 → PR #4） |
| **Unit 3: dbt Gold Star Schema** | Unit 2（契約 B: Silver 12 テーブルスキーマ） | 入力: 契約 B / 出力: 契約 C（Gold 4 Dim + 4 Fact） | 3 番目（PR #5 → PR #6） |
| **Unit 4: Workflow & Semantic/Ontology** | Unit 1, Unit 2, Unit 3（全タスク・Gold カラム名） | 入力: 契約 C + Task 定義 / 出力: DAG・Metric Views・Ontology | 4 番目（PR #7 → PR #8） |

## ユニット内 PR 依存関係

```text
PR #1 (US-DBX-01: OAuth & Logging)
  └──▶ PR #2 (US-DBX-02: 9-Domain Collector & Volume Writer)
         └──▶ PR #3 (US-DBX-03: LDP Bronze + Catalog DDL)
                └──▶ PR #4 (US-DBX-04: LDP Silver 12 Tables + Expectations)
                       └──▶ PR #5 (US-DBX-05: dbt Init + 4 Dimensions)
                              └──▶ PR #6 (US-DBX-06: dbt 4 Facts + Relationships Tests)
                                     └──▶ PR #7 (US-DBX-07: Single Workflow DAG + Grants)
                                            └──▶ PR #8 (US-DBX-08: Metric Views + Unity Ontology + Genie)
```

## 各ユニット完了時の検証ゲート
- **Unit 1 完了時**: `uv run pytest databricks/tests/ -q`, `make lint`, `uv run pip-audit`
- **Unit 2 完了時**: `uv run pytest databricks/tests/ -q`, `make lint`, `databricks bundle validate`
- **Unit 3 完了時**: `dbt parse`（ローカル構文/参照整合性検証）, `make lint`, `uv run pip-audit`
- **Unit 4 完了時**: `databricks bundle validate`（全リソース統合）, `databricks bundle deploy`（`dev` 環境）, 全ユニット統合 Build and Test
