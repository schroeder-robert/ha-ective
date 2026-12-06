"""Diagnostics: raw frames help to decode unknown fields."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from . import EctiveConfigEntry
from .coordinator import EctiveChargerCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EctiveConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data
    result: dict[str, Any] = {
        "entry": dict(entry.data),
        "last_update_success": coordinator.last_update_success,
        "decoded": asdict(data) if data is not None else None,
    }
    if isinstance(coordinator, EctiveChargerCoordinator) and coordinator.last_frame:
        frame = coordinator.last_frame
        result["last_frame"] = frame.hex(" ")
        # 16 bit words at odd offsets, like the field layout of the protocol.
        result["words"] = {
            offset: int.from_bytes(frame[offset : offset + 2], "big")
            for offset in range(1, len(frame) - 1, 2)
        }
    return result
