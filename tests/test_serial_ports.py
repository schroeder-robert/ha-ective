"""Tests for the serial port listing."""

import os

from custom_components.ective.serial_ports import list_serial_ports, usb_port_label


def test_usb_port_label() -> None:
    assert usb_port_label("platform-xhci-hcd.1-usb-0:1.1.3:1.0-port0") == "1.1.3"
    assert usb_port_label("platform-xhci-hcd.1-usbv2-0:1.2:1.0-port0") == "1.2"
    assert (
        usb_port_label(
            "platform-fd500000.pcie-pci-0000:01:00.0-usb-0:1.1.1.4:1.0-port0"
        )
        == "1.1.1.4"
    )
    assert usb_port_label("platform-3f980000.usb-usb-0:1.4:1.0-port0") == "1.4"
    assert usb_port_label("pci-0000:00:14.0-scsi-0:0:0:0") is None


def test_list_serial_ports(tmp_path) -> None:
    dev = tmp_path / "dev"
    by_path = dev / "serial" / "by-path"
    by_id = dev / "serial" / "by-id"
    by_path.mkdir(parents=True)
    by_id.mkdir(parents=True)
    for tty in ("ttyUSB0", "ttyUSB1", "ttyACM0", "ttyAMA0"):
        (dev / tty).touch()
    os.symlink(dev / "ttyUSB1", by_path / "platform-xhci-hcd.1-usb-0:1.1.3:1.0-port0")
    os.symlink(dev / "ttyUSB0", by_path / "platform-xhci-hcd.1-usb-0:1.1.2:1.0-port0")
    os.symlink(dev / "ttyACM0", by_id / "usb-Arduino_Uno-if00")

    options = list_serial_ports(
        str(by_path),
        str(by_id),
        [(str(dev / "ttyUSB0"), "USB Serial"), (str(dev / "ttyAMA0"), "n/a")],
    )

    assert [o.label for o in options] == [
        "USB port 1.1.2 (ttyUSB0)",
        "USB port 1.1.3 (ttyUSB1)",
        "usb-Arduino_Uno-if00 (ttyACM0)",
        str(dev / "ttyAMA0"),
    ]
    assert options[0].value == str(
        by_path / "platform-xhci-hcd.1-usb-0:1.1.2:1.0-port0"
    )


def test_missing_directories(tmp_path) -> None:
    assert list_serial_ports(str(tmp_path / "x"), str(tmp_path / "y")) == []
