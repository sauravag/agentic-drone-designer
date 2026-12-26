"""A longer pod when the balance needs one (pod and boom plan Task 13b, ruling 15): when the CAD balance search ends
without a balanced wing station that also builds its kit, a flat pod is lengthened once, at most x1.25, and the search
runs again; the arm is not touched. Fake analyser and packings, as `test_balance_kit_search`; the re-run's floor on the
real sizing of g1."""

from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Optional

import pytest

pytest.importorskip("build123d")

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad import build  # noqa: E402
from src.tools.aero_cad.pod_length import (FULL_SECTION_END, POD_LENGTH_RETRIES, POD_LENGTH_RETRY_CAP,  # noqa: E402
                                           longer_pod_m, pod_length_ask)
from src.tools.clearances import COMPONENT_GAP_M  # noqa: E402
from src.tools.sizing.layouts import tail_boom_root_m  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.closure import ClosedDesign  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.electrical.placement import BATTERY_NAME  # noqa: E402
from src.tools.fabrication.flat_box import WingBoxOffSection  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import built_pod, sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

POD = PodShape.flat(0.111, 0.106, 0.687, 0.06)
BAND = SimpleNamespace(minimum=0.08, maximum=0.14, target=0.11)
MAC_M, MASS_KG, BATTERY_KG = 0.2, 3.6, 1.2
FIRST_STATION = 0.30
KIT_GROUP, SHELL_GROUP = 1, 3


# ----------------------------------------------------------------------------------------------- the rule ---
ROOT_CHORD_M, BATTERY_LONG_M = 0.25, 0.184


def _design(station: float, margin: float, has_kit: bool = False, refusal: Optional[KitUnavailable] = None,
            length_m: float = POD.length_m, behind_m: Optional[float] = None) -> SimpleNamespace:
    """A searched station on a pod `length_m` long: its margin, its kit or why there is none. The battery stands ahead
    of the wing box (its aft end 20 mm ahead of the leading edge), or `behind_m` behind the leading edge."""
    balanced = BAND.minimum <= margin <= BAND.maximum
    x_le = station * length_m
    start = x_le - 0.020 - BATTERY_LONG_M if behind_m is None else x_le + behind_m
    battery = SimpleNamespace(name=BATTERY_NAME, mass_kg=BATTERY_KG, x_min=start, x_max=start + BATTERY_LONG_M,
                              is_internal=True,
                              center_m=(start + 0.5 * BATTERY_LONG_M, 0.0, 0.0))
    packing = SimpleNamespace(static_margin=margin, band=BAND, is_balanced=balanced, interference_count=0,
                              kit=object() if has_kit else None, kit_refusal=refusal, components=(battery,),
                              mass=SimpleNamespace(mass_kg=MASS_KG), clearance=SimpleNamespace(strikes=False))
    wing = SimpleNamespace(x_le_root_m=x_le, mac_m=MAC_M, root_chord_m=ROOT_CHORD_M)
    pod = PodShape(POD.width_m, POD.height_m, POD.corner_radius_m, length_m, POD.nose_length_m)
    layout = SimpleNamespace(wing_station=station, wing=wing, fuselage_length_m=length_m, pod=pod)
    return SimpleNamespace(layout=layout, packing=packing)


def _off_section(station: float, behind_le_m: float, length_m: float = POD.length_m) -> WingBoxOffSection:
    return WingBoxOffSection("the wing box does not stand on the pod's full section",
                             aft_m=station * length_m + behind_le_m, section_end_m=FULL_SECTION_END * length_m)


def test_the_retry_is_once_and_at_most_a_quarter_longer() -> None:
    assert POD_LENGTH_RETRIES == 1 and POD_LENGTH_RETRY_CAP == 1.25 and FULL_SECTION_END == 0.80


