"""Kit pricing (spec §5.2 rule 3, §5.3): the airframe materials from `kit/quantities.json`, one line per material.

Sheets are bought whole: bed-sheets nested become retail sheets (`bought_sheets`), balsa sheet and foam blocks round up
to whole units, tube, strip, film and cloth are priced per metre or m2 from the listing's own length or area. Several
listings of one material give the min-max of their totals. A material with no usable listing is a "no estimate" line
(counted, never dropped) that states what the kit needs in its true unit: nested bed sheets, m2 of balsa, litres of
foam (ruling K-33), never a guessed retail count. No kit: `no_kit_line`. Reported only: nothing here feeds sizing or
selection.
"""

import json
import math
from pathlib import Path
from typing import Callable, Final, Optional, Sequence

from pydantic import ValidationError

from src.schemas.cost import CostLine
from src.schemas.kit_files import QUANTITIES_FILE, KIT_SUBDIR, stock_slug
from src.schemas.kit_quantities import AreaUse, KitQuantities, SheetUse
from src.schemas.price_list import PriceRow
from src.tools.cost import CostEstimateError
from src.tools.cost.price_list import PriceList
from src.tools.cost.rules import Priced, line

MM_PER_M: Final[float] = 1000.0
L_PER_M3: Final[float] = 1000.0
FIT_EPSILON: Final[float] = 1e-9  # a retail side that is an exact multiple of the bed must not lose a bed to float noise
BED_LARGER_FLAG: Final[str] = "laser bed larger than the retail sheet"  # ruling C-12: priced by sheet area instead
PART_TOO_LARGE_FLAG: Final[str] = "largest part does not fit on the retail sheet"
NO_LISTING_HOLDS_FLAG: Final[str] = "no listing holds the largest part"  # ruling C-13
THICKNESS_FLAG: Final[str] = "listed thickness {listed} mm, kit needs {needed} mm"
NARROW_SHEET_FLAG: Final[str] = "sheet only {width} mm wide: panel fit not checked"
THICKNESS_TOLERANCE_MM: Final[float] = 0.01
NO_KIT_FLAG: Final[str] = "no kit: airframe not priced"
NO_KIT_ITEM: Final[str] = "no kit — not priced ({reason})"
AIRFRAME_LABEL: Final[str] = "Airframe materials"
KIT_ALLOWANCE_KEYS: Final[tuple[str, ...]] = ("allowance:glue", "allowance:fasteners")  # one of each per kit
STRIP_SECTION_FLAG: Final[str] = "listed section {listed} mm, kit needs {needed} mm"
BOUGHT_VARIES_FLAG: Final[str] = "listings need {low}-{high} retail sheets"
SECTION_TOLERANCE_MM: Final[float] = 0.01
EMPTY: Final[float] = 0.0
BED_SHEETS_UNIT: Final[str] = "bed sheets"

Bought = Callable[[PriceRow], Optional[tuple[int, tuple[str, ...]]]]  # (units to buy, flags); None: unusable


def bought_sheets(nested: int, bed_w_m: float, bed_h_m: float, retail_w_m: float,
                  retail_h_m: float) -> tuple[int, Optional[str]]:
    """Retail sheets to buy for `nested` laser-bed sheets: ceil(nested / beds that fit on one retail sheet), the bed
    turned either way. A bed larger than the retail sheet (fit 0) is bought by area, ceil(nested x bed area / retail
    area) (the nesting's own waste, no new factor; ruling C-12), flagged."""
    def fit(w: float, h: float) -> int:
        return math.floor(retail_w_m / w + FIT_EPSILON) * math.floor(retail_h_m / h + FIT_EPSILON)

    beds = max(fit(bed_w_m, bed_h_m), fit(bed_h_m, bed_w_m))
    if beds < 1:
        return math.ceil(nested * bed_w_m * bed_h_m / (retail_w_m * retail_h_m) - FIT_EPSILON), BED_LARGER_FLAG
    return math.ceil(nested / beds), None


