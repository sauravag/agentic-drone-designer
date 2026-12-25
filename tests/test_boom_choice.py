"""The tail arm by wing chords and the choice of the tail boom's tube (pod and boom plan, Task 12). Sizing uses
both on flat pods (`test_pod_switch.py`)."""

import dataclasses
import math
import random
from functools import lru_cache
from typing import Callable, Final, Optional, get_args

import pytest

pytest.importorskip("build123d")

from src.agent.agent_schemas import Knob  # noqa: E402
from src.schemas.changes import KnobChanges  # noqa: E402
from src.schemas.fabrication import TubeStock  # noqa: E402
from src.schemas.knobs import OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS, TAIL_ARM_CHORDS_KEY  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.fabrication import boom_choice  # noqa: E402
from src.tools.fabrication.boom_choice import (BoomChoice, TailBoomRefusal, boom_tubes,  # noqa: E402
                                               boom_tip_deflection_m, tail_boom_choice, with_tube)
from src.tools.fabrication.boom_end import BoomReport  # noqa: E402
from src.tools.fabrication.boom_stiffness import RootStiffness  # noqa: E402
from src.tools.fabrication.build_kit import build_kit  # noqa: E402
from src.tools.fabrication.kit import Kit  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.slider_mounts import MountReport  # noqa: E402
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_loads, tail_boom_push_n, tail_boom_ratio  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, StationRefusal, boom_tube, tail_boom_tube  # noqa: E402
from src.tools.sizing import mass_model  # noqa: E402
from src.tools.sizing.kit_structure import KitStructure, kit_structure_items  # noqa: E402
from src.tools.sizing.layouts import (TAIL_ARM_CHORDS, TAIL_ARM_CHORDS_BASIS, TAIL_BOOM_DIAMETER_FRACTION,  # noqa: E402
                                      layout_spec, tail_arm_by_chord_m)
from tests.pod_fixtures import S, FlatKit, closed_design, flat_kit  # noqa: E402

SEED: Final[int] = 12
RANDOM_CASES: Final[int] = 300
THICK: Final[TubeStock] = TubeStock(od_m=0.020, id_m=0.016)
THIN: Final[TubeStock] = TubeStock(od_m=0.020, id_m=0.018)
LOOSE_END: Final[TabCheck] = TabCheck("the edge strips of the tail panel V between its ribs", 0.1, "a case", 1.0)
SPEC: Final = layout_spec("pod_boom_tractor")


def _of(od_mm: float, id_mm: float) -> TubeStock:
    return next(t for t in S.tubes if (round(1e3 * t.od_m), round(1e3 * t.id_m)) == (od_mm, id_mm))


def _named(tube: TubeStock) -> tuple[int, int]:
    return round(1e3 * tube.od_m), round(1e3 * tube.id_m)


# ------------------------------------------------------------------------------------------------- the arm ---
def test_the_arm_is_four_chords() -> None:
    assert TAIL_ARM_CHORDS == 4.0  # the controller's setting of 2026-12-25; the user has not picked yet
    assert tail_arm_by_chord_m(SPEC, 0.146, 4.5) == pytest.approx(0.657)
    assert tail_arm_by_chord_m(SPEC, 0.146, TAIL_ARM_CHORDS) == pytest.approx(0.584)
    assert "2026-12-23-reference-aircraft-proportions.md" in TAIL_ARM_CHORDS_BASIS


@pytest.mark.parametrize("chord_m, chords", [(0.0, 4.5), (-0.1, 4.5), (0.146, 0.0), (math.nan, 4.5), (0.146, math.inf)])
def test_an_arm_without_a_length_is_refused(chord_m: float, chords: float) -> None:
    with pytest.raises(ValueError, match="tail arm"):
        tail_arm_by_chord_m(SPEC, chord_m, chords)


def test_a_layout_without_a_centre_boom_has_no_arm_rule() -> None:
    with pytest.raises(ValueError, match="twin"):
        tail_arm_by_chord_m(dataclasses.replace(SPEC, booms="twin"), 0.146, 4.5)


