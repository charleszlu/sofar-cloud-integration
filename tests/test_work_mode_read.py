from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from custom_components.sofarcloud.core.client import SofarCloudClient
from custom_components.sofarcloud.core.exceptions import ErrorContext, SofarCloudAPIError
from custom_components.sofarcloud.core.models import EnergyStorageReadResult
from custom_components.sofarcloud.work_mode_params import SofarCloudWorkModeParamsStore
from custom_components.sofarcloud.work_mode_reader import WorkModeReader


def test_read_retries_same_request_then_dispatches_again() -> None:
    client = Mock(spec=SofarCloudClient)
    client.read_energy_storage_mode.side_effect = ["first", "second"]
    error = SofarCloudAPIError(ErrorContext(endpoint="result", message="Not ready"))
    result = EnergyStorageReadResult(deviceSn="SN", mode=2)
    client.get_energy_storage_read_result.side_effect = [error, error, error, result]
    reader = WorkModeReader(client)

    for _ in range(3):
        with pytest.raises(SofarCloudAPIError, match="Not ready"):
            reader.read("SN")
    assert reader.read("SN")[0] == result
    assert client.read_energy_storage_mode.call_args_list == [call("SN"), call("SN")]
    assert client.get_energy_storage_read_result.call_args_list == [
        call("first"), call("first"), call("first"), call("second")
    ]


def test_read_retains_dispatch_time_when_retrying() -> None:
    client = Mock(spec=SofarCloudClient)
    client.read_energy_storage_mode.return_value = "first"
    client.get_energy_storage_read_result.side_effect = [
        SofarCloudAPIError(ErrorContext(endpoint="result", message="Not ready")),
        EnergyStorageReadResult(deviceSn="SN", mode=2),
    ]
    reader = WorkModeReader(client)
    with patch("custom_components.sofarcloud.work_mode_reader.monotonic", return_value=10):
        with pytest.raises(SofarCloudAPIError):
            reader.read("SN")
    with patch("custom_components.sofarcloud.work_mode_reader.monotonic", return_value=20):
        result, started_at = reader.read("SN")
    assert result.mode == 2
    assert started_at == 10
    client.read_energy_storage_mode.assert_called_once_with("SN")


@pytest.mark.parametrize(
    "result",
    [
        EnergyStorageReadResult(deviceSn="OTHER", mode=2),
        EnergyStorageReadResult(deviceSn="SN", mode=99),
    ],
)
def test_read_rejects_mismatched_device_or_unknown_mode(result: EnergyStorageReadResult) -> None:
    client = Mock(spec=SofarCloudClient)
    client.read_energy_storage_mode.return_value = "123"
    client.get_energy_storage_read_result.return_value = result
    reader = WorkModeReader(client)
    with pytest.raises(SofarCloudAPIError):
        reader.read("SN")


def test_device_values_update_until_a_draft_is_saved() -> None:
    store = object.__new__(SofarCloudWorkModeParamsStore)
    store._data = {}
    store._device_data = {}
    store._dirty = False
    first = {"timing": [{"ruleNo": 0, "chargePower": 1000}]}
    second = {"timing": [{"ruleNo": 0, "chargePower": 2000}]}
    store.set_device_mode("entry", "SN", 2, first)
    assert store.get_mode_raw("entry", "SN", 2) == first
    assert store.get_mode_raw("entry", "SN", 1) is None
    assert not store._dirty

    store.set_device_mode("entry", "SN", 2, second)
    assert store.get_mode_raw("entry", "SN", 2) == second
    draft = store.get_mode_raw("entry", "SN", 2)
    assert draft is not None
    draft["timing"][0]["chargePower"] = 3000
    assert store.get_mode_raw("entry", "SN", 2) == second
    store.set_mode_raw("entry", "SN", 2, draft)
    store.set_device_mode("entry", "SN", 2, first)
    assert store.has_mode_draft("entry", "SN", 2)
    assert store.get_mode_raw("entry", "SN", 2) == draft
    store.set_device_mode("entry", "SN", 1, {"timeOfUse": []})
    assert store.get_mode_raw("entry", "SN", 1) == {"timeOfUse": []}
    assert store.get_mode_raw("entry", "SN", 2) == draft


