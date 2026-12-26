import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

import httpx

from databricks.src.ingestion.auth import DEFAULT_HTTP_TIMEOUT_SECONDS, FitbitAuthError
from databricks.src.ingestion.logging_config import (
    configure_ingestion_logger,
    new_correlation_id,
)
from databricks.src.ingestion.schemas import (
    ENDPOINT_SPECS,
    ChunkResult,
    DomainErrorRecord,
    EndpointSpec,
    IngestionJobParams,
    IngestionRunSummary,
    JsonPayload,
)
from databricks.src.ingestion.volume_writer import VolumeRawWriter, VolumeWriteError

FITBIT_API_BASE_URL: Final[str] = "https://api.fitbit.com"
DEFAULT_MAX_RETRIES: Final[int] = 3
MIN_RATE_LIMIT_WAIT_SECONDS: Final[float] = 1.0
MAX_RATE_LIMIT_WAIT_SECONDS: Final[float] = 3600.0
MAX_TRANSIENT_BACKOFF_SECONDS: Final[float] = 30.0
RATE_LIMIT_RESET_HEADER: Final[str] = "Fitbit-Rate-Limit-Reset"


class DomainCollectionError(RuntimeError):
    """単一ドメインの収集に失敗した際の非致命的エラー（他ドメインは継続）。"""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


def split_date_range(
    start_date: date,
    end_date: date,
    max_days: int,
) -> list[tuple[date, date]]:
    """閉区間 [start_date, end_date] を max_days 以下で重複・欠損なく分割する（BR-PBT-01）。"""
    if start_date > end_date:
        msg = "start_date must be <= end_date."
        raise ValueError(msg)
    if max_days < 1:
        msg = "max_days must be >= 1."
        raise ValueError(msg)

    chunks: list[tuple[date, date]] = []
    cursor = start_date
    step = timedelta(days=max_days - 1)
    while cursor <= end_date:
        chunk_end = min(cursor + step, end_date)
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks


def compute_rate_limit_wait(reset_header: str | None, attempt: int) -> float:
    """HTTP 429 待機秒数を [1.0, 3600.0] に安全クランプして返す（BR-09, BR-PBT-03）。"""
    if reset_header is not None:
        stripped = reset_header.strip()
        if stripped:
            try:
                parsed = float(stripped)
            except ValueError:
                parsed = math.nan
            if math.isfinite(parsed):
                return max(MIN_RATE_LIMIT_WAIT_SECONDS, min(parsed, MAX_RATE_LIMIT_WAIT_SECONDS))

    safe_attempt = max(0, min(attempt, 10))
    fallback = 60.0 * float(2**safe_attempt)
    return max(MIN_RATE_LIMIT_WAIT_SECONDS, min(fallback, MAX_RATE_LIMIT_WAIT_SECONDS))


def compute_transient_backoff(attempt: int) -> float:
    """5xx / ネットワーク一時障害時の指数バックオフ秒数（1〜30 秒）を返す。"""
    safe_attempt = max(0, min(attempt, 10))
    return max(1.0, min(float(2**safe_attempt), MAX_TRANSIENT_BACKOFF_SECONDS))


