"""Config flow for the Ective integration."""

from __future__ import annotations

import logging
import os
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .client import EctiveChargerClient, EctiveError
from .const import (
    CONF_DEVICE_TYPE,
    CONF_RESTORE_MODE,
    DEFAULT_NAMES,
    DOMAIN,
    DeviceType,
)
from .protocol import BB_STATUS_LENGTH, DSC_STATUS_LENGTH
from .serial_ports import list_serial_ports_with_pyserial

_LOGGER = logging.getLogger(__name__)

MIN_LENGTH = {DeviceType.DSC: DSC_STATUS_LENGTH, DeviceType.BB: BB_STATUS_LENGTH}


class EctiveConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Ective."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select device type and serial port."""
        errors: dict[str, str] = {}
        if user_input is not None:
            device_type = DeviceType(user_input[CONF_DEVICE_TYPE])
            port = user_input[CONF_PORT]
            self._async_abort_entries_match({CONF_PORT: port})
            errors = await self._async_test(device_type, port)
            if not errors:
                return self.async_create_entry(
                    title=user_input.get(CONF_NAME) or DEFAULT_NAMES[device_type],
                    data={CONF_DEVICE_TYPE: device_type, CONF_PORT: port},
                )

        ports = [
            SelectOptionDict(value=p.value, label=p.label)
            for p in await self.hass.async_add_executor_job(
                list_serial_ports_with_pyserial
            )
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_TYPE): SelectSelector(
                    SelectSelectorConfig(
                        options=[t.value for t in DeviceType],
                        translation_key=CONF_DEVICE_TYPE,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_PORT): SelectSelector(
                    SelectSelectorConfig(
                        options=ports,
                        custom_value=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_NAME): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        """Only the CSI bridge has options."""
        return config_entry.data[CONF_DEVICE_TYPE] == DeviceType.CSI_BRIDGE

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return CsiOptionsFlow()

    async def _async_test(self, device_type: DeviceType, port: str) -> dict[str, str]:
        if device_type == DeviceType.CSI_BRIDGE:
            # Opening the port resets most Arduinos (and with it switches the
            # inverter off), so only check that the device exists.
            if await self.hass.async_add_executor_job(os.path.exists, port):
                return {}
            return {"base": "not_found"}

        client = EctiveChargerClient(port, min_length=MIN_LENGTH[device_type])
        try:
            await client.get_status_frame()
        except EctiveError as err:
            _LOGGER.debug("Connection test on %s failed: %s", port, err)
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error while testing %s", port)
            return {"base": "unknown"}
        finally:
            await client.close()
        return {}


class CsiOptionsFlow(OptionsFlow):
    """Options of the CSI bridge."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_RESTORE_MODE,
                        default=self.config_entry.options.get(CONF_RESTORE_MODE, True),
                    ): bool,
                }
            ),
        )
