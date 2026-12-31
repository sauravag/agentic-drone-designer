"""Lightening holes in a flat pod's trays (pod and boom plan, Task 13d, weight back): where they may go, and that every
check of what holds the battery and the avionics still passes on the trays as cut."""

import math
from typing import Final

import build123d as bd
import pytest

from src.tools.fabrication import tray_holes
from src.tools.fabrication.kit_mass import part_item
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import rect_face
from src.tools.clearances import MIN_WEB_M
from tests.pod_fixtures import S

SHEET_M: Final[float] = 0.003
FORMER_M: Final[float] = 0.003
SEATS: Final[tuple[float, ...]] = (-0.070, 0.0, 0.070)
# Before Task 13d, on the wheeled design of `test_nose_mount` (grams): avionics' tray, battery's tray (Task 13h: the
# wheeled g1_vtail is retired).
BEFORE_G: Final[dict[str, tuple[float, float]]] = {"g1": (22.6, 32.2)}


def _plate(long_m: float = 0.190, wide_m: float = 0.062) -> KitPart:
    face = rect_face(-0.5 * long_m, -0.5 * wide_m, 0.5 * long_m, 0.5 * wide_m)
    return KitPart("P-test", "plate", face, bd.Location((0.0, 0.0, 0.0)))


def _holes(part: KitPart) -> list[bd.Face]:
    return [bd.Face(wire) for wire in part.outline.inner_wires()]


def test_the_bays_lie_between_the_seats_and_off_whatever_is_kept() -> None:
    bays = tray_holes.bays(SEATS, FORMER_M, (-0.095, 0.095), [(0.020, 0.040)])
    keep = [(at - 0.5 * FORMER_M - MIN_WEB_M, at + 0.5 * FORMER_M + MIN_WEB_M) for at in SEATS]
    keep += [(0.020 - MIN_WEB_M, 0.040 + MIN_WEB_M)]
    assert bays
    for x0, x1 in bays:
        assert -0.095 + MIN_WEB_M <= x0 < x1 <= 0.095 - MIN_WEB_M
        assert all(x1 <= a or x0 >= b for a, b in keep), (x0, x1)
    assert sum(x1 - x0 for x0, x1 in bays) == pytest.approx(
        0.190 - 2 * MIN_WEB_M - 3 * (FORMER_M + 2 * MIN_WEB_M) - (0.020 + 2 * MIN_WEB_M), abs=1e-9)


@pytest.mark.parametrize("share", tray_holes.HOLE_SHARES)
def test_holes_keep_the_rails_band_the_seats_and_the_webs(share: float) -> None:
    plate = _plate()
    bays = tray_holes.bays(SEATS, FORMER_M, (-0.095, 0.095), [])
    cut = tray_holes.lightened(plate, bays, SHEET_M, share)
    holes = _holes(cut)
    assert len(holes) == len(bays)
    band = SHEET_M + MIN_WEB_M  # a rail stands on each long edge, glued on its whole length
    for hole in holes:
        box = hole.bounding_box()
        assert box.max.Y <= 0.031 - band + 1e-9 and box.min.Y >= -0.031 + band - 1e-9
        (x0, x1), = [(x0, x1) for x0, x1 in bays if x0 - 1e-9 <= box.min.X and box.max.X <= x1 + 1e-9]
        assert box.size.Y == pytest.approx(min(2.0 * share * (0.031 - band), x1 - x0))  # a disc in a short bay
    assert cut.outline.area == pytest.approx(plate.outline.area - sum(h.area for h in holes))
    assert cut.outline.area < plate.outline.area


def test_a_bay_too_short_or_a_share_of_none_cuts_nothing() -> None:
    plate = _plate()
    assert tray_holes.lightened(plate, [(0.0, 0.005)], SHEET_M, 0.8).outline.area == pytest.approx(plate.outline.area)
    assert tray_holes.lightened(plate, [(-0.06, 0.06)], SHEET_M, 0.0) is plate


def test_a_narrowed_tray_gets_holes_inside_its_narrowest_place() -> None:
    """A tray clipped by the skin is narrower at one end: its hole keeps the band there too."""
    face = bd.Face(bd.Wire.make_polygon([(-0.09, -0.03, 0), (0.09, -0.02, 0), (0.09, 0.02, 0), (-0.09, 0.03, 0)],
                                        close=True))
    plate = KitPart("P-test", "plate", face, bd.Location((0.0, 0.0, 0.0)))
    cut = tray_holes.lightened(plate, [(-0.08, 0.08)], SHEET_M, 1.0)
    (hole,) = _holes(cut)
    narrowest = 0.03 - 0.01 * (0.08 + 0.09) / 0.18  # at the bay's end, x = 0.08
    assert hole.bounding_box().max.Y <= narrowest - SHEET_M - MIN_WEB_M + 1e-9


# ------------------------------------------------------------------------------- on the wheeled kit (Task 13g) ---
@pytest.mark.parametrize("case", ["g1"])
def test_both_trays_are_lighter_and_every_check_of_the_contents_still_passes(case: str) -> None:
    from tests.test_nose_mount import packed
    kit = packed(case).kit
    parts = {p.label: p for p in kit.parts}
    avionics, battery = (part_item(parts[label], S).mass_kg * 1e3 for label in ("P-avionics_bay", "P-battery_group"))
    before_avionics, before_battery = BEFORE_G[case]
    assert avionics < before_avionics - 5.0 and battery < before_battery - 3.0
    assert kit.mounts.fault is None and all(c.ratio <= 1.0 for c in kit.mounts.checks)
    names = {c.name for c in kit.mounts.checks}
    for name in ("P-battery_group bent along the pod", "P-avionics_bay bent along the pod",
                 "glue of P-battery_group on the formers", "slots of P-battery_group crushed by the strap"):
        assert name in names
    assert "lightening holes" in next(n for n in kit.notes if n.startswith("Battery and avionics"))
    for label in ("P-avionics_bay", "P-battery_group"):
        assert len(parts[label].outline.inner_wires()) >= (3 if label == "P-battery_group" else 1)
        assert math.isfinite(parts[label].outline.area)