def _attr(row: PriceRow, name: str) -> Optional[float]:
    return getattr(row, name, None)


def _g(value: float) -> str:
    return f"{round(value, 6):g}"


def _per_measure(rows: Sequence[PriceRow], measure: str) -> Optional[Priced]:
    """Per-metre or per-m2 price from each listing's own length or area; min-max over the listings."""
    usable = [(r, m) for r in rows if (m := _attr(r, measure))]
    if not usable:
        return None
    per_unit = [r.unit_price_usd / m for r, m in usable]
    return Priced(low_usd=min(per_unit), high_usd=max(per_unit), basis="kit", sources=tuple(r for r, _ in usable),
                  flags=())


def _whole_units(rows: Sequence[PriceRow], bought: Bought) -> Optional[tuple[int, Priced]]:
    """Whole retail units per listing: (units at the cheapest listing, per-unit price spanning every listing's total)."""
    totals: list[tuple[float, int, PriceRow]] = []
    flags: list[str] = []
    for row in rows:
        result = bought(row)
        if result is not None:
            totals.append((result[0] * row.unit_price_usd, result[0], row))
            flags.extend(result[1])
    if not totals:
        return None
    cheapest_units = min(totals, key=lambda t: t[0])[1]
    counts = [t[1] for t in totals]
    if min(counts) != max(counts):
        flags.append(BOUGHT_VARIES_FLAG.format(low=min(counts), high=max(counts)))
    priced = Priced(low_usd=min(t[0] for t in totals) / cheapest_units, high_usd=max(t[0] for t in totals) / cheapest_units,
                    basis="kit", sources=tuple(t[2] for t in totals), flags=tuple(dict.fromkeys(flags)))
    return cheapest_units, priced


def _sheet_dims_mm(row: PriceRow) -> Optional[tuple[float, float]]:
    w, length = _attr(row, "sheet_width_mm"), _attr(row, "sheet_length_mm")
    return (w, length) if w and length else None


def _thickness_flags(row: PriceRow, needed_m: float) -> Optional[tuple[str, ...]]:
    """None: the listing is thinner than the kit stock (never matched); a flag when it is thicker; else no flags."""
    listed, needed = _attr(row, "thickness_mm"), needed_m * MM_PER_M
    if listed is None or abs(listed - needed) <= THICKNESS_TOLERANCE_MM:
        return ()
    if listed < needed:
        return None
    return (THICKNESS_FLAG.format(listed=_g(listed), needed=_g(needed)),)


def _part_fits(use: SheetUse, retail_long_mm: float, retail_short_mm: float) -> bool:
    """Area alone cannot cut a part longer or wider than the retail sheet."""
    if use.part_long_m is None or use.part_short_m is None:
        return True
    return use.part_long_m * MM_PER_M <= retail_long_mm and use.part_short_m * MM_PER_M <= retail_short_mm


def _holds_part(use: SheetUse) -> Callable[[PriceRow], bool]:
    """A usable comparable for the stock: right thickness and a sheet that can hold its largest part (ruling C-13)."""
    def holds(row: PriceRow) -> bool:
        dims = _sheet_dims_mm(row)
        return (dims is not None and _thickness_flags(row, use.thickness_m) is not None
                and _part_fits(use, max(dims), min(dims)))
    return holds


def _retail_sheets(q: KitQuantities, use: SheetUse) -> Bought:
    def bought(row: PriceRow) -> Optional[tuple[int, tuple[str, ...]]]:
        dims, thin = _sheet_dims_mm(row), _thickness_flags(row, use.thickness_m)
        if dims is None or thin is None:
            return None
        n, flag = bought_sheets(use.nested_sheets, q.bed_width_m, q.bed_height_m, dims[0] / MM_PER_M,
                                dims[1] / MM_PER_M)
        return n, (*thin, *((flag,) if flag else ()), *(() if _part_fits(use, max(dims), min(dims)) else (PART_TOO_LARGE_FLAG,)))
    return bought


