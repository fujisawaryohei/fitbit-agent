# Application Design — Component Methods & Contracts

> **Note**: 本ドキュメントは各コンポーネントの公開メソッドシグネチャおよび入出力型契約を定義する。詳細な境界条件・計算式・リトライアルゴリズム・PBT プロパティは後続の **Functional Design（Per-Unit）** で定義する。

---

## C1: Ingestion & OAuth Auth（`databricks/src/ingestion/`）

### `schemas.py`
- `FitbitDomain(StrEnum)`: `activities | body_weight | heart_rate | nutrition | sleep | spo2 | hrv | breathing_rate | skin_temperature`
- `IngestionJobParams(BaseModel)`:
  - `mode: Literal["daily", "backfill"]`
  - `start_date: date | None`, `end_date: date | None`
  - `domains: list[FitbitDomain]`（デフォルト全 9 ドメイン）
  - `catalog: str = "fitbit"`, `volume_root: str = "/Volumes/fitbit/bronze/raw_landing"`
- `OAuthCredentials(BaseModel)`: `client_id`, `client_secret`, `access_token`, `refresh_token`（`repr=False` / ログ非露出）
- `ChunkResult(BaseModel)`: `domain: FitbitDomain`, `start_date: date`, `end_date: date`, `output_path: str`, `record_hint_count: int`
- `IngestionRunSummary(BaseModel)`: `run_id: str`, `mode: str`, `succeeded: list[ChunkResult]`, `failed_domains: list[str]`

### `auth.py`
```python
class SecretsBackend(Protocol):
    def get_secret(self, scope: str, key: str) -> str: ...
    def put_secret(self, scope: str, key: str, value: str) -> None: ...

class FitbitOAuthManager:
    def __init__(
        self,
        secrets: SecretsBackend,
        scope: str,
        http_client: httpx.Client,
        logger: logging.Logger,
    ) -> None: ...

    def load_credentials(self) -> OAuthCredentials: ...
    def refresh_and_persist(self) -> OAuthCredentials: ...
```

### `fitbit_collector.py`
```python
def split_date_range(start_date: date, end_date: date, max_days: int) -> list[tuple[date, date]]: ...

class FitbitCollector:
    def __init__(
        self,
        oauth_manager: FitbitOAuthManager,
        http_client: httpx.Client,
        logger: logging.Logger,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None: ...

    def fetch_domain_chunk(
        self,
        domain: FitbitDomain,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]: ...
```

### `volume_writer.py`
```python
class VolumeRawWriter:
    def __init__(self, base_dir: Path) -> None: ...

    def build_output_path(
        self,
        domain: FitbitDomain,
        ingested_date: date,
        start_date: date,
        end_date: date,
        run_id: str,
    ) -> Path: ...

    def write_raw_payload(
        self,
        domain: FitbitDomain,
        ingested_date: date,
        start_date: date,
        end_date: date,
        run_id: str,
        payload: dict[str, Any],
    ) -> Path: ...
```

### `job_entrypoint.py`
```python
def run_ingestion(
    params: IngestionJobParams,
    collector: FitbitCollector,
    writer: VolumeRawWriter,
    logger: logging.Logger,
    today: date | None = None,
) -> IngestionRunSummary: ...

def main(argv: list[str] | None = None) -> int: ...
```

---

## C2 & C3: LDP Bronze / Silver（`databricks/src/pipelines/`）

### `transforms.py`（テスト可能な純粋関数・PySpark 変換関数）
```python
def normalize_zone_key(zone_name: str) -> str: ...
def normalize_stage_key(stage_name: str) -> str: ...
def deduplicate_latest(df: DataFrame, key_cols: list[str], order_col: str = "ingested_at") -> DataFrame: ...
def transform_activities_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_body_weight(bronze_df: DataFrame) -> DataFrame: ...
def transform_heart_rate_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_heart_rate_zones(bronze_df: DataFrame) -> DataFrame: ...
def transform_nutrition_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_food_logs(bronze_df: DataFrame) -> DataFrame: ...
def transform_sleep_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_sleep_stages(bronze_df: DataFrame) -> DataFrame: ...
def transform_spo2_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_hrv_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_breathing_rate_daily(bronze_df: DataFrame) -> DataFrame: ...
def transform_skin_temperature_daily(bronze_df: DataFrame) -> DataFrame: ...
```

### `bronze_tables.py` / `silver_tables.py`
- LDP デコレータ（`@dp.table` / `@dp.expect_or_drop` / `@dp.expect`）を用いて 9 Bronze Streaming Tables + 12 Silver Tables を宣言的に登録する。

---

## C4: dbt Gold Star Schema（`databricks/dbt/`）

| 種別 | モデル / シード名 | 入力ソース | 出力テーブル |
|---|---|---|---|
| Seed | `dim_heart_rate_zone.csv` | Git 管理 CSV | `fitbit.gold.dim_heart_rate_zone` |
| Seed | `dim_sleep_stage.csv` | Git 管理 CSV | `fitbit.gold.dim_sleep_stage` |
| Seed | `user_goals_seed.csv` | Git 管理 CSV | `fitbit.gold.user_goals_seed` |
| Model (Dim) | `dim_date.sql` | 日付生成マクロ | `fitbit.gold.dim_date` |
| Model (Dim) | `dim_user_goal.sql` | `ref('user_goals_seed')` | `fitbit.gold.dim_user_goal` |
| Model (Fact) | `fact_daily_health.sql` | Silver 日次 9 テーブル + `dim_date` + `dim_user_goal` | `fitbit.gold.fact_daily_health` |
| Model (Fact) | `fact_heart_rate_zone_daily.sql` | `silver_heart_rate_zones` + `dim_date` + `dim_heart_rate_zone` | `fitbit.gold.fact_heart_rate_zone_daily` |
| Model (Fact) | `fact_sleep_stage_daily.sql` | `silver_sleep_stages` + `dim_date` + `dim_sleep_stage` | `fitbit.gold.fact_sleep_stage_daily` |
| Model (Fact) | `fact_food_log.sql` | `silver_food_logs` + `dim_date` | `fitbit.gold.fact_food_log` |

---

## C5 & C6: Workflow / Semantic / Ontology
- **Workflow Parameters**: `mode` (`daily` / `backfill`), `start_date`, `end_date`, `domains`
- **Metric View DDL**: `CREATE OR REPLACE VIEW fitbit.gold.mv_daily_health_kpis WITH METRICS LANGUAGE YAML AS $$ ... $$`
- **Unity Ontology**: Domain `Health & Fitness` + 4 Pages（Markdown 定義書 + Ontology Manager 登録手順）
