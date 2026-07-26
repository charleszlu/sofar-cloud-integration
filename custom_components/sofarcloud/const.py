from __future__ import annotations

from datetime import timedelta

DOMAIN = "sofarcloud"
MANUFACTURER = "Sofar"

CONF_APP_ID = "app_id"
CONF_APP_SECRET = "app_secret"
CONF_ACCOUNT_NAME = "account_name"
CONF_ACCOUNT_TYPE = "account_type"
CONF_BASE_URL = "base_url"

DEFAULT_BASE_URL = "https://eu.sofarcloud.com/api/openapi"
DEFAULT_SCAN_INTERVAL_SECONDS = 60

OPTION_SCAN_INTERVAL_SECONDS = "scan_interval_seconds"
OPTION_ENABLE_UNKNOWN_SENSORS = "enable_unknown_sensors"
OPTION_ENABLE_CONTROL_ENTITIES = "enable_control_entities"
OPTION_ACKNOWLEDGE_CONTROL_RISK = "acknowledge_control_risk"
OPTION_ALARM_HISTORY_DAYS = "alarm_history_days"
OPTION_ALARM_POLL_WINDOW_HOURS = "alarm_poll_window_hours"
OPTION_ENABLE_ALARM_EVENTS = "enable_alarm_events"
OPTION_ENABLE_ALARM_NOTIFICATIONS = "enable_alarm_notifications"
OPTION_NOTIFY_ALARM_LEVELS = "notify_alarm_levels"
OPTION_MAX_ALARM_ATTRIBUTE_ITEMS = "max_alarm_attribute_items"
OPTION_ENABLE_LIFETIME_ENERGY_SENSORS = "enable_lifetime_energy_sensors"
OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL = "enable_initial_daily_energy_backfill"
OPTION_ENERGY_CORRECTION_TOLERANCE_KWH = "energy_correction_tolerance_kwh"
OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH = "energy_reset_near_zero_threshold_kwh"
OPTION_LIFETIME_ENERGY_SENSOR_FIELDS = "lifetime_energy_sensor_fields"

DEFAULT_LIFETIME_ENERGY_SENSOR_FIELDS = [
    "inv$generationToday",
    "inv$loadTody",
    "inv$purchaseToday",
    "inv$sellingToday",
    "inv$chargeToday",
    "inv$dischargeToday",
]

DEFAULT_OPTIONS = {
    OPTION_SCAN_INTERVAL_SECONDS: DEFAULT_SCAN_INTERVAL_SECONDS,
    OPTION_ENABLE_UNKNOWN_SENSORS: False,
    OPTION_ENABLE_CONTROL_ENTITIES: False,
    OPTION_ACKNOWLEDGE_CONTROL_RISK: False,
    OPTION_ALARM_HISTORY_DAYS: 7,
    OPTION_ALARM_POLL_WINDOW_HOURS: 48,
    OPTION_ENABLE_ALARM_EVENTS: True,
    OPTION_ENABLE_ALARM_NOTIFICATIONS: False,
    OPTION_NOTIFY_ALARM_LEVELS: ["fault"],
    OPTION_MAX_ALARM_ATTRIBUTE_ITEMS: 10,
    OPTION_ENABLE_LIFETIME_ENERGY_SENSORS: True,
    OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL: False,
    OPTION_ENERGY_CORRECTION_TOLERANCE_KWH: 0.02,
    OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH: 0.05,
    OPTION_LIFETIME_ENERGY_SENSOR_FIELDS: list(DEFAULT_LIFETIME_ENERGY_SENSOR_FIELDS),
}

SCAN_INTERVAL_MIN_SECONDS = 60
SCAN_INTERVAL_MAX_SECONDS = 3600

UPDATE_INTERVAL_DEFAULT = timedelta(seconds=DEFAULT_SCAN_INTERVAL_SECONDS)

INVERTER_DEVICE_TYPE = 1

UNSAFE_COMMAND_ENDPOINTS = {
    "/deviceCmd/v2/energyStorage/set",
    "/deviceCmd/v2/powerOnOrOff/set",
    "/deviceCmd/v2/powerControl/set",
}
