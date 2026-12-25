"""Modbus connection settings for the LG Heat Pump integration.

The connection itself is not owned here: Home Assistant's ``modbus`` integration
hands out units over connections it shares between integrations, so this
integration cannot compete with another one talking to the same gateway. This
module only turns the stored config into the parameters it asks with.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from modbus_connection import ModbusSerialParams, ModbusTcpParams

from homeassistant.const import CONF_HOST, CONF_PORT

from .const import (
    CONF_CONNECTION_TYPE,
    CONNECTION_RTU_OVER_TCP,
    CONNECTION_TCP,
    RTU_BAUD_RATE,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any


def create_modbus_params(
    data: Mapping[str, Any],
) -> ModbusTcpParams | ModbusSerialParams:
    """Return the Modbus link settings stored in a config entry or flow.

    RTU over TCP is a serial link on a socket transport, which modbus-connection
    reaches through a ``socket://`` serial device. Entries created before the
    connection type existed have none stored and keep using Modbus TCP.
    """
    host: str = data[CONF_HOST]
    port: int = data[CONF_PORT]
    if data.get(CONF_CONNECTION_TYPE, CONNECTION_TCP) == CONNECTION_RTU_OVER_TCP:
        address = f"[{host}]" if ":" in host else host
        return ModbusSerialParams(
            device=f"socket://{address}:{port}",
            baudrate=RTU_BAUD_RATE,
            framer="rtu",
        )
    return ModbusTcpParams(host=host, port=port)
