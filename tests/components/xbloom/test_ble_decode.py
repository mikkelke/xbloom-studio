"""Tests for decode_notification — MachineInfo (40521) status decode.

Verifies the byte offsets of the periodic status heartbeat against the Android
MachineInfoBleModel parse and the captured traffic it was read from:
byte 33 = waterEnough, byte 34 = systemStatus, byte 37 = grinder, byte 39 = voltage.
The conftest injects homeassistant stubs so the library import path resolves.
"""
import struct

from xbloom.ble import (  # noqa: E402
    NOTIFY_LACK_OF_WATER,
    NOTIFY_MACHINE_INFO,
    decode_notification,
)


def _notification_frame(command: int, payload: bytes) -> bytes:
    """Build a synthetic 5802 notification frame."""
    header = (
        bytes([0x58, 0x02, 0x07])
        + struct.pack("<H", command)
        + struct.pack("<I", 0)                    # length (unused by parser)
        + bytes([0x00])                           # status byte
    )
    return header + payload + bytes([0x00, 0x00])  # + CRC placeholder


def _machine_info_frame(
    water_enough: int, system_status: int, grinder_raw: int = 95, voltage: int = 120, temperature_unit: int = 1,
) -> bytes:
    payload = bytearray(42)
    payload[33] = water_enough
    payload[34] = system_status
    payload[37] = grinder_raw
    payload[39] = voltage
    payload[40] = temperature_unit
    return _notification_frame(NOTIFY_MACHINE_INFO, bytes(payload))


def test_machine_info_water_low() -> None:
    d = decode_notification(_machine_info_frame(water_enough=0, system_status=4))
    assert d["cmd"] == NOTIFY_MACHINE_INFO
    assert d["water_enough"] == 0
    assert d["system_status"] == 4
    assert d["grind_size_current"] == 95 - 30
    assert d["voltage"] == 120


def test_machine_info_water_ok() -> None:
    d = decode_notification(_machine_info_frame(water_enough=1, system_status=0))
    assert d["water_enough"] == 1
    assert d["system_status"] == 0


def test_machine_info_grinder_floor() -> None:
    """grinder = max(raw - 30, 1) — never below 1."""
    d = decode_notification(_machine_info_frame(1, 0, grinder_raw=10))
    assert d["grind_size_current"] == 1


def test_machine_info_temperature_matches_select_values() -> None:
    assert decode_notification(_machine_info_frame(1, 0))["temp_unit"] == "c"
    assert decode_notification(_machine_info_frame(1, 0, temperature_unit=0))["temp_unit"] == "f"


def test_lack_of_water_payload_counts_both_directions() -> None:
    for water_enough in (0, 1):
        frame = _notification_frame(NOTIFY_LACK_OF_WATER, struct.pack("<I", water_enough))
        assert decode_notification(frame) == {
            "cmd": NOTIFY_LACK_OF_WATER, "water_enough": water_enough,
        }
