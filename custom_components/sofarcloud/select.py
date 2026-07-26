from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, OPTION_ENABLE_CONTROL_ENTITIES


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    options = hass.data[DOMAIN][entry.entry_id]["options"]
    if not bool(options[OPTION_ENABLE_CONTROL_ENTITIES]):
        return

    # Intentionally empty in the initial version to avoid exposing unsafe controls.
    async_add_entities([])
