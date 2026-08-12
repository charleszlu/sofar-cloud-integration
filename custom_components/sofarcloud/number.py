from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, OPTION_ENABLE_WORK_MODE_CONTROL
from .coordinator import SofarCloudDataUpdateCoordinator
from .work_mode_params import SofarCloudWorkModeParamsStore

_LOGGER = logging.getLogger(__name__)


class _WorkModeParamNumber(CoordinatorEntity[SofarCloudDataUpdateCoordinator], NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = True
    # subclasses set: _mode, _param_path (tuple of keys into the raw dict)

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

    def _get_raw_value(self) -> float | None:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode)
        if not isinstance(raw, dict):
            return None
        node = raw
        for key in self._param_path:
            node = node.get(key) if isinstance(node, dict) else None
        try:
            return float(node)
        except (TypeError, ValueError):
            return None

    def _set_raw_value(self, value: float) -> None:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode) or {}
        # Navigate/create nested keys.
        node = raw
        for key in self._param_path[:-1]:
            node = node.setdefault(key, {})
        node[self._param_path[-1]] = int(value)
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)

    @property
    def native_value(self) -> float | None:
        return self._get_raw_value()

    async def async_set_native_value(self, value: float) -> None:
        self._set_raw_value(value)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


# ── Mode 3: Passive ────────────────────────────────────────────────────────

class SofarCloudPassiveChargePowerNumber(_WorkModeParamNumber):
    _mode = 3
    _param_path = ("passive", "chargePower")
    _attr_native_min_value = 0
    _attr_native_max_value = 30000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "W"

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_passive_charge_power", "Work Mode – Passive charge power")


# ── Mode 4: Peak shaving ────────────────────────────────────────────────────

class SofarCloudPeakShavingLimitNumber(_WorkModeParamNumber):
    _mode = 4
    _param_path = ("peakShaving", "purchasePowerLimit")
    _attr_native_min_value = 0
    _attr_native_max_value = 100000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "W"

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_peak_shaving_limit", "Work Mode – Peak shaving purchase power limit")


# ── Mode 5: Off-grid ────────────────────────────────────────────────────────

class SofarCloudOffGridGeneratorMaxPowerNumber(_WorkModeParamNumber):
    _mode = 5
    _param_path = ("offGrid", "generatorMaxPower")
    _attr_native_min_value = 0
    _attr_native_max_value = 1000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "kW"

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_off_grid_generator_max_power", "Work Mode – Off-grid generator max power")


class SofarCloudOffGridGridMaxPowerNumber(_WorkModeParamNumber):
    _mode = 5
    _param_path = ("offGrid", "gridMaxPower")
    _attr_native_min_value = 0
    _attr_native_max_value = 1000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "kW"

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_off_grid_grid_max_power", "Work Mode – Off-grid grid max power")


# ── Mode 6: Generator ──────────────────────────────────────────────────────

class SofarCloudGeneratorMaxPowerNumber(_WorkModeParamNumber):
    _mode = 6
    _param_path = ("generator", "maxPower")
    _attr_native_min_value = 0
    _attr_native_max_value = 1000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "kW"

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_generator_max_power", "Work Mode – Generator max power")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    options = data["options"]
    if not bool(options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False)):
        from . import remove_control_entities
        remove_control_entities(hass, entry.entry_id, "number")
        return

    # Power/kW entities moved to text platform; clean up any stale number registrations.
    from . import remove_control_entities
    remove_control_entities(hass, entry.entry_id, "number")

    coordinator: SofarCloudDataUpdateCoordinator = data["coordinator"]
    store: SofarCloudWorkModeParamsStore = data["work_mode_params_store"]

    from .work_mode_rules import NumberEntity as _NE, tou_timing_entities_for_platform
    inverters = coordinator.data.get("inverters", {})
    entities = tou_timing_entities_for_platform(_NE, coordinator, entry, inverters, store)
    async_add_entities(entities)
