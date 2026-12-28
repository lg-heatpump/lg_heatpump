"""The LG Heat Pump custom integration.

Reads and controls LG heat pumps (Therma V and siblings) over Modbus,
backed by the vendored ``lg_heatpump_modbus`` device library.

For more details, see https://github.com/lg-heatpump/lg_heatpump
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.components.modbus import async_get_unit
from homeassistant.const import Platform

from .connection import create_modbus_params
from .const import (
    CONF_DEBUG,
    CONF_MEASUREMENT_INTERVAL,
    CONF_MODEL,
    CONF_ORP,
    CONF_ORP_LEAD,
    CONF_UNIT_ID,
    DEFAULT_MEASUREMENT_INTERVAL,
    DEFAULT_ORP_LEAD,
    MESSAGE_SPACING,
    REQUEST_TIMEOUT,
    SETTINGS_SCAN_INTERVAL,
)
from .coordinator import LgHeatPumpCoordinator, LgHeatPumpRuntimeData
from .journal import Journal, RecordingUnit
from .lg_heatpump_modbus import LgHeatPump
from .lg_heatpump_modbus.logic import OilReturnPulseConfig, OilReturnPulseTracker
from .optional_registers import OptionalRegisters

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import LgHeatPumpConfigEntry

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.WATER_HEATER,
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LgHeatPumpConfigEntry,
) -> bool:
    """Set up an LG heat pump from a config entry."""
    unit = async_get_unit(
        hass,
        entry,
        create_modbus_params(entry.data),
        entry.data[CONF_UNIT_ID],
    )
    unit.require_timeout(REQUEST_TIMEOUT)
    unit.set_message_spacing(MESSAGE_SPACING)
    journal = Journal()
    journal.event("setup", model=entry.data[CONF_MODEL])
    recording_unit = RecordingUnit(unit, journal)
    device = LgHeatPump(
        recording_unit,
        model=entry.data[CONF_MODEL],
        debug=entry.data.get(CONF_DEBUG, False),
    )

    readings = LgHeatPumpCoordinator(
        hass,
        entry,
        device,
        device.async_update_readings,
        timedelta(
            seconds=entry.options.get(
                CONF_MEASUREMENT_INTERVAL, DEFAULT_MEASUREMENT_INTERVAL
            )
        ),
    )
    if entry.options.get(CONF_ORP, False):
        readings.oil_return_pulse = OilReturnPulseTracker(
            config=OilReturnPulseConfig(
                lead_seconds=entry.options.get(CONF_ORP_LEAD, DEFAULT_ORP_LEAD)
            )
        )
    settings = LgHeatPumpCoordinator(
        hass, entry, device, device.async_update_settings, SETTINGS_SCAN_INTERVAL
    )

    readings.journal, readings.journal_table = journal, "readings"
    settings.journal, settings.journal_table = journal, "settings"

    await readings.async_config_entry_first_refresh()
    # The first readings poll read the unit's identity, which decides whether the
    # stored answers about the optional limits still apply. Restored before the
    # first settings poll, so served limits are read with it.
    optional = OptionalRegisters(hass, entry)
    await optional.async_restore(device)
    settings.optional_registers = optional
    await settings.async_config_entry_first_refresh()

    entry.runtime_data = LgHeatPumpRuntimeData(
        device,
        readings,
        settings,
        journal=journal,
        unit=recording_unit,
        optional_registers=optional,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Probing starts with the next settings poll, never during setup.
    optional.armed = True
    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: LgHeatPumpConfigEntry,
) -> bool:
    """Unload a config entry; the shared connection closes with its last holder."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
