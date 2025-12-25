"""Data models and enums for SofarCloud API"""

from enum import IntEnum
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from datetime import datetime


class DeviceType(IntEnum):
    """Device types"""

    INVERTER = 1
    LOGGER = 2
    BATTERY = 4
    CH1000 = 27


class DeviceState(IntEnum):
    """Device states"""

    ONLINE = 1
    ALARM = 2
    OFFLINE = 3


class AccountType(IntEnum):
    """Account type for authentication"""

    USERNAME = 1
    MOBILE = 2
    EMAIL = 3


class TimeType(IntEnum):
    """Time type for statistics queries"""

    DAILY = 1  # Every day statistics within 30 days
    MONTHLY = 2  # Every month statistics within 12 months
    YEARLY = 3  # Yearly statistics


class AlarmLevel(IntEnum):
    """Alarm severity levels"""

    INFO = 0
    WARN = 1
    FAULT = 2


class AlarmStatus(IntEnum):
    """Alarm status"""

    HAPPENING = 0
    RECOVERED = 1


@dataclass
class DeviceField:
    """Device field data"""

    key: str
    name: str
    value: str
    unit: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeviceField":
        return cls(
            key=data.get("key", ""),
            name=data.get("name", ""),
            value=data.get("value", ""),
            unit=data.get("unit", ""),
        )


@dataclass
class Device:
    """Device information"""

    device_sn: str
    device_type: DeviceType
    device_state: DeviceState
    timezone: Optional[str] = None
    station_id: Optional[int] = None
    power: Optional[str] = None  # Rated power in kW
    country: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Device":
        return cls(
            device_sn=data.get("deviceSn", ""),
            device_type=DeviceType(data.get("deviceType", 1)),
            device_state=DeviceState(data.get("deviceState", 3)),
            timezone=data.get("timezone"),
            station_id=data.get("stationId"),
            power=data.get("power"),
            country=data.get("country"),
        )


@dataclass
class DeviceRealTimeData:
    """Real-time device data"""

    device_sn: str
    update_time: int  # UTC timestamp in seconds
    power: Optional[str]  # Rated power
    field_list: List[DeviceField]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeviceRealTimeData":
        field_list = [
            DeviceField.from_dict(field) for field in data.get("fieldList", [])
        ]
        return cls(
            device_sn=data.get("deviceSn", ""),
            update_time=data.get("updateTime", 0),
            power=data.get("power"),
            field_list=field_list,
        )

    def get_field_value(self, key: str) -> Optional[str]:
        """Get field value by key"""
        for field in self.field_list:
            if field.key == key:
                return field.value
        return None


@dataclass
class StatisticsValue:
    """Statistics value for a specific date/time"""

    date_time: str
    value: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StatisticsValue":
        return cls(date_time=data.get("dateTime", ""), value=data.get("value", ""))


@dataclass
class StatisticsData:
    """Statistics data for a parameter"""

    param_name: str
    value_list: List[StatisticsValue]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StatisticsData":
        value_list = [
            StatisticsValue.from_dict(v) for v in data.get("valueList", [])
        ]
        return cls(param_name=data.get("paramName", ""), value_list=value_list)


@dataclass
class DeviceAlarm:
    """Device alarm information"""

    trigger_time: int  # UTC timestamp
    resolve_time: Optional[int]  # UTC timestamp, 0 or None means happening
    status: AlarmStatus
    alarm_code: str
    alarm_fault_num: str
    alarm_level: AlarmLevel

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeviceAlarm":
        return cls(
            trigger_time=data.get("triggerTime", 0),
            resolve_time=data.get("resolveTime"),
            status=AlarmStatus(data.get("status", 0)),
            alarm_code=data.get("alarmCode", ""),
            alarm_fault_num=data.get("alarmFaultNum", ""),
            alarm_level=AlarmLevel(data.get("alarmLevel", 0)),
        )

    @property
    def is_active(self) -> bool:
        """Check if alarm is currently active"""
        return self.status == AlarmStatus.HAPPENING or self.resolve_time in (0, None)
