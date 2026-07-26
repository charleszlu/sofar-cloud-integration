from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

homeassistant = pytest.importorskip("homeassistant")

from homeassistant.exceptions import HomeAssistantError

from custom_components.sofarcloud.const import (
    DOMAIN,
    OPTION_ACKNOWLEDGE_CONTROL_RISK,
    OPTION_ENABLE_CONTROL_ENTITIES,
)
from custom_components.sofarcloud.switch import async_setup_entry
from custom_components.sofarcloud.switch import SofarCloudRemotePowerSwitch


class FakeCoordinator:
    def __init__(self, client: Any, inverter_payload: dict[str, Any]) -> None:
        self.client = client
        self.data = {"inverters": inverter_payload}
        self.refresh_count = 0

    async def async_request_refresh(self) -> None:
        self.refresh_count += 1


class FakeHass:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[int] = []
        self.response: dict[str, Any] = {"requestId": "req-1"}
        self.raise_exc: Exception | None = None

    def power_on_or_off(self, request: Any) -> dict[str, Any]:
        self.calls.append(request.onOff)
        if self.raise_exc is not None:
            raise self.raise_exc
        return self.response


def _build_switch(client: FakeClient) -> SofarCloudRemotePowerSwitch:
    coordinator = FakeCoordinator(
        client,
        {
            "inv-1": {
                "device": {
                    "deviceSn": "SN-1",
                    "deviceName": "Inverter 1",
                    "deviceModel": "HYD-X",
                },
                "realtime": {"fieldList": []},
            }
        },
    )
    entry = SimpleNamespace(entry_id="entry1")
    switch = SofarCloudRemotePowerSwitch(coordinator, entry, "inv-1")
    switch.hass = FakeHass()  # type: ignore[assignment]
    return switch


@pytest.mark.anyio
async def test_switch_turn_on_calls_documented_power_on(client_sleep_patch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    switch = _build_switch(fake_client)

    await switch.async_turn_on()

    assert fake_client.calls == [1]


@pytest.mark.anyio
async def test_switch_turn_off_calls_documented_power_off(client_sleep_patch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    switch = _build_switch(fake_client)

    await switch.async_turn_off()

    assert fake_client.calls == [0]


@pytest.mark.anyio
async def test_request_id_is_stored_as_attribute(client_sleep_patch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    fake_client.response = {"requestId": "REQ-XYZ"}
    switch = _build_switch(fake_client)

    await switch.async_turn_on()

    attrs = switch.extra_state_attributes
    assert attrs["last_request_id"] == "REQ-XYZ"


@pytest.mark.anyio
async def test_command_failure_raises_homeassistant_error(client_sleep_patch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    fake_client.raise_exc = RuntimeError("boom")
    switch = _build_switch(fake_client)

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_on()


@pytest.mark.anyio
async def test_command_not_retried_automatically(client_sleep_patch: pytest.MonkeyPatch) -> None:
    class SingleFailureClient(FakeClient):
        def power_on_or_off(self, request: Any) -> dict[str, Any]:
            self.calls.append(request.onOff)
            raise RuntimeError("one failure")

    fake_client = SingleFailureClient()
    switch = _build_switch(fake_client)

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_on()

    assert fake_client.calls == [1]


@pytest.mark.anyio
async def test_switch_setup_not_created_when_controls_disabled() -> None:
    hass = FakeHass()
    coordinator = FakeCoordinator(FakeClient(), {"inv-1": {"device": {"deviceSn": "SN-1"}, "realtime": {}}})
    entry = SimpleNamespace(entry_id="entry1")
    hass.data = {
        DOMAIN: {
            entry.entry_id: {
                "coordinator": coordinator,
                "options": {
                    OPTION_ENABLE_CONTROL_ENTITIES: False,
                    OPTION_ACKNOWLEDGE_CONTROL_RISK: True,
                },
            }
        }
    }

    created: list[Any] = []

    def add_entities(entities: list[Any]) -> None:
        created.extend(entities)

    await async_setup_entry(hass, entry, add_entities)
    assert created == []


@pytest.mark.anyio
async def test_switch_setup_created_only_with_controls_and_acknowledgement() -> None:
    hass = FakeHass()
    coordinator = FakeCoordinator(FakeClient(), {"inv-1": {"device": {"deviceSn": "SN-1"}, "realtime": {}}})
    entry = SimpleNamespace(entry_id="entry1")
    hass.data = {
        DOMAIN: {
            entry.entry_id: {
                "coordinator": coordinator,
                "options": {
                    OPTION_ENABLE_CONTROL_ENTITIES: True,
                    OPTION_ACKNOWLEDGE_CONTROL_RISK: True,
                },
            }
        }
    }

    created: list[Any] = []

    def add_entities(entities: list[Any]) -> None:
        created.extend(entities)

    await async_setup_entry(hass, entry, add_entities)
    assert len(created) == 1


@pytest.mark.anyio
async def test_command_failure_message_is_secret_safe(client_sleep_patch: pytest.MonkeyPatch) -> None:
    fake_client = FakeClient()
    fake_client.raise_exc = RuntimeError("token=abc password=secret")
    switch = _build_switch(fake_client)

    with pytest.raises(HomeAssistantError) as exc:
        await switch.async_turn_on()

    text = str(exc.value)
    assert "token=abc" not in text
    assert "password=secret" not in text


def test_control_entity_is_disabled_by_default() -> None:
    fake_client = FakeClient()
    switch = _build_switch(fake_client)
    assert switch.entity_registry_enabled_default is False


def test_no_power_control_or_energy_storage_mode_entities_created() -> None:
    text = open("custom_components/sofarcloud/switch.py", "r", encoding="utf-8").read()
    assert "set_power_control" not in text
    assert "set_energy_storage_mode" not in text


@pytest.fixture
def client_sleep_patch(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    async def _noop_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("custom_components.sofarcloud.switch.asyncio.sleep", _noop_sleep)
    return monkeypatch
