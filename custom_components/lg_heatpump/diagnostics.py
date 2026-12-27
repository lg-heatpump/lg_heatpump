"""Diagnostics support for the LG Heat Pump integration."""

from typing import Any

from modbus_connection import (
    IllegalDataAddressError,
    ModbusError,
    ModbusTimeoutError,
    ModbusUnit,
)

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .const import UNMAPPED_INPUT_REGISTERS
from .coordinator import LgHeatPumpConfigEntry

TO_REDACT = {CONF_HOST}


def _scrub(value: Any, host: str) -> Any:
    """Return ``value`` with the gateway's address replaced in every string.

    ``async_redact_data`` only blanks values by key. The address also turns up
    inside error texts ("could not connect to <host>:<port>"), which the journal
    keeps for hours and the raw dump carries when the link is down. Keys are
    scrubbed as well, and tuples come back as lists, as JSON writes them anyway.
    """
    if isinstance(value, str):
        return value.replace(host, REDACTED)
    if isinstance(value, dict):
        return {_scrub(key, host): _scrub(item, host) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_scrub(item, host) for item in value]
    return value


async def _read_unmapped(unit: ModbusUnit) -> dict[int, int | str]:
    """Read the input registers no datapoint covers, one request each.

    What a unit does with an address it does not serve differs: some refuse it
    ("refused"), some stay silent for a full request timeout ("no answer"). The
    link is shared and serialised, so after the first silence the rest is not
    asked ("not asked") instead of holding up every other device by another
    timeout. A failed link ends the reading the same way.

    This function is deliberately left outside of the device library.
    """
    values: dict[int, int | str] = {}
    stopped = False
    for address in UNMAPPED_INPUT_REGISTERS:
        if stopped:
            values[address] = "not asked"
            continue
        try:
            (values[address],) = await unit.read_input_registers(address, 1)
        except IllegalDataAddressError:
            values[address] = "refused"
        except ModbusTimeoutError:
            values[address] = "no answer"
            stopped = True
        except ModbusError as err:
            # The class only: the message may name the gateway or other details.
            values[address] = f"error: {type(err).__name__}"
            stopped = True
    return values


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LgHeatPumpConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    runtime_data = entry.runtime_data
    device = runtime_data.device
    # Taken before the raw dump, whose own requests would otherwise fill it.
    journal = runtime_data.journal.as_dict()
    try:
        raw: dict[str, Any] | str = await device.async_read_raw()
    except ModbusError as err:
        raw = f"unavailable: {err}"
    # Only on a link that just answered in full: a silence then is the unit's own.
    unmapped = {} if isinstance(raw, str) else await _read_unmapped(runtime_data.unit)

    diagnostics = async_redact_data(
        {
            "config": dict(entry.data),
            "options": dict(entry.options),
            "model": device.model.key,
            "excluded_datapoints": sorted(device.excluded_datapoints),
            "readings": {
                "updated": runtime_data.readings.data.updated,
                "failed": sorted(runtime_data.readings.data.failed),
            },
            "settings": {
                "updated": runtime_data.settings.data.updated,
                "failed": sorted(runtime_data.settings.data.failed),
            },
            "optional_registers": {
                "support": runtime_data.optional_registers.support,
                "source": runtime_data.optional_registers.source,
                "served": list(device.served_limits),
            },
            "values": {
                name: getattr(device, name).values() for name in device.component_names
            },
            "raw": raw,
            "unmapped_input_registers": unmapped,
            "journal": journal,
        },
        TO_REDACT,
    )
    host = entry.data.get(CONF_HOST)
    return _scrub(diagnostics, host) if host else diagnostics