def _balsa_sheets(q: KitQuantities, use: AreaUse) -> Bought:
    """Whole sheets by area; a sheet narrower than the bed's short side may not yield a panel (not checked)."""
    bed_short_mm = min(q.bed_width_m, q.bed_height_m) * MM_PER_M

    def bought(row: PriceRow) -> Optional[tuple[int, tuple[str, ...]]]:
        dims, thin = _sheet_dims_mm(row), _thickness_flags(row, use.thickness_m)
        if dims is None or thin is None:
            return None
        narrow = (NARROW_SHEET_FLAG.format(width=_g(min(dims))),) if min(dims) < bed_short_mm else ()
        return math.ceil(use.area_m2 / (dims[0] * dims[1] / MM_PER_M**2) - FIT_EPSILON), (*thin, *narrow)
    return bought


def _whole_line(label: str, key: str, unit: str, prices: PriceList, bought: Bought, needed: tuple[float, str],
                holds: Optional[Callable[[PriceRow], bool]] = None) -> CostLine:
    """Rows that cannot hold the stock's largest part are dropped while any listing can; if none can, all are kept
    and the line says so. With no usable listing the line states `needed` (quantity, unit): what the kit uses."""
    rows = prices.exact(key)
    usable = [r for r in rows if holds is None or holds(r)]
    flags = (NO_LISTING_HOLDS_FLAG,) if rows and not usable else ()
    result = _whole_units(usable or rows, bought)
    if result is None:
        return line(label, key, "airframe", needed[0], needed[1], None, flags=flags)
    quantity, priced = result
    return line(label, key, "airframe", quantity, unit, priced, flags=flags)


def _measure_line(label: str, key: str, quantity: float, unit: str, measure: str, prices: PriceList,
                  flags: Sequence[str] = ()) -> CostLine:
    return line(label, key, "airframe", quantity, unit, _per_measure(prices.exact(key), measure), flags=flags)


def _sheet_lines(q: KitQuantities, prices: PriceList) -> list[CostLine]:
    lines = [_whole_line(f"{s.stock} sheets", f"sheet:{stock_slug(s.stock)}", "sheets", prices, _retail_sheets(q, s),
                         (s.nested_sheets, BED_SHEETS_UNIT), _holds_part(s)) for s in q.sheets]
    for use in q.balsa_sheets:
        thickness = _g(use.thickness_m * MM_PER_M)
        lines.append(_whole_line(f"Balsa sheet {thickness} mm", f"balsa-sheet:{thickness}mm", "sheets", prices,
                                 _balsa_sheets(q, use), (use.area_m2, "m2")))
    return lines


def _tube_lines(q: KitQuantities, prices: PriceList) -> list[CostLine]:
    lines = []
    for t in q.tubes:
        od = _g(t.od_m * MM_PER_M)
        if t.id_m == EMPTY:
            lines.append(_measure_line(f"Carbon rod {od} mm", f"rod:carbon:{od}", t.length_m, "m", "length_m", prices))
        else:
            size = f"{od}x{_g(t.id_m * MM_PER_M)}"
            lines.append(_measure_line(f"Carbon tube {size} mm", f"tube:carbon:{size}", t.length_m, "m", "length_m",
                                       prices))
    return lines


def _strip_flags(rows: Sequence[PriceRow], w_mm: float, h_mm: float) -> tuple[str, ...]:
    """A listing's nominal section can differ from the kit's (1/8 in stock for a 3 mm stringer): say so."""
    flags = []
    for row in rows:
        lw, lh = _attr(row, "section_w_mm"), _attr(row, "section_h_mm")
        if lw and lh and (abs(lw - w_mm) > SECTION_TOLERANCE_MM or abs(lh - h_mm) > SECTION_TOLERANCE_MM):
            flags.append(STRIP_SECTION_FLAG.format(listed=f"{_g(lw)} x {_g(lh)}", needed=f"{_g(w_mm)} x {_g(h_mm)}"))
    return tuple(dict.fromkeys(flags))