def test_the_arm_key_is_not_an_agent_knob() -> None:
    """Rules set it, like the gust rating: never the LLM, never a change set."""
    assert OVERRIDE_DEFAULTS[TAIL_ARM_CHORDS_KEY] == TAIL_ARM_CHORDS and OVERRIDE_BOUNDS[TAIL_ARM_CHORDS_KEY] == (2.0, 6.0)
    assert TAIL_ARM_CHORDS_KEY not in get_args(Knob) and TAIL_ARM_CHORDS_KEY not in KnobChanges.model_fields


# --------------------------------------------------------------------------------- the tube the design carries ---
def _carrying(case: str, tube: Optional[TubeStock]) -> tuple[SizingOutput, AircraftLayout]:
    built = flat_kit(case)
    sizing = built.sizing if tube is None else with_tube(built.sizing, tube)
    return sizing, layout_from_sizing(sizing, built.layout.wing_station, None, built.layout.propeller.diameter_m)


@lru_cache(maxsize=None)
def _kit_with_20x16() -> Kit:
    sizing, layout = _carrying("g1", THICK)
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), (), S)


def test_the_chosen_tube_is_the_one_built() -> None:
    """The stock has two tubes of 20 mm; the rule by diameter alone takes 20x18."""
    assert _named(boom_tube(0.020, S)) == (20, 18)
    sizing, layout = _carrying("g1", THICK)
    assert (layout.tail_boom.diameter_m, layout.tail_boom.bore_m) == (0.020, 0.016)
    assert _named(tail_boom_tube(layout.tail_boom, S)) == (20, 16)
    kit = _kit_with_20x16()
    assert _named(next(t.tube for t in kit.tubes if t.label == "TB-1")) == (20, 16)
    holes = [min(abs(2e-2 + S.fit_clearance_m - w.bounding_box().size.X) for w in p.outline.inner_wires())
             for p in kit.parts if p.label in ("BM-1", "BM-2", "BM-C1")]
    assert len(holes) == 3 and max(holes) < 1e-6
    assert kit.boom is not None and kit.boom.stiffness is not None


def test_sizing_and_its_kit_model_book_the_chosen_tube() -> None:
    sizing, layout = _carrying("g1", THICK)
    geometry = mass_model.Geometry(
        wing_area_m2=sizing.wing_area_m2, aspect_ratio=sizing.aspect_ratio, wingspan_m=sizing.wingspan_m,
        mean_chord_m=sizing.mean_chord_m, pod=layout.pod, horizontal_tail_area_m2=sizing.horizontal_tail_area_m2,
        vertical_tail_area_m2=sizing.vertical_tail_area_m2, tail_arm_m=sizing.tail_arm_m,
        tail_surfaces=sizing.tail_surfaces, tail_boom_tube_m=(THICK.od_m, THICK.id_m))
    (boom,) = mass_model.sizing_booms(geometry, layout_spec(sizing.airframe_layout), 0.0, 0.25)
    assert (boom.diameter_m, boom.bore_m) == (0.020, 0.016)
    by_hand = boom.length_m * math.pi / 4.0 * (0.020**2 - 0.016**2) * 1600.0
    assert mass_model.boom_mass_kg(boom) == pytest.approx(by_hand)
    items = kit_structure_items(geometry, (boom,), 0.5, 0.1, 0.1, 0.01, KitStructure(S, 0.1))
    assert items["tail_boom"] == pytest.approx(by_hand)


def test_a_tube_that_left_the_stock_is_refused_not_swapped() -> None:
    _, layout = _carrying("g1", TubeStock(od_m=0.021, id_m=0.019))
    with pytest.raises(KitUnavailable, match="21x19 mm"):
        tail_boom_tube(layout.tail_boom, S)


