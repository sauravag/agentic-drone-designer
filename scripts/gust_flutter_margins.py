"""Task 5 (gust-flutter plan): the reference designs' gust load factors and TN 4197 flutter margins, reported only —
no gate reads them. Prints one Markdown section per case for the notes file
(docs/superpowers/plans/2026-12-16-gust-flutter-notes.md):

    PROP_TABLE_CACHE_DIR=... .venv/bin/python scripts/gust_flutter_margins.py

Each design is sized as `tests/golden.py` sizes it (the kit/mass closure, `size_as_built`). A design whose closure
built a kit is laid out as the closure's kit gate lays it out (`default_station_layout` on the kit pod); a design with
no kit uses `layout_from_sizing` and prints the closure's refusal in place of its flutter rows (the gust rows need no
kit). The spar is `wing_spar_choice`; the tail spars are `tail_spar_tubes` (built-up) or `epp_tail_spars` (EPP).

The spar's interaction ratio under a gust follows the plan's Task 6 load case: the elliptic moment of n_gust W / 2
with the wing torque at the gust's own q (Cm0 plus the n_gust lift's offset from the spar), checked at each member's
inboard end, where `plan_spar` checks it. The G sensitivity re-runs the flutter estimate with the carbon shear
modulus at the two other values the sources note gives (docs/research/2026-12-16-carbon-tube-shear-modulus-sources.md):
4 GPa (the low end it calls defensible) and 5.5 GPa (Rock West's CLT estimate before the round-down to 5 GPa).
"""

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Mapping, Optional, Sequence, Union

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.as_built.closure import ClosedDesign, size_as_built  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication import epp_kit  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_layout  # noqa: E402
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m  # noqa: E402
from src.tools.fabrication.spar_choice import kit_spar_torsion, wing_spar_choice  # noqa: E402
from src.tools.fabrication.structure_checks import (  # noqa: E402
    WING_SURFACE, SparEndsInboard, tail_flutter, tail_gust_records, tail_members_from_tubes, tail_panel_geometry,
    wing_flutter,
)
from src.tools.fabrication.tubes import (  # noqa: E402
    KitUnavailable, LoadCase, SparPlan, SparSegment, aero_torque_nm, elliptic_moment_nm, load_cases, member_at,
    tube_ratio,
)
from src.tools.fabrication.wing_parts import panel_start_m, tail_spar_tubes  # noqa: E402
from src.tools.structures.flutter import FlutterEstimate, required_flutter_speed_ms  # noqa: E402
from src.tools.structures.gust_basis import (  # noqa: E402
    TN4197_PANEL_AR_RANGE, TN4197_THICKNESS_RANGE, design_speeds, fos_warning,
)
from src.tools.structures.gust_loads import (  # noqa: E402
    WingGustCase, gust_mass_ratio, wing_gust_basis, wing_gust_cases,
)
from tests.reference_designs import CASES  # noqa: E402

REFERENCE_CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail", "g2_vtail", "g3", "g1_epp_hand")
# Carbon shear moduli for the sensitivity column (sources note, see the module docstring).
G_LOW_PA: Final[float] = 4.0e9
G_CLT_PA: Final[float] = 5.5e9
MID_SPAN: Final[float] = 0.5  # TN 4197 reads GJ at the panel's 50 % station
MM_PER_M: Final[float] = 1000.0
PERCENT: Final[float] = 100.0
FLUTTER_HEADER: Final[tuple[str, str]] = (
    "| surface | panel AR | t/c | TN 4197 | GJ (N·m²) | GJ source | V_f (m/s TAS) | 1.22·V_D (m/s TAS) | "
    "V_f / req | GJ factor to pass | V_f at G 4 / 5.5 GPa |", "|" + "---|" * 11)

Assessed = Union[FlutterEstimate, SparEndsInboard]


# ------------------------------------------------------------------------------------- the maths ---
@dataclass(frozen=True)
class SparInteraction:
    """Governing R25 interaction ratio of the existing spar over its members: under its own load cases (flight, and
    hover with lift booms) and under each wing gust case, by label."""

    existing: float
    gusts: Mapping[str, float]


