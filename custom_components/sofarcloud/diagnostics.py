from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

TO_REDACT = {
    "app_secret",
    "password",
    "token",
    "refreshToken",
    "Authorization",
    "appSecret",
}


def _safe_data_shape(data: Any) -> Any:
    if isinstance(data, dict):
        return {key: _safe_data_shape(value) for key, value in data.items()}
    if isinstance(data, list):
        return ["<item>" for _ in data[:5]]
    return type(data).__name__


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    integration_data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = integration_data.get("coordinator")
    accumulator_store = integration_data.get("energy_accumulator_store")

    coordinator_data = coordinator.data if coordinator is not None else {}
    inverters = coordinator_data.get("inverters", {}) if isinstance(coordinator_data, dict) else {}

    payload = {
        "entry": {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "runtime": {
            "base_url": entry.data.get("base_url"),
            "discovered_device_count": len(inverters),
            "device_type_counts": coordinator_data.get("device_type_counts", {}),
            "last_update_success": coordinator.last_update_success if coordinator is not None else None,
            "last_exception": str(coordinator.last_exception) if coordinator and coordinator.last_exception else None,
            "coordinator_data_shape": _safe_data_shape(coordinator_data),
            "energy_accumulators": (
                accumulator_store.summarize_for_entry(entry.entry_id)
                if accumulator_store is not None
                else {"record_count": 0, "keys": []}
            ),
        },
    }

    return async_redact_data(payload, TO_REDACT)
