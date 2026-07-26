from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

homeassistant = pytest.importorskip("homeassistant")
from homeassistant.helpers import config_validation as cv

from custom_components.sofarcloud.config_flow import (
    ACCOUNT_TYPE_CHOICES,
    _build_options_schema,
    _entry_unique_id,
    _normalize_alarm_levels,
    _validate_input,
)
from custom_components.sofarcloud.const import DEFAULT_OPTIONS, OPTION_ENABLE_CONTROL_ENTITIES
from custom_components.sofarcloud.diagnostics import async_get_config_entry_diagnostics
from custom_components.sofarcloud.core.alarm import get_alarm_metadata
from custom_components.sofarcloud.core.client import SofarCloudClient
from custom_components.sofarcloud.core.definitions import (
    ALARM_CODE_LABELS,
    ALARM_CODE_METADATA,
    describe_inverter_status,
    describe_response_code,
    get_telemetry_field_label,
    is_success_response_code,
    validate_station_history_parameters,
)
from custom_components.sofarcloud.core.models import AlarmRow
from custom_components.sofarcloud.sensor import KNOWN_FIELD_SPECS, _to_number_if_possible
from custom_components.sofarcloud.sensor import SofarCloudLifetimeEnergySensor


def test_entry_unique_id_prevents_account_base_url_duplicates() -> None:
    left = _entry_unique_id("User@Example.com", "https://eu.sofarcloud.com/api/openapi/")
    right = _entry_unique_id("user@example.com", "https://eu.sofarcloud.com/api/openapi")
    assert left == right


def test_validate_input_uses_existing_client_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            calls.append("init")

        def authenticate(self) -> None:
            calls.append("authenticate")

        def list_devices(self, *, page: int, page_size: int) -> None:
            calls.append(f"list_devices:{page}:{page_size}")

        def close(self) -> None:
            calls.append("close")

    monkeypatch.setattr("custom_components.sofarcloud.config_flow.SofarCloudClient", FakeClient)

    _validate_input(
        {
            "app_id": "id",
            "app_secret": "secret",
            "account_name": "name",
            "account_type": 3,
            "password": "pw",
            "base_url": "https://eu.sofarcloud.com/api/openapi",
        }
    )

    assert calls == ["init", "authenticate", "list_devices:1:1", "close"]


def test_default_controls_disabled() -> None:
    assert DEFAULT_OPTIONS[OPTION_ENABLE_CONTROL_ENTITIES] is False


def test_account_type_choices_are_human_readable() -> None:
    assert [option.label for option in ACCOUNT_TYPE_CHOICES] == ["Username", "Mobile", "Email"]
    assert [option.value for option in ACCOUNT_TYPE_CHOICES] == ["1", "2", "3"]


def test_options_schema_serializes_for_configure_ui() -> None:
    voluptuous_serialize = pytest.importorskip("voluptuous_serialize")
    schema = _build_options_schema(DEFAULT_OPTIONS)
    serialized = voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
    assert isinstance(serialized, list)
    assert serialized


def test_normalize_alarm_levels_filters_invalid_values() -> None:
    assert _normalize_alarm_levels("fault") == ["fault"]
    assert _normalize_alarm_levels(["fault", "warn", "bad"]) == ["fault", "warn"]
    assert _normalize_alarm_levels(None) == []


def test_numeric_string_conversion() -> None:
    assert _to_number_if_possible("123") == 123
    assert _to_number_if_possible("123.45") == 123.45
    assert _to_number_if_possible("text") == "text"


def test_lifetime_sensor_native_value_uses_snapshot_and_store_fallback() -> None:
    class FakeCoordinator:
        def __init__(self, payload: dict[str, Any]) -> None:
            self.data = payload

        def get_stored_accumulator_total(self, inverter_id: str, field_key: str) -> float | None:
            if inverter_id == "inv-1" and field_key == "inv$dischargeToday":
                return 2.75
            return None

    sensor = object.__new__(SofarCloudLifetimeEnergySensor)
    sensor._inverter_id = "inv-1"
    sensor._source_field_key = "inv$dischargeToday"

    sensor.coordinator = FakeCoordinator(
        {
            "inverters": {
                "inv-1": {
                    "energy_accumulators": {
                        "inv$dischargeToday": {"total": 1.25}
                    }
                }
            }
        }
    )
    assert sensor.native_value == 1.25

    sensor.coordinator = FakeCoordinator({"inverters": {"inv-1": {"energy_accumulators": {}}}})
    assert sensor.native_value == 2.75


def test_spec_backed_labels_and_validation() -> None:
    assert describe_response_code(0) == "success"
    assert describe_response_code(603002) == "603002"
    assert is_success_response_code("200") is True
    assert describe_inverter_status(2) == "On-grid"
    assert get_telemetry_field_label("inv$totalActivePower") == "Total active power"
    assert get_telemetry_field_label("inv$totalActivePower", "kW") == "Total active power"
    assert get_telemetry_field_label("inv$sellingToday") == "Selling today"
    assert get_telemetry_field_label("inv$status") == "Status"
    assert get_telemetry_field_label("inv$pv1Cur") == "PV1 Current"


