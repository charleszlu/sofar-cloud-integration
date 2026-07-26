from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SofarCloudDataUpdateCoordinator


class SofarCloudOnlineBinarySensor(CoordinatorEntity[SofarCloudDataUpdateCoordinator], BinarySensorEntity):
    def __init__(self, coordinator: SofarCloudDataUpdateCoordinator, entry: ConfigEntry, inverter_id: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_online"
        self._attr_name = "Online"
        self._attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        inverter = self.coordinator.data.get("inverters", {}).get(self._inverter_id, {})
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
    def is_on(self) -> bool:
        inverter = self.coordinator.data.get("inverters", {}).get(self._inverter_id)
        if inverter is None:
            return False
        return "error" not in inverter.get("realtime", {})


class SofarCloudActiveAlarmBinarySensor(CoordinatorEntity[SofarCloudDataUpdateCoordinator], BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_has_entity_name = True

    def __init__(self, coordinator: SofarCloudDataUpdateCoordinator, entry: ConfigEntry, inverter_id: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_active_alarm"
        self._attr_name = "Active Alarm"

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
    def is_on(self) -> bool:
        alarms = (self._inverter_payload or {}).get("alarms", {})
        return int(alarms.get("active_alarm_count", 0) or 0) > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        alarms = (self._inverter_payload or {}).get("alarms", {})
        return {
            "active_alarm_count": alarms.get("active_alarm_count", 0),
            "highest_alarm_level": alarms.get("highest_alarm_level"),
            "highest_alarm_level_name": alarms.get("highest_alarm_level_name"),
            "latest_alarm_code": alarms.get("latest_alarm_code"),
            "latest_alarm_name": alarms.get("latest_alarm_name"),
            "latest_trigger_time": alarms.get("latest_trigger_time"),
            "active_alarms": alarms.get("active_alarms", []),
        }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SofarCloudDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    entities = [
        SofarCloudOnlineBinarySensor(coordinator, entry, inverter_id)
        for inverter_id in coordinator.data.get("inverters", {})
    ]
    entities.extend(
        SofarCloudActiveAlarmBinarySensor(coordinator, entry, inverter_id)
        for inverter_id in coordinator.data.get("inverters", {})
    )
    async_add_entities(entities)
