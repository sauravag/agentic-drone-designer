"""How each panel of a flat pod's tail stands on the tail boom, measured on the parts as cut (SI, aircraft frame).

**What holds a panel.** Its spar goes right through the boom and is glued in both walls, which so take its bending; a
pin behind it does the same and keeps the panel from turning about the spar. The panel's root rib, with a plate of
plywood on it, sits on both. Nothing else counts: a spar that ends at the boom, or butts on a plate threaded on it,
holds nothing but by a line of glue on a thin edge."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.fabrication.kit import Kit, KitPart, TubePart
from src.tools.fabrication.rib_outline import oblique_diameter_m
from src.tools.fabrication.surface_holes import LEAD_HOLE_M
from src.tools.fabrication.tail_parts import tail_panels
from src.units import MM_PER_M

BOOM_LABEL: Final[str] = "TB-1"  # `boom_parts`
SPAR_PREFIX: Final[str] = "TS-"  # `build_kit`
PIN_PREFIX: Final[str] = "TP-"  # `tail_joint`
PLUG_PREFIX: Final[str] = "TJ-"
ROOT_RIB: Final[str] = "-01"
ROOT_PLATE: Final[str] = "-RP"
MISS_M: Final[float] = 0.0005  # a tube this close to the boom's axis crosses it in the middle
OFF_M: Final[float] = 0.0003  # a hole this far off its rod is not its hole
LOOSE_M: Final[float] = 0.0006  # and wider than the rod by this much, neither
TOUCH_M: Final[float] = 1e-5


@dataclass(frozen=True)
class PanelHold:
    """One panel's root as cut."""

    name: str
    surface: PlacedTailSurface
    boom: TubePart
    spar: TubePart
    pin: TubePart
    has_rod: bool  # solid where the boom's walls press it: a rod, or a tube with a rod in it
    plug: Optional[TubePart]
    sheet_m: float  # the root rib and the plate on it, together
    face_m: float  # the root rib's inner face, from the boom's axis
    spar_to_pin_m: float  # at the boom's axis
    web_m: float  # the least wood round the pin's hole
    # each root part's pin hole as cut: (part, its middle in the part's own x, y, the wood from it to the part's edge)
    pin_holes: tuple[tuple[str, tuple[float, float], float], ...] = ()

    @property
    def lean(self) -> float:
        """How far the spar moves back for each metre out."""
        return self.spar.axis[0] / math.hypot(self.spar.axis[1], self.spar.axis[2])

    @property
    def pin_arm_m(self) -> float:
        """From the spar's line to the pin in the middle of the root rib and its plate, square to the spar."""
        return (self.spar_to_pin_m - self.lean * (self.face_m + 0.5 * self.sheet_m)) / math.hypot(1.0, self.lean)


def crossing_m(tube: TubePart, boom: TubePart) -> tuple[float, float]:
    """(how far along `tube` it comes nearest to the boom's axis, how near)."""
    y, z = tube.start_m[1] - boom.start_m[1], tube.start_m[2] - boom.start_m[2]
    _, ay, az = tube.axis
    along = -(y * ay + z * az) / (ay * ay + az * az)
    return along, math.hypot(y + along * ay, z + along * az)


def out_m(point: Sequence[float], spar: TubePart) -> float:
    """How far out along the spar's panel `point` lies: its y and z along the spar's own (the way a panel runs)."""
    _, ay, az = spar.axis
    return (point[1] * ay + point[2] * az) / math.hypot(ay, az)


def spar_end_out_m(spar: TubePart) -> float:
    """How far out the spar ends (`out_m`)."""
    return out_m(tuple(p + spar.length_m * a for p, a in zip(spar.start_m, spar.axis)), spar)


def panel_ribs(kit: Kit, name: str) -> list[KitPart]:
    """The panel's whole ribs (`<name>-NN`, not their pieces behind the hinge nor its root plate)."""
    return [p for p in kit.parts if p.label.startswith(f"{name}-") and p.label[-2:].isdigit()]