def test_a_wing_box_that_runs_into_the_tail_cone_gets_the_length_it_misses() -> None:
    # Arrange: balanced at 0.39 and at 0.45, each kit refused for a box ending 313 mm behind the root's leading edge
    designs = [_design(0.45, BAND.target, refusal=_off_section(0.45, 0.313)),
               _design(0.39, BAND.target, refusal=_off_section(0.39, 0.313)), None]
    # Act
    found = longer_pod_m(designs, POD)  # type: ignore[arg-type]
    # Assert: at the foremost such station, 0.313 / (0.80 - 0.39) = 763 mm
    assert found is not None
    length_m, reason = found
    assert length_m == pytest.approx(0.313 / (0.80 - 0.39))
    assert reason.startswith("pod lengthened from 687 to 763 mm: the long tail puts the wing where its side plates "
                             "would run into the tail cone"), reason


def test_a_design_that_balances_nowhere_gets_its_cg_shortfall() -> None:
    # Arrange: below the band at 0.35 and 0.40, above it at 0.45
    designs = [_design(0.35, -0.10, has_kit=True), _design(0.40, 0.05, has_kit=True), _design(0.45, 0.20, True)]
    # Act
    found = longer_pod_m(designs, POD)  # type: ignore[arg-type]
    # Assert: from 0.40, (0.11 - 0.05) x 0.2 m = 12 mm of CG, x 3.6 / 1.2 = 36 mm of pod
    assert found is not None and found[0] == pytest.approx(POD.length_m + 0.012 * MASS_KG / BATTERY_KG)
    assert found[1].startswith("pod lengthened from 687 to 723 mm: "), found[1]
    assert "12 mm" in found[1] and "1.200 of 3.600 kg" in found[1]


def test_a_shortfall_past_the_cap_gets_the_cap() -> None:
    found = longer_pod_m([_design(0.40, -0.30, has_kit=True)], POD)  # type: ignore[arg-type]
    assert found is not None and found[0] == pytest.approx(POD_LENGTH_RETRY_CAP * POD.length_m)
    assert "(the most, x1.25)" in found[1]


def test_the_cap_is_on_the_kit_pods_own_length_not_on_a_floor_already_lengthened() -> None:
    # a re-run's search already flies a pod 1.2 x the kit pod's: at most 1.25 x the kit pod's, never 1.25 x 1.2
    floored = 1.2 * POD.length_m
    found = longer_pod_m([_design(0.40, -0.30, has_kit=True, length_m=floored)], POD)  # type: ignore[arg-type]
    assert found is not None and found[0] == pytest.approx(POD_LENGTH_RETRY_CAP * POD.length_m)
    assert longer_pod_m([_design(0.40, -0.30, has_kit=True, length_m=1.25 * POD.length_m)], POD) is None


def test_a_balanced_design_with_a_kit_asks_for_no_longer_pod() -> None:
    designs = [_design(0.40, -0.30, has_kit=True), _design(0.45, BAND.target, has_kit=True)]
    assert longer_pod_m(designs, POD) is None  # type: ignore[arg-type]


def test_a_centre_of_gravity_forward_of_the_band_everywhere_asks_for_none() -> None:
    # a longer pod moves the wing aft of the nose's parts: it cures a centre of gravity too far aft only
    assert longer_pod_m([_design(0.30, 0.20, True), _design(0.40, 0.30, True)], POD) is None  # type: ignore[arg-type]


# ------------------------------------------------------------- the third case: a slot behind the wing box ---
VTAIL_POD = PodShape(POD.width_m, POD.height_m, POD.corner_radius_m, 0.801, POD.nose_length_m)
BEHIND_M = 0.100  # the battery's front behind the wing's leading edge: past the spar, at the wing box's aft former


def _vtail_like(length_m: float = VTAIL_POD.length_m) -> list[SimpleNamespace]:
    """g1_vtail on 801 mm (OpenVSP, 2026-12-26): too far aft at 0.35 and 0.40 with the battery behind the wing box,
    no slot at 0.45 and 0.50, balanced at 0.55 without a kit."""
    return [_design(0.35, -0.137, True, length_m=length_m, behind_m=BEHIND_M),
            _design(0.40, -0.017, True, length_m=length_m, behind_m=BEHIND_M),
            _design(0.55, 0.123, refusal=KitUnavailable("BM-C1 crossed"), length_m=length_m, behind_m=BEHIND_M)]


