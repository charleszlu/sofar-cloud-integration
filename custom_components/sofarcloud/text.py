from __future__ import annotations

import json
import logging
from typing import Any

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, OPTION_ENABLE_WORK_MODE_CONTROL
from .coordinator import SofarCloudDataUpdateCoordinator
from .work_mode import validate_and_build_params
from .work_mode_params import SofarCloudWorkModeParamsStore

_LOGGER = logging.getLogger(__name__)


class _WorkModeParamText(CoordinatorEntity[SofarCloudDataUpdateCoordinator], TextEntity):
    """Text entity for simple work-mode parameters (reads from Store via a key path)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = True
    _attr_has_entity_name = True
    _attr_native_min = 0
    _attr_native_max = 12
    _mode: int
    _param_path: tuple

    def __init__(self, coordinator, entry, inverter_id, store, uid_suffix, name):
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._store = store
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_{uid_suffix}"
        self._attr_name = name

    @property
    def available(self) -> bool:
        return True  # state comes from local Store

    @property
    def _inverter_payload(self):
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

    def _get_stored(self) -> Any:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode)
        if not isinstance(raw, dict):
            return None
        node = raw
        for key in self._param_path:
            node = node.get(key) if isinstance(node, dict) else None
        return node

    def _set_stored(self, value: int) -> None:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode) or {}
        node = raw
        for key in self._param_path[:-1]:
            node = node.setdefault(key, {})
        node[self._param_path[-1]] = value
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)

    def _clear_stored(self) -> None:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode) or {}
        node = raw
        for key in self._param_path[:-1]:
            if not isinstance(node, dict) or key not in node:
                return
            node = node[key]
        if isinstance(node, dict):
            node.pop(self._param_path[-1], None)
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)

    @property
    def native_value(self) -> str:
        v = self._get_stored()
        return str(int(v)) if v is not None else ""

    async def _async_set_int(self, value: str, min_val: int, max_val: int, unit: str) -> None:
        value = value.strip()
        if not value:
            self._clear_stored()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        try:
            v = int(value)
        except ValueError as err:
            raise ServiceValidationError(f"Must be an integer ({unit}), got {value!r}") from err
        if not (min_val <= v <= max_val):
            raise ServiceValidationError(f"Must be {min_val}–{max_val} {unit}, got {v}")
        self._set_stored(v)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


# ── Mode 3: Passive ─────────────────────────────────────────────────────────

class SofarCloudPassiveChargePowerText(_WorkModeParamText):
    _mode = 3
    _param_path = ("passive", "chargePower")
    _attr_native_max = 8

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_passive_charge_power",
                         "Work Mode \u2013 Passive charge power (W)")

    async def async_set_value(self, value: str) -> None:
        await self._async_set_int(value, 0, 30000, "W")


# ── Mode 4: Peak shaving ─────────────────────────────────────────────────────

class SofarCloudPeakShavingLimitText(_WorkModeParamText):
    _mode = 4
    _param_path = ("peakShaving", "purchasePowerLimit")
    _attr_native_max = 9

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_peak_shaving_limit",
                         "Work Mode \u2013 Peak shaving purchase power limit (W)")

    async def async_set_value(self, value: str) -> None:
        await self._async_set_int(value, 0, 100000, "W")


# ── Mode 5: Off-grid ──────────────────────────────────────────────────────────

class SofarCloudOffGridGeneratorMaxPowerText(_WorkModeParamText):
    _mode = 5
    _param_path = ("offGrid", "generatorMaxPower")

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_off_grid_generator_max_power",
                         "Work Mode \u2013 Off-grid generator max power (kW)")

    async def async_set_value(self, value: str) -> None:
        await self._async_set_int(value, 0, 1000, "kW")


class SofarCloudOffGridGridMaxPowerText(_WorkModeParamText):
    _mode = 5
    _param_path = ("offGrid", "gridMaxPower")

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_off_grid_grid_max_power",
                         "Work Mode \u2013 Off-grid grid max power (kW)")

    async def async_set_value(self, value: str) -> None:
        await self._async_set_int(value, 0, 1000, "kW")


# ── Mode 6: Generator ────────────────────────────────────────────────────────

class SofarCloudGeneratorMaxPowerText(_WorkModeParamText):
    _mode = 6
    _param_path = ("generator", "maxPower")

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_generator_max_power",
                         "Work Mode \u2013 Generator max power (kW)")

    async def async_set_value(self, value: str) -> None:
        await self._async_set_int(value, 0, 1000, "kW")

_MODE_1_EXAMPLE = json.dumps(
    {"timeOfUse": [{"ruleNo": 0, "enable": 1, "startTime": "00:00", "endTime": "10:00",
                    "stopSoc": 30, "chargePower": 1000, "ruleStartDate": "01-01",
                    "ruleEndDate": "12-31", "weekDay": [1, 2, 3, 4, 5, 6, 7]}]},
    separators=(",", ":"),
)
_MODE_2_EXAMPLE = json.dumps(
    {"timing": [{"ruleNo": 0, "chargeEnable": 1, "disChargeEnable": 0,
                 "chargeStartTime": "06:00", "chargeEndTime": "10:00",
                 "dischargeStartTime": "18:00", "dischargeEndTime": "22:00",
                 "chargePower": 2000, "dischargePower": 1500}]},
    separators=(",", ":"),
)


class _WorkModeParamTextBase(CoordinatorEntity[SofarCloudDataUpdateCoordinator], TextEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = True
    _attr_has_entity_name = True
    _attr_native_min = 2
    _attr_native_max = 4096
    _mode: int

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        entry: ConfigEntry,
        inverter_id: str,
        store: SofarCloudWorkModeParamsStore,
        uid_suffix: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._store = store
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_{uid_suffix}"
        self._attr_name = name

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
    def native_value(self) -> str:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode)
        if raw is None:
            return ""
        return json.dumps(raw, separators=(",", ":"))

    async def async_set_value(self, value: str) -> None:
        value = value.strip()
        if not value:
            return
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as err:
            raise ServiceValidationError(f"Invalid JSON: {err}") from err
        if not isinstance(parsed, dict):
            raise ServiceValidationError("Value must be a JSON object")
        # Validate by trying to build params.
        try:
            validate_and_build_params(self._mode, parsed)
        except ServiceValidationError:
            raise
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, parsed)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()
        _LOGGER.debug("Work mode %d params updated for %s", self._mode, self._inverter_id)


class SofarCloudTimeOfUseJsonText(_WorkModeParamTextBase):
    """JSON parameter store for Time of Use (mode 1) rules."""
    _mode = 1

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(
            coordinator, entry, inverter_id, store,
            uid_suffix="work_mode_params_tou",
            name="Work Mode – Time of Use params (JSON)",
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"example": _MODE_1_EXAMPLE}


class SofarCloudTimingJsonText(_WorkModeParamTextBase):
    """JSON parameter store for Timing (mode 2) rules."""
    _mode = 2

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(
            coordinator, entry, inverter_id, store,
            uid_suffix="work_mode_params_timing",
            name="Work Mode – Timing params (JSON)",
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"example": _MODE_2_EXAMPLE}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    options = data["options"]
    if not bool(options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False)):
        from . import remove_control_entities
        remove_control_entities(hass, entry.entry_id, "text")
        return

    from .work_mode_rules import TextEntity as _TE, tou_timing_entities_for_platform
    coordinator: SofarCloudDataUpdateCoordinator = data["coordinator"]
    store: SofarCloudWorkModeParamsStore = data["work_mode_params_store"]
    inverters = coordinator.data.get("inverters", {})

    entities = tou_timing_entities_for_platform(_TE, coordinator, entry, inverters, store)

    for inverter_id in inverters:
        entities.extend([
            SofarCloudPassiveChargePowerText(coordinator, entry, inverter_id, store),
            SofarCloudPeakShavingLimitText(coordinator, entry, inverter_id, store),
            SofarCloudOffGridGeneratorMaxPowerText(coordinator, entry, inverter_id, store),
            SofarCloudOffGridGridMaxPowerText(coordinator, entry, inverter_id, store),
            SofarCloudGeneratorMaxPowerText(coordinator, entry, inverter_id, store),
        ])

    async_add_entities(entities)
