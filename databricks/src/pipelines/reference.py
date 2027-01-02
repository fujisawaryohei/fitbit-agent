"""参照実装: 「日付ごとに最新のエンベロープを採用」して Silver の行を作る（Functional Design 3.2）。

PySpark に依存しない純粋な Python。CI の pytest と Hypothesis PBT でこの手順を確かめ、
Spark 側（`silver_snapshot.py` / `silver_tables.py`）は同じ手順で書いて dev 環境で突き合わせる。

入力のエンベロープは Bronze の 1 行を dict にしたもの（`run_id`, `start_date`, `end_date`,
`ingested_at`, `source_file`, `source_file_modified_at`, `payload`）。`payload` は JSON の dict か list。
Expectations はここでは評価しない（Spark 側の責務）。
"""

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping, Sequence
from datetime import date, timedelta
from typing import Any

try:
    from databricks.src.pipelines import reference_extractors as extract
    from databricks.src.pipelines import silver_specs as specs
except ImportError:
    import reference_extractors as extract  # type: ignore[import-not-found,no-redef]
    import silver_specs as specs  # type: ignore[import-not-found,no-redef]

Envelope = Mapping[str, Any]
Row = dict[str, Any]
SortKey = tuple[tuple[int, Any], ...]

_LINEAGE_FIELDS = ("ingested_at", "run_id", "source_file_modified_at", "source_file")


def snapshot_sort_key(item: Mapping[str, Any]) -> SortKey:
    """SNAPSHOT_ORDER の昇順の並びキー（最大のものが採用。None は最小＝ Spark の DESC NULLS LAST）。"""
    return tuple((0, None) if item.get(f) is None else (1, item[f]) for f in specs.SNAPSHOT_ORDER)


def _covered_dates(envelope: Envelope) -> Iterator[date]:
    start, end = envelope.get("start_date"), envelope.get("end_date")
    if not isinstance(start, date) or not isinstance(end, date):
        return
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


def envelope_keys(domain: str, envelope: Envelope) -> Iterator[Hashable]:
    """エンベロープが含む採用キー（日付。activities は (日付, リソース)、欠けたリソースは含まない）。"""
    if domain != "activities":
        yield from _covered_dates(envelope)
        return
    payload = envelope.get("payload")
    present = [
        resource
        for resource in specs.ACTIVITY_RESOURCE_COLUMNS
        if isinstance(payload, dict) and extract.activity_resource_key(resource) in payload
    ]
    for day in _covered_dates(envelope):
        for resource in present:
            yield (day, resource)


def _dedupe(envelopes: Iterable[Envelope]) -> list[Envelope]:
    """同じファイル（source_file）のエンベロープは 1 つにする（Spark 側は dropDuplicates）。"""
    seen: dict[Any, Envelope] = {}
    for envelope in envelopes:
        seen.setdefault(envelope.get("source_file"), envelope)
    return list(seen.values())


def adopted_sources(domain: str, envelopes: Iterable[Envelope]) -> dict[Hashable, Any]:
    """採用キーごとに、採用したエンベロープの source_file を返す（BR-U2-06）。"""
    best: dict[Hashable, Envelope] = {}
    for envelope in _dedupe(envelopes):
        for key in envelope_keys(domain, envelope):
            if key not in best or snapshot_sort_key(envelope) > snapshot_sort_key(best[key]):
                best[key] = envelope
    return {key: envelope.get("source_file") for key, envelope in best.items()}


def _entry_key(domain: str, entry: Mapping[str, Any]) -> Hashable:
    if domain == "activities":
        return (entry["metric_date"], entry["resource"])
    day: Hashable = entry["metric_date"]
    return day


def adopted_entries(domain: str, envelopes: Iterable[Envelope]) -> list[Row]:
    """採用したエンベロープのエントリだけを、来歴の列を付けて返す（BR-U2-07〜09）。"""
    unique = _dedupe(envelopes)
    adopted = adopted_sources(domain, unique)
    result: list[Row] = []
    for envelope in unique:
        lineage = {field: envelope.get(field) for field in _LINEAGE_FIELDS}
        for entry in extract.entries_for(domain, envelope):
            if entry["metric_date"] is None:
                continue
            if adopted.get(_entry_key(domain, entry), object()) == envelope.get("source_file"):
                result.append({**entry, **lineage})
    return result


def _output(table_name: str, row: Mapping[str, Any]) -> Row:
    return {column: row.get(column) for column in specs.silver_spec_for(table_name).columns}


