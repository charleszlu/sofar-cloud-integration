from enum import StrEnum, IntEnum


class DeviceType(IntEnum):
    INVERTER = 1
    LOGGER = 2
    METER = 3
    BATTERY = 4
    CH1000 = 27
    CHARGER = 28


class DeviceState(IntEnum):
    ONLINE = 1
    ALARM = 2
    OFFLINE = 3


class StationState(IntEnum):
    NORMAL = 1
    ALARM = 2
    CONNECTING = 3
    UNCONNECTED = 4


class StationType(IntEnum):
    RESIDENTIAL = 1
    COMMERCIAL_INDUSTRIAL = 2
    UTILITY = 3


class GridType(IntEnum):
    FULL_FEED_IN = 1
    SELF_CONSUMPTION = 2
    PV_STORAGE_SYSTEM = 3


class AlarmLevel(IntEnum):
    INFO = 0
    WARN = 1
    FAULT = 2


class AlarmStatus(IntEnum):
    HAPPENING = 0
    RECOVERED = 1


class WorkMode(IntEnum):
    SELF_CONSUMPTION = 0
    TIME_OF_USE = 1
    TIMING = 2
    PASSIVE = 3
    PEAK_SHAVING = 4
    OFF_GRID = 5
    GENERATOR = 6


class TimeType(IntEnum):
    FRAME_DATA = 1
    DATE = 2
    MONTH = 3
    YEAR = 4


class SofarCloudResponseCode(StrEnum):
    SUCCESS_ZERO = "0"
    SUCCESS_200 = "200"
    CLIENT_ISSUE = "4xx"
    SERVER_ISSUE = "5xx"
    UNKNOWN_ERROR = "999999"
    REPEAT_COMMIT = "602001"
    DEVICE_NOT_EXIST = "602002"
    NOT_SUPPORTED = "602003"
    DEVICE_OFFLINE = "602004"
    GATEWAY_NOT_EXIST = "602005"
    NO_STATION_AUTHORITY = "602006"
    WORK_MODE_COMMAND_SEND_ERROR = "603001"


class AccountType(IntEnum):
    USERNAME = 1
    MOBILE = 2
    EMAIL = 3


class DeviceStatisticsTimeType(IntEnum):
    EVERY_DAY_STATISTICS_WITHIN_30_DAYS = 1
    EVERY_MONTH_STATISTICS_WITHIN_12_MONTHS = 2
    YEARS = 3


class StationHistoryTimeType(IntEnum):
    FRAME_DATA = 1
    DATE = 2
    MONTH = 3
    YEAR = 4


class EnergyStorageWorkMode(IntEnum):
    SELF_CONSUMPTION = 0
    TIME_OF_USE = 1
    TIMING = 2
    PASSIVE = 3
    PEAK_SHAVING = 4
    OFF_GRID = 5
    GENERATOR = 6


class RuleEnableState(IntEnum):
    DISABLE = 0
    ENABLE = 1


class PassiveModeType(IntEnum):
    CHARGE = 1
    DISCHARGE = 2
    IDLE = 3


class ChargeSource(IntEnum):
    CHARGE_FROM_GRID = 0
    CHARGE_FROM_GENERATOR = 1


class PowerMode(IntEnum):
    REACTIVE_POWER = 0
    POWER_FACTOR = 1


class OnOffState(IntEnum):
    OFF = 0
    ON = 1


class SvgMode(IntEnum):
    FIX_MODE = 0
    REACTIVE_POWER = 1


class StationHistoryFrameParameter(StrEnum):
    GENERATION_POWER = "generationPower"
    GRID_POWER = "gridPower"
    USE_POWER = "usePower"
    CHARGE_POWER = "chargePower"


class StationHistoryAggregateParameter(StrEnum):
    GENERATION_VALUE = "generationValue"
    SELLING_VALUE = "sellingValue"
    PURCHASE_VALUE = "purchaseValue"
    USE_VALUE = "useValue"
    CHARGE_VALUE = "chargeValue"
    DISCHARGE_VALUE = "dischargeValue"


class InverterStatusValue(IntEnum):
    WAITING = 0
    CHECKING = 1
    ON_GRID = 2
    EMERGENCY_POWER = 3
    RECOVERABLE_FAULT = 4
    PERMANENT_FAULT = 5
    UPGRADING = 6
    SELF_CHARGE = 7
    SVG = 8
    PID = 9


class InverterBatteryStatusValue(IntEnum):
    CHARGING = 1
    DISCHARGING = 2
    IDLE = 3
