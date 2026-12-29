"""Task 10: the payload placement invariant over the whole catalogue and every enabled (layout, topology), plus the
crowded hybrid. Every internal payload, swapped into a reference design, fits the pod the design sizes for it
(radially and inside the constant section), stays x-clear of a hybrid's tank and generator and leaves the sliders one
contiguous run; every external one keeps today's chin seat (the Phase B seam) and collides with no fixed part."""

from pathlib import Path
from typing import Final

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import Payload, SelectedBOM  # noqa: E402
from src.schemas.payload_catalog import PAYLOADS  # noqa: E402
from src.schemas.payload_mount import is_internal_mount, mount_of  # noqa: E402
from src.schemas.requirements import ENABLED_LAYOUTS  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent, chin_payload, slider_run_m  # noqa: E402
from src.tools.aero_cad.layout import (DEFAULT_WING_STATION, FUSELAGE_CONSTANT_SECTION, AircraftLayout,  # noqa: E402
                                       layout_from_sizing)
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.fabrication.build_kit import kit_eligible  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod, pod_fits_kit, round_pod_for  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]

# One reference design per enabled (layout, topology), plus g3: the hybrid whose tank and generator crowd the section.
LAYOUT_CASES: Final[dict[str, tuple[str, str]]] = {
    "g1": ("pod_boom_tractor", "fixed_wing"),
    "g1_epp_hand": ("single_boom_vtail_pusher", "fixed_wing"),  # Task 13g: hand-launched (g1_vtail is retired)
    "g2": ("pod_boom_tractor", "quadplane_vtol"),
    "g2_vtail": ("single_boom_vtail_pusher", "quadplane_vtol"),
}
INVARIANT_CASES: Final[tuple[str, ...]] = (*LAYOUT_CASES, "g3")
INTERNAL: Final[tuple[str, ...]] = tuple(p.name for p in PAYLOADS if is_internal_mount(mount_of(p)))
EXTERNAL: Final[tuple[str, ...]] = tuple(p.name for p in PAYLOADS if not is_internal_mount(mount_of(p)))
ROOM_TOL_M: Final[float] = 1e-9  # a pod sized for exactly the payload and the sliders leaves the run with no slack
_BY_NAME: Final[dict[str, Payload]] = {p.name: p for p in PAYLOADS}


@pytest.fixture(scope="module")
def invariant_designs(catalog: Path) -> dict[str, Design]:
    """Each invariant case sized and matched once per module."""
    out: dict[str, Design] = {}
    for case in INVARIANT_CASES:
        sizing: SizingOutput = size_aircraft(CASES[case])
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


def _with_payload(design: Design, name: str) -> Design:
    sizing, bom = design
    return sizing, bom.model_copy(update={"payload": _BY_NAME[name], "payload_booked": None})


def _sized_layout(sizing: SizingOutput, bom: SelectedBOM) -> AircraftLayout:
    """The pod the design sizes with this payload: its required diameter and length, wing at the default station."""
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    length: float = components.required_fuselage_length_m(sizing, bom, diameter)
    return layout_from_sizing(sizing, DEFAULT_WING_STATION, PodShape.round_pod(diameter, length),
                              propeller_diameter_m=bom.cruise_propeller.diameter_m)


def _placed(sizing: SizingOutput, bom: SelectedBOM,
            layout: AircraftLayout) -> tuple[PlacedComponent, list[PlacedComponent]]:
    """The payload placed clear of the hybrid stack (tank on the wing AC, the kit gate's NP stand-in) with the
    sliders' run reserved, and that stack."""
    hybrid = components.hybrid_parts(sizing, bom, layout, layout.wing.x_ac_m)
    return components.payload(bom, layout, keep_clear=hybrid, reserve_m=slider_run_m(sizing, bom)), hybrid


def _section(layout: AircraftLayout) -> tuple[float, float]:
    x0, x1 = FUSELAGE_CONSTANT_SECTION
    return x0 * layout.fuselage_length_m, x1 * layout.fuselage_length_m


