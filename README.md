# Ective for Home Assistant

Local integration for **Ective** devices common in campers and off-grid
setups. Each device is connected through its own serial adapter and added as a
separate config entry.

| Device | Connection | Entities |
|---|---|---|
| **DSC** solar charge controller | RS232/TTL data port | battery voltage, charging current/power, PV voltage/power, charged energy |
| **BB** battery-to-battery charger | RS232/TTL data port | battery and starter battery voltage, charging current/power |
| **CSI** pure sine inverter | Arduino bridge (see below) | mode (off / UPS / ECO), load, status LEDs (inverter, bypass, AC in, AC charging, solar charging, fault) |

> Status: early release, tested in one camper. Some fields of the DSC/BB
> status frame are still unknown. The diagnostics download contains the raw
> frame, contributions to decode more fields are welcome.

## Installation

### Marketplace

1. Settings → Marketplace → Add from link → `https://github.com/schroeder-robert/ha-ective` → Add.
2. Install **Ective** and restart Home Assistant.

### Manual

Copy `custom_components/ective` into `config/custom_components` and restart.

### Home Assistant Container

Use the `/dev/serial/by-path/...` links: they depend only on the physical USB
port and stay stable even if your adapters have no unique serial number
(then `/dev/serial/by-id` is ambiguous and `/dev/ttyUSB*` numbers change).

The by-path names contain colons, which Docker's `devices:` syntax cannot
parse. Two options:

**A) Bind-mount `/dev` (also survives re-plugging an adapter)**

```yaml
services:
  homeassistant:
    volumes:
      - /dev:/dev
    device_cgroup_rules:
      - "c 188:* rmw"  # ttyUSB* (FTDI, CH340, PL2303, CP210x)
      - "c 166:* rmw"  # ttyACM* (Arduino, CDC devices)
```

**B) Short names via a udev rule on the host, matched by USB port**

```
# /etc/udev/rules.d/99-serial-ports.rules
SUBSYSTEM=="tty", ENV{ID_PATH}=="platform-xhci-hcd.1-usb-0:1.1.2:1.0", SYMLINK+="ttySOLAR"
```

```yaml
services:
  homeassistant:
    devices:
      - /dev/ttySOLAR
```

`ENV{ID_PATH}` is the by-path name without the `-portN` suffix
(`udevadm info /dev/ttyUSB0 | grep ID_PATH=`). Docker resolves `devices:` only
when the container starts, so restart it after re-plugging the adapter.

## Setup

*Settings → Devices & services → Add integration → Ective*, select the device
type and the serial port (by-path entries are listed first and labelled with their USB port, e.g. *USB port 1.1.3*). DSC and BB are verified by requesting a status frame.

## CSI via Arduino bridge

The CSI inverter has no data interface. `extras/csi_bridge/csi_bridge.ino` is
a sketch for an Arduino that decodes the status LED line, switches the
inverter and measures the load. Connect it via USB and add it as
*CSI inverter via Arduino bridge*.

Most Arduino boards reset when the serial port is opened (DTR), which switches
the inverter off. The integration therefore remembers the mode chosen in Home
Assistant (also across restarts) and sends it again ~2.5 s after every
(re)connect and whenever the bridge reports a different mode. This can be
turned off in the options of the entry. Alternatively disable the auto reset
of the board (e.g. a 10 µF capacitor between RESET and GND).

The *Load* sensor is the ADC reading of the load pin as percent of its range.

## Development

```bash
pip install pytest pytest-asyncio
pytest
```
