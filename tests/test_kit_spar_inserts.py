"""Task 6d: bonded spar inserts and the EPP root sleeve in the kit: parts, cut list, build sheet, mass and warnings.

The overloaded kits (test stand-ins; no gust code):
- g1: saved g1 at Task 6b's `OVER` (n_limit 6.3, the V_C gust's n 6.227 rounded up), on the pod the kit's own pod
  search sizes at `OVER` (Task 6f2, ruling 2026-12-18; no constructed widening): on the default loads' pod (plates
  92 mm apart) the centreline overwrap no longer fits at 6.3 (106 mm, task6d-logs/probe-g1.log), so the search
  widens the pod to 182.7 mm (task6f2-logs/probe-pod-search.log). The spar is then the 6b plan: a 14x12 root with a
  12x10 insert through the socket, a 12x10 member with a 10x8 insert.
- g1_epp_hand stays a constructed case: its kit pod widened 20 %, with the carbon allowables scaled down so the
  deepest tube that fits the joint (18x16) is `EPP_OVERLOAD` x over its capacity there. The scaled allowables load
  the spar alone; no real load gives these overloads (raising n_limit also grows the centreline overwrap past this
  narrow pod's plates, task6d-logs/probe-epp.log, and at the x1.425 gust need the real sizing refuses the spar before
  any kit pod search runs, task6f2-logs/probe-epp-wider-pod.log), so the pod search cannot size this pod for them.
  At x1.15 the lightest spar is a 16x14 root with a 14x12 insert; at x1.01, with the insert layout refused, it is a
  16x14 sleeve over a 14x12 tube continuous from the centreline (the user's 2026-12-17 option A).
"""

import dataclasses
import functools
from contextlib import contextmanager
from pathlib import Path
from typing import Final, Iterator

import pytest

from src import pipeline
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.schemas.state import CADArtifacts
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.cad_packer import spar_insert_note
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.as_built.ledger import kit_ledger
from src.tools.database.matcher import select_bom
from src.tools.fabrication import epp_kit, spar_inserts
from src.tools.fabrication.build_kit import build_kit, clash_exempt, spar_tubes
from src.tools.fabrication.foam_parts import CHANNEL_ROLES
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit import Kit, TubePart, tube_solid
from src.tools.fabrication.spar_inserts import SparInsert
from src.tools.fabrication.tubes import NOMINAL_PIN, SparPlan, SparSegment
from src.tools.fabrication.kit_export import build_sheet_text
from src.tools.fabrication.kit_mass import _tube, kit_mass_kg
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m
from src.tools.fabrication.spar_inserts import UNVERIFIED_BOND_WARNING, insert_notes
from src.tools.fabrication.tubes import KitUnavailable, load_cases, tube_ratio
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.structures import spar_tube
from src.tools.structures.spar_tube import epp_wing_spar, wing_spar_mass_kg
from src.ui.examples import G1_EPP_HAND
from src.tools.sizing.pod_shape import PodShape
from tests.as_built_fixtures import cad, kit_sizing
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated
from tests.cad_helpers import _fitted_layout, _test_battery, real_components
from tests.reference_designs import SAVED_G1_PLAIN_ROOT_SCALE, saved_g1_at_root_scale, saved_kit_design
from tests.cad_helpers import _build
from tests.conftest import _kit_inputs

S: Final[FabricationSettings] = DEFAULT_FABRICATION
OVER: Final[FabricationSettings] = S.model_copy(update={"n_limit": 6.3})  # Task 6b's
EPP_POD_WIDENING: Final[float] = 1.2  # constructed (module docstring)
EPP_OVERLOAD: Final[float] = 1.15  # the plan's Task 6c OVER_EPP factor
EPP_SLEEVE_OVERLOAD: Final[float] = 1.01  # probed: the 16 mm sleeve builds here on the widened pod
STATION_LAYOUT: Final[float] = 0.30  # the tests' default wing station (`cad_helpers._fitted_layout`)
WING_SPAR_ROLES: Final[frozenset[str]] = frozenset({"spar", "spar_insert", "spar_sleeve", "socket"})
EXTENT_REL: Final[float] = 1e-9
MASS_AGREEMENT_REL: Final[float] = 2e-3  # the kit trims member ends at ribs and the socket rim (see the test)
CLASH_M3: Final[float] = 1e-12  # the kit tests' intersection threshold (`test_fabrication_fuselage`)
FOAM_CLASH_M3: Final[float] = 1e-9  # `test_foam_parts.INTERFERENCE_M3`: below this two solids only touch


