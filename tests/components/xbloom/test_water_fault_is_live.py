"""Low water is a live reading, and must not outlive the link that took it.

`sensor.xbloom_studio_machine_status` sat on `no_water` for nine hours after the
brew that finished normally. The machine reports the water
level continuously in its MachineInfo heartbeat, but heartbeats only arrive
while Home Assistant is holding the Bluetooth link, which it releases when the
brew ends. So the last reading froze, and the dashboard went on asserting a
condition nobody could still see. The machine is also known to report it
spuriously, which the freeze then preserves.

So a water fault ends with the observation: when the brew ends, or when the
Connect switch releases the link. If the tank really is empty the very next
heartbeat says so again, and the next brew raises it immediately — nothing is
lost by not guessing in between.

The other faults are not continuous readings. `no_beans` is raised once, and
staying visible until the next brew starts is the point of it.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.xbloom.ble_entities import (
    WATER_STATUS,
    XBloomLastUpdatedSensor,
    XBloomMachineStatusBleSensor,
    signal_brew_lifecycle,
    signal_event,
)
from xbloom import spec
from xbloom.ble import NOTIFY_MACHINE_INFO

_CMD_BY_STATUS = {status: cmd for cmd, (status, _event) in spec.FAULTS.items()}
CMD_NO_WATER = _CMD_BY_STATUS["no_water"]
CMD_NO_BEANS = _CMD_BY_STATUS["no_beans"]
_READING_FIELDS = ("water_low", "water_read_at", "water_read_from")
_READ_AT = datetime(2026, 12, 4, 7, 25, 28, tzinfo=timezone.utc)
_LATER = datetime(2026, 12, 4, 7, 31, 20, tzinfo=timezone.utc)


async def _sensor(sensor_class=XBloomMachineStatusBleSensor):
    entry = MagicMock()
    entry.entry_id = "test_entry"
    sensor = sensor_class(entry)
    sensor.async_get_last_sensor_data = AsyncMock(return_value=None)

    bus: dict[str, callable] = {}
    sig: dict[str, callable] = {}

    hass = MagicMock()
    hass.bus.async_listen = lambda event_type, handler: (
        bus.__setitem__(event_type, handler), lambda: None
    )[1]
    sensor.hass = hass
    sensor.async_write_ha_state = MagicMock()
    sensor.async_on_remove = MagicMock()

    def _connect(_hass, signal, handler):
        sig[signal] = handler
        return lambda: None

    with patch("custom_components.xbloom.ble_entities.async_dispatcher_connect", _connect):
        await sensor.async_added_to_hass()

    return (
        sensor,
        sig[signal_event("test_entry")],
        sig.get(signal_brew_lifecycle("test_entry")),
        bus,
    )


@pytest.mark.asyncio
async def test_a_water_fault_does_not_outlive_the_brew_that_reported_it():
    sensor, on_event, on_lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    assert sensor._attr_native_value == WATER_STATUS

    on_lifecycle("ended")
    assert sensor._attr_native_value == "ok"


@pytest.mark.asyncio
async def test_a_water_fault_clears_when_the_link_is_released_by_hand():
    """Turning Connect off stops the readings just as surely as a brew ending."""
    sensor, on_event, _lifecycle, bus = await _sensor()
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    bus["xbloom_connect_stopped"](MagicMock(data={"reason": "user"}))
    assert sensor._attr_native_value == "ok"


@pytest.mark.asyncio
async def test_an_empty_tank_says_so_again_on_the_next_reading():
    """Clearing is not a claim there is water — only that we stopped looking."""
    sensor, on_event, on_lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    on_lifecycle("ended")
    on_event({"cmd": NOTIFY_MACHINE_INFO, "water_enough": 0})
    assert sensor._attr_native_value == WATER_STATUS


@pytest.mark.asyncio
@pytest.mark.parametrize("clear_cmd", [CMD_NO_WATER, NOTIFY_MACHINE_INFO])
async def test_a_fresh_water_threshold_clears_the_water_fault(clear_cmd):
    sensor, on_event, _lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    on_event({"cmd": clear_cmd, "water_enough": 1})
    assert sensor._attr_native_value == "ok"


@pytest.mark.asyncio
async def test_missing_or_invalid_water_values_leave_the_status_alone():
    sensor, on_event, _lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_WATER})
    assert sensor._attr_native_value == "ok"
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    on_event({"cmd": CMD_NO_WATER, "water_enough": 2})
    on_event({"cmd": CMD_NO_WATER})
    assert sensor._attr_native_value == WATER_STATUS


@pytest.mark.asyncio
async def test_water_frames_do_not_override_another_fault():
    sensor, on_event, _lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_BEANS})
    for cmd in (CMD_NO_WATER, NOTIFY_MACHINE_INFO):
        for water_enough in (0, 1):
            on_event({"cmd": cmd, "water_enough": water_enough})
            assert sensor._attr_native_value == "no_beans"


@pytest.mark.asyncio
async def test_threshold_notification_does_not_update_the_machine_info_timestamp():
    sensor, on_event, _lifecycle, _bus = await _sensor(XBloomLastUpdatedSensor)
    on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    on_event({"cmd": CMD_NO_WATER, "water_enough": 1})
    assert sensor._attr_native_value is None
    sensor.async_write_ha_state.assert_not_called()

    on_event({"cmd": NOTIFY_MACHINE_INFO, "water_enough": 1})
    assert sensor._attr_native_value is not None
    sensor.async_write_ha_state.assert_called_once()


def _assert_reading(sensor, *, low, read_at, cmd):
    attrs = sensor._attr_extra_state_attributes
    assert attrs["water_low"] is low
    assert datetime.fromisoformat(attrs["water_read_at"]) == read_at
    assert attrs["water_read_from"] == cmd


@pytest.mark.asyncio
@pytest.mark.parametrize("cmd", [NOTIFY_MACHINE_INFO, CMD_NO_WATER])
async def test_real_frames_observe_both_low_water_and_recovery(cmd):
    sensor, on_event, _lifecycle, _bus = await _sensor()
    with patch("custom_components.xbloom.ble_entities.dt_util.utcnow", return_value=_READ_AT) as clock:
        on_event({"cmd": cmd, "water_enough": 0})
        _assert_reading(sensor, low=True, read_at=_READ_AT, cmd=cmd)

        clock.return_value = _LATER
        on_event({"cmd": cmd, "water_enough": 1})
        _assert_reading(sensor, low=False, read_at=_LATER, cmd=cmd)


@pytest.mark.asyncio
async def test_invalid_or_unrelated_frames_cannot_create_or_replace_a_water_reading():
    sensor, on_event, _lifecycle, _bus = await _sensor()
    invalid = (
        {"cmd": CMD_NO_WATER},
        {"cmd": CMD_NO_WATER, "water_enough": 2},
        {"cmd": NOTIFY_MACHINE_INFO, "water_enough": "1"},
        {"cmd": CMD_NO_BEANS, "water_enough": 1},
    )
    for frame in invalid:
        on_event(frame)
    assert not set(_READING_FIELDS).intersection(sensor._attr_extra_state_attributes)

    with patch("custom_components.xbloom.ble_entities.dt_util.utcnow", return_value=_READ_AT):
        on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
    for frame in invalid:
        on_event(frame)
    _assert_reading(sensor, low=True, read_at=_READ_AT, cmd=CMD_NO_WATER)


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_event", [
    "xbloom_connect_stopped", "xbloom_connect_auto_stopped", "xbloom_connect_failed",
])
async def test_repeated_observation_keeps_timestamp_until_value_source_or_connection_changes(stop_event):
    sensor, on_event, _lifecycle, bus = await _sensor()
    low = {"cmd": NOTIFY_MACHINE_INFO, "water_enough": 0}
    reconnected_at = _LATER + timedelta(seconds=30)
    with patch("custom_components.xbloom.ble_entities.dt_util.utcnow", return_value=_READ_AT) as clock:
        on_event(low)
        clock.return_value = _LATER
        on_event(low)
        _assert_reading(sensor, low=True, read_at=_READ_AT, cmd=NOTIFY_MACHINE_INFO)

        sensor.async_write_ha_state.reset_mock()
        on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
        _assert_reading(sensor, low=True, read_at=_LATER, cmd=CMD_NO_WATER)
        sensor.async_write_ha_state.assert_called_once()

        clock.return_value = reconnected_at
        bus[stop_event](MagicMock())
        _assert_reading(sensor, low=True, read_at=_LATER, cmd=CMD_NO_WATER)
        on_event({"cmd": CMD_NO_WATER})
        _assert_reading(sensor, low=True, read_at=_LATER, cmd=CMD_NO_WATER)
        on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
        _assert_reading(sensor, low=True, read_at=reconnected_at, cmd=CMD_NO_WATER)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["started", "ended"])
async def test_brew_lifecycle_does_not_fabricate_a_water_recovery(phase):
    sensor, on_event, on_lifecycle, _bus = await _sensor()
    with patch("custom_components.xbloom.ble_entities.dt_util.utcnow", return_value=_READ_AT) as clock:
        on_event({"cmd": CMD_NO_WATER, "water_enough": 0})
        clock.return_value = _LATER
        on_lifecycle(phase)

    assert sensor._attr_native_value == "ok"
    _assert_reading(sensor, low=True, read_at=_READ_AT, cmd=CMD_NO_WATER)


@pytest.mark.asyncio
async def test_a_bean_fault_survives_the_brew_so_it_can_still_be_read():
    """Nothing re-reports it, and it is what tells you to fill the hopper."""
    sensor, on_event, on_lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_BEANS})
    on_lifecycle("ended")
    assert sensor._attr_native_value == "no_beans"


@pytest.mark.asyncio
async def test_a_new_brew_still_clears_everything():
    sensor, on_event, on_lifecycle, _bus = await _sensor()
    on_event({"cmd": CMD_NO_BEANS})
    on_lifecycle("started")
    assert sensor._attr_native_value == "ok"


@pytest.mark.asyncio
async def test_a_brew_ending_with_nothing_wrong_changes_nothing():
    sensor, _on_event, on_lifecycle, _bus = await _sensor()
    on_lifecycle("ended")
    assert sensor._attr_native_value == "ok"


# --- and it does not survive a restart either --------------------------------


async def _restored_as(value, attributes=None):
    """A sensor coming back from the recorder holding `value`."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    sensor = XBloomMachineStatusBleSensor(entry)
    sensor.async_get_last_sensor_data = AsyncMock(
        return_value=MagicMock(native_value=value)
    )
    sensor.async_get_last_state = AsyncMock(return_value=MagicMock(attributes=attributes or {}))
    hass = MagicMock()
    hass.bus.async_listen = lambda event_type, handler: (lambda: None)
    sensor.hass = hass
    sensor.async_write_ha_state = MagicMock()
    sensor.async_on_remove = MagicMock()
    with patch("custom_components.xbloom.ble_entities.async_dispatcher_connect",
               lambda *_a: (lambda: None)):
        await sensor.async_added_to_hass()
    return sensor


@pytest.mark.asyncio
async def test_a_restart_does_not_bring_a_water_fault_back():
    """Nothing is connected at boot, so nobody is reading the level.

    Home Assistant restored `no_water` from a brew that had finished hours
    earlier — the same stale assertion the live path had just been taught not
    to make.
    """
    sensor = await _restored_as(WATER_STATUS)
    assert sensor._attr_native_value == "ok"


@pytest.mark.asyncio
async def test_a_restored_ok_has_no_water_observation():
    sensor = await _restored_as("ok", {
        "water_low": False,
        "water_read_at": _READ_AT.isoformat(),
        "water_read_from": CMD_NO_WATER,
    })
    assert sensor._attr_native_value == "ok"
    assert not set(_READING_FIELDS).intersection(sensor._attr_extra_state_attributes)


@pytest.mark.asyncio
async def test_a_restart_keeps_a_fault_nothing_re_reports():
    """No beans is still true after a restart, and still worth saying."""
    sensor = await _restored_as("no_beans")
    assert sensor._attr_native_value == "no_beans"


@pytest.mark.asyncio
async def test_a_restored_value_outside_the_options_is_still_ignored():
    sensor = await _restored_as("something else")
    assert sensor._attr_native_value == "ok"
