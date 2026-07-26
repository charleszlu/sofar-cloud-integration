from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SofarCloudDataUpdateCoordinator


class SofarCloudAlarmEventEntity(CoordinatorEntity[SofarCloudDataUpdateCoordinator], EventEntity):
    _attr_has_entity_name = True
    _attr_event_types = ["raised", "recovered", "updated"]

    def __init__(self, coordinator: SofarCloudDataUpdateCoordinator, entry: ConfigEntry, inverter_id: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_alarm_event"
        self._attr_name = "Alarm"
        self._last_event_seq = 0

    @property
    def _inverter_payload(self) -> dict[str, Any] | None:
        return self.coordinator.data.get("inverters", {}).get(self._inverter_id)

    @property
    def device_info(self) -> DeviceInfo:
        inverter = self._inverter_payload or {}
        device = inverter.get("device", {})

        model = device.get("deviceModelName") or device.get("deviceModel")
        name = device.get("deviceName") or device.get("deviceSn") or self._inverter_id

        return DeviceInfo(
            identifiers={(DOMAIN, self._inverter_id)},
            manufacturer=MANUFACTURER,
            model=model,
            name=name,
            serial_number=device.get("deviceSn"),
        )

    @property
    def available(self) -> bool:
        return self._inverter_payload is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        alarms = (self._inverter_payload or {}).get("alarms", {})
        events = alarms.get("alarm_events", []) or []

        for event_data in events:
            seq = int(event_data.get("seq", 0) or 0)
            if seq <= self._last_event_seq:
                continue
            event_payload = dict(event_data)
            event_payload.pop("seq", None)
            event_type = event_payload.pop("event_type", None)
            if event_type in self._attr_event_types:
                self._trigger_event(event_type, event_payload)
                self._last_event_seq = seq
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_listener(self._handle_coordinator_update))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SofarCloudDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(
        SofarCloudAlarmEventEntity(coordinator, entry, inverter_id)
        for inverter_id in coordinator.data.get("inverters", {})
    )