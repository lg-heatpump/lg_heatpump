"""Tests for the LG Heat Pump config flow."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from modbus_connection import ModbusSerialParams, ModbusTcpParams, ModbusTimeoutError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lg_heatpump.connection import create_modbus_params
from custom_components.lg_heatpump.const import (
    CONF_CONNECTION_TYPE,
    CONF_DEBUG,
    CONF_MEASUREMENT_INTERVAL,
    CONF_MODEL,
    CONF_ORP,
    CONF_ORP_LEAD,
    CONF_UNIT_ID,
    CONNECTION_RTU_OVER_TCP,
    CONNECTION_TCP,
    DOMAIN,
    MESSAGE_SPACING,
)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.exceptions import HomeAssistantError

from . import MOCK_HOST, MOCK_PORT, MOCK_UNIT_ID, MOCK_USER_INPUT

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from modbus_connection.mock import MockModbusConnection, MockModbusUnit

    from homeassistant.core import HomeAssistant

FLOW_CONNECTION = "homeassistant.components.modbus.connection.ModbusConnection"
FLOW_TEMPORARY_UNIT = (
    "custom_components.lg_heatpump.config_flow.async_get_temporary_unit"
)


async def test_user_flow(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_setup_entry: AsyncMock,
) -> None:
    """A reachable heat pump creates an entry titled with its model."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch(FLOW_CONNECTION, return_value=mock_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "LG Therma V"
    assert result["data"] == {
        **MOCK_USER_INPUT,
        CONF_CONNECTION_TYPE: CONNECTION_TCP,
        CONF_DEBUG: False,
    }
    assert len(mock_setup_entry.mock_calls) == 1


async def test_the_setup_check_keeps_the_pause_between_requests(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_unit: MockModbusUnit,
    mock_setup_entry: AsyncMock,
) -> None:
    """The first read in the dialog needs the pause as much as the polls do."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(FLOW_CONNECTION, return_value=mock_connection):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )
        await hass.async_block_till_done()

    assert mock_unit.message_spacing == MESSAGE_SPACING


async def test_user_flow_rtu_over_tcp(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
) -> None:
    """A serial bridge is probed and set up with RTU framing on one socket."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(FLOW_CONNECTION, return_value=mock_connection) as create_connection:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                **MOCK_USER_INPUT,
                CONF_HOST: "Bridge.local",
                CONF_CONNECTION_TYPE: CONNECTION_RTU_OVER_TCP,
            },
        )
        await hass.async_block_till_done(wait_background_tasks=True)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "bridge.local"
    assert result["result"].state is ConfigEntryState.LOADED
    assert create_connection.call_count == 2
    for call in create_connection.call_args_list:
        assert call.args[0] == ModbusSerialParams(
            device=f"socket://bridge.local:{MOCK_PORT}", baudrate=115200, framer="rtu"
        )


@pytest.mark.parametrize(
    ("data", "params"),
    [
        (MOCK_USER_INPUT, ModbusTcpParams(host=MOCK_HOST, port=MOCK_PORT)),
        (
            {
                **MOCK_USER_INPUT,
                CONF_HOST: "fd00::50",
                CONF_CONNECTION_TYPE: CONNECTION_RTU_OVER_TCP,
            },
            ModbusSerialParams(
                device=f"socket://[fd00::50]:{MOCK_PORT}", baudrate=115200
            ),
        ),
    ],
    ids=["entry without a connection type", "rtu over ipv6"],
)
def test_modbus_params(
    data: dict[str, Any], params: ModbusTcpParams | ModbusSerialParams
) -> None:
    """The stored settings select the link."""
    assert create_modbus_params(data) == params