def _x_clear(a: PlacedComponent, b: PlacedComponent) -> bool:
    """`a` and `b` keep COMPONENT_GAP_M between them along x (the packer's rule between components)."""
    return a.x_max + COMPONENT_GAP_M <= b.x_min or b.x_max + COMPONENT_GAP_M <= a.x_min


def _longest_room_m(parts: list[PlacedComponent], x0: float, x1: float) -> float:
    """Longest stretch of [x0, x1] that no part, with COMPONENT_GAP_M kept each side of it, covers (computed here,
    independently of the placement code's own scan)."""
    edges = sorted((max(p.x_min - COMPONENT_GAP_M, x0), min(p.x_max + COMPONENT_GAP_M, x1)) for p in parts)
    room, cursor = 0.0, x0
    for lo, hi in edges:
        room = max(room, lo - cursor)
        cursor = max(cursor, hi)
    return max(room, x1 - cursor)


def test_invariant_cases_cover_every_enabled_layout(invariant_designs: dict) -> None:
    assert set(LAYOUT_CASES.values()) == set(ENABLED_LAYOUTS)
    for case, (layout, topology) in LAYOUT_CASES.items():
        sizing, _ = invariant_designs[case]
        assert (CASES[case].airframe_layout, sizing.airframe_topology) == (layout, topology)
    assert invariant_designs["g3"][1].ice_generator is not None  # the hybrid


def test_catalogue_has_internal_and_external_payloads() -> None:
    assert INTERNAL and EXTERNAL and len(INTERNAL) + len(EXTERNAL) == len(PAYLOADS)


@pytest.mark.parametrize("name", INTERNAL)
@pytest.mark.parametrize("case", INVARIANT_CASES)
def test_every_internal_catalogue_payload_fits(invariant_designs: dict, case: str, name: str) -> None:
    sizing, bom = _with_payload(invariant_designs[case], name)
    layout = _sized_layout(sizing, bom)
    item, hybrid = _placed(sizing, bom, layout)
    x0, x1 = _section(layout)
    assert item.is_internal and item.name == "payload"
    assert components.fits_section(item, layout), "radial"
    assert x0 <= item.x_min and item.x_max <= x1, f"axial: [{item.x_min:.4f}, {item.x_max:.4f}] in [{x0:.4f}, {x1:.4f}]"
    assert all(_x_clear(item, part) for part in hybrid), "x-clear of the hybrid stack"
    room: float = _longest_room_m([item, *hybrid], x0, x1)
    assert room + ROOM_TOL_M >= slider_run_m(sizing, bom), f"slider run {room:.4f} < {slider_run_m(sizing, bom):.4f}"


# the kit-eligible invariant cases (by DoD group). Task 17b re-pin (battery model): g2 and g2_vtail size under 25 kg on
# the sourced packs (g2_vtail 24.1 kg), Group 2, a group a kit covers; on their round pods they get no kit (Task 16), and
# their pod search gives the pod their parts need
KIT_CASES: Final[tuple[str, ...]] = ("g1", "g1_epp_hand", "g2", "g2_vtail")


def test_kit_cases_are_the_kit_eligible_ones(invariant_designs: dict) -> None:
    assert {c for c in INVARIANT_CASES if kit_eligible(invariant_designs[c][0])} == set(KIT_CASES)


@pytest.mark.parametrize("name", INTERNAL)
@pytest.mark.parametrize("case", KIT_CASES)
def test_kit_pod_search_answers_for_every_internal_payload(invariant_designs: dict, case: str, name: str) -> None:
    """The payload lengthens the pod; the kit pod search still gives a pod (a refusal is the kit's to report), never
    an exception: a wing station where a longer pusher pod leaves the boom no room is skipped, as balancing books it
    infeasible (build.py)."""
    sizing, bom = _with_payload(invariant_designs[case], name)
    assert kit_pod(sizing, bom).pod.width_m >= components.required_fuselage_diameter_m(sizing, bom)


