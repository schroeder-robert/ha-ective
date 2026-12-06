"""Sensors for Ective devices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EctiveConfigEntry
from .const import DeviceType
from .coordinator import EctiveCoordinator
from .entity import EctiveEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EctiveSensorDescription(SensorEntityDescription):
    """Sensor description with a value getter on the coordinator data."""

    value_fn: Callable[[Any], float | int | str | None]


def _voltage(key: str, attr: str, **kwargs: Any) -> EctiveSensorDescription:
    return EctiveSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        value_fn=lambda d: getattr(d, attr),
        **kwargs,
    )


def _current(key: str, attr: str) -> EctiveSensorDescription:
    return EctiveSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=1,
        value_fn=lambda d: getattr(d, attr),
    )


def _power(key: str, attr: str) -> EctiveSensorDescription:
    return EctiveSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: getattr(d, attr),
    )


SENSORS: dict[DeviceType, tuple[EctiveSensorDescription, ...]] = {
    DeviceType.DSC: (
        _voltage("battery_voltage", "battery_voltage"),
        _current("charging_current", "charging_current"),
        _power("charging_power", "charging_power"),
        _voltage("pv_voltage", "pv_voltage"),
        _power("pv_power", "pv_power"),
        EctiveSensorDescription(
            key="charged_energy",
            translation_key="charged_energy",
            device_class=SensorDeviceClass.ENERGY,
            # The device counter can reset; TOTAL_INCREASING handles that.
            state_class=SensorStateClass.TOTAL_INCREASING,
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            suggested_display_precision=3,
            value_fn=lambda d: d.charged_energy,
        ),
    ),
    DeviceType.BB: (
        _voltage("battery_voltage", "battery_voltage"),
        _voltage("starter_battery_voltage", "starter_battery_voltage"),
        _current("charging_current", "charging_current"),
        _power("charging_power", "charging_power"),
    ),
    DeviceType.CSI_BRIDGE: (
        EctiveSensorDescription(
            key="load",
            translation_key="load",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            value_fn=lambda d: d.load if d else None,
        ),
        EctiveSensorDescription(
            key="status_bits",
            translation_key="status_bits",
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=lambda d: f"{d.bits:08b}" if d else None,
        ),
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        EctiveSensor(coordinator, description)
        for description in SENSORS[coordinator.device_type]
    )


class EctiveSensor(EctiveEntity, SensorEntity):
    """A value read from the device."""

    entity_description: EctiveSensorDescription

    def __init__(
        self, coordinator: EctiveCoordinator, description: EctiveSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | int | str | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)
