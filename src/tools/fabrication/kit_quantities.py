"""The kit's purchase quantities (`kit/quantities.json`), from the kit and its nesting (spec §5.2 rule 3).

Pure bookkeeping: nothing here changes a part, a nesting or a mass. The sheets are the bed-sheets `nest` filled; the
cost estimate turns them into retail sheets (`src.tools.cost.kit_pricing`).
"""

import math
from collections import defaultdict
from pathlib import Path
from typing import Final, Mapping, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.kit_files import QUANTITIES_FILE
from src.schemas.kit_quantities import AreaUse, FoamUse, KitQuantities, SheetUse, StripUse, TubeUse
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.nesting import Placement
from src.tools.fabrication.tubes import WRAP_SIDES

OVERWRAP_LAP_SIDES: Final[int] = WRAP_SIDES  # the cloth laps onto both sockets (one constant with the mass formula)
DIM_DECIMALS: Final[int] = 9  # tube diameters are grouped after rounding away float noise (nm)
EMPTY: Final[float] = 0.0


def _part_sides_m(used: Sequence[Placement]) -> tuple[float, float]:
    """(longest side, largest shorter side) over the stock's part outlines, from their unrotated bounding boxes."""
    sizes = [p.part.outline.bounding_box().size for p in used]
    return max(max(b.X, b.Y) for b in sizes), max(min(b.X, b.Y) for b in sizes)


def _sheets(settings: FabricationSettings, placements: Mapping[str, Sequence[Placement]]) -> tuple[SheetUse, ...]:
    thickness = {s.name: s.thickness_m for s in settings.sheets}
    uses = []
    for stock, used in placements.items():
        if used:
            long_m, short_m = _part_sides_m(used)
            uses.append(SheetUse(stock=stock, thickness_m=thickness[stock], nested_sheets=len({p.sheet for p in used}),
                                 part_long_m=long_m, part_short_m=short_m))
    return tuple(uses)


def _tubes(kit: Kit) -> tuple[TubeUse, ...]:
    lengths: dict[tuple[float, float], float] = defaultdict(float)
    for t in kit.tubes:
        lengths[(round(t.tube.od_m, DIM_DECIMALS), round(t.tube.id_m, DIM_DECIMALS))] += t.length_m
    return tuple(TubeUse(od_m=od, id_m=idm, length_m=length) for (od, idm), length in sorted(lengths.items()))


def _strips(kit: Kit, settings: FabricationSettings) -> tuple[StripUse, ...]:
    sections = {"stringer": (settings.stringer_side_m, settings.stringer_side_m),
                "le": (settings.le_side_m, settings.le_side_m),
                "te": (settings.te_height_m, settings.te_chord_m)}
    uses = []
    for kind, (width, height) in sections.items():
        length = sum(s.length_m for s in kit.linear if s.kind == kind)
        if length > EMPTY:
            uses.append(StripUse(kind=kind, width_m=width, height_m=height, length_m=length))  # type: ignore[arg-type]
    return tuple(uses)


def _balsa_sheets(kit: Kit, settings: FabricationSettings) -> tuple[AreaUse, ...]:
    """Fuselage cover and D-box sheet by thickness: the same thickness is one stock, so their areas add."""
    areas: dict[float, float] = defaultdict(float)
    areas[settings.fuselage_cover_thickness_m] += kit.fuselage_cover_area_m2
    areas[kit.dbox_sheet_m] += kit.dbox_area_m2  # the ladder sheet the spar was stiffened with
    return tuple(AreaUse(thickness_m=t, area_m2=a) for t, a in sorted(areas.items()) if a > EMPTY)


def _overwrap_m2(kit: Kit) -> float:
    """Cloth to wrap both socket laps: layers x circumference at the wrapped OD x both sides x the lap."""
    wrap = kit.overwrap
    return wrap.layers * math.pi * wrap.od_m * OVERWRAP_LAP_SIDES * wrap.lap_m


def _foam(kit: Kit) -> tuple[FoamUse, ...]:
    volumes: dict[str, float] = defaultdict(float)
    for part in kit.foam:
        volumes[part.kind] += part.volume_m3
    return tuple(FoamUse(kind=kind, volume_m3=v) for kind, v in sorted(volumes.items()) if v > EMPTY)  # type: ignore[arg-type]


def kit_quantities(kit: Kit, settings: FabricationSettings,
                   placements: Mapping[str, Sequence[Placement]]) -> KitQuantities:
    """Everything the kit needs bought, from the kit, its nesting and the fabrication settings."""
    return KitQuantities(bed_width_m=settings.bed_width_m, bed_height_m=settings.bed_height_m,
                         sheets=_sheets(settings, placements), tubes=_tubes(kit), strips=_strips(kit, settings),
                         film_m2=kit.film_area_m2, balsa_sheets=_balsa_sheets(kit, settings),
                         overwrap_m2=_overwrap_m2(kit), overwrap_g_m2=settings.overwrap_cloth_g_m2, foam=_foam(kit))


def write_kit_quantities(quantities: KitQuantities, kit_dir: Path) -> Path:
    """`kit/quantities.json` under `kit_dir` (which must exist)."""
    path = kit_dir / QUANTITIES_FILE
    path.write_text(quantities.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path
