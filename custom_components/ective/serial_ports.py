"""List serial ports for the config flow (no Home Assistant dependency).

USB serial adapters often have no unique serial number. Then the
``/dev/serial/by-id`` links are ambiguous (two identical adapters share one
link) and ``/dev/ttyUSB*`` numbers change with the enumeration order. The
``/dev/serial/by-path`` links depend only on the physical USB port, so they are
listed first.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re

SERIAL_BY_PATH = "/dev/serial/by-path"
SERIAL_BY_ID = "/dev/serial/by-id"

# e.g. platform-xhci-hcd.1-usb-0:1.1.3:1.0-port0 -> "1.1.3"
_USB_PORT = re.compile(r"-usb(?:v\d)?-\d+:([\d.]+):\d+\.\d+")


@dataclass(frozen=True, slots=True)
class SerialPortOption:
    """A selectable serial port."""

    value: str
    label: str


def usb_port_label(name: str) -> str | None:
    """Return the USB port chain ("1.1.3") of a by-path link name."""
    match = _USB_PORT.search(name)
    return match.group(1) if match else None


def _links(directory: str) -> list[tuple[str, str]]:
    if not os.path.isdir(directory):
        return []
    return [
        (os.path.join(directory, name), name) for name in sorted(os.listdir(directory))
    ]


def list_serial_ports(
    by_path: str = SERIAL_BY_PATH,
    by_id: str = SERIAL_BY_ID,
    extra_devices: list[tuple[str, str | None]] | None = None,
) -> list[SerialPortOption]:
    """List by-path links, then by-id links, then remaining raw devices.

    ``extra_devices`` are (device, description) tuples, e.g. from
    ``serial.tools.list_ports.comports()``. Raw devices that are already
    reachable through a link are left out.
    """
    options: list[SerialPortOption] = []
    linked: set[str] = set()

    for path, name in _links(by_path):
        port = usb_port_label(name)
        target = os.path.basename(os.path.realpath(path))
        label = f"USB port {port} ({target})" if port else f"{name} ({target})"
        options.append(SerialPortOption(path, label))
        linked.add(os.path.realpath(path))

    for path, name in _links(by_id):
        target = os.path.basename(os.path.realpath(path))
        options.append(SerialPortOption(path, f"{name} ({target})"))
        linked.add(os.path.realpath(path))

    for device, description in extra_devices or []:
        if os.path.realpath(device) in linked:
            continue
        label = device
        if description and description != "n/a":
            label = f"{device} - {description}"
        options.append(SerialPortOption(device, label))
    return options


def list_serial_ports_with_pyserial() -> list[SerialPortOption]:
    """Like ``list_serial_ports`` including devices found by pyserial."""
    extra: list[tuple[str, str | None]] = []
    try:
        from serial.tools.list_ports import comports  # noqa: PLC0415
    except ImportError:
        pass
    else:
        extra = [(port.device, port.description) for port in comports()]
    return list_serial_ports(extra_devices=extra)