def goes_through(tube: TubePart, boom: TubePart) -> bool:
    along, miss = crossing_m(tube, boom)
    reach = 0.5 * boom.tube.od_m / math.hypot(tube.axis[1], tube.axis[2])
    x = tube.start_m[0] + along * tube.axis[0]
    return (miss <= MISS_M and along >= reach - TOUCH_M and tube.length_m - along >= reach - TOUCH_M
            and boom.start_m[0] < x < boom.start_m[0] + boom.length_m)


def _hole(part: KitPart, rod: TubePart, sheet_m: float) -> Optional[tuple[bd.Vector, float]]:
    """(middle, bore) of the part's hole round `rod`, in the part's own plane; None when there is none."""
    back = part.location.inverse()
    start = (back * bd.Location(rod.start_m)).position
    ahead = (back * bd.Location(tuple(a + b for a, b in zip(rod.start_m, rod.axis)))).position - start
    at = start + ahead * ((0.5 * sheet_m - start.Z) / ahead.Z)
    for wire in part.outline.inner_wires():
        box = wire.bounding_box()
        middle, bore = box.center(), max(box.size.X, box.size.Y)
        if math.hypot(middle.X - at.X, middle.Y - at.Y) <= OFF_M:
            slant = math.hypot(ahead.X, ahead.Y) / abs(ahead.Z)
            wide = oblique_diameter_m(rod.tube.od_m, sheet_m, slant)  # what a slanting rod needs
            return (middle, bore) if wide - TOUCH_M <= bore <= wide + LOOSE_M else None
    return None


def _web_m(part: KitPart, hole: tuple[bd.Vector, float]) -> float:
    middle, bore = hole
    return part.outline.outer_wire().distance_to(bd.Vertex(middle.X, middle.Y, 0.0)) - 0.5 * bore


def _butts(spar: TubePart, boom: TubePart) -> str:
    y, z = spar.start_m[1] - boom.start_m[1], spar.start_m[2] - boom.start_m[2]
    off = (math.hypot(y, z) - 0.5 * boom.tube.od_m) * MM_PER_M
    where = f"{off:.1f} mm outside the boom's wall" if off > 0.0 else "inside the boom"
    return (f"the spar {spar.label} ends {where} and does not go through both its walls, so nothing carries the "
            "panel's bending into the boom but glue on a thin edge")


def panel_hold(kit: Kit, surface: PlacedTailSurface, name: str,
               settings: FabricationSettings) -> tuple[Optional[PanelHold], list[str]]:
    """(the panel's root as cut, what is missing or loose, in words); no hold when it could not be measured."""
    tubes, parts = {t.label: t for t in kit.tubes}, {p.label: p for p in kit.parts}
    boom, spar, pin = (tubes.get(label) for label in (BOOM_LABEL, f"{SPAR_PREFIX}{name}", f"{PIN_PREFIX}{name}"))
    pin = tubes.get(f"{PIN_PREFIX}{name[:-1]}") if pin is None and len(name) > 1 else pin  # two halves on one pin
    if boom is None or spar is None:
        gone = [label for label, tube in ((BOOM_LABEL, boom), (f"{SPAR_PREFIX}{name}", spar)) if tube is None]
        return None, [f"{' and '.join(gone)}, which the kit does not have"]
    if not goes_through(spar, boom):
        return None, [_butts(spar, boom)]
    if pin is None or not goes_through(pin, boom):
        return None, [f"no pin behind the spar {spar.label} goes through the boom to keep the panel from turning"]
    return _on_both(parts, tubes, (boom, spar, pin), surface, name, settings)


