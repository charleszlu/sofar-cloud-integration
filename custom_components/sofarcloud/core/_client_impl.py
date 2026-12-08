from __future__ import annotations

import json
import logging
import re
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, Iterable, Iterator, List, Optional

import httpx
from pydantic import ValidationError

from .auth import AuthSession, InMemoryTokenStore, REFRESH_UNSUPPORTED_MESSAGE, TokenStore
from .definitions import (
	describe_alarm_code as _describe_alarm_code,
	describe_inverter_status as _describe_inverter_status,
	describe_response_code as _describe_response_code,
	get_telemetry_field_label as _get_telemetry_field_label,
	get_alarm_code_metadata as _get_alarm_code_metadata,
	is_success_response_code as _is_success_response_code,
	validate_station_history_parameters as _validate_station_history_parameters,
)
from .exceptions import (
	ErrorContext,
	SofarCloudAPIError,
	SofarCloudAuthError,
	SofarCloudRateLimitError,
	sanitize_response_snippet,
)
from .models import (
	CommonResponse,
	CreateStationRequest,
	DeviceAlarmRequest,
	DeviceAlarmPageData,
	DeviceListRequest,
	DevicePageData,
	DeviceRealTimeData,
	DeviceSnRequest,
	DeviceStatisticsRequest,
	DeviceTreeRequest,
	EnergyStorageReadResult,
	EnergyStorageSetRequest,
	InterfaceData,
	ModifyStationRequest,
	Pageable,
	PowerControlRequest,
	PowerOnOffRequest,
	StationDeviceListRequest,
	StationHistoryRequest,
	StationIdRequest,
	StationListRequest,
	StationPageData,
	TokenData,
	TokenRequest,
)

LOGGER = logging.getLogger(__name__)

_SUCCESS_CODES = {"0", "200"}
_TOKEN_ENDPOINT = "/account/v2/token"
_UNSAFE_ENDPOINT_PREFIXES = ("/deviceCmd/",)
_MAX_DEVICE_PAGE_SIZE = 100
_MAX_DEVICE_ALARM_PAGE_SIZE = 100
_MAX_STATION_PAGE_SIZE = 50
_MAX_STATION_DEVICE_PAGE_SIZE = 100


