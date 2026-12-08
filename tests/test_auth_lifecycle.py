from __future__ import annotations

import json
import os
from typing import Any, Dict, List

import httpx
import pytest

from custom_components.sofarcloud.core.client import SofarCloudClient
from custom_components.sofarcloud.core.exceptions import SofarCloudAPIError, SofarCloudAuthError
from custom_components.sofarcloud.core.models import PowerOnOffRequest


def _ok_payload(data: Dict[str, Any] | None = None, code: str = "200") -> Dict[str, Any]:
    return {
        "traceId": "trace-1",
        "code": code,
        "message": "ok",
        "data": data if data is not None else {},
    }


def _token_payload(token: str = "access-1", refresh: str = "refresh-1", code: str = "200") -> Dict[str, Any]:
    return _ok_payload(data={"token": token, "refreshToken": refresh}, code=code)


@pytest.fixture
def client() -> SofarCloudClient:
    return SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="super-secret-password",
        retry_backoff_seconds=0.0,
    )


def test_token_endpoint_request_body_and_no_auth_header(client: SofarCloudClient, httpx_mock: Any) -> None:
    def token_callback(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/account/v2/token")
        assert "Authorization" not in request.headers
        body = request.read().decode("utf-8")
        assert '"appId":"app-id"' in body
        assert '"appSecret":"app-secret"' in body
        assert '"accountName":"user@example.com"' in body
        assert '"accountType":3' in body
        assert '"password":"super-secret-password"' in body
        return httpx.Response(status_code=200, json=_token_payload())

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    token_data = client.authenticate()
    assert token_data.token == "access-1"
    assert token_data.refreshToken == "refresh-1"


def test_token_response_stores_both_tokens(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(token="access-A", refresh="refresh-B"),
    )
    client.authenticate()
    record = client._auth.get_record()
    assert record is not None
    assert record.access_token == "access-A"
    assert record.refresh_token == "refresh-B"


def test_authorization_header_on_protected_requests(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(token="token-xyz", refresh="refresh-xyz"),
    )

    def interface_callback(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer token-xyz"
        return httpx.Response(status_code=200, json=_ok_payload(data={"interface": ["/device/v2/page"]}))

    httpx_mock.add_callback(
        interface_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
    )
    result = client.get_interfaces()
    assert result.interface == ["/device/v2/page"]


def test_energy_storage_read_dispatch_and_result(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(token="token-xyz"),
    )

    def dispatch(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-xyz"
        assert json.loads(request.content) == {"deviceSn": "SN-TEST"}
        return httpx.Response(200, json={"code": "0", "data": {"requestId": "123"}})

    def result(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-xyz"
        assert request.url.params["requestId"] == "123"
        assert request.content == b""
        return httpx.Response(200, json=_ok_payload({
            "deviceSn": "SN-TEST",
            "mode": 2,
            "callBackUrl": "",
            "params": {"timing": [
                {"ruleNo": 0, "chargeEnable": 1, "disChargeEnable": 1,
                 "chargeStartTime": "11:00", "chargePower": 10000},
                {"ruleNo": 1, "chargeEnable": 0, "disChargeEnable": 0},
            ]},
        }, code="0"))

    httpx_mock.add_callback(
        dispatch, method="POST",
        url="https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/energyStorage/read",
    )
    httpx_mock.add_callback(
        result, method="GET",
        url="https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/energyStorage/read/result?requestId=123",
    )
    request_id = client.read_energy_storage_mode("SN-TEST")
    read = client.get_energy_storage_read_result(request_id)
    assert read.mode == 2
    assert read.params is not None
    assert read.params.timing is not None
    assert read.params.timing[0].disChargeEnable == 1
    assert read.params.timing[1].disChargeEnable == 0


@pytest.mark.parametrize("data", [{}, {"requestId": ""}, {"requestId": True}])
def test_energy_storage_read_rejects_invalid_request_id(
    client: SofarCloudClient, httpx_mock: Any, data: Dict[str, Any]
) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/energyStorage/read",
        json={"code": "0", "data": data},
    )
    with pytest.raises(SofarCloudAPIError, match="requestId"):
        client.read_energy_storage_mode("SN-TEST")


def test_energy_storage_incomplete_result_is_not_success(
    client: SofarCloudClient, httpx_mock: Any
) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )
    httpx_mock.add_response(
        method="GET",
        url="https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/energyStorage/read/result?requestId=123",
        json={"code": "0", "data": None},
    )
    with pytest.raises(SofarCloudAPIError, match="Invalid or incomplete"):
        client.get_energy_storage_read_result("123")


def test_energy_storage_result_reauthenticates_on_expired_token(
    client: SofarCloudClient, httpx_mock: Any
) -> None:
    token_url = "https://eu.sofarcloud.com/api/openapi/account/v2/token"
    result_url = (
        "https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/energyStorage/read/result?requestId=123"
    )
    httpx_mock.add_response(method="POST", url=token_url, json=_token_payload(token="old"))
    httpx_mock.add_response(
        method="GET", url=result_url, status_code=401,
        json={"code": "401", "message": "token expired"},
    )
    httpx_mock.add_response(method="POST", url=token_url, json=_token_payload(token="new"))

    def result(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer new"
        return httpx.Response(200, json={"code": "0", "data": {"deviceSn": "SN", "mode": 0}})

    httpx_mock.add_callback(result, method="GET", url=result_url)
    assert client.get_energy_storage_read_result("123").mode == 0


def test_refresh_by_refresh_token_raises_not_implemented(client: SofarCloudClient) -> None:
    with pytest.raises(NotImplementedError) as exc:
        client.refresh_by_refresh_token()
    assert "OpenAPI does not document a refresh-token endpoint" in str(exc.value)


def test_near_expiry_token_triggers_reauthentication_before_request(httpx_mock: Any) -> None:
    fake_now = {"value": 1_700_000_000.0}

    def now() -> float:
        return fake_now["value"]

    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        clock=now,
        sleep=lambda _: None,
        retry_backoff_seconds=0.0,
    )

    auth_tokens: List[str] = ["token-1", "token-2"]

    def token_callback(request: httpx.Request) -> httpx.Response:
        token = auth_tokens.pop(0)
        return httpx.Response(status_code=200, json=_token_payload(token=token, refresh=f"{token}-refresh"))

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json=_ok_payload(data={"interface": []}),
    )

    client.authenticate()
    fake_now["value"] += (30 * 24 * 60 * 60) - (24 * 60 * 60) + 1
    client.get_interfaces()

    assert len(auth_tokens) == 0


def test_expired_access_token_triggers_reauthentication_before_request(httpx_mock: Any) -> None:
    fake_now = {"value": 1_700_000_000.0}

    def now() -> float:
        return fake_now["value"]

    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        clock=now,
        sleep=lambda _: None,
        retry_backoff_seconds=0.0,
    )

    auth_calls = {"count": 0}

    def token_callback(request: httpx.Request) -> httpx.Response:
        auth_calls["count"] += 1
        token = f"token-{auth_calls['count']}"
        return httpx.Response(status_code=200, json=_token_payload(token=token, refresh=f"{token}-refresh"))

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json=_ok_payload(data={"interface": []}),
    )

    client.authenticate()
    fake_now["value"] += (30 * 24 * 60 * 60) + 1
    client.get_interfaces()

    assert auth_calls["count"] == 2


