"""How thorough a run is: the depth names, labels, hints and the depth <-> stage-flag mapping (Streamlit-free, shared
by the Streamlit page and the API)."""
from typing import TYPE_CHECKING, Any, Final, Literal, Mapping, Optional

if TYPE_CHECKING:
    from src.ui.agent_service import AgentRunView

RunDepth = Literal["quick", "full_no_flight", "full"]
QUICK: Final[str] = "quick"
FULL: Final[str] = "full"
DEPTH_CHOICES: Final[tuple[str, ...]] = (QUICK, FULL)
DEPTH_LABELS: Final[dict[str, str]] = {QUICK: "Quick check (seconds)",
                                       FULL: "Full design with simulated flight (minutes)"}
FULL_NO_FLIGHT_LABEL: Final[str] = "Full design (minutes)"  # OpenVSP here but no ArduPilot SITL: nothing can fly
DOCKER_HINT: Final[str] = "Needs the Docker image: docker compose up ui"
NO_SITL_HINT: Final[str] = "ArduPilot SITL is not installed here, so the simulated flight cannot run."
RESULT_DEPTH_LABELS: Final[dict[RunDepth, str]] = {"quick": "Quick", "full_no_flight": "Full, no flight",
                                                   "full": "Full"}
UNKNOWN_DEPTH_CAPTION: Final[str] = ("This run does not record how thorough it was, so the re-run uses the current "
                                    "'How thorough?' setting.")
DEPTH_IDS: Final[tuple[RunDepth, ...]] = ("quick", "full_no_flight", "full")


def stage_flags(depth: str, skip_flight: bool, aero_available: bool, sitl_available: bool) -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl): the full depth runs aero + CAD where OpenVSP exists, and the flight test after it
    unless skipped or ArduPilot SITL is missing. The flight needs the aero + CAD stage, so it never runs alone."""
    aero_cad: bool = depth == FULL and aero_available
    return aero_cad, aero_cad and sitl_available and not skip_flight


def depth_labels(aero_available: bool, sitl_available: bool) -> dict[str, str]:
    """The radio's labels. With OpenVSP but no SITL the full design does not promise a flight; on the host the
    whole radio is greyed with the Docker hint, so it keeps the Docker image's labels."""
    return {**DEPTH_LABELS, FULL: FULL_NO_FLIGHT_LABEL} if aero_available and not sitl_available else DEPTH_LABELS


def skip_flight_hint(aero_available: bool, sitl_available: bool) -> Optional[str]:
    """Why "skip the simulated flight" is greyed (None when the flight can run): on the host the whole toolchain is
    missing (the Docker hint); with OpenVSP but no SITL only SITL is missing, so the Docker hint would be wrong."""
    if not aero_available:
        return DOCKER_HINT
    return None if sitl_available else NO_SITL_HINT


def depth_of_stages(stages: Optional[Mapping[str, bool]]) -> Optional[RunDepth]:
    """The depth the stamped stages say (None when there is no stamp)."""
    if stages is None:
        return None
    if not stages["aero_cad"]:
        return "quick"
    return "full" if stages["sitl"] else "full_no_flight"


def run_depth_of(view: "AgentRunView") -> Optional[RunDepth]:
    """The depth a run was started at, read from the stages stamped on it (`run_stages`). Never inferred from
    `cad` / `fcs` being None: a failed CAD stage is not a quick check. None when the run does not say (an older run)."""
    return depth_of_stages(view.run_stages)


def depth_flags(depth: RunDepth) -> tuple[bool, bool]:
    """(with_aero_cad, with_sitl) of a depth, as the run reads them."""
    return depth != "quick", depth == "full"


def depth_options(aero_available: bool, sitl_available: bool) -> tuple[dict[str, Any], ...]:
    """One row per depth for the API: id, label, whether this machine can run it, and why not (hint)."""
    full_hint: Optional[str] = DOCKER_HINT if not aero_available else (None if sitl_available else NO_SITL_HINT)
    labels = {"quick": DEPTH_LABELS[QUICK], "full_no_flight": FULL_NO_FLIGHT_LABEL, "full": DEPTH_LABELS[FULL]}
    available = {"quick": True, "full_no_flight": aero_available, "full": aero_available and sitl_available}
    hints = {"quick": None, "full_no_flight": None if aero_available else DOCKER_HINT, "full": full_hint}
    return tuple({"id": d, "label": labels[d], "available": available[d], "hint": hints[d]} for d in DEPTH_IDS)
