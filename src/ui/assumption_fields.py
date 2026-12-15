"""The design-assumption groups and their help text (Streamlit-free, shared with the API)."""
from typing import Final

# (field, label with unit). Groups follow what the sizing code actually uses: the electric pack is Li-ion, the
# hybrid's buffer pack is LiPo (src/tools/sizing/mission_profile.py).
ASSUMPTION_GROUPS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "Battery (electric, Li-ion)": (
        ("liion_specific_energy_wh_kg", "Li-ion specific energy (Wh/kg)"),
        ("liion_energy_density_wh_l", "Li-ion energy density (Wh/L)"),
        ("liion_max_c_rate", "Li-ion max discharge rate (C)"),
        ("battery_reserve_fraction", "Battery reserve (fraction)"),
    ),
    "Hybrid buffer pack (LiPo)": (
        ("lipo_specific_energy_wh_kg", "LiPo specific energy (Wh/kg)"),
        ("lipo_energy_density_wh_l", "LiPo energy density (Wh/L)"),
        ("lipo_max_c_rate", "LiPo max discharge rate (C)"),
    ),
    "Hybrid engine": (
        ("bsfc_kg_per_kwh", "BSFC (kg/kWh)"),
        ("fuel_reserve_fraction", "Fuel reserve (fraction)"),
    ),
    "Propeller installation": (
        ("pusher_efficiency_factor", "Pusher installation factor (fraction, pusher layouts)"),
    ),
    "Avionics": (
        ("cube_orange_plus_mass_kg", "Cube Orange+ mass (kg)"),
        ("ark_pab_stack_mass_kg", "ARK PAB stack mass (kg)"),
        ("companion_computer_mass_kg", "Jetson companion mass (kg)"),
        ("jetson_power_w", "Jetson power (W)"),
    ),
}
ASSUMPTION_GROUP_HELP: Final[dict[str, str]] = {
    "Battery (electric, Li-ion)": "Used for battery-electric designs (the sizing code sizes the electric pack as Li-ion).",
    "Hybrid buffer pack (LiPo)": "Used for the hybrid's buffer pack (the sizing code sizes it as LiPo).",
    "Avionics": ("Avionics mass = the chosen flight-controller stack (Cube or ARK) + the Jetson companion (Cube "
                 "with the Jetson ticked only) + the named GPS, airspeed sensor (when fitted), power module, RC "
                 "receiver and datalink air unit. Avionics power = the parts' published draws (a part without one "
                 "counts at a flagged estimate) + Jetson power whenever a Jetson is fitted (ARK always). Both are "
                 "drawn for the whole flight. Wiring is estimated from the airframe geometry."),
}
