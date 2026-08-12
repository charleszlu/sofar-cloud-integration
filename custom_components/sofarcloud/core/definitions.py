from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from re import sub as re_sub
from typing import Any

from yaml import safe_load

from .enums import InverterBatteryStatusValue, InverterStatusValue

TELEMETRY_FIELD_LABELS: dict[str, str] = {
    "inv$BatConfig_CapacityBat": "Battery capacity",
    "inv$radiatorTemp6": "Radiator temperature",
    "inv$generationToday": "Generation today",
    "inv$generationTotal": "Generation total",
    "inv$chargeToday": "Charge today",
    "inv$chargeTotal": "Charge total",
    "inv$dischargeToday": "Discharge today",
    "inv$dischargeTotal": "Discharge total",
    "inv$loadTody": "Load today",
    "inv$loadTotal": "Load total",
    "inv$purchaseToday": "Purchase today",
    "inv$purchaseTotal": "Purchase total",
    "inv$sellingToday": "Selling today",
    "inv$sellingTotal": "Selling total",
    "inv$status": "Status",
    "inv$todayGenTime": "Today generation time",
    "inv$gridFreq": "Grid frequency",
    "inv$avergeBatSOC": "Battery SOC",
    "inv$totalActivePower": "Total active power",
    "inv$totalApparentPower": "Total apparent power",
    "inv$totalBatPower": "Total battery power",
    "inv$totalGenTime": "Total generation time",
    "inv$totalLoadPower": "Total load power",
    "inv$totalPowerFactor": "Total power factor",
    "inv$totalPvPower": "Total PV power",
    "inv$totalReactivePower": "Total reactive power",
    "inv$totalRunTime": "Total runtime",
}



def _clean_telemetry_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re_sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _load_telemetry_field_metadata() -> dict[str, dict[str, Any]]:
    spec_path = Path(__file__).resolve().parents[1] / "openapi" / "sofarcloud.openapi.yaml"
    try:
        spec = safe_load(spec_path.read_text(encoding="utf-8"))
        metadata = spec["components"]["schemas"]["InverterTelemetryFieldKey"].get(
            "x-fieldMetadata", {}
        )
        if not isinstance(metadata, Mapping):
            return {}

        result: dict[str, dict[str, Any]] = {}
        for key, details in metadata.items():
            if isinstance(details, Mapping):
                result[str(key)] = dict(details)
        return result
    except Exception:
        return {}


TELEMETRY_FIELD_METADATA: dict[str, dict[str, Any]] = _load_telemetry_field_metadata()


def _load_daily_reset_energy_field_keys() -> tuple[str, ...]:
    spec_path = Path(__file__).resolve().parents[1] / "openapi" / "sofarcloud.openapi.yaml"
    try:
        spec = safe_load(spec_path.read_text(encoding="utf-8"))
        metadata = spec["components"]["schemas"]["InverterTelemetryFieldKey"].get(
            "x-fieldMetadata", {}
        )

        keys: list[str] = []
        for key, details in metadata.items():
            if not isinstance(details, Mapping):
                continue

            unit = str(details.get("unit") or "").strip().lower()
            description = str(details.get("description") or "").strip().lower()
            key_lower = str(key).lower()
            looks_daily = key_lower.endswith("today") or key_lower.endswith("tody") or "today" in description
            if unit == "kwh" and looks_daily:
                keys.append(str(key))

        return tuple(sorted(set(keys)))
    except Exception:
        return ()


DAILY_RESET_ENERGY_FIELD_KEYS: tuple[str, ...] = _load_daily_reset_energy_field_keys()


BATTERY_STATUS_LABELS: dict[int, str] = {
    int(InverterBatteryStatusValue.CHARGING): "Charging",
    int(InverterBatteryStatusValue.DISCHARGING): "Discharging",
    int(InverterBatteryStatusValue.IDLE): "Idle",
}