def test_a_record_without_a_tube_keeps_todays_boom() -> None:
    """Old runs; and Group 3, whose boom of a quarter of the pod is thicker than any stock tube."""
    for case in ("g1", "g1_vtail"):
        sizing, _ = closed_design(case)
        layout = layout_from_sizing(sizing)
        text = sizing.model_dump_json()
        assert not any(name in text for name in ("tail_boom_od_m", "tail_boom_id_m", "tail_arm_chords", "tail_arm_note"))
        assert layout.tail_boom.bore_m is None
        assert layout.tail_boom.diameter_m == TAIL_BOOM_DIAMETER_FRACTION * layout.pod.equivalent_diameter_m
        assert tail_boom_tube(layout.tail_boom, S) == boom_tube(layout.tail_boom.diameter_m, S)


@pytest.mark.parametrize("lone", [{"tail_boom_od_m": 0.02}, {"tail_boom_id_m": 0.018},
                                  {"tail_boom_od_m": 0.018, "tail_boom_id_m": 0.02}])
def test_half_a_tube_in_a_record_is_refused(lone: dict[str, float]) -> None:
    sizing, _ = closed_design("g1")
    with pytest.raises(ValueError, match="tail boom"):
        SizingOutput.model_validate({**sizing.model_dump(exclude=set(type(sizing).model_computed_fields)), **lone})


# ----------------------------------------------------------------------------------------------- the choice ---
OTHERS: Final[tuple[str, ...]] = ("the way of", "the spar", "plywood round TP", "the edge strips")


def _check(name: str, ratio: float) -> TabCheck:
    return TabCheck(name, ratio, "a case", 1.0, None if name.startswith(OTHERS) else "part")


def _stub(ratios: Callable[[TubeStock], dict[str, float]],
          push_n: Callable[[TubeStock], float] = lambda _: 100.0, cover_n: float = 100.0,
          ) -> Callable[[AircraftLayout], Kit]:
    """A stand-in for the kit's build: the real g1 kit with these ratios in its reports."""
    real = flat_kit("g1").kit

    def build(layout: AircraftLayout) -> Kit:
        tube = TubeStock(od_m=layout.tail_boom.diameter_m, id_m=layout.tail_boom.bore_m)
        found = ratios(tube)
        root = tuple(_check(n, r) for n, r in found.items() if "tail" not in n)
        tail = tuple(_check(n, r) for n, r in found.items() if "tail" in n)
        pushed = TabCheck("BM-2", 1.0 / push_n(tube), "", 1.0, "slope"), _check("the cone's cover", 1.0 / cover_n)
        report = BoomReport(root, end_push_n=min(push_n(tube), cover_n), end_checks=pushed)
        return dataclasses.replace(real, boom=report, tail=MountReport(tail or (LOOSE_END,), ()))
    return build


def _choose(build: Callable[[AircraftLayout], Kit], case: str = "g1",
            layout: Optional[AircraftLayout] = None) -> BoomChoice:
    built: FlatKit = flat_kit(case)
    return tail_boom_choice(built.sizing, layout or built.layout, S, None, build)


def _real(case: str, seen: Optional[list[TubeStock]] = None) -> Callable[[AircraftLayout], Kit]:
    built = flat_kit(case)

    def build(layout: AircraftLayout) -> Kit:
        if seen is not None:
            seen.append(tail_boom_tube(layout.tail_boom, S))
        return build_kit(built.sizing, layout, load_airfoil(layout.airfoil), built.components, S)
    return build


def test_the_stock_is_tried_lightest_first() -> None:
    tubes = boom_tubes(S)
    assert [_named(t) for t in tubes[:5]] == [(20, 18), (22, 20), (25, 23), (20, 16), (24, 20)]
    assert min(t.od_m for t in tubes) == 0.020 and len({(t.od_m, t.id_m) for t in tubes}) == len(tubes)


def test_the_lightest_passing_tube_is_chosen_not_the_largest() -> None:
    choice = _choose(_stub(lambda tube: {"BM-2": 1.1 if tube.od_m < 0.0225 else 0.6}))
    assert _named(choice.tube) == (25, 23) and choice.ratio == 0.6 and choice.check == "BM-2"
    assert [_named(tube) for tube, _ in choice.failed] == [(20, 18), (22, 20)]
    assert "1.10 times its limit" in choice.failed[0][1]
    assert _named(tail_boom_tube(boom_choice.on_tube(flat_kit("g1").layout, choice.tube).tail_boom, S)) == (25, 23)