def T(od_mm: int, id_mm: int) -> TubeStock:  # noqa: N802 (the 6b/6c tests' name)
    return TubeStock(od_m=od_mm / 1e3, id_m=id_mm / 1e3)


def _widened(sizing, bom, factor: float, with_propeller: bool) -> AircraftLayout:
    fitted = _fitted_layout(sizing, bom, with_propeller=with_propeller)
    diameter = fitted.fuselage_diameter_m * factor
    propeller = bom.cruise_propeller.diameter_m if with_propeller else 0.0
    return layout_from_sizing(sizing, STATION_LAYOUT,
                              PodShape.round_pod(diameter,
                                                 components.required_fuselage_length_m(sizing, bom, diameter)),
                              propeller_diameter_m=propeller)


@functools.cache
def _g1_layout(n_limit: float) -> AircraftLayout:
    """Saved g1 on the pod the kit pod search sizes at `n_limit` (`cad_helpers._fitted_layout`, at those settings)."""
    # master merge: the old saved g1 record (g1_custom since payload placement Task 11c), which this family was
    # calibrated on; saved g1 carries the Raptor, whose wing the V_C gust refuses at its own root
    _, sizing, bom = saved_kit_design("g1_custom")
    diameter = max(sizing.fuselage_diameter_m,
                   kit_fuselage_diameter_m(sizing, bom, S.model_copy(update={"n_limit": n_limit})))
    return layout_from_sizing(sizing, STATION_LAYOUT,
                              PodShape.round_pod(diameter,
                                                 components.required_fuselage_length_m(sizing, bom, diameter)))


def _g1_kit(settings: FabricationSettings) -> Kit:
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = _g1_layout(settings.n_limit)
    placed = real_components({"g1": (sizing, bom)}, "g1", layout)
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, settings)


@pytest.fixture(scope="module")
def g1_over() -> Kit:
    return _g1_kit(OVER)


@pytest.fixture(scope="module")
def g1_plain() -> Kit:
    """Task 17 group (d): under the V_C gust saved g1's kit takes inserts (12x10 root, 10x8 step), so the plain kit was
    g1 at its capacity levers' end (root x1.06: a plain 16x14 root, task17-logs/d/kit-records-probe.log). Master merge:
    on the NextVision Raptor (payload placement Task 11c) g1 at x1.06 takes inserts too (a 10x8 root pair), and saved
    g1 at x1.06 a step pair; saved g1 at root x1.09, the next critic root step, builds a 12x10 root with no insert
    (merge-logs/saved-kits-probe.log). A constructed test input."""
    designs = {"g1": saved_g1_at_root_scale(SAVED_G1_PLAIN_ROOT_SCALE)[1:]}
    return _build(designs, _kit_inputs(designs, "g1"), "g1")


@dataclasses.dataclass(frozen=True)
class EppInputs:
    sizing: object
    layout: AircraftLayout
    placed: tuple

    def settings(self, overload: float) -> FabricationSettings:
        """The carbon allowables scaled so the 18x16 root is `overload` x over its capacity at the joint."""
        wing = dataclasses.replace(epp_kit.kit_wing_spar_inputs(self.sizing, S),
                                   joint_y_m=epp_kit.layout_joint_y_m(self.layout))
        torsion = spar_tube._wing_torsion(wing, S)
        # Task 17: over every case the spar choice loads, the gust cases too (they stacked on top of the stand-in)
        cases = load_cases(wing.mtow_kg, wing.semi_span_m, wing.joint_y_m, None, torsion, S, gusts=torsion.gusts)
        scale = tube_ratio(T(18, 16), cases, S) / overload
        return S.model_copy(update={"sigma_allow_pa": S.sigma_allow_pa * scale,
                                    "carbon_shear_allow_pa": S.carbon_shear_allow_pa * scale})

    def kit(self, settings: FabricationSettings) -> Kit:
        return build_kit(self.sizing, self.layout, load_airfoil(self.layout.airfoil), self.placed, settings)