def _normalize_value_label_key(value: Any) -> int | str:
    try:
        numeric = int(str(value).strip())
    except (TypeError, ValueError):
        return str(value).strip()
    return numeric


def _load_telemetry_value_labels() -> dict[str, dict[int | str, str]]:
    spec_path = Path(__file__).resolve().parents[1] / "openapi" / "sofarcloud.openapi.yaml"
    result: dict[str, dict[int | str, str]] = {}

    try:
        spec = safe_load(spec_path.read_text(encoding="utf-8"))
        metadata = spec["components"]["schemas"]["InverterTelemetryFieldKey"].get(
            "x-fieldMetadata", {}
        )

        if isinstance(metadata, Mapping):
            for field_key, details in metadata.items():
                if not isinstance(details, Mapping):
                    continue

                raw_values = (
                    details.get("values")
                    or details.get("value_map")
                    or details.get("valueMap")
                    or details.get("x-valueMap")
                )
                if not isinstance(raw_values, Mapping):
                    continue

                value_labels: dict[int | str, str] = {}
                for raw_value, label in raw_values.items():
                    if label is None:
                        continue
                    cleaned_label = re_sub(r"\s+", " ", str(label)).strip()
                    if not cleaned_label:
                        continue
                    value_labels[_normalize_value_label_key(raw_value)] = cleaned_label

                if value_labels:
                    result[str(field_key)] = value_labels
    except Exception:
        pass

    for idx in range(1, 13):
        result.setdefault(f"inv$bat{idx}Status", dict(BATTERY_STATUS_LABELS))

    return result


TELEMETRY_VALUE_LABELS: dict[str, dict[int | str, str]] = _load_telemetry_value_labels()

INVERTER_STATUS_LABELS: dict[int, str] = {
    int(InverterStatusValue.WAITING): "Waiting",
    int(InverterStatusValue.CHECKING): "Checking",
    int(InverterStatusValue.ON_GRID): "On-grid",
    int(InverterStatusValue.EMERGENCY_POWER): "Emergency power",
    int(InverterStatusValue.RECOVERABLE_FAULT): "Recoverable fault",
    int(InverterStatusValue.PERMANENT_FAULT): "Permanent fault",
    int(InverterStatusValue.UPGRADING): "Upgrading",
    int(InverterStatusValue.SELF_CHARGE): "self-charge",
    int(InverterStatusValue.SVG): "SVG",
    int(InverterStatusValue.PID): "PID",
}

RESPONSE_CODE_LABELS: dict[str, str] = {
    "0": "success",
    "200": "success",
    "4xx": "client issue",
    "5xx": "server issue",
    "999999": "unknown error",
    "602001": "repeat commit",
    "602002": "device not exist",
    "602003": "not support",
    "602004": "device offline",
    "602005": "gateway not exist",
    "602006": "no authority of this station",
    "603001": "work mode command send error",
}


@dataclass(frozen=True)
class AlarmCodeMetadata:
    code: str
    fault_number: str | None
    display_name: str
    solution: str | None = None


def _clean_alarm_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re_sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _iter_alarm_metadata_entries(raw_metadata: Any):
    if isinstance(raw_metadata, Mapping):
        for code, details in raw_metadata.items():
            if isinstance(details, Mapping):
                yield str(code), details
        return

    if isinstance(raw_metadata, list):
        for details in raw_metadata:
            if not isinstance(details, Mapping):
                continue
            code = details.get("value") or details.get("code") or details.get("alarmCode")
            if code is None:
                continue
            yield str(code), details


