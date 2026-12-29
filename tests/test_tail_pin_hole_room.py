"""The pin's hole in a flat tail's root rib, when the tail's angle puts it near the rib's edge (rb-tail, 2026-12-29).

The tail's angle on the boom is in its root ribs: the pin's hole lies off the chord line by the pin's distance behind
the spar times the sine of that angle (`tail_joint._pin_hole`). g1's contents design with its wing x 1.2 (PODS["g1"],
station 0.36) asks its tail for more angle; the tail itself does not grow with the wing (HR-01's chord is 120.3 mm at
x 1.1 and at x 1.2) and the pin stands where the servo leaves room for it, 41.7 mm behind the spar. Its 3.2 mm hole
then lies 3.44 mm below the chord line, 66.6 mm behind the leading edge, where the rib is thinner than that: the kit
was refused with "a hole breaks out of rib HR-01", which names neither the hole nor a cure. It is a true limit of
the tail, so the refusal now says which hole, by how much and what would cure it."""

import math
import re
from typing import Final

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME  # noqa: E402
from src.tools.fabrication import tail_joint  # noqa: E402
from src.tools.fabrication.rib_outline import notched_profile  # noqa: E402
from src.tools.fabrication.tail_parts import panel_start_m  # noqa: E402
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402
from tests.pod_fixtures import flat_layout  # noqa: E402
from tests.test_tail_spar_end_general import STATION, _scaled  # noqa: E402

SAID: Final[re.Pattern[str]] = re.compile(
    r"the tail's pin (?P<pin>TP-\w+) does not fit in the root rib (?P<rib>\w+-01): .* its hole's middle lies "
    r"(?P<off>\d+\.\d+) mm (?P<way>below|above) the rib's chord line, (?P<back>\d+\.\d+) mm behind its leading edge, "
    r"and the (?P<dia>\d+\.\d+) mm hole would break out of the rib's (?:lower|upper) edge by (?P<by>\d+\.\d+) mm\. ")


def _seats(wing: float, root: float):
    sizing, bom = _scaled(wing, root)
    layout = flat_layout(sizing, bom, STATION)
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    return layout, tail_joint.seats(sizing, layout, tail, tail_spar_tubes(sizing, layout, tail, S), S)


@pytest.mark.parametrize("root", [1.0, 1.09])
def test_a_pin_hole_that_leaves_the_root_rib_is_refused_saying_which_by_how_much_and_the_cure(root):
    """The figures in the refusal are the rib's own: a circle of the stated size, at the stated place in the root rib's
    section, reaches past the section's edge by the stated amount (to the 0.01 mm it is given in)."""
    with pytest.raises(KitUnavailable) as refused:
        _seats(1.2, root)
    said = str(refused.value)
    found = SAID.search(said)
    assert found is not None, said
    assert (found["pin"], found["rib"]) == ("TP-H", "HR-01")
    assert "A deeper tail section at the pin, a pin nearer the spar" in said
    layout, _ = _seats(1.1, root)  # the same tail: only the angle differs
    surface = next(t for t in layout.tail_surfaces if t.name == "htail")
    chord = surface.planform.chord_at(panel_start_m(layout, surface, S))
    profile = notched_profile(load_airfoil(TAIL_AIRFOIL_NAME), chord, S)
    sign = -1.0 if found["way"] == "below" else 1.0
    middle = bd.Vertex(float(found["back"]) * 1e-3, sign * float(found["off"]) * 1e-3, 0.0)
    inside = profile.is_inside(bd.Vector(middle.X, middle.Y, 0.0))
    to_edge = middle.distance_to(profile.outer_wire()) * (1.0 if inside else -1.0)
    assert float(found["dia"]) == pytest.approx((tail_joint.PIN_OD_M + S.fit_clearance_m) * 1e3, abs=0.05)
    assert float(found["by"]) == pytest.approx((0.5 * float(found["dia"]) * 1e-3 - to_edge) * 1e3, abs=0.011)


def test_a_pin_hole_inside_its_root_rib_is_not_refused():
    """x 1.1: the same pin hole 2.42 mm below the chord line, inside the rib."""
    _, seats = _seats(1.1, 1.09)
    pin = next(s for s in seats if s.name == "HR").ribs.root_holes[0]
    assert pin.y_m == pytest.approx(-0.00242, abs=1e-5)
    assert math.isclose(pin.diameter_m, tail_joint.PIN_OD_M + S.fit_clearance_m)