@pytest.fixture(scope="module")
def epp(catalog: Path) -> EppInputs:
    sizing = size_aircraft(G1_EPP_HAND, rated(G1_EPP_HAND_GUST_RATING_MS))  # Task 17: at its gust rating
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    layout = _widened(sizing, bom, EPP_POD_WIDENING, with_propeller=True)
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    return EppInputs(sizing, layout, (components.payload(bom, layout), components.cruise_motor(bom, layout), battery))


@pytest.fixture(scope="module")
def epp_over(epp: EppInputs) -> tuple[Kit, FabricationSettings]:
    settings = epp.settings(EPP_OVERLOAD)
    return epp.kit(settings), settings


@contextmanager
def _sleeve_only() -> Iterator[None]:
    """The EPP spar choice with its insert layout refused, so a root that fails plain is built as a sleeve."""
    real = spar_tube._members

    def no_inserts(search: object, root: TubeStock, layout: str) -> tuple:
        if layout == "inserts":
            raise KitUnavailable("insert layout refused by the test")
        return real(search, root, layout)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(spar_tube, "_members", no_inserts)
        epp_wing_spar.cache_clear()
        try:
            yield
        finally:
            epp_wing_spar.cache_clear()


@pytest.fixture(scope="module")
def epp_sleeve(epp: EppInputs) -> tuple[Kit, FabricationSettings]:
    settings = epp.settings(EPP_SLEEVE_OVERLOAD)
    with _sleeve_only():
        return epp.kit(settings), settings


def _tubes(kit: Kit, role: str) -> dict[str, TubePart]:
    return {t.label: t for t in kit.tubes if t.role == role}


def _y_extent(tube: TubePart) -> tuple[float, float]:
    """The tube's span stations |y| at its two ends (it runs along its own axis from `start_m`)."""
    y0 = abs(tube.start_m[1])
    return y0, y0 + tube.length_m * abs(tube.axis[1])


def _cut_lengths(kit: Kit) -> dict[tuple[int, int], float]:
    """Each insert's cut length (the right side's; the left is its mirror), by (member, insert) index; a sleeve's
    first "insert" is the sleeve itself."""
    tubes = {t.label: t for t in kit.tubes}
    return {(k, j): tubes["SP-R1" if seg.sleeved and j == 0 else f"SP-R{k + 1}-I{j + 1}"].length_m
            for k, seg in enumerate(kit.spar.segments) for j in range(len(seg.inserts))}


def _without(kit: Kit, roles: frozenset[str]) -> Kit:
    return dataclasses.replace(kit, tubes=tuple(t for t in kit.tubes if t.role not in roles))


# ------------------------------------------------------------------------------------- g1 inserts ---
def test_kit_lists_the_insert_tubes(g1_over: Kit) -> None:
    inserts, tubes = _tubes(g1_over, "spar_insert"), {t.label: t for t in g1_over.tubes}
    planned = {(k, j): insert for k, seg in enumerate(g1_over.spar.segments) for j, insert in enumerate(seg.inserts)}
    assert set(planned) == {(0, 0), (1, 0)}  # 14x12 root with a 12x10 insert, 12x10 member with a 10x8 insert
    assert set(inserts) == {f"SP-{side}{k + 1}-I{j + 1}" for side in "LR" for k, j in planned}
    for (k, j), insert in planned.items():
        for side in "LR":
            tube, host = inserts[f"SP-{side}{k + 1}-I{j + 1}"], tubes[f"SP-{side}{k + 1}"]
            assert tube.tube == insert.tube
            assert tube.start_m == host.start_m  # from its host's cut root end (review C4)
            assert _y_extent(tube)[1] == pytest.approx(insert.y_end_m, rel=EXTENT_REL)  # to its planned end
    assert inserts["SP-R1-I1"].tube == T(12, 10) and inserts["SP-R2-I1"].tube == T(10, 8)
    assert _y_extent(inserts["SP-R1-I1"])[0] == 0.0  # from the centreline, through the socket


