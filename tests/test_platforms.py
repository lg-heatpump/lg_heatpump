"""Tests for the LG Heat Pump entity platforms."""

from modbus_connection.mock import MockModbusConnection
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.components.select import (
    ATTR_OPTION,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.water_heater import (
    ATTR_OPERATION_MODE,
    DOMAIN as WATER_HEATER_DOMAIN,
    SERVICE_SET_OPERATION_MODE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from . import MOCK_UNIT_ID


@pytest.mark.parametrize(
    ("entity_id", "expected"),
    [
        ("sensor.lg_therma_v_outdoor_temperature", "-4.2"),
        ("sensor.lg_therma_v_water_inlet_temperature", "31.5"),
        ("sensor.lg_therma_v_water_outlet_temperature", "35.2"),
        ("sensor.lg_therma_v_hot_water_tank_temperature", "48.2"),
        ("sensor.lg_therma_v_water_flow_rate", "17.2"),
        ("sensor.lg_therma_v_energy_state", "normal"),
        ("sensor.lg_therma_v_error_code", "0"),
    ],
)
async def test_sensor_states(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_id: str,
    expected: str,
) -> None:
    """Each seeded register surfaces as the documented sensor state."""
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    assert state.state == expected


async def test_odu_operation_cycle_sensor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """The operation cycle sensor exposes the decoded enum value."""
    entity_id = "sensor.lg_therma_v_outdoor_unit_operation_cycle"
    entity_registry.async_get_or_create(
        "sensor",
        "lg_heatpump",
        f"{init_integration.entry_id}_odu_operation_cycle",
        suggested_object_id="lg_therma_v_outdoor_unit_operation_cycle",
        disabled_by=None,
    )
    entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "heating"


async def _enable_raw_flow_sensor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    entry: MockConfigEntry,
) -> None:
    """Turn the raw flow sensor on, which is off by default, and reload."""
    entity_registry.async_update_entity(
        "sensor.lg_therma_v_water_flow_rate_raw", disabled_by=None
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _refresh_readings(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.readings.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_raw_flow_sensor_is_off_by_default(
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """The raw flow is a diagnostic: registered, but disabled until asked for."""
    entry = entity_registry.async_get("sensor.lg_therma_v_water_flow_rate_raw")
    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert entry.entity_category is EntityCategory.DIAGNOSTIC


async def test_both_flow_sensors_agree_while_the_pump_runs(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """With the pump running there is nothing to correct."""
    await _enable_raw_flow_sensor(hass, entity_registry, init_integration)

    assert hass.states.get("sensor.lg_therma_v_water_flow_rate").state == "17.2"
    assert hass.states.get("sensor.lg_therma_v_water_flow_rate_raw").state == "17.2"


async def test_flow_is_zero_while_the_pump_is_off_and_raw_keeps_the_floor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_unit,
    init_integration: MockConfigEntry,
) -> None:
    """The sensor reports 5.0 l/min with the pump stopped; the gate removes it."""
    await _enable_raw_flow_sensor(hass, entity_registry, init_integration)
    mock_unit.discrete_inputs[1] = False  # water_pump
    mock_unit.input[8] = 50  # water_flow_rate_raw -> 5.0 l/min, the range floor
    await _refresh_readings(hass, init_integration)

    assert hass.states.get("sensor.lg_therma_v_water_flow_rate").state == "0.0"
    assert hass.states.get("sensor.lg_therma_v_water_flow_rate_raw").state == "5.0"


async def test_debug_mode_shows_the_raw_flow_in_the_corrected_sensor(
    hass: HomeAssistant,
    mock_unit,
    init_integration: MockConfigEntry,
) -> None:
    """Debug mode switches every correction off, as it does for the sentinels."""
    mock_unit.discrete_inputs[1] = False
    mock_unit.input[8] = 50
    init_integration.runtime_data.device.debug = True
    await _refresh_readings(hass, init_integration)

    assert hass.states.get("sensor.lg_therma_v_water_flow_rate").state == "5.0"


async def test_derived_sensors(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """Sensors the library derives from several registers report a value."""
    for entity_id in (
        "sensor.lg_therma_v_compressor_speed",
        "sensor.lg_therma_v_water_temperature_difference",
        "sensor.lg_therma_v_circuit_1_water_outlet_temperature",
    ):
        entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get("sensor.lg_therma_v_compressor_speed").state == "3720"
    assert (
        hass.states.get("sensor.lg_therma_v_water_temperature_difference").state
        == "3.7"
    )
    assert (
        hass.states.get("sensor.lg_therma_v_circuit_1_water_outlet_temperature").state
        == "35.2"
    )


@pytest.mark.parametrize(
    ("entity_id", "expected"),
    [
        ("binary_sensor.lg_therma_v_compressor", STATE_ON),
        ("binary_sensor.lg_therma_v_water_pump", STATE_ON),
        ("binary_sensor.lg_therma_v_defrosting", STATE_OFF),
        ("binary_sensor.lg_therma_v_error", STATE_OFF),
        ("binary_sensor.lg_therma_v_water_flow", STATE_ON),
    ],
)
async def test_binary_sensor_states(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_id: str,
    expected: str,
) -> None:
    """Each seeded discrete input surfaces as the documented binary state."""
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    assert state.state == expected


async def test_switch_states_and_writes(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """A switch reflects its coil and writes it back."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    assert hass.states.get("switch.lg_therma_v_silent_mode").state == STATE_OFF

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "switch.lg_therma_v_silent_mode"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert unit.coils[2] is True
    assert hass.states.get("switch.lg_therma_v_silent_mode").state == STATE_ON

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: "switch.lg_therma_v_silent_mode"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert unit.coils[2] is False


async def test_climate_state(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The thermostat follows the water setpoint on water-outlet control."""
    state = hass.states.get("climate.lg_therma_v_circuit_1")

    assert state is not None
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_TEMPERATURE] == 40.0
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 35.2
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING


async def test_climate_hides_the_hot_water_temperature(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """Circuit 1 shows no water temperature while the hot water is being heated."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    readings = init_integration.runtime_data.readings
    circuit_2 = hass.states.get("climate.lg_therma_v_circuit_2").attributes[
        ATTR_CURRENT_TEMPERATURE
    ]

    unit.discrete[5] = True
    unit.input[3] = 627
    await readings.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get("climate.lg_therma_v_circuit_1")
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] is None
    assert state.attributes[ATTR_TEMPERATURE] == 40.0
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.IDLE
    assert (
        hass.states.get("climate.lg_therma_v_circuit_2").attributes[
            ATTR_CURRENT_TEMPERATURE
        ]
        == circuit_2
    )

    unit.discrete[5] = False
    unit.input[3] = 330
    await readings.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get("climate.lg_therma_v_circuit_1")
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 33.0


async def test_climate_set_temperature(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """Setting the thermostat writes the circuit's water setpoint."""
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1", ATTR_TEMPERATURE: 43.5},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[2] == 435


async def test_climate_off_clears_the_heating_circuit_coil(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """Switching the thermostat off switches the heat pump off."""
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1", ATTR_HVAC_MODE: HVACMode.OFF},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    assert unit.coils[0] is False
    state = hass.states.get("climate.lg_therma_v_circuit_1")
    assert state.state == HVACMode.OFF
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.OFF


@pytest.mark.skip(reason="Cool mode is disabled until verified on a real device (#24)")
async def test_climate_cool_writes_mode_and_heating_circuit(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """Selecting cool writes the operation mode and switches the heat pump on."""
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {
            ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1",
            ATTR_HVAC_MODE: HVACMode.COOL,
        },
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    assert unit.holding[0] == 0  # OperationMode.COOL
    assert unit.coils[0] is True


async def test_climate_follows_room_air_control(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_config_entry: MockConfigEntry,
    patched_connection: None,
) -> None:
    """On room-air control the thermostat controls the room setpoint."""
    mock_connection.for_unit(MOCK_UNIT_ID).holding[1] = 2  # ControlMethod.ROOM_AIR
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("climate.lg_therma_v_circuit_1")

    assert state.attributes[ATTR_TEMPERATURE] == 21.0  # room setpoint
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 21.4  # room temperature
    assert state.attributes["max_temp"] == 30.0

    # Writing the room setpoint is blocked until verified on hardware (#25).
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1", ATTR_TEMPERATURE: 22},
            blocking=True,
        )
    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[3] == 210  # unchanged


async def test_climate_follows_room_air_both_circuits_control(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    mock_config_entry: MockConfigEntry,
    patched_connection: None,
) -> None:
    """With code 0x0202 the room setpoint comes from the water target register."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.holding[1] = 0x0202  # ControlMethod.ROOM_AIR_BOTH_CIRCUITS
    unit.holding[2] = 225
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    select = hass.states.get("select.lg_therma_v_control_method")
    assert select.state == "room_air_both_circuits"
    state = hass.states.get("climate.lg_therma_v_circuit_1")
    assert state.attributes[ATTR_TEMPERATURE] == 22.5
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 21.4  # room temperature
    assert state.attributes["min_temp"] == 16.0
    assert state.attributes["max_temp"] == 30.0

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1", ATTR_TEMPERATURE: 22},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert unit.holding[2] == 220
    assert unit.holding[3] == 210  # unchanged

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_1", ATTR_TEMPERATURE: 35},
            blocking=True,
        )
    assert unit.holding[2] == 220  # unchanged

    # Circuit 2 stays blocked until it is verified on hardware (#25).
    circuit_2 = unit.holding[5]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: "climate.lg_therma_v_circuit_2", ATTR_TEMPERATURE: 22},
            blocking=True,
        )
    assert unit.holding[5] == circuit_2  # unchanged


async def test_water_heater(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """The hot water tank reports its setpoint and writes a new one."""
    state = hass.states.get("water_heater.lg_therma_v_hot_water")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_TEMPERATURE] == 50.0
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 48.2

    await hass.services.async_call(
        WATER_HEATER_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {
            ATTR_ENTITY_ID: "water_heater.lg_therma_v_hot_water",
            ATTR_TEMPERATURE: 55.0,
        },
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[8] == 550


async def test_water_heater_operation_mode(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """Turning hot water off clears its coil."""
    await hass.services.async_call(
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {
            ATTR_ENTITY_ID: "water_heater.lg_therma_v_hot_water",
            ATTR_OPERATION_MODE: STATE_OFF,
        },
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_connection.for_unit(MOCK_UNIT_ID).coils[1] is False


async def test_number_writes_the_setpoint_shift(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """The setpoint shift reads back signed and writes two's complement."""
    state = hass.states.get("number.lg_therma_v_circuit_1_setpoint_shift")
    assert state.state == "-2"

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {
            ATTR_ENTITY_ID: "number.lg_therma_v_circuit_1_setpoint_shift",
            ATTR_VALUE: -4,
        },
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[4] == 0x10000 - 4


async def test_number_rejects_an_out_of_range_value(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """A shift beyond the documented range never reaches the heat pump."""
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {
                ATTR_ENTITY_ID: "number.lg_therma_v_circuit_1_setpoint_shift",
                ATTR_VALUE: 9,
            },
            blocking=True,
        )

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[4] == 0x10000 - 2


@pytest.mark.parametrize(
    ("option", "register"), [("water_inlet", 1), ("room_air_both_circuits", 0x0202)]
)
async def test_select_control_method(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
    option: str,
    register: int,
) -> None:
    """The control method select reads and writes the enum register."""
    state = hass.states.get("select.lg_therma_v_control_method")
    assert state.state == "water_outlet"

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {
            ATTR_ENTITY_ID: "select.lg_therma_v_control_method",
            ATTR_OPTION: option,
        },
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[1] == register


async def test_select_operation_mode_reads_and_writes_the_mode_alone(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """The mode select writes holding 0 and leaves the heating circuit alone."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.coils[0] = False  # heating circuit off: the climate entity would show "off"
    await init_integration.runtime_data.settings.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    entity_id = "select.lg_therma_v_operation_mode"
    assert hass.states.get(entity_id).state == "heat"

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: entity_id, ATTR_OPTION: "auto"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)

    assert unit.holding[0] == 3
    assert unit.coils[0] is False
    assert hass.states.get(entity_id).state == "auto"


async def test_select_operation_mode_offers_no_cooling(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """Cooling stays unavailable until it has been tested on hardware."""
    entity_id = "select.lg_therma_v_operation_mode"
    assert hass.states.get(entity_id).attributes["options"] == ["auto", "heat"]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: entity_id, ATTR_OPTION: "cool"},
            blocking=True,
        )

    assert mock_connection.for_unit(MOCK_UNIT_ID).holding[0] == 4


async def test_select_operation_mode_is_unknown_when_the_unit_reports_cooling(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_connection: MockModbusConnection,
) -> None:
    """A mode the select does not offer shows as unknown instead of failing."""
    mock_connection.for_unit(MOCK_UNIT_ID).holding[0] = 0
    await init_integration.runtime_data.settings.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get("select.lg_therma_v_operation_mode").state == STATE_UNKNOWN


async def test_refresh_button_polls_both_coordinators(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Pressing the refresh button polls the measurements and the settings."""
    runtime_data = init_integration.runtime_data
    readings_before = runtime_data.readings.last_poll_time
    settings_before = runtime_data.settings.last_poll_time

    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: "button.lg_therma_v_refresh_data_now"},
        blocking=True,
    )

    assert runtime_data.readings.last_poll_time > readings_before
    assert runtime_data.settings.last_poll_time > settings_before
