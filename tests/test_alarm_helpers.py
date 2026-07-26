from __future__ import annotations

from custom_components.sofarcloud.core.alarm import (
    alarm_transition_event_type,
    cap_alarm_attribute_items,
    get_alarm_metadata,
    make_alarm_key,
    normalize_alarm_level,
    normalize_alarm_status,
    prefer_alarm_record,
)
from custom_components.sofarcloud.core.models import AlarmRow


def test_known_alarm_metadata_lookup() -> None:
    metadata = get_alarm_metadata("INV_G3_BusShortCircuit", "333")
    assert metadata.code == "INV_G3_BusShortCircuit"
    assert metadata.fault_num == "333"
    assert metadata.name
    assert metadata.is_known in {True, False}


def test_unknown_alarm_metadata_fallback() -> None:
    metadata = get_alarm_metadata("CUSTOM_ALARM", "777")
    assert metadata.code == "CUSTOM_ALARM"
    assert metadata.fault_num == "777"
    assert metadata.name == "CUSTOM_ALARM"
    assert metadata.solution is None
    assert metadata.is_known is False


def test_alarm_code_remains_string_and_unknown_codes_do_not_crash() -> None:
    alarm_row = AlarmRow.model_validate({"alarmCode": "CUSTOM_ALARM", "alarmFaultNum": "777"})
    assert alarm_row.alarmCode == "CUSTOM_ALARM"
    assert alarm_row.alarm_metadata.name == "CUSTOM_ALARM"
    assert alarm_row.alarm_metadata.is_known is False


def test_alarm_key_deduplication() -> None:
    left = make_alarm_key("SN1", "GridOVP", "001", 123)
    right = make_alarm_key("SN1", "GridOVP", "001", "123")
    different = make_alarm_key("SN1", "GridOVP", "001", 124)

    assert left == right
    assert left != different


def test_alarm_level_mapping() -> None:
    assert normalize_alarm_level(2) == "fault"
    assert normalize_alarm_level("1") == "warn"
    assert normalize_alarm_level(0) == "info"
    assert normalize_alarm_level(None) == "unknown"


def test_alarm_status_mapping() -> None:
    assert normalize_alarm_status(0, None) == "happening"
    assert normalize_alarm_status(1, None) == "recovered"
    assert normalize_alarm_status(None, 0) == "happening"
    assert normalize_alarm_status(None, 1) == "recovered"
    assert normalize_alarm_status(None, "1740758401") == "recovered"


def test_alarm_recovery_clears_active_state_and_fires_once() -> None:
    previous = {
        "status_name": "happening",
        "trigger_time": "100",
        "resolve_time": 0,
    }
    incoming_active = {
        "status_name": "happening",
        "trigger_time": "100",
        "resolve_time": 0,
    }
    recovered = {
        "status_name": "recovered",
        "trigger_time": "100",
        "resolve_time": 200,
    }

    assert prefer_alarm_record(previous, recovered) == recovered
    assert prefer_alarm_record(recovered, incoming_active) == recovered
    assert alarm_transition_event_type(previous, recovered, backfill=False) == "recovered"


def test_alarm_backfill_suppresses_transition_events() -> None:
    current = {
        "status_name": "happening",
        "trigger_time": "100",
        "resolve_time": 0,
    }

    assert alarm_transition_event_type(None, current, backfill=True) is None
    assert alarm_transition_event_type(None, current, backfill=False) == "raised"


def test_alarm_attributes_are_capped() -> None:
    items = [{"alarm_code": f"CUSTOM{i}"} for i in range(3)]

    assert len(cap_alarm_attribute_items(items, 2)) == 2