class SofarCloudClient:
	def __init__(
		self,
		*,
		app_id: str,
		app_secret: str,
		account_name: str,
		account_type: int,
		password: str,
		base_url: str = "https://eu.sofarcloud.com/api/openapi",
		timeout: float = 30.0,
		proactive_renewal_margin_seconds: int = 24 * 60 * 60,
		rate_limit_rps: int = 3,
		retry_max_attempts: int = 3,
		retry_backoff_seconds: float = 0.2,
		retry_unsafe_commands: bool = False,
		clock: Callable[[], float] = time.time,
		sleep: Callable[[float], None] = time.sleep,
		token_store: Optional[TokenStore] = None,
		http_client: Optional[httpx.Client] = None,
	) -> None:
		self._app_id = app_id
		self._app_secret = app_secret
		self._account_name = account_name
		self._account_type = account_type
		self._password = password
		self._base_url = base_url
		self._timeout = timeout
		self._rate_limit_rps = rate_limit_rps
		self._retry_max_attempts = retry_max_attempts
		self._retry_backoff_seconds = retry_backoff_seconds
		self._retry_unsafe_commands = retry_unsafe_commands
		self._clock = clock
		self._sleep = sleep

		self._auth = AuthSession(
			token_store=token_store or InMemoryTokenStore(),
			proactive_renewal_margin_seconds=proactive_renewal_margin_seconds,
		)
		self._timestamps: Deque[float] = deque()
		self._client = http_client or httpx.Client(base_url=base_url, timeout=timeout)

	def __repr__(self) -> str:
		record = self._auth.get_record()
		return (
			"SofarCloudClient("
			f"base_url={self._base_url!r}, "
			f"timeout={self._timeout}, "
			f"token_present={record is not None}, "
			f"refresh_token_present={(record is not None and bool(record.refresh_token))}"
			")"
		)

	def close(self) -> None:
		self._client.close()

	def authenticate(self) -> TokenData:
		payload = TokenRequest(
			appId=self._app_id,
			appSecret=self._app_secret,
			accountName=self._account_name,
			accountType=self._account_type,
			password=self._password,
		)
		response = self._request_json(
			endpoint=_TOKEN_ENDPOINT,
			body=payload.model_dump(exclude_none=True),
			include_auth_header=False,
			retry_allowed=True,
			unsafe=False,
		)
		wrapped = self._parse_response(_TOKEN_ENDPOINT, response)
		if self._normalized_code(wrapped.code) not in _SUCCESS_CODES:
			raise SofarCloudAuthError(
				self._error_context(
					endpoint=_TOKEN_ENDPOINT,
					wrapped=wrapped,
					http_status=response.status_code,
					response_text=response.text,
				)
			)

		try:
			token_data = TokenData.model_validate(wrapped.data)
		except ValidationError as exc:
			raise SofarCloudAuthError(
				ErrorContext(
					endpoint=_TOKEN_ENDPOINT,
					http_status=response.status_code,
					message=f"Invalid token payload: {exc}",
				)
			) from exc

		self._auth.store_tokens(
			access_token=token_data.token,
			refresh_token=token_data.refreshToken,
			issued_at=self._clock(),
		)
		LOGGER.info("Authenticated (token_present=%s, refresh_token_present=%s)", True, True)
		return token_data

	def refresh_by_refresh_token(self) -> None:
		raise NotImplementedError(REFRESH_UNSUPPORTED_MESSAGE)

	def get_interfaces(self) -> InterfaceData:
		raw = self._request_authenticated(endpoint="/account/v2/interface", body={})
		return InterfaceData.model_validate(raw)

	def list_devices(
		self,
		*,
		device_sn: Optional[str] = None,
		device_type: Optional[int] = None,
		page: Optional[int] = None,
		page_size: Optional[int] = None,
	) -> DevicePageData:
		page_size = self._bounded_page_size(page_size, _MAX_DEVICE_PAGE_SIZE)
		payload = DeviceListRequest(
			deviceSn=device_sn,
			deviceType=device_type,
			pageable=(
				Pageable(page=page, pageSize=page_size)
				if page is not None or page_size is not None
				else None
			),
		)
		raw = self._request_authenticated("/device/v2/page", payload.model_dump(exclude_none=True))
		return DevicePageData.model_validate(raw)

	def iter_devices(
		self,
		*,
		device_sn: Optional[str] = None,
		device_type: Optional[int] = None,
		page_size: int = 20,
	) -> Iterator[Dict[str, Any]]:
		page = 1
		yielded = 0
		total: Optional[int] = None
		while True:
			data = self.list_devices(
				device_sn=device_sn,
				device_type=device_type,
				page=page,
				page_size=page_size,
			)
			rows = data.rows
			if total is None:
				total = self._safe_int(data.total)

			if not rows:
				break

			for row in rows:
				yielded += 1
				yield row.model_dump(exclude_none=True)
				if total is not None and yielded >= total:
					return
			page += 1

	def get_device_realtime(self, device_sn: str) -> DeviceRealTimeData:
		payload = DeviceSnRequest(deviceSn=device_sn)
		raw = self._request_authenticated("/device/v2/realTime", payload.model_dump())
		return DeviceRealTimeData.model_validate(raw)

	def get_device_statistics(
		self,
		*,
		device_sn: str,
		time_type: int,
		start_time: str,
		end_time: str,
		params: Iterable[str],
	) -> Dict[str, Any]:
		payload = DeviceStatisticsRequest(
			deviceSn=device_sn,
			timeType=time_type,
			startTime=start_time,
			endTime=end_time,
			params=list(params),
		)
		return self._request_authenticated("/device/v2/statistics", payload.model_dump())

	def get_device_alarms(
		self,
		*,
		device_sn: str,
		start_timestamp: int,
		end_timestamp: int,
		page: int = 1,
		page_size: int = 20,
	) -> DeviceAlarmPageData:
		page_size = self._bounded_page_size(page_size, _MAX_DEVICE_ALARM_PAGE_SIZE)
		payload = DeviceAlarmRequest(
			deviceSn=device_sn,
			startTimestamp=start_timestamp,
			endTimestamp=end_timestamp,
			pageable=Pageable(page=page, pageSize=page_size),
		)
		raw = self._request_authenticated("/device/v2/alarm", payload.model_dump())
		return DeviceAlarmPageData.model_validate(raw)

	def get_device_tree(
		self,
		*,
		device_sn: Optional[str] = None,
		device_id: Optional[int] = None,
	) -> Dict[str, Any]:
		payload = DeviceTreeRequest(deviceSn=device_sn, deviceId=device_id)
		return self._request_authenticated("/device/v2/tree", payload.model_dump(exclude_none=True))

	def list_stations(
		self,
		*,
		name: Optional[str] = None,
		page: Optional[int] = None,
		page_size: Optional[int] = None,
	) -> StationPageData:
		page_size = self._bounded_page_size(page_size, _MAX_STATION_PAGE_SIZE)
		payload = StationListRequest(
			name=name,
			pageable=(
				Pageable(page=page, pageSize=page_size)
				if page is not None or page_size is not None
				else None
			),
		)
		raw = self._request_authenticated("/station/v2/page", payload.model_dump(exclude_none=True))
		return StationPageData.model_validate(raw)

	def iter_stations(self, *, name: Optional[str] = None, page_size: int = 20) -> Iterator[Dict[str, Any]]:
		page = 1
		yielded = 0
		total: Optional[int] = None
		while True:
			data = self.list_stations(name=name, page=page, page_size=page_size)
			rows = data.rows
			if total is None:
				total = self._safe_int(data.total)

			if not rows:
				break

			for row in rows:
				yielded += 1
				yield row.model_dump(exclude_none=True)
				if total is not None and yielded >= total:
					return
			page += 1

	def list_station_devices(
		self,
		station_id: int,
		*,
		device_type: Optional[int] = None,
		page: Optional[int] = None,
		page_size: Optional[int] = None,
	) -> DevicePageData:
		page_size = self._bounded_page_size(page_size, _MAX_STATION_DEVICE_PAGE_SIZE)
		payload = StationDeviceListRequest(
			stationId=station_id,
			deviceType=device_type,
			pageable=(
				Pageable(page=page, pageSize=page_size)
				if page is not None or page_size is not None
				else None
			),
		)
		raw = self._request_authenticated("/station/v2/device/page", payload.model_dump(exclude_none=True))
		return DevicePageData.model_validate(raw)

	def iter_station_devices(
		self,
		station_id: int,
		*,
		device_type: Optional[int] = None,
		page_size: int = 20,
	) -> Iterator[Dict[str, Any]]:
		page = 1
		yielded = 0
		total: Optional[int] = None
		while True:
			data = self.list_station_devices(
				station_id,
				device_type=device_type,
				page=page,
				page_size=page_size,
			)
			rows = data.rows
			if total is None:
				total = self._safe_int(data.total)
			if not rows:
				break
			for row in rows:
				yielded += 1
				yield row.model_dump(exclude_none=True)
				if total is not None and yielded >= total:
					return
			page += 1

	def get_station_realtime(self, station_id: int) -> Dict[str, Any]:
		payload = StationIdRequest(stationId=station_id)
		return self._request_authenticated("/station/v2/realTime", payload.model_dump())

	def get_station_history(
		self,
		*,
		station_id: int,
		time_value: str,
		time_type: int,
		param_list: list[str] | str,
	) -> Dict[str, Any]:
		validate_station_history_parameters(time_type, param_list)
		payload = StationHistoryRequest(
			stationId=station_id,
			time=time_value,
			timeType=time_type,
			paramList=param_list,
		)
		return self._request_authenticated("/station/v2/history", payload.model_dump())

	def create_station(self, request: CreateStationRequest) -> Dict[str, Any]:
		return self._request_authenticated("/station/v2/create", request.model_dump(exclude_none=True))

	def edit_station(self, request: ModifyStationRequest) -> Dict[str, Any]:
		return self._request_authenticated("/station/v2/edit", request.model_dump(exclude_none=True))

	def power_on_or_off(self, request: PowerOnOffRequest) -> Dict[str, Any]:
		return self._request_authenticated(
			"/deviceCmd/v2/powerOnOrOff/set",
			request.model_dump(exclude_none=True),
			unsafe=True,
		)

	def set_power_control(self, request: PowerControlRequest) -> Dict[str, Any]:
		return self._request_authenticated(
			"/deviceCmd/v2/powerControl/set",
			request.model_dump(exclude_none=True),
			unsafe=True,
		)

	def set_energy_storage_mode(self, request: EnergyStorageSetRequest) -> Dict[str, Any]:
		return self._request_authenticated(
			"/deviceCmd/v2/energyStorage/set",
			request.model_dump(exclude_none=True),
			unsafe=True,
		)

	def read_energy_storage_mode(self, device_sn: str) -> str:
		endpoint = "/deviceCmd/v2/energyStorage/read"
		data = self._request_authenticated(endpoint, DeviceSnRequest(deviceSn=device_sn).model_dump())
		request_id = data.get("requestId")
		if isinstance(request_id, bool) or not isinstance(request_id, (str, int)) or not str(request_id):
			raise SofarCloudAPIError(ErrorContext(endpoint=endpoint, message="Missing or invalid requestId"))
		return str(request_id)

	def get_energy_storage_read_result(self, request_id: str) -> EnergyStorageReadResult:
		endpoint = "/deviceCmd/v2/energyStorage/read/result"
		data = self._request_authenticated(
			endpoint,
			method="GET",
			params={"requestId": request_id},
		)
		try:
			return EnergyStorageReadResult.model_validate(data)
		except ValidationError as exc:
			raise SofarCloudAPIError(
				ErrorContext(endpoint=endpoint, message="Invalid or incomplete work mode read result")
			) from exc

	def _request_authenticated(
		self,
		endpoint: str,
		body: Optional[Dict[str, Any]] = None,
		unsafe: bool = False,
		*,
		method: str = "POST",
		params: Optional[Dict[str, Any]] = None,
	) -> Dict[str, Any]:
		self._ensure_authenticated()
		wrapped, response = self._wrapped_request(
			endpoint=endpoint,
			body=body,
			method=method,
			params=params,
			include_auth_header=True,
			retry_allowed=True,
			unsafe=unsafe,
		)

		if self._is_auth_failure(wrapped, response.status_code):
			LOGGER.info("Protected request authentication failure; re-authenticating and retrying once")
			self.authenticate()
			wrapped, response = self._wrapped_request(
				endpoint=endpoint,
				body=body,
				method=method,
				params=params,
				include_auth_header=True,
				retry_allowed=False,
				unsafe=unsafe,
			)
			if self._is_auth_failure(wrapped, response.status_code):
				raise SofarCloudAuthError(
					self._error_context(
						endpoint=endpoint,
						wrapped=wrapped,
						http_status=response.status_code,
						response_text=response.text,
					)
				)

		self._raise_for_non_success(endpoint, wrapped, response.status_code, response.text)
		return wrapped.data if isinstance(wrapped.data, dict) else {"value": wrapped.data}

	def _ensure_authenticated(self) -> None:
		if self._auth.should_reauthenticate(now=self._clock()):
			self.authenticate()

	def _wrapped_request(
		self,
		*,
		endpoint: str,
		body: Optional[Dict[str, Any]],
		method: str,
		params: Optional[Dict[str, Any]],
		include_auth_header: bool,
		retry_allowed: bool,
		unsafe: bool,
	) -> tuple[CommonResponse, httpx.Response]:
		response = self._request_json(
			endpoint=endpoint,
			body=body,
			method=method,
			params=params,
			include_auth_header=include_auth_header,
			retry_allowed=retry_allowed,
			unsafe=unsafe,
		)
		wrapped = self._parse_response(endpoint, response)
		return wrapped, response

	def _request_json(
		self,
		*,
		endpoint: str,
		body: Optional[Dict[str, Any]],
		include_auth_header: bool,
		retry_allowed: bool,
		unsafe: bool,
		method: str = "POST",
		params: Optional[Dict[str, Any]] = None,
	) -> httpx.Response:
		attempts = self._retry_max_attempts if retry_allowed else 1
		last_error: Optional[Exception] = None

		for attempt in range(1, attempts + 1):
			self._enforce_rate_limit()
			headers: Dict[str, str] = {}
			if include_auth_header:
				token = self._auth.get_access_token()
				if not token:
					raise SofarCloudAuthError(
						ErrorContext(endpoint=endpoint, message="No access token in token store")
					)
				headers["Authorization"] = f"Bearer {token}"

			try:
				response = self._client.request(method, endpoint, json=body, params=params, headers=headers)
			except httpx.TransportError as exc:
				last_error = exc
				if attempt >= attempts or not self._should_retry(endpoint=endpoint, unsafe=unsafe):
					raise SofarCloudAPIError(
						ErrorContext(endpoint=endpoint, message=f"Transport error: {type(exc).__name__}")
					) from exc
				self._sleep(self._backoff(attempt))
				continue

			if response.status_code >= 500:
				if attempt >= attempts or not self._should_retry(endpoint=endpoint, unsafe=unsafe):
					return response
				self._sleep(self._backoff(attempt))
				continue

			return response

		if last_error is not None:
			raise SofarCloudAPIError(ErrorContext(endpoint=endpoint, message="Request failed after retries"))
		raise SofarCloudAPIError(ErrorContext(endpoint=endpoint, message="Request failed without response"))

	def _should_retry(self, *, endpoint: str, unsafe: bool) -> bool:
		if unsafe or endpoint.startswith(_UNSAFE_ENDPOINT_PREFIXES):
			return self._retry_unsafe_commands
		return True

	def _backoff(self, attempt: int) -> float:
		exponent = max(attempt - 1, 0)
		return self._retry_backoff_seconds * (2 ** exponent)

	def _enforce_rate_limit(self) -> None:
		if self._rate_limit_rps <= 0:
			return

		now = self._clock()
		while self._timestamps and now - self._timestamps[0] >= 1.0:
			self._timestamps.popleft()

		if len(self._timestamps) >= self._rate_limit_rps:
			wait_for = 1.0 - (now - self._timestamps[0])
			if wait_for > 0:
				self._sleep(wait_for)
			now = self._clock()
			while self._timestamps and now - self._timestamps[0] >= 1.0:
				self._timestamps.popleft()

		self._timestamps.append(self._clock())

	def _parse_response(self, endpoint: str, response: httpx.Response) -> CommonResponse:
		try:
			payload = response.json()
		except json.JSONDecodeError as exc:
			raise SofarCloudAPIError(
				ErrorContext(
					endpoint=endpoint,
					http_status=response.status_code,
					message="Non-JSON response",
					response_snippet=sanitize_response_snippet(self._redact_sensitive_text(response.text)),
				)
			) from exc

		try:
			return CommonResponse.model_validate(payload)
		except ValidationError as exc:
			raise SofarCloudAPIError(
				ErrorContext(
					endpoint=endpoint,
					http_status=response.status_code,
					message=f"Invalid response wrapper: {exc}",
					response_snippet=sanitize_response_snippet(self._redact_sensitive_text(response.text)),
				)
			) from exc

	def _raise_for_non_success(
		self,
		endpoint: str,
		wrapped: CommonResponse,
		http_status: int,
		response_text: str,
	) -> None:
		code = self._normalized_code(wrapped.code)
		if _is_success_response_code(code):
			return

		context = self._error_context(endpoint=endpoint, wrapped=wrapped, http_status=http_status, response_text=response_text)
		if self._is_rate_limit_failure(wrapped, http_status):
			raise SofarCloudRateLimitError(context)
		raise SofarCloudAPIError(context)

	def _error_context(
		self,
		*,
		endpoint: str,
		wrapped: CommonResponse,
		http_status: int,
		response_text: str,
	) -> ErrorContext:
		return ErrorContext(
			endpoint=endpoint,
			trace_id=wrapped.traceId,
			code=self._normalized_code(wrapped.code),
			message=self._redact_sensitive_text(wrapped.message or "") or None,
			http_status=http_status,
			response_snippet=sanitize_response_snippet(self._redact_sensitive_text(response_text)),
		)

	def _redact_sensitive_text(self, text: str) -> str:
		sanitized = text
		secrets = [self._app_secret, self._password]
		token = self._auth.get_access_token()
		refresh_token = self._auth.get_refresh_token()
		if token:
			secrets.append(token)
		if refresh_token:
			secrets.append(refresh_token)

		for secret in secrets:
			if secret:
				sanitized = sanitized.replace(secret, "***REDACTED***")

		sanitized = re.sub(
			r"(Authorization\s*[:=]\s*Bearer\s+)[^\s,;\"]+",
			r"\1***REDACTED***",
			sanitized,
			flags=re.IGNORECASE,
		)
		return sanitized

	def _is_auth_failure(self, wrapped: CommonResponse, http_status: int) -> bool:
		code = self._normalized_code(wrapped.code)
		msg = (wrapped.message or "").lower()
		if http_status in {401, 403}:
			return True
		if code in {"401", "403", "A1001", "A1002"}:
			return True
		return "token" in msg and ("invalid" in msg or "expired" in msg)

	def _is_rate_limit_failure(self, wrapped: CommonResponse, http_status: int) -> bool:
		code = self._normalized_code(wrapped.code)
		msg = (wrapped.message or "").lower()
		if http_status == 429:
			return True
		if code == "429":
			return True
		return "rate" in msg and "limit" in msg

	@staticmethod
	def _normalized_code(code: Any) -> str:
		return str(code)

	@staticmethod
	def _safe_int(value: Any) -> Optional[int]:
		try:
			return int(value)
		except (TypeError, ValueError):
			return None

	@staticmethod
	def _bounded_page_size(page_size: int | None, maximum: int) -> int | None:
		if page_size is None:
			return None
		return min(int(page_size), maximum)

	@staticmethod
	def describe_inverter_status(value: Any) -> str:
		return _describe_inverter_status(value)

	@staticmethod
	def describe_response_code(value: Any) -> str:
		return _describe_response_code(value)

	@staticmethod
	def describe_alarm_code(code: str) -> str:
		return _describe_alarm_code(code)

	@staticmethod
	def get_alarm_metadata(code: Any, alarm_fault_num: Any | None = None):
		return _get_alarm_code_metadata(code, alarm_fault_num)

	@staticmethod
	def get_telemetry_field_label(field_key: str, fallback: str | None = None) -> str:
		return _get_telemetry_field_label(field_key, fallback)


__all__ = ["SofarCloudClient"]
