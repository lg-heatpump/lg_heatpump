"""Switch platform for the LG Heat Pump integration."""

from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.switch import (
    SwitchDeviceClass,
    SwitchEntity,
    SwitchEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import LIMITS_COMPONENT, LgHeatPumpConfigEntry
from .entity import LgHeatPumpEntity, LgHeatPumpEntityDescription, build_entities

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class LgHeatPumpSwitchDescription(SwitchEntityDescription, LgHeatPumpEntityDescription):
    """Describe an LG heat pump switch."""


SWITCH_DESCRIPTIONS: tuple[LgHeatPumpSwitchDescription, ...] = (
    LgHeatPumpSwitchDescription(
        key="heating_circuit",
        translation_key="heating_circuit",
        component="switches",
        attribute="heating_circuit",
        device_class=SwitchDeviceClass.SWITCH,
    ),
    # The same coil as the operation mode of the hot water entity, as a plain switch
    # for dashboards and automations.
    LgHeatPumpSwitchDescription(
        key="dhw",
        translation_key="dhw",
        component="switches",
        attribute="dhw",
        device_class=SwitchDeviceClass.SWITCH,
    ),
    LgHeatPumpSwitchDescription(
        key="silent_mode",
        translation_key="silent_mode",
        component="switches",
        attribute="silent_mode",
        device_class=SwitchDeviceClass.SWITCH,
    ),
    LgHeatPumpSwitchDescription(
        key="dhw_disinfection",
        translation_key="dhw_disinfection",
        component="switches",
        attribute="dhw_disinfection",
        device_class=SwitchDeviceClass.SWITCH,
        entity_category=EntityCategory.CONFIG,
    ),
    # Optional: exists only where the unit serves coil 6, and disabled until
    # turned on. On its own it changes nothing; it decides whether the unit
    # obeys the power limit number.
    LgHeatPumpSwitchDescription(
        key="power_limit_enable",
        translation_key="power_limit_enable",
        component=LIMITS_COMPONENT,
        attribute="power_limit_enable",
        device_class=SwitchDeviceClass.SWITCH,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    # Emergency switches are disabled until tested (required for the HACS default
    # repository list). Re-enable them together with the issue #23 clean-up.
    # LgHeatPumpSwitchDescription(
    #     key="emergency_stop",
    #     translation_key="emergency_stop",
    #     component="switches",
    #     attribute="emergency_stop",
    #     device_class=SwitchDeviceClass.SWITCH,
    #     entity_category=EntityCategory.CONFIG,
    #     entity_registry_enabled_default=False,
    # ),
    # LgHeatPumpSwitchDescription(
    #     key="trigger_emergency_operation",
    #     translation_key="trigger_emergency_operation",
    #     component="switches",
    #     attribute="trigger_emergency_operation",
    #     device_class=SwitchDeviceClass.SWITCH,
    #     entity_category=EntityCategory.CONFIG,
    #     entity_registry_enabled_default=False,
    # ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LgHeatPumpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the LG heat pump switch platform."""
    async_add_entities(
        build_entities(entry.runtime_data, LgHeatPumpSwitch, SWITCH_DESCRIPTIONS)
    )


class LgHeatPumpSwitch(LgHeatPumpEntity, SwitchEntity):
    """A single writable coil on the heat pump."""

    entity_description: LgHeatPumpSwitchDescription

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the coil is set."""
        return self._value

    async def _async_write(self, value: bool) -> None:
        """Write the coil and refresh so the state follows the device."""
        await self._async_write_and_refresh(value)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the coil."""
        await self._async_write(True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Clear the coil."""
        await self._async_write(False)