@pytest.mark.parametrize("name", ["the tail boom at the holes for its tail", "the boom's wall pressed by TS-V, the tail"])
def test_the_holes_at_the_tail_count_too(name: str) -> None:
    choice = _choose(_stub(lambda tube: {"BM-2": 0.3, name: 1.2 if tube.area_m2 < 1e-4 else 0.9}))
    assert _named(choice.tube) == (20, 16) and choice.check == name and choice.ratio == 0.9


def test_what_no_tube_cures_does_not_drive_the_choice() -> None:
    """The way to the ground is the gear's, and a panel's own spar or pin the tail's: a thicker boom helps neither."""
    names = ("the way of the end of the boom to the ground", "the spar TS-V bent at the boom's wall, tail",
             "plywood round TP-V, tail", "the edge strips of the tail panel V between its ribs")
    choice = _choose(_stub(lambda _: {"BM-2": 0.3, **dict.fromkeys(names, 1.5)}))
    assert _named(choice.tube) == (20, 18) and choice.ratio == 0.3


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_every_check_of_a_real_kit_says_whether_the_tube_enters_it(case: str) -> None:
    """By a flag on the check, not by the words of its name."""
    kit = flat_kit(case).kit
    assert not any(c.by_tube for c in kit.boom.checks if c.name.startswith("the way of"))
    assert all(c.by_tube for c in kit.boom.checks if not c.name.startswith("the way of"))
    of_tail = {c.name for c in kit.tail.checks if c.by_tube}
    assert of_tail == {c.name for c in kit.tail.checks if c.name.startswith(("the boom's wall", "the tail boom at"))}
    assert {c.by_tube for c in kit.boom.checks} == {None, "part", "slope", "stress"}
    assert next(c for c in kit.boom.checks if "slope in it" in c.name).by_tube == "slope"


def test_a_boom_that_breaks_its_mounts_in_the_hand_is_no_choice() -> None:
    """A knock or a grip at the boom's end, 40 N, a labelled stand-in."""
    assert boom_choice.HANDLING_PUSH_N == 40.0 and "stand-in" in boom_choice.HANDLING_BASIS
    choice = _choose(_stub(lambda _: {"BM-2": 0.3}, lambda tube: 43.0 if tube.od_m > 0.0225 else 24.0))
    assert _named(choice.tube) == (25, 23) and choice.push_n == 43.0
    assert "a push of only 26 N at the boom's end, 40 asked" in choice.failed[1][1]  # by the 25x23's kit: 24 when built
    assert "worked out from the kit with 25x23 mm" in choice.failed[1][1]


def test_a_push_that_the_pod_s_cover_limits_is_not_the_tube_s_to_cure() -> None:
    """On g1 at 4.5 chords the tail cone's cover holds 38 N whatever the tube. The figure is handed on, not hidden."""
    choice = _choose(_stub(lambda _: {"BM-2": 0.3}, lambda tube: 60.0 if tube.od_m > 0.0225 else 24.0, cover_n=38.0))
    assert _named(choice.tube) == (25, 23) and choice.push_n == 38.0


def test_a_boom_that_is_loose_in_its_mounts_is_no_choice() -> None:
    """Nor one whose tail could not be judged: the check of its holes is missing then. No shorter arm cures either."""
    real = flat_kit("g1").kit
    for changed, said in ((dataclasses.replace(real, boom=BoomReport((), ("the hole of BM-1 does not fit",))), "BM-1"),
                          (dataclasses.replace(real, tail=MountReport((), ("TS-V does not go through",))), "TS-V")):
        with pytest.raises(KitUnavailable, match=said) as refused:
            _choose(lambda _: changed)
        assert not isinstance(refused.value, TailBoomRefusal)


