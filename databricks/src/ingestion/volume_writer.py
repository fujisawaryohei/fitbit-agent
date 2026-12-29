import json
import os
import re
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Final

from databricks.src.ingestion.schemas import (
    DEFAULT_VOLUME_ROOT,
    FitbitDomain,
    JsonPayload,
    RawPayloadEnvelope,
)

_RUN_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class VolumeWriteError(RuntimeError):
    """UC Volume への生 JSON 書込に失敗した場合の例外。"""


def _validate_base_dir(volume_root: str | Path) -> Path:
    raw = str(volume_root).strip()
    if not raw:
        msg = "volume_root must not be blank."
        raise ValueError(msg)
    if "\x00" in raw:
        msg = "volume_root must not contain null bytes."
        raise ValueError(msg)
    normalized = raw.replace("\\", "/")
    if ".." in PurePosixPath(normalized).parts or ".." in normalized.split("/"):
        msg = "volume_root must not contain path traversal ('..')."
        raise ValueError(msg)
    return Path(raw).resolve()


class VolumeRawWriter:
    """UC Volume へ統一エンベロープ JSON をアトミックに追記保存するライター（BR-05）。"""

    def __init__(self, volume_root: str | Path = DEFAULT_VOLUME_ROOT) -> None:
        self._base_dir = _validate_base_dir(volume_root)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def build_output_path(
        self,
        domain: FitbitDomain,
        start_date: date,
        end_date: date,
        run_id: str,
        ingested_date: date | None = None,
    ) -> Path:
        """パーティション付き出力パスを構築し、base_dir 配下への格納を強制する。"""
        if start_date > end_date:
            msg = "start_date must be <= end_date."
            raise ValueError(msg)
        if not _RUN_ID_PATTERN.fullmatch(run_id):
            msg = "run_id must match ^[a-zA-Z0-9_-]{1,64}$."
            raise ValueError(msg)

        partition_day = ingested_date if ingested_date is not None else datetime.now(UTC).date()
        filename = f"chunk_{start_date.isoformat()}_{end_date.isoformat()}_{run_id}.json"
        candidate = (
            self._base_dir / domain.value / f"ingested_dt={partition_day.isoformat()}" / filename
        ).resolve()

        if not candidate.is_relative_to(self._base_dir):
            msg = "Resolved output path escapes volume_root."
            raise ValueError(msg)

        return candidate

    def write_raw_payload(
        self,
        domain: FitbitDomain,
        start_date: date,
        end_date: date,
        run_id: str,
        payload: JsonPayload,
        ingested_at: datetime | None = None,
    ) -> Path:
        """統一エンベロープ JSON を一時ファイル経由の os.replace() でアトミック保存する。"""
        timestamp = ingested_at if ingested_at is not None else datetime.now(UTC)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)

        output_path = self.build_output_path(
            domain=domain,
            start_date=start_date,
            end_date=end_date,
            run_id=run_id,
            ingested_date=timestamp.date(),
        )

        envelope = RawPayloadEnvelope(
            run_id=run_id,
            domain=domain,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            ingested_at=timestamp.isoformat(),
            payload=payload,
        )
        serialized = json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False)

        tmp_path: Path | None = None
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output_path.parent,
                prefix=".tmp_fitbit_",
                suffix=".json",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, output_path)
            return output_path
        except Exception as exc:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            msg = f"Failed to write raw payload for domain '{domain.value}'."
            raise VolumeWriteError(msg) from exc