def _slot_length_m(station: float, slot_m: float) -> float:
    """The pod length at which the tail boom's start (`tail_boom_root_m`, 0.80 x L less the mount) is `slot_m` behind
    the wing's leading edge at `station`."""
    mount_m = FULL_SECTION_END * VTAIL_POD.length_m - tail_boom_root_m(VTAIL_POD)
    return (slot_m + mount_m) / (FULL_SECTION_END - station)


def test_a_battery_behind_the_box_with_no_slot_where_it_would_balance_gets_the_slot_length() -> None:
    # Arrange
    designs = _vtail_like()
    # Act
    found = longer_pod_m(designs, VTAIL_POD, no_slot=(0.45, 0.50))  # type: ignore[arg-type]
    # Assert: the margin climbs 2.4 per unit of station, so it reaches the band's minimum at 0.40 + 0.097 / 2.4; the
    # battery needs its front's place behind the leading edge, its length and a component gap before the boom
    balances_at = 0.40 + (BAND.minimum + 0.017) / ((-0.017 + 0.137) / 0.05)
    slot = BEHIND_M + BATTERY_LONG_M + COMPONENT_GAP_M
    assert found is not None and found[0] == pytest.approx(_slot_length_m(balances_at, slot))
    assert found[1].startswith(f"pod lengthened from 801 to {found[0] * 1e3:.0f} mm: the battery needs room behind "
                               "the wing box at the station where the aircraft balances"), found[1]


def test_the_slot_length_is_capped_too() -> None:
    designs = [_design(0.45, -0.20, True, length_m=0.801, behind_m=BEHIND_M),
               _design(0.50, -0.10, True, length_m=0.801, behind_m=BEHIND_M)]
    found = longer_pod_m(designs, VTAIL_POD, no_slot=(0.55, 0.60))  # type: ignore[arg-type]
    assert found is not None and found[0] == pytest.approx(POD_LENGTH_RETRY_CAP * 0.801)
    assert "(the most, x1.25)" in found[1]


def test_a_battery_behind_the_box_with_a_slot_everywhere_is_not_lengthened_and_says_why() -> None:
    # the shortfall rule lets the battery slide forward into the added length: behind the box it cannot
    designs = [_design(0.35, -0.137, True, length_m=0.801, behind_m=BEHIND_M),
               _design(0.40, -0.017, True, length_m=0.801, behind_m=BEHIND_M)]
    ask = pod_length_ask(designs, VTAIL_POD)  # type: ignore[arg-type]
    assert ask.length_m is None and longer_pod_m(designs, VTAIL_POD) is None  # type: ignore[arg-type]
    assert ask.reason is not None and "behind the wing box" in ask.reason and "does not apply" in ask.reason


def test_a_battery_ahead_of_the_box_still_gets_the_shortfall_rule() -> None:
    designs = [_design(0.35, -0.137, True, length_m=0.801), _design(0.40, -0.017, True, length_m=0.801)]
    found = longer_pod_m(designs, VTAIL_POD, no_slot=(0.45, 0.50))  # type: ignore[arg-type]
    assert found is not None and "brings it there from" in found[1] and "room behind" not in found[1]


# ------------------------------------------------------------------------------------------ in the search ---
Packer = Callable[[float, float], SimpleNamespace]  # (station, pod length) -> a searched station


def _layout(station: float, pod: PodShape) -> SimpleNamespace:
    wing = SimpleNamespace(x_le_root_m=station * pod.length_m, root_chord_m=0.2 * pod.length_m, mac_m=MAC_M)
    return SimpleNamespace(wing_station=round(station, 6), wing=wing, fuselage_length_m=pod.length_m, pod=pod)


