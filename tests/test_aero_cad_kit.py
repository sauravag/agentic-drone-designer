"""Milestone 3 acceptance tests: the laser-cut kit in the CG packer, the kit files and the 3D export.

Split out of test_aero_cad.py (Task 17 review, 800-line rule); shared helpers are in tests/cad_helpers.py."""


import math
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.state import NO_KIT_PREFIX  # noqa: E402
from src.tools.aero_cad import build, cad_packer, components  # noqa: E402
from src.tools.fabrication import kit_export, kit_structure  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.fabrication.kit_mass import GEAR_NAME, GLUE_NAME, kit_mass_kg, residual_gear_item  # noqa: E402
from src.tools.fabrication.kit_pod import STRUCTURE_CLEARANCE_M  # noqa: E402
from src.tools.sizing.layouts import TAILED_BAND  # noqa: E402
from tests.sizing_helpers import sizing_output_gear  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml, part_solid, tube_solid  # noqa: E402
from tests.cad_helpers import _pack, _synthetic_analyser  # noqa: E402
from src.tools.electrical import placement  # noqa: E402
from src.tools.electrical.placement import SYSTEMS_ITEM  # noqa: E402
from src.tools.electrical.servo_masses import SERVO_PREFIX  # noqa: E402
from src.tools.electrical.wiring import WIRING_ITEM_PREFIX  # noqa: E402
from src.tools.fabrication.round_pod_kit import round_pod_text, without_lead  # noqa: E402
from src.tools.sizing.pod_pass import ROUND_FOR_BOOMS  # noqa: E402

DEG: float = math.pi / 180.0


# ---------------------------------------------------------------------------------- laser-cut kit ---
SLIDERS: tuple[str, ...] = ("battery", "avionics_tray")  # a round pod's (a flat pod's bay is itemised)


def _sliders_in(r) -> list:
    """The packed parts in the pod that the packer slides: the battery and the avionics (on a flat pod the bay's own
    boxes, its tray itemised: Task 16)."""
    return [c for c in r.components if c.name in SLIDERS or (c.is_internal and c.name != "payload")]
SOLID_TOL_M3: float = 1e-12


def _box(c: components.PlacedComponent) -> tuple[np.ndarray, np.ndarray]:
    half = np.asarray(c.size_m) / 2
    return np.asarray(c.center_m) - half, np.asarray(c.center_m) + half


# Task 7: saved g2's kit refuses at WR-01 (tests/test_fabrication_kit.py pins the reason); saved g1_hand was the second
# packed kit. Task 16: g1's flat kit is the one packed kit (a round pod, g1_hand's, gets none).
PACKED_KIT_CASES: list[str] = ["g1"]


@pytest.mark.parametrize("case", ["g1"])  # Task 7: g2's kit refuses; g1_hand, hand-launched, carries no landing gear
def test_kit_replaces_the_shell_mass(case: str, packed) -> None:
    r = packed(case)
    assert r.kit is not None and r.kit_warning is None
    assert r.shell_areal_density_kg_m2 == 0.0 and r.structure is None
    names = {i.name for i in r.mass_items}
    assert "oml_shell" not in names and GEAR_NAME in names and GLUE_NAME in names


@pytest.mark.parametrize("case", PACKED_KIT_CASES)
def test_as_built_mass_is_kit_plus_gear_plus_components(case: str, kit_designs: dict, packed) -> None:
    r = packed(case)
    sizing, bom = kit_designs[case]
    # Task 16 (the flat g1 as closed): the residual gear of the gear the packer built (`r.gear`; the round g1's was the
    # sized one), and the systems, servos and wiring booked at the avionics bay, which carry no solid (`placement`)
    item = residual_gear_item(sizing, _fitted_layout(sizing, bom), r.gear)
    gear = 0.0 if item is None else item.mass_kg
    booked = sum(i.mass_kg for i in r.mass_items
                 if i.name == SYSTEMS_ITEM or i.name.startswith((SERVO_PREFIX, WIRING_ITEM_PREFIX)))
    expected = kit_mass_kg(r.kit, DEFAULT_FABRICATION) + gear + booked + sum(c.mass_kg for c in r.components)
    assert r.mass.mass_kg == pytest.approx(expected, rel=1e-9)
    assert r.mass.mass_kg == pytest.approx(sum(i.mass_kg for i in r.mass_items), rel=1e-12)
    lay = _fitted_layout(sizing, bom)
    assert r.static_margin == pytest.approx((_synthetic_aero(lay).x_np_m - r.mass.cg_m[0]) / lay.wing.mac_m)