def _humanize_identifier(value: str) -> str:
    cleaned = value.replace("inv$", "").replace("logger$", "")
    cleaned = cleaned.replace("_", " ")
    cleaned = re_sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", cleaned)
    cleaned = re_sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return value

    token_map = {
        "bat": "Battery",
        "cur": "Current",
        "vol": "Voltage",
        "gen": "Generation",
        "freq": "Frequency",
        "temp": "Temperature",
        "soc": "SOC",
        "app": "Apparent",
    }
    normalized_tokens: list[str] = []
    for token in cleaned.split(" "):
        pv_match = re_sub(r"^pv(\d+)$", r"PV\1", token, flags=0)
        if pv_match != token:
            normalized_tokens.append(pv_match)
            continue

        mapped = token_map.get(token.lower())
        if mapped is not None:
            normalized_tokens.append(mapped)
            continue

        if token.isupper() or token[:1].isdigit():
            normalized_tokens.append(token)
            continue

        normalized_tokens.append(token[:1].upper() + token[1:])

    return " ".join(normalized_tokens)


def _is_useful_telemetry_fallback(field_key: str, fallback: str) -> bool:
    candidate = fallback.strip()
    if not candidate:
        return False
    if candidate == field_key or candidate.lower() == field_key.lower():
        return False
    if candidate.startswith(("inv$", "logger$")):
        return False
    if candidate in {"kW", "kWh", "V", "A", "Hz", "%", "p.u.", "℃", "°C"}:
        return False
    if (
        len(candidate) <= 4
        and candidate.replace(".", "").isalpha()
        and candidate.upper() == candidate
    ):
        return False
    return True


def _load_alarm_code_metadata() -> dict[str, AlarmCodeMetadata]:
    spec_path = Path(__file__).resolve().parents[1] / "openapi" / "sofarcloud.openapi.yaml"
    try:
        spec = safe_load(spec_path.read_text(encoding="utf-8"))
        schema = spec["components"]["schemas"]["AlarmCode"]
        raw_metadata = schema.get("x-alarmCodeMetadata", {})

        result: dict[str, AlarmCodeMetadata] = {}
        for code, details in _iter_alarm_metadata_entries(raw_metadata):
            display_name = _clean_alarm_text(details.get("name")) or _humanize_identifier(code)
            fault_number = _clean_alarm_text(details.get("number"))
            solution = _clean_alarm_text(details.get("solution"))
            result[code] = AlarmCodeMetadata(
                code=code,
                fault_number=fault_number,
                display_name=display_name,
                solution=solution,
            )
        return result
    except Exception:
        return {}


ALARM_CODE_METADATA = _load_alarm_code_metadata()
ALARM_CODE_LABELS: dict[str, str] = {
    code: metadata.display_name for code, metadata in ALARM_CODE_METADATA.items()
}


def get_telemetry_field_label(field_key: str, fallback: str | None = None) -> str:
    if field_key in TELEMETRY_FIELD_LABELS:
        return TELEMETRY_FIELD_LABELS[field_key]

    metadata = TELEMETRY_FIELD_METADATA.get(field_key)
    if metadata:
        for metadata_key in ("label", "display_name", "displayName", "name", "description"):
            metadata_label = _clean_telemetry_text(metadata.get(metadata_key))
            if metadata_label and _is_useful_telemetry_fallback(field_key, metadata_label):
                return metadata_label[:1].upper() + metadata_label[1:]

    if fallback and _is_useful_telemetry_fallback(field_key, fallback):
        return fallback.strip()
    return _humanize_identifier(field_key)


def describe_response_code(code: Any) -> str:
    code_str = str(code)
    return RESPONSE_CODE_LABELS.get(code_str, code_str)


def is_success_response_code(code: Any) -> bool:
    return str(code) in {"0", "200"}


def describe_inverter_status(value: Any) -> str:
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return str(value)
    return INVERTER_STATUS_LABELS.get(normalized, str(normalized))


def is_battery_status_field(field_key: str) -> bool:
    if not field_key.startswith("inv$bat") or not field_key.endswith("Status"):
        return False
    battery_index = field_key.removeprefix("inv$bat").removesuffix("Status")
    try:
        return 1 <= int(battery_index) <= 12
    except ValueError:
        return False