STRETCHED_SAR_LENGTH_M: Final[float] = 0.40  # a constructed payload: g1_vtail's pod then outran its boom at 0.30


def test_pod_too_long_for_the_pusher_boom_does_not_fit_the_kit(invariant_designs: dict) -> None:
    """A pusher pod so long that even the default wing station leaves the boom ending ahead of its root is a pod the
    kit does not fit (balancing books such a station infeasible), not an exception."""
    sizing, base = invariant_designs["g1_epp_hand"]  # Task 13g: the hand-launched pusher, for g1_vtail
    stretched = _BY_NAME["Mini SAR"].model_copy(update={"length_m": STRETCHED_SAR_LENGTH_M})
    bom = base.model_copy(update={"payload": stretched, "payload_booked": None})
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    assert pod_fits_kit(sizing, bom, round_pod_for(sizing, bom, diameter), DEFAULT_FABRICATION) is False
    assert kit_pod(sizing, bom).pod.width_m >= diameter


def test_g3_is_crowded(invariant_designs: dict) -> None:
    """The hybrid case really crowds the section: its tank and generator stand in it."""
    sizing, bom = _with_payload(invariant_designs["g3"], "Mini SAR")
    layout = _sized_layout(sizing, bom)
    _, hybrid = _placed(sizing, bom, layout)
    x0, x1 = _section(layout)
    assert [p.name for p in hybrid] == ["fuel_tank", "generator"]
    assert all(x0 < p.x_max and p.x_min < x1 for p in hybrid)


def _fixed_parts(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout) -> list[PlacedComponent]:
    """The parts at fixed stations: cruise motor, a hybrid's stack, lift motors and the booms."""
    return [components.cruise_motor(bom, layout), *components.hybrid_parts(sizing, bom, layout, layout.wing.x_ac_m),
            *components.vtol_motors(bom, layout), *components.boom_obstacles(layout)]


# Task 11c: swapped into the Raptor g1 unsized, the 0.7 m SAR/GMTI pod on its chin seat (0.04 L from the nose) runs
# to x = 0.732 m in the 0.81 m pod and reaches the tail-boom root (from 0.728 m) by 4 mm. The chin seat is the Phase B
# seam (unchanged by Phase A); strict, so a Phase B seat that clears the boom turns it red.
# Task 13g: on g1_epp_hand, which took the V-tail case from g1_vtail, the same pod collides with a fixed part too (the
# run of 2026-12-26), the same Phase B seam.
UNSIZED_BOOM_REACH: Final[frozenset[tuple[str, str]]] = frozenset({("g1", "SAR/GMTI pod"),
                                                                   ("g1_epp_hand", "SAR/GMTI pod")})
UNSIZED_BOOM_REACH_REASON: Final[str] = ("the unsized 0.7 m SAR/GMTI pod on a G1's chin seat collides with a fixed "
                                         "part (on the Raptor g1 it reaches the tail-boom root by 4 mm; Phase B seam)")
EXTERNAL_PAIRS: Final[list] = [
    pytest.param(case, name, id=f"{case}-{name}" + ("-unsized-pod-reaches-the-boom-root"
                                                   if (case, name) in UNSIZED_BOOM_REACH else ""),
                 marks=[pytest.mark.xfail(strict=True, reason=UNSIZED_BOOM_REACH_REASON)]
                 if (case, name) in UNSIZED_BOOM_REACH else [])
    for case in INVARIANT_CASES for name in EXTERNAL]


@pytest.mark.parametrize("case, name", EXTERNAL_PAIRS)
def test_every_external_catalogue_payload_keeps_its_chin_seat(invariant_designs: dict, case: str, name: str) -> None:
    sizing, bom = _with_payload(invariant_designs[case], name)
    layout = _sized_layout(sizing, bom)
    item, _ = _placed(sizing, bom, layout)
    assert item == chin_payload(bom, layout)
    assert not item.is_internal
    assert components.count_collisions((item,), _fixed_parts(sizing, bom, layout)) == 0, "collides with a fixed part"


