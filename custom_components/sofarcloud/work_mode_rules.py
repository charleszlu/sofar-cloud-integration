"""Individual field entities for Time of Use and Timing schedule rules.

Entities are created per rule (0-3) and per field. Each entity reads/writes
a specific field within the stored raw params dict via get_rule_field /
set_rule_field helpers, so the work mode select can build complete params
without JSON.

Platform setup functions at the bottom return entities filtered by HA type;
each platform's async_setup_entry calls the matching one.
"""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.select import SelectEntity
from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import SofarCloudDataUpdateCoordinator
from .work_mode_params import SofarCloudWorkModeParamsStore, get_rule_field, set_rule_field

_TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_DATE_RE = re.compile(r"^(0[1-9]|1[0-2])-[0-3][0-9]$")
_WEEKDAY_RE = re.compile(r"^[1-7](,[1-7])*$")


class _RuleEntityBase(CoordinatorEntity[SofarCloudDataUpdateCoordinator]):
    _attr_entity_category = EntityCategory.CONFIG
    # Enabled by default because entities are only created when controls are on.
    _attr_entity_registry_enabled_default = True
    _attr_has_entity_name = True
    _mode: int
    _array_key: str
    _field: str

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        entry: ConfigEntry,
        inverter_id: str,
        store: SofarCloudWorkModeParamsStore,
        rule_no: int,
        uid_suffix: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._inverter_id = inverter_id
        self._store = store
        self._rule_no = rule_no
        self._attr_unique_id = f"{entry.entry_id}_{inverter_id}_{uid_suffix}_{rule_no}"
        self._attr_name = name

    @property
    def available(self) -> bool:
        # State lives in local Store; never depends on coordinator refresh.
        return True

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

    def _raw(self) -> dict[str, Any]:
        return self._store.get_mode_raw(self._entry.entry_id, self._inverter_id, self._mode) or {}

    def _write_field(self, value: Any) -> None:
        raw = self._raw()
        set_rule_field(raw, self._array_key, self._rule_no, self._field, value)
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)

    def _clear_field(self) -> None:
        """Remove this field from the stored rule dict."""
        raw = self._raw()
        for rule in raw.get(self._array_key, []):
            if isinstance(rule, dict) and rule.get("ruleNo") == self._rule_no:
                rule.pop(self._field, None)
                break
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)


# ── Text fields ──────────────────────────────────────────────────────────────

class _RuleTextField(_RuleEntityBase, TextEntity):
    _attr_native_min = 0
    _attr_native_max = 10

    @property
    def native_value(self) -> str:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        return str(v) if v is not None else ""


class _RuleTimeText(_RuleTextField):
    _attr_native_max = 5
    _attr_native_unit_of_measurement = "HH:MM"

    async def async_set_value(self, value: str) -> None:
        if not value.strip():
            self._clear_field()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        if not _TIME_RE.match(value):
            raise ServiceValidationError(f"Time must be HH:MM, got {value!r}")
        self._write_field(value)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class _RuleDateText(_RuleTextField):
    _attr_native_max = 5
    _attr_native_unit_of_measurement = "MM-dd"

    async def async_set_value(self, value: str) -> None:
        if not value.strip():
            self._clear_field()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        if not _DATE_RE.match(value):
            raise ServiceValidationError(f"Date must be MM-dd, got {value!r}")
        self._write_field(value)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class _RuleWeekdaysText(_RuleTextField):
    _attr_native_max = 13  # "1,2,3,4,5,6,7"
    _attr_native_unit_of_measurement = "1-7"

    @property
    def native_value(self) -> str:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        if isinstance(v, list):
            return ",".join(str(d) for d in v)
        return ""

    async def async_set_value(self, value: str) -> None:
        value = value.strip()
        if not value:
            self._clear_field()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        if not _WEEKDAY_RE.match(value):
            raise ServiceValidationError(f"Weekdays must be comma-separated digits 1-7, e.g. '1,2,3,4,5', got {value!r}")
        days = [int(d) for d in value.split(",")]
        self._write_field(days)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


# ── Number fields ─────────────────────────────────────────────────────────────