async def test_user_flow_conflicting_link_settings(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
) -> None:
    """Home Assistant refusing to share the link is shown in the form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(FLOW_TEMPORARY_UNIT, side_effect=HomeAssistantError("in use")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {**MOCK_USER_INPUT, CONF_CONNECTION_TYPE: CONNECTION_RTU_OVER_TCP},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert result["description_placeholders"]["error"] == "in use"


async def test_user_flow_cannot_connect(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_unit: MockModbusUnit,
    mock_setup_entry: AsyncMock,
) -> None:
    """A heat pump that does not answer surfaces cannot_connect, then recovers."""
    mock_unit.fail_requests(ModbusTimeoutError())

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(FLOW_CONNECTION, return_value=mock_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )

        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": "cannot_connect"}

        mock_unit.fail_requests(None)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The same host, port and unit cannot be added twice."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(FLOW_CONNECTION, return_value=mock_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_flow(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """Reconfiguring updates the connection details in place."""
    result = await init_integration.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    with patch(FLOW_CONNECTION, return_value=mock_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.60",
                CONF_PORT: MOCK_PORT,
                CONF_UNIT_ID: MOCK_UNIT_ID,
                CONF_MODEL: "therma_v_single_circuit",
            },
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_integration.data[CONF_HOST] == "192.168.1.60"
    assert init_integration.data[CONF_MODEL] == "therma_v_single_circuit"


async def test_reconfigure_flow_releases_the_connection_first(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """A bridge that serves one client is free when the new settings are tried."""
    states: list[ConfigEntryState] = []

    def create_connection(_params: ModbusSerialParams) -> MockModbusConnection:
        states.append(init_integration.state)
        return mock_connection

    result = await init_integration.start_reconfigure_flow(hass)
    with patch(FLOW_CONNECTION, side_effect=create_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {**MOCK_USER_INPUT, CONF_CONNECTION_TYPE: CONNECTION_RTU_OVER_TCP},
        )
        await hass.async_block_till_done(wait_background_tasks=True)

    assert result["reason"] == "reconfigure_successful"
    assert states[0] is ConfigEntryState.NOT_LOADED
    assert init_integration.state is ConfigEntryState.LOADED
    assert init_integration.data[CONF_CONNECTION_TYPE] == CONNECTION_RTU_OVER_TCP


async def test_reconfigure_flow_cannot_connect(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_unit: MockModbusUnit,
    init_integration: MockConfigEntry,
) -> None:
    """Reconfiguring onto an unreachable heat pump keeps the old settings."""
    mock_unit.fail_requests(ModbusTimeoutError())

    result = await init_integration.start_reconfigure_flow(hass)
    with patch(FLOW_CONNECTION, return_value=mock_connection):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.60",
                CONF_PORT: MOCK_PORT,
                CONF_UNIT_ID: MOCK_UNIT_ID,
                CONF_MODEL: "therma_v",
            },
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert init_integration.data[CONF_HOST] == MOCK_HOST
    assert init_integration.state is ConfigEntryState.SETUP_RETRY


async def test_reconfigure_flow_sets_up_again_after_an_unexpected_error(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
) -> None:
    """The entry does not stay unloaded when the probe fails unexpectedly."""
    result = await init_integration.start_reconfigure_flow(hass)
    with (
        patch(FLOW_TEMPORARY_UNIT, side_effect=RuntimeError("boom")),
        pytest.raises(RuntimeError),
    ):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_USER_INPUT
        )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert init_integration.state is ConfigEntryState.LOADED


async def test_options_flow_stores_the_orp_choice(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
) -> None:
    """The options flow stores the ORP choice and reloads the entry with it."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert set(result["data_schema"].schema) == {
        CONF_MEASUREMENT_INTERVAL,
        CONF_ORP,
        CONF_ORP_LEAD,
    }

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_ORP: True}
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_integration.options == {
        CONF_MEASUREMENT_INTERVAL: 10,
        CONF_ORP: True,
        CONF_ORP_LEAD: 180,
    }
    assert init_integration.runtime_data.readings.oil_return_pulse is not None


async def test_options_flow_rejects_a_lead_out_of_range(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
) -> None:
    """A warning lead below the minimum is refused by the form."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_ORP: True, CONF_ORP_LEAD: 1}
        )


@pytest.mark.parametrize(("entered", "stored"), [(10, 10), (30, 30), (20.9, 20)])
async def test_options_flow_changes_the_measurement_interval(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entered: float,
    stored: int,
) -> None:
    """The chosen interval applies to the measurements only, after a reload."""
    assert init_integration.runtime_data.readings.update_interval == timedelta(
        seconds=10
    )

    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MEASUREMENT_INTERVAL: entered}
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    interval = init_integration.options[CONF_MEASUREMENT_INTERVAL]
    assert interval == stored
    assert isinstance(interval, int)
    runtime_data = init_integration.runtime_data
    assert runtime_data.readings.update_interval == timedelta(seconds=stored)
    assert runtime_data.settings.update_interval == timedelta(seconds=60)


@pytest.mark.parametrize("interval", [9, 31])
async def test_options_flow_rejects_an_interval_out_of_range(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    interval: int,
) -> None:
    """An interval outside the range is refused by the form."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_MEASUREMENT_INTERVAL: interval}
        )