def gust_load_case(mtow_kg: float, layout: AircraftLayout, case: WingGustCase, y_m: float,
                   settings: FabricationSettings) -> LoadCase:
    """(moment, torque) at station y under a gust: the elliptic moment of n_gust W / 2, and the wing torque at the
    gust's q with the n_gust lift (`aero_torque_nm` reads the load factor from the settings, so a copy carries it)."""
    wing = layout.wing
    at_gust_n = settings.model_copy(update={"n_limit": case.load_factor})
    return (elliptic_moment_nm(mtow_kg, case.load_factor, wing.semi_span_m, y_m),
            aero_torque_nm(mtow_kg, wing.semi_span_m, wing.chord_at, case.q_pa, y_m, at_gust_n))


def spar_interaction(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                     settings: FabricationSettings) -> SparInteraction:
    """`SparInteraction` of `spar`, each member checked at its inboard end (as `plan_spar` sizes it)."""
    torsion = kit_spar_torsion(sizing, layout, settings)
    boom_y = max((abs(b.y_m) for b in layout.vtol_booms), default=None)
    semi_span = layout.wing.semi_span_m
    existing = max(tube_ratio(s.tube, load_cases(sizing.mtow_kg, semi_span, s.y_start_m, boom_y, torsion, settings),
                              settings) for s in spar.segments)
    gusts = {case.label: max(tube_ratio(s.tube, (gust_load_case(sizing.mtow_kg, layout, case, s.y_start_m,
                                                                 settings),), settings) for s in spar.segments)
             for case in wing_gust_cases(wing_gust_basis(sizing))}
    return SparInteraction(existing, gusts)


def gj_factor_to_pass(estimate: FlutterEstimate) -> float:
    """The factor on GJ that brings V_f to 1.22 V_D: Eq. 18 gives V_f proportional to sqrt(G_E), G_E to GJ."""
    return (estimate.required_ms / estimate.flutter_speed_ms) ** 2


# ------------------------------------------------------------------------------- the reference kit ---
@dataclass(frozen=True)
class ReferenceKit:
    """The structure the flutter rows read: the wing spar and each tail's members, or why there is none."""

    spar: Optional[SparPlan]
    tail_members: Mapping[str, Sequence[SparSegment]]
    refusal: Optional[str] = None


def kit_layout(closed: ClosedDesign, settings: FabricationSettings) -> AircraftLayout:
    """The layout the closure's kit gate built on (closure `_kit_built`), or `layout_from_sizing` with no kit."""
    sizing, bom = closed.sizing, closed.bom
    if closed.built is None:
        return layout_from_sizing(sizing)
    diameter = kit_fuselage_diameter_m(sizing, bom, settings, anchor_m=closed.built.pod_anchor_m)
    return default_station_layout(sizing, bom, diameter)


def reference_kit(closed: ClosedDesign, layout: AircraftLayout, airfoil: AirfoilShape,
                  settings: FabricationSettings) -> ReferenceKit:
    """The spar and tail members the kit plans, or the closure's / the choice's refusal text."""
    if closed.built is None:
        return ReferenceKit(None, {}, closed.notes[0])
    sizing, tail_airfoil = closed.sizing, load_airfoil(TAIL_AIRFOIL_NAME)
    try:
        spar = wing_spar_choice(sizing, layout, airfoil, settings)
        if epp_kit.is_epp(sizing):
            members: Mapping[str, Sequence[SparSegment]] = epp_kit.epp_tail_spars(sizing, settings)
        else:
            members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, settings),
                                              tail_airfoil, settings)
    except KitUnavailable as exc:
        return ReferenceKit(None, {}, f"KitUnavailable: {exc}")
    return ReferenceKit(spar, members)


def assess(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, kit: ReferenceKit,
           settings: FabricationSettings, altitude_m: float) -> list[tuple[str, Assessed]]:
    """(surface, its FlutterEstimate or the SparEndsInboard) for the wing, then each tail, as `structure_checks`
    assesses them."""
    if kit.spar is None:
        raise ValueError("no kit to assess")
    v_c = wing_gust_basis(sizing).v_cruise_ms
    tail_airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    out: list[tuple[str, Assessed]] = [
        (WING_SURFACE, wing_flutter(kit.spar, layout, airfoil, settings, v_c, altitude_m))]
    for surface in layout.tail_surfaces:
        try:
            out.append((surface.name, tail_flutter(layout, surface, kit.tail_members[surface.name], tail_airfoil,
                                                   settings, v_c, altitude_m)))
        except SparEndsInboard as exc:
            out.append((surface.name, exc))
    return out