def _strip_lines(q: KitQuantities, prices: PriceList) -> list[CostLine]:
    lines = []
    for s in q.strips:
        w, h = s.width_m * MM_PER_M, s.height_m * MM_PER_M
        key = f"strip:balsa:{_g(w)}x{_g(h)}"
        lines.append(_measure_line(f"Balsa strip {_g(w)} x {_g(h)} mm ({s.kind})", key, s.length_m, "m", "length_m",
                                   prices, _strip_flags(prices.exact(key), w, h)))
    return lines


def _area_lines(q: KitQuantities, prices: PriceList) -> list[CostLine]:
    lines = []
    if q.film_m2 > EMPTY:
        lines.append(_measure_line("Covering film", "film:covering", q.film_m2, "m2", "area_m2", prices))
    if q.overwrap_m2 > EMPTY:
        lines.append(_measure_line(f"Carbon cloth {_g(q.overwrap_g_m2)} g/m2", f"cloth:carbon:{_g(q.overwrap_g_m2)}gsm",
                                   q.overwrap_m2, "m2", "area_m2", prices))
    return lines


def _foam_lines(q: KitQuantities, prices: PriceList) -> list[CostLine]:
    lines = []
    for use in q.foam:
        def blocks(row: PriceRow, volume_l: float = use.volume_m3 * L_PER_M3) -> Optional[tuple[int, tuple[str, ...]]]:
            block = _attr(row, "volume_l")
            return (math.ceil(volume_l / block - FIT_EPSILON), ()) if block else None
        lines.append(_whole_line(f"EPP foam ({use.kind})", f"foam:epp-{use.kind}", "blocks", prices, blocks,
                                 (use.volume_m3 * L_PER_M3, "L")))
    return lines


def _allowance_lines(prices: PriceList) -> list[CostLine]:
    lines = []
    for key in KIT_ALLOWANCE_KEYS:
        rows = prices.exact(key)
        priced = Priced(low_usd=min(r.unit_price_usd for r in rows), high_usd=max(r.unit_price_usd for r in rows),
                        basis="kit", sources=tuple(rows), flags=()) if rows else None
        lines.append(line(f"{key.split(':')[1].capitalize()} allowance", key, "airframe", 1, "kit", priced))
    return lines


def kit_lines(q: KitQuantities, prices: PriceList) -> tuple[CostLine, ...]:
    """One airframe line per material in the kit, basis "kit"; the glue and fasteners allowance is one each per kit."""
    return tuple([*_sheet_lines(q, prices), *_tube_lines(q, prices), *_strip_lines(q, prices),
                  *_area_lines(q, prices), *_foam_lines(q, prices), *_allowance_lines(prices)])


def no_kit_line(reason: str) -> CostLine:
    """The airframe line of a design with no kit (or no readable quantities): why it is not priced, no figures."""
    return CostLine(label=AIRFRAME_LABEL, item=NO_KIT_ITEM.format(reason=reason), group="airframe", quantity=1,
                    unit="kit", cost_flags=(NO_KIT_FLAG,), price_caution=False)


def read_kit_quantities(kit_dir: Path) -> Optional[KitQuantities]:
    """`quantities.json` in `kit_dir`; None when the file is absent (an older run or no kit), `CostEstimateError` when
    it exists but cannot be read."""
    path = kit_dir / QUANTITIES_FILE
    if not path.is_file():
        return None
    try:
        return KitQuantities.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, ValidationError) as error:
        raise CostEstimateError(f"{KIT_SUBDIR}/{QUANTITIES_FILE}: unreadable kit quantities ({error})") from error
