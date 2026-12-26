"""The built-up V-tail's panels, built by the tail-part builders themselves (Task 13g fix round 1). No surviving design
builds a whole built-up V-tail kit (g2_vtail's wing refuses at its socket and its pin, g1_epp_hand's tail is foam), so
these run on saved g2_vtail's sizing and layout, rated to 12 m/s so that its wing spar plan exists, with the tail's
own parts: the panel ribs (`tail_ribs`), the root block (`tail_root_blocks`), the panel spars and the edge strips and
film of `build_kit`. They were the retired g1_vtail's kit tests (test_fabrication_kit_vtail)."""

import dataclasses
import math
import re
from functools import lru_cache
from typing import Any

import build123d as bd
import numpy as np
import pytest

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication import build_kit as bk
from src.tools.fabrication.boom_parts import tail_root_blocks
from src.tools.fabrication.kit import KitPart, KitUnavailable
from src.tools.fabrication.tail_parts import panel_start_m, root_block_face_m, tail_ribs
from src.tools.fabrication.tail_spars import tail_spar_tubes
from src.tools.fabrication.tubes import tail_boom_tube
from tests.cad_helpers import _fitted_layout, hole_diameters, part_solid, tube_solid
from tests.kit_helpers import SETTINGS
from tests.reference_designs import saved_kit_design

STATION: float = 0.35  # saved g2_vtail's balanced station (test_fabrication_kit_vtail's VTAIL_WING_STATIONS)
RATED_MS: float = 12.0  # a gust rating at which its wing spar plan is chosen (at the full gust its socket refuses)
TOUCH_M: float = 1e-6  # glued faces: solids meet within this distance


@dataclasses.dataclass(frozen=True)
class Tail:
    layout: Any
    parts: dict[str, KitPart]
    tubes: dict[str, Any]
    edges: tuple[Any, ...]
    covering: tuple[Any, ...]


