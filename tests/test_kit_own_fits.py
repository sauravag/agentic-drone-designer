"""A kit whose own parts stand a few millimetres in each other's way makes the room itself (pod and boom plan, Task 13a
fix round 2): rules that hold for the next battery and motor too, each tested on the parts as cut."""

from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.layout import layout_from_sizing  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.fabrication import closure_kit  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_layout, default_station_parts  # noqa: E402
from src.tools.fabrication.slider_fit import fits_kit  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import catalog_rows, seed_database  # noqa: E402
from src.tools.sizing.layouts import PUSHER_MOTOR_MOUNT_FRACTION, pusher_mount_length_m  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import sized_pod  # noqa: E402
from tests.reference_designs import CASES, LEVER_END_KNOBS  # noqa: E402

ROOT = LEVER_END_KNOBS["g1"]


@lru_cache(maxsize=None)
def _design(case: str) -> tuple[SizingOutput, SelectedBOM]:
    db = seed_database(Path(mkdtemp(prefix="own_fits_")) / "catalog.db")
    sizing = size_aircraft(CASES[case], ROOT)
    return sizing, select_bom(db, component_needs(sizing, CASES[case]))


# ----------------------------------------------------------------------------------- MP-B, the pusher's mount ---
QAA2814: str = "QX-MOTOR QAA2814-430KV"  # 36 mm long: the motor g1_vtail's closure flew


def _on_the_qaa2814(design: tuple[SizingOutput, SelectedBOM]) -> tuple[SizingOutput, SelectedBOM]:
    """Task 13g: g1_epp_hand (whose own motor is 26 mm) with the retired g1_vtail's 36 mm motor and 10 inch propeller,
    the case these tests were written for."""
    sizing, bom = design
    motor = next(m for m in catalog_rows("cruise_motors") if m.name == QAA2814)
    ten_inch = next(p for p in catalog_rows("propellers") if p.name == "Carbon cruise prop 10x8in")
    assert sizing.propulsion_match is not None
    match = sizing.propulsion_match.model_copy(update={"cruise_motor": QAA2814})
    return (sizing.model_copy(update={"propulsion_match": match}),
            bom.model_copy(update={"cruise_motor": motor, "cruise_propeller": ten_inch}))

def test_a_pusher_motor_longer_than_the_mount_allows_moves_its_propeller_back() -> None:
    """The QX-MOTOR QAA2814 is 36 mm long, 0.142 of a 10 inch propeller, and the mount gave 0.15 of it (38.1 mm)
    for the motor and its 3 mm plate: it reached 0.9 mm into MP-B. The hub now stands at least the motor and the plate
    behind the boom's end. Task 13g: on the hand-launched V-tail pusher, for the retired g1_vtail."""
    sizing, bom = _on_the_qaa2814(_design("g1_epp_hand"))
    layout = layout_from_sizing(sizing, 0.30, propeller_diameter_m=bom.cruise_propeller.diameter_m)
    motor, boom = components.cruise_motor(bom, layout), layout.tail_boom
    plate_m = S.sheet_for("plate").thickness_m
    assert bom.cruise_motor.length_m + plate_m > PUSHER_MOTOR_MOUNT_FRACTION * bom.cruise_propeller.diameter_m
    assert motor.x_min == pytest.approx(boom.x_end_m + plate_m, abs=1e-12)


def test_a_motor_the_fraction_holds_keeps_its_old_mount() -> None:
    short = min(m.length_m for m in catalog_rows("cruise_motors"))
    assert pusher_mount_length_m(0.254, short, 0.003) == PUSHER_MOTOR_MOUNT_FRACTION * 0.254
    assert pusher_mount_length_m(0.254) == PUSHER_MOTOR_MOUNT_FRACTION * 0.254


