"""The Ective integration (DSC, BB and CSI via Arduino bridge)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .client import CsiBridgeClient, EctiveChargerClient, EctiveError
from .const import CONF_DEVICE_TYPE, DOMAIN, DeviceType
from .coordinator import (
    CsiBridgeCoordinator,
    EctiveChargerCoordinator,
    EctiveCoordinator,
)
from .protocol import (
    BB_STATUS_LENGTH,
    DSC_STATUS_LENGTH,
    decode_bb_status,
    decode_dsc_status,
)

PLATFORMS_BY_TYPE: dict[DeviceType, list[Platform]] = {
    DeviceType.DSC: [Platform.SENSOR],
    DeviceType.BB: [Platform.SENSOR],
    DeviceType.CSI_BRIDGE: [Platform.BINARY_SENSOR, Platform.SELECT, Platform.SENSOR],
}

type EctiveConfigEntry = ConfigEntry[EctiveCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: EctiveConfigEntry) -> bool:
    """Set up an Ective device from a config entry."""
    device_type = DeviceType(entry.data[CONF_DEVICE_TYPE])
    port = entry.data[CONF_PORT]
    coordinator: EctiveCoordinator

    if device_type == DeviceType.CSI_BRIDGE:
        client = CsiBridgeClient(port)
        try:
            await client.connect()
        except EctiveError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="cannot_open",
                translation_placeholders={"port": port},
            ) from err
        coordinator = CsiBridgeCoordinator(hass, entry, client)
        coordinator.async_start()
        entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    else:
        if device_type == DeviceType.DSC:
            min_length, decoder = DSC_STATUS_LENGTH, decode_dsc_status
        else:
            min_length, decoder = BB_STATUS_LENGTH, decode_bb_status
        charger = EctiveChargerClient(port, min_length=min_length)
        coordinator = EctiveChargerCoordinator(
            hass, entry, device_type, charger, decoder
        )
        try:
            await coordinator.async_config_entry_first_refresh()
        except Exception:
            await charger.close()
            raise

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(
        entry, PLATFORMS_BY_TYPE[device_type]
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EctiveConfigEntry) -> bool:
    """Unload a config entry."""
    device_type = DeviceType(entry.data[CONF_DEVICE_TYPE])
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS_BY_TYPE[device_type]
    )
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: EctiveConfigEntry) -> None:
    """Reload when the options change."""
    await hass.config_entries.async_reload(entry.entry_id)
