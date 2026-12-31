"""Laser-cut airframe kit model: flat ply parts, stock tubes and linear stock (SI units, metres).

Frame convention (Tasks 3-9 rely on it):
- Aircraft frame: x aft from the nose, y right, z up.
- `KitPart.outline` is the nominal cut shape (no kerf) as a planar `Face` in the part's own XY plane.
  Ribs: local x runs aft along the chord from the leading edge, local y is the airfoil thickness
  direction (up for wing / horizontal-tail ribs, aircraft +y for fin ribs), origin at the leading edge.
- `KitPart.location` maps local coordinates into the aircraft frame. The part's 3D solid is the outline
  extruded along local +Z by its sheet thickness (`settings.sheet_for(part.family).thickness_m`), then
  moved by `location`. Wing and horizontal-tail ribs use a +90 deg rotation about x, so local +Z points
  to aircraft -y. Their location origin sits t/2 outboard of the rib station (t = sheet thickness), so
  the slab spans [y - t/2, y + t/2], centred on the station; a panel's root rib (`WR-01`, `HR-01`)
  instead lies just outboard of its root station, spanning [y_root, y_root + t], so it stays outside the
  fuselage skin or tail boom. Left-panel parts reuse the right-panel outline and are placed so their
  solids are exact y-mirrors of the right-panel solids (for ribs the origin y is t - y_right).
  Fin ribs (`V-…`) and flat plates are unrotated: they extrude upward (+z) from their origin.
- Pieces of one split rib (e.g. `WR-07` and its aileron part `WR-07A`) share the same location, so the
  pieces sit side by side exactly as cut from the full rib.
- `FoamPart.solid` (EPP wing and tail panels, control surfaces, nose block, belly pad) is already in the aircraft
  frame. Its section profiles (`root_profile`, `tip_profile`) are planar faces in the section's own XY: local x aft
  along the chord from the leading edge, local y the thickness direction, as a rib at that station would be cut.
- A V-tail panel's ribs (`VR-…`, `VL-…`) stand square to the panel's span direction (0, +-cos G, sin G): the right
  panel's are turned 90 + G deg about x (local +Z points inboard along the panel), the left panel's 90 - G deg (local
  +Z points outboard), so the left solids are exact y-mirrors of the right ones.
"""

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, Optional

import build123d as bd

from src.schemas.fabrication import UNCHECKED_KIT_LOAD_CASES_TEXT, FabricationSettings, PartFamily, TubeStock
from src.schemas.structure import StructureChecks
from src.tools.fabrication.tubes import KitUnavailable, Overwrap, SparPlan
from src.tools.fabrication.wing_retention import WingBolt

if TYPE_CHECKING:  # belly_window imports this module's CoverSurface and LinearStock
    from src.tools.fabrication.belly_window import BellyWindow
    from src.tools.fabrication.boom_end import BoomReport
    from src.tools.fabrication.hatch import Hatch
    from src.tools.fabrication.landing_checks import LandingReport
    from src.tools.fabrication.side_plate_tabs import TabGeometry, TabReport
    from src.tools.fabrication.slider_mounts import MountReport

__all__ = ["BOOM_MOTOR_WIRING_NOTE", "Box2", "CoverSurface", "FOLDING_PROP_NOTE", "FoamKind", "FoamPart", "Kit",
           "KitPart", "KitUnavailable", "LinearStock", "OVERWRAP_LABEL", "Overwrap", "Strap", "TAIL_CONE_SLOT_NOTE",
           "TubePart",
           "UNCHECKED_LOAD_CASES_NOTE", "Vec3", "WingBolt", "part_solid", "tube_solid", "with_clearance_notes"]

Vec3 = tuple[float, float, float]
Box2 = tuple[float, float, float, float]  # (x0, y0, x1, y1) in a part's local XY
# "spar_insert": a bonded flush insert inside a wing spar member; "spar_sleeve": the EPP root bonded over the next
# member, which runs through it from the centreline (Task 6d).
TubeRole = Literal["spar", "spar_insert", "spar_sleeve", "socket", "tail_boom", "tail_spar", "lift_boom", "pin",
                   "overwrap"]
OVERWRAP_LABEL: Final[str] = "OW-1"
LinearKind = Literal["stringer", "le", "te"]
CoverKind = Literal["film", "fuselage", "dbox"]
FoamKind = Literal["panel", "control_surface", "nose_block", "belly_pad"]
BOOM_MOTOR_WIRING_NOTE: Final[str] = "Motor wiring runs along the tail boom to the boom-end motor"
FOLDING_PROP_NOTE: Final[str] = "Folding propeller required (belly landing)"
UNCHECKED_LOAD_CASES_NOTE: Final[str] = f"Load cases {UNCHECKED_KIT_LOAD_CASES_TEXT}"  # ruling K-54
TAIL_CONE_SLOT_NOTE: Final[str] = ("Slot the tail-cone covering for the V-tail panels: the root block VR-1 sits "
                                   "inside the pod's tail cone (a blended tail root)")