def _latest(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    return max(rows, key=snapshot_sort_key)


def _max_or_none(values: Iterable[Any]) -> Any:
    present = [value for value in values if value is not None]
    return max(present) if present else None


def _activities_daily(entries: list[Row]) -> list[Row]:
    by_date: dict[date, list[Row]] = defaultdict(list)
    for entry in entries:
        by_date[entry["metric_date"]].append(entry)
    rows = []
    for day, group in by_date.items():
        row: Row = {"metric_date": day, **_pick_lineage(_latest(group))}
        for resource, (column, _) in specs.ACTIVITY_RESOURCE_COLUMNS.items():
            row[column] = _max_or_none(e["value"] for e in group if e["resource"] == resource)
        rows.append(_output("silver_activities_daily", row))
    return rows


def _pick_lineage(row: Mapping[str, Any]) -> Row:
    return {"ingested_at": row.get("ingested_at"), "run_id": row.get("run_id")}


def _heart_rate_zones(entries: list[Row]) -> list[Row]:
    return [
        _output("silver_heart_rate_zones", {**entry, **zone})
        for entry in entries
        for zone in entry["zones"]
    ]


def _main_sleep_order(entry: Mapping[str, Any]) -> tuple[tuple[int, Any], ...]:
    values = (entry.get("minutes_asleep"), entry.get("log_id"))
    return tuple((0, None) if v is None else (1, v) for v in values)


def _sleep_daily(entries: list[Row]) -> list[Row]:
    """主睡眠（isMainSleep）の値と、その日の全記録の合計。主睡眠が無い日は主睡眠の列が NULL。"""
    by_date: dict[date, list[Row]] = defaultdict(list)
    for entry in entries:
        by_date[entry["metric_date"]].append(entry)
    rows = []
    for day, group in by_date.items():
        mains = [e for e in group if e.get("is_main_sleep") is True]
        main = max(mains, key=_main_sleep_order) if mains else {}
        asleep = [e["minutes_asleep"] for e in group if e.get("minutes_asleep") is not None]
        row = {
            **{k: main.get(k) for k in ("sleep_type", "start_time", "end_time", "efficiency")},
            **{k: main.get(k) for k in ("minutes_asleep", "minutes_awake", "time_in_bed")},
            "metric_date": day,
            "main_log_id": main.get("log_id"),
            "total_minutes_asleep": sum(asleep) if asleep else None,
            "sleep_log_count": len(group),
            **_pick_lineage(_latest(group)),
        }
        rows.append(_output("silver_sleep_daily", row))
    return rows


def _sleep_stages(entries: list[Row]) -> list[Row]:
    """levels.summary のキーをそのまま stage_key にして縦に展開する（BR-U2-11）。"""
    rows = []
    for entry in entries:
        for stage_key, value in (entry.get("stage_summary") or {}).items():
            stage = value if isinstance(value, dict) else {}
            row = {
                **entry,
                "stage_key": stage_key,
                "minutes": extract.to_integer(stage.get("minutes")),
                "stage_count": extract.to_integer(stage.get("count")),
            }
            rows.append(_output("silver_sleep_stages", row))
    return rows


def _per_entry(table_name: str) -> Callable[[list[Row]], list[Row]]:
    def build(entries: list[Row]) -> list[Row]:
        return [_output(table_name, entry) for entry in entries]

    return build


def _of_kind(
    kind: str, build: Callable[[list[Row]], list[Row]]
) -> Callable[[list[Row]], list[Row]]:
    return lambda entries: build([e for e in entries if e.get("kind") == kind])


_TABLE_BUILDERS: dict[str, Callable[[list[Row]], list[Row]]] = {
    "silver_activities_daily": _activities_daily,
    "silver_body_weight": _per_entry("silver_body_weight"),
    "silver_heart_rate_daily": _per_entry("silver_heart_rate_daily"),
    "silver_heart_rate_zones": _heart_rate_zones,
    "silver_nutrition_daily": _of_kind("summary", _per_entry("silver_nutrition_daily")),
    "silver_food_logs": _of_kind("food", _per_entry("silver_food_logs")),
    "silver_sleep_daily": _sleep_daily,
    "silver_sleep_stages": _sleep_stages,
    "silver_spo2_daily": _per_entry("silver_spo2_daily"),
    "silver_hrv_daily": _per_entry("silver_hrv_daily"),
    "silver_breathing_rate_daily": _per_entry("silver_breathing_rate_daily"),
    "silver_skin_temperature_daily": _per_entry("silver_skin_temperature_daily"),
}


def _row_order(row: Mapping[str, Any]) -> tuple[tuple[int, str], ...]:
    return tuple((0, "") if v is None else (1, str(v)) for v in row.values())


def build_silver_rows(domain: str, envelopes: Iterable[Envelope]) -> dict[str, list[Row]]:
    """ドメインの Bronze 行から、そのドメインの Silver テーブル（1〜2 個）の行を作る。

    結果の行は決まった順序に並べる（入力の並び順に依存しない。BR-U2-10）。
    """
    entries = adopted_entries(domain, envelopes)
    return {
        spec.table_name: sorted(_TABLE_BUILDERS[spec.table_name](entries), key=_row_order)
        for spec in specs.silver_specs_for_domain(domain)
    }