def _search(monkeypatch: pytest.MonkeyPatch, group: int, pack: Packer,
            pod: PodShape = POD) -> tuple[build.BalancedDesign, list[tuple[float, float]]]:
    """Balance a fake design on `pod`; returns the design and every (station, pod length) packed."""
    packed: list[tuple[float, float]] = []

    def packing(_s: object, _b: object, _a: object, layout: SimpleNamespace, *_r: object) -> SimpleNamespace:
        packed.append((layout.wing_station, layout.fuselage_length_m))
        return pack(layout.wing_station, layout.fuselage_length_m).packing
    monkeypatch.setattr(build, "with_bom_propeller", lambda layout, _bom: layout)
    monkeypatch.setattr(build, "kit_pod", lambda *_, **__: KitPod(pod))
    monkeypatch.setattr(build, "layout_from_sizing", lambda _s, station, at, **_k: _layout(station, at))
    monkeypatch.setattr(build, "pack_layout", packing)
    sizing = SimpleNamespace(dod_group=group, fuselage_diameter_m=0.1, kit_pod_anchor_m=None, built_pod=None,
                             built_pod_diameter_m=None, built_pod_length_m=None)
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))
    design = build.balance_design(sizing, bom, lambda _: build.OmlAnalysis(None, Path("a.vsp3"), Path("a.step")),
                                  wing_station=FIRST_STATION)  # type: ignore[arg-type]
    return design, packed


def _lengths(packed: list[tuple[float, float]]) -> list[float]:
    return sorted({round(length, 6) for _, length in packed})


def test_a_balanced_design_with_a_kit_never_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    design, packed = _search(monkeypatch, KIT_GROUP, lambda station, length: _design(station, BAND.target, True))
    assert design.packing.kit is not None and design.pod_length_note is None
    assert design.total_iterations == 1 and _lengths(packed) == [POD.length_m]


def test_a_balanced_station_without_a_kit_is_not_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: g1_hand's case: balanced from 0.39 on, where on the short pod the kit is refused for a box ending past
    # the full section (313 mm behind the leading edge); on the longer pod the box stands on it
    def pack(station: float, length: float) -> SimpleNamespace:
        if station < 0.39:
            return _design(station, 0.0, has_kit=True, length_m=length)
        if station * length + 0.313 > FULL_SECTION_END * length:
            return _design(station, BAND.target, refusal=_off_section(station, 0.313, length), length_m=length)
        return _design(station, BAND.target, has_kit=True, length_m=length)
    # Act
    design, packed = _search(monkeypatch, KIT_GROUP, pack)
    # Assert: retried, not returned kitless; the reason goes with the design
    assert design.packing.kit is not None and design.layout.fuselage_length_m > 0.75
    assert _lengths(packed)[0] == POD.length_m and len(_lengths(packed)) == 2
    assert design.pod_length_note is not None and "tail cone" in design.pod_length_note
    assert design.total_iterations == len(packed)


def test_still_unbalanced_keeps_the_first_searchs_best_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: too far aft everywhere, on either pod; the short pod's 0.45 is nearest the band
    def pack(station: float, length: float) -> SimpleNamespace:
        return _design(station, -0.05 - abs(station - 0.45) - (0.1 if length > POD.length_m else 0.0), True,
                       length_m=length)
    # Act
    design, packed = _search(monkeypatch, KIT_GROUP, pack)
    # Assert
    assert not design.packing.is_balanced and design.layout.fuselage_length_m == POD.length_m
    assert design.layout.wing_station == 0.45 and len(_lengths(packed)) == 2
    assert design.pod_length_note is not None and design.pod_length_note.startswith("pod kept at 687 mm: ")
    assert design.iterations < design.total_iterations  # its OML files are written again (`build_aero_cad`)


