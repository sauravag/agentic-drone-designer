"""How a flat pod's aircraft is balanced (pod and boom plan, Task 11c, fix round 1): the control servos weigh where they
sit, the battery is placed by the weights of the finished kit, and the build sheet says where the balance point is."""

import dataclasses
from pathlib import Path
from tempfile import mkdtemp
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import cad_packer, mass_properties as mp  # noqa: E402
from src.tools.aero_cad.components import boom_obstacles  # noqa: E402
from src.tools.aero_cad.placed import COMPONENT_GAP_M  # noqa: E402
from src.tools.aero_cad.layout import layout_from_sizing  # noqa: E402
from src.tools.electrical import placement, servo_masses  # noqa: E402
from src.tools.electrical.wiring import servo_stations  # noqa: E402
from src.tools.fabrication.balance_words import BALANCE_TITLE, with_balance_note  # noqa: E402
from src.tools.fabrication import joint_assembly  # noqa: E402
from src.tools.fabrication.fuselage_parts import wing_box_mount  # noqa: E402
from src.tools.fabrication.joint_scene import Scene  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import S, closed_design, contents_design, flat_design, flat_layout  # noqa: E402
from tests.test_nose_mount import PODS, Packed, _np_offset, packed  # noqa: E402
from tests.test_nose_mount import STATIONS as NOSE_STATIONS  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1",)  # Task 13g: the wheeled g1_vtail is retired
FINISHED_PREFIXES: Final[tuple[str, ...]] = ("TR-", "P-")  # the trays and straps that only the finished kit has
SERVO_KG: Final[float] = 0.012


def _items(p: Packed) -> dict[str, mp.MassItem]:
    return {i.name: i for i in p.result.mass_items}


# ------------------------------------------------------------------------------------------------------ the servos ---
@pytest.mark.parametrize("case", CASES)
def test_each_control_servo_weighs_where_it_sits_and_nothing_is_added(case: str) -> None:
    p = packed(case)
    items, stations = _items(p), servo_stations(p.layout)
    assert {n for n in items if n.startswith("servo:")} == {f"servo:{n}" for n in stations}
    for name, at in stations.items():
        assert items[f"servo:{name}"].mass_kg == pytest.approx(SERVO_KG)
        assert items[f"servo:{name}"].cg_m == pytest.approx(at)
    booked = p.sizing.empty_mass_breakdown["systems"]
    assert items["systems"].mass_kg + SERVO_KG * len(stations) == pytest.approx(booked)
    tail = min(t.planform.x_le_root_m for t in p.layout.tail_surfaces)
    assert sum(at[0] > tail for at in stations.values()) == {"g1": 3}[case]


def _on_round(case: str):
    """The closed design on a round pod (Task 17b: closed g1 is flat since its regeneration, 2026-12-29)."""
    sizing, bom = closed_design(case)
    return sizing.model_copy(update={"pod": None, "wing_joint": None}), bom


def test_a_round_design_books_its_servos_as_before() -> None:
    sizing, bom = _on_round("g1")
    layout = layout_from_sizing(sizing, 0.36)
    assert layout.pod.is_round
    items = placement.avionics_bay(sizing, bom).systems_items((0.2, 0.0, 0.0))
    assert servo_masses.with_servos(items, layout) == items


def test_more_servos_than_the_systems_weigh_are_not_made_up() -> None:
    p = packed("g1")
    small = (mp.point_item("systems", 0.020, (0.2, 0.0, 0.0)),)
    found = servo_masses.with_servos(small, p.layout)
    assert sum(i.mass_kg for i in found) == pytest.approx(0.020) and all(i.mass_kg >= 0.0 for i in found)


# ----------------------------------------------------------------------------------------------- the battery's place ---
@pytest.mark.parametrize("case", CASES)
def test_the_battery_stands_as_far_aft_as_the_boom_lets_it_and_balances_inside_the_band(case: str) -> None:
    """On this fixture pod (687 mm, the tail at 4.0 chords since Task 12) the battery has one free place only,
    between the wing box and the tail boom's start, so the margin cannot reach the band's target (g1 0.129; Task 13e
    fix round 1 measured the solver's best 0.019 off it): the battery stands as
    far aft as the boom lets it, and the aircraft balances inside the band, nose-heavy of the target. (What the kit's
    weights do to it: the next test.)"""
    p = packed(case)
    result, battery = p.result, p.part("battery")
    boom_m = min(c.x_min for c in boom_obstacles(p.layout))  # what the solver keeps the battery off
    assert boom_m - battery.x_max == pytest.approx(COMPONENT_GAP_M, abs=1e-4)
    assert result.band.target < result.static_margin < result.band.maximum and result.interference_count == 0


# On a pod 10 % longer than the fixture's (798 mm), the battery stands clear of the boom with room both ways (probed
# 2026-12-26: g1 at 0.36 50 mm behind it), so the solver reaches the target.
LONGER: Final[dict[str, tuple[float, float]]] = {"g1": (1.1, 0.36)}  # (pod length x, station)
TARGET_TOL: Final[float] = 0.003


