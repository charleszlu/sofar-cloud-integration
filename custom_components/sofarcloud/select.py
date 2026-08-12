from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, OPTION_ENABLE_WORK_MODE_CONTROL
from .coordinator import SofarCloudDataUpdateCoordinator
from .work_mode import async_setup_entry as _work_mode_setup_entry
from .work_mode_params import SofarCloudWorkModeParamsStore

_LOGGER = logging.getLogger(__name__)


class _WorkModeParamSelect(CoordinatorEntity[SofarCloudDataUpdateCoordinator], SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = True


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
        self._attr_options = list(self._options_map.keys())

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

    def _get_stored_int(self) -> int | None:
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode)
        if not isinstance(raw, dict):
            return None
        node = raw
        for key in self._param_path:
            node = node.get(key) if isinstance(node, dict) else None
        try:
            return int(node)
        except (TypeError, ValueError):
            return None

    @property
    def current_option(self) -> str | None:
        stored = self._get_stored_int()
        # reverse lookup label from stored value
        for label, value in self._options_map.items():
            if value == stored:
                return label
        return None

    async def async_select_option(self, option: str) -> None:
        value = self._options_map.get(option)
        if value is None:
            return
        raw = self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode) or {}
        node = raw
        for key in self._param_path[:-1]:
            node = node.setdefault(key, {})
        node[self._param_path[-1]] = value
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class SofarCloudPassiveTypeSelect(_WorkModeParamSelect):
    _mode = 3
    _param_path = ("passive", "type")
    _options_map = {"Charge": 1, "Discharge": 2, "Idle": 3}

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_passive_type", "Work Mode – Passive type")


class SofarCloudOffGridChargeSourceSelect(_WorkModeParamSelect):
    _mode = 5
    _param_path = ("offGrid", "chargeSource")
    _options_map = {"Charge from grid": 0, "Charge from generator": 1}

    def __init__(self, coordinator, entry, inverter_id, store):
        super().__init__(coordinator, entry, inverter_id, store,
                         "work_mode_off_grid_charge_source", "Work Mode – Off-grid charge source")
    @property
    def current_option(self) -> str | None:
        stored = self._get_stored_int()
        if stored is None:
            return "Charge from grid"  # default per API docs
        for label, value in self._options_map.items():
            if value == stored:
                return label
        return "Charge from grid"

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    await _work_mode_setup_entry(hass, entry, async_add_entities)

    data = hass.data[DOMAIN][entry.entry_id]
    options = data["options"]
    if not bool(options.get(OPTION_ENABLE_WORK_MODE_CONTROL, False)):
        from . import remove_control_entities
        remove_control_entities(hass, entry.entry_id, "select")
        return

    coordinator: SofarCloudDataUpdateCoordinator = data["coordinator"]
    store: SofarCloudWorkModeParamsStore = data["work_mode_params_store"]

    entities = []
    for inverter_id in coordinator.data.get("inverters", {}):
        entities.extend([
            SofarCloudPassiveTypeSelect(coordinator, entry, inverter_id, store),
            SofarCloudOffGridChargeSourceSelect(coordinator, entry, inverter_id, store),
        ])

    from .work_mode_rules import SelectEntity as _SE, tou_timing_entities_for_platform
    inverters = coordinator.data.get("inverters", {})
    entities += tou_timing_entities_for_platform(_SE, coordinator, entry, inverters, store)

    async_add_entities(entities)
