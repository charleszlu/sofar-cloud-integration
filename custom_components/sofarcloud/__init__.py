from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .core.client import SofarCloudClient
from .const import (
    CONF_ACCOUNT_NAME,
    CONF_ACCOUNT_TYPE,
    CONF_APP_ID,
    CONF_APP_SECRET,
    CONF_BASE_URL,
    DEFAULT_OPTIONS,
    DOMAIN,
)

CONF_PASSWORD = "password"

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

PLATFORMS = ["sensor", "binary_sensor", "event", "switch", "number", "select"]


async def async_setup(hass: Any, config: Any) -> bool:
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    hass.data.setdefault(DOMAIN, {})

    from .coordinator import SofarCloudDataUpdateCoordinator
    from .energy_accumulator import SofarCloudEnergyAccumulatorStore

    options = dict(DEFAULT_OPTIONS)
    options.update(entry.options)

    client = SofarCloudClient(
        app_id=entry.data[CONF_APP_ID],
        app_secret=entry.data[CONF_APP_SECRET],
        account_name=entry.data[CONF_ACCOUNT_NAME],
        account_type=int(entry.data[CONF_ACCOUNT_TYPE]),
        password=entry.data[CONF_PASSWORD],
        base_url=entry.data.get(CONF_BASE_URL),
    )

    accumulator_store = SofarCloudEnergyAccumulatorStore(hass)
    await accumulator_store.async_load()

    coordinator = SofarCloudDataUpdateCoordinator(
        hass,
        client,
        entry,
        options,
        accumulator_store=accumulator_store,
    )

    # async_config_entry_first_refresh() must only be called while Home Assistant is
    # setting up the config entry. Do not call async_setup_entry() manually from an
    # options update listener while the entry is still LOADED; use
    # hass.config_entries.async_reload() instead so HA drives the state transition.
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await hass.async_add_executor_job(client.close)
        raise

    hass.data[DOMAIN][entry.entry_id] = {
        "client": client,
        "coordinator": coordinator,
        "energy_accumulator_store": accumulator_store,
        "options": options,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_options_update_listener))
    return True


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, {})
        client = entry_data.get("client")
        if client is not None:
            await hass.async_add_executor_job(client.close)
    return unload_ok


async def async_options_update_listener(hass: Any, entry: Any) -> None:
    """Reload the config entry after options are changed."""
    await hass.config_entries.async_reload(entry.entry_id)
