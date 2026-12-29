from datetime import date, datetime, timedelta, timezone
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Final, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from databricks.src.ingestion.auth import DEFAULT_SECRETS_SCOPE

MAX_BACKFILL_DAYS: Final[int] = 365
DEFAULT_VOLUME_ROOT: Final[str] = "/Volumes/fitbit/bronze/raw_landing"
JST: Final[timezone] = timezone(timedelta(hours=9))

# Fitbit API の応答のトップレベル。ほとんどは object だが、SpO2 の期間取得は array で返る
JsonPayload: TypeAlias = dict[str, Any] | list[Any]
RESOURCE_PLACEHOLDER: Final[str] = "{resource}"

# activities は Activity Time Series API（リソース別・期間一括）で取得する。
# どのリソースも 1 リクエストで最大 1,095 日分取れる（MAX_BACKFILL_DAYS で 365 日に抑える）。
# activityCalories は最大 30 日と短く、要件（FR-01）にも不要なので含めない。
ACTIVITY_TIME_SERIES_RESOURCES: Final[tuple[str, ...]] = (
    "steps",
    "calories",
    "distance",
    "floors",
    "elevation",
    "minutesSedentary",
    "minutesLightlyActive",
    "minutesFairlyActive",
    "minutesVeryActive",
)


class FitbitDomain(StrEnum):
    """Fitbit Web API から収集する 9 つの身体メトリクスドメイン（allowlist）。"""

    ACTIVITIES = "activities"
    BODY_WEIGHT = "body_weight"
    HEART_RATE = "heart_rate"
    NUTRITION = "nutrition"
    SLEEP = "sleep"
    SPO2 = "spo2"
    HRV = "hrv"
    BREATHING_RATE = "breathing_rate"
    SKIN_TEMPERATURE = "skin_temperature"


