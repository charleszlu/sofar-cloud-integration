from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.components.switch import SwitchEntity

from .core.exceptions import SofarCloudAPIError, SofarCloudAuthError, SofarCloudRateLimitError
from .core.models import PowerOnOffRequest

from .const import (
    DOMAIN,
    MANUFACTURER,
    OPTION_ACKNOWLEDGE_CONTROL_RISK,
    OPTION_ENABLE_CONTROL_ENTITIES,
)
from .coordinator import SofarCloudDataUpdateCoordinator


class SofarCloudRemotePowerSwitch(CoordinatorEntity[SofarCloudDataUpdateCoordinator], SwitchEntity):
    """Remote inverter power command entity.

    This switch sends real commands to the inverter. The API returns a requestId,
    while physical state changes may occur asynchronously.
    """

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        entry: ConfigEntry,
        inverter_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_remote_power_control"
        self._attr_name = "Remote Power Control"
        self._last_request_id: str | None = None
        self._last_command: str | None = None
        self._last_command_at: str | None = None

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

    @property
    def assumed_state(self) -> bool:
        return True

    @property
    def is_on(self) -> bool | None:
        if self._last_command == "on":
            return True
        if self._last_command == "off":
            return False
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "last_request_id": self._last_request_id,
            "last_command": self._last_command,
            "last_command_at": self._last_command_at,
            "command_warning": "Command execution may be asynchronous on the inverter side.",
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send_command(1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send_command(0)

    async def _async_send_command(self, on_off: int) -> None:
        payload = self._inverter_payload
        if payload is None:
            raise HomeAssistantError("Inverter is not currently available")

        device = payload.get("device", {})
        device_sn = device.get("deviceSn")
        if not device_sn:
            raise HomeAssistantError("Cannot send remote power command: missing device serial")

        client = self.coordinator.client
        request = PowerOnOffRequest(deviceSn=str(device_sn), onOff=on_off)

        try:
            response = await self.hass.async_add_executor_job(client.power_on_or_off, request)
        except (SofarCloudAuthError, SofarCloudRateLimitError, SofarCloudAPIError) as err:
            raise HomeAssistantError("Remote power command failed") from err
        except Exception as err:
            raise HomeAssistantError("Unexpected error while sending remote power command") from err

        request_id = response.get("requestId") if isinstance(response, dict) else None
        self._last_request_id = str(request_id) if request_id is not None else None
        self._last_command = "on" if on_off == 1 else "off"
        self._last_command_at = datetime.now(tz=timezone.utc).isoformat()

        self.async_write_ha_state()

        await asyncio.sleep(2)
        await self.coordinator.async_request_refresh()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    options = hass.data[DOMAIN][entry.entry_id]["options"]
    if not bool(options[OPTION_ENABLE_CONTROL_ENTITIES]):
        return

    if not bool(options[OPTION_ACKNOWLEDGE_CONTROL_RISK]):
        return

    coordinator: SofarCloudDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    entities = [
        SofarCloudRemotePowerSwitch(coordinator, entry, inverter_id)
        for inverter_id in coordinator.data.get("inverters", {})
    ]
    async_add_entities(entities)
