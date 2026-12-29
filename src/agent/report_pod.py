"""The design report's pod section (plan Task 15's words, done in the re-baseline, Task 17a): the pod's shape and size
as sized, as the closure built it and as the CAD packed it; why it was lengthened or widened; the wing's joint and the
check that governs it; the tail arm; what is not modelled or checked; and, on a round pod, that it gets no kit and why
(Task 16). Wording only: every figure comes from the run's records."""

from typing import TYPE_CHECKING, Final, Optional

from src.schemas.state import CADArtifacts, OverwrapPodGrowth, SizingOutput
from src.tools.as_built.pod_growth import overwrap_growth_text
from src.tools.fabrication.side_plate_tabs import NOT_CHECKED
from src.tools.sizing.pod_record import built_pod, cad_pod, pod_size_text, sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.fabrication.round_pod_kit import round_pod_text
from src.tools.sizing.pod_pass import round_pod_reason
from src.units import MM_PER_M

if TYPE_CHECKING:
    from src.agent.report import ReportInputs

SECTION_POD: Final[str] = "Pod, wing joint and tail"
# What sizing and the checks leave out (pod plan, Task 17 Step 7; side_plate_tabs.NOT_CHECKED; the build sheet's load
# test). Plain statements; the figures are the openvsp-audit's (docs/superpowers/sdd/.../openvsp-audit.md).
NOT_MODELLED: Final[tuple[str, ...]] = (
    "the drag of the hatch lids is not modelled",
    "the L/D gate compares sizing's CD0 on a wetted area about 17 % under OpenVSP's, as before, for round and flat "
    "pods alike",
    "sizing's parasite drag is taken at loiter speed and without the hot-day offset",
    "sizing's pod volume factor is 0.60, against 0.77 to 0.78 as built",
    f"not checked where the wing joins the pod: {'; '.join(NOT_CHECKED)}",
    "no test has proven the wing joint: do the build sheet's load test before the first flight",
)
WRAP_EPS_M: Final[float] = 1e-4  # a bound this close to the wrap cut is that wrap
NOT_RECORDED_WORST: Final[str] = "worst ratio: not in the run record (the CAD keeps only the side plates' fault)"


def _shape_word(pod: PodShape) -> str:
    return "round pod" if pod.is_round else "flat-sided pod"


def _pod_lines(sizing: SizingOutput, cad: Optional[CADArtifacts]) -> list[str]:
    packed = None if cad is None else cad_pod(cad)
    closed = built_pod(sizing)
    shown, where = ((packed, "as packed in the CAD") if packed is not None else
                    (closed, "as the closure built it") if closed is not None else (sized_pod(sizing), "as sized"))
    lines = [f"{_shape_word(shown)}, {pod_size_text(shown)} {where}",
             f"sized: {pod_size_text(sized_pod(sizing))}"]
    if closed is not None and packed is not None:
        lines.append(f"built by the closure: {pod_size_text(closed)}")
    if sizing.overwrap_pod_growth is not None:
        lines.append(f"widened for the wing joint: {overwrap_growth_text(sizing.overwrap_pod_growth, sizing.cd0)}")
        bound = wrap_bound_line(sizing.overwrap_pod_growth)
        lines += [] if bound is None else [bound]
    if cad is not None and cad.pod_length_note:
        lines.append(f"length: {cad.pod_length_note}")
    return lines


def wrap_bound_line(growth: OverwrapPodGrowth) -> Optional[str]:
    """Where the wing joint's wrap widened the pod: that its length is a conservative bound, and how far it exceeds the
    wrap the kit cuts (rb-faults (f): told, not optimised). None without both figures, or when they agree."""
    bound, cut = growth.wrap_bound_m, growth.wrap_cut_m
    if bound is None or cut is None or bound - cut < WRAP_EPS_M:
        return None
    return (f"the wrap length that widened it, {bound * MM_PER_M:.1f} mm, is an upper bound over the spars the wing "
            f"joint was settled with; the kit cuts {cut * MM_PER_M:.1f} mm of wrap on its own spar, "
            f"{(bound - cut) * MM_PER_M:.1f} mm less, so this pod may be up to that much wider than its wrap needs")


def _joint_lines(sizing: SizingOutput, cad: Optional[CADArtifacts]) -> list[str]:
    joint = sizing.wing_joint
    lines = [] if joint is None else [
        f"wing joint: a {joint.socket_od_m * MM_PER_M:.0f} mm carbon socket, its {joint.wrap_length_m * MM_PER_M:.0f} "
        f"mm carbon overwrap between the side plates, a {joint.boss_m * MM_PER_M:.0f} mm boss and "
        f"{joint.wood_over_m * MM_PER_M:.0f} mm of wood over the socket"]
    if cad is None or not cad.side_plates_checked:
        return [*lines, "governing check: the side plates were not checked (no kit in the CAD)"]
    if cad.side_plate_fault is not None:
        return [*lines, f"governing check: {cad.side_plate_fault}"]
    return [*lines, f"governing check: the side plates' checks pass; {NOT_RECORDED_WORST}"]


def _tail_line(sizing: SizingOutput) -> str:
    chords = "" if sizing.tail_arm_chords is None else f" ({sizing.tail_arm_chords:.1f} chords)"
    tube = sizing.tail_boom_tube_m
    on = "" if tube is None else f" on a {tube[0] * MM_PER_M:.0f} x {tube[1] * MM_PER_M:.0f} mm carbon tube"
    note = "" if not sizing.tail_arm_note else f"; {sizing.tail_arm_note}"
    return f"tail arm {sizing.tail_arm_m * MM_PER_M:.0f} mm{chords}{on}{note}"


def pod_section(inputs: "ReportInputs") -> list[str]:
    """The section; empty without a sizing. Trim travel, natural motions, the battery and the gust loads have sections
    of their own."""
    from src.agent.report import inline  # noqa: PLC0415  (report imports this module)

    sizing = inputs.sizing
    if sizing is None:
        return []
    lines = [*_pod_lines(sizing, inputs.cad), *_joint_lines(sizing, inputs.cad), _tail_line(sizing)]
    out = [f"## {SECTION_POD}\n", "\n".join(f"- {inline(line)}" for line in lines) + "\n"]
    if sized_pod(sizing).is_round:  # Task 16: no kit on a round pod, and why (the refusal's one sentence)
        out.append(f"{inline(round_pod_text(round_pod_reason(inputs.requirements, sizing.mtow_kg)))}\n")
    out += ["### Not modelled or not checked\n", "\n".join(f"- {inline(item)}" for item in NOT_MODELLED) + "\n"]
    return out