def test_refresh_token_is_stored_but_not_used_for_renewal(httpx_mock: Any) -> None:
    fake_now = {"value": 1_700_000_000.0}

    def now() -> float:
        return fake_now["value"]

    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        clock=now,
        sleep=lambda _: None,
        retry_backoff_seconds=0.0,
    )

    auth_calls = {"count": 0}

    def token_callback(request: httpx.Request) -> httpx.Response:
        auth_calls["count"] += 1
        token = f"token-{auth_calls['count']}"
        return httpx.Response(status_code=200, json=_token_payload(token=token, refresh=f"refresh-{auth_calls['count']}"))

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json=_ok_payload(data={"interface": []}),
    )

    def unexpected_refresh() -> None:
        raise AssertionError("refresh_by_refresh_token must not be used")

    client.refresh_by_refresh_token = unexpected_refresh  # type: ignore[method-assign]

    client.authenticate()
    first_refresh = client._auth.get_record().refresh_token  # type: ignore[union-attr]
    assert first_refresh == "refresh-1"

    fake_now["value"] += (30 * 24 * 60 * 60) - (24 * 60 * 60) + 1
    client.get_interfaces()

    assert auth_calls["count"] == 2
    assert client._auth.get_record().refresh_token == "refresh-2"  # type: ignore[union-attr]


