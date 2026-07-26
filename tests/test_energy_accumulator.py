from __future__ import annotations

from datetime import UTC, datetime
from types import ModuleType
import sys

from custom_components.sofarcloud.energy_accumulator import (
    EnergyAccumulatorRecord,
    EnergyAccumulatorSettings,
    SofarCloudEnergyAccumulatorStore,
    make_accumulator_key,
    update_energy_accumulator,
)


def _utc(y: int, m: int, d: int, h: int = 0, minute: int = 0) -> datetime:
    return datetime(y, m, d, h, minute, tzinfo=UTC)


def test_first_valid_sample_initializes_without_default_backfill() -> None:
    record = EnergyAccumulatorRecord()
    settings = EnergyAccumulatorSettings(enable_initial_backfill=False)

    next_record, snapshot = update_energy_accumulator(
        record=record,
        source_field="inv$generationToday",
        new_daily_value="3.2",
        source_timestamp=1785020967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26),
    )

    assert next_record.total == 0.0
    assert next_record.last_daily_value == 3.2
    assert next_record.accumulator_initialized is True
    assert snapshot.accumulator_initialized is True


def test_first_valid_sample_can_backfill_when_enabled() -> None:
    record = EnergyAccumulatorRecord()
    settings = EnergyAccumulatorSettings(enable_initial_backfill=True)

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$generationToday",
        new_daily_value=2.5,
        source_timestamp=1785020967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26),
    )

    assert next_record.total == 2.5


def test_first_then_second_sample_adds_delta_for_same_key() -> None:
    settings = EnergyAccumulatorSettings(enable_initial_backfill=False)
    key = make_accumulator_key("entry-1", "SN123", "inv$sellingToday")

    first, _ = update_energy_accumulator(
        record=EnergyAccumulatorRecord(),
        source_field="inv$sellingToday",
        new_daily_value=5.0,
        source_timestamp=int(_utc(2026, 7, 26, 8).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 8),
        accumulator_key=key,
        device_sn="SN123",
    )
    assert first.total == 0.0
    assert first.last_daily_value == 5.0

    second, _ = update_energy_accumulator(
        record=first,
        source_field="inv$sellingToday",
        new_daily_value=5.5,
        source_timestamp=int(_utc(2026, 7, 26, 8, 10).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 8, 10),
        accumulator_key=key,
        device_sn="SN123",
    )
    assert second.total == 0.5
    assert second.last_daily_value == 5.5


def test_wiring_requires_storing_updated_record_between_polls() -> None:
    settings = EnergyAccumulatorSettings(enable_initial_backfill=False)
    key = make_accumulator_key("entry-1", "SN123", "inv$dischargeToday")

    samples = [5.0, 5.5]

    def run(*, persist_updated_record: bool) -> float:
        records: dict[str, EnergyAccumulatorRecord] = {}
        for idx, value in enumerate(samples):
            current = records.get(key, EnergyAccumulatorRecord())
            updated, _ = update_energy_accumulator(
                record=current,
                source_field="inv$dischargeToday",
                new_daily_value=value,
                source_timestamp=int(_utc(2026, 7, 26, 9, idx).timestamp()),
                timezone_name="Australia/Sydney",
                settings=settings,
                now=_utc(2026, 7, 26, 9, idx),
                accumulator_key=key,
                device_sn="SN123",
            )
            if persist_updated_record:
                records[key] = updated
        return records.get(key, EnergyAccumulatorRecord()).total

    assert run(persist_updated_record=True) == 0.5
    assert run(persist_updated_record=False) == 0.0


def test_same_day_increase_adds_positive_delta() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(total=10.0, last_daily_value=3.0, accumulator_initialized=True)

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$chargeToday",
        new_daily_value=4.25,
        source_timestamp=1785021967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 1),
    )

    assert next_record.total == 11.25
    assert next_record.last_daily_value == 4.25