class EndpointSpec(BaseModel):
    """各 Fitbit ドメインの API 取得仕様（不変）。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: FitbitDomain
    path_template: str = Field(pattern=r"^/")
    max_days: int = Field(ge=1, le=MAX_BACKFILL_DAYS)
    required_scope: str = Field(min_length=1)
    # リソース別に取得するドメイン（path_template に {resource} を含む）のリソース一覧
    resources: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _validate_resources(self) -> "EndpointSpec":
        has_placeholder = RESOURCE_PLACEHOLDER in self.path_template
        if has_placeholder != bool(self.resources):
            msg = "path_template must contain '{resource}' if and only if resources is set."
            raise ValueError(msg)
        return self

    def render_path(self, start_date: date, end_date: date, resource: str | None = None) -> str:
        """対象期間（とリソース）の API パスを解決する。"""
        if start_date > end_date:
            msg = "start_date must be <= end_date."
            raise ValueError(msg)
        if self.resources and resource not in self.resources:
            msg = f"resource must be one of {self.resources}."
            raise ValueError(msg)
        if not self.resources and resource is not None:
            msg = "resource is not supported for this endpoint."
            raise ValueError(msg)
        return self.path_template.format(
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            resource=resource,
        )


ENDPOINT_SPECS: Final[dict[FitbitDomain, EndpointSpec]] = {
    FitbitDomain.ACTIVITIES: EndpointSpec(
        domain=FitbitDomain.ACTIVITIES,
        path_template="/1/user/-/activities/{resource}/date/{start}/{end}.json",
        max_days=MAX_BACKFILL_DAYS,
        required_scope="activity",
        resources=ACTIVITY_TIME_SERIES_RESOURCES,
    ),
    FitbitDomain.BODY_WEIGHT: EndpointSpec(
        domain=FitbitDomain.BODY_WEIGHT,
        path_template="/1/user/-/body/log/weight/date/{start}/{end}.json",
        max_days=31,
        required_scope="weight",
    ),
    FitbitDomain.HEART_RATE: EndpointSpec(
        domain=FitbitDomain.HEART_RATE,
        path_template="/1/user/-/activities/heart/date/{start}/{end}.json",
        max_days=100,
        required_scope="heartrate",
    ),
    FitbitDomain.NUTRITION: EndpointSpec(
        domain=FitbitDomain.NUTRITION,
        path_template="/1/user/-/foods/log/date/{start}.json",
        max_days=1,
        required_scope="nutrition",
    ),
    FitbitDomain.SLEEP: EndpointSpec(
        domain=FitbitDomain.SLEEP,
        path_template="/1.2/user/-/sleep/date/{start}/{end}.json",
        max_days=100,
        required_scope="sleep",
    ),
    FitbitDomain.SPO2: EndpointSpec(
        domain=FitbitDomain.SPO2,
        path_template="/1/user/-/spo2/date/{start}/{end}.json",
        max_days=30,
        required_scope="oxygen_saturation",
    ),
    FitbitDomain.HRV: EndpointSpec(
        domain=FitbitDomain.HRV,
        path_template="/1/user/-/hrv/date/{start}/{end}.json",
        max_days=30,
        required_scope="heartrate",
    ),
    FitbitDomain.BREATHING_RATE: EndpointSpec(
        domain=FitbitDomain.BREATHING_RATE,
        path_template="/1/user/-/br/date/{start}/{end}.json",
        max_days=30,
        required_scope="respiratory_rate",
    ),
    FitbitDomain.SKIN_TEMPERATURE: EndpointSpec(
        domain=FitbitDomain.SKIN_TEMPERATURE,
        path_template="/1/user/-/temp/skin/date/{start}/{end}.json",
        max_days=30,
        required_scope="temperature",
    ),
}


class IngestionJobParams(BaseModel):
    """Lakeflow Job / CLI 入力パラメータの厳格検証モデル（SECURITY-05, BR-01〜05）。"""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["daily", "backfill"] = "daily"
    start_date: date | None = None
    end_date: date | None = None
    domains: list[FitbitDomain] = Field(default_factory=lambda: list(FitbitDomain))
    secrets_scope: str = Field(
        default=DEFAULT_SECRETS_SCOPE,
        pattern=r"^[a-zA-Z0-9._-]{1,64}$",
    )
    volume_root: str = Field(default=DEFAULT_VOLUME_ROOT, min_length=1)

    @field_validator("domains")
    @classmethod
    def _validate_and_dedupe_domains(cls, value: list[FitbitDomain]) -> list[FitbitDomain]:
        if not value:
            msg = "domains must contain at least one FitbitDomain."
            raise ValueError(msg)
        return list(dict.fromkeys(value))

    @field_validator("volume_root")
    @classmethod
    def _validate_volume_root(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            msg = "volume_root must not be blank."
            raise ValueError(msg)
        if "\x00" in stripped:
            msg = "volume_root must not contain null bytes."
            raise ValueError(msg)
        normalized = stripped.replace("\\", "/")
        parts = PurePosixPath(normalized).parts
        if ".." in parts or ".." in normalized.split("/"):
            msg = "volume_root must not contain path traversal ('..')."
            raise ValueError(msg)
        return stripped

    @model_validator(mode="after")
    def _validate_date_range(self) -> "IngestionJobParams":
        if self.mode == "backfill":
            if self.start_date is None or self.end_date is None:
                msg = "start_date and end_date are both required when mode is 'backfill'."
                raise ValueError(msg)
        elif (self.start_date is None) != (self.end_date is None):
            msg = "Specify both start_date and end_date, or omit both in 'daily' mode."
            raise ValueError(msg)

        if self.start_date is not None and self.end_date is not None:
            if self.start_date > self.end_date:
                msg = "start_date must be less than or equal to end_date."
                raise ValueError(msg)
            span_days = (self.end_date - self.start_date).days + 1
            if span_days > MAX_BACKFILL_DAYS:
                msg = (
                    f"Date range spans {span_days} days, exceeding maximum "
                    f"allowed {MAX_BACKFILL_DAYS} days."
                )
                raise ValueError(msg)

        return self

    def resolve_date_window(self, today: date | None = None) -> tuple[date, date]:
        """実行対象となる閉区間 [start_date, end_date] を解決する（BR-03）。"""
        if self.start_date is not None and self.end_date is not None:
            return (self.start_date, self.end_date)
        reference_day = today if today is not None else datetime.now(JST).date()
        return (reference_day - timedelta(days=1), reference_day)


class RawPayloadEnvelope(BaseModel):
    """UC Volume へ保存する統一 JSON エンベロープ契約（契約 A）。"""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    domain: FitbitDomain
    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    ingested_at: str = Field(min_length=1)
    payload: JsonPayload


class ChunkResult(BaseModel):
    """チャンク単位の取得・保存結果メタデータ（身体実測値 PII 非含有）。"""

    model_config = ConfigDict(extra="forbid")

    domain: FitbitDomain
    start_date: date
    end_date: date
    output_path: str | None = None
    status: Literal["saved", "skipped_404"]


class DomainErrorRecord(BaseModel):
    """ドメイン単位の非致命的エラー記録（トークン・生レスポンス本文非含有）。"""

    model_config = ConfigDict(extra="forbid")

    domain: FitbitDomain
    start_date: date
    end_date: date
    error_code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class IngestionRunSummary(BaseModel):
    """1 ジョブ実行全体のサマリー（終了コード判定・構造化ログ用）。"""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=1)
    mode: Literal["daily", "backfill"]
    started_at: str = Field(min_length=1)
    finished_at: str = Field(min_length=1)
    chunks: list[ChunkResult] = Field(default_factory=list)
    errors: list[DomainErrorRecord] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0