@dataclass(frozen=True)
class Notch:
    """A notch cut into a part from one of its edges, recorded where it is cut (`tail_lead_notch.cut_notch`), so that
    no rule has to recognise it by the shape of its outline: what it is for (`"lead"`: a servo's lead), the middle of
    its round top (the part's own x, y), its width, and the edge it opens on (+1 toward the part's own +y, -1 toward
    -y)."""

    purpose: str
    top_m: tuple[float, float]
    width_m: float
    opens: float


@dataclass(frozen=True)
class KitPart:
    label: str
    family: PartFamily
    outline: bd.Face
    location: bd.Location
    quantity: int = 1
    openings: tuple[Box2, ...] = ()  # component openings (local XY boxes) a bed split may cut straight through
    notches: tuple[Notch, ...] = ()  # notches cut from its edges, as recorded where they are cut (`Notch`)

    @property
    def area_m2(self) -> float:
        """Nominal outline area (holes removed) of one piece (m^2)."""
        return self.outline.area


def part_solid(part: KitPart, settings: FabricationSettings) -> bd.Solid:
    """The outline extruded along local +Z by its sheet thickness, moved into the aircraft frame."""
    thickness = settings.sheet_for(part.family).thickness_m
    return bd.Solid.extrude(part.outline, bd.Vector(0.0, 0.0, thickness)).moved(part.location)


@dataclass(frozen=True)
class TubePart:
    label: str
    role: TubeRole
    tube: TubeStock
    length_m: float
    start_m: Vec3
    axis: Vec3


def tube_solid(tube: TubePart) -> bd.Solid:
    """A hollow cylinder (a solid one for a rod) from `start_m` along `axis` for `length_m`."""
    plane = bd.Plane(origin=tube.start_m, z_dir=tube.axis)
    outer = bd.Solid.make_cylinder(tube.tube.od_m / 2.0, tube.length_m, plane)
    if tube.tube.id_m <= 0.0:
        return outer
    return outer.cut(bd.Solid.make_cylinder(tube.tube.id_m / 2.0, tube.length_m, plane)).solids()[0]


@dataclass(frozen=True)
class LinearStock:
    label: str
    kind: LinearKind
    section_area_m2: float
    density_kg_m3: float
    length_m: float
    start_m: Vec3
    end_m: Vec3


@dataclass(frozen=True)
class CoverSurface:
    """Covering laid uniformly over `surface` (aircraft frame). `area_m2` is the material area: a lifting
    surface's film covers both faces (2 x planform), so it is twice the planform `surface`'s area."""

    label: str
    kind: CoverKind
    surface: bd.Shape
    area_m2: float


@dataclass(frozen=True)
class FoamPart:
    """One EPP foam part (spec 6.5), aircraft frame. Panels and control surfaces: `span_m` along the panel,
    `root_chord_m` / `tip_chord_m` the chords of the sections it is cut from at its two ends, `root_profile` /
    `tip_profile` its end faces (with the spar channel), `channel_od_m` the spar channel's diameter at the root end
    (0 for a control surface), `hinge_fraction` the chord fraction of its control surface's hinge line (None when the
    part has none). Blocks: `span_m` their length along x, the chords their width, no profiles or channel; a belly pad
    that a belly window wider than it splits is a compound of its pieces (`foam_parts`)."""

    label: str
    kind: FoamKind
    solid: bd.Solid | bd.Compound
    density_kg_m3: float
    root_profile: Optional[bd.Face]
    tip_profile: Optional[bd.Face]
    span_m: float
    root_chord_m: float
    tip_chord_m: float
    channel_od_m: float
    hinge_fraction: Optional[float] = None

    @property
    def volume_m3(self) -> float:
        return self.solid.volume

    @property
    def mass_kg(self) -> float:
        """Solid volume x foam density (spec 6.7)."""
        return self.volume_m3 * self.density_kg_m3


@dataclass(frozen=True)
class Strap:
    """A bought strap that holds a part on its tray (`slider_mounts`): once round `loop_m` (across, up), whose lowest
    middle is `foot_m`."""

    label: str
    width_m: float
    thickness_m: float
    length_m: float
    kg_m2: float
    foot_m: Vec3
    loop_m: tuple[float, float]

    @property
    def mass_kg(self) -> float:
        return self.width_m * self.length_m * self.kg_m2


@dataclass(frozen=True)
class BoughtPart:
    """Something in the kit that is bought or shaped by hand: its mass (0 where it is booked elsewhere), its place and
    what the shopping list says."""

    label: str
    mass_kg: float
    center_m: Vec3
    size_m: Vec3
    words: str


@dataclass(frozen=True)
class WebCover:
    """A web under the kit's minimum (`kit_webs`) that a strength row covers: the wood between the opening in `part`
    whose middle is at `hole_m` (the part's own x, y) and the part's edge, which the row named `check` computed on
    `web_m` of wood and found at `ratio` of its limit (stated where the row is made)."""

    part: str
    hole_m: tuple[float, float]
    web_m: float
    check: str
    ratio: float


