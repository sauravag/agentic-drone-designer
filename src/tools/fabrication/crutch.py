"""The laser-cut kit's crutch (frame convention: see `kit.py`; openings and frame: `formers`).

Crutch `C-1`: a horizontal 3 mm plate centred on z = 0 (it spans z = +-t/2), as wide as the pod inside
its covering, from the firewall's aft face to just aft of the last former (never into a round pod's boom mounts; in a
flat pod through the mount at the end of the full section, slotted for the boom: `boom_mounts`). Its
outline is in aircraft x, y, shifted by the plate origin x. In a flat pod its edges are notched where the cover's
doublers pass it (`cover_doublers`).
Every crutch side rail beside a component opening keeps at least `crutch_rail_min_m`
(R28: the rails carry fuselage bending; `crutch_rails`).
"""

from typing import Sequence

import build123d as bd

from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.placed import PAYLOAD_NAME
from src.tools.aero_cad.structure import STATION_EPS
from src.tools.fabrication.component_rooms import narrow_bars, rooms_x_m
from src.tools.fabrication import boom_mounts, nose_mount
from src.tools.fabrication.cover_doublers import crutch_notches
from src.tools.fabrication.crutch_rails import check_rails, plan_rails, tab_filled
from src.tools.fabrication.formers import (UP, WEB_TEXT, Cut, Frame, assert_web, cut_openings, former_tabs, overlaps,
                                           tab_span)
from src.tools.fabrication.kit import Box2, KitPart
from src.tools.fabrication.rib_outline import rect_face, single_face, through_rim
from src.tools.fabrication.tubes import KitUnavailable


def _cut_crutch_openings(outline: bd.Face, cuts: Sequence[Cut]) -> list[bd.Face]:
    """`cut_openings` for the crutch, whose openings within MIN_WEB_M of its outline are notches (`through_rim`).
    Formers and plates keep the closed-hole web rule: their notches also pass the D15 sliver check."""
    return cut_openings(outline, outline, [(name, through_rim(face, outline)) for name, face in cuts],
                        None, (), "C-1", "crutch")


def _crutch_edge(frame: Frame) -> list[tuple[float, float]]:
    """(x, half-width) vertices of the crutch's upper edge, fore to aft (the skin less the covering)."""
    x0, x1 = frame.crutch_x
    stations = sorted({x0, x1, *frame.layout.pod.corners_between(x0, x1)})
    return [(x, frame.inner_section(x).half_width_m) for x in stations]


def _crutch_outline(frame: Frame) -> bd.Face:
    upper = [(x, y, 0.0) for x, y in _crutch_edge(frame)]
    lower = [(x, -y, 0.0) for x, y, _ in reversed(upper)]
    return bd.Face(bd.Wire.make_polygon(upper + lower, close=True))


def _is_nose_camera(component: PlacedComponent) -> bool:
    """The camera under the nose (`placed.chin_payload`), not a payload inside the pod."""
    return component.name == PAYLOAD_NAME and not component.is_internal


def _crutch_openings(frame: Frame) -> list[tuple[PlacedComponent, Box2]]:
    """Footprint + COMPONENT_GAP_M (half each side) under each internal component and each component crossing
    the crutch plane, in aircraft x, y; an internal one's along the pod as `component_rooms` parts it."""
    x0, x1 = frame.crutch_x
    gap, half_t = COMPONENT_GAP_M / 2.0, frame.crutch_t_m / 2.0
    is_blunt = frame.layout.pod.has_blunt_nose  # the crutch then starts behind the camera
    hits = [c for c in frame.components if overlaps(c, 0, x0, x1, gap) and not (is_blunt and _is_nose_camera(c))
            and (c.is_internal or overlaps(c, 2, -half_t, half_t, gap))]
    rooms = rooms_x_m(frame.components, frame.settings.crutch_rail_min_m)  # an inside part's, with its tray's
    return [(c, (rooms[c.name][0] if c.name in rooms else c.x_min - gap,
                 c.center_m[1] - (c.size_m[1] + COMPONENT_GAP_M) / 2.0,
                 rooms[c.name][1] if c.name in rooms else c.x_max + gap,
                 c.center_m[1] + (c.size_m[1] + COMPONENT_GAP_M) / 2.0)) for c in hits]


