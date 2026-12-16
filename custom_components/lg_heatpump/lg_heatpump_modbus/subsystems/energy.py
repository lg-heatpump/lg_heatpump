"""Lifetime energy counters (input registers, 0x04, undocumented by LG).

The counters occupy protocol input registers 38-51, two registers per value with
the high word first. They start at 38 (total electrical energy), 40 (heating),
42 (cooling), 44 (hot water) and 50 (total heat produced). Registers 46-49 are
read with the block but hold no counter. Verified on an HM091MR (R32) and, by
another integration, on an HM123HF (R290, 12 kW); the totals add up
(total = heating + cooling + hot water). Other units may not serve the block at
all and then stay silent, so select an energy model only where it is verified.
"""

from __future__ import annotations

from ..data_model import LgComponent, energy_counter


class Energy(LgComponent):
    """Lifetime energy counters, read in one block."""

    register_space = "input"
    register_ranges = ((38, 51),)

    total_energy_usage = energy_counter(
        38,
        description="Total electrical energy used, heating, cooling and hot water",
    )
    """Total electrical energy used, in kWh."""

    heating_energy_usage = energy_counter(
        40,
        description="Electrical energy used for space heating",
    )
    """Electrical energy used for space heating, in kWh."""

    cooling_energy_usage = energy_counter(
        42,
        description="Electrical energy used for space cooling",
    )
    """Electrical energy used for space cooling, in kWh."""

    dhw_energy_usage = energy_counter(
        44,
        description="Electrical energy used for domestic hot water",
    )
    """Electrical energy used for domestic hot water, in kWh."""

    total_heat_production = energy_counter(
        50,
        description="Total heat produced",
    )
    """Total heat produced, in kWh."""
