"""What an internal payload costs the pod: the pod the other parts need (never smaller than the sized pod) against the
pod that also houses the payload, as diameter (width and height for a flat-sided pod), length, fuselage drag area and
skin (wetted) area ratios (spec decision 4); and the pod a design without a kit must fly, the larger of the
two (final review I1). Pure: it measures and words the pods for the closure, the report, the results row and the
warnings; it changes no design."""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.payload_catalog import payload_display_name
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AS_BUILT_LEDGER_SOURCE, SizingOutput
from src.tools.aero_cad.components import pod_contents, required_fuselage_diameter_m, required_fuselage_length_m
from src.tools.aero_cad.placed import internal_payload_box
from src.tools.fabrication.kit_gate import kit_eligible
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, POD_DIAMETER_TOLERANCE_M
from src.tools.sizing.mass_model import pod_shell_kg
from src.tools.sizing.aero_model import air_properties, fuselage_drag_area_m2, reynolds_number
from src.tools.sizing.pod_contents import pod_for
from src.tools.sizing.pod_record import built_pod, sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.units import MM_PER_M

PodSize = PodShape
CAP_PHRASE: Final[str] = f"past the {MAX_POD_GROWTH:g}× kit pod-growth cap"
FLOWN_BASIS: Final[str] = "sizing flies and weighs the built pod (kit closure)"
NO_KIT_FLOWN_BASIS: Final[str] = "sizing flies and weighs this pod (no kit: the closure books the pod the payload needs)"
NOT_FLOWN_BASIS: Final[str] = ("not in sizing's drag or mass (no kit closure); the CAD and VSPAERO see the grown "
                               "pod")
# Final review M2: a design re-sized on the CAD ledger past the Group 2 kit cap (K-71) was sized on the CAD's pod
CAD_FLOWN_BASIS: Final[str] = ("sizing flies and weighs the CAD's packed pod (re-sized on the CAD ledger past the "
                               "Group 2 kit cap; no kit)")
NO_GROWTH: Final[str] = "(no growth)"
PAYLOAD_POD_PREFIX: Final[str] = "payload pod: "  # every pod line opens with it (the report keeps one, M3)
G_PER_KG: Final[float] = 1e3


@dataclass(frozen=True)
class _Side:
    """One size of a pod, with its name in the report's line and in the results row."""

    name: str
    letter: str
    size_m: float


def _sides(pod: PodSize) -> tuple[_Side, ...]:
    """A round pod's two sizes, or a flat one's three."""
    length = _Side("length", "L", pod.length_m)
    if pod.is_round:
        return _Side("diameter", "D", pod.width_m), length
    return _Side("width", "W", pod.width_m), _Side("height", "H", pod.height_m), length


@dataclass(frozen=True)
class PodGrowth:
    """`with_payload_m` is the pod the payload needs, or the pod the kit closure built when sizing flies one.
    `base_by_parts`: the other parts need a pod larger than the sized one (`base_m` is theirs, not the sized pod).
    `larger_flown_m`: the pod a no-kit design flies when it is larger than the one it needs (the closure's settle)."""
    payload_name: str
    base_m: PodSize
    with_payload_m: PodSize
    drag_area_ratio: float
    wetted_area_ratio: float
    base_shell_kg: float
    with_shell_kg: float
    base_by_parts: bool = False
    larger_flown_m: Optional[PodSize] = None  # a no-kit design flown on a pod larger than `with_payload_m` (settle)
    # The built pod when the centreline overwrap widened the kit's pod beyond `with_payload_m` (gust-flutter Task 6f2,
    # master merge): `with_payload_m` is then the pod without the overwrap's growth, the overwrap's own line's start
    overwrap_pod_m: Optional[float] = None

    @property
    def ratios(self) -> tuple[tuple[_Side, float], ...]:
        """How many times each side of the base pod the payload's pod has."""
        return tuple((side, side.size_m / base.size_m)
                     for side, base in zip(_sides(self.with_payload_m), _sides(self.base_m)))

    @property
    def diameter_ratio(self) -> float:
        """Of the diameters; of a flat-sided pod the widths."""
        return self.with_payload_m.width_m / self.base_m.width_m

    @property
    def length_ratio(self) -> float:
        return self.with_payload_m.length_m / self.base_m.length_m

    @property
    def mass_delta_kg(self) -> float:
        return self.with_shell_kg - self.base_shell_kg

    @property
    def grown_sides(self) -> tuple[tuple[_Side, float], ...]:
        """The sides that grew by more than the pod search's resolution, with their ratios."""
        return tuple((side, ratio) for (side, ratio), base in zip(self.ratios, _sides(self.base_m))
                     if side.size_m - base.size_m > POD_DIAMETER_TOLERANCE_M)

    @property
    def past_cap(self) -> str:
        """Which dimension(s) pass the kit's growth cap: "", "diameter", "length" or "diameter and length"."""
        return " and ".join(side.name for side, ratio in self.ratios if ratio > MAX_POD_GROWTH)