class _RuleNumberField(_RuleEntityBase, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0.0
    _attr_native_max_value = 30000.0
    _attr_native_step = 1.0

    @property
    def native_value(self) -> float | None:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        self._write_field(int(value))
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class _RulePowerText(_RuleTextField):
    """Power field as text input; accepts non-negative integers (W). Displays like other rule fields."""
    _attr_native_max = 8  # up to 99999999 W

    @property
    def native_value(self) -> str:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        return str(int(v)) if v is not None else ""

    async def async_set_value(self, value: str) -> None:
        value = value.strip()
        if not value:
            self._clear_field()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        try:
            watts = int(value)
        except ValueError as err:
            raise ServiceValidationError(f"Power must be a whole number in watts, got {value!r}") from err
        if watts < 0:
            raise ServiceValidationError(f"Power must be non-negative, got {watts}")
        self._write_field(watts)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class _RuleIntRangeText(_RuleTextField):
    """Integer field constrained to [range_min, range_max]."""
    _attr_native_max = 5
    _range_min: int = 0
    _range_max: int = 100

    @property
    def native_value(self) -> str:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        return str(int(v)) if v is not None else ""

    async def async_set_value(self, value: str) -> None:
        value = value.strip()
        if not value:
            self._clear_field()
            await self._store.async_save_if_dirty()
            self.async_write_ha_state()
            return
        try:
            v = int(value)
        except ValueError as err:
            raise ServiceValidationError(f"Must be an integer, got {value!r}") from err
        if not (self._range_min <= v <= self._range_max):
            raise ServiceValidationError(
                f"Must be between {self._range_min} and {self._range_max}, got {v}"
            )
        self._write_field(v)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


# ── Enable select ─────────────────────────────────────────────────────────────

class _RuleEnableSelect(_RuleEntityBase, SelectEntity):
    _attr_options = ["Enabled", "Disabled"]

    @property
    def current_option(self) -> str | None:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        if v == 1:
            return "Enabled"
        if v == 0:
            return "Disabled"
        return None

    async def async_select_option(self, option: str) -> None:
        self._write_field(1 if option == "Enabled" else 0)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


# ── Concrete TOU rule classes ─────────────────────────────────────────────────

class _TouBase(_RuleEntityBase):
    _mode = 1
    _array_key = "timeOfUse"


class TouRuleEnable(_TouBase, _RuleEnableSelect):
    _field = "enable"

    @property
    def current_option(self) -> str:
        v = get_rule_field(self._raw(), self._array_key, self._rule_no, self._field)
        return "Enabled" if v == 1 else "Disabled"


class TouRuleStartTime(_TouBase, _RuleTimeText):
    _field = "startTime"


class TouRuleEndTime(_TouBase, _RuleTimeText):
    _field = "endTime"


class TouRuleStopSoc(_TouBase, _RuleIntRangeText):
    _field = "stopSoc"
    _range_min = 30
    _range_max = 100


class TouRuleChargePower(_TouBase, _RulePowerText):
    _field = "chargePower"


class TouRuleStartDate(_TouBase, _RuleDateText):
    _field = "ruleStartDate"


class TouRuleEndDate(_TouBase, _RuleDateText):
    _field = "ruleEndDate"


class TouRuleWeekdays(_TouBase, _RuleWeekdaysText):
    _field = "weekDay"


# ── Concrete Timing rule classes ──────────────────────────────────────────────

class _TimingBase(_RuleEntityBase):
    _mode = 2
    _array_key = "timing"


# Maps UI label → (chargeEnable, disChargeEnable)
_CHARGE_DISCHARGE_OPTIONS: dict[str, tuple[int, int]] = {
    "Disabled": (0, 0),
    "Charge and discharge": (1, 1),
    "Charge only": (1, 0),
    "Discharge only": (0, 1),
}


class TimingRuleChargeDischargeModeSelect(_TimingBase, SelectEntity):
    """Combined charge/discharge mode — 'Disabled' skips the rule entirely."""

    _attr_options = list(_CHARGE_DISCHARGE_OPTIONS.keys())

    @property
    def current_option(self) -> str | None:
        raw = self._raw()
        c = get_rule_field(raw, self._array_key, self._rule_no, "chargeEnable")
        d = get_rule_field(raw, self._array_key, self._rule_no, "disChargeEnable")
        if c is None and d is None:
            return "Disabled"
        for label, (cv, dv) in _CHARGE_DISCHARGE_OPTIONS.items():
            if c == cv and d == dv:
                return label
        return None

    async def async_select_option(self, option: str) -> None:
        charge, discharge = _CHARGE_DISCHARGE_OPTIONS.get(option, (0, 0))
        raw = self._raw()
        if charge == 0 and discharge == 0:
            # Remove rule so it is not sent to the API.
            rules = raw.get(self._array_key, [])
            raw[self._array_key] = [r for r in rules if r.get("ruleNo") != self._rule_no]
        else:
            set_rule_field(raw, self._array_key, self._rule_no, "chargeEnable", charge)
            set_rule_field(raw, self._array_key, self._rule_no, "disChargeEnable", discharge)
        self._store.set_mode_raw(self._entry.entry_id, self._inverter_id, self._mode, raw)
        await self._store.async_save_if_dirty()
        self.async_write_ha_state()


class TimingRuleChargeStartTime(_TimingBase, _RuleTimeText):
    _field = "chargeStartTime"


class TimingRuleChargeEndTime(_TimingBase, _RuleTimeText):
    _field = "chargeEndTime"


class TimingRuleChargePower(_TimingBase, _RulePowerText):
    _field = "chargePower"


class TimingRuleDischargeStartTime(_TimingBase, _RuleTimeText):
    _field = "dischargeStartTime"


class TimingRuleDischargeEndTime(_TimingBase, _RuleTimeText):
    _field = "dischargeEndTime"


class TimingRuleDischargepower(_TimingBase, _RulePowerText):
    _field = "dischargePower"


# ── Entity factories ──────────────────────────────────────────────────────────

_TOU_CLASSES = [
    (TouRuleEnable,      "tou_enable",      "TOU Rule {n} \u2013 Active status"),
    (TouRuleStartTime,   "tou_start_time",  "TOU Rule {n} \u2013 Charge begin (HH:MM)"),
    (TouRuleEndTime,     "tou_end_time",    "TOU Rule {n} \u2013 Charge end (HH:MM)"),
    (TouRuleChargePower, "tou_charge_pwr",  "TOU Rule {n} \u2013 Charge power (W)"),
    (TouRuleStartDate,   "tou_start_date",  "TOU Rule {n} \u2013 Date begin (MM-dd)"),
    (TouRuleEndDate,     "tou_end_date",    "TOU Rule {n} \u2013 Date end (MM-dd)"),
    (TouRuleStopSoc,     "tou_stop_soc",    "TOU Rule {n} \u2013 Stop SOC (30\u2013100)"),
    (TouRuleWeekdays,    "tou_weekdays",    "TOU Rule {n} \u2013 Weekdays (1\u20137)"),
]

_TIMING_CLASSES = [
    (TimingRuleChargeDischargeModeSelect, "tmg_mode",      "Timing Rule {n} \u2013 Active mode"),
    (TimingRuleChargeStartTime,           "tmg_chg_start", "Timing Rule {n} \u2013 Charge begin (HH:MM)"),
    (TimingRuleChargeEndTime,             "tmg_chg_end",   "Timing Rule {n} \u2013 Charge end (HH:MM)"),
    (TimingRuleChargePower,               "tmg_chg_pwr",   "Timing Rule {n} \u2013 Charge power (W)"),
    (TimingRuleDischargeStartTime,        "tmg_dis_start", "Timing Rule {n} \u2013 Discharge begin (HH:MM)"),
    (TimingRuleDischargeEndTime,          "tmg_dis_end",   "Timing Rule {n} \u2013 Discharge end (HH:MM)"),
    (TimingRuleDischargepower,            "tmg_dis_pwr",   "Timing Rule {n} \u2013 Discharge power (W)"),
]


def _make_rule_entities(
    spec: list,
    coordinator: SofarCloudDataUpdateCoordinator,
    entry: ConfigEntry,
    inverter_id: str,
    store: SofarCloudWorkModeParamsStore,
) -> list:
    entities = []
    for rule_no in range(4):
        n = rule_no + 1
        for cls, uid_key, name_tmpl in spec:
            entities.append(cls(coordinator, entry, inverter_id, store, rule_no, uid_key, name_tmpl.format(n=n)))
    return entities


def create_tou_entities(coordinator, entry, inverter_id, store) -> list:
    return _make_rule_entities(_TOU_CLASSES, coordinator, entry, inverter_id, store)


def create_timing_entities(coordinator, entry, inverter_id, store) -> list:
    return _make_rule_entities(_TIMING_CLASSES, coordinator, entry, inverter_id, store)


# ── Per-platform helpers (called from each platform's async_setup_entry) ──────

def tou_timing_entities_for_platform(
    platform_type: type,
    coordinator: SofarCloudDataUpdateCoordinator,
    entry: ConfigEntry,
    inverters: dict,
    store: SofarCloudWorkModeParamsStore,
) -> list:
    entities = []
    for inverter_id in inverters:
        for entity in create_tou_entities(coordinator, entry, inverter_id, store):
            if isinstance(entity, platform_type):
                entities.append(entity)
        for entity in create_timing_entities(coordinator, entry, inverter_id, store):
            if isinstance(entity, platform_type):
                entities.append(entity)
    return entities
