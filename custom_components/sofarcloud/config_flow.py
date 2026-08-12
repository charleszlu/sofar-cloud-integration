from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_ACCOUNT_NAME,
    CONF_ACCOUNT_TYPE,
    CONF_APP_ID,
    CONF_APP_SECRET,
    CONF_BASE_URL,
    DEFAULT_BASE_URL,
    DEFAULT_OPTIONS,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    OPTION_ALARM_HISTORY_DAYS,
    OPTION_ALARM_POLL_WINDOW_HOURS,
    OPTION_ENABLE_ALARM_NOTIFICATIONS,
    OPTION_ENABLE_POWER_CONTROL,
    OPTION_ENABLE_WORK_MODE_CONTROL,
    OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL,
    OPTION_ENABLE_LIFETIME_ENERGY_SENSORS,
    OPTION_ENABLE_UNKNOWN_SENSORS,
    OPTION_ENERGY_CORRECTION_TOLERANCE_KWH,
    OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH,
    OPTION_LIFETIME_ENERGY_SENSOR_FIELDS,
    OPTION_MAX_ALARM_ATTRIBUTE_ITEMS,
    OPTION_NOTIFY_ALARM_LEVELS,
    OPTION_SCAN_INTERVAL_SECONDS,
    SCAN_INTERVAL_MAX_SECONDS,
    SCAN_INTERVAL_MIN_SECONDS,
)
from .core.client import SofarCloudClient
from .core.definitions import get_daily_reset_energy_field_keys, get_telemetry_field_label
from .core.enums import AccountType
from .core.exceptions import SofarCloudAPIError, SofarCloudAuthError, SofarCloudRateLimitError

ALARM_LEVEL_CHOICES = ["fault", "warn", "info"]
ACCOUNT_TYPE_CHOICES = [
    selector.SelectOptionDict(value=str(AccountType.USERNAME.value), label="Username"),
    selector.SelectOptionDict(value=str(AccountType.MOBILE.value), label="Mobile"),
    selector.SelectOptionDict(value=str(AccountType.EMAIL.value), label="Email"),
]

_LOGGER = logging.getLogger(__name__)


def _lifetime_energy_field_choices() -> list[selector.SelectOptionDict]:
    keys = list(get_daily_reset_energy_field_keys())
    if not keys:
        keys = [
            "inv$generationToday",
            "inv$loadTody",
            "inv$purchaseToday",
            "inv$sellingToday",
            "inv$chargeToday",
            "inv$dischargeToday",
        ]

    return [
        selector.SelectOptionDict(value=key, label=get_telemetry_field_label(key))
        for key in keys
    ]


def _alarm_level_choices() -> list[selector.SelectOptionDict]:
    return [selector.SelectOptionDict(value=level, label=level.title()) for level in ALARM_LEVEL_CHOICES]


def _normalize_alarm_levels(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, list):
        values = [str(item) for item in value]
    else:
        values = [str(value)]

    return [level for level in values if level in ALARM_LEVEL_CHOICES]


def _build_options_schema(options: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                OPTION_SCAN_INTERVAL_SECONDS,
                default=int(options.get(OPTION_SCAN_INTERVAL_SECONDS, DEFAULT_SCAN_INTERVAL_SECONDS)),
            ): vol.All(
                vol.Coerce(int),
                vol.Range(min=SCAN_INTERVAL_MIN_SECONDS, max=SCAN_INTERVAL_MAX_SECONDS),
            ),
            vol.Required(
                OPTION_ENABLE_UNKNOWN_SENSORS,
                default=bool(options[OPTION_ENABLE_UNKNOWN_SENSORS]),
            ): bool,
            vol.Required(
                OPTION_ENABLE_LIFETIME_ENERGY_SENSORS,
                default=bool(options[OPTION_ENABLE_LIFETIME_ENERGY_SENSORS]),
            ): bool,
            vol.Required(
                OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL,
                default=bool(options[OPTION_ENABLE_INITIAL_DAILY_ENERGY_BACKFILL]),
            ): bool,
            vol.Required(
                OPTION_ENERGY_CORRECTION_TOLERANCE_KWH,
                default=float(options[OPTION_ENERGY_CORRECTION_TOLERANCE_KWH]),
            ): vol.All(vol.Coerce(float), vol.Range(min=0, max=5)),
            vol.Required(
                OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH,
                default=float(options[OPTION_ENERGY_RESET_NEAR_ZERO_THRESHOLD_KWH]),
            ): vol.All(vol.Coerce(float), vol.Range(min=0, max=5)),
            vol.Required(
                OPTION_LIFETIME_ENERGY_SENSOR_FIELDS,
                default=list(options[OPTION_LIFETIME_ENERGY_SENSOR_FIELDS]),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_lifetime_energy_field_choices(),
                    multiple=True,
                )
            ),
            vol.Required(
                OPTION_ENABLE_POWER_CONTROL,
                default=bool(options[OPTION_ENABLE_POWER_CONTROL]),
            ): bool,
            vol.Required(
                OPTION_ENABLE_WORK_MODE_CONTROL,
                default=bool(options[OPTION_ENABLE_WORK_MODE_CONTROL]),
            ): bool,
            vol.Required(
                OPTION_ALARM_HISTORY_DAYS,
                default=int(options[OPTION_ALARM_HISTORY_DAYS]),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=30, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
            vol.Required(
                OPTION_ALARM_POLL_WINDOW_HOURS,
                default=int(options[OPTION_ALARM_POLL_WINDOW_HOURS]),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=168, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
            vol.Required(
                OPTION_ENABLE_ALARM_NOTIFICATIONS,
                default=bool(options[OPTION_ENABLE_ALARM_NOTIFICATIONS]),
            ): bool,
            vol.Required(
                OPTION_NOTIFY_ALARM_LEVELS,
                default=list(options[OPTION_NOTIFY_ALARM_LEVELS]),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_alarm_level_choices(),
                    multiple=True,
                )
            ),
            vol.Required(
                OPTION_MAX_ALARM_ATTRIBUTE_ITEMS,
                default=int(options[OPTION_MAX_ALARM_ATTRIBUTE_ITEMS]),
            ): vol.All(vol.Coerce(int), vol.Range(min=1, max=25)),
        }
    )