def _pod_m(sizing: SizingOutput, bom: SelectedBOM, include_payload: bool) -> PodSize:
    """The pod the parts need, never smaller than the sized pod."""
    sized: PodSize = sized_pod_m(sizing)
    if not sized.is_round:
        return sized.grown_to(pod_for(pod_contents(sizing, bom, include_payload), kit_eligible(sizing)))
    diameter: float = max(required_fuselage_diameter_m(sizing, bom, include_payload), sized.width_m)
    length: float = max(required_fuselage_length_m(sizing, bom, diameter, include_payload), sized.length_m)
    return PodShape.round_pod(diameter, length)


def exceeds(pod: PodSize, other: PodSize) -> bool:
    """`pod` is larger than `other` in any dimension by more than the pod search's resolution. ValueError when one
    is round and the other flat."""
    if pod.is_round != other.is_round:
        raise ValueError(f"a round pod and a flat-sided one have no common sides to compare: {pod}, {other}")
    return any(a.size_m - b.size_m > POD_DIAMETER_TOLERANCE_M for a, b in zip(_sides(pod), _sides(other)))


def _differs(pod: PodSize, other: PodSize) -> bool:
    return exceeds(pod, other) or exceeds(other, pod)


def sized_pod_m(sizing: SizingOutput) -> PodSize:
    """Sizing's own pod (its geometry; a flown or built pod is carried separately)."""
    return sized_pod(sizing)


def _drag_area_m2(pod: PodSize, req: OperationalRequirements) -> float:
    """The pod's drag area at sizing's own cruise condition (`mission_solver._aero_state`)."""
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    return fuselage_drag_area_m2(pod, reynolds_number(rho, req.cruise_speed_ms, pod.length_m, mu))


def is_flown(sizing: SizingOutput) -> bool:
    """True when the closure flew a built or needed pod (both flown dimensions are set)."""
    return built_pod(sizing) is not None


def parts_pod_m(sizing: SizingOutput, bom: SelectedBOM) -> PodSize:
    """The pod the other parts and sizing need, whatever the payload (never smaller than the sized pod)."""
    return _pod_m(sizing, bom, include_payload=False)


def needed_pod_m(sizing: SizingOutput, bom: SelectedBOM) -> PodSize:
    """The pod the design needs: the larger of the pod an internal payload needs and the pod the other parts need,
    never smaller than the sized pod (without an internal payload, the parts' pod)."""
    return _pod_m(sizing, bom, include_payload=True)


def flown_pod_needed_m(sizing: SizingOutput, bom: SelectedBOM) -> Optional[PodSize]:
    """Final review I1: the pod a design without a kit must fly and weigh (`needed_pod_m`) when it is larger than the
    sized pod (by more than the pod search's resolution), else None (the sized pod houses everything)."""
    needed: PodSize = needed_pod_m(sizing, bom)
    return needed if exceeds(needed, sized_pod_m(sizing)) else None


def is_flown_by_kit(sizing: SizingOutput) -> bool:
    """True when the flown pod is a kit's (the kit closure anchors it); a no-kit design flies the pod it needs."""
    return is_flown(sizing) and sizing.kit_pod_anchor_m is not None


def is_cad_flown(sizing: SizingOutput) -> bool:
    """True for a design re-sized on the CAD ledger and its packed pod past the Group 2 kit cap (K-71)."""
    return sizing.structure_source == AS_BUILT_LEDGER_SOURCE


def _flown_m(sizing: SizingOutput) -> Optional[PodSize]:
    return built_pod(sizing)


def payload_fits_without_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> bool:
    """True for an internal payload that grows the pod in neither dimension (the report says so)."""
    return internal_payload_box(bom) is not None and payload_pod_growth(sizing, bom, req) is None


def _parts_phrase(sizing: SizingOutput, base: PodSize) -> str:
    """The pod the other parts need, named by its true size: theirs when larger than the sized pod, else the sized."""
    if exceeds(base, sized_pod_m(sizing)):
        return f"the {_mm(base)} pod the other parts need"
    return f"the sized {_mm(base)} pod"


