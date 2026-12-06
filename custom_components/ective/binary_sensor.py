"""Binary sensors for the CSI inverter (via Arduino bridge)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EctiveConfigEntry
from .coordinator import CsiBridgeCoordinator
from .entity import EctiveEntity
from .protocol import CsiFlag

PARALLEL_UPDATES = 0

DESCRIPTIONS: dict[CsiFlag, BinarySensorEntityDescription] = {
    CsiFlag.INVERTER: BinarySensorEntityDescription(
        key="inverter",
        translation_key="inverter",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    CsiFlag.BYPASS: BinarySensorEntityDescription(
        key="bypass", translation_key="bypass"
    ),
    CsiFlag.AC_IN: BinarySensorEntityDescription(
        key="ac_in", translation_key="ac_in", device_class=BinarySensorDeviceClass.POWER
    ),
    CsiFlag.AC_CHARGE: BinarySensorEntityDescription(
        key="ac_charge",
        translation_key="ac_charge",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
    ),
    CsiFlag.SOLAR_CHARGE: BinarySensorEntityDescription(
        key="solar_charge",
        translation_key="solar_charge",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
    ),
    CsiFlag.FAULT: BinarySensorEntityDescription(
        key="fault",
        translation_key="fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator = entry.runtime_data
    assert isinstance(coordinator, CsiBridgeCoordinator)
    async_add_entities(
        CsiFlagSensor(coordinator, flag, description)
        for flag, description in DESCRIPTIONS.items()
    )


class CsiFlagSensor(EctiveEntity, BinarySensorEntity):
    """A status LED of the CSI."""

    def __init__(
        self,
        coordinator: CsiBridgeCoordinator,
        flag: CsiFlag,
        description: BinarySensorEntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._flag = flag

    @property
    def is_on(self) -> bool | None:
        """Return the state of the status bit."""
        if (data := self.coordinator.data) is None:
            return None
        return data.flag(self._flag)
