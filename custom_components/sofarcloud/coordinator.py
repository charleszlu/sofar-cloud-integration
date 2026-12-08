from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging
import re
from typing import Any, Dict

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    INVERTER_DEVICE_TYPE,
    OPTION_ALARM_HISTORY_DAYS,
    OPTION_ALARM_POLL_WINDOW_HOURS,
    OPTION_ENABLE_ALARM_EVENTS,
    OPTION_ENABLE_ALARM_NOTIFICATIONS,
    OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL,
    OPTION_ENABLE_LIFETIME_ENERGY_SENSORS,
    OPTION_ENABLE_WORK_MODE_CONTROL,
    OPTION_ENERGY_CORRECTION_TOLERANCE_KWH,
    OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH,
    OPTION_LIFETIME_ENERGY_SENSOR_FIELDS,
    OPTION_MAX_ALARM_ATTRIBUTE_ITEMS,
    OPTION_NOTIFY_ALARM_LEVELS,
    OPTION_SCAN_INTERVAL_SECONDS,
)
from .core.alarm import (
    alarm_level_rank,
    alarm_transition_event_type,
    cap_alarm_attribute_items,
    get_alarm_metadata,
    make_alarm_key,
    normalize_alarm_level,
    normalize_alarm_status,
    prefer_alarm_record,
)
from .core.client import SofarCloudClient
from .core.definitions import get_daily_reset_energy_field_keys
from .core.exceptions import SofarCloudAPIError, SofarCloudAuthError, SofarCloudRateLimitError
from .energy_accumulator import (
    EnergyAccumulatorSettings,
    make_accumulator_key,
    update_energy_accumulator,
)
from .work_mode_params import SofarCloudWorkModeParamsStore
from .work_mode_reader import WorkModeReader


@dataclass
class InverterRuntimeData:
    device: Dict[str, Any]
    realtime: Dict[str, Any]
    alarms: Dict[str, Any]