def test_energy_dashboard_sensors_are_total_increasing_and_human_readable() -> None:
    daily_reset_keys = [
        "inv$generationToday",
        "inv$chargeToday",
        "inv$dischargeToday",
        "inv$loadTody",
        "inv$purchaseToday",
        "inv$sellingToday",
    ]

    for key in daily_reset_keys:
        spec = KNOWN_FIELD_SPECS[key]
        assert spec.device_class.name == "ENERGY"
        assert spec.state_class.name == "TOTAL"

    lifetime_keys = [
        "inv$generationTotal",
        "inv$chargeTotal",
        "inv$dischargeTotal",
        "inv$loadTotal",
        "inv$purchaseTotal",
        "inv$sellingTotal",
    ]

    for key in lifetime_keys:
        spec = KNOWN_FIELD_SPECS[key]
        assert spec.device_class.name == "ENERGY"
        assert spec.state_class.name == "TOTAL_INCREASING"

    assert get_telemetry_field_label("inv$generationToday") == "Generation today"
    assert get_telemetry_field_label("inv$generationTotal") == "Generation total"
    assert get_telemetry_field_label("inv$chargeToday") == "Charge today"
    assert get_telemetry_field_label("inv$dischargeToday") == "Discharge today"

    validate_station_history_parameters(1, ["generationPower", "gridPower"])
    validate_station_history_parameters(2, "purchaseValue")

    with pytest.raises(ValueError):
        validate_station_history_parameters(1, ["purchaseValue"])


def test_alarm_metadata_lookup_is_tolerant_and_yaml_consistent() -> None:
    known = get_alarm_metadata("INV_G3_ACPortTempFault", "310")
    assert known.code == "INV_G3_ACPortTempFault"
    assert known.fault_num == "310"
    assert known.name == "Abnormal AC terminal temperature"
    assert known.solution == "Please contact technical support"

    assert ALARM_CODE_LABELS["INV_G3_ACPortTempFault"] == "Abnormal AC terminal temperature"
    assert ALARM_CODE_LABELS["INV_G3_HeatsinkLowTempFault"] == "Radiator low temperature failure"
    assert "INV_G3_ACPortTempFaul" not in ALARM_CODE_METADATA
    assert "INV_G3_HeatsinkLowTem" not in ALARM_CODE_METADATA

    fallback = get_alarm_metadata("CUSTOM_ALARM", "777")
    assert fallback.code == "CUSTOM_ALARM"
    assert fallback.fault_num == "777"
    assert fallback.name == "CUSTOM_ALARM"
    assert fallback.solution is None

    alarm_row = AlarmRow.model_validate({"alarmCode": "CUSTOM_ALARM", "alarmFaultNum": "777"})
    assert alarm_row.alarmCode == "CUSTOM_ALARM"
    assert alarm_row.alarm_metadata.name == "CUSTOM_ALARM"
    assert alarm_row.alarm_metadata.fault_num == "777"
    assert alarm_row.alarm_solution is None

    assert (
        SofarCloudClient.describe_alarm_code("INV_G3_ACPortTempFault")
        == "Abnormal AC terminal temperature"
    )

    spec = yaml.safe_load(
        (
            Path(__file__).resolve().parents[1]
            / "custom_components"
            / "sofarcloud"
            / "openapi"
            / "sofarcloud.openapi.yaml"
        ).read_text(encoding="utf-8")
    )
    alarm_schema = spec["components"]["schemas"]["AlarmCode"]
    known_values = alarm_schema["x-known-values"]
    descriptions = alarm_schema["x-enumDescriptions"]
    metadata = alarm_schema["x-alarmCodeMetadata"]
    assert len(known_values) == len(descriptions) == len(metadata)
    assert set(known_values) == set(metadata.keys())


@pytest.mark.anyio
async def test_diagnostics_redacts_secrets() -> None:
    entry = SimpleNamespace(
        entry_id="entry1",
        title="SofarCloud (acct)",
        data={
            "app_id": "id",
            "app_secret": "secret-value",
            "password": "pw-value",
            "base_url": "https://eu.sofarcloud.com/api/openapi",
        },
        options={},
    )

    coordinator = SimpleNamespace(
        data={
            "inverters": {
                "inv1": {
                    "device": {"deviceSn": "SN1", "deviceType": 1},
                    "realtime": {"fieldList": [{"key": "inv$totalActivePower", "value": "5.2"}]},
                }
            },
            "device_type_counts": {"1": 1},
        },
        last_update_success=True,
        last_exception=None,
    )

    hass = SimpleNamespace(data={"sofarcloud": {"entry1": {"coordinator": coordinator}}})

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diagnostics)
    assert "secret-value" not in text
    assert "pw-value" not in text


def test_refresh_endpoint_not_invented_in_integration_files() -> None:
    base = Path("custom_components/sofarcloud")
    text = "\n".join(path.read_text(encoding="utf-8") for path in base.glob("*.py"))

    forbidden_tokens = [
        "/refresh",
        "/refreshToken",
        "/account/v2/refresh",
    ]
    for token in forbidden_tokens:
        assert token not in text
