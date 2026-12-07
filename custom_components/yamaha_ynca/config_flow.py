"""Config flow for Yamaha (YNCA) integration."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import SerialPortSelector
import probatio

import ynca

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_SERIAL_URL,
    DATA_MODELNAME,
    DATA_ZONES,
    DOMAIN,
    LOGGER,
)
from .options_flow import OptionsFlowHandler

STEP_ID_SERIAL = "serial"
STEP_ID_NETWORK = "network"
STEP_ID_ADVANCED = "advanced"
SERIALX_URL_HANDLERS_LINK = "https://puddly.github.io/serialx"

SERIAL_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SERIAL_URL): SerialPortSelector(),
    }
)

NETWORK_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Required(CONF_PORT, default=50000): int,
    }
)

ADVANCED_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SERIAL_URL): str,
    }
)


async def validate_input(
    hass: HomeAssistant, serial_url: str
) -> ynca.YncaConnectionCheckResult:
    """Validate if the user input allows us to connect."""

    def validate_connection(url: str) -> ynca.YncaConnectionCheckResult:
        return ynca.YncaApi(url).connection_check()

    return await hass.async_add_executor_job(validate_connection, serial_url)


class YamahaYncaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yamaha (YNCA)."""

    # When updating also update the one used in `create_mock_config_entry` for tests
    VERSION = 7
    MINOR_VERSION = 8

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowHandler:
        return OptionsFlowHandler(config_entry)

    async def async_step_user(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        return self.async_show_menu(
            step_id="user",
            menu_options=[STEP_ID_SERIAL, STEP_ID_NETWORK, STEP_ID_ADVANCED],
        )

    async def async_try_connect(
        self,
        step_id: str,
        data_schema: probatio.Schema,
        serial_url: str,
    ) -> ConfigFlowResult:
        self._async_abort_entries_match({CONF_SERIAL_URL: serial_url})

        errors = {}
        try:
            check_result = await validate_input(self.hass, serial_url)
        except ynca.YncaConnectionError as e:
            LOGGER.exception("Connection error during connection check: %s", e)
            errors["base"] = "connection_error"
        except ynca.YncaConnectionFailed as e:
            LOGGER.exception("Connection failed during connection check: %s", e)
            errors["base"] = f"connection_failed_{step_id}"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unhandled exception during connection.")
            errors["base"] = "unknown"
        else:
            data = {
                CONF_SERIAL_URL: serial_url,
                DATA_MODELNAME: check_result.modelname,
                DATA_ZONES: check_result.zones,
            }

            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates=data,
                    reload_even_if_entry_is_unchanged=False,
                )

            return self.async_create_entry(title=check_result.modelname, data=data)

        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            errors=errors,
            description_placeholders=(
                {"serialx_url_handlers_link": SERIALX_URL_HANDLERS_LINK}
                if step_id == STEP_ID_ADVANCED
                else None
            ),
        )

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            suggested_values: dict[str, Any] = {}
            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                serial_url = reconfigure_entry.data.get(CONF_SERIAL_URL)
                if serial_url and not serial_url.startswith("socket://"):
                    suggested_values[CONF_SERIAL_URL] = serial_url

            return self.async_show_form(
                step_id=STEP_ID_SERIAL,
                data_schema=self.add_suggested_values_to_schema(
                    SERIAL_SCHEMA, suggested_values
                ),
            )

        return await self.async_try_connect(
            STEP_ID_SERIAL,
            self.add_suggested_values_to_schema(SERIAL_SCHEMA, user_input),
            user_input[CONF_SERIAL_URL],
        )

    async def async_step_network(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            suggested_values: dict[str, Any] = {}
            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                # Get HOST and PORT from socket://HOST:PORT
                if m := re.match(
                    r"socket://(?P<host>.+):(?P<port>\d+)",
                    reconfigure_entry.data[CONF_SERIAL_URL],
                ):
                    suggested_values[CONF_HOST] = m.group("host")
                    suggested_values[CONF_PORT] = int(m.group("port"))

            return self.async_show_form(
                step_id=STEP_ID_NETWORK,
                data_schema=self.add_suggested_values_to_schema(
                    NETWORK_SCHEMA, suggested_values
                ),
            )

        return await self.async_try_connect(
            STEP_ID_NETWORK,
            self.add_suggested_values_to_schema(NETWORK_SCHEMA, user_input),
            f"socket://{user_input[CONF_HOST]}:{user_input[CONF_PORT]}",
        )

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            suggested_values: dict[str, Any] = {}
            if self.source == SOURCE_RECONFIGURE:
                reconfigure_entry = self._get_reconfigure_entry()
                if serial_url := reconfigure_entry.data.get(CONF_SERIAL_URL):
                    suggested_values[CONF_SERIAL_URL] = serial_url

            return self.async_show_form(
                step_id=STEP_ID_ADVANCED,
                data_schema=self.add_suggested_values_to_schema(
                    ADVANCED_SCHEMA, suggested_values
                ),
                description_placeholders={
                    "serialx_url_handlers_link": SERIALX_URL_HANDLERS_LINK
                },
            )

        return await self.async_try_connect(
            STEP_ID_ADVANCED,
            self.add_suggested_values_to_schema(ADVANCED_SCHEMA, user_input),
            user_input[CONF_SERIAL_URL],
        )

    async def async_step_reconfigure(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_user()
