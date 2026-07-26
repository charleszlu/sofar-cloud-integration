from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    MANUFACTURER,
    OPTION_ENABLE_LIFETIME_ENERGY_SENSORS,
    OPTION_LIFETIME_ENERGY_SENSOR_FIELDS,
)
from .coordinator import SofarCloudDataUpdateCoordinator
from .core.definitions import (
    describe_telemetry_field_value,
    get_daily_reset_energy_field_keys,
    get_telemetry_field_label,
    get_telemetry_field_value_options,
)


@dataclass(frozen=True)
class FieldSpec:
    key: str
    device_class: SensorDeviceClass | None
    state_class: SensorStateClass | None
    unit: str | None
    enabled_by_default: bool = True


KNOWN_FIELD_SPECS: dict[str, FieldSpec] = {
    "inv$generationToday": FieldSpec(
        "inv$generationToday",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$generationTotal": FieldSpec(
        "inv$generationTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$totalActivePower": FieldSpec(
        "inv$totalActivePower",
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
        UnitOfPower.KILO_WATT,
    ),
    "inv$totalPvPower": FieldSpec(
        "inv$totalPvPower",
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
        UnitOfPower.KILO_WATT,
    ),
    "inv$gridFreq": FieldSpec(
        "inv$gridFreq",
        SensorDeviceClass.FREQUENCY,
        SensorStateClass.MEASUREMENT,
        UnitOfFrequency.HERTZ,
    ),
    "inv$R_vol": FieldSpec(
        "inv$R_vol",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricPotential.VOLT,
    ),
    "inv$S_vol": FieldSpec(
        "inv$S_vol",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricPotential.VOLT,
    ),
    "inv$T_vol": FieldSpec(
        "inv$T_vol",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricPotential.VOLT,
    ),
    "inv$R_cur": FieldSpec(
        "inv$R_cur",
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricCurrent.AMPERE,
    ),
    "inv$S_cur": FieldSpec(
        "inv$S_cur",
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricCurrent.AMPERE,
    ),
    "inv$T_cur": FieldSpec(
        "inv$T_cur",
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricCurrent.AMPERE,
    ),
    "inv$avergeBatSOC": FieldSpec(
        "inv$avergeBatSOC",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
        PERCENTAGE,
    ),
    "inv$chargeToday": FieldSpec(
        "inv$chargeToday",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$chargeTotal": FieldSpec(
        "inv$chargeTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$dischargeToday": FieldSpec(
        "inv$dischargeToday",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$dischargeTotal": FieldSpec(
        "inv$dischargeTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$loadTody": FieldSpec(
        "inv$loadTody",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$loadTotal": FieldSpec(
        "inv$loadTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$purchaseToday": FieldSpec(
        "inv$purchaseToday",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$purchaseTotal": FieldSpec(
        "inv$purchaseTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$sellingToday": FieldSpec(
        "inv$sellingToday",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$sellingTotal": FieldSpec(
        "inv$sellingTotal",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        UnitOfEnergy.KILO_WATT_HOUR,
    ),
    "inv$outSystemGenPower": FieldSpec(
        "inv$outSystemGenPower",
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
        UnitOfPower.KILO_WATT,
    ),
    "inv$status": FieldSpec("inv$status", SensorDeviceClass.ENUM, None, None),
}


for idx in range(1, 17):
    KNOWN_FIELD_SPECS[f"inv$pv{idx}Vol"] = FieldSpec(
        f"inv$pv{idx}Vol",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricPotential.VOLT,
        enabled_by_default=idx <= 4,
    )
    KNOWN_FIELD_SPECS[f"inv$pv{idx}Cur"] = FieldSpec(
        f"inv$pv{idx}Cur",
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
        UnitOfElectricCurrent.AMPERE,
        enabled_by_default=idx <= 4,
    )
    KNOWN_FIELD_SPECS[f"inv$pv{idx}Power"] = FieldSpec(
        f"inv$pv{idx}Power",
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
        UnitOfPower.KILO_WATT,
        enabled_by_default=idx <= 4,
    )

for idx in range(1, 13):
    KNOWN_FIELD_SPECS[f"inv$bat{idx}SOC"] = FieldSpec(
        f"inv$bat{idx}SOC",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
        PERCENTAGE,
        enabled_by_default=idx <= 2,
    )
    KNOWN_FIELD_SPECS[f"inv$bat{idx}Status"] = FieldSpec(
        f"inv$bat{idx}Status",
        SensorDeviceClass.ENUM,
        None,
        None,
        enabled_by_default=idx <= 2,
    )


def _to_number_if_possible(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        try:
            if "." in stripped:
                return float(stripped)
            return int(stripped)
        except ValueError:
            return value
    return value


def _normalize_field_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _get_field_item_by_key(
    field_values: list[dict[str, Any]],
    wanted_key: str,
) -> dict[str, Any] | None:
    for item in field_values:
        if item.get("key") == wanted_key:
            return item

    wanted_normalized = _normalize_field_key(wanted_key)
    for item in field_values:
        key = item.get("key")
        if not isinstance(key, str):
            continue
        if _normalize_field_key(key) == wanted_normalized:
            return item
    return None


def _normalize_unit(unit: Any) -> str | None:
    if unit is None:
        return None
    value = str(unit).strip()
    return value or None


def _lifetime_total_label(field_key: str) -> str:
    label = get_telemetry_field_label(field_key)
    if label.lower().endswith(" today"):
        return f"{label[:-6]} total"
    return f"{label} lifetime total"


class SofarCloudBaseEntity(CoordinatorEntity[SofarCloudDataUpdateCoordinator]):
    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        config_entry: ConfigEntry,
        inverter_id: str,
        field_key: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = config_entry
        self._inverter_id = inverter_id
        self._field_key = field_key

    @property
    def _inverter_payload(self) -> dict[str, Any] | None:
        return self.coordinator.data.get("inverters", {}).get(self._inverter_id)

    @property
    def device_info(self) -> DeviceInfo:
        inverter = self._inverter_payload or {}
        device = inverter.get("device", {})

        identifiers = {(DOMAIN, self._inverter_id)}
        model = device.get("deviceModelName") or device.get("deviceModel")
        name = device.get("deviceName") or device.get("deviceSn") or self._inverter_id
        via_device = None
        station_id = device.get("stationId")
        if station_id is not None:
            via_device = (DOMAIN, f"station-{station_id}")

        return DeviceInfo(
            identifiers=identifiers,
            manufacturer=MANUFACTURER,
            model=model,
            name=name,
            serial_number=device.get("deviceSn"),
            via_device=via_device,
        )

    @property
    def available(self) -> bool:
        payload = self._inverter_payload
        if payload is None:
            return False
        return "error" not in payload.get("realtime", {})


class SofarCloudFieldSensor(SofarCloudBaseEntity, SensorEntity):
    entity_description: SensorEntityDescription

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        config_entry: ConfigEntry,
        inverter_id: str,
        field_key: str,
        field_name: str,
        field_unit: str | None,
        field_spec: FieldSpec | None,
        enabled_by_default: bool,
    ) -> None:
        super().__init__(coordinator, config_entry, inverter_id, field_key)
        self._attr_unique_id = f"{config_entry.entry_id}_{inverter_id}_{field_key}"
        self._attr_entity_registry_enabled_default = enabled_by_default

        native_unit = _normalize_unit(field_unit)
        if field_spec is not None:
            native_unit = _normalize_unit(field_spec.unit)

        self.entity_description = SensorEntityDescription(
            key=field_key,
            name=field_name,
            native_unit_of_measurement=native_unit,
            device_class=field_spec.device_class if field_spec else None,
            state_class=field_spec.state_class if field_spec else None,
        )
        value_options = get_telemetry_field_value_options(field_key)
        if value_options:
            self._attr_options = value_options
        self._attr_has_entity_name = True

    @property
    def native_value(self) -> Any:
        payload = self._inverter_payload
        if payload is None:
            return None

        field_values = payload.get("realtime", {}).get("fieldList", [])
        item = _get_field_item_by_key(field_values, self._field_key)
        if item is not None:
            raw_value = _to_number_if_possible(item.get("value"))
            return describe_telemetry_field_value(self._field_key, raw_value)
        return None


class SofarCloudActiveAlarmCountSensor(
    CoordinatorEntity[SofarCloudDataUpdateCoordinator], SensorEntity
):
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        config_entry: ConfigEntry,
        inverter_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = config_entry
        self._inverter_id = inverter_id
        self._attr_unique_id = f"{config_entry.entry_id}_{inverter_id}_active_alarm_count"
        self._attr_name = "Active Alarm Count"

    @property
    def _inverter_payload(self) -> dict[str, Any] | None:
        return self.coordinator.data.get("inverters", {}).get(self._inverter_id)

    @property
    def device_info(self) -> DeviceInfo:
        inverter = self._inverter_payload or {}
        device = inverter.get("device", {})

        identifiers = {(DOMAIN, self._inverter_id)}
        model = device.get("deviceModelName") or device.get("deviceModel")
        name = device.get("deviceName") or device.get("deviceSn") or self._inverter_id

        return DeviceInfo(
            identifiers=identifiers,
            manufacturer=MANUFACTURER,
            model=model,
            name=name,
            serial_number=device.get("deviceSn"),
        )

    @property
    def native_value(self) -> int | None:
        alarms = (self._inverter_payload or {}).get("alarms", {})
        count = alarms.get("active_alarm_count")
        return int(count) if count is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        alarms = (self._inverter_payload or {}).get("alarms", {})
        return {
            "highest_alarm_level_name": alarms.get("highest_alarm_level_name"),
            "latest_alarm_code": alarms.get("latest_alarm_code"),
            "latest_alarm_name": alarms.get("latest_alarm_name"),
        }


class SofarCloudLifetimeEnergySensor(SofarCloudBaseEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SofarCloudDataUpdateCoordinator,
        config_entry: ConfigEntry,
        inverter_id: str,
        device_sn: str,
        source_field_key: str,
        enabled_by_default: bool,
    ) -> None:
        super().__init__(coordinator, config_entry, inverter_id, source_field_key)
        self._source_field_key = source_field_key
        self._attr_unique_id = (
            f"{config_entry.entry_id}_{device_sn}_{source_field_key}_lifetime_total"
        )
        self._attr_name = _lifetime_total_label(source_field_key)
        self._attr_entity_registry_enabled_default = enabled_by_default

    def _accumulator_payload(self) -> dict[str, Any] | None:
        inverter = self._inverter_payload or {}
        accumulators = inverter.get("energy_accumulators", {})
        payload = accumulators.get(self._source_field_key)
        return payload if isinstance(payload, dict) else None

    @property
    def native_value(self) -> float | None:
        payload = self._accumulator_payload()
        if payload is not None:
            total = payload.get("total")
            if isinstance(total, int | float | str):
                try:
                    return float(total)
                except (TypeError, ValueError):
                    pass

        return self.coordinator.get_stored_accumulator_total(
            self._inverter_id,
            self._source_field_key,
        )

    @property
    def available(self) -> bool:
        payload = self._accumulator_payload()
        if payload is None:
            return super().available
        return payload.get("total") is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        payload = self._accumulator_payload() or {}
        attrs = {
            "source_field": payload.get("source_field", self._source_field_key),
            "source_daily_value": payload.get("source_daily_value"),
            "source_available": payload.get("source_available"),
            "synthetic_total": True,
        }
        if payload.get("accumulator_warning") is not None:
            attrs["accumulator_warning"] = payload.get("accumulator_warning")
        return attrs


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    integration_data = hass.data[DOMAIN][entry.entry_id]
    coordinator: SofarCloudDataUpdateCoordinator = integration_data["coordinator"]
    options = integration_data["options"]

    entities: list[SensorEntity] = []

    configured_lifetime_fields = options.get(OPTION_LIFETIME_ENERGY_SENSOR_FIELDS)
    if isinstance(configured_lifetime_fields, (list, tuple, set)) and configured_lifetime_fields:
        lifetime_fields = [str(value).strip() for value in configured_lifetime_fields if str(value).strip()]
    else:
        lifetime_fields = list(get_daily_reset_energy_field_keys())

    enable_lifetime = bool(options.get(OPTION_ENABLE_LIFETIME_ENERGY_SENSORS, True))

    inverters = coordinator.data.get("inverters", {})
    for inverter_id, payload in inverters.items():
        field_list = payload.get("realtime", {}).get("fieldList", [])
        device_sn = str(payload.get("device", {}).get("deviceSn") or inverter_id)

        ordered_keys: list[str] = []
        seen_keys: set[str] = set()
        for field in field_list:
            key = field.get("key")
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            ordered_keys.append(key)

        for key in ordered_keys:
            field = _get_field_item_by_key(field_list, key) or {}
            known_spec = KNOWN_FIELD_SPECS.get(key)

            enabled_by_default = True
            if known_spec is not None:
                enabled_by_default = known_spec.enabled_by_default

            entities.append(
                SofarCloudFieldSensor(
                    coordinator=coordinator,
                    config_entry=entry,
                    inverter_id=inverter_id,
                    field_key=key,
                    field_name=get_telemetry_field_label(key, field.get("name")),
                    field_unit=field.get("unit"),
                    field_spec=known_spec,
                    enabled_by_default=enabled_by_default,
                )
            )

        if enable_lifetime:
            for field_key in lifetime_fields:
                entities.append(
                    SofarCloudLifetimeEnergySensor(
                        coordinator=coordinator,
                        config_entry=entry,
                        inverter_id=inverter_id,
                        device_sn=device_sn,
                        source_field_key=field_key,
                        enabled_by_default=True,
                    )
                )

        entities.append(SofarCloudActiveAlarmCountSensor(coordinator, entry, inverter_id))

    async_add_entities(entities)