class SofarCloudDataUpdateCoordinator(DataUpdateCoordinator[Dict[str, Any]]):
    def __init__(
        self,
        hass: HomeAssistant,
        client: SofarCloudClient,
        entry: ConfigEntry,
        options: dict[str, Any],
        accumulator_store,
        work_mode_params_store: SofarCloudWorkModeParamsStore,
    ) -> None:
        self.client = client
        self.entry = entry
        self.options = options
        self._accumulator_store = accumulator_store
        self._work_mode_params_store = work_mode_params_store
        self._work_mode_reader = WorkModeReader(client)
        self._work_mode_observations: dict[str, dict[str, Any]] = {}
        self._alarm_bootstrapped = False
        self._alarm_records: dict[str, dict[str, dict[str, Any]]] = {}
        self._alarm_event_seq = 0
        self._last_alarm_events: dict[str, list[dict[str, Any]]] = {}

        scan_interval_seconds = int(
            options.get(OPTION_SCAN_INTERVAL_SECONDS, DEFAULT_SCAN_INTERVAL_SECONDS)
        )
        # HA now requires config_entry on coordinators that use
        # async_config_entry_first_refresh(). Keep a fallback path for
        # environments that still use the older DataUpdateCoordinator signature.
        try:
            super().__init__(
                hass,
                logger=logging.getLogger(__name__),
                name="sofarcloud",
                update_interval=timedelta(seconds=scan_interval_seconds),
                config_entry=entry,
            )
        except TypeError:
            super().__init__(
                hass,
                logger=logging.getLogger(__name__),
                name="sofarcloud",
                update_interval=timedelta(seconds=scan_interval_seconds),
            )

    def _lifetime_energy_enabled(self) -> bool:
        return bool(self.options.get(OPTION_ENABLE_LIFETIME_ENERGY_SENSORS, True))

    def _lifetime_energy_fields(self) -> list[str]:
        configured = self.options.get(OPTION_LIFETIME_ENERGY_SENSOR_FIELDS)
        if isinstance(configured, (list, tuple, set)) and configured:
            normalized = [str(value).strip() for value in configured if str(value).strip()]
            if normalized:
                return normalized

        defaults = list(get_daily_reset_energy_field_keys())
        if defaults:
            return defaults
        return [
            "inv$generationToday",
            "inv$loadTody",
            "inv$purchaseToday",
            "inv$sellingToday",
            "inv$chargeToday",
            "inv$dischargeToday",
        ]

    def _energy_settings(self) -> EnergyAccumulatorSettings:
        return EnergyAccumulatorSettings(
            enable_initial_backfill=bool(
                self.options.get(OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL, False)
            ),
            correction_tolerance_kwh=float(
                self.options.get(OPTION_ENERGY_CORRECTION_TOLERANCE_KWH, 0.02)
            ),
            reset_near_zero_threshold_kwh=float(
                self.options.get(OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH, 0.05)
            ),
        )

    def _normalize_field_key(self, key: str) -> str:
        return re.sub(r"[^a-z0-9]", "", key.lower())

    def _extract_source_value(self, field_list: list[dict[str, Any]], wanted_key: str) -> Any:
        for item in field_list:
            if item.get("key") == wanted_key:
                return item.get("value")

        wanted_normalized = self._normalize_field_key(wanted_key)
        for item in field_list:
            raw_key = item.get("key")
            if not isinstance(raw_key, str):
                continue
            if self._normalize_field_key(raw_key) == wanted_normalized:
                return item.get("value")

        return None

    def get_stored_accumulator_total(self, inverter_id: str, field_key: str) -> float | None:
        inverter_payload = self.data.get("inverters", {}).get(inverter_id, {})
        device_sn = str(inverter_payload.get("device", {}).get("deviceSn") or inverter_id)
        storage_key = make_accumulator_key(self.entry.entry_id, device_sn, field_key)
        if not self._accumulator_store.has(storage_key):
            return None
        return float(self._accumulator_store.get(storage_key).total)

    async def _apply_lifetime_energy_accumulators(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._lifetime_energy_enabled():
            return payload

        await self._accumulator_store.async_load()
        settings = self._energy_settings()
        now = datetime.now(tz=UTC)
        configured_fields = self._lifetime_energy_fields()

        for inverter_id, inverter_payload in payload.get("inverters", {}).items():
            device = inverter_payload.get("device", {})
            realtime = inverter_payload.get("realtime", {})
            field_list = realtime.get("fieldList", [])

            device_sn = str(device.get("deviceSn") or inverter_id)
            source_timestamp = self._safe_int(realtime.get("updateTime"))
            timezone_name = realtime.get("timezone")
            accumulator_map: dict[str, dict[str, Any]] = {}

            for field_key in configured_fields:
                storage_key = make_accumulator_key(self.entry.entry_id, device_sn, field_key)
                record = self._accumulator_store.get(storage_key)
                raw_source_value = self._extract_source_value(field_list, field_key)
                next_record, snapshot = update_energy_accumulator(
                    record=record,
                    source_field=field_key,
                    new_daily_value=raw_source_value,
                    source_timestamp=source_timestamp,
                    timezone_name=str(timezone_name) if timezone_name is not None else None,
                    settings=settings,
                    now=now,
                    accumulator_key=storage_key,
                    device_sn=device_sn,
                )

                self._accumulator_store.set(storage_key, next_record)
                self.logger.debug(
                    "Accumulator wiring: key=%s device_sn=%s field_key=%s raw_value=%r "
                    "source_timestamp=%s timezone=%s before_total=%.6f before_last_daily=%r "
                    "after_total=%.6f after_last_daily=%r source_available=%s warning=%s",
                    storage_key,
                    device_sn,
                    field_key,
                    raw_source_value,
                    source_timestamp,
                    timezone_name,
                    record.total,
                    record.last_daily_value,
                    snapshot.total,
                    snapshot.last_daily_value,
                    snapshot.source_available,
                    snapshot.accumulator_warning,
                )
                accumulator_map[field_key] = {
                    "total": next_record.total,
                    "source_field": snapshot.source_field,
                    "source_daily_value": snapshot.source_daily_value,
                    "source_available": snapshot.source_available,
                    "last_daily_value": snapshot.last_daily_value,
                    "last_reset_detected_at": snapshot.last_reset_detected_at,
                    "last_source_timestamp": snapshot.last_source_timestamp,
                    "device_timezone": snapshot.device_timezone,
                    "accumulator_initialized": snapshot.accumulator_initialized,
                    "synthetic_total": snapshot.synthetic_total,
                    "last_correction_ignored": snapshot.last_correction_ignored,
                    "accumulator_warning": snapshot.accumulator_warning,
                }

            inverter_payload["energy_accumulators"] = accumulator_map

        await self._accumulator_store.async_save_if_dirty()
        return payload

    def _safe_int(self, value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _alarm_window_seconds(self) -> int:
        if not self._alarm_bootstrapped:
            return int(self.options.get(OPTION_ALARM_HISTORY_DAYS, 7)) * 24 * 60 * 60
        return int(self.options.get(OPTION_ALARM_POLL_WINDOW_HOURS, 48)) * 60 * 60

    def _event_bus_enabled(self) -> bool:
        return bool(self.options.get(OPTION_ENABLE_ALARM_EVENTS, True))

    def _notifications_enabled(self) -> bool:
        return bool(self.options.get(OPTION_ENABLE_ALARM_NOTIFICATIONS, False))

    def _notify_levels(self) -> set[str]:
        raw = self.options.get(OPTION_NOTIFY_ALARM_LEVELS, ["fault"])
        return {str(level) for level in raw if str(level)}

    def _max_alarm_attribute_items(self) -> int:
        return max(1, int(self.options.get(OPTION_MAX_ALARM_ATTRIBUTE_ITEMS, 10)))

    def _device_registry_id(self, inverter_id: str) -> str | None:
        registry = dr.async_get(self.hass)
        entry = registry.async_get_device(identifiers={(DOMAIN, inverter_id)})
        if entry is None:
            return None
        return entry.id

    def _fetch_alarm_rows(
        self,
        device_sn: str,
        start_timestamp: int,
        end_timestamp: int,
    ) -> list[Any]:
        page = 1
        page_size = 50
        rows: list[Any] = []

        while True:
            page_data = self.client.get_device_alarms(
                device_sn=device_sn,
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                page=page,
                page_size=page_size,
            )
            rows.extend(page_data.rows)
            total = self._safe_int(page_data.total)
            if not page_data.rows:
                break
            if total is not None and len(rows) >= total:
                break
            if len(page_data.rows) < page_size:
                break
            page += 1

        return rows

    def _make_transition_event(
        self,
        *,
        event_type: str,
        inverter_id: str,
        device: dict[str, Any],
        record: dict[str, Any],
    ) -> dict[str, Any]:
        self._alarm_event_seq += 1
        event_data = {
            "seq": self._alarm_event_seq,
            "device_id": self._device_registry_id(inverter_id),
            "device_sn": device.get("deviceSn") or inverter_id,
            "inverter_name": device.get("deviceName") or device.get("deviceSn") or inverter_id,
            "event_type": event_type,
            "alarm_code": record["alarm_code"],
            "alarm_fault_num": record["alarm_fault_num"],
            "alarm_name": record["alarm_name"],
            "alarm_level": record["alarm_level"],
            "alarm_level_name": record["alarm_level_name"],
            "status": record["status"],
            "status_name": record["status_name"],
            "trigger_time": record["trigger_time"],
            "resolve_time": record["resolve_time"],
            "is_known_alarm_code": record["is_known_alarm_code"],
            "raw_alarm_code": record["raw_alarm_code"],
        }
        if record.get("solution"):
            event_data["solution"] = record["solution"]
        return event_data

    def _publish_live_alarm_event(self, event_data: dict[str, Any]) -> None:
        if self._event_bus_enabled():
            self.hass.bus.async_fire("sofarcloud_alarm", event_data)

        if not self._notifications_enabled():
            return
        if event_data.get("event_type") != "raised":
            return
        if event_data.get("alarm_level_name") not in self._notify_levels():
            return

        title = f"SofarCloud alarm: {event_data.get('inverter_name', 'inverter')}"
        message = (
            f"{event_data.get('alarm_name')} ({event_data.get('alarm_code')})\n"
            f"Level: {event_data.get('alarm_level_name')}\n"
            f"Trigger time: {event_data.get('trigger_time')}"
        )
        solution = event_data.get("solution")
        if solution:
            message += f"\nSolution: {solution}"
        notification_id = (
            f"sofarcloud_alarm_{event_data.get('device_sn')}_{event_data.get('alarm_code')}_{event_data.get('trigger_time')}"
        )
        persistent_notification.async_create(
            self.hass,
            message,
            title,
            notification_id=notification_id.replace("|", "_")[:255],
        )

    def _build_alarm_summary(
        self,
        *,
        inverter_id: str,
        device: dict[str, Any],
        rows: list[Any],
    ) -> Dict[str, Any]:
        device_sn = str(device.get("deviceSn") or inverter_id)
        records = self._alarm_records.setdefault(device_sn, {})
        previous_records = dict(records)
        next_records = dict(records)
        current_events: list[dict[str, Any]] = []
        backfill = not self._alarm_bootstrapped

        for row in rows:
            alarm_code = getattr(row, "alarmCode", None)
            alarm_fault_num = getattr(row, "alarmFaultNum", None)
            trigger_time = getattr(row, "triggerTime", None)
            resolve_time = getattr(row, "resolveTime", None)
            key = make_alarm_key(device_sn, alarm_code, alarm_fault_num, trigger_time)

            metadata = get_alarm_metadata(alarm_code or "", alarm_fault_num)
            alarm_level_name = normalize_alarm_level(getattr(row, "alarmLevel", None))
            status_name = normalize_alarm_status(getattr(row, "status", None), resolve_time)
            record = {
                "key": key,
                "device_sn": device_sn,
                "raw_alarm_code": alarm_code,
                "alarm_code": metadata.code,
                "alarm_fault_num": metadata.fault_num,
                "alarm_name": metadata.name,
                "solution": metadata.solution,
                "is_known_alarm_code": metadata.is_known,
                "alarm_level": getattr(row, "alarmLevel", None),
                "alarm_level_name": alarm_level_name,
                "status": getattr(row, "status", None),
                "status_name": status_name,
                "trigger_time": trigger_time,
                "resolve_time": resolve_time,
                "active": status_name == "happening",
            }

            next_records[key] = prefer_alarm_record(next_records.get(key), record)

        if not backfill:
            for key, current_record in next_records.items():
                previous = previous_records.get(key)
                event_type = alarm_transition_event_type(previous, current_record, backfill=backfill)
                if event_type is None:
                    continue
                event_data = self._make_transition_event(
                    event_type=event_type,
                    inverter_id=inverter_id,
                    device=device,
                    record=current_record,
                )
                current_events.append(event_data)
                self._publish_live_alarm_event(event_data)

        records.clear()
        records.update(next_records)

        active_records = [record for record in records.values() if record["active"]]
        active_records.sort(key=lambda record: self._safe_int(record.get("trigger_time")) or 0, reverse=True)
        highest_alarm_level_name = "unknown"
        if active_records:
            highest_alarm_level_name = max(
                (record["alarm_level_name"] for record in active_records),
                key=alarm_level_rank,
            )

        latest_alarm = active_records[0] if active_records else None
        max_items = self._max_alarm_attribute_items()
        active_attr = []
        for record in cap_alarm_attribute_items(active_records, max_items):
            item = {
                "alarm_code": record["alarm_code"],
                "alarm_fault_num": record["alarm_fault_num"],
                "alarm_name": record["alarm_name"],
                "alarm_level": record["alarm_level"],
                "alarm_level_name": record["alarm_level_name"],
                "status": record["status"],
                "status_name": record["status_name"],
                "trigger_time": record["trigger_time"],
                "resolve_time": record["resolve_time"],
                "is_known_alarm_code": record["is_known_alarm_code"],
                "raw_alarm_code": record["raw_alarm_code"],
            }
            if record.get("solution"):
                item["solution"] = record["solution"]
            active_attr.append(item)

        self._last_alarm_events[device_sn] = current_events
        return {
            "device_sn": device_sn,
            "active_alarm_count": len(active_records),
            "highest_alarm_level": highest_alarm_level_name,
            "highest_alarm_level_name": highest_alarm_level_name,
            "latest_alarm_code": latest_alarm["alarm_code"] if latest_alarm else None,
            "latest_alarm_name": latest_alarm["alarm_name"] if latest_alarm else None,
            "latest_trigger_time": latest_alarm["trigger_time"] if latest_alarm else None,
            "active_alarms": active_attr,
            "alarm_records": list(records.values()),
            "alarm_events": current_events,
            "alarm_event_seq": current_events[-1]["seq"] if current_events else None,
            "last_poll_backfill": backfill,
        }

    def _fetch_update_payload_sync(self) -> Dict[str, Any]:
        device_page = self.client.list_devices(page=1, page_size=100)

        rows = [row.model_dump(exclude_none=True) for row in device_page.rows]
        inverters = [row for row in rows if int(row.get("deviceType", -1)) == INVERTER_DEVICE_TYPE]

        per_device: Dict[str, Dict[str, Any]] = {}
        for device in inverters:
            device_sn = device.get("deviceSn")
            device_id = device.get("deviceId")
            unique_device_id = str(device_sn or device_id)
            if not unique_device_id:
                continue

            realtime_data: Dict[str, Any]
            if device_sn:
                try:
                    realtime = self.client.get_device_realtime(str(device_sn))
                    realtime_data = realtime.model_dump(exclude_none=True)
                except (SofarCloudRateLimitError, SofarCloudAPIError) as err:
                    realtime_data = {"error": "api_error", "message": str(err)}
                except Exception:
                    realtime_data = {"error": "unknown"}
            else:
                realtime_data = {"error": "missing_device_sn"}

            alarm_summary: Dict[str, Any] = {
                "device_sn": device_sn,
                "active_alarm_count": 0,
                "highest_alarm_level": "unknown",
                "highest_alarm_level_name": "unknown",
                "latest_alarm_code": None,
                "latest_alarm_name": None,
                "latest_trigger_time": None,
                "active_alarms": [],
                "alarm_records": [],
                "alarm_events": [],
                "alarm_event_seq": None,
                "last_poll_backfill": not self._alarm_bootstrapped,
            }

            if device_sn:
                try:
                    now = self._safe_int(self._clock()) or 0
                    rows = self._fetch_alarm_rows(
                        str(device_sn),
                        start_timestamp=max(0, now - self._alarm_window_seconds()),
                        end_timestamp=now,
                    )
                    alarm_summary = self._build_alarm_summary(
                        inverter_id=unique_device_id,
                        device=device,
                        rows=rows,
                    )
                except (SofarCloudRateLimitError, SofarCloudAPIError) as err:
                    alarm_summary = {**alarm_summary, "alarm_error": str(err)}
                except Exception as err:
                    alarm_summary = {**alarm_summary, "alarm_error": str(err)}

            per_device[unique_device_id] = {
                "device": device,
                "realtime": realtime_data,
                "alarms": alarm_summary,
            }
            if self.options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False):
                if not device_sn:
                    per_device[unique_device_id]["work_mode_error"] = "Missing device serial number"
                else:
                    try:
                        result, started_at = self._work_mode_reader.read(str(device_sn))
                        per_device[unique_device_id]["work_mode"] = {
                            "mode": result.mode,
                            "params": (
                                result.params.model_dump(exclude_none=True)
                                if result.params is not None else None
                            ),
                            "read_at": datetime.now(tz=UTC).isoformat(),
                            "read_started_monotonic": started_at,
                        }
                    except (SofarCloudAuthError, SofarCloudRateLimitError, SofarCloudAPIError) as err:
                        self.logger.warning("Unable to read work mode for %s: %s", device_sn, err)
                        per_device[unique_device_id]["work_mode_error"] = str(err)

        counts = Counter(str(row.get("deviceType", "unknown")) for row in rows)
        self._alarm_bootstrapped = True

        return {
            "devices": rows,
            "inverters": per_device,
            "device_type_counts": dict(counts),
            "last_update_success": True,
            "last_update_error": None,
        }

    def _apply_work_mode_reads(self, payload: dict[str, Any]) -> None:
        for inverter_id, inverter in payload.get("inverters", {}).items():
            observed = inverter.get("work_mode")
            if observed is not None:
                self._work_mode_observations[inverter_id] = observed
                self._work_mode_params_store.set_device_mode(
                    self.entry.entry_id, inverter_id, observed["mode"], observed["params"]
                )
            elif "work_mode_error" in inverter:
                inverter["work_mode"] = self._work_mode_observations.get(inverter_id)

    async def _async_update_data(self) -> Dict[str, Any]:
        try:
            payload = await self.hass.async_add_executor_job(self._fetch_update_payload_sync)
            payload = await self._apply_lifetime_energy_accumulators(payload)
            self._apply_work_mode_reads(payload)
            return payload
        except SofarCloudAuthError as err:
            raise ConfigEntryAuthFailed("Authentication failed") from err
        except SofarCloudRateLimitError as err:
            raise UpdateFailed("Rate limited") from err
        except SofarCloudAPIError as err:
            raise UpdateFailed("Cannot fetch device list") from err
        except Exception as err:
            raise UpdateFailed("Unexpected error while fetching device list") from err