class FitbitCollector:
    """Fitbit Web API 全 9 ドメインを期間一括優先・レート制御付きで UC Volume へ収集する。"""

    def __init__(
        self,
        access_token: str,
        writer: VolumeRawWriter,
        http_client: httpx.Client | None = None,
        logger: logging.Logger | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_url: str = FITBIT_API_BASE_URL,
    ) -> None:
        if not access_token or not access_token.strip():
            msg = "access_token must not be empty."
            raise ValueError(msg)
        if max_retries < 0:
            msg = "max_retries must be >= 0."
            raise ValueError(msg)
        normalized_base = base_url.rstrip("/")
        if normalized_base != FITBIT_API_BASE_URL:
            msg = f"Only '{FITBIT_API_BASE_URL}' is permitted (BR-06 / SECURITY-01)."
            raise ValueError(msg)

        self._access_token = access_token
        self._writer = writer
        self._http_client = http_client
        self._logger = logger or configure_ingestion_logger()
        self._sleep_fn = sleep_fn
        self._max_retries = max_retries
        self._base_url = normalized_base

    def collect(
        self,
        params: IngestionJobParams,
        run_id: str | None = None,
        today: date | None = None,
    ) -> IngestionRunSummary:
        """指定パラメータに従い対象ドメインを収集し、実行サマリーを返す。"""
        effective_run_id = run_id if run_id is not None else new_correlation_id()
        start_date, end_date = params.resolve_date_window(today=today)
        started_at = datetime.now(UTC).isoformat()

        chunks: list[ChunkResult] = []
        errors: list[DomainErrorRecord] = []

        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.Client(timeout=DEFAULT_HTTP_TIMEOUT_SECONDS)
        )
        try:
            for domain in params.domains:
                spec = ENDPOINT_SPECS[domain]
                date_chunks = split_date_range(start_date, end_date, spec.max_days)
                for chunk_start, chunk_end in date_chunks:
                    try:
                        result = self._fetch_and_store_chunk(
                            client=client,
                            spec=spec,
                            chunk_start=chunk_start,
                            chunk_end=chunk_end,
                            run_id=effective_run_id,
                        )
                        chunks.append(result)
                    except FitbitAuthError:
                        # BR-08: 401 Unauthorized は即座にジョブ全体を Fail-Closed 停止
                        raise
                    except DomainCollectionError as exc:
                        self._logger.error(
                            "Domain chunk collection failed; continuing remaining domains",
                            extra={
                                "run_id": effective_run_id,
                                "event": "chunk_collection_failed",
                                "domain": domain.value,
                                "start_date": chunk_start.isoformat(),
                                "end_date": chunk_end.isoformat(),
                                "error_code": exc.error_code,
                            },
                        )
                        errors.append(
                            DomainErrorRecord(
                                domain=domain,
                                start_date=chunk_start,
                                end_date=chunk_end,
                                error_code=exc.error_code,
                                message=exc.message,
                            )
                        )
                        break
                    except VolumeWriteError as exc:
                        self._logger.error(
                            "Failed to persist chunk payload to UC Volume",
                            extra={
                                "run_id": effective_run_id,
                                "event": "volume_write_failed",
                                "domain": domain.value,
                                "start_date": chunk_start.isoformat(),
                                "end_date": chunk_end.isoformat(),
                                "error_code": "VOLUME_WRITE_ERROR",
                            },
                        )
                        errors.append(
                            DomainErrorRecord(
                                domain=domain,
                                start_date=chunk_start,
                                end_date=chunk_end,
                                error_code="VOLUME_WRITE_ERROR",
                                message=str(exc),
                            )
                        )
                        break
        finally:
            if owns_client:
                client.close()

        finished_at = datetime.now(UTC).isoformat()
        return IngestionRunSummary(
            run_id=effective_run_id,
            mode=params.mode,
            started_at=started_at,
            finished_at=finished_at,
            chunks=chunks,
            errors=errors,
        )

    def _fetch_and_store_chunk(
        self,
        client: httpx.Client,
        spec: EndpointSpec,
        chunk_start: date,
        chunk_end: date,
        run_id: str,
    ) -> ChunkResult:
        payload: JsonPayload | None
        if spec.resources:
            payload = self._fetch_resources(client, spec, chunk_start, chunk_end, run_id)
        else:
            payload = self._request_json(client, spec, chunk_start, chunk_end, run_id)

        if payload is None:
            self._logger.info(
                "No Fitbit data found for chunk; skipping",
                extra={
                    "run_id": run_id,
                    "event": "chunk_skipped",
                    "domain": spec.domain.value,
                    "start_date": chunk_start.isoformat(),
                    "end_date": chunk_end.isoformat(),
                    "status_code": 404,
                    "chunk_status": "skipped_404",
                },
            )
            return ChunkResult(
                domain=spec.domain,
                start_date=chunk_start,
                end_date=chunk_end,
                output_path=None,
                status="skipped_404",
            )

        saved_path = self._writer.write_raw_payload(
            domain=spec.domain,
            start_date=chunk_start,
            end_date=chunk_end,
            run_id=run_id,
            payload=payload,
        )
        self._logger.info(
            "Collected Fitbit chunk and saved to UC Volume",
            extra={
                "run_id": run_id,
                "event": "chunk_collected",
                "domain": spec.domain.value,
                "start_date": chunk_start.isoformat(),
                "end_date": chunk_end.isoformat(),
                "status_code": 200,
                "chunk_status": "saved",
            },
        )
        return ChunkResult(
            domain=spec.domain,
            start_date=chunk_start,
            end_date=chunk_end,
            output_path=str(saved_path),
            status="saved",
        )

    def _fetch_resources(
        self,
        client: httpx.Client,
        spec: EndpointSpec,
        chunk_start: date,
        chunk_end: date,
        run_id: str,
    ) -> dict[str, Any] | None:
        """リソース別エンドポイントを順に取得し、1 つの payload に統合する。

        404 のリソース（例: 気圧計の無いデバイスの floors / elevation）は飛ばし、
        全リソースが 404 のときだけ None（データなし）を返す。404 以外の失敗は例外のまま伝える。
        """
        merged: dict[str, Any] = {}
        missing: list[str] = []
        for resource in spec.resources:
            part = self._request_json(client, spec, chunk_start, chunk_end, run_id, resource)
            if part is not None and not isinstance(part, dict):
                # リソースごとの応答は 1 つの object に統合するので、配列は受け付けない
                raise DomainCollectionError(
                    error_code="INVALID_PAYLOAD_TYPE",
                    message="Fitbit API returned a non-object JSON payload for a resource.",
                )
            if part is None:
                missing = [*missing, resource]
            else:
                merged = {**merged, **part}

        if missing and merged:
            self._logger.info(
                "Some Fitbit resources returned no data; saving the rest",
                extra={
                    "run_id": run_id,
                    "event": "resources_partially_skipped",
                    "domain": spec.domain.value,
                    "start_date": chunk_start.isoformat(),
                    "end_date": chunk_end.isoformat(),
                    "skipped_resources": missing,
                },
            )
        return merged or None

    def _request_json(
        self,
        client: httpx.Client,
        spec: EndpointSpec,
        chunk_start: date,
        chunk_end: date,
        run_id: str,
        resource: str | None = None,
    ) -> JsonPayload | None:
        """1 エンドポイントを再試行付きで取得し、JSON を返す（404 は None）。"""
        url = f"{self._base_url}{spec.render_path(chunk_start, chunk_end, resource)}"
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
        }

        for attempt in range(self._max_retries + 1):
            try:
                response = client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                if attempt < self._max_retries:
                    wait_seconds = compute_transient_backoff(attempt)
                    self._logger.warning(
                        "Network error calling Fitbit API; retrying",
                        extra={
                            "run_id": run_id,
                            "event": "fitbit_api_retry",
                            "domain": spec.domain.value,
                            "resource": resource,
                            "start_date": chunk_start.isoformat(),
                            "end_date": chunk_end.isoformat(),
                            "attempt": attempt + 1,
                            "wait_seconds": wait_seconds,
                            "error_code": "NETWORK_ERROR",
                        },
                    )
                    self._sleep_fn(wait_seconds)
                    continue
                raise DomainCollectionError(
                    error_code="NETWORK_ERROR",
                    message="Network error while calling Fitbit API after retries.",
                ) from exc

            status = response.status_code

            if status == 200:
                return self._parse_json_payload(response)

            if status == 404:
                return None

            if status == 401:
                self._logger.error(
                    "Fitbit API returned HTTP 401 Unauthorized; aborting job",
                    extra={
                        "run_id": run_id,
                        "event": "fitbit_api_unauthorized",
                        "domain": spec.domain.value,
                        "resource": resource,
                        "start_date": chunk_start.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "status_code": 401,
                        "error_code": "HTTP_401_UNAUTHORIZED",
                    },
                )
                msg = "Fitbit API returned HTTP 401 Unauthorized. Failing closed."
                raise FitbitAuthError(msg)

            if status == 429:
                if attempt < self._max_retries:
                    wait_seconds = compute_rate_limit_wait(
                        response.headers.get(RATE_LIMIT_RESET_HEADER),
                        attempt,
                    )
                    self._logger.warning(
                        "Fitbit API rate limit reached; sleeping before retry",
                        extra={
                            "run_id": run_id,
                            "event": "fitbit_api_rate_limited",
                            "domain": spec.domain.value,
                            "resource": resource,
                            "start_date": chunk_start.isoformat(),
                            "end_date": chunk_end.isoformat(),
                            "status_code": 429,
                            "attempt": attempt + 1,
                            "wait_seconds": wait_seconds,
                            "error_code": "HTTP_429_RATE_LIMITED",
                        },
                    )
                    self._sleep_fn(wait_seconds)
                    continue
                raise DomainCollectionError(
                    error_code="HTTP_429_RATE_LIMIT_EXHAUSTED",
                    message="Fitbit API rate limit retries exhausted.",
                )

            if 500 <= status < 600:
                if attempt < self._max_retries:
                    wait_seconds = compute_transient_backoff(attempt)
                    self._logger.warning(
                        "Fitbit API server error; retrying",
                        extra={
                            "run_id": run_id,
                            "event": "fitbit_api_retry",
                            "domain": spec.domain.value,
                            "resource": resource,
                            "start_date": chunk_start.isoformat(),
                            "end_date": chunk_end.isoformat(),
                            "status_code": status,
                            "attempt": attempt + 1,
                            "wait_seconds": wait_seconds,
                            "error_code": f"HTTP_{status}_ERROR",
                        },
                    )
                    self._sleep_fn(wait_seconds)
                    continue
                raise DomainCollectionError(
                    error_code=f"HTTP_{status}_ERROR",
                    message=f"Fitbit API returned server error HTTP {status} after retries.",
                )

            raise DomainCollectionError(
                error_code=f"HTTP_{status}_ERROR",
                message=f"Fitbit API returned unexpected HTTP {status}.",
            )

        raise DomainCollectionError(
            error_code="RETRY_EXHAUSTED",
            message="Fitbit API chunk collection retries exhausted.",
        )

    @staticmethod
    def _parse_json_payload(response: httpx.Response) -> JsonPayload:
        try:
            body: Any = response.json()
        except ValueError as exc:
            raise DomainCollectionError(
                error_code="INVALID_JSON",
                message="Fitbit API returned invalid JSON payload.",
            ) from exc
        if not isinstance(body, dict | list):
            raise DomainCollectionError(
                error_code="INVALID_PAYLOAD_TYPE",
                message="Fitbit API returned a JSON payload that is neither an object nor an array.",
            )
        return body