def _crutch_slots(frame: Frame) -> list[Cut]:
    """Slots for the former tabs, each as wide as the former sheet (the wing-box plates sit in the formers)."""
    slots = []
    for i, x in enumerate(frame.former_stations, start=1):
        y0, y1 = tab_span(frame.tab_half_width(x))
        slots += [(f"F-{i:02d}", rect_face(x, a, x + frame.former_t_m, b)) for a, b in ((y0, y1), (-y1, -y0))]
    return slots


def _tab_footprints(frame: Frame) -> list[bd.Face]:
    """Where each half-former's tabs stand in the crutch plane (aircraft x, y): the tab's y span over the former's
    thickness at its station."""
    feet = []
    for x in frame.former_stations:
        for tab in former_tabs(frame.tab_half_width(x), UP, frame.crutch_t_m / 2.0):
            box = tab.bounding_box()  # former local: X is aircraft y
            feet.append(rect_face(x, box.min.X, x + frame.former_t_m, box.max.X))
    return feet


def _crutch_body(frame: Frame, outline: bd.Face, openings: Sequence[Cut]) -> bd.Face:
    """The crutch after its component openings. A component spanning the whole width near the nose (a chin
    payload) leaves only scraps ahead of it; those are dropped, so the crutch then starts behind it."""
    pieces = sorted(_cut_crutch_openings(outline, openings), key=lambda f: f.area)
    body = pieces[-1]
    start = body.bounding_box().min.X
    if any(p.bounding_box().max.X > start + STATION_EPS for p in pieces[:-1]):
        names = ", ".join(dict.fromkeys(name for name, _ in openings))
        raise KitUnavailable(f"C-1: the openings for the {names} cut the crutch apart")
    return body


def crutch_part(frame: Frame) -> KitPart:
    """The crutch: component openings, each rail kept at least crutch_rail_min_m wide along its whole length (rail
    tips trimmed, inner ends shortened within the gap allowance, else refused: `crutch_rails`, ruling K-51)."""
    least, edge = frame.settings.crutch_rail_min_m, _crutch_edge(frame)
    plans = [(c.name, plan_rails(c.name, box, edge, least, COMPONENT_GAP_M / 2.0,
                                 may_start_behind=_is_nose_camera(c)))
             for c, box in _crutch_openings(frame)]
    cuts = [(name, rect_face(*box)) for name, plan in plans for box in (plan.opening, *plan.trims)]
    body = _crutch_body(frame, _crutch_outline(frame), cuts)
    slots = _crutch_slots(frame)
    result = body.cut(*(face for _, face in slots), *crutch_notches(frame), *nose_mount.crutch_notches(frame),
                      *boom_mounts.crutch_slot(frame))
    for name, face in slots:
        assert_web(result, face, [face], None, f"C-1: the slot for {name} leaves less than {WEB_TEXT} of crutch")
    # K-53: R28 on the finished crutch, each slot a former tab really fills counted as closed (the tab is glued in)
    check_rails(single_face(result, "C-1"), [(name, plan.opening) for name, plan in plans], least,
                filled=tab_filled([face for _, face in slots], _tab_footprints(frame)))
    x0 = frame.crutch_x[0]
    face = single_face(result, "C-1").moved(bd.Location((-x0, 0.0, 0.0)))
    boxes = [plan.opening for _, plan in plans]
    tagged = tuple((b[0] - x0, b[1], b[2] - x0, b[3]) for b in boxes)  # the split may cut through these
    return KitPart("C-1", "crutch", face, bd.Location((x0, 0.0, -frame.crutch_t_m / 2.0)), openings=tagged)


def crutch_bar_notes(part: KitPart, bar_m: float) -> list[str]:
    """A line for the builder for each crossbar of the crutch between two openings narrower than a rail `bar_m`
    (`component_rooms`): it may be all that ties the crutch's halves together until it is glued in the pod."""
    front = part.location.position.X
    return [f"{part.label} has a bar only {width * 1e3:.1f} mm wide between two openings, "
            f"{(front + x + 0.5 * width) * 1e3:.0f} mm from the pod's front: handle the crutch with care until it is "
            "glued to the formers" for x, width in narrow_bars(part.openings, bar_m)]