def test_kit_mass_counts_the_inserts(g1_over: Kit) -> None:
    inserts = list(_tubes(g1_over, "spar_insert").values())
    insert_kg = sum(_tube(t, OVER).mass_kg for t in inserts)
    stripped = _without(g1_over, frozenset({"spar_insert"}))
    # glue/hardware is a fraction of the structure, inserts included
    expected = insert_kg * (1.0 + OVER.glue_fraction)
    assert kit_mass_kg(g1_over, OVER) - kit_mass_kg(stripped, OVER) == pytest.approx(expected, rel=1e-9)
    assert insert_kg > 0.0


def test_the_as_built_ledger_books_the_inserts_under_the_wing(g1_over: Kit) -> None:
    insert_kg = sum(_tube(t, OVER).mass_kg for t in _tubes(g1_over, "spar_insert").values())
    stripped = _without(g1_over, frozenset({"spar_insert"}))
    wing = kit_ledger(g1_over, 0.0, 0.0, OVER)["wing"] - kit_ledger(stripped, 0.0, 0.0, OVER)["wing"]
    assert wing == pytest.approx(insert_kg, rel=1e-9)


def test_the_as_built_ledger_books_the_sleeve_under_the_wing(epp_sleeve: tuple[Kit, FabricationSettings]) -> None:
    kit, settings = epp_sleeve
    sleeve_kg = sum(_tube(t, settings).mass_kg for t in _tubes(kit, "spar_sleeve").values())
    stripped = _without(kit, frozenset({"spar_sleeve"}))
    wing = kit_ledger(kit, 0.0, 0.0, settings)["wing"] - kit_ledger(stripped, 0.0, 0.0, settings)["wing"]
    assert sleeve_kg > 0.0 and wing == pytest.approx(sleeve_kg, rel=1e-9)


def test_build_sheet_tells_the_builder_to_bond_the_insert(g1_over: Kit) -> None:
    sheet = build_sheet_text(g1_over, OVER, {})
    cut = _tubes(g1_over, "spar_insert")["SP-R1-I1"].length_m
    line = (f"Bond the 12x10 mm inserts SP-L1-I1 / SP-R1-I1 inside SP-L1 / SP-R1 from the root end to "
            f"{cut * 1e3:.0f} mm (full-length epoxy) before the member goes in; they carry "
            f"part of the root bending")
    assert line in sheet
    assert "Bond the 10x8 mm inserts SP-L2-I1 / SP-R2-I1 inside SP-L2 / SP-R2" in sheet
    assert "| SP-R1-I1 | spar_insert |" in sheet  # the parts list names the role


def test_one_build_sheet_line_per_insert_size() -> None:
    """Two members with 10x8 inserts (a constructed plan) share one line naming both placements."""
    first = SparSegment(T(12, 10), 0.05, 0.20, (SparInsert(T(10, 8), 0.0, 0.10, 0.08),))
    second = SparSegment(T(12, 10), 0.20, 0.40, (SparInsert(T(10, 8), 0.164, 0.30, 0.25),))
    plan = SparPlan((first, second), T(14, 12), 0.05, 0.05, 0.0, NOMINAL_PIN)
    assert insert_notes(plan) == (
        "Bond the 10x8 mm inserts SP-L1-I1 / SP-R1-I1 inside SP-L1 / SP-R1 from the root end to 100 mm, and "
        "SP-L2-I1 / SP-R2-I1 inside SP-L2 / SP-R2 from the root end to 136 mm (full-length epoxy) before the members "
        "go in; they carry part of the root bending and the bending at the step at y = 200 mm.",)