def _on_both(parts: dict[str, KitPart], tubes: dict[str, TubePart], rods: tuple[TubePart, TubePart, TubePart],
             surface: PlacedTailSurface, name: str,
             settings: FabricationSettings) -> tuple[Optional[PanelHold], list[str]]:
    """The root rib and its plate on the spar and the pin."""
    boom, spar, pin = rods
    loose, depth, webs, faces, pins = [], 0.0, [], [], []
    for label in (f"{name}{ROOT_RIB}", f"{name}{ROOT_PLATE}"):
        part = parts.get(label)
        if part is None:
            loose += [f"{label}, which the kit does not have"]
            continue
        sheet = settings.sheet_for(part.family).thickness_m
        found = [_hole(part, rod, sheet) for rod in (spar, pin)]
        loose += [f"{label} has no hole that fits {rod.label}" for rod, hole in zip((spar, pin), found) if hole is None]
        depth, webs = depth + sheet, [*webs, *(_web_m(part, hole) for hole in found[1:] if hole is not None)]
        pins += [(label, (hole[0].X, hole[0].Y), _web_m(part, hole)) for hole in found[1:] if hole is not None]
        middle = (part.location * bd.Location((0.0, 0.0, 0.5 * sheet))).position
        out = ((middle.Y - boom.start_m[1]) * spar.axis[1] + (middle.Z - boom.start_m[2]) * spar.axis[2])
        faces += [out / math.hypot(spar.axis[1], spar.axis[2]) - 0.5 * sheet]
    if loose:
        return None, loose
    if abs(faces[1] - faces[0] - settings.sheet_for("rib").thickness_m) > OFF_M:
        return None, [f"{name}{ROOT_PLATE} does not lie on {name}{ROOT_RIB}"]
    plug = tubes.get(f"{PLUG_PREFIX}{name}")
    fills = plug is not None and goes_through(plug, boom) and abs(plug.tube.od_m - spar.tube.id_m) <= TOUCH_M
    apart = [tube.start_m[0] + crossing_m(tube, boom)[0] * tube.axis[0] for tube in (spar, pin)]
    return PanelHold(name, surface, boom, spar, pin, spar.tube.id_m <= 0.0 or fills, plug if fills else None, depth,
                     faces[0], apart[1] - apart[0], min(webs), tuple(pins)), []


def is_notched(surface: PlacedTailSurface) -> bool:
    """A flat tailplane's root ribs have a notch for the lead (as `tail_joint._is_flat_pair`, which cuts it); a fin's
    and a V-tail's have a hole."""
    plan = surface.planform
    return plan.is_symmetric and math.isclose(plan.dihedral_deg, 0.0, abs_tol=1e-9)


def has_lead_hole(kit: Kit, at: PanelHold, settings: FabricationSettings) -> bool:
    """Whether the panel's root rib has its servo lead's way out: on a flat tailplane the notch recorded where it was
    cut (`kit.Notch`); elsewhere a hole of LEAD_HOLE_M that no rod goes through (`tail_joint._lead_hole`)."""
    rib = next((p for p in kit.parts if p.label == f"{at.name}{ROOT_RIB}"), None)
    if rib is None:
        return False
    if is_notched(at.surface):
        return any(notch.purpose == "lead" for notch in rib.notches)
    sheet = settings.sheet_for(rib.family).thickness_m
    rods = [hole[0] for hole in (_hole(rib, rod, sheet) for rod in (at.spar, at.pin)) if hole is not None]
    for wire in rib.outline.inner_wires():
        box = wire.bounding_box()
        is_rod = any(math.hypot(box.center().X - m.X, box.center().Y - m.Y) <= OFF_M for m in rods)
        if not is_rod and abs(max(box.size.X, box.size.Y) - LEAD_HOLE_M) <= TOUCH_M:
            return True
    return False


def tail_holds(kit: Kit, layout: AircraftLayout,
               settings: FabricationSettings) -> tuple[tuple[PanelHold, ...], tuple[str, ...]]:
    """Every panel of the tail (`panel_hold`): the holds that could be measured, and what is wrong with the others."""
    found = [panel_hold(kit, surface, name, settings) for surface in layout.tail_surfaces
             for _, name in tail_panels(surface)]
    holds: Sequence[PanelHold] = [at for at, _ in found if at is not None]
    return tuple(holds), tuple(line for _, loose in found for line in loose)
