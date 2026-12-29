"""The closure's budget and the notes it writes beside the design (moved out of `closure`, review 13p-b M5): the pass
caps they count, the margins to the mass lines, the kit-structure model's and the pod's notes."""

from typing import Final, Optional, Sequence

from src.tools.aero_cad.payload_fit import exceeds, pod_size_text
from src.tools.sizing.pack_loop import SIZING_BUDGET
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.topology import GROUP2_UPPER_KG
from src.units import MM_PER_M

# Controller's call (spec 6): the cap on closure passes. A kit design takes at least 2 (sized without its kit, then
# on it). Ruling L-14 (later-queue A, 2026-12-10): raised from 8 (the matched loop's slowest reference, g3, 8 matched
# passes, K-39) to 12 for a monotone, shrinking sequence still settling: g1_epp_hand on the kit-structure model climbed
# 3.460 -> 3.847 kg with each step about half the last and was still settling at pass 8. Since L-16 (EPP pod density
# 1.50 kg/m2) its first pass is 3.486 kg and it settles at 3.8614 kg in 11 passes (final review M6).
MAX_BUILT_PASSES: Final[int] = 12
# Final review I1/M1: a design without a kit then flies the pod it needs (`_fly_needed_pod`) in passes of its own, so a
# closure that used all MAX_BUILT_PASSES can still fly it. Controller's call: 6. Basis: g2, g2 with a hyperspectral
# Custom and g3 each settle in 3 of these passes (host closure, final fix wave), so 6 is twice the slowest.
POD_FLIGHT_PASSES: Final[int] = 6
# The user's "~30 kg" kit extension line (spec decision 2: the user's figure, not a sourced one). Not enabled (K-54:
# Task 11 skipped; the kit cap stays at the Group 2 line); reported as a margin only.
KIT_EXTENSION_LINE_KG: Final[float] = 30.0
# Controller's call (plan Task 15): sizing -> BOM -> CAD re-runs at most once per CAD stage. Basis: one correction pass
# on the balanced station's kit (each re-run is another OpenVSP balance search), recorded at the re-baseline.
MAX_CAD_RERUNS: Final[int] = 1
# Later-queue A (ruling L-13): an EPP (foam) kit design's first pass sizes twice, plain and then on the kit-structure
# model (`_on_kit_model`); the closure budget counts this extra sizing for EPP designs (Tasks 12-13 review I1).
KIT_MODEL_RESIZES: Final[int] = 1

def margin_note(mtow_kg: float) -> str:
    """The margins of `mtow_kg` to the Group 2 line (the kit cap) and to the 30 kg line (the report states them)."""
    return (f"margins: {GROUP2_UPPER_KG - mtow_kg:+.3f} kg to the Group 2 line ({GROUP2_UPPER_KG:g} kg, the kit "
            f"cap); {KIT_EXTENSION_LINE_KG - mtow_kg:+.3f} kg to the {KIT_EXTENSION_LINE_KG:g} kg line (kits above "
            "the Group 2 line not enabled)")


def budget_note(kit_model: bool = False, pod_flight: bool = False, flat: bool = False) -> str:
    """The whole sizing budget (spec 5.1, final review M4): each closure pass, the kit-model re-size of an EPP design's
    first pass (`kit_model`, Tasks 12-13 review I1), the passes that fly a no-kit design's needed pod (`pod_flight`,
    final review M1) and the CAD re-size are one sizing, whose own budget the pack loop states (SIZING_BUDGET). A flat
    design's closure gets MAX_BUILT_PASSES more after a pin and after a held tube's failed check afresh (`_close`,
    review I3 of Task 13e); a round design's text stays as it was until the re-baseline."""
    resizes = KIT_MODEL_RESIZES if kit_model else 0
    pod_passes = POD_FLIGHT_PASSES if pod_flight else 0
    extra = 2 * MAX_BUILT_PASSES if flat else 0
    sizings = MAX_BUILT_PASSES + extra + resizes + pod_passes + MAX_CAD_RERUNS
    kit_term = f" + {resizes} kit-model re-size" if resizes else ""
    pod_term = f" + {pod_passes} pod-flight passes" if pod_passes else ""
    flat_term = (f" + {MAX_BUILT_PASSES} after a pin + {MAX_BUILT_PASSES} after a held tube's check afresh"
                 if flat else "")
    return (f"closure budget ({MAX_BUILT_PASSES} closure passes{flat_term}{kit_term}{pod_term} + {MAX_CAD_RERUNS} CAD "
            "re-size) x "
            f"{SIZING_BUDGET} sizings each = {sizings * SIZING_BUDGET} sizings")


def kit_model_note(pod_m: float) -> str:
    """What the structure note gains when the first pass was re-sized on the kit-structure model."""
    return f"first pass sized on the kit-structure model (pod {pod_m * MM_PER_M:.1f} mm)"


# The two refusals that state the length they need (`kit_pod._cured`, Task 13p): the nose's lap and the contents' row.
LENGTH_REASONS: Final[str] = (
    "the nose's cheeks must lap the crutch 40 mm past the camera to the first former, which stands with the wing, or "
    "the contents must stand end to end")


def larger_pod_notes(flown: PodShape, needed: PodShape) -> tuple[str, ...]:
    """The note when the settled design's parts need a smaller pod than the one flown (none when they need it)."""
    if not exceeds(flown, needed):
        return ()
    return (f"payload pod: sizing flies the larger pod, {pod_size_text(flown, ' x ')}, "
            f"where the settled design needs {pod_size_text(needed, ' x ')} (the pack is "
            "chosen on the pod's drag, and on the smaller pod it took a pack that needs the larger one: a cycle, "
            "settled on the larger pod)",)


# Review 13q item (5): a cycle resolved to a pass that does not repeat itself is not a converged design. The record and
# the report say so in these words, and which pass their figures are.
NOT_CONVERGED_PREFIX: Final[str] = "The closure did not converge"
NO_READY_KIT_TEXT: Final[str] = "No kit is ready to build"


def not_converged_note(masses_kg: Sequence[float], packs: Sequence[Optional[str]], kit_or_none: bool,
                       shown_kg: float, not_ready: Optional[str]) -> str:
    """The plain statement of a closure that ended on a cycle: its mass span, what alternates (the packs; kit or no
    kit), the pass shown, and, when that pass has no ready kit, why (`not_ready`)."""
    named = list(dict.fromkeys(p for p in packs if p))
    parts = ([f"packs {' or '.join(named)}"] if len(named) > 1 else []) + (["kit or no kit"] if kit_or_none else [])
    what = f" ({'; '.join(parts)})" if parts else ""
    ready = f" {NO_READY_KIT_TEXT}: {not_ready}." if not_ready else ""
    return (f"{NOT_CONVERGED_PREFIX}: it cycles between {min(masses_kg):.3f} and {max(masses_kg):.3f} kg{what}. "
            f"The figures shown are one pass of that cycle, {shown_kg:.3f} kg.{ready}")