def _trimmed_at_the_first_step(spar: SparPlan, past_m: float) -> SparPlan:
    """The plan with a rib `past_m` outboard of the first step, so the kit trims member 1's end for the rib."""
    step = spar.segments[0].y_end_m
    return dataclasses.replace(spar, rib_stations_m=tuple(sorted({*spar.rib_stations_m, step + past_m})))


def test_inserts_sit_against_the_rib_trimmed_member_ends(g1_over: Kit) -> None:
    """Review C4: member 2 is cut from member 1's trimmed end less its overlap; its insert starts there too, and the
    build sheet's length is the cut length."""
    spar = _trimmed_at_the_first_step(g1_over.spar, 1e-3)
    tubes = {t.label: t for t in spar_tubes(_g1_layout(OVER.n_limit), spar, OVER)}
    assert _y_extent(tubes["SP-R1"])[1] < spar.segments[0].y_end_m - 1e-4  # the rib trimmed member 1
    for side in "LR":
        insert, host = tubes[f"SP-{side}2-I1"], tubes[f"SP-{side}2"]
        assert insert.start_m == pytest.approx(host.start_m, abs=1e-12)
    cut_mm = tubes["SP-R2-I1"].length_m * 1e3
    assert f"inside SP-L2 / SP-R2 from the root end to {cut_mm:.0f} mm" in insert_notes(spar, cut_lengths={
        (k, j): tubes[f"SP-R{k + 1}-I{j + 1}"].length_m for k, j in ((0, 0), (1, 0))})[1]


def test_an_insert_reaching_a_trimmed_overlap_is_refused(g1_over: Kit) -> None:
    """The root insert ends exactly at the next member's planned overlap (rule 7's limit); the rib trim moves that
    overlap inboard, so the kit refuses rather than cut two tubes into one bore."""
    spar = _trimmed_at_the_first_step(g1_over.spar, 1e-3)
    root = spar.segments[0]
    limit = root.y_end_m - OVER.min_insertion_diameters * spar.segments[1].tube.od_m
    stretched = dataclasses.replace(root, inserts=(dataclasses.replace(root.inserts[0], y_end_m=limit),))
    spar = dataclasses.replace(spar, segments=(stretched, *spar.segments[1:]))
    with pytest.raises(KitUnavailable, match="SP-R1-I1 reaches into SP-R2's overlap"):
        spar_tubes(_g1_layout(OVER.n_limit), spar, OVER)


def test_the_kit_carries_its_insert_notes_in_order(g1_over: Kit) -> None:
    notes = insert_notes(g1_over.spar, cut_lengths=_cut_lengths(g1_over))
    assert g1_over.spar_insert_notes == notes
    assert notes[0].startswith("Bond the 12x10 mm inserts") and notes[1].startswith("Bond the 10x8 mm inserts")
    assert UNVERIFIED_BOND_WARNING not in notes  # the bond strength is sourced (DP460, Task 6a)
    assert all(note in g1_over.notes for note in notes)


def _clashes(kit: Kit) -> list[tuple[str, str]]:
    """Wing spar tube pairs that share volume and are not exempt (`clash_exempt`)."""
    spar = [t for t in kit.tubes if t.role in WING_SPAR_ROLES]
    found = []
    for i, a in enumerate(spar):
        for b in spar[i + 1:]:
            if not clash_exempt(a, b, kit.spar):
                common = tube_solid(a).intersect(tube_solid(b))
                pieces = common if isinstance(common, list) else ([] if common is None else [common])
                if sum(p.volume for p in pieces) >= CLASH_M3:
                    found.append((a.label, b.label))
    return found


