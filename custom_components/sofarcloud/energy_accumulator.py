from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import logging
import math
import re
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.storage import Store

STORAGE_VERSION = 1
STORAGE_KEY = "sofarcloud_energy_accumulators"

_LOGGER = logging.getLogger(__name__)


@dataclass
class EnergyAccumulatorSettings:
    enable_initial_backfill: bool = False
    correction_tolerance_kwh: float = 0.02
    reset_near_zero_threshold_kwh: float = 0.05


@dataclass
class EnergyAccumulatorRecord:
    total: float = 0.0
    last_daily_value: float | None = None
    last_update_time: str | None = None
    last_source_timestamp: int | None = None
    current_day_key: str | None = None
    unavailable_since: str | None = None
    last_reset_detected_at: str | None = None
    accumulator_initialized: bool = False
    last_correction_ignored: bool = False
    accumulator_warning: str | None = None


@dataclass
class EnergyAccumulatorSnapshot:
    total: float
    source_field: str
    source_daily_value: float | None
    source_available: bool
    last_daily_value: float | None
    last_reset_detected_at: str | None
    last_source_timestamp: int | None
    device_timezone: str | None
    accumulator_initialized: bool
    synthetic_total: bool
    last_correction_ignored: bool
    accumulator_warning: str | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_accumulator_key(entry_id: str, device_sn: str, field_key: str) -> str:
    return f"{entry_id}::{device_sn}::{field_key}"


def _iso_now(now: datetime) -> str:
    return now.astimezone(UTC).replace(microsecond=0).isoformat()


def _safe_float(value: Any) -> float | None:
    """Parse SofarCloud numeric values safely.

    SofarCloud usually returns numbers or numeric strings, but some payloads can
    include commas or unit suffixes. Treat unknown/unavailable/missing as invalid
    rather than converting them to zero.
    """
    if value is None:
        return None

    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.lower() in {"unknown", "unavailable", "none", "null", "nan"}:
            return None

        normalized = stripped.replace(",", ".")
        try:
            parsed = float(normalized)
        except ValueError:
            match = re.search(r"[-+]?\d+(?:\.\d+)?", normalized)
            if match is None:
                return None
            try:
                parsed = float(match.group(0))
            except ValueError:
                return None
    else:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None

    if not math.isfinite(parsed):
        return None
    return parsed


def _day_key_from_timestamp(source_timestamp: int | None, timezone_name: str | None) -> str | None:
    if source_timestamp is None:
        return None

    timezone = UTC
    if timezone_name:
        try:
            timezone = ZoneInfo(timezone_name)
        except Exception:  # pragma: no cover - defensive fallback for bad API timezone strings
            timezone = UTC

    dt = datetime.fromtimestamp(source_timestamp, tz=UTC).astimezone(timezone)
    return dt.date().isoformat()


def _snapshot_from_record(
    *,
    record: EnergyAccumulatorRecord,
    source_field: str,
    source_daily_value: float | None,
    source_available: bool,
    timezone_name: str | None,
) -> EnergyAccumulatorSnapshot:
    return EnergyAccumulatorSnapshot(
        total=record.total,
        source_field=source_field,
        source_daily_value=source_daily_value,
        source_available=source_available,
        last_daily_value=record.last_daily_value,
        last_reset_detected_at=record.last_reset_detected_at,
        last_source_timestamp=record.last_source_timestamp,
        device_timezone=timezone_name,
        accumulator_initialized=record.accumulator_initialized,
        synthetic_total=True,
        last_correction_ignored=record.last_correction_ignored,
        accumulator_warning=record.accumulator_warning,
    )


