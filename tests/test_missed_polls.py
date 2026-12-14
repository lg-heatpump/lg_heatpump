"""A lost request must not flip entities to unavailable and back.

A serial gateway loses a request now and then; the next poll answers. Entities
keep their last values through the first misses and only go unavailable once a
sub-system has missed :data:`UNAVAILABLE_AFTER_MISSED_POLLS` polls in a row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from modbus_connection import ModbusTimeoutError

from custom_components.lg_heatpump.const import UNAVAILABLE_AFTER_MISSED_POLLS
from homeassistant.helpers import entity_registry as er

from . import MOCK_UNIT_ID

if TYPE_CHECKING:
    from modbus_connection.mock import MockModbusConnection
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from homeassistant.core import HomeAssistant

OUTDOOR = "sensor.lg_therma_v_outdoor_temperature"
COMPRESSOR = "binary_sensor.lg_therma_v_compressor"
CLIMATE = "climate.lg_therma_v_circuit_1"


async def _poll_readings(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.readings.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


async def test_a_lost_poll_keeps_the_entities_available(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """One poll nothing answered leaves the last values in place."""
    compressor = _state(hass, COMPRESSOR)
    unit = mock_connection.for_unit(MOCK_UNIT_ID)

    unit.fail_requests(ModbusTimeoutError())
    await _poll_readings(hass, init_integration)

    assert init_integration.runtime_data.readings.last_update_success
    assert _state(hass, OUTDOOR) == "-4.2"
    assert _state(hass, COMPRESSOR) == compressor

    unit.fail_requests(None)
    await _poll_readings(hass, init_integration)

    assert _state(hass, OUTDOOR) == "-4.2"


async def test_the_last_miss_before_the_limit_still_keeps_them_available(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """One poll short of the limit still keeps the values."""
    mock_connection.for_unit(MOCK_UNIT_ID).fail_requests(ModbusTimeoutError())

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS - 1):
        await _poll_readings(hass, init_integration)

    assert _state(hass, OUTDOOR) == "-4.2"
    assert _state(hass, COMPRESSOR) != "unavailable"


async def test_missed_polls_in_a_row_make_the_entities_unavailable_then_recover(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """The limit reached, everything goes unavailable; one answer brings it back."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.fail_requests(ModbusTimeoutError())

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS):
        await _poll_readings(hass, init_integration)

    assert not init_integration.runtime_data.readings.last_update_success
    assert _state(hass, OUTDOOR) == "unavailable"
    assert _state(hass, COMPRESSOR) == "unavailable"

    unit.fail_requests(None)
    await _poll_readings(hass, init_integration)

    assert init_integration.runtime_data.readings.last_update_success
    assert _state(hass, OUTDOOR) == "-4.2"


async def test_an_answered_poll_resets_the_count(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """Misses that are not in a row never add up."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)

    for _ in range(3):
        unit.fail_requests(ModbusTimeoutError())
        await _poll_readings(hass, init_integration)
        await _poll_readings(hass, init_integration)
        unit.fail_requests(None)
        await _poll_readings(hass, init_integration)

        assert _state(hass, OUTDOOR) == "-4.2"
        assert init_integration.runtime_data.readings.last_update_success


async def test_a_sub_system_that_misses_one_poll_keeps_its_entities(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """The states block lost a request while the rest of the poll answered."""
    compressor = _state(hass, COMPRESSOR)
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.fail_read(0, ModbusTimeoutError(), register_type="discrete")

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS - 1):
        await _poll_readings(hass, init_integration)
        assert _state(hass, COMPRESSOR) == compressor
        assert _state(hass, OUTDOOR) == "-4.2"

    await _poll_readings(hass, init_integration)

    assert _state(hass, COMPRESSOR) == "unavailable"
    assert _state(hass, OUTDOOR) == "-4.2"  # sensors answered every time

    unit.fail_read(0, None, register_type="discrete")
    await _poll_readings(hass, init_integration)

    assert _state(hass, COMPRESSOR) == compressor


async def test_an_entity_over_both_polls_follows_the_same_rule(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """The thermostat reads from both coordinators and uses the same limit."""
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.fail_requests(ModbusTimeoutError())

    await _poll_readings(hass, init_integration)
    assert _state(hass, CLIMATE) != "unavailable"

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS - 1):
        await _poll_readings(hass, init_integration)
    assert _state(hass, CLIMATE) == "unavailable"


async def test_the_update_problem_sensor_still_reports_a_lost_poll(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """The entities keep their values, but the diagnostic sensor tells the truth."""
    entity_id = "binary_sensor.lg_therma_v_measurement_update_problem"
    entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _state(hass, entity_id) == "off"

    mock_connection.for_unit(MOCK_UNIT_ID).fail_requests(ModbusTimeoutError())
    await _poll_readings(hass, init_integration)

    problem = hass.states.get(entity_id)
    assert problem is not None
    assert problem.state == "on"
    assert problem.attributes["failed_components"] == ["sensors", "states"]
    assert _state(hass, OUTDOOR) == "-4.2"


async def test_polls_a_sub_system_missed_in_part_and_as_a_whole_add_up(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """Two partial misses and then a failed poll are three misses in a row.

    The counters for the sub-systems and for the whole poll are kept apart, so a
    mix of both must still add up: the states block has missed three polls and
    goes unavailable, the sensors have missed one and stay.
    """
    compressor = _state(hass, COMPRESSOR)
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.fail_read(0, ModbusTimeoutError(), register_type="discrete")

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS - 1):
        await _poll_readings(hass, init_integration)
    assert _state(hass, COMPRESSOR) == compressor

    unit.fail_requests(ModbusTimeoutError())
    await _poll_readings(hass, init_integration)

    assert _state(hass, COMPRESSOR) == "unavailable"
    assert _state(hass, OUTDOOR) == "-4.2"
    assert init_integration.runtime_data.readings.last_update_success

    unit.fail_requests(None)
    unit.fail_read(0, None, register_type="discrete")
    await _poll_readings(hass, init_integration)

    assert _state(hass, COMPRESSOR) == compressor


async def test_failed_polls_and_then_a_partial_miss_add_up_the_other_way(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    init_integration: MockConfigEntry,
) -> None:
    """Two failed polls and then one block that stays silent are three misses."""
    compressor = _state(hass, COMPRESSOR)
    unit = mock_connection.for_unit(MOCK_UNIT_ID)
    unit.fail_requests(ModbusTimeoutError())

    for _ in range(UNAVAILABLE_AFTER_MISSED_POLLS - 1):
        await _poll_readings(hass, init_integration)
    assert _state(hass, COMPRESSOR) == compressor

    unit.fail_requests(None)
    unit.fail_read(0, ModbusTimeoutError(), register_type="discrete")
    await _poll_readings(hass, init_integration)

    assert _state(hass, COMPRESSOR) == "unavailable"
    assert _state(hass, OUTDOOR) == "-4.2"  # the sensors answered again
    assert init_integration.runtime_data.readings.last_update_success