def test_clash_exempt_is_the_mitre_and_an_insert_in_its_host(g1_over: Kit) -> None:
    tubes, spar = {t.label: t for t in g1_over.tubes}, g1_over.spar
    assert clash_exempt(tubes["SP-L1"], tubes["SP-L1-I1"], spar)
    assert clash_exempt(tubes["SP-R2-I1"], tubes["SP-R2"], spar)
    assert clash_exempt(tubes["SP-R1-I1"], tubes["SP-L1-I1"], spar)  # the root inserts meet in the centreline mitre
    assert clash_exempt(tubes["SK-R"], tubes["SP-L1"], spar)  # opposite sides: the mitre
    assert not clash_exempt(tubes["SK-R"], tubes["SP-R1"], spar)  # same side: flush, never exempt
    assert not clash_exempt(tubes["SP-R1-I1"], tubes["SP-R2"], spar)
    assert not clash_exempt(tubes["SP-L1-I1"], tubes["PN-L"], spar)


@pytest.mark.parametrize("case", ["g1_over", "epp_over", "epp_sleeve"])
def test_inserts_do_not_count_as_clashes(case: str, request: pytest.FixtureRequest) -> None:
    fixture = request.getfixturevalue(case)
    kit = fixture if isinstance(fixture, Kit) else fixture[0]
    assert _clashes(kit) == []


def _oversized(kit: Kit, label: str, tube: TubeStock) -> Kit:
    return dataclasses.replace(kit, tubes=tuple(dataclasses.replace(t, tube=tube) if t.label == label else t
                                                for t in kit.tubes))


def test_a_same_side_oversize_is_caught(epp_sleeve: tuple[Kit, FabricationSettings]) -> None:
    """Same-side pairs are never exempt: a continuous tube too big for its sleeve, or a sleeve too big for its
    socket, is a clash (review B)."""
    kit, _ = epp_sleeve
    tubes = {t.label: t for t in kit.tubes}
    sleeve, socket = tubes["SP-R1"].tube, tubes["SK-R"].tube
    assert ("SP-R1", "SP-R2") in _clashes(_oversized(kit, "SP-R2", TubeStock(od_m=sleeve.id_m + 1e-3, id_m=0.012)))
    assert ("SP-R1", "SK-R") in _clashes(_oversized(kit, "SP-R1", TubeStock(od_m=socket.id_m + 1e-3,
                                                                           id_m=sleeve.id_m)))
    assert not clash_exempt(tubes["SP-R1"], tubes["SP-R2"], kit.spar)
    assert clash_exempt(tubes["SP-R2"], tubes["SP-L2"], kit.spar)  # the two continuous tubes meet in the mitre


def _hand_tube(label: str, od_mm: int, id_mm: int) -> TubePart:
    return TubePart(label, "spar_insert" if "-I" in label else "spar", T(od_mm, id_mm), 0.1, (0.0, 0.05, 0.0),
                    (0.0, 1.0, 0.0))


def test_a_sleeved_roots_second_insert_sits_in_the_continuous_tube() -> None:
    sleeve = SparSegment(T(18, 16), 0.055, 0.15, (SparInsert(T(16, 14), 0.0, 0.15, 0.1),
                                                  SparInsert(T(14, 12), 0.0, 0.15, 0.1)), sleeved=True)
    plan = SparPlan((sleeve, SparSegment(T(16, 14), 0.15, 0.35)), T(20, 18), 0.055, 0.055, 0.0, NOMINAL_PIN)
    inner = _hand_tube("SP-R1-I2", 14, 12)
    assert clash_exempt(inner, _hand_tube("SP-R2", 16, 14), plan)
    assert not clash_exempt(inner, _hand_tube("SP-R1", 18, 16), plan)