def test_no_passing_tube_names_the_loads_and_the_arm() -> None:
    with pytest.raises(TailBoomRefusal) as refused:
        _choose(_stub(lambda _: {"BM-2's glue": 1.7}))
    built = flat_kit("g1")
    moment, torque = tail_boom_loads(built.sizing, built.layout, S)
    said = str(refused.value)
    assert f"{built.sizing.tail_arm_m / built.sizing.mean_chord_m:.2f} wing chords" in said
    assert f"{moment:.1f} N·m" in said and f"{torque:.1f} N·m" in said and "BM-2's glue" in said and "1.70" in said
    assert all(f"{1e3 * t.od_m:g}x{1e3 * t.id_m:g} mm" in said for t in boom_tubes(S))
    assert refused.value.cause == "tail_boom" and refused.value.grows is None


def test_a_tube_too_fat_for_the_tail_cone_is_skipped() -> None:
    """Not built at all: a hole for it leaves the cone's mount less than its web. Every tube that fits is still tried."""
    built, seen = flat_kit("g1"), []
    stock = S.model_copy(update={"tubes": (*S.tubes, TubeStock(od_m=0.060, id_m=0.058))})
    stub = _stub(lambda _: {"BM-2": 1.02})

    def build(layout: AircraftLayout) -> Kit:
        seen.append((round(1e3 * layout.tail_boom.diameter_m), round(1e3 * layout.tail_boom.bore_m)))
        return stub(layout)
    with pytest.raises(TailBoomRefusal, match="60x58 mm: the tail cone"):
        tail_boom_choice(built.sizing, built.layout, stock, None, build)
    assert (60, 58) not in seen and len(seen) == len(boom_tubes(stock)) - 1


def test_a_tube_too_weak_by_the_plain_rule_is_not_built() -> None:
    """The tail's bending and twist along the free boom (R26) are worked out before a kit is."""
    built, seen = flat_kit("g1"), []
    heavy = built.sizing.model_copy(update={"v_stall_ms": 9.0 * built.sizing.v_stall_ms})
    weak = [t for t in boom_tubes(S) if tail_boom_ratio(t, heavy, built.layout, S) > 1.0]

    def build(layout: AircraftLayout) -> Kit:
        seen.append(tail_boom_tube(layout.tail_boom, S))
        return _stub(lambda _: {"BM-2": 0.5})(layout)
    choice = tail_boom_choice(heavy, built.layout, S, None, build)
    assert weak and not set(weak) & set(seen) and choice.tube == seen[-1]


def test_a_kit_refused_for_something_else_keeps_its_own_words() -> None:
    """A shorter arm (Task 14) must not be the answer to a wing pin that has no place."""
    def build(_: AircraftLayout) -> Kit:
        raise StationRefusal("no station takes the wing's pin")
    with pytest.raises(StationRefusal, match="wing's pin"):
        _choose(build)


def test_a_kit_refused_for_one_tube_only_goes_on_to_the_next() -> None:
    def build(layout: AircraftLayout) -> Kit:
        if tail_boom_tube(layout.tail_boom, S) == _of(20, 18):
            raise KitUnavailable("the tail spars leave no room in the bore")
        return _stub(lambda _: {"BM-2": 0.5})(layout)
    choice = _choose(build)
    assert _named(choice.tube) == (22, 20) and choice.failed[0][1] == "the tail spars leave no room in the bore"


def test_without_a_tail_boom_there_is_nothing_to_choose() -> None:
    layout = dataclasses.replace(flat_kit("g1").layout, tail_booms=())
    with pytest.raises(ValueError, match="no tail boom"):
        _choose(_stub(lambda _: {}), layout=layout)


