# Application Design — Component Dependencies & Data Contracts

## 1. コンポーネント依存マトリクス

| Component | Depends On | Communication / Contract |
|---|---|---|
| **C1: Ingestion (`databricks/src/ingestion/`)** | Fitbit Web API, Databricks Secrets (`fitbit-oauth`), UC Volume (`raw_landing`) | HTTPS REST (TLS 1.2+), Secrets SDK, JSON File Write |
| **C2: LDP Bronze (`bronze_tables.py`)** | UC Volume (`raw_landing`) | Auto Loader (`cloud_files` JSON) |
| **C3: LDP Silver (`silver_tables.py`, `transforms.py`)** | C2 (`fitbit.bronze.raw_*`) | LDP Internal Table Read + Expectations |
| **C4: dbt Gold (`databricks/dbt/`)** | C3 (`fitbit.silver.*`), Git Seeds (`seeds/*.csv`) | SQL `source()` / `ref()` + `dbt test` |
| **C5: Lakeflow Workflow (`databricks/resources/`)** | C1, C2/C3, C4 | DABs Task DAG (`depends_on`) |
| **C6: Metric Views & Unity Ontology** | C4 (`fitbit.gold.fact_*`, `dim_*`) | Unity Catalog Star Schema Join + Ontology Metadata |

> 既存アプリ（`agent/`, `backend/`, `frontend/`, `tools/agent_bridge/`）への依存: **ゼロ（完全疎結合）**

---

## 2. レイヤー間データ契約（3 つの境界契約）

### 契約 A: Ingestion → LDP Bronze（UC Volume ファイル規約 / Q2: A）
- **パス規約**: `/Volumes/fitbit/bronze/raw_landing/{domain}/ingested_dt=YYYY-MM-DD/chunk_{start_date}_{end_date}_{run_id}.json`
- **エンベロープ JSON 構造**:
  ```json
  {
    "run_id": "<uuid>",
    "domain": "heart_rate",
    "start_date": "2026-12-01",
    "end_date": "2026-12-25",
    "ingested_at": "2026-12-26T07:00:05Z",
    "payload": { "...Fitbit API raw JSON..." }
  }
  ```
- **保証**: 追記専用（上書きなし）。Auto Loader がチェックポイントにより各ファイルを正確に 1 回取り込む。

### 契約 B: LDP Bronze → LDP Silver（12 Silver テーブル / Q4: A）
- **日次 9 テーブル（PK 相当: `metric_date`）**:
  - `silver_activities_daily`, `silver_body_weight`, `silver_heart_rate_daily`, `silver_nutrition_daily`, `silver_sleep_daily`, `silver_spo2_daily`, `silver_hrv_daily`, `silver_breathing_rate_daily`, `silver_skin_temperature_daily`
- **縦持ち明細 3 テーブル**:
  - `silver_heart_rate_zones`（`metric_date`, `zone_key`, `zone_name`, `minutes`, `calories_out`, `min_bpm`, `max_bpm`）
  - `silver_sleep_stages`（`metric_date`, `is_main_sleep`, `sleep_type`, `stage_key`, `minutes`, `stage_count`）
  - `silver_food_logs`（`food_log_id`, `metric_date`, `meal_type`, `food_name`, `calories`, `protein_g`, `fat_g`, `carbs_g`, `fiber_g`, `sodium_mg`, `logged_at`）
- **保証**: 全テーブルで `metric_date` は `DATE` 型（`NOT NULL`）、重複排除済み、LDP Expectations 通過済み。

### 契約 C: LDP Silver → dbt Gold（Star Schema FK 契約）
- `date_key = CAST(date_format(metric_date, 'yyyyMMdd') AS INT)` → `dim_date.date_key`
- `goal_sk` → `dim_user_goal.goal_sk`（`metric_date >= effective_from AND (effective_to IS NULL OR metric_date <= effective_to)`）
- `zone_key` → `dim_heart_rate_zone.zone_key`（`out_of_range | fat_burn | cardio | peak`）
- `stage_key` → `dim_sleep_stage.stage_key`（`deep | light | rem | wake | asleep | awake | restless`）

---

## 3. データフロー図

### Mermaid 図

```mermaid
flowchart LR
    API["Fitbit Web API<br/>(9 Domains HTTPS)"]
    SEC["Databricks Secrets<br/>(fitbit-oauth)"]
    C1["C1: Ingestion<br/>(Lakeflow Job Python)"]
    VOL["UC Volume<br/>(raw_landing JSON)"]
    C2["C2: LDP Bronze<br/>(9 Streaming Tables)"]
    C3["C3: LDP Silver<br/>(12 Tables + Expectations)"]
    SEED["Git CSV Seeds<br/>(dim_zone/stage/goal)"]
    C4["C4: dbt Gold<br/>(4 Dim + 4 Fact)"]
    C6["C6: Metric Views &<br/>Unity Ontology"]
    GENIE["Databricks Genie<br/>(Text-to-SQL)"]

    API --> C1
    SEC <--> C1
    C1 --> VOL
    VOL --> C2
    C2 --> C3
    C3 --> C4
    SEED --> C4
    C4 --> C6
    C6 --> GENIE
```

### テキスト代替表現

```text
Fitbit Web API (9 Domains) + Databricks Secrets (fitbit-oauth)
  --> C1: Ingestion (Lakeflow Job Python)
  --> UC Volume (/Volumes/fitbit/bronze/raw_landing/{domain}/ingested_dt=.../chunk_*.json)
  --> C2: LDP Bronze (fitbit.bronze: 9 Streaming Tables via Auto Loader)
  --> C3: LDP Silver (fitbit.silver: 9 Daily + 3 Exploded Detail Tables + Expectations)
  --> C4: dbt Gold (+ Git CSV Seeds -> fitbit.gold: 4 Dimensions + 4 Facts + dbt test)
  --> C6: Unity Catalog Metric Views (mv_daily_health_kpis) + Unity Ontology (Domain / Pages)
  --> Databricks Genie (Text-to-SQL)
```
