"""Read asynchronous energy-storage work mode commands."""
from __future__ import annotations

from time import monotonic

from .core.client import SofarCloudClient
from .core.definitions import parse_energy_storage_work_mode
from .core.exceptions import (
    ErrorContext,
    SofarCloudAPIError,
    SofarCloudAuthError,
    SofarCloudRateLimitError,
)
from .core.models import EnergyStorageReadResult

_RESULT_ENDPOINT = "/deviceCmd/v2/energyStorage/read/result"
_MAX_RESULT_ATTEMPTS = 3


class WorkModeReader:
    """Keep unfinished requests across coordinator refreshes."""

    def __init__(self, client: SofarCloudClient) -> None:
        self._client = client
        self._pending: dict[str, tuple[str, int, float]] = {}

    def read(self, device_sn: str) -> tuple[EnergyStorageReadResult, float]:
        if device_sn not in self._pending:
            started_at = monotonic()
            request_id = self._client.read_energy_storage_mode(device_sn)
            self._pending[device_sn] = (request_id, 0, started_at)
        request_id, attempts, started_at = self._pending[device_sn]
        try:
            result = self._client.get_energy_storage_read_result(request_id)
        except (SofarCloudAPIError, SofarCloudAuthError, SofarCloudRateLimitError):
            attempts += 1
            if attempts >= _MAX_RESULT_ATTEMPTS:
                del self._pending[device_sn]
            else:
                self._pending[device_sn] = (request_id, attempts, started_at)
            raise

        del self._pending[device_sn]
        if result.deviceSn != device_sn:
            raise SofarCloudAPIError(
                ErrorContext(
                    endpoint=_RESULT_ENDPOINT, message="Work mode result belongs to another device"
                )
            )
        try:
            parse_energy_storage_work_mode(result.mode)
        except ValueError as exc:
            raise SofarCloudAPIError(
                ErrorContext(
                    endpoint=_RESULT_ENDPOINT, message=f"Unsupported work mode: {result.mode}"
                )
            ) from exc
        return result, started_at