def _passes(kit: Kit) -> bool:
    rows = [c for c in (*kit.boom.checks, *kit.tail.checks) if c.by_tube]
    held = 1.0 / max(c.ratio for c in kit.boom.end_checks if c.by_tube != "part")
    return max(c.ratio for c in rows) <= 1.0 + 1e-9 and held >= 40.0


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_few_kits_find_what_building_every_one_would(case: str) -> None:
    """The first kit, on the tube the layout has, tells how the others would do; only what it can't rule out is built."""
    seen: list[TubeStock] = []
    choice = _choose(_real(case, seen), case)
    built = flat_kit(case)
    every = [(t, _real(case)(boom_choice.on_tube(built.layout, t))) for t in boom_tubes(S)[:6]]
    assert choice.tube == next(tube for tube, kit in every if _passes(kit))
    assert len(seen) <= 3 and choice.kit is not None and _passes(choice.kit)
    rows = [c for c in (*choice.kit.boom.checks, *choice.kit.tail.checks) if c.by_tube]
    assert choice.ratio == max(c.ratio for c in rows) and choice.push_n == choice.kit.boom.end_push_n
    assert [tube for tube, _ in choice.failed] == [t for t in boom_tubes(S) if t.area_m2 < choice.tube.area_m2]


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_the_figures_worked_out_for_another_tube_rule_none_out_wrongly(case: str) -> None:
    kits = {t: _real(case)(boom_choice.on_tube(flat_kit(case).layout, t)) for t in (_of(25, 23), _of(22, 20), _of(24, 20))}
    start = _of(25, 23)
    for tube in (_of(22, 20), _of(24, 20)):
        real = {c.name: c.ratio for c in (*kits[tube].boom.checks, *kits[tube].tail.checks)}
        for check in (*kits[start].boom.checks, *kits[start].tail.checks):
            if check.by_tube is not None:
                guess = check.ratio * boom_choice.tube_share(check, start, tube)
                assert guess <= boom_choice.SURE[check.by_tube] * real[check.name], (check.name, tube)
                assert check.by_tube == "part" or guess >= 0.75 * real[check.name], (check.name, tube)


# --------------------------------------------------------------------------------------------- how far it bends ---
@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_the_tips_way_by_hand(case: str) -> None:
    """The tail's push at its own place and the motor at the end, on a boom held at its root."""
    built, tube = flat_kit(case), _of(25, 23)
    boom, tail_x = built.layout.tail_boom, built.layout.tail_surfaces[0].planform.x_ac_m
    ei = 70e9 * math.pi / 64.0 * (0.025**4 - 0.023**4)
    push, a, long = tail_boom_push_n(built.sizing, built.layout, S), tail_x - boom.x_start_m, boom.length_m
    want = push * a**2 * (3.0 * long - a) / (6.0 * ei)
    assert boom_tip_deflection_m(tube, built.sizing, built.layout, S, None) == pytest.approx(want)
    tip = BoomTipMass(0.1, boom.x_end_m)
    motor = 0.1 * 9.80665 * 4.0 * long**3 / (3.0 * ei)
    assert boom_tip_deflection_m(tube, built.sizing, built.layout, S, tip) == pytest.approx(want + motor)


def test_a_soft_root_adds_its_turn() -> None:
    built, tube = flat_kit("g1"), _of(25, 23)
    boom, tail_x = built.layout.tail_boom, built.layout.tail_surfaces[0].planform.x_ac_m
    at = boom.x_start_m + 0.08
    stiff = boom_tip_deflection_m(tube, built.sizing, built.layout, S, None, RootStiffness(math.inf, math.inf, at))
    soft = boom_tip_deflection_m(tube, built.sizing, built.layout, S, None, RootStiffness(1500.0, 250.0, at))
    push = tail_boom_push_n(built.sizing, built.layout, S)
    assert soft - stiff == pytest.approx(push * (tail_x - at) / 1500.0 * (boom.x_end_m - at))
    assert stiff < boom_tip_deflection_m(tube, built.sizing, built.layout, S, None)


def test_a_stiffer_tube_or_a_shorter_boom_always_bends_less() -> None:
    rng, built = random.Random(SEED), flat_kit("g1")
    for _ in range(RANDOM_CASES):
        a, b = rng.sample(boom_tubes(S), 2)
        ways = [boom_tip_deflection_m(t, built.sizing, built.layout, S, None) for t in (a, b)]
        assert (ways[0] < ways[1]) == (a.second_moment_m4 > b.second_moment_m4)
