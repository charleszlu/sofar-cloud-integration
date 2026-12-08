"""Tests for work mode validation, API request shape, and select entity.

Pure-Python tests run unconditionally. HA-dependent tests are skipped when
homeassistant is not installed in the test environment.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from custom_components.sofarcloud.core.definitions import (
    describe_energy_storage_work_mode,
    parse_energy_storage_work_mode,
)
from custom_components.sofarcloud.core.enums import (
    ChargeSource,
    EnergyStorageWorkMode,
    PassiveModeType,
)
from custom_components.sofarcloud.core.models import EnergyStorageSetRequest

# HA-dependent symbols are imported lazily so pure tests always run.
try:
    from homeassistant.exceptions import ServiceValidationError as _SVE
    from custom_components.sofarcloud.work_mode import (
        WORK_MODE_SELECT_OPTIONS,
        SofarCloudWorkModeSelect,
        validate_and_build_params,
    )
    _HA_AVAILABLE = True
except ImportError:
    _HA_AVAILABLE = False
    _SVE = Exception  # type: ignore[assignment,misc]

_requires_ha = pytest.mark.skipif(not _HA_AVAILABLE, reason="homeassistant not installed")


def test_openapi_work_mode_read_and_result() -> None:
    spec_path = (
        Path(__file__).resolve().parents[1]
        / "custom_components/sofarcloud/openapi/sofarcloud.openapi.yaml"
    )
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    paths = spec["paths"]
    read = paths["/deviceCmd/v2/energyStorage/read"]["post"]
    media_type = "application/json"
    body = read["requestBody"]["content"][media_type]
    assert body["schema"] == {"$ref": "#/components/schemas/DeviceSnRequest"}
    assert set(body["examples"]["byDeviceSn"]["value"]) == {"deviceSn"}
    accepted = read["responses"]["200"]["content"][media_type]
    assert accepted["examples"]["accepted"]["value"]["code"] == "0"
    assert isinstance(accepted["examples"]["accepted"]["value"]["data"]["requestId"], str)
    assert "traceId" not in accepted["schema"].get("required", [])
    assert "callbacks" not in read

    result_path = paths["/deviceCmd/v2/energyStorage/read/result"]
    assert set(result_path) == {"get"}
    result = result_path["get"]
    assert "requestBody" not in result
    assert any(
        p["name"] == "requestId" and p["in"] == "query" and p["required"]
        and p["schema"]["type"] == "string"
        for p in result["parameters"]
    )
    result_content = result["responses"]["200"]["content"][media_type]
    schema = result_content["schema"]["properties"]
    data_schema = schema["data"]["properties"]
    assert data_schema["callBackUrl"]["type"] == "string"
    assert data_schema["params"]["properties"]["timing"]["items"] == {
        "$ref": "#/components/schemas/TimingRule"
    }
    example = result_content["examples"]["timing"]["value"]
    assert example["code"] == "0"
    assert example["data"]["callBackUrl"] == ""
    assert example["data"]["mode"] == 2
    rules = example["data"]["params"]["timing"]
    assert [rule["ruleNo"] for rule in rules] == [0, 1, 2, 3]
    assert rules[0]["disChargeEnable"] == 1
    assert rules[1]["disChargeEnable"] == 0


# ---------------------------------------------------------------------------
# Label helpers
# ---------------------------------------------------------------------------


def test_describe_all_modes() -> None:
    assert describe_energy_storage_work_mode(0) == "Self-consumption"
    assert describe_energy_storage_work_mode(1) == "Time of use"
    assert describe_energy_storage_work_mode(2) == "Timing"
    assert describe_energy_storage_work_mode(3) == "Passive"
    assert describe_energy_storage_work_mode(4) == "Peak shaving"
    assert describe_energy_storage_work_mode(5) == "Off-grid"
    assert describe_energy_storage_work_mode(6) == "Generator"


def test_parse_mode_by_label() -> None:
    assert parse_energy_storage_work_mode("Self-consumption") == 0
    assert parse_energy_storage_work_mode("Time of use") == 1
    assert parse_energy_storage_work_mode("Generator") == 6


def test_parse_mode_by_int_value() -> None:
    assert parse_energy_storage_work_mode(0) == 0
    assert parse_energy_storage_work_mode("4") == 4


def test_parse_mode_unknown_raises() -> None:
    with pytest.raises(ValueError):
        parse_energy_storage_work_mode("Feed-in priority")
    with pytest.raises(ValueError):
        parse_energy_storage_work_mode(99)


@_requires_ha
def test_select_options_do_not_include_feed_in_priority() -> None:
    for opt in WORK_MODE_SELECT_OPTIONS:
        assert "feed" not in opt.lower()
    assert len(WORK_MODE_SELECT_OPTIONS) == 7


# ---------------------------------------------------------------------------
# Mode 0 – self-consumption
# ---------------------------------------------------------------------------


@_requires_ha
def test_mode_0_accepts_no_params() -> None:
    result = validate_and_build_params(EnergyStorageWorkMode.SELF_CONSUMPTION, None)
    assert result is None


@_requires_ha
def test_mode_0_ignores_extra_params() -> None:
    # params argument is accepted but returns None
    result = validate_and_build_params(EnergyStorageWorkMode.SELF_CONSUMPTION, {"irrelevant": 1})
    assert result is None


# ---------------------------------------------------------------------------
# Mode 1 – time of use
# ---------------------------------------------------------------------------


def _minimal_tou_rule(rule_no: int = 0) -> dict:
    return {
        "ruleNo": rule_no,
        "enable": 1,
        "startTime": "00:00",
        "endTime": "10:00",
        "stopSoc": 30,
        "chargePower": 1000,
        "ruleStartDate": "08-04",
        "ruleEndDate": "12-31",
        "weekDay": [1, 2, 3, 4, 5, 6, 7],
    }


def test_mode_1_validates_tou_rule() -> None:
    params = validate_and_build_params(1, {"timeOfUse": [_minimal_tou_rule()]})
    assert params is not None
    assert params.timeOfUse is not None
    assert params.timeOfUse[0].ruleNo == 0


def test_mode_1_rejects_bad_rule_no() -> None:
    with pytest.raises(ServiceValidationError, match="ruleNo"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "ruleNo": 9}]})


def test_mode_1_rejects_bad_weekday() -> None:
    with pytest.raises(ServiceValidationError, match="weekDay"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "weekDay": [0, 8]}]})


def test_mode_1_rejects_bad_time_format() -> None:
    with pytest.raises(ServiceValidationError, match="startTime"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "startTime": "25:00"}]})


def test_mode_1_rejects_bad_date_format() -> None:
    with pytest.raises(ServiceValidationError, match="ruleStartDate"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "ruleStartDate": "2024-01-01"}]})


def test_mode_1_rejects_stop_soc_out_of_range() -> None:
    with pytest.raises(ServiceValidationError, match="stopSoc"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "stopSoc": 20}]})
    with pytest.raises(ServiceValidationError, match="stopSoc"):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "stopSoc": 101}]})


def test_mode_1_rejects_negative_charge_power() -> None:
    with pytest.raises(ServiceValidationError):
        validate_and_build_params(1, {"timeOfUse": [{**_minimal_tou_rule(), "chargePower": -1}]})


def test_mode_1_requires_params() -> None:
    with pytest.raises(ServiceValidationError):
        validate_and_build_params(1, None)


# ---------------------------------------------------------------------------
# Mode 2 – timing
# ---------------------------------------------------------------------------


def _minimal_timing_rule(rule_no: int = 0) -> dict:
    return {
        "ruleNo": rule_no,
        "chargeEnable": 1,
        "dischargeEnable": 0,
        "chargeStartTime": "06:00",
        "chargeEndTime": "10:00",
        "dischargeStartTime": "18:00",
        "dischargeEndTime": "22:00",
        "chargePower": 2000,
        "dischargePower": 1500,
    }


def test_mode_2_validates_timing_rule() -> None:
    params = validate_and_build_params(2, {"timing": [_minimal_timing_rule()]})
    assert params is not None
    assert params.timing is not None
    assert params.timing[0].ruleNo == 0


def test_mode_2_rejects_bad_rule_no() -> None:
    with pytest.raises(ServiceValidationError, match="ruleNo"):
        validate_and_build_params(2, {"timing": [{**_minimal_timing_rule(), "ruleNo": 4}]})


def test_mode_2_rejects_bad_time() -> None:
    with pytest.raises(ServiceValidationError, match="chargeStartTime"):
        validate_and_build_params(2, {"timing": [{**_minimal_timing_rule(), "chargeStartTime": "bad"}]})


# ---------------------------------------------------------------------------
# Mode 3 – passive
# ---------------------------------------------------------------------------


def test_mode_3_validates_passive() -> None:
    params = validate_and_build_params(3, {"passive": {"type": 1, "chargePower": 500}})
    assert params is not None
    assert params.passive is not None
    assert params.passive.type == PassiveModeType.CHARGE
    assert params.passive.chargePower == 500


def test_mode_3_rejects_invalid_type() -> None:
    with pytest.raises(ServiceValidationError, match="passive.type"):
        validate_and_build_params(3, {"passive": {"type": 9}})


def test_mode_3_rejects_negative_charge_power() -> None:
    with pytest.raises(ServiceValidationError):
        validate_and_build_params(3, {"passive": {"type": 2, "chargePower": -100}})


# ---------------------------------------------------------------------------
# Mode 4 – peak shaving
# ---------------------------------------------------------------------------


def test_mode_4_validates_peak_shaving() -> None:
    params = validate_and_build_params(4, {"peakShaving": {"purchasePowerLimit": 5000}})
    assert params is not None
    assert params.peakShaving is not None
    assert params.peakShaving.purchasePowerLimit == 5000


def test_mode_4_rejects_missing_purchase_power_limit() -> None:
    with pytest.raises(ServiceValidationError, match="purchasePowerLimit"):
        validate_and_build_params(4, {"peakShaving": {}})


def test_mode_4_rejects_negative() -> None:
    with pytest.raises(ServiceValidationError):
        validate_and_build_params(4, {"peakShaving": {"purchasePowerLimit": -1}})


# ---------------------------------------------------------------------------
# Mode 5 – off-grid
# ---------------------------------------------------------------------------


def test_mode_5_validates_off_grid() -> None:
    params = validate_and_build_params(
        5, {"offGrid": {"chargeSource": 0, "generatorMaxPower": 10, "gridMaxPower": 20}}
    )
    assert params is not None
    assert params.offGrid is not None
    assert params.offGrid.chargeSource == ChargeSource.CHARGE_FROM_GRID


def test_mode_5_rejects_bad_charge_source() -> None:
    with pytest.raises(ServiceValidationError, match="chargeSource"):
        validate_and_build_params(5, {"offGrid": {"chargeSource": 5}})


def test_mode_5_rejects_negative_power() -> None:
    with pytest.raises(ServiceValidationError):
        validate_and_build_params(5, {"offGrid": {"chargeSource": 1, "generatorMaxPower": -1}})


# ---------------------------------------------------------------------------
# Mode 6 – generator
# ---------------------------------------------------------------------------


def test_mode_6_validates_generator() -> None:
    params = validate_and_build_params(6, {"generator": {"maxPower": 10}})
    assert params is not None
    assert params.generator is not None
    assert params.generator.maxPower == 10


def test_mode_6_rejects_missing_max_power() -> None:
    with pytest.raises(ServiceValidationError, match="maxPower"):
        validate_and_build_params(6, {"generator": {}})


# ---------------------------------------------------------------------------
# API request shape
# ---------------------------------------------------------------------------


def test_request_path_is_correct_endpoint() -> None:
    from custom_components.sofarcloud.const import UNSAFE_COMMAND_ENDPOINTS
    assert "/deviceCmd/v2/energyStorage/set" in UNSAFE_COMMAND_ENDPOINTS


def test_request_body_shape_for_self_consumption() -> None:
    req = EnergyStorageSetRequest(deviceSn="SN-TEST", mode=0)
    body = req.model_dump(exclude_none=True)
    assert body["deviceSn"] == "SN-TEST"
    assert body["mode"] == 0
    assert "callBackUrl" not in body
    assert "params" not in body


def test_request_body_shape_for_tou() -> None:
    from custom_components.sofarcloud.core.models import (
        EnergyStorageParams,
        TimeOfUseRule,
    )
    params = EnergyStorageParams(
        timeOfUse=[TimeOfUseRule(ruleNo=0, enable=1, startTime="00:00", endTime="10:00")]
    )
    req = EnergyStorageSetRequest(deviceSn="SN-TEST", mode=1, params=params)
    body = req.model_dump(exclude_none=True)
    assert body["mode"] == 1
    assert "params" in body
    assert "timeOfUse" in body["params"]


def test_callback_url_included_only_when_provided() -> None:
    req_with = EnergyStorageSetRequest(deviceSn="SN", mode=0, callBackUrl="https://cb.example.com")
    req_without = EnergyStorageSetRequest(deviceSn="SN", mode=0)
    assert "callBackUrl" in req_with.model_dump(exclude_none=True)
    assert "callBackUrl" not in req_without.model_dump(exclude_none=True)


def test_wrong_params_key_for_mode_is_caught() -> None:
    # Providing timing params for mode 1 (tou) should fail because timeOfUse is missing
    with pytest.raises(ServiceValidationError, match="timeOfUse"):
        validate_and_build_params(1, {"timing": [_minimal_timing_rule()]})


# ---------------------------------------------------------------------------
# Current mode telemetry — confirmed not present
# ---------------------------------------------------------------------------


def test_no_work_mode_telemetry_field_in_sample_payload() -> None:
    import json
    from pathlib import Path

    sample = Path("custom_components/sofarcloud/openapi/sample_realtime_response.json")
    data = json.loads(sample.read_text())
    field_list = data.get("fieldList", [])
    keys = {item.get("key", "") for item in field_list}
    work_mode_like = {k for k in keys if "workmode" in k.lower() or "work_mode" in k.lower()}
    assert not work_mode_like, (
        f"Unexpected work-mode telemetry fields found: {work_mode_like}. "
        "If a real field was added, update the select entity to read it and remove this assertion."
    )


@_requires_ha
def test_select_entity_attributes_expose_mode_state_source_unknown() -> None:
    from custom_components.sofarcloud.work_mode import SofarCloudWorkModeSelect

    class FakeCoordinator:
        data = {"inverters": {}}
        last_update_success = True

    class FakeEntry:
        entry_id = "test-entry"

    entity = object.__new__(SofarCloudWorkModeSelect)
    entity.coordinator = FakeCoordinator()
    entity._entry = FakeEntry()
    entity._inverter_id = "inv-1"
    entity._last_commanded_mode = None
    entity._last_command_request_id = None
    entity._last_command_time = None
    entity._last_command_accepted_monotonic = None

    attrs = entity.extra_state_attributes
    assert attrs["mode_state_source"] == "unknown"
    assert attrs["last_commanded_mode"] is None
    assert attrs["feed_in_priority_supported"] is False