@pytest.mark.parametrize("case", PACKED_KIT_CASES)
def test_kit_designs_pack_with_the_kit_and_a_positive_margin(case: str, kit_designs: dict, tmp_path: Path) -> None:
    """R23 acceptance: widened pod, sliders seated low, kit rebuilt around them, SM > 0. Payload placement Phase A:
    the LiDAR now rides inside the pod, so these designs balance aft of the test station 0.30 (where the payload must
    sit aft of the wing box): the balance search's station is packed."""
    r = build.balance_design(*kit_designs[case], _synthetic_analyser(tmp_path)).packing
    assert r.kit is not None, r.kit_warning
    assert r.static_margin > 0.0 and r.interference_count == 0
    battery = next(c for c in r.components if c.name == "battery")
    assert battery.center_m[2] < 0.0  # seated low


def test_group_3_falls_back_with_a_warning(packed) -> None:
    r = packed("g3")
    # Task 16: g3 (lift booms) keeps a round pod, so its refusal is the round pod's, before the Group 1-2 check
    assert r.kit is None and r.kit_warning == NO_KIT_PREFIX + without_lead(round_pod_text(ROUND_FOR_BOOMS))
    assert r.structure is not None and r.shell_areal_density_kg_m2 > 0
    names = {i.name for i in r.mass_items}
    assert "oml_shell" in names and GLUE_NAME not in names and GEAR_NAME not in names


@pytest.mark.parametrize("case", PACKED_KIT_CASES)
def test_battery_never_overlaps_the_socket(case: str, packed) -> None:
    """The sliders clear the socket tubes in 3D (they may pass beneath, never through)."""
    r = packed(case)
    sockets = [t for t in r.kit.tubes if t.role == "socket"]
    assert len(sockets) == 2
    for c in _sliders_in(r):
        name, (lo, hi) = c.name, _box(c)
        for tube in sockets:
            t_lo, t_hi = (np.asarray(corner) for corner in kit_structure.tube_box(tube))
            gap = np.maximum(t_lo - hi, lo - t_hi)  # per-axis separation (negative = overlap)
            assert gap.max() >= STRUCTURE_CLEARANCE_M - 1e-9, f"{name} box is within 5 mm of the {tube.label} box"
            assert cad_packer.overlap_volume_m3(c.solid(), tube_solid(tube)) < SOLID_TOL_M3


@pytest.mark.parametrize("case", PACKED_KIT_CASES)
def test_formers_have_openings_for_the_placed_battery(case: str, packed) -> None:
    """The rebuilt kit cuts openings (or crutch notches) for the sliders: no part solid touches them."""
    r = packed(case)
    solids = {p.label: part_solid(p, DEFAULT_FABRICATION) for p in r.kit.parts}
    for c in _sliders_in(r):
        name, (lo, hi) = c.name, _box(c)
        crossing = [label for label, s in solids.items() if label.startswith("F-")
                    and s.bounding_box().min.X < hi[0] and lo[0] < s.bounding_box().max.X]
        # Task 16: the battery must cross a former (the flat bay's small boxes may stand between two)
        assert crossing or name != "battery", f"no former crosses the {name}: the test would be vacuous"
        for label, solid in solids.items():
            volume = cad_packer.overlap_volume_m3(solid, c.solid())
            assert volume < SOLID_TOL_M3, f"{label} intersects the {name}: {volume:.3e} m^3"


