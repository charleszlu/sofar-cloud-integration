from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .definitions import get_alarm_code_metadata as _get_alarm_code_metadata


@dataclass(frozen=True)
class AlarmMetadata:
    code: str
    fault_num: str | None
    name: str
    solution: str | None
    is_known: bool


def _clean_text(value: Any | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def get_alarm_metadata(alarm_code: str, alarm_fault_num: str | None = None) -> AlarmMetadata:
    raw_code = _clean_text(alarm_code) or ""
    raw_fault_num = _clean_text(alarm_fault_num)
    metadata = _get_alarm_code_metadata(raw_code, raw_fault_num)
    is_known = bool(raw_code) and metadata.code == raw_code and metadata.display_name != raw_code
    return AlarmMetadata(
        code=raw_code,
        fault_num=metadata.fault_number or raw_fault_num,
        name=metadata.display_name if is_known else (raw_code or "Unknown alarm code"),
        solution=metadata.solution if is_known else None,
        is_known=is_known,
    )


def normalize_alarm_level(level: int | str | None) -> str:
    try:
        normalized = int(level) if level is not None else None
    except (TypeError, ValueError):
        normalized = None
    return {2: "fault", 1: "warn", 0: "info"}.get(normalized, "unknown")


def normalize_alarm_status(status: int | str | None, resolve_time: int | str | None) -> str:
    try:
        normalized_status = int(status) if status is not None else None
    except (TypeError, ValueError):
        normalized_status = None

    if normalized_status == 0:
        return "happening"
    if normalized_status == 1:
        return "recovered"

    try:
        normalized_resolve_time = int(resolve_time) if resolve_time is not None else None
    except (TypeError, ValueError):
        normalized_resolve_time = None

    if normalized_resolve_time is None or normalized_resolve_time == 0:
        return "happening"
    return "recovered"


def make_alarm_key(
    device_sn: str,
    alarm_code: str | None,
    alarm_fault_num: str | None,
    trigger_time: int | str | None,
) -> str:
    return "|".join(
        [
            _clean_text(device_sn) or "",
            _clean_text(alarm_code) or "",
            _clean_text(alarm_fault_num) or "",
            _clean_text(trigger_time) or "",
        ]
    )


def _safe_int(value: Any | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def alarm_record_sort_key(record: dict[str, Any]) -> tuple[int, int, int]:
    trigger_time = _safe_int(record.get("trigger_time")) or 0
    resolve_time = _safe_int(record.get("resolve_time")) or 0
    status_priority = 1 if record.get("status_name") == "recovered" else 0
    return (trigger_time, resolve_time, status_priority)


def prefer_alarm_record(existing: dict[str, Any] | None, incoming: dict[str, Any]) -> dict[str, Any]:
    if existing is None:
        return incoming
    if alarm_record_sort_key(incoming) >= alarm_record_sort_key(existing):
        return incoming
    return existing


def alarm_transition_event_type(
    previous: dict[str, Any] | None,
    current: dict[str, Any],
    *,
    backfill: bool,
) -> str | None:
    if backfill:
        return None
    if previous is None:
        return "raised" if current.get("status_name") == "happening" else None

    previous_status = previous.get("status_name")
    current_status = current.get("status_name")
    if previous_status == current_status:
        return None
    if previous_status == "happening" and current_status == "recovered":
        return "recovered"
    if previous_status == "recovered" and current_status == "happening":
        return "raised"
    return None


def cap_alarm_attribute_items(items: list[dict[str, Any]], max_items: int) -> list[dict[str, Any]]:
    return items[: max(1, int(max_items))]


def alarm_level_rank(level_name: str) -> int:
    return {"fault": 3, "warn": 2, "info": 1, "unknown": 0}.get(level_name, 0)