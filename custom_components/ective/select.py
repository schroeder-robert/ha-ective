"""Mode select for the CSI inverter (via Arduino bridge)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity

from . import EctiveConfigEntry
from .coordinator import CsiBridgeCoordinator
from .entity import EctiveEntity
from .protocol import CsiMode

PARALLEL_UPDATES = 1

MODE_KEYS = {CsiMode.OFF: "off", CsiMode.UPS: "ups", CsiMode.ECO: "eco"}
MODE_BY_KEY = {key: mode for mode, key in MODE_KEYS.items()}


@dataclass
class CsiModeStoredData(ExtraStoredData):
    """Mode chosen in Home Assistant, kept across restarts."""

    desired_mode: str | None

    def as_dict(self) -> dict[str, Any]:
        """Return a dict representation."""
        return {"desired_mode": self.desired_mode}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EctiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the mode select."""
    coordinator = entry.runtime_data
    assert isinstance(coordinator, CsiBridgeCoordinator)
    async_add_entities([CsiModeSelect(coordinator)])


class CsiModeSelect(EctiveEntity, SelectEntity, RestoreEntity):
    """Off / UPS / ECO."""

    _attr_translation_key = "mode"
    _attr_options = list(MODE_BY_KEY)

    coordinator: CsiBridgeCoordinator

    def __init__(self, coordinator: CsiBridgeCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, "mode")

    @property
    def current_option(self) -> str | None:
        """Return the mode reported by the bridge."""
        if (data := self.coordinator.data) is None:
            return None
        return MODE_KEYS[data.mode]

    async def async_added_to_hass(self) -> None:
        """Restore the chosen mode so it can be re-sent after a bridge reset."""
        await super().async_added_to_hass()
        key: str | None = None
        if (extra := await self.async_get_last_extra_data()) is not None:
            key = extra.as_dict().get("desired_mode")
        elif (state := await self.async_get_last_state()) is not None:
            key = state.state
        if key in MODE_BY_KEY:
            self.coordinator.async_restore_desired_mode(MODE_BY_KEY[key])

    @property
    def extra_restore_state_data(self) -> CsiModeStoredData:
        """Store the desired (not the reported) mode."""
        mode = self.coordinator.desired_mode
        return CsiModeStoredData(MODE_KEYS[mode] if mode is not None else None)

    async def async_select_option(self, option: str) -> None:
        """Switch the inverter."""
        await self.coordinator.async_set_mode(MODE_BY_KEY[option])
        self.async_write_ha_state()