def test_structure_boxes_block_in_3d_not_by_x_alone() -> None:
    socket = ((0.40, -0.10, 0.03), (0.45, 0.10, 0.05))
    beneath = components.PlacedComponent("b", "box", 1.0, (0.10, 0.05, 0.04), (0.42, 0.0, -0.01))
    through = components.PlacedComponent("t", "box", 1.0, (0.10, 0.05, 0.08), (0.42, 0.0, 0.0))
    too_close = components.PlacedComponent("c", "box", 1.0, (0.10, 0.05, 0.04), (0.42, 0.0, 0.007))  # top 3 mm under
    assert kit_structure.clear_of_structure(beneath, (socket,))
    assert not kit_structure.clear_of_structure(through, (socket,))
    assert not kit_structure.clear_of_structure(too_close, (socket,))
    assert kit_structure.clear_of_structure(through, ())


def test_kit_rebuild_failure_falls_back_to_the_shell(kit_designs: dict, tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    real = cad_packer.build_kit
    calls: list[int] = []

    def second_fails(*args: object, **kwargs: object):
        calls.append(1)
        if len(calls) > 1:
            raise KitUnavailable("F-04U: the opening for the battery leaves less than 2 mm of the former")
        return real(*args, **kwargs)

    monkeypatch.setattr(cad_packer, "build_kit", second_fails)
    r = _pack(kit_designs, "g1", tmp_path)
    assert len(calls) == 2
    assert r.kit is None and r.kit_warning == "No laser kit: F-04U: the opening for the battery leaves less than 2 mm of the former"
    names = {i.name for i in r.mass_items}
    assert "oml_shell" in names and GLUE_NAME not in names
    assert r.mass.mass_kg == pytest.approx(sum(i.mass_kg for i in r.mass_items), rel=1e-12)
    # re-solved for the shell model: on the axis, not seated. Task 16 (flat kit): the battery group's envelope is on the
    # axis, so its battery stands where the group puts it about an envelope at z = 0 (the round g1's battery was the
    # slider itself, at z = 0)
    sizing, bom = kit_designs["g1"]
    battery = next(c for c in r.components if c.name == "battery")
    on_axis = next(c for c in placement.battery_group(sizing, bom).placed((0.0, 0.0, 0.0)) if c.name == "battery")
    assert battery.center_m[2] == pytest.approx(on_axis.center_m[2], abs=1e-12)


def test_unexpected_kit_error_falls_back_to_the_shell(designs: dict, tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch,
                                                     caplog: pytest.LogCaptureFixture) -> None:
    """Kit failure never fails the run, whatever the geometry kernel raises."""
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ValueError("BRep_API: command not done")

    monkeypatch.setattr(cad_packer, "build_kit", broken)
    r = _pack(designs, "g1", tmp_path)
    assert r.kit is None and r.structure is not None
    assert r.kit_warning == "No laser kit: unexpected error building the kit (ValueError: BRep_API: command not done)"
    assert "oml_shell" in {i.name for i in r.mass_items}
    assert any(rec.levelname == "ERROR" and rec.exc_info for rec in caplog.records)  # logged with its traceback


def test_group_3_fallback_is_logged_at_info_not_warning(designs: dict, tmp_path: Path,
                                                       caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger=cad_packer.__name__)
    r = _pack(designs, "g3", tmp_path)
    no_kit = [rec for rec in caplog.records if NO_KIT_PREFIX in rec.getMessage()]
    assert r.kit is None and no_kit and all(rec.levelname == "INFO" for rec in no_kit)


def test_matched_g1_without_a_kit_still_exports_assembly_and_viewer(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g1"]  # the matched g1 builds no kit; the assembly and viewer exports do not need one
    lay = _fitted_layout(sizing, bom)
    oml = _synthetic_oml(lay, tmp_path / "oml.step")
    art = cad_packer.pack_aircraft(sizing, bom, _synthetic_aero(lay), lay, tmp_path / "oml.vsp3", oml, tmp_path)
    assert Path(art.assembly_step_path).stat().st_size > 0
    assert art.viewer_model_path is not None and Path(art.viewer_model_path).stat().st_size > 0


# ------------------------------------------------------------------------- kit files and 3D export ---
def test_artifacts_carry_kit_paths(kit_designs: dict, tmp_path: Path) -> None:
    sizing, bom = kit_designs["g1"]
    lay = _fitted_layout(sizing, bom)
    art = cad_packer.pack_aircraft(sizing, bom, _synthetic_aero(lay), lay, tmp_path / "oml.vsp3",
                                   _synthetic_oml(lay, tmp_path / "oml.step"), tmp_path)
    assert art.kit_warning is None and art.kit_dir == str(tmp_path / "kit")
    assert art.build_sheet_path is not None and Path(art.build_sheet_path).exists()
    assert list((tmp_path / "kit" / "sheets").glob("*.dxf")) and (tmp_path / "kit" / "parts.csv").exists()
    assert art.kit_mass_kg is not None and art.kit_mass_kg > 0
    # the side plates' check reaches the CAD record and the written build sheet (pod-boom plan, Task 7b). Task 16: g1's
    # flat kit passes it (the round g1's kit did not), so the record says it was checked and carries no fault, and the
    # sheet has no "not ready" banner
    assert art.side_plates_checked and art.side_plate_fault is None
    assert "Not ready to build" not in Path(art.build_sheet_path).read_text(encoding="utf-8").split("## Summary")[0]


def test_artifact_kit_mass_is_the_packed_kit_mass(packed, tmp_path: Path) -> None:
    r = packed("g1")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.kit_mass_kg == pytest.approx(kit_mass_kg(r.kit, DEFAULT_FABRICATION), rel=1e-12)


def test_one_export_builds_the_kit_mass_items_and_solids_once(packed, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """M6: the export reuses the packed kit's mass items and builds its solids once for STEP and the viewer."""
    from src.tools.aero_cad import mesh_export
    from src.tools.fabrication import kit_mass

    r = packed("g1")
    assert r.kit_items and sum(i.mass_kg for i in r.kit_items) == pytest.approx(kit_mass_kg(r.kit, DEFAULT_FABRICATION))
    calls: dict[str, int] = {"items": 0, "ply": 0, "carbon": 0}

    def counted(name: str, real):
        def wrapper(*args, **kwargs):
            calls[name] += 1
            return real(*args, **kwargs)
        return wrapper

    for module in (kit_mass, kit_export, cad_packer, mesh_export):
        if hasattr(module, "kit_mass_items"):
            monkeypatch.setattr(module, "kit_mass_items", counted("items", kit_mass.kit_mass_items))
    monkeypatch.setattr(kit_export, "ply_solids", counted("ply", kit_export.ply_solids))
    monkeypatch.setattr(kit_export, "carbon_solids", counted("carbon", kit_export.carbon_solids))
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.viewer_model_path is not None and art.kit_warning is None
    assert calls == {"items": 0, "ply": 1, "carbon": 1}


def test_artifacts_carry_the_kit_structure_checks(packed, tmp_path: Path) -> None:
    """Task 10: the CAD record copies the packed kit's gust and flutter checks; a design without a kit has none."""
    r = packed("g1")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert r.kit.structure is not None and art.structure_checks == r.kit.structure
    fallback = packed("g3")
    assert cad_packer.export_artifacts(fallback, tmp_path / "g3.vsp3", tmp_path / "g3.step",
                                       tmp_path / "g3").structure_checks is None


def test_fallback_artifacts_carry_the_warning(packed, tmp_path: Path) -> None:
    r = packed("g3")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.kit_dir is None and art.build_sheet_path is None and art.kit_mass_kg is None
    assert art.kit_warning == r.kit_warning and art.kit_warning.startswith("No laser kit: ")
    assert not (tmp_path / "kit").exists()


@pytest.mark.parametrize("error", [KitUnavailable("DXF writer broke"), RuntimeError("DXF writer broke")])
def test_kit_file_failure_does_not_fail_the_run(packed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                caplog: pytest.LogCaptureFixture, error: Exception) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise error

    monkeypatch.setattr(kit_export, "write_sheets", broken)
    r = packed("g1")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.kit_warning == "kit files could not be written: DXF writer broke"
    assert art.kit_dir is None and art.build_sheet_path is None
    assert art.kit_mass_kg == pytest.approx(kit_mass_kg(r.kit, DEFAULT_FABRICATION))  # the kit was still packed
    assert Path(art.assembly_step_path).exists() and art.viewer_model_path is not None
    assert any(rec.levelname == "ERROR" and rec.exc_info for rec in caplog.records)


def test_kit_solid_failure_keeps_the_assembly_without_structure(packed, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ValueError("BRep_API: command not done")

    monkeypatch.setattr(cad_packer, "kit_solid_sets", broken)
    r = packed("g1")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert Path(art.assembly_step_path).exists() and art.viewer_model_path is not None
    assert art.kit_warning == "kit solids could not be built: BRep_API: command not done"
    assert art.build_sheet_path is not None  # the kit files were still written


def test_assembly_carries_the_kit_solids_not_shell_ribs(packed, tmp_path: Path) -> None:
    r = packed("g1")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    solids = build123d.import_step(art.assembly_step_path).solids()
    expected = (len(r.oml.solids()) + len(kit_export.kit_solids(r.kit, DEFAULT_FABRICATION))
                + sum(len(c.solid().solids()) for c in r.components))
    assert len(solids) == expected


def test_fallback_assembly_still_carries_the_shell_ribs_and_spars(packed, tmp_path: Path) -> None:
    r = packed("g3")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    solids = build123d.import_step(art.assembly_step_path).solids()
    shell = len(r.structure.ribs) + len(r.structure.spars)
    assert shell > 0
    assert len(solids) == len(r.oml.solids()) + shell + sum(len(c.solid().solids()) for c in r.components)


def test_fallback_cleanup_failure_is_reported_as_cleanup(packed, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("kit/parts.csv: permission denied")

    monkeypatch.setattr(cad_packer, "remove_kit_files", denied)
    r = packed("g3")
    art = cad_packer.export_artifacts(r, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.kit_warning == f"{r.kit_warning}; stale kit files could not be removed: kit/parts.csv: permission denied"
    assert "could not be written" not in art.kit_warning


class _FakeDesign:
    """Just what the balance refinement reads: station, SM against the band, packing configuration."""

    def __init__(self, station: float, static_margin: float, config: str) -> None:
        self.layout = SimpleNamespace(wing_station=station)
        self.packing = SimpleNamespace(static_margin=static_margin, band=TAILED_BAND,
                                       is_balanced=TAILED_BAND.minimum <= static_margin <= TAILED_BAND.maximum)
        self._config = config

    def signature(self) -> tuple[str, ...]:
        return (self._config,)


class _FakeSearch:
    """SM jumps from 0.065 to 0.85 at station 0.445 (a slider changes slot); 0.41-0.445 balances (as G3 does)."""

    def __init__(self) -> None:
        self.evaluated: dict[float, _FakeDesign | None] = {}

    @staticmethod
    def _design(station: float) -> _FakeDesign:
        if station < 0.445:
            return _FakeDesign(station, 0.065 + 2.0 * (station - 0.40), "battery-fore")
        return _FakeDesign(station, 0.85 + 1.5 * (station - 0.45), "battery-aft")

    @property
    def budget_left(self) -> bool:
        return len(self.evaluated) < build.MAX_BALANCE_ITERATIONS

    @property
    def done(self) -> bool:
        return any(d is not None and d.packing.is_balanced for d in self.evaluated.values())

    def evaluate(self, station: float) -> _FakeDesign:
        station = round(station, 6)
        self.evaluated.setdefault(station, self._design(station))
        return self.evaluated[station]


def test_refine_bisects_across_a_packing_jump_to_a_balanced_station() -> None:
    search = _FakeSearch()
    for station in (0.35, 0.40, 0.45):
        search.evaluate(station)
    build._refine(search)
    assert not search.done  # the per-scan-station refine never bisects across a jump
    build._refine(search, is_final=True)  # the final, post-scan refine does
    assert search.done
    balanced = [s for s, d in search.evaluated.items() if d is not None and d.packing.is_balanced]
    assert all(0.40 < s < 0.445 for s in balanced)  # found by bisection, never by a secant across the jump


def test_refine_stops_when_the_jump_midpoint_cannot_be_packed() -> None:
    class Unpackable(_FakeSearch):
        def evaluate(self, station: float):
            station = round(station, 6)
            if 0.40 < station < 0.45:
                self.evaluated.setdefault(station, None)
                return None
            return super().evaluate(station)

    search = Unpackable()
    for station in (0.40, 0.45):
        search.evaluate(station)
    build._refine(search, is_final=True)  # must return (no endless re-evaluation of the cached midpoint)
    # Task 13b: beside a midpoint with no slot the search halves again towards the end nearer the target, at most
    # MAX_JUMP_BISECTIONS times and no narrower than JUMP_MIN_WIDTH: 0.425, 0.4125 and one more, then it stops
    tried = sorted(s for s in search.evaluated if s not in (0.40, 0.45))
    assert not search.done and len(tried) == build.MAX_JUMP_BISECTIONS and tried[-1] == 0.425
    assert all(search.evaluated[s] is None for s in tried)


class _JumpWithoutBalancedSide(_FakeSearch):
    """SM jumps from below the band (0.0) straight above it (0.5) at 0.32; a third configuration from 0.42 on
    balances (SM 0.11 at 0.45). Bisecting the 0.30-0.35 jump finds nothing; scanning on reaches 0.45."""

    @staticmethod
    def _design(station: float) -> _FakeDesign:
        if station < 0.32:
            return _FakeDesign(station, 0.0, "a")
        if station < 0.42:
            return _FakeDesign(station, 0.5, "b")
        return _FakeDesign(station, 0.11 + 0.1 * (station - 0.45), "c")


def test_scan_is_not_spent_bisecting_a_jump_with_no_balanced_side() -> None:
    search = _JumpWithoutBalancedSide()
    build._scan(search, build.DEFAULT_WING_STATION)
    assert search.done and len(search.evaluated) <= build.MAX_BALANCE_ITERATIONS
    assert [s for s, d in search.evaluated.items() if d.packing.is_balanced] == [0.45]


def test_jump_bisection_is_capped() -> None:
    search = _JumpWithoutBalancedSide()
    for station in (0.30, 0.35):
        search.evaluate(station)
    build._refine(search, is_final=True)
    assert len(search.evaluated) - 2 <= build.MAX_JUMP_BISECTIONS
    stations = sorted(search.evaluated)
    assert min(b - a for a, b in zip(stations, stations[1:])) >= build.JUMP_MIN_WIDTH / 2 - 1e-12


def test_hand_launched_design_has_no_residual_gear_item(round_designs: dict, tmp_path: Path) -> None:
    sizing, bom = round_designs["g1"]  # a hand launch has a round pod: a flat one's nose steers a wheel it lacks
    hand = sizing.model_copy(update={"launch_method": "hand", "gear_kind": "none"})
    lay = _fitted_layout(hand, bom)
    assert residual_gear_item(hand, lay, sizing_output_gear(hand)) is None
    result = cad_packer.pack_layout(hand, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, tmp_path / "oml.step"))
    assert GEAR_NAME not in {i.name for i in result.mass_items}