def test_coordinator_and_entities_show_read_values_and_preserve_drafts() -> None:
    pytest.importorskip("homeassistant")
    from custom_components.sofarcloud.coordinator import SofarCloudDataUpdateCoordinator
    from custom_components.sofarcloud.work_mode import SofarCloudWorkModeSelect
    from custom_components.sofarcloud.work_mode_rules import TimingRuleChargeStartTime

    store = object.__new__(SofarCloudWorkModeParamsStore)
    store._data = {}
    store._device_data = {}
    store._dirty = False

    client = Mock(spec=SofarCloudClient)
    device = Mock()
    device.model_dump.return_value = {"deviceSn": "SN", "deviceType": 1}
    client.list_devices.return_value = SimpleNamespace(rows=[device])
    client.get_device_realtime.return_value.model_dump.return_value = {}
    client.read_energy_storage_mode.side_effect = ["123", "456", "789"]
    client.set_energy_storage_mode.return_value = {"requestId": "command"}
    failure = SofarCloudAPIError(ErrorContext(endpoint="result", message="Not ready"))
    client.get_energy_storage_read_result.side_effect = [
        EnergyStorageReadResult.model_validate({
            "deviceSn": "SN", "mode": 2,
            "params": {"timing": [{
                "ruleNo": 0, "chargeEnable": 1, "disChargeEnable": 1,
                "chargeStartTime": "11:00",
            }]},
        }),
        EnergyStorageReadResult.model_validate({
            "deviceSn": "SN", "mode": 2,
            "params": {"timing": [{
                "ruleNo": 0, "chargeEnable": 1, "disChargeEnable": 1,
                "chargeStartTime": "10:00",
            }]},
        }),
        failure,
    ]

    class FakeHass:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    entry = SimpleNamespace(entry_id="entry", async_on_unload=lambda callback: None)
    options = {
        "enable_work_mode_control": True,
        "enable_lifetime_energy_sensors": False,
    }
    coordinator = SofarCloudDataUpdateCoordinator(
        FakeHass(), client, entry, options, accumulator_store=None, work_mode_params_store=store
    )
    coordinator.data = {"inverters": {"SN": {"work_mode_error": "Not ready"}}}
    select = SofarCloudWorkModeSelect(coordinator, coordinator.entry, "SN", store)
    assert select.current_option is None
    assert select.extra_state_attributes["mode_state_source"] == "unknown"
    coordinator.data = asyncio.run(coordinator._async_update_data())
    field = TimingRuleChargeStartTime(
        coordinator, coordinator.entry, "SN", store, 0, "start", "Start"
    )
    assert select.current_option == "Timing"
    assert select.extra_state_attributes["mode_state_source"] == "device"
    assert select.extra_state_attributes["params_source"] == "device"
    assert field.native_value == "11:00"
    client.set_energy_storage_mode.assert_not_called()
    select.hass = coordinator.hass
    select.async_write_ha_state = Mock()
    asyncio.run(select.async_select_option("Self-consumption"))
    assert client.set_energy_storage_mode.call_count == 1
    assert select.current_option == "Self-consumption"
    assert select.extra_state_attributes["mode_state_source"] == "pending"
    assert select.extra_state_attributes["last_read_mode"] == "Timing"
    assert select.extra_state_attributes["last_commanded_mode"] == "Self-consumption"
    coordinator.last_update_success = False
    assert select.extra_state_attributes["mode_state_source"] == "pending"
    coordinator.last_update_success = True

    coordinator.data = asyncio.run(coordinator._async_update_data())
    assert field.native_value == "10:00"
    field._write_field("12:00")
    coordinator.data = asyncio.run(coordinator._async_update_data())
    assert field.native_value == "12:00"
    assert select.current_option == "Timing"
    assert select.extra_state_attributes["params_source"] == "draft"
    assert select.extra_state_attributes["mode_state_source"] == "stale"
    assert "Not ready" in select.extra_state_attributes["mode_read_error"]
    assert select.extra_state_attributes["read_params"]["timing"][0]["chargeStartTime"] == "10:00"
    coordinator.options["enable_work_mode_control"] = False
    coordinator.data = asyncio.run(coordinator._async_update_data())
    assert client.read_energy_storage_mode.call_count == 3
    assert client.get_energy_storage_read_result.call_count == 3


