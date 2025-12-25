"""SofarCloud API Client

A Python client for interfacing with the SofarCloud API to query battery and solar
information and control inverter configurations.
"""

from .client import SofarCloudClient
from .models import (
    DeviceType,
    DeviceState,
    TimeType,
    AccountType,
    AlarmLevel,
    AlarmStatus,
    Device,
    DeviceField,
    DeviceRealTimeData,
    StatisticsData,
    StatisticsValue,
    DeviceAlarm,
)
from .exceptions import (
    SofarCloudError,
    AuthenticationError,
    DeviceNotFoundError,
    RateLimitError,
    DeviceOfflineError,
    ValidationError,
)

__version__ = "0.1.0"
__all__ = [
    "SofarCloudClient",
    "DeviceType",
    "DeviceState",
    "TimeType",
    "AccountType",
    "AlarmLevel",
    "AlarmStatus",
    "Device",
    "DeviceField",
    "DeviceRealTimeData",
    "StatisticsData",
    "StatisticsValue",
    "DeviceAlarm",
    "SofarCloudError",
    "AuthenticationError",
    "DeviceNotFoundError",
    "RateLimitError",
    "DeviceOfflineError",
    "ValidationError",
]
