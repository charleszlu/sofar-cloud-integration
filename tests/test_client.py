#!/usr/bin/env python3
"""
Simple validation script to test the SofarCloud API client

This script tests the basic functionality without requiring actual API credentials.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sofar_cloud import (
    SofarCloudClient,
    DeviceType,
    DeviceState,
    TimeType,
    AccountType,
    Device,
    DeviceRealTimeData,
    DeviceField,
    StatisticsData,
    StatisticsValue,
    DeviceAlarm,
    AlarmLevel,
    AlarmStatus,
)


def test_enums():
    """Test enum values"""
    print("\n--- Testing Enums ---")
    
    # DeviceType
    assert DeviceType.INVERTER == 1
    assert DeviceType.LOGGER == 2
    assert DeviceType.BATTERY == 4
    assert DeviceType.CH1000 == 27
    print("✓ DeviceType enum")
    
    # DeviceState
    assert DeviceState.ONLINE == 1
    assert DeviceState.ALARM == 2
    assert DeviceState.OFFLINE == 3
    print("✓ DeviceState enum")
    
    # TimeType
    assert TimeType.DAILY == 1
    assert TimeType.MONTHLY == 2
    assert TimeType.YEARLY == 3
    print("✓ TimeType enum")
    
    # AccountType
    assert AccountType.USERNAME == 1
    assert AccountType.MOBILE == 2
    assert AccountType.EMAIL == 3
    print("✓ AccountType enum")
    
    # AlarmLevel
    assert AlarmLevel.INFO == 0
    assert AlarmLevel.WARN == 1
    assert AlarmLevel.FAULT == 2
    print("✓ AlarmLevel enum")
    
    # AlarmStatus
    assert AlarmStatus.HAPPENING == 0
    assert AlarmStatus.RECOVERED == 1
    print("✓ AlarmStatus enum")


def test_models():
    """Test model instantiation and methods"""
    print("\n--- Testing Models ---")
    
    # DeviceField
    field_data = {
        "key": "pv_power",
        "name": "PV Power",
        "value": "1500",
        "unit": "W"
    }
    field = DeviceField.from_dict(field_data)
    assert field.key == "pv_power"
    assert field.name == "PV Power"
    assert field.value == "1500"
    assert field.unit == "W"
    print("✓ DeviceField model")
    
    # Device
    device_data = {
        "deviceSn": "SS123456789",
        "deviceType": 1,
        "deviceState": 1,
        "timezone": "Asia/Shanghai",
        "stationId": 12345,
        "power": "5.0"
    }
    device = Device.from_dict(device_data)
    assert device.device_sn == "SS123456789"
    assert device.device_type == DeviceType.INVERTER
    assert device.device_state == DeviceState.ONLINE
    assert device.timezone == "Asia/Shanghai"
    print("✓ Device model")
    
    # DeviceRealTimeData
    realtime_data = {
        "deviceSn": "SS123456789",
        "updateTime": 1672531200,
        "power": "5.0",
        "fieldList": [
            {"key": "pv_power", "name": "PV Power", "value": "1500", "unit": "W"},
            {"key": "battery_soc", "name": "Battery SOC", "value": "85", "unit": "%"}
        ]
    }
    realtime = DeviceRealTimeData.from_dict(realtime_data)
    assert realtime.device_sn == "SS123456789"
    assert len(realtime.field_list) == 2
    assert realtime.get_field_value("pv_power") == "1500"
    assert realtime.get_field_value("battery_soc") == "85"
    assert realtime.get_field_value("nonexistent") is None
    print("✓ DeviceRealTimeData model")
    
    # StatisticsValue
    stat_value_data = {"dateTime": "2025-01-01", "value": "10.5"}
    stat_value = StatisticsValue.from_dict(stat_value_data)
    assert stat_value.date_time == "2025-01-01"
    assert stat_value.value == "10.5"
    print("✓ StatisticsValue model")
    
    # StatisticsData
    stat_data = {
        "paramName": "generationEnergy",
        "valueList": [
            {"dateTime": "2025-01-01", "value": "10.5"},
            {"dateTime": "2025-01-02", "value": "12.3"}
        ]
    }
    stats = StatisticsData.from_dict(stat_data)
    assert stats.param_name == "generationEnergy"
    assert len(stats.value_list) == 2
    print("✓ StatisticsData model")
    
    # DeviceAlarm
    alarm_data = {
        "triggerTime": 1672531200,
        "resolveTime": 1672534800,
        "status": 1,
        "alarmCode": "GridOVP",
        "alarmFaultNum": "001",
        "alarmLevel": 2
    }
    alarm = DeviceAlarm.from_dict(alarm_data)
    assert alarm.trigger_time == 1672531200
    assert alarm.alarm_code == "GridOVP"
    assert alarm.alarm_level == AlarmLevel.FAULT
    assert alarm.status == AlarmStatus.RECOVERED
    assert not alarm.is_active
    print("✓ DeviceAlarm model")
    
    # Test active alarm
    active_alarm_data = {
        "triggerTime": 1672531200,
        "resolveTime": 0,
        "status": 0,
        "alarmCode": "BatteryError",
        "alarmFaultNum": "002",
        "alarmLevel": 1
    }
    active_alarm = DeviceAlarm.from_dict(active_alarm_data)
    assert active_alarm.is_active
    print("✓ DeviceAlarm active status")


def test_client_initialization():
    """Test client initialization"""
    print("\n--- Testing Client Initialization ---")
    
    # Basic initialization
    client = SofarCloudClient(
        app_id="test_app_id",
        app_secret="test_app_secret"
    )
    assert client.app_id == "test_app_id"
    assert client.app_secret == "test_app_secret"
    assert client.base_url == SofarCloudClient.EU_SERVER
    print("✓ Basic client initialization")
    
    # Custom base URL
    custom_url = "https://custom.server.com/api"
    client = SofarCloudClient(
        app_id="test_app_id",
        app_secret="test_app_secret",
        base_url=custom_url
    )
    assert client.base_url == custom_url
    print("✓ Custom base URL")
    
    # Context manager
    with SofarCloudClient("test_app_id", "test_app_secret") as client:
        assert client is not None
    print("✓ Context manager")
    
    client.close()
    print("✓ Client cleanup")


def test_rate_limiting():
    """Test rate limiting mechanism"""
    print("\n--- Testing Rate Limiting ---")
    
    import time
    
    client = SofarCloudClient("test_app_id", "test_app_secret")
    
    # Test that rate limiting enforces minimum interval
    start_time = time.time()
    client._wait_for_rate_limit()
    client._wait_for_rate_limit()
    client._wait_for_rate_limit()
    elapsed = time.time() - start_time
    
    # Should take at least 2 * (1/3) seconds = 0.666 seconds
    assert elapsed >= 0.6, f"Rate limiting too fast: {elapsed}s"
    print(f"✓ Rate limiting enforced (3 calls in {elapsed:.3f}s)")
    
    client.close()


def test_trace_id_generation():
    """Test trace ID generation"""
    print("\n--- Testing Trace ID Generation ---")
    
    client = SofarCloudClient("test_app_id", "test_app_secret")
    
    # Generate multiple trace IDs
    trace_ids = [client._generate_trace_id() for _ in range(10)]
    
    # Check they are unique
    assert len(set(trace_ids)) == 10
    print(f"✓ Generated 10 unique trace IDs")
    
    # Check format (should be 16 character hex strings)
    for trace_id in trace_ids:
        assert len(trace_id) == 16
        assert all(c in "0123456789abcdef" for c in trace_id)
    print("✓ Trace ID format correct")
    
    client.close()


def run_all_tests():
    """Run all tests"""
    print("=" * 80)
    print("  SOFAR CLOUD API CLIENT - VALIDATION TESTS")
    print("=" * 80)
    
    try:
        test_enums()
        test_models()
        test_client_initialization()
        test_rate_limiting()
        test_trace_id_generation()
        
        print("\n" + "=" * 80)
        print("  ✓ ALL TESTS PASSED")
        print("=" * 80 + "\n")
        return 0
        
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        return 1
    except Exception as e:
        print(f"\n✗ UNEXPECTED ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(run_all_tests())