def test_select_reconciles_only_reads_dispatched_after_latest_accepted_command() -> None:
    pytest.importorskip("homeassistant")
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.sofarcloud.work_mode import SofarCloudWorkModeSelect

    class FakeHass:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    store = object.__new__(SofarCloudWorkModeParamsStore)
    store._data = {}
    store._device_data = {}
    store._dirty = False
    store.async_save_if_dirty = AsyncMock()
    store.set_mode_raw("entry", "SN", 2, {"timing": [{"ruleNo": 0, "chargePower": 1000}]})
    client = Mock(spec=SofarCloudClient)
    client.set_energy_storage_mode.side_effect = [
        {"requestId": "first"},
        SofarCloudAPIError(ErrorContext(endpoint="set", message="Rejected")),
        {"requestId": "second"},
        {"requestId": "third"},
    ]
    observation = {"mode": 2, "params": None, "read_at": "first", "read_started_monotonic": 5}
    payload = {"device": {"deviceSn": "SN"}, "work_mode": observation}
    coordinator = SimpleNamespace(
        data={"inverters": {"SN": payload}}, client=client, hass=FakeHass(),
        last_update_success=True,
    )
    select = SofarCloudWorkModeSelect(coordinator, SimpleNamespace(entry_id="entry"), "SN", store)
    select.hass = coordinator.hass
    select.async_write_ha_state = Mock()

    with patch("custom_components.sofarcloud.work_mode.monotonic", side_effect=[10, 20, 30]):
        asyncio.run(select.async_select_option("Self-consumption"))
        with pytest.raises(HomeAssistantError, match="Rejected"):
            asyncio.run(select.async_select_option("Timing"))
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["last_command_request_id"] == "first"

        asyncio.run(select.async_select_option("Timing"))
        payload["work_mode"] = {
            "mode": 0, "params": None, "read_at": "old result", "read_started_monotonic": 15,
        }
        assert select.current_option == "Timing"
        assert select.extra_state_attributes["mode_state_source"] == "pending"
        assert select.extra_state_attributes["last_read_mode"] == "Self-consumption"

        payload["work_mode_error"] = "Not ready"
        assert select.current_option == "Timing"
        assert select.extra_state_attributes["mode_read_error"] == "Not ready"
        del payload["work_mode_error"]
        payload["work_mode"]["read_started_monotonic"] = 21
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["mode_state_source"] == "device"

        asyncio.run(select.async_select_option("Self-consumption"))
        assert select.extra_state_attributes["mode_state_source"] == "pending"
        payload["work_mode"]["read_started_monotonic"] = 31
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["mode_state_source"] == "device"


def test_inflight_read_does_not_clear_pending_selection() -> None:
    pytest.importorskip("homeassistant")
    from custom_components.sofarcloud.coordinator import SofarCloudDataUpdateCoordinator
    from custom_components.sofarcloud.work_mode import SofarCloudWorkModeSelect

    class FakeHass:
        async def async_add_executor_job(self, func, *args):
            return func(*args)

    store = object.__new__(SofarCloudWorkModeParamsStore)
    store._data = {}
    store._device_data = {}
    store._dirty = False
    client = Mock(spec=SofarCloudClient)
    device = Mock()
    device.model_dump.return_value = {"deviceSn": "SN", "deviceType": 1}
    client.list_devices.return_value = SimpleNamespace(rows=[device])
    client.get_device_realtime.return_value.model_dump.return_value = {}
    client.read_energy_storage_mode.side_effect = ["old", "new"]
    client.get_energy_storage_read_result.side_effect = [
        SofarCloudAPIError(ErrorContext(endpoint="result", message="Not ready")),
        EnergyStorageReadResult(deviceSn="SN", mode=2),
        EnergyStorageReadResult(deviceSn="SN", mode=0),
    ]
    client.set_energy_storage_mode.return_value = {"requestId": "command"}
    entry = SimpleNamespace(entry_id="entry", async_on_unload=lambda callback: None)
    coordinator = SofarCloudDataUpdateCoordinator(
        FakeHass(), client, entry,
        {"enable_work_mode_control": True, "enable_lifetime_energy_sensors": False},
        accumulator_store=None, work_mode_params_store=store,
    )
    select = SofarCloudWorkModeSelect(coordinator, entry, "SN", store)
    select.hass = coordinator.hass
    select.async_write_ha_state = Mock()

    with (
        patch("custom_components.sofarcloud.work_mode_reader.monotonic", side_effect=[5, 11]),
        patch("custom_components.sofarcloud.work_mode.monotonic", return_value=10),
    ):
        coordinator.data = asyncio.run(coordinator._async_update_data())
        asyncio.run(select.async_select_option("Self-consumption"))
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["last_read_mode"] is None

        coordinator.data = asyncio.run(coordinator._async_update_data())
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["mode_state_source"] == "pending"
        assert select.extra_state_attributes["last_read_mode"] == "Timing"

        coordinator.data = asyncio.run(coordinator._async_update_data())
        assert select.current_option == "Self-consumption"
        assert select.extra_state_attributes["mode_state_source"] == "device"
    assert client.get_energy_storage_read_result.call_args_list == [
        call("old"), call("old"), call("new"),
    ]