def test_daily_reset_adds_new_daily_value_without_decreasing_total() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(
        total=50.0,
        last_daily_value=8.0,
        current_day_key="2026-07-26",
        accumulator_initialized=True,
    )

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$purchaseToday",
        new_daily_value=0.3,
        source_timestamp=int(_utc(2026, 7, 27, 0, 5).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 27, 0, 5),
    )

    assert next_record.total == 50.3
    assert next_record.last_daily_value == 0.3
    assert next_record.last_reset_detected_at is not None


def test_daily_reset_from_8_to_0_2_adds_0_2_without_decreasing() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(
        total=12.0,
        last_daily_value=8.0,
        current_day_key="2026-07-26",
        accumulator_initialized=True,
    )

    next_record, snapshot = update_energy_accumulator(
        record=record,
        source_field="inv$dischargeToday",
        new_daily_value=0.2,
        source_timestamp=int(_utc(2026, 7, 27, 0, 3).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 27, 0, 3),
    )

    assert next_record.total == 12.2
    assert snapshot.total == 12.2
    assert next_record.last_daily_value == 0.2


def test_unavailable_or_unknown_source_does_not_change_state() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(total=20.0, last_daily_value=5.0, accumulator_initialized=True)

    after_unknown, snap_unknown = update_energy_accumulator(
        record=record,
        source_field="inv$sellingToday",
        new_daily_value="unknown",
        source_timestamp=1785021967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 2),
    )

    assert after_unknown.total == 20.0
    assert after_unknown.last_daily_value == 5.0
    assert snap_unknown.source_available is False

    after_missing, snap_missing = update_energy_accumulator(
        record=after_unknown,
        source_field="inv$sellingToday",
        new_daily_value=None,
        source_timestamp=1785022967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 3),
    )

    assert after_missing.total == 20.0
    assert after_missing.last_daily_value == 5.0
    assert snap_missing.source_available is False


def test_minor_same_day_correction_is_ignored_and_total_is_stable() -> None:
    settings = EnergyAccumulatorSettings(correction_tolerance_kwh=0.05)
    record = EnergyAccumulatorRecord(total=30.0, last_daily_value=2.0, accumulator_initialized=True)

    next_record, snapshot = update_energy_accumulator(
        record=record,
        source_field="inv$dischargeToday",
        new_daily_value=1.97,
        source_timestamp=1785022967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 3),
    )

    assert next_record.total == 30.0
    assert next_record.last_correction_ignored is True
    assert snapshot.last_correction_ignored is True


def test_suspicious_large_same_day_drop_does_not_corrupt_total() -> None:
    settings = EnergyAccumulatorSettings(correction_tolerance_kwh=0.02, reset_near_zero_threshold_kwh=0.05)
    record = EnergyAccumulatorRecord(total=30.0, last_daily_value=5.0, accumulator_initialized=True)

    next_record, snapshot = update_energy_accumulator(
        record=record,
        source_field="inv$dischargeToday",
        new_daily_value=1.5,
        source_timestamp=1785023967,
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 4),
    )

    assert next_record.total == 30.0
    assert next_record.last_daily_value == 5.0
    assert snapshot.accumulator_warning == "suspicious_same_day_decrease"


def test_gap_across_midnight_handles_reset_without_double_counting() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(
        total=100.0,
        last_daily_value=12.0,
        current_day_key="2026-07-26",
        accumulator_initialized=True,
    )

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$loadTody",
        new_daily_value=1.4,
        source_timestamp=int(_utc(2026, 7, 27, 0, 10).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 27, 0, 10),
    )

    assert next_record.total == 101.4
    assert next_record.last_daily_value == 1.4


def test_reset_near_zero_can_be_detected_without_day_change() -> None:
    settings = EnergyAccumulatorSettings(correction_tolerance_kwh=0.02, reset_near_zero_threshold_kwh=0.1)
    record = EnergyAccumulatorRecord(total=8.0, last_daily_value=3.2, accumulator_initialized=True)

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$generationToday",
        new_daily_value=0.02,
        source_timestamp=int(_utc(2026, 7, 26, 10).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 26, 10),
    )

    assert next_record.total == 8.02
    assert next_record.last_daily_value == 0.02


