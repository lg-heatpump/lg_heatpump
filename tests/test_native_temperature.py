"""Tests for the native temperature members of climate and water heater."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from custom_components.lg_heatpump.climate import LgHeatPumpClimate
from custom_components.lg_heatpump.water_heater import LgHeatPumpWaterHeater

if TYPE_CHECKING:
    from pytest_homeassistant.common import MockConfigEntry

    from homeassistant.core import HomeAssistant

# Names Home Assistant 2026.11 deprecated; they stop working in 2027.11.
DEPRECATED = ("_attr_temperature_unit", "current_temperature", "target_temperature")


@pytest.mark.parametrize("cls", [LgHeatPumpClimate, LgHeatPumpWaterHeater])
def test_no_deprecated_member_is_defined(cls: type) -> None:
    """Only the native names are set on the class."""
    for name in DEPRECATED:
        assert name not in vars(cls)


@pytest.mark.parametrize(
    ("entity_id", "target"),
    [
        ("climate.lg_therma_v_circuit_1", 40.0),
        ("water_heater.lg_therma_v_hot_water", 50.0),
    ],
)
async def test_the_state_carries_both_temperatures(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_id: str,
    target: float,
) -> None:
    """The native values reach the state attributes."""
    state = hass.states.get(entity_id)

    assert state is not None
    assert state.attributes["current_temperature"] is not None
    assert state.attributes["temperature"] == target