@pytest.mark.parametrize("case", CASES)
def test_on_a_longer_pod_the_battery_has_room_both_ways_and_balances_at_the_target(case: str) -> None:
    """The flat-balance check "target +- 0.003" (renamed in Task 13e, where the fixture pods give the battery one place
    only), re-hosted on the longer pod a balance search may give (Task 13b)."""
    # Arrange
    factor, station = LONGER[case]
    pod = dataclasses.replace(PODS[case], length_m=factor * PODS[case].length_m)
    sizing, bom = contents_design(case)
    design = flat_design(sizing, bom, pod, station)
    layout = flat_layout(design, bom, station)
    step = _synthetic_oml(layout, Path(mkdtemp()) / "oml.step")
    # Act
    result = cad_packer.pack_layout(design, bom, _synthetic_aero(layout, _np_offset(case, design, layout)), layout,
                                    step, S)
    # Assert: at the target, clear of the boom by more than the component gap, nothing in the way
    battery = next(c for c in result.components if c.name == "battery")
    boom_m = min(c.x_min for c in boom_obstacles(layout))
    assert abs(result.static_margin - result.band.target) <= TARGET_TOL, result.static_margin
    assert boom_m - battery.x_max > COMPONENT_GAP_M + 0.010
    assert result.interference_count == 0 and result.kit is not None


def _solves_weigh(monkeypatch: pytest.MonkeyPatch, case: str) -> list[set[str]]:
    """The airframe's items in each solve of the battery and the bay, in order, for a fresh packing."""
    seen: list[set[str]] = []
    real = cad_packer._solved_sliders

    def spy(inputs: object, airframe: object, *args: object, **kwargs: object) -> object:
        seen.append({item.name for item in airframe.items})  # type: ignore[attr-defined]
        return real(inputs, airframe, *args, **kwargs)  # type: ignore[arg-type]
    monkeypatch.setattr(cad_packer, "_solved_sliders", spy)
    sizing, bom = contents_design(case)
    design = flat_design(sizing, bom, PODS[case], NOSE_STATIONS[case])
    layout = flat_layout(design, bom, NOSE_STATIONS[case])
    step = _synthetic_oml(layout, Path(mkdtemp()) / "oml.step")
    cad_packer.pack_layout(design, bom, _synthetic_aero(layout, _np_offset(case, design, layout)), layout, step, S)
    return seen


def test_the_battery_is_solved_again_with_the_finished_kits_weights(monkeypatch: pytest.MonkeyPatch) -> None:
    """The battery and the bay are solved again with the finished kit's trays, lids and straps, which the first solve's
    airframe does not have (Task 11c fix round 1). Shown to fail with `cad_packer.WEIGHED_PASSES` at 0 (fix round 2):
    every solve then weighs the first airframe."""
    weighs = _solves_weigh(monkeypatch, "g1")
    finished = {name for name in weighs[-1] if name.startswith(FINISHED_PREFIXES)}
    assert {"TR-battery_groupF", "TR-battery_groupB"} <= finished, weighs[-1]
    assert not any(name.startswith(FINISHED_PREFIXES) for name in weighs[0]), weighs[0]


# --------------------------------------------------------------------------------------------------- the build sheet ---
@pytest.mark.parametrize("case", CASES)
def test_the_sheet_says_where_the_aircraft_balances_and_how_to_check(case: str) -> None:
    p = packed(case)
    (note,) = [n for n in p.kit.notes if n.startswith(BALANCE_TITLE)]
    x, mac = p.result.mass.cg_m[0], p.layout.wing.mac_m
    neutral = x + p.result.static_margin * mac
    fore, aft = neutral - p.result.band.maximum * mac, neutral - p.result.band.minimum * mac
    root = p.layout.wing.x_le_root_m
    for words in (f"{1e3 * x:.0f} mm behind the pod's front", f"between {1e3 * fore:.0f} and {1e3 * aft:.0f} mm",
                  f"{1e3 * (x - root):.0f} mm behind the front edge of the wing", "before you glue the battery's stops",
                  "TR-battery_groupF", "TR-battery_groupB", "nose-heavy", "10 mm"):
        assert words in note, words
    battery = p.part("battery").mass_kg
    assert f"{1e3 * 0.010 * battery / p.result.mass.mass_kg:.1f} mm" in note
    assert fore < x < aft and p.result.is_balanced
    assert ("the front of the foam cowl, not the spinner's tip" in note) is (case == "g1")


def test_a_kit_with_a_round_pod_gets_no_such_note() -> None:
    p = packed("g1")
    result = dataclasses.replace(p.result, pod=layout_from_sizing(_on_round("g1")[0], 0.36).pod)
    assert with_balance_note(result, 0.2, 0.1) is result


# ------------------------------------------------------------------------------------------- the battery's stops ---
@pytest.mark.parametrize("case", CASES)
def test_the_battery_s_stops_go_on_last_everywhere_on_the_sheet(case: str) -> None:
    """The balance note had them last, and the order of assembly and the note on the trays had them first."""
    p = packed(case)
    stops = ("TR-battery_groupF", "TR-battery_groupB")
    mount = wing_box_mount(p.layout, p.kit.spar, S)
    moves = joint_assembly.steps(p.kit.parts, p.kit.tubes, mount, p.kit.wing_bolt, p.layout.pod.height_m, S,
                                 [h.label for h in p.kit.hatches], [s.label for s in p.kit.straps])
    with_them = [k for k, move in enumerate(moves) if any(stop in move.text or stop in move.labels for stop in stops)]
    assert with_them == [len(moves) - 1] and set(moves[-1].labels) == set(stops)
    assert "balance the aircraft" in moves[-1].text and "put the battery in" in moves[-2].text
    scene = Scene(p.kit.parts, p.kit.tubes, p.kit.overwrap_halves(), p.kit.linear, S)
    assert joint_assembly.blocked(moves, scene, p.kit.tubes, p.result.components) == ()
    order = next(n for n in p.kit.notes if n.startswith("Order of assembly"))
    trays = next(n for n in p.kit.notes if n.startswith("Battery and avionics:"))
    assert order.index(stops[0]) > order.index("put the battery in")
    before, after = trays.split("Leave ", 1)
    assert not any(stop in before for stop in stops) and all(stop in after for stop in stops)
    assert "until the aircraft is balanced" in after and "TR-battery_groupR" in before
