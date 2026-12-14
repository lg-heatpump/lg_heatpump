"""The top-level :class:`LgHeatPump` device object."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from modbus_connection import (
    IllegalDataAddressError,
    IllegalFunctionError,
    ModbusConnectionError,
    ModbusError,
    ModbusTimeoutError,
)

from .configurations.models import DEFAULT_MODEL, ModelDefinition, get_model
from .data_model import LgComponent
from .logic import gate_flow_rate
from .subsystems import Controls, DeviceInformation, Energy, Limits, Sensors, States, Switches
from .subsystems.limits import LIMIT_DATAPOINTS

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit

#: Sub-systems refreshed by :meth:`LgHeatPump.async_update_readings`.
READING_COMPONENTS: tuple[str, ...] = ("sensors", "states")

#: Sub-systems refreshed by :meth:`LgHeatPump.async_update_settings`.
SETTING_COMPONENTS: tuple[str, ...] = ("controls", "switches")


@dataclass
class UpdateReport:
    """What one poll managed to refresh."""

    updated: list[str] = field(default_factory=list)
    failed: dict[str, ModbusError] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Return whether every sub-system polled answered."""
        return not self.failed


class LgHeatPump:
    """An LG heat pump reached through a ``ModbusUnit``.

    The library never opens or closes a connection. A consumer builds a
    ``ModbusUnit`` with whichever ``modbus-connection`` backend it prefers and
    passes it in; the heat pump only reads and writes registers on it.

        >>> pump = LgHeatPump(unit)                       # doctest: +SKIP
        >>> await pump.async_update()                     # doctest: +SKIP
        >>> pump.sensors.outdoor_temperature              # doctest: +SKIP
        4.2
        >>> await pump.controls.set_dhw_target_temperature(48)   # doctest: +SKIP
    """

    def __init__(
        self,
        unit: ModbusUnit,
        *,
        model: ModelDefinition | str = DEFAULT_MODEL,
        excluded_datapoints: Iterable[str] = (),
        debug: bool = False,
    ) -> None:
        """Build a heat pump on ``unit``, serving what ``model`` describes.

        ``debug`` disables sentinel masking (see
        :func:`~lg_heatpump_modbus.data_model.hide_sentinel`) across every
        sub-system, so a datapoint that normally reads as ``None`` instead
        returns the raw value the heat pump reported. Toggle it later through
        the :attr:`debug` property.
        """
        self._unit = unit
        self.model = get_model(model) if isinstance(model, str) else model
        self.excluded_datapoints = frozenset(excluded_datapoints)

        self.info = DeviceInformation(unit)
        self.sensors = Sensors(unit)
        self.states = States(unit)
        self.energy = Energy(unit)
        self.controls = Controls(unit)
        self.switches = Switches(unit)
        self._served_limits: tuple[str, ...] = ()
        self.limits = self._build_limits(())

        self._is_set_up = False
        for component in self.components:
            self._restrict(component)
        if not self.model.has_energy_counters:
            self._restrict(self.energy)
        self.debug = debug

    @property
    def debug(self) -> bool:
        """Whether sentinel masking is disabled across every sub-system."""
        return self.sensors.debug

    @debug.setter
    def debug(self, value: bool) -> None:
        for component in (*self.components, self.limits):
            component.debug = value

    @property
    def reading_components(self) -> tuple[str, ...]:
        """Return the reading sub-systems in poll order."""
        if self.model.has_energy_counters:
            return (*READING_COMPONENTS, "energy")
        return READING_COMPONENTS

    @property
    def components(self) -> tuple[LgComponent, ...]:
        """Return every sub-system, identity first."""
        readings = tuple(getattr(self, name) for name in self.reading_components)
        return (self.info, *readings, self.controls, self.switches)

    @property
    def component_names(self) -> tuple[str, ...]:
        """Return the attribute name of every polled sub-system, identity first.

        ``limits`` is included only once a consumer has declared one of its
        datapoints served; an unserved limit would cost a timeout on every read.
        """
        return ("info", *self.reading_components, *self._setting_components)

    @property
    def served_limits(self) -> tuple[str, ...]:
        """Return the optional limits declared served, in probing order."""
        return self._served_limits

    def set_served_limits(self, names: Iterable[str]) -> None:
        """Declare which optional limits this unit serves; only those are polled.

        This is what the unit answered, which cannot be known beforehand: of three
        known units no two agree on these registers, so the limits start out
        unserved. ``model.serves()`` and ``excluded_datapoints`` are the opposite
        kind of knowledge, fixed in advance (what the model defines and what the
        user opted out) and applied to every sub-system when the heat pump is
        built. A limit those rule out is dropped here as well, as ``restrict()``
        would drop it, so an opted-out limit is never polled.

        Nothing is polled until this is called, so a consumer that never probes
        sees no extra traffic. Raises ``ValueError`` for a name that is not one
        of :data:`~lg_heatpump_modbus.subsystems.limits.LIMIT_DATAPOINTS`.
        """
        wanted = set(names)
        if unknown := wanted - set(LIMIT_DATAPOINTS):
            raise ValueError(f"unknown limit(s): {', '.join(sorted(unknown))}")
        self._served_limits = tuple(n for n in LIMIT_DATAPOINTS if n in wanted and self.serves(n))
        self.limits = self._build_limits(self._served_limits)

    async def async_probe_limit(self, name: str) -> bool | None:
        """Ask the unit once whether it serves the optional limit ``name``.

        Returns ``True`` if the register answered, ``False`` if the unit refused
        it or stayed silent, and ``None`` if the link itself failed, which says
        nothing about the register. A silence is read as "not served" because
        that is how these units answer an address they lack; a caller must only
        probe right after a poll that proved the link alive, or a dead gateway
        is remembered as missing hardware. Each probe reads one register, so a
        silent one costs one request timeout. A limit the model or
        ``excluded_datapoints`` rules out is reported as not served without
        asking the unit.
        """
        if name not in LIMIT_DATAPOINTS:
            raise ValueError(f"unknown limit: {name}")
        if not self.serves(name):
            return False
        probe = Limits(self._unit)  # a disposable instance so probing never mutates self.limits's served set
        probe.restrict_fields([name])
        try:
            await probe.async_update(notify=False)
        except ModbusConnectionError:
            return None
        except ModbusError:  # a refusal, or a timeout
            return False
        return True

    @property
    def _setting_components(self) -> tuple[str, ...]:
        if self._served_limits:
            return (*SETTING_COMPONENTS, "limits")
        return SETTING_COMPONENTS

    def _build_limits(self, served: tuple[str, ...]) -> Limits:
        """Return a limits component reading exactly ``served``."""
        limits = Limits(self._unit)
        limits.restrict_fields(served)
        limits.debug = getattr(self, "sensors", limits).debug
        return limits

    @property
    def water_outlet_temperature_circuit_1(self) -> float | None:
        """
        Return the water outlet temperature of circuit 1.

        Circuit 1 is the primary, unmixed circuit, so this value is normally just an alias to
        ``sensors.water_outlet_temperature``. While the heat pump is heating domestic hot water,
        that shared sensor reflects the DHW loop instead, so this returns ``None`` in that case.
        """
        return None if self.states.dhw_heating else self.sensors.water_outlet_temperature

    @property
    def water_flow_rate(self) -> float | None:
        """
        Return the water flow rate in l/min, ``0.0`` while the water pump is off.

        With the pump stopped the flow sensor reports its range floor (5.0 l/min),
        which is not a flow. This value is corrected with the pump bit (see
        :func:`~lg_heatpump_modbus.logic.gate_flow_rate`). In :attr:`debug` mode the
        value the heat pump reported is returned; it is always available as
        ``sensors.water_flow_rate_raw``.
        """
        if self.debug:
            return self.sensors.water_flow_rate_raw
        return gate_flow_rate(self.sensors.water_flow_rate_raw, self.states.water_pump)

    @property
    def manufacturer(self) -> str:
        """Return the manufacturer name."""
        return self.info.manufacturer

    @property
    def model_name(self) -> str:
        """Return the human-readable model name."""
        return self.model.name

    def serves(self, datapoint: str) -> bool:
        """Return whether this heat pump serves ``datapoint``."""
        return (
            self.model.serves(datapoint) and datapoint not in self.excluded_datapoints
        )

    def _restrict(self, component: LgComponent) -> None:
        """Narrow a component to the datapoints this heat pump serves."""
        served = [name for name in component.declared_fields if self.serves(name)]
        if len(served) != len(component.declared_fields):
            component.restrict_fields(served)

    async def _async_setup(self) -> None:
        """Read what never changes.

        Identity is optional: a unit that refuses input register 9998 is still
        a working heat pump, so a refusal is remembered rather than raised.
        """
        try:
            await self.info.async_update()
        except (IllegalDataAddressError, IllegalFunctionError):
            pass
        self._is_set_up = True

    async def _async_poll(
        self, names: tuple[str, ...], report: UpdateReport
    ) -> UpdateReport:
        """Read each named sub-system on its own, recording what happened."""
        for name in names:
            try:
                await getattr(self, name).async_update(notify=False)
            except ModbusConnectionError:
                raise  # the link is down; the rest would only wait for timeouts
            except ModbusTimeoutError as err:
                if not report.updated and not report.failed:
                    raise  # nothing answered yet: assume the rest time out too
                report.failed[name] = err
            except ModbusError as err:
                report.failed[name] = err
            else:
                report.updated.append(name)
        return report

    def _notify(self, report: UpdateReport) -> None:
        """Fire the listeners of everything this update refreshed."""
        for name in report.updated:
            getattr(self, name).notify()

    async def async_update_readings(self) -> UpdateReport:
        """Refresh what the heat pump measures and reports."""
        if not self._is_set_up:
            await self._async_setup()
        report = await self._async_poll(self.reading_components, UpdateReport())
        self._notify(report)
        return report

    async def async_update_settings(self) -> UpdateReport:
        """Refresh what the heat pump has been configured to do."""
        if not self._is_set_up:
            await self._async_setup()
        report = await self._async_poll(self._setting_components, UpdateReport())
        self._notify(report)
        return report

    async def async_update(self) -> UpdateReport:
        """Refresh every polled sub-system."""
        if not self._is_set_up:
            await self._async_setup()
        report = await self._async_poll(self.reading_components, UpdateReport())
        await self._async_poll(self._setting_components, report)
        self._notify(report)
        return report

    async def async_read_raw(self) -> dict[str, dict[int, int | bool]]:
        """Return every register this heat pump reads, undecoded, for diagnostics."""
        if not self._is_set_up:
            await self._async_setup()
        raw: dict[str, dict[int, int | bool]] = {}
        for name in self.component_names:
            read = await getattr(self, name).async_read_raw(notify=False)
            for space, values in read.items():
                raw.setdefault(space, {}).update(values)
        return raw

    # TODO add "sync now" button in HA