def test_a_kit_without_inserts_is_unchanged(g1_plain: Kit) -> None:
    assert not [t for t in g1_plain.tubes if t.role in ("spar_insert", "spar_sleeve")]
    assert g1_plain.spar_insert_notes == () and spar_insert_note(g1_plain) is None
    labels = [t.label for t in g1_plain.tubes if t.role == "spar"]
    assert labels == [f"SP-{side}{k + 1}" for side in "RL" for k in range(len(g1_plain.spar.segments))]
    # before Task 6d (07e5be4) build_kit's notes were the boom-end wiring and V-tail tail-cone notes only, and g1 (a
    # nose tractor with a conventional tail) carries neither (`git show 07e5be4:src/tools/fabrication/build_kit.py`,
    # the `notes = ...` line in `build_kit`)
    assert g1_plain.notes[1:] == ()  # the first is the side plates' (pod-boom plan, Task 7b)


# -------------------------------------------------------------------------------------- warnings ---
def test_cad_carries_the_joined_insert_notes(g1_over: Kit) -> None:
    assert spar_insert_note(g1_over) == "; ".join(g1_over.spar_insert_notes)


def test_unverified_bond_warning_reaches_the_run_warnings(g1_over: Kit, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spar_inserts, "EPOXY_LAP_SHEAR_SOURCED", False)
    notes = insert_notes(g1_over.spar)
    assert notes[-1] == UNVERIFIED_BOND_WARNING
    built = cad(as_built=10.0, spar_insert_note="; ".join(notes))
    warnings = pipeline.design_warnings(kit_sizing(10.0), None, built)
    assert [w for w in warnings if UNVERIFIED_BOND_WARNING in w] == [f"Wing spar inserts: {'; '.join(notes)}"]


def test_a_sourced_bond_adds_no_run_warning(g1_over: Kit) -> None:
    built = cad(as_built=10.0, spar_insert_note=spar_insert_note(g1_over))
    assert not [w for w in pipeline.design_warnings(kit_sizing(10.0), None, built) if "Wing spar inserts" in w]


def test_a_tight_insertion_reaches_the_run_warnings() -> None:
    note = ("spar root: a 16x14 mm tube continuous from the centreline with a bonded 18x16 mm sleeve to y = 150 mm: "
            "insertion 55 mm of 54 mm needed (tight)")
    warnings = pipeline.design_warnings(kit_sizing(10.0), None, cad(as_built=10.0, spar_insert_note=note))
    assert f"Wing spar inserts: {note}" in warnings


def test_old_cad_records_load_without_the_note() -> None:
    record = cad(as_built=10.0).model_dump()
    record.pop("spar_insert_note", None)
    assert CADArtifacts.model_validate(record).spar_insert_note is None


# ------------------------------------------------------------------------------------ the EPP kits ---
def test_epp_kit_at_overload_cuts_its_insert(epp_over: tuple[Kit, FabricationSettings]) -> None:
    kit, settings = epp_over
    root = kit.spar.segments[0]
    assert (root.tube, tuple(i.tube for i in root.inserts), root.sleeved) == (T(16, 14), (T(14, 12),), False)
    inserts = _tubes(kit, "spar_insert")
    assert set(inserts) == {"SP-L1-I1", "SP-R1-I1"}
    start, end = _y_extent(inserts["SP-R1-I1"])
    assert (start, end) == (0.0, pytest.approx(root.inserts[0].y_end_m, rel=EXTENT_REL))
    wing_note = spar_tube.spar_insert_notes(kit.spar, settings)
    assert kit.spar_insert_notes == (*insert_notes(kit.spar, cut_lengths=_cut_lengths(kit)), *wing_note)
    assert wing_note[0].startswith("spar root 16 mm with a bonded 14x12 mm insert: insertion ")