def test_day_rollover_to_zero_is_supported_and_keeps_monotonic_total() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord(
        total=22.0,
        last_daily_value=4.8,
        current_day_key="2026-07-26",
        accumulator_initialized=True,
    )

    next_record, _ = update_energy_accumulator(
        record=record,
        source_field="inv$purchaseToday",
        new_daily_value=0.0,
        source_timestamp=int(_utc(2026, 7, 27, 0, 2).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 27, 0, 2),
    )

    assert next_record.total == 22.0
    assert next_record.last_daily_value == 0.0

    next_record, _ = update_energy_accumulator(
        record=next_record,
        source_field="inv$purchaseToday",
        new_daily_value=0.08,
        source_timestamp=int(_utc(2026, 7, 27, 0, 20).timestamp()),
        timezone_name="Australia/Sydney",
        settings=settings,
        now=_utc(2026, 7, 27, 0, 20),
    )

    assert next_record.total == 22.08
    assert next_record.last_daily_value == 0.08


def test_total_never_decreases_across_updates() -> None:
    settings = EnergyAccumulatorSettings()
    record = EnergyAccumulatorRecord()

    samples = [
        ("1.0", int(_utc(2026, 7, 26, 8).timestamp())),
        ("2.0", int(_utc(2026, 7, 26, 9).timestamp())),
        ("0.1", int(_utc(2026, 7, 27, 0).timestamp())),
        ("unknown", int(_utc(2026, 7, 27, 1).timestamp())),
        ("0.3", int(_utc(2026, 7, 27, 2).timestamp())),
    ]

    totals: list[float] = []
    for value, timestamp in samples:
        record, _ = update_energy_accumulator(
            record=record,
            source_field="inv$generationToday",
            new_daily_value=value,
            source_timestamp=timestamp,
            timezone_name="Australia/Sydney",
            settings=settings,
            now=_utc(2026, 7, 27, 2),
        )
        totals.append(record.total)

    assert totals == sorted(totals)


def test_make_accumulator_key_is_stable() -> None:
    assert (
        make_accumulator_key("entry-id", "SN123", "inv$generationToday")
        == "entry-id::SN123::inv$generationToday"
    )


def test_store_persists_records_across_reload(monkeypatch) -> None:
    class FakeStore:
        saved_payload: dict[str, object] | None = None

        def __init__(self, hass, version, key):  # noqa: ANN001, ANN204
            self._hass = hass
            self._version = version
            self._key = key

        async def async_load(self):
            return FakeStore.saved_payload

        async def async_save(self, payload):
            FakeStore.saved_payload = payload

    homeassistant_mod = ModuleType("homeassistant")
    helpers_mod = ModuleType("homeassistant.helpers")
    storage_mod = ModuleType("homeassistant.helpers.storage")
    storage_mod.Store = FakeStore

    monkeypatch.setitem(sys.modules, "homeassistant", homeassistant_mod)
    monkeypatch.setitem(sys.modules, "homeassistant.helpers", helpers_mod)
    monkeypatch.setitem(sys.modules, "homeassistant.helpers.storage", storage_mod)

    import asyncio

    async def _run() -> None:
        store = SofarCloudEnergyAccumulatorStore(hass=object())
        await store.async_load()

        key = make_accumulator_key("entry-1", "SN123", "inv$generationToday")
        store.set(
            key,
            EnergyAccumulatorRecord(
                total=42.5,
                last_daily_value=2.1,
                accumulator_initialized=True,
            ),
        )
        await store.async_save_if_dirty()

        reloaded = SofarCloudEnergyAccumulatorStore(hass=object())
        await reloaded.async_load()
        loaded = reloaded.get(key)
        assert loaded.total == 42.5
        assert loaded.last_daily_value == 2.1
        assert loaded.accumulator_initialized is True

    asyncio.run(_run())