def describe_battery_status(value: Any) -> str:
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return str(value)

    try:
        status = InverterBatteryStatusValue(normalized)
    except ValueError:
        return str(normalized)

    return BATTERY_STATUS_LABELS.get(int(status), str(normalized))


def get_telemetry_field_value_options(field_key: str) -> list[str] | None:
    value_labels = TELEMETRY_VALUE_LABELS.get(field_key)
    if value_labels:
        return list(dict.fromkeys(value_labels.values()))
    if field_key == "inv$status":
        return list(INVERTER_STATUS_LABELS.values())
    return None


def describe_telemetry_field_value(field_key: str, value: Any) -> Any:
    if field_key == "inv$status":
        return describe_inverter_status(value)

    value_labels = TELEMETRY_VALUE_LABELS.get(field_key)
    if value_labels:
        normalized_key = _normalize_value_label_key(value)
        if normalized_key in value_labels:
            return value_labels[normalized_key]
        raw_key = str(value).strip()
        if raw_key in value_labels:
            return value_labels[raw_key]
        return str(value)

    if is_battery_status_field(field_key):
        return describe_battery_status(value)

    return value


def get_alarm_code_metadata(code: Any, alarm_fault_num: Any | None = None) -> AlarmCodeMetadata:
    raw_code = "" if code is None else str(code).strip()
    metadata = ALARM_CODE_METADATA.get(raw_code)
    if metadata is not None:
        return metadata

    fault_number = _clean_alarm_text(alarm_fault_num)
    return AlarmCodeMetadata(
        code=raw_code,
        fault_number=fault_number,
        display_name=raw_code or "Unknown alarm code",
        solution=None,
    )


def validate_station_history_parameters(time_type: Any, params: Any) -> None:
    try:
        normalized_time_type = int(time_type)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid station history timeType") from exc

    if normalized_time_type == 1:
        allowed = {"generationPower", "gridPower", "usePower", "chargePower"}
    elif normalized_time_type in {2, 3, 4}:
        allowed = {
            "generationValue",
            "sellingValue",
            "purchaseValue",
            "useValue",
            "chargeValue",
            "dischargeValue",
        }
    else:
        raise ValueError("Invalid station history timeType")

    values = [params] if isinstance(params, str) else list(params)
    invalid = [value for value in values if value not in allowed]
    if invalid:
        raise ValueError(f"Invalid station history parameter(s): {', '.join(invalid)}")


def describe_alarm_code(code: str) -> str:
    return get_alarm_code_metadata(code).display_name


def get_daily_reset_energy_field_keys() -> tuple[str, ...]:
    return DAILY_RESET_ENERGY_FIELD_KEYS


_WORK_MODE_LABELS: dict[int, str] = {
    0: "Self-consumption",
    1: "Time of use",
    2: "Timing",
    3: "Passive",
    4: "Peak shaving",
    5: "Off-grid",
    6: "Generator",
}

_WORK_MODE_BY_LABEL: dict[str, int] = {v.lower(): k for k, v in _WORK_MODE_LABELS.items()}


def describe_energy_storage_work_mode(value: Any) -> str:
    try:
        return _WORK_MODE_LABELS[int(value)]
    except (TypeError, ValueError, KeyError):
        return str(value)


def parse_energy_storage_work_mode(label_or_value: Any) -> int:
    if isinstance(label_or_value, int):
        if label_or_value in _WORK_MODE_LABELS:
            return label_or_value
        raise ValueError(f"Unknown work mode value: {label_or_value}")
    normalized = str(label_or_value).strip().lower()
    if normalized in _WORK_MODE_BY_LABEL:
        return _WORK_MODE_BY_LABEL[normalized]
    try:
        parsed = int(label_or_value)
        if parsed in _WORK_MODE_LABELS:
            return parsed
    except (TypeError, ValueError):
        pass
    raise ValueError(f"Cannot parse work mode from: {label_or_value!r}")
