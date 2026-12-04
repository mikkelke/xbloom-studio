"""The water the machine reports pouring is a sensor of its own.

The machine streams how much water it has dispensed (notification 40523)
alongside the scale weight, as a float holding millilitres multiplied by 1000.
The sensor publishes plain millilitres.
"""
import struct
from unittest.mock import MagicMock, patch

import pytest

from custom_components.xbloom import sensor as sensor_platform
from custom_components.xbloom.ble_entities import (
    XBloomWaterDispensedBleSensor,
    signal_event,
)
from homeassistant.const import UnitOfVolume
from xbloom.ble import decode_notification

from .test_ble_decode import _notification_frame

CMD_WATER_VOLUME = 40523


async def _sensor():
    entry = MagicMock()
    entry.entry_id = "test_entry"
    sensor = XBloomWaterDispensedBleSensor(entry)

    sig: dict[str, callable] = {}

    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    sensor.async_on_remove = MagicMock()

    def _connect(_hass, signal, handler):
        sig[signal] = handler
        return lambda: None

    with patch("custom_components.xbloom.ble_entities.async_dispatcher_connect", _connect):
        await sensor.async_added_to_hass()

    return sensor, sig[signal_event("test_entry")]


@pytest.mark.asyncio
async def test_the_reading_is_published_in_millilitres():
    sensor, on_event = await _sensor()
    on_event(decode_notification(_notification_frame(CMD_WATER_VOLUME, struct.pack("<f", 54300.0))))
    assert sensor._attr_native_value == 54.3
    sensor.async_write_ha_state.assert_called_once()


@pytest.mark.asyncio
async def test_a_finished_recipe_ends_on_its_total():
    sensor, on_event = await _sensor()
    for ml in (0.0, 45.0, 125.0, 190.0, 255.0):
        on_event({"cmd": CMD_WATER_VOLUME, "water_ml": ml})
    assert sensor._attr_native_value == 255.0
    assert sensor.async_write_ha_state.call_count == 5


@pytest.mark.asyncio
async def test_the_value_is_rounded_to_a_tenth():
    sensor, on_event = await _sensor()
    on_event(decode_notification(_notification_frame(CMD_WATER_VOLUME, struct.pack("<f", 54349.9))))
    assert sensor._attr_native_value == 54.3


@pytest.mark.asyncio
async def test_it_starts_unknown():
    sensor, _on_event = await _sensor()
    assert sensor._attr_native_value is None
    sensor.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_other_notifications_leave_it_alone():
    sensor, on_event = await _sensor()
    on_event({"cmd": 20501, "weight_g": 12.5})
    on_event({"cmd": CMD_WATER_VOLUME})
    on_event({"water_ml": 54.3})
    assert sensor._attr_native_value is None
    sensor.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_it_stops_listening_when_removed():
    sensor, _on_event = await _sensor()
    sensor.async_on_remove.assert_called_once()


def test_it_is_a_plain_reading_in_millilitres():
    sensor = XBloomWaterDispensedBleSensor(MagicMock())
    assert sensor._attr_native_unit_of_measurement is UnitOfVolume.MILLILITERS
    assert getattr(sensor, "_attr_state_class", None) is None
    assert sensor._attr_unique_id == "xbloom_water_dispensed"
    assert sensor._attr_translation_key == "water_dispensed"


@pytest.mark.asyncio
async def test_the_sensor_platform_registers_it():
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.data = {}
    add = MagicMock()
    await sensor_platform.async_setup_entry(MagicMock(), entry, add)
    added = [e for call in add.call_args_list for e in call.args[0]]
    assert any(isinstance(e, XBloomWaterDispensedBleSensor) for e in added)