def _entry_unique_id(account_name: str, base_url: str) -> str:
    return f"{account_name.lower()}::{base_url.rstrip('/').lower()}"


def _validate_input(data: dict[str, Any]) -> None:
    client = SofarCloudClient(
        app_id=data[CONF_APP_ID],
        app_secret=data[CONF_APP_SECRET],
        account_name=data[CONF_ACCOUNT_NAME],
        account_type=int(data[CONF_ACCOUNT_TYPE]),
        password=data[CONF_PASSWORD],
        base_url=data[CONF_BASE_URL],
    )

    try:
        client.authenticate()
        client.list_devices(page=1, page_size=1)
    finally:
        client.close()


class SofarCloudConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = dict(user_input)
            user_input[CONF_ACCOUNT_TYPE] = int(user_input[CONF_ACCOUNT_TYPE])
            unique_id = _entry_unique_id(user_input[CONF_ACCOUNT_NAME], user_input[CONF_BASE_URL])
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()

            try:
                await self.hass.async_add_executor_job(_validate_input, user_input)
            except SofarCloudAuthError:
                errors["base"] = "invalid_auth"
            except SofarCloudRateLimitError:
                errors["base"] = "rate_limited"
            except SofarCloudAPIError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error while validating SofarCloud config flow input")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title=f"SofarCloud ({user_input[CONF_ACCOUNT_NAME]})",
                    data=user_input,
                    options=DEFAULT_OPTIONS,
                )

        data_schema = vol.Schema(
            {
                vol.Required(CONF_APP_ID): str,
                vol.Required(CONF_APP_SECRET): str,
                vol.Required(CONF_ACCOUNT_NAME): str,
                vol.Required(
                    CONF_ACCOUNT_TYPE,
                    default=str(AccountType.EMAIL.value),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=ACCOUNT_TYPE_CHOICES)
                ),
                vol.Required(CONF_PASSWORD): str,
                vol.Required(CONF_BASE_URL, default=DEFAULT_BASE_URL): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry

        if user_input is not None and entry is not None:
            new_data = dict(entry.data)
            new_data[CONF_APP_SECRET] = user_input[CONF_APP_SECRET]
            new_data[CONF_PASSWORD] = user_input[CONF_PASSWORD]

            try:
                await self.hass.async_add_executor_job(_validate_input, new_data)
            except SofarCloudAuthError:
                errors["base"] = "invalid_auth"
            except SofarCloudRateLimitError:
                errors["base"] = "rate_limited"
            except SofarCloudAPIError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error while validating SofarCloud reauth input")
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(entry, data=new_data)
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        schema = vol.Schema(
            {
                vol.Required(CONF_APP_SECRET): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return SofarCloudOptionsFlow(config_entry)


class SofarCloudOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            user_input = dict(user_input)
            user_input[OPTION_NOTIFY_ALARM_LEVELS] = _normalize_alarm_levels(
                user_input.get(OPTION_NOTIFY_ALARM_LEVELS)
            )
            # NumberSelector returns float; coerce back to int.
            for key in (OPTION_ALARM_HISTORY_DAYS, OPTION_ALARM_POLL_WINDOW_HOURS):
                if key in user_input:
                    user_input[key] = int(user_input[key])
            return self.async_create_entry(title="", data=user_input)

        options = dict(DEFAULT_OPTIONS)
        options.update(self._config_entry.options)

        schema = _build_options_schema(options)
        return self.async_show_form(step_id="init", data_schema=schema)
