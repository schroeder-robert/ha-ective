"""Tests for the Ective protocol module."""

import pytest

from custom_components.ective.protocol import (
    CSI_FRAME_GAP,
    STATUS_REQUEST,
    CsiFlag,
    CsiFramer,
    CsiMode,
    DelimiterFramer,
    ProtocolError,
    build_request,
    decode_bb_status,
    decode_csi_frame,
    decode_dsc_status,
)


def frame(length: int, fields: dict[int, int], signed: bool = False) -> bytes:
    """Build a status frame (register byte first) with 16 bit fields."""
    data = bytearray(length)
    data[0] = 0xE2
    for offset, value in fields.items():
        data[offset : offset + 2] = value.to_bytes(2, "big", signed=signed)
    return bytes(data)


def test_status_request_matches_js() -> None:
    # sendSerial([255, 226, 2, 228]) in Ective_DSC.js / Ective_BB.js
    assert bytes([255, 226, 2, 228]) == STATUS_REQUEST
    assert build_request(0xE1, 0x02) == bytes([255, 0xE1, 2, 0xE3])


def test_delimiter_framer() -> None:
    framer = DelimiterFramer()
    assert framer.feed(b"\xff\xe2\x01") == []
    assert framer.feed(b"\x02\xff\xff\xe1\x05") == [b"\xe2\x01\x02"]
    assert framer.flush() == b"\xe1\x05"
    assert framer.flush() == b""


def test_decode_dsc() -> None:
    data = frame(39, {1: 52, 3: 1352, 9: 74, 11: 187, 25: 1234})
    status = decode_dsc_status(data)
    assert status.charging_current == 5.2
    assert status.battery_voltage == 13.52
    assert status.charging_power == round(13.52 * 5.2)
    assert status.pv_power == 74
    assert status.pv_voltage == 18.7
    assert status.charged_energy == 1.234


def test_decode_bb() -> None:
    data = frame(38, {3: 1310, 9: 215, 33: 138})
    status = decode_bb_status(data)
    assert status.battery_voltage == 13.1
    assert status.starter_battery_voltage == 13.8
    assert status.charging_current == 21.5
    assert status.charging_power == round(13.1 * 21.5)


@pytest.mark.parametrize(
    ("decoder", "data"),
    [
        (decode_dsc_status, frame(38, {})),
        (decode_dsc_status, b"\xe1" + bytes(40)),
        (decode_bb_status, b""),
    ],
)
def test_decode_invalid(decoder, data) -> None:
    with pytest.raises(ProtocolError):
        decoder(data)


def test_decode_csi() -> None:
    status = decode_csi_frame(bytes([1, 0b10101000, 0x02, 0x00]))
    assert status.mode is CsiMode.UPS
    assert status.load_raw == 512
    assert status.load == 50.0
    assert status.flag(CsiFlag.INVERTER)
    assert status.flag(CsiFlag.AC_IN)
    assert status.flag(CsiFlag.SOLAR_CHARGE)
    assert not status.flag(CsiFlag.BYPASS)
    assert not status.flag(CsiFlag.FAULT)


@pytest.mark.parametrize("data", [bytes([3, 0, 0, 0]), bytes([0, 0, 4, 0]), b"\x00"])
def test_decode_csi_invalid(data) -> None:
    with pytest.raises(ProtocolError):
        decode_csi_frame(data)


def test_csi_framer_splits_by_gap() -> None:
    framer = CsiFramer()
    t = 100.0
    # Two frames in one chunk.
    frames = framer.feed(bytes([2, 8, 0, 10, 0, 0, 0, 0]), t)
    assert [f.mode for f in frames] == [CsiMode.ECO, CsiMode.OFF]
    # A partial frame followed by a long pause is discarded.
    assert framer.feed(bytes([1, 8]), t + 1) == []
    frames = framer.feed(bytes([1, 16, 0, 20]), t + 1 + 2 * CSI_FRAME_GAP)
    assert len(frames) == 1
    assert frames[0].flag(CsiFlag.AC_CHARGE)
    # Bytes split across chunks without pause are joined.
    assert framer.feed(bytes([0, 4]), t + 2) == []
    frames = framer.feed(bytes([0, 0]), t + 2 + CSI_FRAME_GAP / 3)
    assert frames[0].flag(CsiFlag.BYPASS)


def test_csi_framer_resyncs() -> None:
    framer = CsiFramer()
    frames = framer.feed(bytes([7, 1, 8, 0, 5]), 0.0)
    assert len(frames) == 1
    assert frames[0].mode is CsiMode.UPS
    assert frames[0].load_raw == 5