# ------------------------------------------- Task 11c round 1: the SAR/GMTI pod on the G1 sized for it ---
# Sized for the SAR/GMTI pod (12 kg, 400 W), the G1 mission is a 26.75 kg Group 3 series hybrid. Its chin seat (flush
# with the belly: the Phase B seam) puts the 0.25 m tall pod mostly inside the 0.326 m pod, across the fuel tank and
# the generator. The seat fix is Phase B; until then a run must report the collision, never build it silently.
SIZED_GMTI_STATION: Final[float] = 0.30


@pytest.fixture(scope="module")
def sized_gmti(catalog: Path, tmp_path_factory: pytest.TempPathFactory):
    from src.tools.aero_cad import build, cad_packer  # noqa: PLC0415
    from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: PLC0415

    req = CASES["g1"].model_copy(update={"payload_model": "SAR/GMTI pod", "payload_mass_kg": 12.0,
                                         "payload_power_w": 400.0})
    sizing = size_aircraft(req)
    bom = select_bom(catalog, component_needs(sizing, req))
    layout = build._Search(sizing, bom, analyse=None)._layout(SIZED_GMTI_STATION)  # type: ignore[arg-type]
    oml = _synthetic_oml(layout, tmp_path_factory.mktemp("gmti") / "oml.step")
    aero = _synthetic_aero(layout)
    return req, sizing, bom, aero, cad_packer.pack_layout(sizing, bom, aero, layout, oml)


@pytest.mark.xfail(strict=True, reason="the SAR/GMTI pod's chin seat on the 26.75 kg hybrid G1 sized for it crosses "
                                       "the fuel tank and generator (Phase B seam)")
def test_the_g1_sized_for_the_sar_gmti_pod_packs_without_collisions(sized_gmti) -> None:
    _, sizing, _, _, packing = sized_gmti
    assert sizing.dod_group == 3 and sizing.propulsion_type == "series_hybrid"
    assert packing.collision_count == 0


STAND_IN_INDUCED_DRAG_FACTOR = 0.05  # k in CD = CD0 + k CL^2, a typical value; the collisions gate does not read it


def test_the_g1_sized_for_the_sar_gmti_pod_reports_its_collisions(sized_gmti) -> None:
    """Never silent: the packing counts the chin seat's collisions, which fail the critic's collisions gate
    (`collision_count == 0`) and become a run warning."""
    from src import pipeline  # noqa: PLC0415
    from src.agent import critic  # noqa: PLC0415
    from src.schemas.state import CADArtifacts  # noqa: PLC0415

    req, sizing, bom, aero, packing = sized_gmti
    assert packing.collision_count > 0
    cad = CADArtifacts(oml_vsp3_path="a.vsp3", oml_step_path="b.step", assembly_step_path="c.step", x_cg_m=0.3,
                       static_margin=0.11, collision_count=packing.collision_count, as_built_mass_kg=sizing.mtow_kg,
                       ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0, ixz_kgm2=0.0)
    assert any(f"{packing.collision_count} interference(s)" in w for w in pipeline.design_warnings(sizing, None, cad))

    # the VSPAERO stand-in leaves the induced-drag factor unset, which only the L/D gate reads
    gate_aero = aero.model_copy(update={"induced_drag_factor": STAND_IN_INDUCED_DRAG_FACTOR})

    def collisions_gate(artifacts: CADArtifacts) -> critic.GateResult:
        gates = critic.evaluate_gates(req, sizing, bom, gate_aero, artifacts)
        return next(g for g in gates if g.name == "collisions_and_group")

    gate = collisions_gate(cad)
    assert not gate.passed and gate.detail.startswith(f"{packing.collision_count} collision(s)")
    assert collisions_gate(cad.model_copy(update={"collision_count": 0})).passed  # the collisions alone fail it