def test_auth_failure_causes_one_reauth_and_one_retry(httpx_mock: Any) -> None:
    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        retry_backoff_seconds=0.0,
    )

    auth_calls = {"count": 0}
    protected_calls = {"count": 0}

    def token_callback(request: httpx.Request) -> httpx.Response:
        auth_calls["count"] += 1
        token = f"token-{auth_calls['count']}"
        return httpx.Response(status_code=200, json=_token_payload(token=token, refresh=f"refresh-{auth_calls['count']}"))

    def interface_callback(request: httpx.Request) -> httpx.Response:
        protected_calls["count"] += 1
        if protected_calls["count"] == 1:
            return httpx.Response(status_code=200, json={"traceId": "t", "code": "403", "message": "token invalid", "data": {}})
        return httpx.Response(status_code=200, json=_ok_payload(data={"interface": []}))

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    httpx_mock.add_callback(
        interface_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        is_reusable=True,
    )

    client.get_interfaces()

    assert auth_calls["count"] == 2
    assert protected_calls["count"] == 2


def test_auth_failure_does_not_retry_forever(httpx_mock: Any) -> None:
    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        retry_backoff_seconds=0.0,
    )

    auth_calls = {"count": 0}
    protected_calls = {"count": 0}

    def token_callback(request: httpx.Request) -> httpx.Response:
        auth_calls["count"] += 1
        return httpx.Response(status_code=200, json=_token_payload(token=f"token-{auth_calls['count']}", refresh="r"))

    def interface_callback(request: httpx.Request) -> httpx.Response:
        protected_calls["count"] += 1
        return httpx.Response(status_code=200, json={"traceId": "t", "code": "403", "message": "token invalid", "data": {}})

    httpx_mock.add_callback(
        token_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        is_reusable=True,
    )
    httpx_mock.add_callback(
        interface_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        is_reusable=True,
    )

    with pytest.raises(SofarCloudAuthError):
        client.get_interfaces()

    assert auth_calls["count"] == 2
    assert protected_calls["count"] == 2


def test_non_success_api_code_raises_api_error(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json={"traceId": "t", "code": "500", "message": "failure", "data": {}},
    )

    with pytest.raises(SofarCloudAPIError):
        client.get_interfaces()


@pytest.mark.parametrize("code", ["0", "200"])
def test_success_codes_accepted(client: SofarCloudClient, httpx_mock: Any, code: str) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(code=code),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json=_ok_payload(data={"interface": []}, code=code),
    )
    result = client.get_interfaces()
    assert result.interface == []


def test_pagination_stops_when_total_reached(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )

    responses = [
        _ok_payload(data={"total": 3, "rows": [{"deviceSn": "A"}, {"deviceSn": "B"}]}),
        _ok_payload(data={"total": 3, "rows": [{"deviceSn": "C"}]}),
    ]

    def device_page_callback(request: httpx.Request) -> httpx.Response:
        if responses:
            payload = responses.pop(0)
        else:
            payload = _ok_payload(data={"total": 3, "rows": []})
        return httpx.Response(status_code=200, json=payload)

    httpx_mock.add_callback(
        device_page_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/device/v2/page",
        is_reusable=True,
    )

    rows = list(client.iter_devices(page_size=2))
    assert [row["deviceSn"] for row in rows] == ["A", "B", "C"]


