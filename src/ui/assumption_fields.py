"""The design-assumption groups and their help text (Streamlit-free, shared with the API)."""
from typing import Final

# (field, label with unit). The packs are built from catalogue cells whose energy and mass are their datasheets'
# (Task 13j): what stays editable is each cell class's continuous-current ceiling and the reserve.
ASSUMPTION_GROUPS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "Battery (Li-ion cells)": (
        ("liion_energy_cell_max_c_rate", "Li-ion energy-cell max discharge (C)"),
        ("liion_power_cell_max_c_rate", "Li-ion power-cell max discharge (C)"),
        ("battery_reserve_fraction", "Battery reserve (fraction)"),
        ("allow_tentative_or_unconfirmed_cells",
         "Allow cells with a tentative datasheet or unconfirmed availability (0 = no, 1 = yes)"),
    ),
    "Battery (LiPo and other packs)": (
        ("lipo_pack_max_c_rate", "LiPo max discharge (C)"),
        ("lipo_hv_max_c_rate", "High-voltage LiPo max discharge (C)"),
        ("semi_solid_max_c_rate", "Semi-solid-state max discharge (C)"),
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
# The two EPP foam densities: model fields the Streamlit panel does not list (ASSUMPTION_GROUPS stays as the panel
# draws it); the API sends ASSUMPTION_GROUPS plus this entry, so all DesignAssumptions fields are covered.
EPP_ASSUMPTION_GROUP: Final[tuple[str, tuple[tuple[str, str], ...]]] = (
    "EPP foam wing", (("epp_panel_density_kg_m3", "EPP panel density (kg/m³)"),
                      ("epp_block_density_kg_m3", "EPP block density (kg/m³)")))
ASSUMPTION_GROUP_HELP: Final[dict[str, str]] = {
    "EPP foam wing": "Used for the hand-launched EPP foam wing (research estimates, flagged).",
    "Battery (Li-ion cells)": ("Each pack is built from a named cell: its energy, mass and size are the maker's. A "
                               "cell gives the lower of its maker's continuous current and this ceiling. The reserve "
                               "is kept from the energy the pack delivers under load. By default only cells with a "
                               "final "
                               "datasheet that a small builder can buy are chosen; 1 in the last box admits the "
                               "others, "
                               "and the report names them."),
    "Battery (LiPo and other packs)": ("LiPo, high-voltage LiPo and semi-solid-state rows are named packs. A pack "
                                       "gives the lower of its maker's stated current and this ceiling. High-voltage "
                                       "LiPo and semi-solid-state are used only when the requirements ask for them."),
    "Avionics": ("Avionics mass = the chosen flight-controller stack (Cube or ARK) + the Jetson companion (Cube "
                 "with the Jetson ticked only) + the named GPS, airspeed sensor (when fitted), power module, RC "
                 "receiver and datalink air unit. Avionics power = the parts' published draws (a part without one "
                 "counts at a flagged estimate) + Jetson power whenever a Jetson is fitted (ARK always). Both are "
                 "drawn for the whole flight. Wiring is estimated from the airframe geometry."),
}