def update_energy_accumulator(
    *,
    record: EnergyAccumulatorRecord,
    source_field: str,
    new_daily_value: Any,
    source_timestamp: int | None,
    timezone_name: str | None,
    settings: EnergyAccumulatorSettings,
    now: datetime,
    accumulator_key: str | None = None,
    device_sn: str | None = None,
) -> tuple[EnergyAccumulatorRecord, EnergyAccumulatorSnapshot]:
    """Return an updated accumulator record and a current snapshot.

    Important: this function is pure with respect to storage. It returns a new
    record. The caller must persist that record, or use
    SofarCloudEnergyAccumulatorStore.update(), which persists it automatically.
    """
    result = EnergyAccumulatorRecord(**record.__dict__)
    result.last_correction_ignored = False
    result.accumulator_warning = None

    numeric = _safe_float(new_daily_value)
    _LOGGER.debug(
        "Energy accumulator update start: key=%s device_sn=%s field=%s raw_value=%r "
        "parsed_value=%r source_timestamp=%s timezone=%s before_total=%.6f before_last_daily=%r",
        accumulator_key,
        device_sn,
        source_field,
        new_daily_value,
        numeric,
        source_timestamp,
        timezone_name,
        record.total,
        record.last_daily_value,
    )

    def _log_result(snapshot: EnergyAccumulatorSnapshot) -> None:
        _LOGGER.debug(
            "Energy accumulator update done: key=%s device_sn=%s field=%s "
            "after_total=%.6f after_last_daily=%r source_available=%s warning=%s",
            accumulator_key,
            device_sn,
            source_field,
            snapshot.total,
            snapshot.last_daily_value,
            snapshot.source_available,
            snapshot.accumulator_warning,
        )

    if numeric is None or numeric < 0:
        if result.unavailable_since is None:
            result.unavailable_since = _iso_now(now)
        snapshot = _snapshot_from_record(
            record=result,
            source_field=source_field,
            source_daily_value=None,
            source_available=False,
            timezone_name=timezone_name,
        )
        _log_result(snapshot)
        return result, snapshot

    result.unavailable_since = None
    day_key = _day_key_from_timestamp(source_timestamp, timezone_name)

    if result.last_daily_value is None:
        result.last_daily_value = numeric
        result.last_source_timestamp = source_timestamp
        result.current_day_key = day_key
        result.last_update_time = _iso_now(now)
        result.accumulator_initialized = True
        if settings.enable_initial_backfill:
            result.total += numeric

        snapshot = _snapshot_from_record(
            record=result,
            source_field=source_field,
            source_daily_value=numeric,
            source_available=True,
            timezone_name=timezone_name,
        )
        _log_result(snapshot)
        return result, snapshot

    previous = result.last_daily_value
    assert previous is not None

    if numeric >= previous:
        delta = numeric - previous
        result.total += delta
        result.last_daily_value = numeric
        result.last_source_timestamp = source_timestamp
        result.current_day_key = day_key or result.current_day_key
        result.last_update_time = _iso_now(now)
        snapshot = _snapshot_from_record(
            record=result,
            source_field=source_field,
            source_daily_value=numeric,
            source_available=True,
            timezone_name=timezone_name,
        )
        _log_result(snapshot)
        return result, snapshot

    decrease = previous - numeric
    day_changed = bool(day_key and result.current_day_key and day_key != result.current_day_key)
    near_zero_after_drop = numeric <= settings.reset_near_zero_threshold_kwh
    plausible_reset = day_changed or (
        decrease > settings.correction_tolerance_kwh and near_zero_after_drop
    )

    if plausible_reset:
        result.total += numeric
        result.last_daily_value = numeric
        result.current_day_key = day_key or result.current_day_key
        result.last_source_timestamp = source_timestamp
        result.last_update_time = _iso_now(now)
        result.last_reset_detected_at = _iso_now(now)
    elif decrease <= settings.correction_tolerance_kwh:
        # Small same-day correction/noise. Do not subtract from total, but move
        # the baseline down so the next increase is not artificially inflated.
        result.last_daily_value = numeric
        result.last_source_timestamp = source_timestamp
        result.last_update_time = _iso_now(now)
        result.last_correction_ignored = True
    else:
        # Suspicious same-day decrease. Keep the old baseline and total.
        result.accumulator_warning = "suspicious_same_day_decrease"

    snapshot = _snapshot_from_record(
        record=result,
        source_field=source_field,
        source_daily_value=numeric,
        source_available=True,
        timezone_name=timezone_name,
    )
    _log_result(snapshot)
    return result, snapshot


