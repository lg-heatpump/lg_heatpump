"""The lifetime energy counters as sensors, on the energy models only."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modbus_connection import IllegalDataAddressError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lg_heatpump.const import CONF_MODEL, DOMAIN
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.helpers import entity_registry as er

from . import MOCK_UNIT_ID, MOCK_USER_INPUT

if TYPE_CHECKING:
    from modbus_connection.mock import MockModbusConnection

    from homeassistant.core import HomeAssistant

# Lifetime counters read from an HM091MR, in Wh.
# Each value uses two registers, high word first.
CAPTURE = {38: 1_063_997, 40: 834_785, 42: 0, 44: 229_212, 50: 3_144_893}

COUNTERS = (
    "total_energy_usage",
    "heating_energy_usage",
    "cooling_energy_usage",
    "dhw_energy_usage",
    "total_heat_production",
)

ELECTRICAL_TOTAL = "sensor.lg_therma_v_electrical_energy_total"
HEATING = "sensor.lg_therma_v_electrical_energy_heating"
HOT_WATER = "sensor.lg_therma_v_electrical_energy_hot_water"
HEAT_PRODUCED = "sensor.lg_therma_v_heat_produced_total"


def _seed_capture(connection: MockModbusConnection) -> None:
    unit = connection.for_unit(MOCK_UNIT_ID)
    for address, value in CAPTURE.items():
        unit.input[address] = value >> 16
        unit.input[address + 1] = value & 0xFFFF


async def _set_up(hass: HomeAssistant, model: str) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="LG Therma V",
        data={**MOCK_USER_INPUT, CONF_MODEL: model},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


def _counter_unique_ids(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    registry = er.async_get(hass)
    return {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.unique_id.removeprefix(f"{entry.entry_id}_") in COUNTERS
    }


@pytest.mark.parametrize("model", ["therma_v_energy", "therma_v_single_circuit_energy"])
async def test_an_energy_model_creates_the_counters_and_reads_them_in_kwh(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    patched_connection: None,
    model: str,
) -> None:
    """The counters decode from the raw capture and are named as electrical energy."""
    _seed_capture(mock_connection)

    entry = await _set_up(hass, model)

    assert _counter_unique_ids(hass, entry) == {
        f"{entry.entry_id}_{key}" for key in COUNTERS
    }
    total = hass.states.get(ELECTRICAL_TOTAL)
    assert total is not None
    assert float(total.state) == pytest.approx(1063.997, abs=0.1)
    assert total.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kWh"
    assert total.attributes["device_class"] == "energy"
    assert total.attributes["state_class"] == "total_increasing"
    heating = hass.states.get(HEATING)
    assert heating is not None
    assert float(heating.state) == pytest.approx(834.785, abs=0.1)
    hot_water = hass.states.get(HOT_WATER)
    assert hot_water is not None
    assert float(hot_water.state) == pytest.approx(229.212, abs=0.1)
    produced = hass.states.get(HEAT_PRODUCED)
    assert produced is not None
    assert float(produced.state) == pytest.approx(3144.893, abs=0.1)


async def test_the_counters_add_up_to_the_total(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    patched_connection: None,
) -> None:
    """Heating, cooling and hot water make the total, as on the unit."""
    _seed_capture(mock_connection)
    await _set_up(hass, "therma_v_energy")

    total = float(hass.states.get(ELECTRICAL_TOTAL).state)  # type: ignore[union-attr]
    parts = float(hass.states.get(HEATING).state) + float(  # type: ignore[union-attr]
        hass.states.get(HOT_WATER).state  # type: ignore[union-attr]
    )

    assert total == pytest.approx(parts, abs=0.1)


async def test_the_cooling_counter_is_off_until_it_is_switched_on(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    patched_connection: None,
) -> None:
    """It reads 0 on a unit that does not cool, so it is disabled by default."""
    _seed_capture(mock_connection)
    entry = await _set_up(hass, "therma_v_energy")

    entity = er.async_get(hass).async_get(
        er.async_get(hass).async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_cooling_energy_usage"
        )
    )

    assert entity is not None
    assert entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get("sensor.lg_therma_v_electrical_energy_cooling") is None


async def test_the_default_model_has_no_energy_counters(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
) -> None:
    """A unit on the standard model never gets, or asks for, the counters."""
    assert _counter_unique_ids(hass, init_integration) == set()
    assert hass.states.get(ELECTRICAL_TOTAL) is None


async def test_a_unit_that_refuses_the_block_leaves_the_counters_unavailable(
    hass: HomeAssistant,
    mock_connection: MockModbusConnection,
    patched_connection: None,
) -> None:
    """The other readings keep working when the energy block is refused."""
    mock_connection.for_unit(MOCK_UNIT_ID).fail_read(
        38, IllegalDataAddressError(), register_type="input"
    )

    await _set_up(hass, "therma_v_energy")

    total = hass.states.get(ELECTRICAL_TOTAL)
    assert total is not None
    assert total.state == "unavailable"
    outdoor = hass.states.get("sensor.lg_therma_v_outdoor_temperature")
    assert outdoor is not None
    assert outdoor.state == "-4.2"