@dataclass(frozen=True)
class Kit:
    parts: tuple[KitPart, ...]
    tubes: tuple[TubePart, ...]
    linear: tuple[LinearStock, ...]
    covering: tuple[CoverSurface, ...]  # film, fuselage cover and D-box: area and where it lies (mass placement)
    spar: SparPlan
    joins: tuple[str, ...]  # human-readable, e.g. "C-1a + C-1b at x = 0.512 m"
    overwrap: Overwrap  # carbon cloth over the centreline socket mitre (R24)
    wing_bolt: WingBolt  # R36 wing retention: each side's bolt, for the build sheet
    notes: tuple[str, ...] = ()  # build-sheet notes (boom-end motor wiring, folding propeller)
    foam: tuple[FoamPart, ...] = ()  # EPP foam panels, control surfaces and blocks (none on a built-up airframe)
    # The spar insert lines among `notes` (`spar_inserts.insert_notes`; empty without an insert or sleeve): the CAD
    # record joins them (`CADArtifacts.spar_insert_note`).
    spar_insert_notes: tuple[str, ...] = ()
    # The built airframe's wing gust cases, tail gust loads and flutter estimates (`structure_checks.structure_checks`,
    # Task 10): the CAD record copies it (`CADArtifacts.structure_checks`).
    structure: Optional[StructureChecks] = None
    windows: tuple["BellyWindow", ...] = ()  # belly windows under payloads that look out of the pod
    hatches: tuple["Hatch", ...] = ()  # in a flat pod's top, fore to aft
    side_plates: Optional["TabReport"] = None  # the check of the plates that carry the wing (`side_plate_tabs`)
    tabs: Optional["TabGeometry"] = None  # a flat pod's wing box as cut (`flat_box_geometry`); None on a round pod
    landing: Optional["LandingReport"] = None  # a flat foam aircraft's belly landing (`landing_checks`)
    straps: tuple[Strap, ...] = ()  # a flat pod's, over the battery
    extras: tuple[BoughtPart, ...] = ()  # in a blunt nose (`nose_extras`); a flat pod's control servos
    nose: Optional["MountReport"] = None  # what a blunt nose holds (`nose_checks`)
    boom: Optional["BoomReport"] = None  # what holds a flat pod's tail boom (`boom_end`)
    tail: Optional["MountReport"] = None  # what holds the tail on a flat pod's boom (`tail_hold`)
    controls: Optional["MountReport"] = None  # what moves a flat pod's control surfaces (`control_servos`)
    mounts: Optional["MountReport"] = None  # what holds a flat pod's contents (`slider_mounts`)
    main_legs: Optional["MountReport"] = None  # a flat runway pod's main legs (`main_legs`)
    web_covers: tuple[WebCover, ...] = ()  # thin webs a strength row covers (`kit_webs`; `tail_hold`)

    def overwrap_halves(self) -> tuple[TubePart, ...]:
        """The overwrap as one tube per socket (wrapped OD over the socket OD), each lapping its socket from the
        centreline: where it lies, for mass placement and as a packing obstacle."""
        wrap = self.overwrap
        bore = TubeStock(od_m=wrap.od_m, id_m=wrap.od_m - 2.0 * wrap.layers * wrap.layer_thickness_m)
        return tuple(TubePart(OVERWRAP_LABEL, "overwrap", bore, wrap.lap_m, t.start_m, t.axis)
                     for t in self.tubes if t.role == "socket")

    def _covered_m2(self, kind: CoverKind) -> float:
        return sum(c.area_m2 for c in self.covering if c.kind == kind)

    @property
    def film_area_m2(self) -> float:
        """Film material area: both faces of the exposed wing and tails (2 x exposed planform)."""
        return self._covered_m2("film")

    @property
    def dbox_area_m2(self) -> float:
        """Balsa D-box material area (sheet over both faces of the leading edge, plus its shear web): 0 without one."""
        return self._covered_m2("dbox")

    @property
    def dbox_sheet_m(self) -> float:
        """The D-box balsa sheet thickness the stiffness check chose (`spar.dbox_thickness_m`): 0 without a D-box
        covering. A D-box covering on a spar that names no sheet is an inconsistent kit and raises."""
        if self.dbox_area_m2 <= 0.0:
            return 0.0
        if self.spar.dbox_thickness_m is None:
            raise ValueError("the kit has a D-box covering but its spar names no D-box sheet thickness")
        return self.spar.dbox_thickness_m

    @property
    def fuselage_cover_area_m2(self) -> float:
        """Fuselage cover area: the pod's lateral area less the belly windows' and the hatches' flat areas."""
        return self._covered_m2("fuselage")


def with_clearance_notes(kit: Kit, needs_folding_prop: bool) -> Kit:
    """The kit with the folding-propeller note added when the packed propeller clearance calls for one (any aircraft
    landing on its belly with the prop tip below the belly line); the same kit otherwise."""
    if not needs_folding_prop or FOLDING_PROP_NOTE in kit.notes:
        return kit
    return dataclasses.replace(kit, notes=(*kit.notes, FOLDING_PROP_NOTE))
