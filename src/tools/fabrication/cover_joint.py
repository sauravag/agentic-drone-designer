"""How a flat pod's two tabbed formers hold on to its balsa cover (SI): their own edges and the plywood doublers beside
them (`cover_doublers`), measured as cut (`joint`) and checked against the wing's load (`checks`). COVER_SPREAD_BASIS has
the finite-element model behind the factors for the cover."""

import dataclasses
from dataclasses import dataclass
from typing import Callable, Final, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.cover_doublers import PREFIXES, flat_top_m, inner_face_m
from src.tools.fabrication.flat_box import COVER_SHEET_M, COVER_STRIP_M
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.nose_mount import CHEEK_PREFIX
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.rib_outline import common, rect_face, shape_area
from src.tools.fabrication.side_plate_geometry import EDGE_STEP_M
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tubes import FIT_EPS_M
from src.tools.fabrication.wing_joint_loads import JointCase
from src.tools.fabrication.wood_basis import BALSA_ROLLING_SHEAR_PA, BALSA_SHEAR_PA
from src.tools.sizing.pod_shape import PodShape

COVER_SPREAD: Final[float] = 1.17
COVER_SPREAD_BARE: Final[float] = 2.0
COVER_SPREAD_BASIS: Final[str] = (
    "our own plane-stress finite-element model, 2026-12-23, of one side of the cover on each of the four Group 1 pods: "
    "balsa with the elastic ratios of the Wood Handbook's table 5-1, the load on the upper half of the fore former, "
    "half of it going each way along the pod, the sleeve's hole cut out, the top and bottom covers as flanges, the "
    "crutch and the stringers left out. The greatest shear, averaged over 50 mm of a cross-section as in the 2 x 2 "
    "inch block of the standard shear test (ASTM D143) that the strength comes from, was 1.65 to 1.96 times the "
    "cross-section's average without doublers and 1.10 to 1.16 times with them, the same on 1.5, 1.0 and 0.75 mm "
    "meshes.")
SPOT_STRIP: Final[float] = 1.5
SPOT_SHEET: Final[float] = 1.16
SPOT_BASIS: Final[str] = (
    "the same model, the greatest shear averaged over a square of 3 mm, on 1.5 and 0.75 mm meshes: 1.43 to 1.50 times "
    "the cross-section's average with the strip ahead of the fore former, at the crutch (g1_epp_hand, g1_hand); 1.15 "
    "times on g1_hand with a sheet of 30 mm there as well, past the crutch. A sheet of 80 mm did less good (1.25 over "
    "4.5 mm): its own end then draws the load")
WAYS: Final[int] = 2  # the former's load goes into the cover ahead of it and behind it
WAYS_BASIS: Final[str] = (
    "an assumption: half goes each way. How it divides depends on where the weight sits in the pod, and nothing here "
    "works that out")
SPLIT: Final[str] = "its load split evenly fore and aft"
FORE_COVER: Final[str] = f"cover beside the fore former, {SPLIT}"
FORE_SPOT: Final[str] = f"cover beside the fore former at its worst spot, {SPLIT}"
PIN_COVER: Final[str] = f"cover beside the pin former, {SPLIT}"
HALVES: Final[int] = 2  # at most half of it goes past the crutch into the lower half of the pod


@dataclass(frozen=True)
class Seat:
    """How one tabbed former hands its load to the cover on one side, as cut."""

    edge_m2: float  # its own edge on the cover, above the crutch
    lap_m2: float  # its doublers on the cover
    butt_m2: float  # its doublers against its faces, above the crutch
    neck_m2: float = 0.0  # of the doubler where it passes the crutch


@dataclass(frozen=True)
class CoverJoint:
    height_m: float  # of the cover's side
    cover_m: float
    fore: Seat
    pin: Seat
    sheet_ahead_m: float = 0.0  # how long the sheet ahead of the fore former is
    cheek_ahead: bool = False  # a nose's cheek stands in for the strip ahead of the fore former (`_cheek_end`)


# ---------------------------------------------------------------------------------------------- the measures ---
Crossed = Callable[[Sequence[bd.Face], float, tuple[float, float]], float]  # `flat_box_geometry._crossed_m`


def _neck_m(sheet: bd.Face) -> float:
    line = bd.Edge.make_line((-1.0, 0.0, 0.0), (10.0, 0.0, 0.0)).intersect(sheet)
    pieces = line if isinstance(line, list) else ([] if line is None else [line])
    return sum(edge.length for piece in pieces for edge in piece.edges())


def _cheek_end(cheek: Optional[KitPart], low_m: float, top_m: float) -> Optional[KitPart]:
    """Where a blunt nose's cheek ends at the fore former, the strip ahead of it is left out (`cover_doublers.
    cheek_takes_strip`): the cheek, plate stock glued to the cover in its whole length, counts in its place over the
    strip's length from the crutch up, no more (Task 13p). None without a cheek."""
    if cheek is None:
        return None
    end = cheek.outline.bounding_box().max.X
    piece = common(cheek.outline, rect_face(end - COVER_STRIP_M, low_m, end, top_m))
    return None if piece is None else dataclasses.replace(cheek, outline=piece.faces()[0])