def _fit_basis(sizing: SizingOutput, base: PodSize) -> str:
    """What sizing flies when the payload fits the parts' pod `base` (never "the sized pod" when that is smaller)."""
    flown = _flown_m(sizing)
    if is_flown_by_kit(sizing):
        return FLOWN_BASIS
    if is_cad_flown(sizing):
        return CAD_FLOWN_BASIS
    if flown is not None:
        if exceeds(flown, base):
            return f"sizing flies the larger {_mm(flown)} pod"
        return "sizing flies that pod" if not _differs(flown, base) else f"sizing flies the {_mm(flown)} pod"
    if exceeds(base, sized_pod_m(sizing)):
        return f"sizing flies only the sized {_mm(sized_pod_m(sizing))} pod (the larger pod is not in its drag or mass)"
    return NO_GROWTH


def no_growth_text(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> str:
    """The report line for an internal payload that fits the pod the other parts need, with that pod's true size and
    what sizing flies (final review I1)."""
    base: PodSize = parts_pod_m(sizing, bom)
    basis: str = _fit_basis(sizing, base)
    joiner: str = " " if basis == NO_GROWTH else "; "
    return (f"{PAYLOAD_POD_PREFIX}the {payload_display_name(req.payload_model)} fits inside "
            f"{_parts_phrase(sizing, base)}{joiner}{basis}")


def no_growth_row_text(sizing: SizingOutput, bom: SelectedBOM) -> str:
    """The results row's clause for an internal payload that grows no pod: the pod it fits, by its true size."""
    base: PodSize = parts_pod_m(sizing, bom)
    pod: str = (f"the {_mm(base)} pod the other parts need" if exceeds(base, sized_pod_m(sizing))
                else "the sized pod")
    return f"fits {pod} {NO_GROWTH}"


def _overwrap_split(sizing: SizingOutput, bom: SelectedBOM, grown: PodSize) -> tuple[PodSize, Optional[float]]:
    """A kit pod the centreline overwrap widened (`SizingOutput.overwrap_pod_growth`, Task 6f2) is split at the pod
    without that growth: the payload's line runs to it and the overwrap's own line ("Pod widened for the centreline
    overwrap") from it, so the two never state the same growth against different baselines (master merge). Returns
    (the payload's grown pod, the built diameter (a flat pod's width) the overwrap reaches, or None when it widened
    nothing)."""
    growth = sizing.overwrap_pod_growth
    if growth is None or not is_flown_by_kit(sizing):
        return grown, None
    diameter: float = growth.pod_without_m
    if not grown.is_round:
        return PodShape.flat(diameter, grown.height_m, grown.length_m, grown.nose_radius_m), growth.pod_m
    length: float = max(required_fuselage_length_m(sizing, bom, diameter), sized_pod(sizing).length_m)
    return PodShape.round_pod(diameter, length), growth.pod_m


def payload_pod_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> Optional[PodGrowth]:
    """The growth the internal payload causes, or None for an external payload or one that grows neither dimension
    by more than the pod search's resolution. When the closure flew a built or needed pod, that pod is the grown pod,
    so the ratios and the mass cost describe what sizing flew (a kit's is capped at MAX_POD_GROWTH). A no-kit design
    is measured on the pod its payload needs; a larger pod it flies is carried as `larger_flown_m`."""
    if internal_payload_box(bom) is None:
        return None
    base: PodSize = parts_pod_m(sizing, bom)
    flown = _flown_m(sizing)
    kit_flown: bool = is_flown_by_kit(sizing)
    needed: PodSize = needed_pod_m(sizing, bom)
    # what sizing flew, unless a no-kit design flies a pod larger than it needs (then the need, and the larger pod)
    larger: Optional[PodSize] = flown if flown is not None and not kit_flown and exceeds(flown, needed) else None
    grown: PodSize = flown if flown is not None and larger is None and (kit_flown or not _differs(flown, needed)) \
        else needed
    grown, overwrap_pod_m = _overwrap_split(sizing, bom, grown)
    if not exceeds(grown, base):
        return None
    return PodGrowth(payload_name=payload_display_name(req.payload_model), base_m=base, with_payload_m=grown,
                     drag_area_ratio=_drag_area_m2(grown, req) / _drag_area_m2(base, req),
                     wetted_area_ratio=_wetted_ratio(grown, base),
                     base_shell_kg=pod_shell_kg(sizing.mtow_kg, base, kit_built=kit_flown),
                     with_shell_kg=pod_shell_kg(sizing.mtow_kg, grown, kit_built=kit_flown),
                     base_by_parts=exceeds(base, sized_pod_m(sizing)), larger_flown_m=larger,
                     overwrap_pod_m=overwrap_pod_m)


def _wetted_ratio(pod: PodSize, base: PodSize) -> float:
    if not pod.is_round:
        return pod.wetted_area_m2 / base.wetted_area_m2
    return pod.width_m * pod.length_m / (base.width_m * base.length_m)  # so no saved figure moves in its last bit


def pod_size_text(pod: PodSize, times: str = " × ", decimals: int = 0) -> str:
    """A pod's sizes in mm: "162 × 809 mm" for a round one, "111 × 103 × 687 mm" (W × H × L) for a flat one."""
    return f"{times.join(f'{side.size_m * MM_PER_M:.{decimals}f}' for side in _sides(pod))} mm"


def _mm(pod: PodSize) -> str:
    return pod_size_text(pod)


def _overwrap_clause(growth: PodGrowth) -> str:
    """The pointer from the payload's share to the overwrap's (`_overwrap_split`); empty when the overwrap widened
    nothing."""
    if growth.overwrap_pod_m is None:
        return ""
    return (f"; the centreline overwrap then widens the pod on to {growth.overwrap_pod_m * MM_PER_M:.0f} mm "
            f"(its own line)")


def _mass_text(growth: PodGrowth) -> str:
    return f"{growth.mass_delta_kg * G_PER_KG:+.0f} g ({growth.with_shell_kg / growth.base_shell_kg - 1:+.0%})"


def pod_growth_text(growth: PodGrowth, flown_by_closure: bool, kit_built: bool = True, cad_flown: bool = False) -> str:
    """The growth line. `flown_by_closure`/`kit_built`: the closure flew the grown pod, a kit's or (without a kit)
    the pod the design needs; `cad_flown`: sizing ran on the CAD's packed pod past the kit cap (final review M2)."""
    past: str = f", {growth.past_cap} {CAP_PHRASE}" if growth.past_cap else ""
    past = past.replace(f", diameter {CAP_PHRASE}", f", {CAP_PHRASE}")  # a diameter-only overshoot keeps the short form
    basis: str = (CAD_FLOWN_BASIS if cad_flown else
                  (NO_KIT_FLOWN_BASIS if not kit_built else FLOWN_BASIS) if flown_by_closure else NOT_FLOWN_BASIS)
    if growth.larger_flown_m is not None and not cad_flown:
        basis = f"sizing flies and weighs the larger {_mm(growth.larger_flown_m)} pod (no kit; see the closure notes)"
    built: bool = flown_by_closure and kit_built and not cad_flown and growth.overwrap_pod_m is None
    verb: str = "is built at" if built else "needs"  # with the overwrap's split, the built pod is the overwrap's
    where: str = (f"the other parts need {_mm(growth.base_m)}" if growth.base_by_parts
                  else f"the other parts fit the sized {_mm(growth.base_m)} pod")
    ratios: str = ", ".join(f"{side.name} ×{ratio:.2f}" for side, ratio in growth.ratios)
    return (f"{PAYLOAD_POD_PREFIX}the {growth.payload_name} inside {verb} {_mm(growth.with_payload_m)} where {where} "
            f"({ratios}{past}); fuselage drag area "
            f"{growth.drag_area_ratio - 1:+.0%}, pod skin area {growth.wetted_area_ratio - 1:+.0%}, pod shell mass "
            f"{_mass_text(growth)}; {basis}{_overwrap_clause(growth)}")


def growth_text(growth: PodGrowth, sizing: SizingOutput) -> str:
    """`pod_growth_text` with what `sizing` flew (the report and the warnings use this one)."""
    return pod_growth_text(growth, is_flown(sizing), is_flown_by_kit(sizing), is_cad_flown(sizing))


def flown_pod_name(sizing: SizingOutput, bom: Optional[SelectedBOM]) -> str:
    """Which pod a design without a kit flies (final review M2): the payload's when it grows the parts' pod, else the
    other parts'."""
    if bom is None:
        return "the pod the closure flew"
    flown = _flown_m(sizing)
    if flown is not None and exceeds(flown, needed_pod_m(sizing, bom)):
        return "larger than the pod the design needs; see the closure notes"
    grows: bool = internal_payload_box(bom) is not None and exceeds(needed_pod_m(sizing, bom), parts_pod_m(sizing, bom))
    return "the pod the payload needs" if grows else "the pod the other parts need"


def pod_growth_row_text(growth: PodGrowth) -> str:
    """The results row's clause: only the dimension(s) that grow, with the drag and mass cost."""
    ratios: list[str] = [f"×{ratio:.2f} {side.letter}" for side, ratio in growth.grown_sides]
    return (f"pod {', '.join(ratios)} for it (drag area {growth.drag_area_ratio - 1:+.0%}, "
            f"shell mass {_mass_text(growth)}){_overwrap_clause(growth)}")
