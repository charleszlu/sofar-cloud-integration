from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any

_LOGGER = logging.getLogger(__name__)

PARAMS_STORAGE_VERSION = 1
PARAMS_STORAGE_KEY = "sofarcloud_work_mode_params"


class SofarCloudWorkModeParamsStore:
    """Persists per-inverter per-mode parameter dicts across HA restarts."""

    def __init__(self, hass: Any) -> None:
        from homeassistant.helpers.storage import Store
        self._store: Store[dict[str, Any]] = Store(hass, PARAMS_STORAGE_VERSION, PARAMS_STORAGE_KEY)
        # _data[entry_id][inverter_id][str(mode)] = raw dict
        self._data: dict[str, dict[str, dict[str, Any]]] = {}
        self._device_data: dict[str, dict[str, tuple[int, dict[str, Any] | None]]] = {}
        self._loaded = False
        self._dirty = False

    async def async_load(self) -> None:
        if self._loaded:
            return
        raw = await self._store.async_load() or {}
        if isinstance(raw, dict):
            self._data = raw
        self._loaded = True

    def get_mode_raw(self, entry_id: str, inverter_id: str, mode: int) -> dict[str, Any] | None:
        draft = self._data.get(entry_id, {}).get(inverter_id, {}).get(str(mode))
        if draft is not None:
            return deepcopy(draft)
        observed = self._device_data.get(entry_id, {}).get(inverter_id)
        if observed is not None and observed[0] == mode:
            return deepcopy(observed[1])
        return None

    def has_mode_draft(self, entry_id: str, inverter_id: str, mode: int) -> bool:
        return str(mode) in self._data.get(entry_id, {}).get(inverter_id, {})

    def set_device_mode(
        self, entry_id: str, inverter_id: str, mode: int, params: dict[str, Any] | None
    ) -> None:
        self._device_data.setdefault(entry_id, {})[inverter_id] = (mode, deepcopy(params))

    def set_mode_raw(self, entry_id: str, inverter_id: str, mode: int, raw: dict[str, Any]) -> None:
        self._data.setdefault(entry_id, {}).setdefault(inverter_id, {})[str(mode)] = deepcopy(raw)
        self._dirty = True

    async def async_save_if_dirty(self) -> None:
        if not self._dirty:
            return
        await self._store.async_save(self._data)
        self._dirty = False


def get_rule_field(raw: dict[str, Any], array_key: str, rule_no: int, field: str) -> Any:
    for rule in raw.get(array_key, []):
        if isinstance(rule, dict) and rule.get("ruleNo") == rule_no:
            return rule.get(field)
    return None


def set_rule_field(raw: dict[str, Any], array_key: str, rule_no: int, field: str, value: Any) -> None:
    rules: list = raw.setdefault(array_key, [])
    for rule in rules:
        if isinstance(rule, dict) and rule.get("ruleNo") == rule_no:
            rule[field] = value
            return
    rules.append({"ruleNo": rule_no, field: value})


def has_configured_rules(raw: dict[str, Any] | None, array_key: str) -> bool:
    """Return True if there is at least one sendable rule.

    For TOU (timeOfUse): a rule is sendable only when enable == 1 (Disabled is the default).
    For Timing: a rule is sendable if it appears in the array (removed when mode set to Disabled).
    """
    if not raw:
        return False
    rules = raw.get(array_key, [])
    if array_key == "timeOfUse":
        return any(isinstance(r, dict) and r.get("enable") == 1 for r in rules)
    return any(isinstance(r, dict) and len(r) > 1 for r in rules)