def test_a_design_outside_the_kits_groups_is_lengthened_for_balance_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # balanced without a kit (none is cut for it): no retry
    design, packed = _search(monkeypatch, SHELL_GROUP, lambda station, length: _design(station, BAND.target))
    assert design.pod_length_note is None and _lengths(packed) == [POD.length_m]

    # unbalanced on the short pod, balanced on the longer one: retried for the balance
    def pack(station: float, length: float) -> SimpleNamespace:
        return _design(station, 0.0 if length == POD.length_m else BAND.target, length_m=length)
    design, packed = _search(monkeypatch, SHELL_GROUP, pack)
    assert design.packing.is_balanced and design.layout.fuselage_length_m > POD.length_m
    assert design.pod_length_note is not None and design.pod_length_note.startswith("pod lengthened from 687 to ")


def test_a_round_pod_is_never_lengthened(monkeypatch: pytest.MonkeyPatch) -> None:
    round_pod = PodShape.round_pod(0.1, 1.0)
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    design, packed = _search(monkeypatch, KIT_GROUP, lambda station, length: _design(station, -0.2, True, None, length),
                             pod=round_pod)
    assert design.pod_length_note is None and _lengths(packed) == [1.0]


# ---------------------------------------------------------------------------- the re-run flies the longer pod ---
@pytest.fixture(scope="module")
def g1(tmp_path_factory: pytest.TempPathFactory):
    db = tmp_path_factory.mktemp("pod_length") / "c.db"
    seed_database(db)
    sizing = size_aircraft(CASES["g1"])
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A), db


def test_the_longer_pod_is_what_sizing_flies_after_the_cad_rerun(monkeypatch: pytest.MonkeyPatch, g1) -> None:
    # Arrange: a host closed on a kit on its own pod; the CAD lengthened that pod by 70 mm
    sizing, bom, db = g1
    pod = sized_pod(sizing)
    items = {key: sizing.empty_mass_breakdown[key] for key in ("wing", "tail", "fuselage", "tail_boom", "landing_gear")}
    host = ClosedDesign(sizing, bom, BuiltMass({**items, "wiring": sizing.estimated_wiring_kg}, pod, pod.width_m), 3,
                        ("structure", "margins"))
    monkeypatch.setattr(closure, "size_as_built", lambda *_a, **_k: host)
    longer = PodShape(pod.width_m, pod.height_m, pod.corner_radius_m, pod.length_m + 0.070, pod.nose_length_m)
    # Act: the re-size on the CAD ledger and pod, then the re-run's search on it
    resized = closure.size_from_cad(CASES["g1"], {}, A, S, db, dict(host.built.items), longer)
    monkeypatch.setattr(build, "kit_pod", lambda *_a, **_k: KitPod(pod))  # the kit pod search gives the short pod
    search = build._Search(resized.sizing, resized.bom, lambda _: None)  # type: ignore[arg-type,return-value]
    # Assert: sizing flies the longer pod, and the re-run's search starts on it
    assert built_pod(resized.sizing) == longer
    assert search.min_pod.length_m == pytest.approx(longer.length_m) and search.kit_pod == pod
    assert search.min_pod.width_m == pod.width_m and search.min_pod.height_m == pod.height_m


# ---------------------------------------------------------------------------------- the run says it, once ---
def _cad(note: Optional[str]) -> "CADArtifacts":
    from src.schemas.state import CADArtifacts
    return CADArtifacts(oml_vsp3_path="a", oml_step_path="b", assembly_step_path="c", x_cg_m=0.3, static_margin=0.11,
                        collision_count=0, as_built_mass_kg=3.6, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0,
                        ixz_kgm2=0.0, pod_length_note=note)


