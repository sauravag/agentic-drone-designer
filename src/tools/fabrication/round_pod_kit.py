"""Task 16 (the user's decision of 2026-12-29: "Round kit are just off the table completely"): no laser-cut kit is
made on a round pod. One typed refusal says so, with the reason the pod is round (`pod_pass.round_pod_reason_for`, the
rule's one source); `build_kit` and the kit gate raise it before any of the kit's geometry is worked out."""

from typing import Final, Optional, Sequence

from src.schemas.state import SizingOutput
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.fabrication.refusals import KitUnavailable
from src.tools.sizing.pod_pass import round_pod_reason_for

ROUND_POD_CAUSE: Final[str] = "round_pod"
NO_ROUND_KIT: Final[str] = ("No laser-cut kit is made for this aircraft: its pod is round, and kits are built on "
                            "flat-sided pods only.")
# A record whose pod is round though the rule gives it a flat one: sized before the rule, or on a test's round pod
SIZED_ROUND: Final[str] = "it was sized on a round pod"


class RoundPodKitRefusal(KitUnavailable):
    """No kit on a round pod; no pod search cures it (`grows` None)."""

    cause: Final[str] = ROUND_POD_CAUSE
    grows = None


def round_pod_text(reason: Optional[str]) -> str:
    """The refusal's words: no kit on a round pod, and why this one is round."""
    return f"{NO_ROUND_KIT} The pod is round because {reason or SIZED_ROUND}."


def round_pod_refusal(sizing: SizingOutput, payload_inside: bool) -> RoundPodKitRefusal:
    return RoundPodKitRefusal(round_pod_text(round_pod_reason_for(sizing.launch_method, payload_inside,
                                                                  sizing.mtow_kg)))


def payload_inside(components: Sequence[PlacedComponent]) -> bool:
    """Whether the placed payload rides inside the pod (`placed.payload`; a chin payload is outside)."""
    return any(c.name == PAYLOAD_NAME and c.is_internal for c in components)