class SofarCloudEnergyAccumulatorStore:
    """Persistent storage wrapper for SofarCloud synthetic energy totals.

    Preferred coordinator usage is update(), not get()+update_energy_accumulator(),
    because update() writes the returned record back into the Store wrapper.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        from homeassistant.helpers.storage import Store

        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._records: dict[str, EnergyAccumulatorRecord] = {}
        self._loaded = False
        self._dirty = False

    async def async_load(self) -> None:
        if self._loaded:
            return

        payload = await self._store.async_load() or {}
        raw_records = payload.get("records", {}) if isinstance(payload, dict) else {}
        if isinstance(raw_records, dict):
            for key, value in raw_records.items():
                if isinstance(value, dict):
                    try:
                        self._records[key] = EnergyAccumulatorRecord(**value)
                    except TypeError:
                        _LOGGER.warning("Ignoring invalid SofarCloud energy accumulator record for key %s", key)
        self._loaded = True

    def get(self, key: str) -> EnergyAccumulatorRecord:
        return self._records.get(key, EnergyAccumulatorRecord())

    def has(self, key: str) -> bool:
        return key in self._records

    def set(self, key: str, record: EnergyAccumulatorRecord) -> None:
        self._records[key] = record
        self._dirty = True
        _LOGGER.debug(
            "Energy accumulator stored updated record: key=%s total=%.6f last_daily_value=%r",
            key,
            record.total,
            record.last_daily_value,
        )

    def update(
        self,
        *,
        key: str,
        source_field: str,
        new_daily_value: Any,
        source_timestamp: int | None,
        timezone_name: str | None,
        settings: EnergyAccumulatorSettings,
        now: datetime,
        device_sn: str | None = None,
    ) -> EnergyAccumulatorSnapshot:
        """Update one accumulator and persist the returned record in memory.

        Call async_save_if_dirty() once after the coordinator has processed all
        devices/fields in the refresh cycle.
        """
        record_before = self.get(key)
        record_after, snapshot = update_energy_accumulator(
            record=record_before,
            source_field=source_field,
            new_daily_value=new_daily_value,
            source_timestamp=source_timestamp,
            timezone_name=timezone_name,
            settings=settings,
            now=now,
            accumulator_key=key,
            device_sn=device_sn,
        )
        self.set(key, record_after)
        return snapshot

    def snapshot(
        self,
        *,
        key: str,
        source_field: str,
        source_daily_value: Any = None,
        timezone_name: str | None = None,
    ) -> EnergyAccumulatorSnapshot:
        """Build a snapshot from stored data for entity fallback/startup display."""
        record = self.get(key)
        numeric = _safe_float(source_daily_value)
        return _snapshot_from_record(
            record=record,
            source_field=source_field,
            source_daily_value=numeric,
            source_available=numeric is not None,
            timezone_name=timezone_name,
        )

    async def async_save_if_dirty(self) -> None:
        if not self._dirty:
            return
        payload = {
            "records": {key: asdict(record) for key, record in self._records.items()},
        }
        await self._store.async_save(payload)
        self._dirty = False
        _LOGGER.debug("Saved SofarCloud energy accumulator store with %d records", len(self._records))

    def summarize_for_entry(self, entry_id: str) -> dict[str, Any]:
        prefix = f"{entry_id}::"
        matching = {
            key: value
            for key, value in self._records.items()
            if key.startswith(prefix)
        }
        return {
            "record_count": len(matching),
            "keys": sorted(matching.keys())[:20],
        }