def test_sleeved_epp_root_cuts_one_continuous_tube(epp_sleeve: tuple[Kit, FabricationSettings]) -> None:
    """Decision 2026-12-17: the 14x12 tube runs from the centreline through the old step in one piece (member 2's
    label, no R18 overlap) and the 16x14 sleeve is bonded over it from the centreline to its own end."""
    kit, _ = epp_sleeve
    sleeve, continuous = kit.spar.segments[:2]
    assert sleeve.sleeved and (sleeve.tube, sleeve.inserts[0].tube, continuous.tube) == (T(16, 14), T(14, 12),
                                                                                         T(14, 12))
    tubes = {t.label: t for t in kit.tubes}
    for side in "LR":
        assert tubes[f"SP-{side}1"].role == "spar_sleeve" and tubes[f"SP-{side}2"].role == "spar"
        assert _y_extent(tubes[f"SP-{side}1"]) == (0.0, pytest.approx(sleeve.y_end_m, rel=EXTENT_REL))
        assert _y_extent(tubes[f"SP-{side}2"]) == (0.0, pytest.approx(continuous.y_end_m, rel=EXTENT_REL))
        assert not clash_exempt(tubes[f"SP-{side}1"], tubes[f"SP-{side}2"], kit.spar)  # same side: flush, checked
    assert not _tubes(kit, "spar_insert")  # the sleeve's only "insert" is the continuous tube itself
    assert clash_exempt(tubes["SP-R2"], tubes["SP-L2"], kit.spar)  # both continuous tubes meet in the mitre


def test_sleeved_epp_build_sheet(epp_sleeve: tuple[Kit, FabricationSettings]) -> None:
    kit, settings = epp_sleeve
    sleeve = kit.spar.segments[0]
    cut = next(t for t in kit.tubes if t.label == "SP-R1").length_m
    bond = (f"Bond the 16x14 mm sleeves SP-L1 / SP-R1 over SP-L2 / SP-R2 from the root end to "
            f"{cut * 1e3:.0f} mm (full-length epoxy) before the spar goes in; they carry part of the root "
            f"bending")
    sheet = build_sheet_text(kit, settings, {})
    assert bond in sheet
    assert ("spar root: a 14x12 mm tube continuous from the centreline with a bonded 16x14 mm sleeve to "
            f"y = {sleeve.y_end_m * 1e3:.0f} mm: insertion ") in sheet
    assert "| SP-R1 | spar_sleeve |" in sheet


def test_the_foam_is_relieved_for_the_sleeve(epp_sleeve: tuple[Kit, FabricationSettings]) -> None:
    kit, _ = epp_sleeve
    assert "spar_sleeve" in CHANNEL_ROLES
    sleeve = tube_solid(next(t for t in kit.tubes if t.label == "SP-R1"))
    for panel in (f for f in kit.foam if f.label.startswith("FP-WR")):
        common = panel.solid.intersect(sleeve)
        pieces = common if isinstance(common, list) else ([] if common is None else [common])
        assert sum(p.volume for p in pieces) < FOAM_CLASH_M3, panel.label


@pytest.mark.parametrize("case", ["g1_over", "epp_over", "epp_sleeve"])
def test_every_kit_path_agrees_with_the_sizing_spar_mass(case: str, request: pytest.FixtureRequest) -> None:
    """The kit's wing spar tubes (members, inserts, sleeve, sockets), measured over their span stations, weigh what
    sizing books for the same plan (`wing_spar_mass_kg`): a continuous tube through a sleeve is cut and booked once,
    with no R18 overlap. What remains is the kit's own trims (member ends clear of the next rib, the socket's rim
    clear of the skin joint) and the 3D overlap, well inside MASS_AGREEMENT_REL; a double-booked overlap or a missing
    insert is not."""
    fixture = request.getfixturevalue(case)
    kit, settings = (fixture, OVER) if isinstance(fixture, Kit) else fixture
    booked = wing_spar_mass_kg(kit.spar, settings)
    spar = [t for t in kit.tubes if t.role in WING_SPAR_ROLES]
    by_span = sum(t.tube.area_m2 * (_y_extent(t)[1] - _y_extent(t)[0]) for t in spar) * settings.carbon_density_kg_m3
    assert by_span == pytest.approx(booked, rel=MASS_AGREEMENT_REL)
    # what the as-built closure books: the kit's mass items, cut along the spar's leaning line
    assert sum(_tube(t, settings).mass_kg for t in spar) == pytest.approx(booked, rel=MASS_AGREEMENT_REL)
