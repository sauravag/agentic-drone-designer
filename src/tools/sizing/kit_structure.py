"""The kit pod's areal density, which sizing books a kit-built pod's shell at (`mass_model.pod_shell_areal_kg_m2`) and
the overwrap's pod growth is costed at (`as_built.pod_growth`). The kit-structure sizing model that it was made for
(later-queue item A: an EPP kit's pod, tail boom and glue booked on the closure's first pass) was removed with the
round kit (Task 16, the user's decision of 2026-12-29), when every EPP design was hand-launched, so round, with no kit.
Since 2026-12-31 the hand-launched EPP pusher has a flat pod again (`pod_pass.lands_on_a_flat_belly`)."""

from typing import Final

# FROZEN 2026-12-29 (Task 16): 1.54 kg/m2 is the EPP kit pod's ledger `fuselage` / (pi D L POD_WETTED_FACTOR) at
# g1_epp_hand's closed state on its ROUND kit pod (3 mm birch formers, crutch, plates and bulkheads, balsa stringers
# and the 1.5 mm balsa sheet cover), the fixed point of `scripts/derive_kit_pod_density.py` at the gust-flutter
# re-baseline (1.50 -> 1.5458, 1.55 -> 1.5427, 1.54 -> 1.5433; Task 17 of that plan). It can no longer be
# re-derived: no round kit is built, and that script was removed with it. A flat pod uses it as it is; deriving it
# from the flat kits (g1's) is not done here.
KIT_POD_AREAL_DENSITY_KG_M2: Final[float] = 1.54
KIT_POD_AREAL_DENSITY_BASIS: Final[str] = (
    "frozen 2026-12-29: derived from g1_epp_hand's round EPP kit pod (scripts/derive_kit_pod_density.py, fixed "
    "point 1.54 kg/m2); the round kit and the script are retired, so it cannot be re-derived")

__all__ = ["KIT_POD_AREAL_DENSITY_BASIS", "KIT_POD_AREAL_DENSITY_KG_M2"]
