"""Work mode validation and HA service/select entity for SofarCloud inverters."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.components.select import SelectEntity

from .const import (
    DOMAIN,
    MANUFACTURER,
    OPTION_ENABLE_WORK_MODE_CONTROL,
)
from .coordinator import SofarCloudDataUpdateCoordinator
from .core.definitions import describe_energy_storage_work_mode, parse_energy_storage_work_mode
from .core.enums import (
    ChargeSource,
    EnergyStorageWorkMode,
    PassiveModeType,
    RuleEnableState,
)
from .core.exceptions import SofarCloudAPIError, SofarCloudAuthError, SofarCloudRateLimitError
from .core.models import (
    EnergyStorageParams,
    EnergyStorageSetRequest,
    GeneratorParams,
    OffGridParams,
    PassiveModeParams,
    PeakShavingParams,
    TimingRule,
    TimeOfUseRule,
)
from .work_mode_params import SofarCloudWorkModeParamsStore, has_configured_rules

_LOGGER = logging.getLogger(__name__)

_TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_DATE_RE = re.compile(r"^(0[1-9]|1[0-2])-[0-3][0-9]$")

# Required by the API; callers may override via service/callback_url.
DEFAULT_CALLBACK_URL = "https://localhost/"

# Modes that can be commanded with no extra params required.
_SIMPLE_MODES = {EnergyStorageWorkMode.SELF_CONSUMPTION}

# Human-readable option labels in UI order — Feed-in priority intentionally absent.
WORK_MODE_SELECT_OPTIONS = [
    describe_energy_storage_work_mode(m) for m in range(7)
]

# Friendly hint per mode shown when the required parameters haven't been set yet.
_MODE_PARAMS_HINT: dict[int, str] = {
    1: ("'Time of use' needs schedule rules. "
        "Set at least one TOU Rule entity's Start time and End time (e.g. 'TOU Rule 1 – Start time')."),
    2: ("'Timing' needs schedule rules. "
        "Set at least one Timing Rule entity's Charge/discharge mode (not Disabled), "
        "then set the relevant start/end times."),
    3: ("'Passive' needs a type. Set 'Work Mode – Passive type' (Charge / Discharge / Idle)."),
    4: ("'Peak shaving' needs a power limit. Set 'Work Mode – Peak shaving purchase power limit'."),
    5: ("'Off-grid' needs a charge source. Set 'Work Mode – Off-grid charge source'."),
    6: ("'Generator' needs a max power value. Set 'Work Mode – Generator max power'."),
}


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _require_time(value: Any, field: str) -> str:
    if not _TIME_RE.match(str(value)):
        raise ServiceValidationError(f"{field} must be HH:MM, got {value!r}")
    return str(value)


def _require_date(value: Any, field: str) -> str:
    if not _DATE_RE.match(str(value)):
        raise ServiceValidationError(f"{field} must be MM-dd, got {value!r}")
    return str(value)


def _require_non_negative_int(value: Any, field: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise ServiceValidationError(f"{field} must be an integer, got {value!r}")
    if v < 0:
        raise ServiceValidationError(f"{field} must be non-negative, got {v}")
    return v


def _require_enable_flag(value: Any, field: str) -> int:
    v = _require_non_negative_int(value, field)
    if v not in (0, 1):
        raise ServiceValidationError(f"{field} must be 0 or 1, got {v}")
    return v


def _validate_tou_rule(raw: Any) -> TimeOfUseRule:
    if not isinstance(raw, dict):
        raise ServiceValidationError(f"Time-of-use rule must be a dict, got {type(raw).__name__}")
    rule_no = raw.get("ruleNo")
    if rule_no not in (0, 1, 2, 3):
        raise ServiceValidationError(f"ruleNo must be 0-3, got {rule_no!r}")
    kwargs: dict[str, Any] = {"ruleNo": rule_no}
    if "enable" in raw:
        kwargs["enable"] = _require_enable_flag(raw["enable"], "enable")
    if "startTime" in raw:
        kwargs["startTime"] = _require_time(raw["startTime"], "startTime")
    if "endTime" in raw:
        kwargs["endTime"] = _require_time(raw["endTime"], "endTime")
    if "stopSoc" in raw:
        soc = int(raw["stopSoc"])
        if not (30 <= soc <= 100):
            raise ServiceValidationError(f"stopSoc must be 30-100, got {soc}")
        kwargs["stopSoc"] = soc
    if "chargePower" in raw:
        kwargs["chargePower"] = _require_non_negative_int(raw["chargePower"], "chargePower")
    if "ruleStartDate" in raw:
        kwargs["ruleStartDate"] = _require_date(raw["ruleStartDate"], "ruleStartDate")
    if "ruleEndDate" in raw:
        kwargs["ruleEndDate"] = _require_date(raw["ruleEndDate"], "ruleEndDate")
    if "weekDay" in raw:
        days = raw["weekDay"]
        if not isinstance(days, list) or not all(isinstance(d, int) and 1 <= d <= 7 for d in days):
            raise ServiceValidationError(f"weekDay must be a list of integers 1-7, got {days!r}")
        kwargs["weekDay"] = days
    return TimeOfUseRule(**kwargs)


def _validate_timing_rule(raw: Any) -> TimingRule:
    if not isinstance(raw, dict):
        raise ServiceValidationError(f"Timing rule must be a dict, got {type(raw).__name__}")
    rule_no = raw.get("ruleNo")
    if rule_no not in (0, 1, 2, 3):
        raise ServiceValidationError(f"ruleNo must be 0-3, got {rule_no!r}")
    kwargs: dict[str, Any] = {"ruleNo": rule_no}
    for flag in ("chargeEnable", "disChargeEnable"):
        if flag in raw:
            kwargs[flag] = _require_enable_flag(raw[flag], flag)
    for t in ("chargeStartTime", "chargeEndTime", "dischargeStartTime", "dischargeEndTime"):
        if t in raw:
            kwargs[t] = _require_time(raw[t], t)
    for p in ("chargePower", "dischargePower"):
        if p in raw:
            kwargs[p] = _require_non_negative_int(raw[p], p)
    return TimingRule(**kwargs)


def validate_and_build_params(mode: int, raw_params: dict[str, Any] | None) -> EnergyStorageParams | None:
    """Validate mode-specific params and return a typed EnergyStorageParams or None."""
    if mode == EnergyStorageWorkMode.SELF_CONSUMPTION:
        return None

    if raw_params is None:
        raise ServiceValidationError(
            f"Mode {describe_energy_storage_work_mode(mode)!r} requires params but none were provided. "
            "Use the sofarcloud.set_work_mode service with the params field."
        )

    if mode == EnergyStorageWorkMode.TIME_OF_USE:
        all_rules = raw_params.get("timeOfUse", [])
        active = [r for r in all_rules if isinstance(r, dict) and r.get("enable") == 1]
        if not active:
            raise ServiceValidationError(
                "No TOU rules are enabled. Set at least one rule's 'Active status' to Enabled."
            )
        return EnergyStorageParams(timeOfUse=[_validate_tou_rule(r) for r in active])

    if mode == EnergyStorageWorkMode.TIMING:
        rules_raw = raw_params.get("timing")
        if not isinstance(rules_raw, list) or not rules_raw:
            raise ServiceValidationError("timing must be a non-empty list of rule objects")
        return EnergyStorageParams(timing=[_validate_timing_rule(r) for r in rules_raw])

    if mode == EnergyStorageWorkMode.PASSIVE:
        p = raw_params.get("passive", {})
        passive_type = p.get("type")
        if passive_type not in (1, 2, 3):
            raise ServiceValidationError(f"passive.type must be 1 (charge), 2 (discharge), or 3 (idle), got {passive_type!r}")
        kwargs: dict[str, Any] = {"type": passive_type}
        if "chargePower" in p:
            kwargs["chargePower"] = _require_non_negative_int(p["chargePower"], "passive.chargePower")
        return EnergyStorageParams(passive=PassiveModeParams(**kwargs))

    if mode == EnergyStorageWorkMode.PEAK_SHAVING:
        p = raw_params.get("peakShaving", {})
        if "purchasePowerLimit" not in p:
            raise ServiceValidationError("peakShaving.purchasePowerLimit is required")
        return EnergyStorageParams(
            peakShaving=PeakShavingParams(
                purchasePowerLimit=_require_non_negative_int(p["purchasePowerLimit"], "purchasePowerLimit")
            )
        )

    if mode == EnergyStorageWorkMode.OFF_GRID:
        p = raw_params.get("offGrid", {})
        charge_source = p.get("chargeSource")
        if charge_source not in (0, 1):
            raise ServiceValidationError(f"offGrid.chargeSource must be 0 or 1, got {charge_source!r}")
        kwargs = {"chargeSource": charge_source}
        for field in ("generatorMaxPower", "gridMaxPower"):
            if field in p:
                kwargs[field] = _require_non_negative_int(p[field], f"offGrid.{field}")
        return EnergyStorageParams(offGrid=OffGridParams(**kwargs))

    if mode == EnergyStorageWorkMode.GENERATOR:
        p = raw_params.get("generator", {})
        if "maxPower" not in p:
            raise ServiceValidationError("generator.maxPower is required")
        return EnergyStorageParams(
            generator=GeneratorParams(maxPower=_require_non_negative_int(p["maxPower"], "generator.maxPower"))
        )

    raise ServiceValidationError(f"Unknown work mode: {mode}")


# ---------------------------------------------------------------------------
# Select entity
# ---------------------------------------------------------------------------

class SofarCloudWorkModeSelect(CoordinatorEntity[SofarCloudDataUpdateCoordinator], SelectEntity):
    """Select entity showing the observed or pending work mode."""

    _attr_entity_registry_enabled_default = True
    _attr_has_entity_name = True
    _attr_options = WORK_MODE_SELECT_OPTIONS

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        entry: ConfigEntry,
        inverter_id: str,
        store: SofarCloudWorkModeParamsStore,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._store = store
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_work_mode"
        self._attr_name = "Work Mode"
        self._last_commanded_mode: str | None = None
        self._last_command_request_id: str | None = None
        self._last_command_time: str | None = None
        self._last_command_accepted_monotonic: float | None = None

    @property
    def _inverter_payload(self) -> dict[str, Any] | None:
        return self.coordinator.data.get("inverters", {}).get(self._inverter_id)

    @property
    def device_info(self) -> DeviceInfo:
        inverter = self._inverter_payload or {}
        device = inverter.get("device", {})
        return DeviceInfo(
            identifiers={(DOMAIN, self._inverter_id)},
            manufacturer=MANUFACTURER,
            model=device.get("deviceModelName") or device.get("deviceModel"),
            name=device.get("deviceName") or device.get("deviceSn") or self._inverter_id,
            serial_number=device.get("deviceSn"),
        )

    @property
    def available(self) -> bool:
        return self._inverter_payload is not None

    def _mode_is_pending(self, observed: dict[str, Any] | None) -> bool:
        if self._last_command_accepted_monotonic is None:
            return False
        return observed is None or observed.get("read_started_monotonic", 0) <= (
            self._last_command_accepted_monotonic
        )

    @property
    def current_option(self) -> str | None:
        observed = (self._inverter_payload or {}).get("work_mode")
        if self._mode_is_pending(observed):
            return self._last_commanded_mode
        if observed is None:
            return None
        return describe_energy_storage_work_mode(observed["mode"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        payload = self._inverter_payload or {}
        observed = payload.get("work_mode")
        error = payload.get("work_mode_error")
        stale = error is not None or not self.coordinator.last_update_success
        if self._mode_is_pending(observed):
            source = "pending"
        else:
            source = "unknown" if observed is None else ("stale" if stale else "device")
        params_source = None
        if observed is not None:
            if self._store.has_mode_draft(self._entry.entry_id, self._inverter_id, observed["mode"]):
                params_source = "draft"
            elif observed["params"] is not None:
                params_source = "device"
        return {
            "mode_state_source": source,
            "last_read_mode": (
                describe_energy_storage_work_mode(observed["mode"]) if observed else None
            ),
            "mode_last_read_time": observed["read_at"] if observed else None,
            "mode_read_error": error,
            "read_params": observed["params"] if observed else None,
            "params_source": params_source,
            "last_commanded_mode": self._last_commanded_mode,
            "last_command_request_id": self._last_command_request_id,
            "last_command_time": self._last_command_time,
            "supported_modes": WORK_MODE_SELECT_OPTIONS,
            "feed_in_priority_supported": False,
        }

    async def async_select_option(self, option: str) -> None:
        try:
            mode = parse_energy_storage_work_mode(option)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

        params: EnergyStorageParams | None = None
        if mode not in _SIMPLE_MODES:
            raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, mode)
            # For array-based modes, reject if no rules contain any real fields.
            if mode in (EnergyStorageWorkMode.TIME_OF_USE, EnergyStorageWorkMode.TIMING):
                array_key = "timeOfUse" if mode == EnergyStorageWorkMode.TIME_OF_USE else "timing"
                if not has_configured_rules(raw, array_key):
                    raw = None
            elif not raw:
                raw = None
            if raw is None:
                hint = _MODE_PARAMS_HINT.get(mode, "Set the required parameter entities first.")
                raise HomeAssistantError(hint)
            try:
                params = validate_and_build_params(mode, raw)
            except ServiceValidationError as err:
                raise HomeAssistantError(f"Stored parameters are invalid: {err}") from err

        await self._async_send_work_mode(mode, params=params, callback_url=None)

    async def _async_send_work_mode(
        self,
        mode: int,
        params: EnergyStorageParams | None,
        callback_url: str | None,
    ) -> str | None:
        payload = self._inverter_payload
        if payload is None:
            raise HomeAssistantError("Inverter not available")

        device_sn = payload.get("device", {}).get("deviceSn")
        if not device_sn:
            raise HomeAssistantError("Cannot determine device serial number")

        request = EnergyStorageSetRequest(
            deviceSn=str(device_sn),
            mode=mode,
            callBackUrl=callback_url or DEFAULT_CALLBACK_URL,
            params=params,
        )

        client = self.coordinator.client
        try:
            response = await self.hass.async_add_executor_job(
                client.set_energy_storage_mode, request
            )
        except (SofarCloudAuthError, SofarCloudRateLimitError, SofarCloudAPIError) as err:
            raise HomeAssistantError(f"Work mode command failed: {err}") from err
        except Exception as err:
            raise HomeAssistantError("Unexpected error sending work mode command") from err

        request_id = None
        if isinstance(response, dict):
            data = response.get("data") or {}
            if isinstance(data, dict):
                request_id = data.get("requestId")
            if request_id is None:
                request_id = response.get("requestId")

        self._last_commanded_mode = describe_energy_storage_work_mode(mode)
        self._last_command_accepted_monotonic = monotonic()
        self._last_command_request_id = str(request_id) if request_id is not None else None
        self._last_command_time = datetime.now(tz=timezone.utc).isoformat()

        # Persist params so the dropdown can reuse them next time.
        if params is not None:
            self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, mode, params.model_dump(exclude_none=True))
            await self._store.async_save_if_dirty()

        self.async_write_ha_state()

        _LOGGER.debug(
            "Work mode command sent: device_sn=%s mode=%s (%s) request_id=%s",
            device_sn,
            mode,
            self._last_commanded_mode,
            self._last_command_request_id,
        )
        return self._last_command_request_id


# ---------------------------------------------------------------------------
# HA service registration
# ---------------------------------------------------------------------------

SERVICE_SET_WORK_MODE = "set_work_mode"


async def async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_SET_WORK_MODE):
        return

    async def _handle_set_work_mode(call: ServiceCall) -> None:
        entry_id: str | None = call.data.get("config_entry_id")
        device_id: str | None = call.data.get("device_id")
        device_sn: str | None = call.data.get("device_sn")
        mode_raw = call.data.get("mode")
        raw_params: dict[str, Any] | None = call.data.get("params")
        callback_url: str | None = call.data.get("callback_url")
        acknowledge: bool = bool(call.data.get("acknowledge_risk", False))

        # Resolve entry_id from the call context or device registry.
        resolved_entry_id = entry_id
        resolved_device_sn = device_sn

        if device_id and not resolved_device_sn:
            registry = dr.async_get(hass)
            device_entry = registry.async_get(device_id)
            if device_entry is None:
                raise ServiceValidationError(f"Device {device_id!r} not found in registry")
            for ident_domain, ident_value in device_entry.identifiers:
                if ident_domain == DOMAIN:
                    resolved_device_sn = ident_value
                    break
            if not resolved_entry_id and device_entry.config_entries:
                resolved_entry_id = next(iter(device_entry.config_entries))

        if not resolved_entry_id:
            entries = hass.config_entries.async_entries(DOMAIN)
            if len(entries) == 1:
                resolved_entry_id = entries[0].entry_id
            elif not entries:
                raise ServiceValidationError("No SofarCloud config entries found")
            else:
                raise ServiceValidationError(
                    "Multiple SofarCloud config entries found; specify config_entry_id or device_id"
                )

        entry_data = hass.data.get(DOMAIN, {}).get(resolved_entry_id)
        if entry_data is None:
            raise ServiceValidationError(f"SofarCloud config entry {resolved_entry_id!r} not loaded")

        options = entry_data.get("options", {})
        controls_enabled = bool(options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False))

        if not controls_enabled and not acknowledge:
            raise ServiceValidationError(
                "Inverter work mode control is disabled. Enable it in the integration options or "
                "pass acknowledge_risk: true in the service call."
            )

        # Resolve device_sn from coordinator data if not provided directly.
        coordinator: SofarCloudDataUpdateCoordinator = entry_data["coordinator"]
        store: SofarCloudWorkModeParamsStore = entry_data.get("work_mode_params_store")
        if not resolved_device_sn:
            inverters = coordinator.data.get("inverters", {})
            if len(inverters) == 1:
                inverter_id, inv_payload = next(iter(inverters.items()))
                resolved_device_sn = inv_payload.get("device", {}).get("deviceSn") or inverter_id
            else:
                raise ServiceValidationError(
                    "Multiple inverters found; specify device_id or device_sn"
                )

        try:
            mode = parse_energy_storage_work_mode(mode_raw)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

        params = validate_and_build_params(mode, raw_params)

        request = EnergyStorageSetRequest(
            deviceSn=str(resolved_device_sn),
            mode=mode,
            callBackUrl=callback_url or DEFAULT_CALLBACK_URL,
            params=params,
        )

        client = coordinator.client
        try:
            response = await hass.async_add_executor_job(client.set_energy_storage_mode, request)
        except (SofarCloudAuthError, SofarCloudRateLimitError, SofarCloudAPIError) as err:
            raise HomeAssistantError(f"Work mode command failed: {err}") from err
        except Exception as err:
            raise HomeAssistantError("Unexpected error sending work mode command") from err

        request_id = None
        trace_id = None
        if isinstance(response, dict):
            trace_id = response.get("traceId")
            data = response.get("data") or {}
            if isinstance(data, dict):
                request_id = data.get("requestId")
            if request_id is None:
                request_id = response.get("requestId")

        mode_label = describe_energy_storage_work_mode(mode)
        _LOGGER.info(
            "Work mode command accepted: device_sn=%s mode=%s (%s) request_id=%s trace_id=%s",
            resolved_device_sn,
            mode,
            mode_label,
            request_id,
            trace_id,
        )

        # Store params so the select dropdown can reuse them without re-specifying.
        if params is not None and store is not None:
            inverters = coordinator.data.get("inverters", {})
            inverter_id = next(
                (iid for iid, p in inverters.items()
                 if (p.get("device", {}).get("deviceSn") or iid) == resolved_device_sn),
                resolved_device_sn,
            )
            store.set_mode_raw(resolved_entry_id, inverter_id, mode, params.model_dump(exclude_none=True))
            await store.async_save_if_dirty()

        # Fire event with safe fields only — no secrets.
        hass.bus.async_fire(
            "sofarcloud_work_mode_command_sent",
            {
                "device_sn": resolved_device_sn,
                "mode": mode,
                "mode_label": mode_label,
                "request_id": str(request_id) if request_id is not None else None,
                "trace_id": trace_id,
            },
        )

    hass.services.async_register(DOMAIN, SERVICE_SET_WORK_MODE, _handle_set_work_mode)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Called from select platform setup; registers service and creates select entities."""
    await async_register_services(hass)

    options = hass.data[DOMAIN][entry.entry_id]["options"]
    if not bool(options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False)):
        return

    coordinator: SofarCloudDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    store: SofarCloudWorkModeParamsStore = hass.data[DOMAIN][entry.entry_id]["work_mode_params_store"]
    entities = [
        SofarCloudWorkModeSelect(coordinator, entry, inverter_id, store)
        for inverter_id in coordinator.data.get("inverters", {})
    ]
    async_add_entities(entities)