# ------------------------------------------------------------------------------------ formatting ---
def _mm(value_m: float) -> str:
    return f"{value_m * MM_PER_M:g}"


def _gj_source(name: str, layout: AircraftLayout, kit: ReferenceKit, estimate: FlutterEstimate, is_epp: bool,
               settings: FabricationSettings) -> str:
    """The member at the 50 % station (and the D-box), naming what is credited with no torsional stiffness."""
    if name == WING_SURFACE:
        assert kit.spar is not None
        segments, start = kit.spar.segments, kit.spar.joint_y_m
    else:
        surface = next(t for t in layout.tail_surfaces if t.name == name)
        segments, start = kit.tail_members[name], panel_start_m(layout, surface, settings)
    tube = member_at(segments, start + MID_SPAN * estimate.panel.length_m)
    text = f"{_mm(tube.od_m)}x{_mm(tube.id_m)} mm tube"
    if name != WING_SURFACE:
        return f"{text} (ribs/film/foam: none)"
    if kit.spar is not None and kit.spar.dbox_thickness_m is not None:
        return f"{text} + {_mm(kit.spar.dbox_thickness_m)} mm balsa D-box"
    return f"{text} (foam: none)" if is_epp else text


def _estimate_row(estimate: FlutterEstimate, source: str, sensitivity: Sequence[float]) -> str:
    gated = "gated" if estimate.gated else "advisory"
    return (f"| {estimate.surface} | {estimate.panel.aspect_ratio:.3f} | {estimate.panel.thickness_ratio:.4f} | "
            f"{gated} | {estimate.gj_nm2:.3f} | {source} | {estimate.flutter_speed_ms:.2f} | "
            f"{estimate.required_ms:.2f} | {estimate.margin * PERCENT:.1f} % | {gj_factor_to_pass(estimate):.2f} | "
            f"{' / '.join(f'{v:.2f}' for v in sensitivity)} |")


def _inboard_row(name: str, error: SparEndsInboard, sizing: SizingOutput, layout: AircraftLayout,
                 settings: FabricationSettings, altitude_m: float) -> str:
    surface = next(t for t in layout.tail_surfaces if t.name == name)
    panel = tail_panel_geometry(layout, surface, load_airfoil(TAIL_AIRFOIL_NAME), settings)
    required = required_flutter_speed_ms(wing_gust_basis(sizing).v_cruise_ms, altitude_m)
    return (f"| {name} | {panel.aspect_ratio:.3f} | {panel.thickness_ratio:.4f} | gated (unassessed: fails) | 0 | "
            f"{error} | 0 | {required:.2f} | 0 % | - | - |")


def _flutter_lines(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, kit: ReferenceKit,
                   settings: FabricationSettings, altitude_m: float) -> list[str]:
    if kit.spar is None:
        return [f"Flutter: not assessed (no kit) — {kit.refusal}"]
    base = assess(sizing, layout, airfoil, kit, settings, altitude_m)
    variants = [assess(sizing, layout, airfoil, kit, settings.model_copy(update={"carbon_shear_modulus_pa": g}),
                       altitude_m) for g in (G_LOW_PA, G_CLT_PA)]
    is_epp = epp_kit.is_epp(sizing)
    lines = list(FLUTTER_HEADER)
    for index, (name, result) in enumerate(base):
        if isinstance(result, SparEndsInboard):
            lines.append(_inboard_row(name, result, sizing, layout, settings, altitude_m))
            continue
        sensitivity = [v[index][1].flutter_speed_ms for v in variants
                       if isinstance(v[index][1], FlutterEstimate)]
        lines.append(_estimate_row(result, _gj_source(name, layout, kit, result, is_epp, settings), sensitivity))
    return lines


