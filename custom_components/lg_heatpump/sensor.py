"""Sensor platform for the LG Heat Pump integration."""

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any, override

from homeassistant.components.sensor import (
    DOMAIN as SENSOR_DOMAIN,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LgHeatPumpConfigEntry, LgHeatPumpCoordinator
from .entity import (
    LgHeatPumpEntity,
    LgHeatPumpEntityDescription,
    build_entities,
    served,
)
from .lg_heatpump_modbus import LIMIT_DATAPOINTS, EnergyState, OduOperationCycle
from .optional_registers import LIMIT_ADDRESSES, OptionalRegisters, pending

PARALLEL_UPDATES = 0

_ENERGY_STATE_OPTIONS = [state.name.lower() for state in EnergyState]
_ODU_OPERATION_CYCLE_OPTIONS = [state.name.lower() for state in OduOperationCycle]


@dataclass(frozen=True, kw_only=True)
class LgHeatPumpSensorDescription(SensorEntityDescription, LgHeatPumpEntityDescription):
    """Describe an LG heat pump sensor."""


def _temperature(
    attribute: str,
    *,
    component: str = "sensors",
    enabled: bool = True,
    diagnostic: bool = True,
) -> LgHeatPumpSensorDescription:
    """Describe a temperature reading."""
    return LgHeatPumpSensorDescription(
        key=attribute,
        translation_key=attribute,
        component=component,
        attribute=attribute,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None,
        entity_registry_enabled_default=enabled,
    )


def _pressure(attribute: str) -> LgHeatPumpSensorDescription:
    """Describe a pressure reading."""
    return LgHeatPumpSensorDescription(
        key=attribute,
        translation_key=attribute,
        component="sensors",
        attribute=attribute,
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    )


def _energy(attribute: str, *, enabled: bool = True) -> LgHeatPumpSensorDescription:
    """Describe a lifetime energy counter.

    These counters exist only on the energy models, so a unit without the block
    never gets them; ``total_increasing`` lets Home Assistant keep long-term
    statistics and use them in the energy dashboard.
    """
    return LgHeatPumpSensorDescription(
        key=attribute,
        translation_key=attribute,
        component="energy",
        attribute=attribute,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_registry_enabled_default=enabled,
    )


SENSOR_DESCRIPTIONS: tuple[LgHeatPumpSensorDescription, ...] = (
    _temperature("outdoor_temperature", diagnostic=False),
    _temperature("water_inlet_temperature", diagnostic=False),
    _temperature("water_outlet_temperature", diagnostic=False),
    _temperature("dhw_tank_temperature", diagnostic=False),
    _temperature("room_air_temperature_circuit_1"),
    _temperature("room_air_temperature_circuit_2"),
    _temperature("water_outlet_temperature_circuit_2"),
    _temperature("backup_heater_outlet_temperature", enabled=False),
    _temperature("solar_collector_temperature", enabled=False),
    _temperature("liquid_pipe_temperature", enabled=False),
    _temperature("suction_temperature", enabled=False),
    _temperature("discharge_temperature", enabled=False),
    _temperature("evaporator_inlet_temperature", enabled=False),
    _temperature("evaporator_outlet_temperature", enabled=False),
    _pressure("refrigerant_high_pressure"),
    _pressure("refrigerant_low_pressure"),
    _pressure("water_pressure"),
    _energy("total_energy_usage"),
    _energy("heating_energy_usage"),
    _energy("cooling_energy_usage", enabled=False),
    _energy("dhw_energy_usage"),
    _energy("total_heat_production"),
    LgHeatPumpSensorDescription(
        key="water_flow_rate",
        translation_key="water_flow_rate",
        component="sensors",
        # Not the register: LgHeatPump.water_flow_rate, which is 0 while the water
        # pump is off. The register as the unit reports it is the raw sensor below.
        attribute="water_flow_rate",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    LgHeatPumpSensorDescription(
        key="water_flow_rate_raw",
        translation_key="water_flow_rate_raw",
        component="sensors",
        attribute="water_flow_rate_raw",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    LgHeatPumpSensorDescription(
        key="compressor_speed",
        translation_key="compressor_speed",
        component="sensors",
        attribute="compressor_frequency",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    LgHeatPumpSensorDescription(
        key="error_code",
        translation_key="error_code",
        component="sensors",
        attribute="error_code",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    LgHeatPumpSensorDescription(
        key="odu_operation_cycle",
        translation_key="odu_operation_cycle",
        component="sensors",
        attribute="odu_operation_cycle",
        device_class=SensorDeviceClass.ENUM,
        options=_ODU_OPERATION_CYCLE_OPTIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    LgHeatPumpSensorDescription(
        key="energy_state",
        translation_key="energy_state",
        component="sensors",
        attribute="energy_state",
        device_class=SensorDeviceClass.ENUM,
        options=_ENERGY_STATE_OPTIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

# Sensors whose value the library derives from several registers.
DERIVED_DESCRIPTIONS: tuple[LgHeatPumpSensorDescription, ...] = (
    LgHeatPumpSensorDescription(
        key="water_outlet_temperature_circuit_1",
        translation_key="water_outlet_temperature_circuit_1",
        component="sensors",
        attribute="water_outlet_temperature_circuit_1",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    LgHeatPumpSensorDescription(
        key="water_temperature_difference",
        translation_key="water_temperature_difference",
        component="sensors",
        attribute="water_temperature_difference",
        native_unit_of_measurement=UnitOfTemperature.KELVIN,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    LgHeatPumpSensorDescription(
        key="water_temperature_drop_circuit_2",
        translation_key="water_temperature_drop_circuit_2",
        component="sensors",
        attribute="water_temperature_drop_circuit_2",
        native_unit_of_measurement=UnitOfTemperature.KELVIN,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


def _remove_unserved_derived_sensors(
    hass: HomeAssistant, entry: LgHeatPumpConfigEntry
) -> None:
    """Drop derived sensors the model does not serve from the entity registry.

    Up to v0.0.8 they were created for every model, so a one-circuit entry has a
    circuit 2 sensor registered that never had a value.
    """
    registry = er.async_get(hass)
    for description in DERIVED_DESCRIPTIONS:
        if served(entry.runtime_data, description.attribute, description.component):
            continue
        if entity_id := registry.async_get_entity_id(
            SENSOR_DOMAIN, DOMAIN, f"{entry.entry_id}_{description.key}"
        ):
            registry.async_remove(entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LgHeatPumpConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the LG heat pump sensor platform."""
    runtime_data = entry.runtime_data
    _remove_unserved_derived_sensors(hass, entry)
    entities: list[SensorEntity] = [
        *build_entities(runtime_data, LgHeatPumpSensor, SENSOR_DESCRIPTIONS),
        *build_entities(runtime_data, LgHeatPumpSensor, DERIVED_DESCRIPTIONS),
    ]
    entities += [
        LgHeatPumpLastPollSensor(
            runtime_data.readings,
            translation_key="readings_last_poll",
        ),
        LgHeatPumpLastPollSensor(
            runtime_data.settings,
            translation_key="settings_last_poll",
        ),
        LgHeatPumpOptionalRegistersSensor(
            runtime_data.settings, runtime_data.optional_registers
        ),
    ]
    async_add_entities(entities)


class LgHeatPumpOptionalRegistersSensor(
    CoordinatorEntity[LgHeatPumpCoordinator], SensorEntity
):
    """Diagnostic: which optional limits the unit serves, and on what grounds.

    Whether an entity for a limit exists depends on the unit, so its absence is
    indistinguishable from a bug unless the decision itself is visible. The state
    counts the served limits; the attributes give each verdict (``None`` while
    still unknown) and ``source``: ``hit`` is a stored answer for the same unit,
    ``probed`` an answer from this run, ``positive_only`` a stored answer of
    which only the served limits were believed, anything else a fresh start.
    """

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "optional_registers"

    def __init__(
        self, coordinator: LgHeatPumpCoordinator, optional: OptionalRegisters
    ) -> None:
        """Initialize the sensor on the settings coordinator, which probes."""
        super().__init__(coordinator)
        self._optional = optional
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_optional_registers"
        self._attr_device_info = coordinator.device_info

    @property
    @override
    def available(self) -> bool:
        """Stay available: the verdicts do not depend on the last poll."""
        return True

    @property
    @override
    def native_value(self) -> int:
        """Return how many optional limits the unit serves."""
        return sum(1 for served in self._optional.support.values() if served)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return each verdict, its grounds and what is still to be asked."""
        support = self._optional.support
        attributes: dict[str, Any] = {
            name: support.get(name) for name in LIMIT_DATAPOINTS
        }
        attributes["source"] = self._optional.source
        attributes["pending"] = list(pending(support))
        attributes["addresses"] = {
            name: f"{space} {address}"
            for name, (space, address) in LIMIT_ADDRESSES.items()
        }
        return attributes


class LgHeatPumpLastPollSensor(CoordinatorEntity[LgHeatPumpCoordinator], SensorEntity):
    """Debug sensor: when a coordinator last polled, successful or not.

    It stays available when the poll fails, so a stalled poll shows up as a
    timestamp that stops advancing.
    """

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: LgHeatPumpCoordinator,
        translation_key: str,
    ) -> None:
        """Initialize the sensor for one coordinator."""
        super().__init__(coordinator)
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{translation_key}"
        self._attr_device_info = coordinator.device_info

    @property
    @override
    def available(self) -> bool:
        """Stay available so a failed poll can be reported."""
        return True

    @property
    @override
    def native_value(self) -> datetime | None:
        """Return when the last poll finished."""
        return self.coordinator.last_poll_time


class LgHeatPumpSensor(LgHeatPumpEntity, SensorEntity):
    """A single value read from a heat pump sub-system."""

    entity_description: LgHeatPumpSensorDescription

    @property
    @override
    def native_value(self) -> str | int | float | None:
        """Return the current value, mapping enums onto their option slug."""
        value = self._value
        if isinstance(value, IntEnum):
            return value.name.lower()
        if self.entity_description.key == "compressor_speed":
            return self._subsystem.compressor_speed
        return value
