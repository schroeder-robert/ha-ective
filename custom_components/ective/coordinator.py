"""Coordinators for Ective devices."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import logging
import time
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import CsiBridgeClient, EctiveChargerClient, EctiveError
from .const import (
    BRIDGE_BOOT_DELAY,
    CONF_RESTORE_MODE,
    DOMAIN,
    RESTORE_COOLDOWN,
    UPDATE_INTERVAL,
    DeviceType,
)
from .protocol import (
    BbStatus,
    CsiMode,
    CsiStatus,
    DscStatus,
    ProtocolError,
)

if TYPE_CHECKING:
    from . import EctiveConfigEntry

_LOGGER = logging.getLogger(__name__)


class EctiveChargerCoordinator(DataUpdateCoordinator[DscStatus | BbStatus]):
    """Polls a DSC or BB device."""

    config_entry: EctiveConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EctiveConfigEntry,
        device_type: DeviceType,
        client: EctiveChargerClient,
        decoder: Callable[[bytes], DscStatus | BbStatus],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{device_type}",
            update_interval=UPDATE_INTERVAL,
        )
        self.device_type = device_type
        self.client = client
        self._decoder = decoder
        self.last_frame: bytes | None = None

    async def _async_update_data(self) -> DscStatus | BbStatus:
        try:
            frame = await self.client.get_status_frame()
        except EctiveError as err:
            raise UpdateFailed(str(err)) from err
        self.last_frame = frame
        try:
            return self._decoder(frame)
        except ProtocolError as err:
            raise UpdateFailed(str(err)) from err

    async def async_shutdown(self) -> None:
        """Close the port."""
        await super().async_shutdown()
        await self.client.close()


class CsiBridgeCoordinator(DataUpdateCoordinator[CsiStatus | None]):
    """Receives pushed frames from the CSI Arduino bridge."""

    config_entry: EctiveConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: EctiveConfigEntry, client: CsiBridgeClient
    ) -> None:
        """Initialize the coordinator (no polling)."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_csi_bridge")
        self.device_type = DeviceType.CSI_BRIDGE
        self.client = client
        self.data = None
        self._task: asyncio.Task | None = None
        # Mode last chosen in Home Assistant; restored after a bridge reset.
        self.desired_mode: CsiMode | None = None
        self.restore_mode: bool = entry.options.get(CONF_RESTORE_MODE, True)
        self._last_restore = -RESTORE_COOLDOWN
        self._mismatch_logged = False

    @callback
    def async_start(self) -> None:
        """Start the background reader."""
        self._task = self.config_entry.async_create_background_task(
            self.hass,
            self.client.run(self._on_status, self._on_error, self._async_on_connect),
            f"{DOMAIN} CSI bridge reader",
        )

    @callback
    def async_restore_desired_mode(self, mode: CsiMode) -> None:
        """Set the desired mode from the restored entity state."""
        if self.desired_mode is None:
            self.desired_mode = mode

    @callback
    def _on_status(self, status: CsiStatus) -> None:
        if status != self.data or not self.last_update_success:
            self.async_set_updated_data(status)
        if self._needs_restore(status.mode):
            # Mode differs from the chosen one: the bridge was reset.
            if not self._mismatch_logged:
                _LOGGER.info(
                    "CSI bridge reports %s instead of %s, restoring",
                    status.mode.name,
                    self.desired_mode.name if self.desired_mode else None,
                )
                self._mismatch_logged = True
            self.config_entry.async_create_background_task(
                self.hass, self._async_restore(), f"{DOMAIN} CSI restore mode"
            )
        elif status.mode == self.desired_mode:
            self._mismatch_logged = False

    def _needs_restore(self, reported: CsiMode) -> bool:
        return (
            self.restore_mode
            and self.desired_mode is not None
            and reported != self.desired_mode
            and time.monotonic() - self._last_restore >= RESTORE_COOLDOWN
        )

    async def _async_on_connect(self) -> None:
        """Opening the port resets most Arduinos: send the mode once booted."""
        if not self.restore_mode:
            return
        await asyncio.sleep(BRIDGE_BOOT_DELAY)
        if self.desired_mode is not None:
            await self._async_restore()

    async def _async_restore(self) -> None:
        if (mode := self.desired_mode) is None:
            return
        self._last_restore = time.monotonic()
        try:
            await self.client.set_mode(mode)
        except EctiveError as err:
            _LOGGER.debug("Restoring CSI mode failed: %s", err)
        else:
            _LOGGER.debug("Restored CSI mode %s", mode.name)

    @callback
    def _on_error(self, err: Exception) -> None:
        self.async_set_update_error(err)

    async def async_set_mode(self, mode: CsiMode) -> None:
        """Switch the inverter; the bridge answers with a fresh frame."""
        self.desired_mode = mode
        self._last_restore = time.monotonic()
        try:
            await self.client.set_mode(mode)
        except EctiveError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={"error": str(err)},
            ) from err

    async def async_shutdown(self) -> None:
        """Stop the reader and close the port."""
        await super().async_shutdown()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self.client.close()


type EctiveCoordinator = EctiveChargerCoordinator | CsiBridgeCoordinator