def joint(pod: PodShape, by_label: Mapping[str, KitPart], fore: Sequence[Sequence[bd.Face]], pin: Sequence[bd.Face],
          crossed: Crossed, settings: FabricationSettings) -> CoverJoint:
    """The formers' hold on the cover, the weaker side's figures. `fore`: the outlines of the fore former's sheets, from
    the plate forwards; `pin`: those of the former behind the pin. A doubler that is missing counts as nothing."""
    face_y, former_t = inner_face_m(pod, settings), settings.sheet_for("former").thickness_m
    low, top = 0.5 * settings.sheet_for("crutch").thickness_m, flat_top_m(pod)

    def edge_m2(sheets: Sequence[Sequence[bd.Face]], side: int) -> float:
        return sum(crossed(faces, side * (face_y - EDGE_STEP_M), (low, top)) for faces in sheets) * former_t

    def lap_m2(part: Optional[KitPart]) -> float:
        return 0.0 if part is None else shape_area(part.outline)

    def butt_m2(part: Optional[KitPart], former: Sequence[bd.Face], side: int, x_way: int) -> float:
        """The part's edge against the former: at its aft end (1) or its front end (-1)."""
        if part is None:
            return 0.0
        t, box = settings.sheet_for(part.family).thickness_m, part.outline.bounding_box()
        x = box.max.X - EDGE_STEP_M if x_way > 0 else box.min.X + EDGE_STEP_M
        own = common(part.outline, rect_face(x - EDGE_STEP_M, low, x + EDGE_STEP_M, top))
        if own is None:
            return 0.0
        levels = own.bounding_box()
        return crossed(former, side * (face_y - 0.5 * t), (levels.min.Y, levels.max.Y)) * t
    found: dict[int, tuple[Seat, Seat]] = {}
    cheek_ahead = False
    for side, prefix in PREFIXES.items():
        ahead, behind, aft, sheet = (by_label.get(f"{prefix}{n}") for n in (1, 2, 3, 4))
        if ahead is None:
            ahead = _cheek_end(by_label.get(f"{CHEEK_PREFIX}{prefix[-1]}"), low, top)
            cheek_ahead = cheek_ahead or ahead is not None
        neck = 0.0 if behind is None else _neck_m(behind.outline) * settings.sheet_for(behind.family).thickness_m
        found[side] = (Seat(edge_m2(fore, side), (lap_m2(ahead) if sheet is None else lap_m2(sheet)) + lap_m2(behind),
                            butt_m2(ahead, fore[-1], side, 1) + butt_m2(sheet, fore[-1], side, 1)
                            + butt_m2(behind, fore[0], side, -1), neck),
                       Seat(edge_m2([pin], side), lap_m2(aft), butt_m2(aft, pin, side, -1)))

    def least(place: int) -> Seat:
        return Seat(*(min(getattr(found[side][place], field.name) for side in found)
                      for field in dataclasses.fields(Seat)))
    cover_t = settings.fuselage_cover_thickness_m
    longer = [0.0 if (sheet := by_label.get(f"{prefix}4")) is None else sheet.outline.bounding_box().size.X
              for prefix in PREFIXES.values()]
    return CoverJoint(2.0 * (pod.full_section.half_height_m - cover_t), cover_t, least(0), least(1), min(longer),
                      cheek_ahead)


# ------------------------------------------------------------------------------------------------ the checks ---
Load = Callable[[JointCase], float]


def checks(cover: CoverJoint, fore_n: Load, pin_n: Load, cases: Sequence[JointCase],
           settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The cover beside each tabbed former, and the glue that takes the former's load there. `fore_n`, `pin_n`: what one
    tab puts on its former, up or down."""
    def row(name: str, load: Load, factor: float, area_m2: float, allowable_pa: float) -> TabCheck:
        return tabs.worst_case(name, cases, load, lambda n: tabs.ratio(factor * n, area_m2, allowable_pa, settings))
    section = cover.height_m * cover.cover_m
    glue = tabs.ply_glue_pa(settings)
    spot = SPOT_SHEET if cover.sheet_ahead_m >= COVER_SHEET_M - FIT_EPS_M else SPOT_STRIP
    spread = COVER_SPREAD
    if cover.cheek_ahead:  # the model's strip runs the side's full height above the crutch; a cheek 35 mm of it
        spread = spot = COVER_SPREAD_BARE
    rows = [row(FORE_COVER, fore_n, spread / WAYS, section, BALSA_SHEAR_PA),
            row(FORE_SPOT, fore_n, spot / WAYS, section, BALSA_SHEAR_PA),
            row(PIN_COVER, pin_n, COVER_SPREAD_BARE / WAYS, section, BALSA_SHEAR_PA),
            row("cover doubler past the crutch", fore_n, 1.0 / HALVES, cover.fore.neck_m2, PLY_TENSILE_ALLOW_PA)]
    for place, load, seat in (("fore", fore_n, cover.fore), ("pin", pin_n, cover.pin)):
        rows += [row(f"{place} former's glue to the cover", load, 1.0, seat.edge_m2 + seat.lap_m2,
                     BALSA_ROLLING_SHEAR_PA),
                 row(f"{place} former's glue to its cover doublers", load, 1.0, seat.butt_m2, glue)]
    return tuple(rows)