def _gust_lines(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> list[str]:
    basis = wing_gust_basis(sizing)
    speeds = design_speeds(basis.v_cruise_ms)
    mu = gust_mass_ratio(basis.wing_loading_kg_m2, basis.mean_chord_m, basis.lift_slope_per_rad)
    cases = wing_gust_cases(basis)
    lines = [f"MTOW {sizing.mtow_kg:.3f} kg; W/S {basis.wing_loading_kg_m2:.2f} kg/m² (wing {basis.wing_area_m2:.4f} "
             f"m², c̄ {basis.mean_chord_m:.4f} m, AR {basis.aspect_ratio:.3f}, a {basis.lift_slope_per_rad:.4f} /rad); "
             f"V_C {speeds.v_c_ms:.2f}, V_D {speeds.v_d_ms:.2f}, V_Cmax {speeds.v_cmax_ms:.2f} m/s EAS; "
             f"μ_g {mu:.3f}, K_g {cases[0].alleviation:.4f}", "",
             f"| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit {settings.n_limit:g} |",
             "|---|---|---|---|---|---|"]
    for case in cases:
        worst = max(case.load_factor, abs(case.negative_load_factor))
        lines.append(f"| {case.label} | {case.speed_ms:.2f} | {case.gust_ms:g} | {case.load_factor:.3f} | "
                     f"{case.negative_load_factor:.3f} | {(worst / settings.n_limit - 1.0) * PERCENT:+.1f} % |")
    lines += ["", "| tail surface | gust panel load (N) | R35 panel load (N) | governs |", "|---|---|---|---|"]
    lines += [f"| {r.surface} | {r.gust_panel_load_n:.2f} | {r.r35_panel_load_n:.2f} | {r.governing} |"
              for r in tail_gust_records(sizing, layout, settings)]
    return lines


def _spar_lines(sizing: SizingOutput, layout: AircraftLayout, kit: ReferenceKit,
                settings: FabricationSettings) -> list[str]:
    if kit.spar is None:
        return []
    ratios = spar_interaction(sizing, layout, kit.spar, settings)
    members = ", ".join(f"{_mm(s.tube.od_m)}x{_mm(s.tube.id_m)} mm to y={s.y_end_m:.3f} m" for s in kit.spar.segments)
    dbox = "none" if kit.spar.dbox_thickness_m is None else f"{_mm(kit.spar.dbox_thickness_m)} mm"
    gusts = "; ".join(f"{label} gust {ratio:.3f}" for label, ratio in ratios.gusts.items())
    return [f"Wing spar ({members}; D-box {dbox}): R25 interaction ratio (FS {settings.safety_factor:g}, > 1 fails) — "
            f"existing cases {ratios.existing:.3f}; {gusts}", ""]


def case_report(case: str, db_path: Path, settings: FabricationSettings = DEFAULT_FABRICATION) -> str:
    """One Markdown section: the gust rows, the spar under the gust and the flutter rows of `case`."""
    req = CASES[case]
    closed = size_as_built(req, None, DEFAULT_ASSUMPTIONS, settings, db_path)
    sizing = closed.sizing
    layout = kit_layout(closed, settings)
    airfoil = load_airfoil(layout.airfoil)
    kit = reference_kit(closed, layout, airfoil, settings)
    altitude = req.service_ceiling_m
    header = [f"### {case} ({sizing.airframe_layout}, Group {sizing.dod_group}, wing {sizing.airfoil}, "
              f"ceiling {altitude:g} m)", ""]
    return "\n".join([*header, *_gust_lines(sizing, layout, settings), "", *_spar_lines(sizing, layout, kit, settings),
                      *_flutter_lines(sizing, layout, airfoil, kit, settings, altitude), ""])


def main() -> None:
    settings = DEFAULT_FABRICATION
    ar_min, ar_max = TN4197_PANEL_AR_RANGE
    t_min, t_max = TN4197_THICKNESS_RANGE
    print(f"Settings: n_limit {settings.n_limit:g}, ultimate FS {settings.safety_factor:g}, carbon G "
          f"{settings.carbon_shear_modulus_pa:.3g} Pa, balsa G {settings.balsa_shear_modulus_pa:.3g} Pa; TN 4197 "
          f"calibrated range AR {ar_min:g}-{ar_max:g}, t/c {t_min:g}-{t_max:g} (inside: gated; outside: advisory)")
    print(f"FoS check (AEP-83 UL2.3): {fos_warning(settings.safety_factor) or 'no warning'}\n")
    with tempfile.TemporaryDirectory(prefix="gust-margins-") as tmp:
        db_path = seed_database(Path(tmp) / "cots_catalog.db")
        for case in REFERENCE_CASES:
            print(case_report(case, db_path, settings))


if __name__ == "__main__":
    main()
