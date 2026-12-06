"""Protocols for Ective devices (pure Python, no I/O).

DSC solar charge controllers and BB battery-to-battery chargers
----------------------------------------------------------------
Both answer a status request on their RS232/TTL port (9600 8N1). Frames are
separated by ``0xFF``; the request is ``FF E2 02 E4`` (register 0xE2, the last
byte is the sum of the preceding bytes after the delimiter). The response is
``FF E2 <data...>``. The field offsets below are relative to the register
byte, i.e. offset 0 is ``0xE2``.

CSI inverters via Arduino bridge
--------------------------------
The CSI has no data port. A small Arduino (see ``extras/csi_bridge``) decodes
the pulse train of the CSI status LED line, switches the inverter through two
outputs and reports a 4 byte frame::

    mode (0 off, 1 UPS, 2 ECO) | status bits | load (10 bit ADC, big endian)

The bridge sends a frame after every decoded pulse train and as an answer to
a mode command (a single byte 0, 1 or 2). Frames have no delimiter, so they are
separated by the pause between them.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

DELIMITER = 0xFF
REGISTER_STATUS = 0xE2
REGISTER_OTHER = 0xE1

DSC_STATUS_LENGTH = 39
BB_STATUS_LENGTH = 38

CSI_FRAME_LENGTH = 4
CSI_ADC_MAX = 1023
# The bridge writes the 4 bytes back to back (~4 ms at 9600 baud). Frames are
# at least ~70 ms apart, so a pause longer than this starts a new frame.
CSI_FRAME_GAP = 0.03


class ProtocolError(Exception):
    """Raised when a frame cannot be decoded."""


def build_request(register: int = REGISTER_STATUS, argument: int = 0x02) -> bytes:
    """Build a request frame for a DSC/BB device."""
    body = bytes((register, argument))
    return bytes((DELIMITER,)) + body + bytes((sum(body) & 0xFF,))


STATUS_REQUEST = build_request()


class DelimiterFramer:
    """Split a byte stream at 0xFF delimiters."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def reset(self) -> None:
        """Drop buffered bytes."""
        self._buffer.clear()

    def feed(self, data: bytes) -> list[bytes]:
        """Add bytes and return all complete, non-empty segments."""
        self._buffer.extend(data)
        segments: list[bytes] = []
        while (index := self._buffer.find(DELIMITER)) >= 0:
            if index:
                segments.append(bytes(self._buffer[:index]))
            del self._buffer[: index + 1]
        return segments

    def flush(self) -> bytes:
        """Return and drop the pending (not yet delimited) segment."""
        pending = bytes(self._buffer)
        self._buffer.clear()
        return pending


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], "big")


def _i16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], "big", signed=True)


def _check(data: bytes, length: int) -> None:
    if not data or data[0] != REGISTER_STATUS:
        raise ProtocolError(f"not a status frame: {data.hex()}")
    if len(data) < length:
        raise ProtocolError(
            f"status frame too short ({len(data)} < {length}): {data.hex()}"
        )


@dataclass(frozen=True, slots=True)
class DscStatus:
    """Status of a DSC solar charge controller."""

    battery_voltage: float
    charging_current: float
    charging_power: int
    pv_voltage: float
    pv_power: int
    charged_energy: float


def decode_dsc_status(data: bytes) -> DscStatus:
    """Decode a DSC status frame (starting with the register byte)."""
    _check(data, DSC_STATUS_LENGTH)
    battery_voltage = _u16(data, 3) / 100
    charging_current = _u16(data, 1) / 10
    return DscStatus(
        battery_voltage=battery_voltage,
        charging_current=charging_current,
        charging_power=round(battery_voltage * charging_current),
        pv_voltage=_u16(data, 11) / 10,
        pv_power=_u16(data, 9),
        charged_energy=_u16(data, 25) / 1000,
    )


@dataclass(frozen=True, slots=True)
class BbStatus:
    """Status of a BB battery-to-battery charger."""

    starter_battery_voltage: float
    battery_voltage: float
    charging_current: float
    charging_power: int


def decode_bb_status(data: bytes) -> BbStatus:
    """Decode a BB status frame (starting with the register byte)."""
    _check(data, BB_STATUS_LENGTH)
    battery_voltage = _i16(data, 3) / 100
    # Current flowing into the house battery (output side of the booster).
    charging_current = _u16(data, 9) / 10
    return BbStatus(
        starter_battery_voltage=_i16(data, 33) / 10,
        battery_voltage=battery_voltage,
        charging_current=charging_current,
        charging_power=round(battery_voltage * charging_current),
    )


class CsiMode(IntEnum):
    """Operating mode of the CSI as switched by the bridge."""

    OFF = 0
    UPS = 1
    ECO = 2


class CsiFlag(IntEnum):
    """Bit positions in the status byte decoded from the CSI LED line."""

    BYPASS = 2
    INVERTER = 3
    AC_CHARGE = 4
    AC_IN = 5
    FAULT = 6
    SOLAR_CHARGE = 7


@dataclass(frozen=True, slots=True)
class CsiStatus:
    """A frame from the CSI Arduino bridge."""

    mode: CsiMode
    bits: int
    load_raw: int

    def flag(self, flag: CsiFlag) -> bool:
        """Return whether a status bit is set."""
        return bool(self.bits >> flag & 1)

    @property
    def load(self) -> float:
        """Load as percent of the ADC range."""
        return round(self.load_raw * 100 / CSI_ADC_MAX, 1)


def decode_csi_frame(data: bytes) -> CsiStatus:
    """Decode a 4 byte frame of the bridge."""
    if len(data) != CSI_FRAME_LENGTH:
        raise ProtocolError(f"invalid frame length: {data.hex()}")
    load_raw = (data[2] << 8) | data[3]
    if data[0] not in CsiMode._value2member_map_ or load_raw > CSI_ADC_MAX:
        raise ProtocolError(f"invalid frame: {data.hex()}")
    return CsiStatus(mode=CsiMode(data[0]), bits=data[1], load_raw=load_raw)


class CsiFramer:
    """Split the delimiter-less bridge stream into 4 byte frames by timing."""

    def __init__(self, gap: float = CSI_FRAME_GAP) -> None:
        self._gap = gap
        self._buffer = bytearray()
        self._last: float | None = None

    def feed(self, data: bytes, now: float) -> list[CsiStatus]:
        """Add bytes received at monotonic time ``now``."""
        if self._last is not None and now - self._last > self._gap:
            self._buffer.clear()
        self._last = now
        self._buffer.extend(data)
        frames: list[CsiStatus] = []
        while len(self._buffer) >= CSI_FRAME_LENGTH:
            try:
                frames.append(decode_csi_frame(bytes(self._buffer[:CSI_FRAME_LENGTH])))
            except ProtocolError:
                del self._buffer[:1]  # out of sync: shift by one byte
                continue
            del self._buffer[:CSI_FRAME_LENGTH]
        return frames
