"""Constants for the Ective integration."""

from datetime import timedelta
from enum import StrEnum
from typing import Final

DOMAIN: Final = "ective"
MANUFACTURER: Final = "Ective"

CONF_DEVICE_TYPE: Final = "device_type"
CONF_RESTORE_MODE: Final = "restore_mode"

UPDATE_INTERVAL: Final = timedelta(seconds=3)

# Arduino bootloader runs ~1-2 s after the reset caused by opening the port;
# bytes sent earlier are lost.
BRIDGE_BOOT_DELAY: Final = 2.5
# Minimum seconds between two automatic restore attempts.
RESTORE_COOLDOWN: Final = 10.0


class DeviceType(StrEnum):
    """Supported device families."""

    DSC = "dsc"
    BB = "bb"
    CSI_BRIDGE = "csi_bridge"


MODELS: Final = {
    DeviceType.DSC: "DSC solar charge controller",
    DeviceType.BB: "BB battery-to-battery charger",
    DeviceType.CSI_BRIDGE: "CSI inverter (Arduino bridge)",
}

DEFAULT_NAMES: Final = {
    DeviceType.DSC: "Ective DSC",
    DeviceType.BB: "Ective BB",
    DeviceType.CSI_BRIDGE: "Ective CSI",
}
