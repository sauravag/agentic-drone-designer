"""Technology constants the sizing chain relies on, exposed as one validated, frozen model.

Defaults reproduce the historical hard-coded values exactly. Field descriptions double as UI
help text. This module must not import from `src.tools` (seed_data imports it, not vice versa).
"""

import logging
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

logger: logging.Logger = logging.getLogger(__name__)

Chemistry = Literal["li_ion", "lipo", "lipo_hv", "semi_solid"]
# The chemistries the automatic choice picks from (Task 13j): high-voltage LiPo and semi-solid-state packs are offered
# only when a user asks for them (`OperationalRequirements.battery_chemistry`).
AUTO_CHEMISTRIES: Final[tuple[str, ...]] = ("li_ion", "lipo")
CHEMISTRIES: Final[tuple[str, ...]] = ("li_ion", "lipo", "lipo_hv", "semi_solid")
SERIES_HYBRID: Final[str] = "series_hybrid"
# Efficiencies that came from fixed assumptions before propulsion matching (spec 6.5): saved records may still carry
# them; they are accepted and dropped, since the matched propulsion set now gives every efficiency.
LEGACY_EFFICIENCY_KEYS: Final[tuple[str, ...]] = (
    "drivetrain_efficiency", "hover_figure_of_merit", "lift_motor_efficiency",
)

# The shared avionics allowance (spec 7.4): named avionics parts and the geometric wiring estimate replaced it, so
# saved records that still carry these keys are accepted and the keys dropped.
LEGACY_AVIONICS_ALLOWANCE_KEYS: Final[tuple[str, ...]] = (
    "avionics_base_mass_kg", "avionics_mass_per_mtow", "avionics_base_power_w", "avionics_power_per_kg_w",
)
# Each retired group with the reason logged when a saved record still carries it.
_RETIRED_KEY_GROUPS: Final[tuple[tuple[tuple[str, ...], str], ...]] = (
    (LEGACY_EFFICIENCY_KEYS, "propulsion matching now sets these efficiencies"),
    (LEGACY_AVIONICS_ALLOWANCE_KEYS, "named avionics parts and the wiring estimate replaced the avionics allowance"),
)


def drop_retired_keys(data: Any, model_name: str) -> Any:
    """`data` without the retired assumption keys (a new dict; the input is not changed), logging what was dropped.
    Non-dict input passes through for pydantic to reject or accept."""
    if not isinstance(data, dict):
        return data
    retired: set[str] = set()
    for keys, reason in _RETIRED_KEY_GROUPS:
        dropped: list[str] = [key for key in keys if key in data]
        if dropped:
            logger.info("%s: ignoring retired assumption(s) %s; %s", model_name, ", ".join(dropped), reason)
            retired.update(dropped)
    if not retired:
        return data
    return {key: value for key, value in data.items() if key not in retired}


class DesignAssumptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # --- continuous-current ceilings per cell class (Task 13j, BATTERY_CEILING_BASIS in src/tools/database/
    # pack_rules.py): a cell supplies the lower of its maker's continuous rating and its class's ceiling. The Li-ion
    # ceilings are bounded by the top of the delivered-energy table (2C energy, 5C power), which is never extrapolated.
    liion_energy_cell_max_c_rate: float = Field(
        2.0, ge=0.5, le=2.0, description="Li-ion energy-cell continuous discharge ceiling (C, 1/h)."
    )
    liion_power_cell_max_c_rate: float = Field(
        4.0, ge=0.5, le=5.0, description="Li-ion power-cell continuous discharge ceiling (C, 1/h)."
    )
    lipo_pack_max_c_rate: float = Field(
        25.0, ge=0.5, le=100.0, description="LiPo continuous discharge ceiling (C, 1/h)."
    )
    lipo_hv_max_c_rate: float = Field(
        2.73, ge=0.5, le=100.0, description="High-voltage LiPo continuous discharge ceiling (C, 1/h)."
    )
    semi_solid_max_c_rate: float = Field(
        2.0, ge=0.5, le=100.0, description="Semi-solid-state continuous discharge ceiling (C, 1/h)."
    )
    # The automatic choice takes only cells with a final datasheet and confirmed availability
    # (pack_rules.OFFERED_BASIS);
    # 1 also admits the others (tentative or draft sheets, cells no seller was found for). 0 or 1: a number, so it sits
    # in the assumptions' forms as they are.
    allow_tentative_or_unconfirmed_cells: float = Field(
        0.0, ge=0.0, le=1.0,
        description="Allow cells with a tentative datasheet or unconfirmed availability (0 = no, 1 = yes).",
    )
    battery_reserve_fraction: float = Field(
        0.20, ge=0.10, le=0.40,
        description="Battery energy kept in reserve (fraction of the energy the pack delivers under load)."
    )
    fuel_reserve_fraction: float = Field(
        0.10, ge=0.05, le=0.40, description="Fuel kept in reserve for hybrids (fraction of fuel load)."
    )
    bsfc_kg_per_kwh: float = Field(
        0.50, ge=0.25, le=1.20, description="Generator brake-specific fuel consumption (kg/kWh)."
    )
    pusher_efficiency_factor: float = Field(
        0.95, ge=0.80, le=1.00,
        description="Pusher installation loss on the cruise propeller efficiency (fraction; pusher layouts only).",
    )

    # --- EPP foam wing (research estimates, flagged: spec 6.3; sizing and the kit both read them)
    epp_panel_density_kg_m3: float = Field(
        45.0, ge=15.0, le=120.0, description="EPP foam density for wing and tail panels (kg/m³)."
    )
    epp_block_density_kg_m3: float = Field(
        60.0, ge=15.0, le=120.0, description="EPP foam density for nose and belly blocks (kg/m³)."
    )

    # --- flight-controller stack (defaults researched 2026-11-18; docs/superpowers/specs/
    # 2026-11-18-companion-computer-design.md). GPS, radios, power module and airspeed sensor are named catalogue
    # parts (src/schemas/avionics_catalog.py) and the wiring is estimated from the geometry (spec 7.4).
    cube_orange_plus_mass_kg: float = Field(
        0.073, ge=0.03, le=0.5, description="CubePilot Cube Orange+ with ADS-B carrier board (kg)."
    )
    ark_pab_stack_mass_kg: float = Field(
        0.166, ge=0.08, le=1.0, description="ARK Jetson PAB carrier + ARKV6X + Jetson Orin NX + heatsink (kg)."
    )
    companion_computer_mass_kg: float = Field(
        0.2, ge=0.02, le=3.0, description="Separate Jetson Orin NX + its carrier + heatsink, Cube only (kg)."
    )
    jetson_power_w: float = Field(
        25.0, ge=1.0, le=100.0, description="Jetson Orin NX power, drawn for the whole flight when fitted (W)."
    )

    @field_validator("allow_tentative_or_unconfirmed_cells")
    @classmethod
    def _yes_or_no(cls, value: float) -> float:
        if value not in (0.0, 1.0):
            raise ValueError("enter 0 (no) or 1 (yes)")
        return value

    @model_validator(mode="before")
    @classmethod
    def _drop_retired(cls, data: Any) -> Any:
        return drop_retired_keys(data, cls.__name__)

    def reserve_for(self, propulsion: str) -> float:
        """Fuel reserve for series hybrids, battery reserve for everything else."""
        if propulsion == SERIES_HYBRID:
            return self.fuel_reserve_fraction
        return self.battery_reserve_fraction

    def non_default(self) -> dict[str, tuple[float, float]]:
        """Fields that differ from the defaults, as field -> (default, value)."""
        defaults = type(self)()
        return {
            name: (getattr(defaults, name), getattr(self, name))
            for name in type(self).model_fields
            if getattr(self, name) != getattr(defaults, name)
        }

    def with_reserve_floor(self, floor: float) -> "DesignAssumptions":
        """Copy with both reserve fractions raised to at least `floor`."""
        return self.model_copy(
            update={
                "battery_reserve_fraction": max(self.battery_reserve_fraction, floor),
                "fuel_reserve_fraction": max(self.fuel_reserve_fraction, floor),
            }
        )


DEFAULT_ASSUMPTIONS: Final[DesignAssumptions] = DesignAssumptions()
