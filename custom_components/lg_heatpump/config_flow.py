"""Config flow for the LG Heat Pump custom integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from modbus_connection import ModbusError
import voluptuous as vol

from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .connection import create_modbus_params
from .const import (
    CONF_CONNECTION_TYPE,
    CONF_DEBUG,
    CONF_MEASUREMENT_INTERVAL,
    CONF_MODEL,
    CONF_ORP,
    CONF_ORP_LEAD,
    CONF_UNIT_ID,
    CONNECTION_RTU_OVER_TCP,
    CONNECTION_TCP,
    CONNECTION_TYPES,
    DEFAULT_MEASUREMENT_INTERVAL,
    DEFAULT_ORP_LEAD,
    DEFAULT_PORT,
    DEFAULT_UNIT_ID,
    DOMAIN,
    MAX_MEASUREMENT_INTERVAL,
    MAX_ORP_LEAD,
    MESSAGE_SPACING,
    MIN_MEASUREMENT_INTERVAL,
    MIN_ORP_LEAD,
)
from .lg_heatpump_modbus import MODELS, LgHeatPump

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CONNECTION_TYPE, default=CONNECTION_TCP): SelectSelector(
            SelectSelectorConfig(
                options=list(CONNECTION_TYPES),
                mode=SelectSelectorMode.LIST,
                translation_key=CONF_CONNECTION_TYPE,
            )
        ),
        vol.Required(CONF_HOST): TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
            NumberSelector(
                NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=65535)
            ),
            vol.Coerce(int),
        ),
        vol.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): vol.All(
            NumberSelector(
                NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=247)
            ),
            vol.Coerce(int),
        ),
        vol.Required(CONF_MODEL, default="therma_v"): SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=key, label=model.name)
                    for key, model in MODELS.items()
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(CONF_DEBUG, default=False): BooleanSelector(),
    }
)


def _normalize_host(data: dict[str, Any]) -> dict[str, Any]:
    """Return the input with the host in lower case for RTU over TCP.

    Home Assistant shares one connection per link. It ignores the case of a
    Modbus TCP host, but compares a serial device such as ``socket://`` as is.
    """
    if data[CONF_CONNECTION_TYPE] != CONNECTION_RTU_OVER_TCP:
        return data
    return {**data, CONF_HOST: data[CONF_HOST].lower()}


async def _async_probe(hass: HomeAssistant, data: dict[str, Any]) -> LgHeatPump:
    """Read the heat pump once to prove it is reachable, or raise.

    The unit is held only while probing: the config flow has no config entry
    yet to tie it to.
    """
    async with async_get_temporary_unit(
        hass,
        create_modbus_params(data),
        data[CONF_UNIT_ID],
    ) as unit:
        unit.set_message_spacing(MESSAGE_SPACING)
        device = LgHeatPump(
            unit,
            model=data[CONF_MODEL],
            debug=data.get(CONF_DEBUG, False),
        )
        await device.sensors.async_update()
    return device


class LgHeatPumpOptionsFlow(OptionsFlowWithReload):
    """Let the user set the measurement interval and the ORP triggers."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Choose the measurement interval, the ORP tracker and its warning lead."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(
                            CONF_MEASUREMENT_INTERVAL,
                            default=DEFAULT_MEASUREMENT_INTERVAL,
                        ): vol.All(
                            NumberSelector(
                                NumberSelectorConfig(
                                    mode=NumberSelectorMode.BOX,
                                    min=MIN_MEASUREMENT_INTERVAL,
                                    max=MAX_MEASUREMENT_INTERVAL,
                                    unit_of_measurement="s",
                                )
                            ),
                            vol.Coerce(int),
                        ),
                        vol.Required(CONF_ORP, default=False): BooleanSelector(),
                        vol.Required(
                            CONF_ORP_LEAD,
                            default=DEFAULT_ORP_LEAD,
                        ): vol.All(
                            NumberSelector(
                                NumberSelectorConfig(
                                    mode=NumberSelectorMode.BOX,
                                    min=MIN_ORP_LEAD,
                                    max=MAX_ORP_LEAD,
                                    unit_of_measurement="s",
                                )
                            ),
                            vol.Coerce(int),
                        ),
                    }
                ),
                self.config_entry.options,
            ),
        )


class LgHeatPumpConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an LG heat pump."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        _config_entry: ConfigEntry,
    ) -> LgHeatPumpOptionsFlow:
        """Return the options flow for a configured heat pump."""
        return LgHeatPumpOptionsFlow()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Collect the connection details and check the heat pump answers."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            user_input = _normalize_host(user_input)
            self._async_abort_entries_match(
                {
                    CONF_HOST: user_input[CONF_HOST],
                    CONF_PORT: user_input[CONF_PORT],
                    CONF_UNIT_ID: user_input[CONF_UNIT_ID],
                }
            )
            try:
                device = await _async_probe(self.hass, user_input)
            except (HomeAssistantError, ModbusError, OSError) as error:
                errors["base"] = "cannot_connect"
                placeholders["error"] = str(error)
            else:
                return self.async_create_entry(title=device.model_name, data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Update an existing entry's connection details or model."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            user_input = _normalize_host(user_input)
            # A serial bridge may serve a single client, and the running entry is
            # that client: let go of its connection before trying the new settings.
            entry_id = reconfigure_entry.entry_id
            unloaded = (
                reconfigure_entry.state is ConfigEntryState.LOADED
                and await self.hass.config_entries.async_unload(entry_id)
            )
            probed = False
            try:
                await _async_probe(self.hass, user_input)
                probed = True
            except (HomeAssistantError, ModbusError, OSError) as error:
                errors["base"] = "cannot_connect"
                placeholders["error"] = str(error)
            finally:
                # Also after an unexpected exception or a cancelled request.
                if unloaded and not probed:
                    await self.hass.config_entries.async_setup(entry_id)
            if probed:
                return self.async_update_reload_and_abort(
                    reconfigure_entry, data_updates=user_input
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input or reconfigure_entry.data
            ),
            errors=errors,
            description_placeholders=placeholders,
        )
