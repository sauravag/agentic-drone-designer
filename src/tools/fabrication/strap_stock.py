"""The self-gripping strap stock the battery's strap is bought as (`slider_mounts`; review of Task 13p, item 1).

A strap is the shortest ready strap of its width that is at least as long as it must be; else it is cut from the same
fastener's roll; else it is not in the stock (a refusal of the kit, `slider_mounts`).
"""

from typing import Final, Optional

from src.units import MM_PER_M

STRAP_LENGTHS_M: Final[dict[float, tuple[float, ...]]] = {  # width: the ready straps' lengths
    0.013: (0.200,), 0.020: (0.150, 0.200, 0.260, 0.330), 0.025: (0.300,)}
ROLL_WIDTHS_M: Final[tuple[float, ...]] = (0.010, 0.013, 0.016, 0.020, 0.025, 0.030)
ROLL_LENGTH_M: Final[float] = 25.0
STOCK_BASIS: Final[str] = (
    "the ready straps: fscables.com/products/velcro-brand-one-wrap-straps.html, read 2026-12-28, eight variants: 13 x "
    "200, 20 x 150, 20 x 200, 20 x 260, 20 x 330 and 25 x 300 mm (length x width given there as 'NNNmm Length x NNmm "
    "Width'); the rolls: VELCRO Brand ONE-WRAP Fastener, Sell Sheet_007, revision 00, effective December 2019 "
    "(cmwltd.co.uk/document/10781), read 2026-12-28: 'Tape width: 10, 13, 16, 20, 25, 30mm', 'Roll length: 25 meters', "
    "'Strap sizes: 13x200, 20x150, 20x200, 20x230, 20x330 and 25x300'. The same fastener in both forms, so the strap's "
    "strength basis (`slider_mounts.STRAP_BASIS`) is taken for the cut tape too")
WIDTH_EPS_M: Final[float] = 1e-6


def _same(a: float, b: float) -> bool:
    return abs(a - b) < WIDTH_EPS_M


def cut(width_m: float, length_m: float) -> Optional[str]:
    """What to buy for a strap `width_m` wide and `length_m` long: the shortest ready strap that covers it, else a
    length cut from the roll, else None (not in the stock)."""
    ready = next((lengths for width, lengths in STRAP_LENGTHS_M.items() if _same(width, width_m)), ())
    covering = [length for length in ready if length >= length_m - WIDTH_EPS_M]
    w_mm, l_mm = round(width_m * MM_PER_M), round(length_m * MM_PER_M)
    if covering:
        return f"a {w_mm} x {round(min(covering) * MM_PER_M)} mm ONE-WRAP strap"
    if any(_same(width, width_m) for width in ROLL_WIDTHS_M) and length_m <= ROLL_LENGTH_M:
        return f"{l_mm} mm cut from a {w_mm} mm x {ROLL_LENGTH_M:g} m ONE-WRAP roll"
    return None
