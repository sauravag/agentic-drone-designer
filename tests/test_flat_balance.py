"""How a flat pod's aircraft is balanced (pod and boom plan, Task 11c, fix round 1): the control servos weigh where they
sit, the battery is placed by the weights of the finished kit, and the build sheet says where the balance point is."""

import dataclasses
from pathlib import Path
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import cad_packer, mass_properties as mp  # noqa: E402
from src.tools.aero_cad.layout import layout_from_sizing  # noqa: E402
from src.tools.electrical import placement, servo_masses  # noqa: E402
from src.tools.electrical.wiring import servo_stations  # noqa: E402
from src.tools.fabrication.balance_words import BALANCE_TITLE, with_balance_note  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.pod_fixtures import S, closed_design, contents_design, flat_design, flat_layout  # noqa: E402
from tests.test_nose_mount import PODS, Packed, _np_offset, packed  # noqa: E402

CASES: Final[tuple[str, ...]] = ("g1", "g1_vtail")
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
    assert sum(at[0] > tail for at in stations.values()) == 2


def test_a_round_design_books_its_servos_as_before() -> None:
    sizing, bom = closed_design("g1")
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
def test_the_battery_is_placed_by_the_finished_kits_weights(tmp_path: Path) -> None:
    """g1_vtail with its wing at 0.44 of the pod: the battery has room both ways there, and landed 0.01 to 0.03 short of
    target while its trays, lids and straps were not weighed."""
    sizing, bom = contents_design("g1_vtail")
    design = flat_design(sizing, bom, PODS["g1_vtail"], 0.44)
    layout = flat_layout(design, bom, 0.44)
    aero = _synthetic_aero(layout, _np_offset("g1_vtail", design, layout))
    result = cad_packer.pack_layout(design, bom, aero, layout, _synthetic_oml(layout, tmp_path / "oml.step"), S)
    assert result.static_margin == pytest.approx(result.band.target, abs=0.006)
    assert result.interference_count == 0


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
                  "TR-batteryF", "TR-batteryB", "nose-heavy", "10 mm"):
        assert words in note, words
    battery = p.part("battery").mass_kg
    assert f"{1e3 * 0.010 * battery / p.result.mass.mass_kg:.1f} mm" in note
    assert fore < x < aft and p.result.is_balanced


def test_a_kit_with_a_round_pod_gets_no_such_note() -> None:
    p = packed("g1")
    result = dataclasses.replace(p.result, pod=layout_from_sizing(closed_design("g1")[0], 0.36).pod)
    assert with_balance_note(result, 0.2, 0.1) is result