# ------------------------------------------------------------------------------ the avionics bay beside the pack ---
def _overlaps(a: PlacedComponent, b: PlacedComponent) -> bool:
    lo_a, hi_a = (tuple(c - 0.5 * s for c, s in zip(a.center_m, a.size_m)), tuple(c + 0.5 * s for c, s in
                                                                                  zip(a.center_m, a.size_m)))
    lo_b, hi_b = (tuple(c - 0.5 * s for c, s in zip(b.center_m, b.size_m)), tuple(c + 0.5 * s for c, s in
                                                                                  zip(b.center_m, b.size_m)))
    return all(lo_a[k] < hi_b[k] and lo_b[k] < hi_a[k] for k in range(3))


def test_the_avionics_bay_is_kept_off_what_is_in_its_way_not_off_what_hangs_outside() -> None:
    """On g1 (6S3P) every station beside the pack was refused: for the chin camera and the pitot tube, which only
    share its length (the pitot runs along the top), and for the tail cone behind it. The bay goes right behind the
    camera, 175 to 347 mm, and the pack moves 77 mm back behind it, where both still fit the kit."""
    sizing, bom = _design("g1")
    layout = default_station_layout(sizing, bom, sized_pod(sizing), S)
    parts = default_station_parts(sizing, bom, layout, S)
    placed, note = closure_kit.with_avionics(sizing, bom, layout, parts, S)
    assert note is None and len(placed) == len(parts) + 1
    bay, rest = placed[-1], placed[:-1]
    assert not any(_overlaps(bay, part) for part in rest)
    assert all(fits_kit(item, layout, S) for item in placed if item.is_internal)
    battery = next(part for part in rest if part.name == "battery_group")
    assert battery.x_min >= next(part for part in parts if part.name == "battery_group").x_min


# ---------------------------------------------------------------------------------------- one propeller station ---
def test_a_blunt_noses_propeller_is_the_same_for_the_layout_and_the_packing(tmp_path: Path) -> None:
    """The packing put it on the front of its motor, 7 mm ahead of the layout's x = 0, and the flight model took the one,
    the rest of the CAD step the other. The search's layout carries the packing's now."""
    from src.tools.aero_cad import build
    from tests.cad_helpers import _synthetic_analyser
    sizing, bom = _design("g1")
    design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    assert sizing_has_blunt_nose(sizing)
    assert design.layout.propeller == design.packing.propeller
    assert design.layout.propeller.x_m < 0.0


def sizing_has_blunt_nose(sizing: SizingOutput) -> bool:
    return sized_pod(sizing).has_blunt_nose


def test_the_pusher_mount_takes_the_runs_own_plate() -> None:
    """Review of fix round 2: the mount was sized on the default plate whatever the run's sheet (Task 13g: on
    g1_epp_hand)."""
    sizing, bom = _on_the_qaa2814(_design("g1_epp_hand"))
    diameter = bom.cruise_propeller.diameter_m
    hub = [layout_from_sizing(sizing, 0.30, propeller_diameter_m=diameter, plate_m=plate).propeller.x_m
           for plate in (0.003, 0.006)]
    assert hub[1] - hub[0] == pytest.approx(0.003, abs=1e-12)


# ------------------------------------------------------------------------------------------------ run time ---
def test_the_same_closure_kit_is_built_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A g1_vtail run from the picker built 32 kits, 12 of them the same kit again (fix round 3's profile). Task 17b: on
    g1 as the closure closed it, on the pod its kit search gives (110.0 x 112.0 x 759 mm): sizing's own pod of g1 is
    too narrow for the avionics bay between the nose's side plates, so no kit is built on it at all."""
    from tests.pod_fixtures import closed_design  # noqa: PLC0415  (the CAD stack)
    from src.tools.fabrication.kit_pod import kit_pod  # noqa: PLC0415
    sizing, bom = closed_design("g1")
    pod = kit_pod(sizing, bom, S, anchor_m=sizing.kit_pod_anchor_m).pod
    built: list[int] = []
    real = closure_kit.build_kit
    monkeypatch.setattr(closure_kit, "build_kit", lambda *a, **k: built.append(1) or real(*a, **k))
    closure_kit._kept_choice.cache_clear()
    first = closure_kit._choice(sizing, bom, pod, S)
    once = len(built)
    again = closure_kit._choice(sizing.model_copy(), bom.model_copy(), pod, S)
    assert again == first and len(built) == once > 0