def test_a_cad_re_run_on_the_longer_pod_keeps_the_note_of_the_cad_that_lengthened_it(
        monkeypatch: pytest.MonkeyPatch, g1, tmp_path: Path) -> None:
    from src import pipeline
    # Arrange: the first CAD lengthened the pod; the re-run, which starts on it, has nothing to add
    note = "pod lengthened from 801 to 877 mm: no wing station balanced with a kit"
    cads = iter([_cad(note), _cad(None)])
    monkeypatch.setattr(pipeline, "run_aero_cad", lambda *_a, **_k: (None, next(cads)))
    moved = iter([True, False])
    monkeypatch.setattr(pipeline, "cad_moved", lambda *_a: next(moved))
    monkeypatch.setattr(pipeline, "rerun_skipped", lambda _closed: False)
    monkeypatch.setattr(pipeline, "_rerun", lambda _req, first, *_a: ((first[0], None, next(cads)), None))
    closed = ClosedDesign(g1[0], g1[1], None, 3, ("structure", "margins"))
    # Act
    _, _, cad = pipeline.closed_aero_cad(CASES["g1"], closed, tmp_path, lambda _: None, S, lambda *_: closed)
    # Assert: the note stays with the CAD, and the run's warnings say it
    assert cad is not None and cad.cad_reruns == 1 and cad.pod_length_note == note
    assert f"Pod length: {note}" in pipeline.design_warnings(g1[0], None, cad)


def test_a_search_with_the_battery_behind_the_box_gets_the_slot_length_not_the_shortfalls(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: on the short pod the margin climbs 2.4 per station behind the box and 0.45-0.50 have no slot; on a pod
    # long enough for the slot, 0.45 balances with its kit
    def pack(station: float, length: float) -> SimpleNamespace:
        if length > 0.85 and 0.44 <= station <= 0.46:
            return _design(station, BAND.target, True, length_m=length, behind_m=BEHIND_M)
        if 0.43 < station < 0.53:
            raise build.PackingSlotError("no free fuselage slots for the battery and avionics bay")
        margin = -0.017 + 2.4 * (station - 0.40) if station < 0.43 else 0.6
        return _design(station, margin, True, length_m=length, behind_m=BEHIND_M)
    # Act
    design, packed = _search(monkeypatch, KIT_GROUP, pack, pod=VTAIL_POD)
    # Assert
    assert design.packing.kit is not None and design.packing.is_balanced
    assert design.pod_length_note is not None and "room behind the wing box" in design.pod_length_note


def test_a_search_whose_battery_is_behind_the_box_with_a_slot_everywhere_runs_once_and_says_why(
        monkeypatch: pytest.MonkeyPatch) -> None:
    design, packed = _search(monkeypatch, KIT_GROUP,
                             lambda station, length: _design(station, -0.3 + 0.1 * station, True, length_m=length,
                                                             behind_m=BEHIND_M), pod=VTAIL_POD)
    assert len(_lengths(packed)) == 1 and design.pod_length_note is not None
    assert design.pod_length_note.startswith("pod kept at 801 mm: the battery stands behind the wing box")


def test_a_jump_whose_midpoint_has_no_slot_is_searched_between_it_and_the_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: g1_vtail on its longer pod: 0.40 too far aft, 0.45 no slot, 0.50 far too far forward (the battery ahead
    # of the box); between 0.40 and 0.45 the battery still has its slot and the margin climbs into the band
    bay = SimpleNamespace(name="avionics bay", mass_kg=0.2, x_min=0.25, x_max=0.30, is_internal=True,
                          center_m=(0.275, 0.0, 0.0))

    def pack(station: float, length: float) -> SimpleNamespace:
        if 0.442 < station < 0.53:
            raise build.PackingSlotError("no free fuselage slots for the battery and avionics bay")
        if station < 0.45:  # the battery behind the box, behind the bay
            found = _design(station, 0.032 + 2.2 * (station - 0.40), True, length_m=length, behind_m=BEHIND_M)
        else:  # the battery ahead of the box, ahead of the bay: another packing configuration
            found = _design(station, 0.684, True, length_m=length)
        found.packing.components = (*found.packing.components, bay)
        return found
    # Act
    design, packed = _search(monkeypatch, KIT_GROUP, pack, pod=VTAIL_POD)
    # Assert: found between 0.40 and 0.45, on the pod it was given
    assert design.packing.is_balanced and 0.40 < design.layout.wing_station < 0.45, design.layout.wing_station
    assert _lengths(packed) == [VTAIL_POD.length_m]
