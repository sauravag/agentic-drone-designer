"""Helpers shared by the kit tests (test_fabrication_kit.py and test_fabrication_kit_vtail.py, split in Task 17)."""

import itertools

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.build_kit import clash_exempt
from tests.cad_helpers import G2_VTAIL_SOCKET_REFUSAL, part_solid, tube_solid  # noqa: F401
from tests.test_fabrication_fuselage import _common_volume

SETTINGS = DEFAULT_FABRICATION
USABLE_LONG_M, USABLE_SHORT_M = sorted(DEFAULT_FABRICATION.usable_bed_m, reverse=True)


# Task 7 (K-40..K-45): the same for saved g2_vtail (best e/d 1.37; Task 6: now refused at its socket first).
# Task 7 (K-47): the refusal flattened to "WR-01: <bolt reason>; pin: <pin reason>".
# Task 6 (Task 17 re-pin): under the V_C gust saved g2_vtail's kit is refused at its fuselage socket (445 N·m
# centreline moment on its insert roots) before the root doubler's pin; was WR-01's e/d 1.37 pin refusal. The string
# is defined once in tests/cad_helpers.py (G2_VTAIL_SOCKET_REFUSAL), which the packer test wraps.


def _assert_kit_clear(kit, extra: tuple = ()) -> None:
    """No two kit parts, tubes or `extra` (label, solid) intersect, except the tube pairs that share volume by design
    (`build_kit.clash_exempt`: the centreline mitre, including root inserts, and an insert in its host; Task 6 review
    C2: the kit's own rule, not a test-side label list)."""
    tubes = {t.label: t for t in kit.tubes}
    solids = [(p.label, part_solid(p, SETTINGS)) for p in kit.parts]
    solids += [(t.label, tube_solid(t)) for t in kit.tubes]
    for (la, a), (lb, b) in itertools.combinations([*solids, *extra], 2):
        if la in tubes and lb in tubes and clash_exempt(tubes[la], tubes[lb], kit.spar):
            continue
        ba, bb = a.bounding_box(), b.bounding_box()
        if any(lo_a >= hi_b or lo_b >= hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max)):
            continue
        volume = _common_volume(a, b)
        assert volume < 1e-12, f"{la} intersects {lb}: {volume:.3e} m^3"