@lru_cache(maxsize=None)
def _tail(station: float = STATION) -> Tail:
    _, sizing, bom = saved_kit_design("g2_vtail")
    sizing = sizing.model_copy(update={"gust_rating_ms": RATED_MS})
    layout = _fitted_layout(sizing, bom, station, with_propeller=True)
    airfoil, tail = load_airfoil(layout.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    spar = bk.stiffened_spar_plan(sizing, layout, airfoil, SETTINGS, strict_pin=False)
    spars = tail_spar_tubes(sizing, layout, tail, SETTINGS)
    parts = (*tail_ribs(layout, tail, spars, SETTINGS), *tail_root_blocks(layout, spars, SETTINGS))
    rods = {t.label: t for t in bk._tail_spars(layout, tail, spars, SETTINGS)}
    edges = tuple(bk._edge_strips(layout, spar, airfoil, tail, SETTINGS))
    covering = tuple(bk.kit_covering(layout, airfoil, spar, SETTINGS))
    return Tail(layout, {p.label: p for p in parts}, rods, edges, covering)


def _vtail_surface(layout: Any) -> Any:
    return next(t for t in layout.tail_surfaces if t.name == "vtail_pair")


def test_vtail_ribs_stand_square_to_their_panel() -> None:
    """Each panel's ribs lie in planes normal to its span direction (0, +-cos G, sin G); the left panel mirrors the
    right one."""
    c = _tail()
    g = math.radians(_vtail_surface(c.layout).dihedral_deg)
    right = sorted(label for label in c.parts if re.fullmatch(r"VR-\d\d", label))
    left = [label.replace("VL-", "VR-") for label in c.parts if re.fullmatch(r"VL-\d\d", label)]
    assert right and right == sorted(left)
    for label in right:
        for name, side in ((label, 1.0), (label.replace("VR-", "VL-"), -1.0)):
            loc = c.parts[name].location
            normal = np.array(tuple((loc * bd.Location((0.0, 0.0, 1.0))).position - loc.position))
            assert abs(np.dot(normal, (0.0, side * math.cos(g), math.sin(g)))) == pytest.approx(1.0, abs=1e-9), name
        mirrored = part_solid(c.parts[label], SETTINGS).mirror(bd.Plane.XZ).bounding_box()
        box = part_solid(c.parts[label.replace("VR-", "VL-")], SETTINGS).bounding_box()
        assert tuple(mirrored.min) == pytest.approx(tuple(box.min), abs=1e-9)
        assert tuple(mirrored.max) == pytest.approx(tuple(box.max), abs=1e-9)


def test_vtail_root_block_rings_the_boom_and_carries_both_root_ribs() -> None:
    """`VR-1` is a ply clamp threaded on the tail boom; each panel's root rib is glued to one of its two faces at
    +-G, and each panel spar starts at that face."""
    c = _tail()
    block = c.parts["VR-1"]
    boom = tail_boom_tube(c.layout.tail_boom, SETTINGS)
    assert block.family == "clamp"
    assert hole_diameters(block.outline) == pytest.approx([boom.od_m + SETTINGS.fit_clearance_m], abs=1e-9)
    solid = part_solid(block, SETTINGS)
    for rib, spar in (("VR-01", "TS-VR"), ("VL-01", "TS-VL")):
        assert solid.distance_to(part_solid(c.parts[rib], SETTINGS)) < TOUCH_M, rib
        assert solid.distance_to(tube_solid(c.tubes[spar])) < SETTINGS.sheet_for("rib").thickness_m, spar


def test_vtail_edge_strips_and_film() -> None:
    """The V-tail's panels get their own edge strips and the pair its film; no horizontal tail or fin covering.
    (The kit's mass items, which the whole kit books, are not reached without a whole kit.)"""
    c = _tail()
    for kind in ("le", "te"):
        strips = sorted(s.label for s in c.edges if s.kind == kind)
        assert strips == sorted(f"{kind.upper()}-{s}" for s in ("WR", "WL", "VR", "VL"))
    films = {cover.label for cover in c.covering if cover.kind == "film"}
    assert {"film_wing", "film_vtail_pair"} <= films and not films & {"film_htail", "film_vtail"}


def test_skin_governed_vtail_root_still_meets_its_root_block() -> None:
    """Where the V-tail root chord lies over the pod's tail cone the fuselage skin, not the boom web, sets the panels'
    root station: on g2_vtail at 0.35, 82 mm out (g1_vtail's case was at 0.30). VR-1's faces move out with it: both
    root ribs are still glued to it and both spars still butt it (no disconnected joint)."""
    c = _tail(0.35)
    surface = _vtail_surface(c.layout)
    assert panel_start_m(c.layout, surface, SETTINGS) > root_block_face_m(c.layout, SETTINGS) + 0.01  # the skin governs
    block = part_solid(c.parts["VR-1"], SETTINGS)
    for rib, spar in (("VR-01", "TS-VR"), ("VL-01", "TS-VL")):
        assert block.distance_to(part_solid(c.parts[rib], SETTINGS)) < TOUCH_M, rib
        assert block.distance_to(tube_solid(c.tubes[spar])) < SETTINGS.sheet_for("rib").thickness_m, spar


def test_a_panel_rib_clashing_with_a_fuselage_part_refuses_the_kit() -> None:
    """No relief exists for the V-tail root in a former: a panel rib clashing makes the kit unavailable, naming both
    parts (constructed former F-9 through the rib's middle)."""
    from src.tools.fabrication.formers import station_location
    from src.tools.fabrication.rib_outline import rect_face

    solid = part_solid(_tail().parts["VR-01"], SETTINGS)
    box = solid.bounding_box()
    former = KitPart("F-9", "former", rect_face(-1.0, -1.0, 1.0, 1.0), station_location((box.min.X + box.max.X) / 2.0))
    with pytest.raises(KitUnavailable, match=r"VR-01: the V-tail root inside the tail cone runs into F-9"):
        bk._check_tail_root_clear((("VR-01", solid),), (former,), SETTINGS)
