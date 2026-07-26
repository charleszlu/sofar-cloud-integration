from custom_components.sofarcloud.const import SCAN_INTERVAL_MIN_SECONDS


def test_scan_interval_min_seconds_is_20() -> None:
    assert SCAN_INTERVAL_MIN_SECONDS == 20