def test_pagination_stops_when_rows_empty(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )

    responses = [
        _ok_payload(data={"total": 100, "rows": [{"id": 1, "stationName": "S1"}]}),
        _ok_payload(data={"total": 100, "rows": []}),
    ]

    def station_page_callback(request: httpx.Request) -> httpx.Response:
        if responses:
            payload = responses.pop(0)
        else:
            payload = _ok_payload(data={"total": 100, "rows": []})
        return httpx.Response(status_code=200, json=payload)

    httpx_mock.add_callback(
        station_page_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/station/v2/page",
        is_reusable=True,
    )

    rows = list(client.iter_stations(page_size=10))
    assert len(rows) == 1
    assert rows[0]["stationName"] == "S1"


def test_rate_limiter_does_not_exceed_three_requests_per_second(httpx_mock: Any) -> None:
    fake_now = {"value": 0.0}
    call_times: List[float] = []

    def now() -> float:
        return fake_now["value"]

    def sleep(seconds: float) -> None:
        fake_now["value"] += seconds

    client = SofarCloudClient(
        app_id="app-id",
        app_secret="app-secret",
        account_name="user@example.com",
        account_type=3,
        password="password",
        clock=now,
        sleep=sleep,
        retry_backoff_seconds=0.0,
        rate_limit_rps=3,
    )

    client._auth.store_tokens(access_token="token", refresh_token="refresh", issued_at=0.0)

    def callback(request: httpx.Request) -> httpx.Response:
        call_times.append(fake_now["value"])
        return httpx.Response(status_code=200, json=_ok_payload(data={"interface": []}))

    httpx_mock.add_callback(callback, method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface", is_reusable=True)

    for _ in range(4):
        client.get_interfaces()

    assert call_times[0] == 0.0
    assert call_times[1] == 0.0
    assert call_times[2] == 0.0
    assert call_times[3] >= 1.0


def test_transient_5xx_uses_bounded_retries(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/token", json=_token_payload())
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface", status_code=500, json={"traceId": "t", "code": "500", "message": "e", "data": {}})
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface", status_code=500, json={"traceId": "t", "code": "500", "message": "e", "data": {}})
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface", status_code=200, json=_ok_payload(data={"interface": []}))

    result = client.get_interfaces()
    assert result.interface == []


def test_transient_network_error_uses_bounded_retries(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/token", json=_token_payload())
    httpx_mock.add_exception(httpx.ConnectError("boom"), method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface")
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/interface", status_code=200, json=_ok_payload(data={"interface": []}))

    result = client.get_interfaces()
    assert result.interface == []


def test_unsafe_command_endpoints_not_retried_by_default(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(method="POST", url="https://eu.sofarcloud.com/api/openapi/account/v2/token", json=_token_payload())

    command_calls = {"count": 0}

    def command_callback(request: httpx.Request) -> httpx.Response:
        command_calls["count"] += 1
        return httpx.Response(status_code=500, json={"traceId": "t", "code": "500", "message": "err", "data": {}})

    httpx_mock.add_callback(
        command_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/deviceCmd/v2/powerOnOrOff/set",
    )

    with pytest.raises(SofarCloudAPIError):
        client.power_on_or_off(PowerOnOffRequest(deviceSn="SN1", onOff=1))

    assert command_calls["count"] == 1


def test_secrets_do_not_appear_in_repr_or_exceptions(client: SofarCloudClient, httpx_mock: Any) -> None:
    representation = repr(client)
    assert "app-secret" not in representation
    assert "super-secret-password" not in representation

    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json={"traceId": "t", "code": "403", "message": "auth failure", "data": {}},
    )

    with pytest.raises(SofarCloudAuthError) as exc:
        client.authenticate()

    text = str(exc.value)
    assert "app-secret" not in text
    assert "super-secret-password" not in text
    assert "token" not in text or "token=" not in text


def test_exception_response_snippet_redacts_secret_fields(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(token="sensitive-token", refresh="sensitive-refresh"),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json={
            "traceId": "trace-err",
            "code": "500",
            "message": "failure",
            "data": {"token": "echoed-token", "refreshToken": "echoed-refresh", "password": "echoed-pass"},
        },
    )

    with pytest.raises(SofarCloudAPIError) as exc:
        client.get_interfaces()

    text = str(exc.value)
    assert "sensitive-token" not in text
    assert "sensitive-refresh" not in text
    assert "echoed-token" not in text
    assert "echoed-refresh" not in text
    assert "echoed-pass" not in text


def test_secrets_do_not_appear_in_logs(client: SofarCloudClient, httpx_mock: Any, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")

    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(token="secret-token", refresh="secret-refresh"),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/interface",
        json=_ok_payload(data={"interface": []}),
    )

    client.authenticate()
    client.get_interfaces()

    assert "app-secret" not in caplog.text
    assert "super-secret-password" not in caplog.text
    assert "secret-token" not in caplog.text
    assert "secret-refresh" not in caplog.text


def test_page_size_is_clamped_to_documented_maximum(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )

    def devices_callback(request: httpx.Request) -> httpx.Response:
        body = request.read().decode("utf-8")
        assert '"pageSize":100' in body
        return httpx.Response(status_code=200, json=_ok_payload(data={"total": 0, "rows": []}))

    httpx_mock.add_callback(
        devices_callback,
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/device/v2/page",
    )

    client.list_devices(page=1, page_size=999)


def test_station_history_rejects_undocumented_parameter_mix(client: SofarCloudClient) -> None:
    with pytest.raises(ValueError):
        client.get_station_history(
            station_id=1,
            time_value="2024-01-01",
            time_type=1,
            param_list=["purchaseValue"],
        )


def test_device_alarm_response_accepts_unknown_alarm_codes(client: SofarCloudClient, httpx_mock: Any) -> None:
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/account/v2/token",
        json=_token_payload(),
    )
    httpx_mock.add_response(
        method="POST",
        url="https://eu.sofarcloud.com/api/openapi/device/v2/alarm",
        json=_ok_payload(
            data={
                "total": 1,
                "rows": [
                    {
                        "alarmCode": "CUSTOM_ALARM_CODE",
                        "alarmFaultNum": "777",
                        "alarmLevel": 2,
                    }
                ],
            }
        ),
    )

    result = client.get_device_alarms(device_sn="SN1", start_timestamp=1, end_timestamp=2)
    assert result.rows[0].alarmCode == "CUSTOM_ALARM_CODE"
    assert result.rows[0].alarm_metadata.code == "CUSTOM_ALARM_CODE"
    assert result.rows[0].alarm_metadata.fault_number == "777"
    assert result.rows[0].alarm_metadata.display_name == "CUSTOM_ALARM_CODE"


@pytest.mark.integration
def test_live_auth_integration_skips_without_credentials() -> None:
    required = [
        "SOFARCLOUD_APP_ID",
        "SOFARCLOUD_APP_SECRET",
        "SOFARCLOUD_ACCOUNT_NAME",
        "SOFARCLOUD_ACCOUNT_TYPE",
        "SOFARCLOUD_PASSWORD",
    ]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        pytest.skip(f"Missing integration credentials: {', '.join(missing)}")

    client = SofarCloudClient(
        app_id=os.environ["SOFARCLOUD_APP_ID"],
        app_secret=os.environ["SOFARCLOUD_APP_SECRET"],
        account_name=os.environ["SOFARCLOUD_ACCOUNT_NAME"],
        account_type=int(os.environ["SOFARCLOUD_ACCOUNT_TYPE"]),
        password=os.environ["SOFARCLOUD_PASSWORD"],
    )
    token_data = client.authenticate()
    assert bool(token_data.token)
    assert bool(token_data.refreshToken)
    print("token_present=true")
    print("refresh_token_present=true")
