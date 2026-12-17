"""What an internal payload costs the pod: the pod the other parts and the sized pod need against the pod that also
houses the payload, as diameter, length, fuselage drag area and skin (wetted) area ratios (spec decision 4). Pure: it
measures and words the growth for the report, the results row and the warnings; it changes no design."""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.payload_catalog import payload_display_name
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.aero_cad.components import required_fuselage_diameter_m, required_fuselage_length_m
from src.tools.aero_cad.placed import internal_payload_box
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, POD_DIAMETER_TOLERANCE_M
from src.tools.sizing.mass_model import pod_shell_kg
from src.tools.sizing.aero_model import air_properties, fuselage_drag_area_m2, reynolds_number
from src.units import MM_PER_M

PodSize = tuple[float, float]  # (diameter m, length m)
CAP_PHRASE: Final[str] = f"past the {MAX_POD_GROWTH:g}× kit pod-growth cap"
FLOWN_BASIS: Final[str] = "sizing flies and weighs the built pod (kit closure)"
NO_KIT_FLOWN_BASIS: Final[str] = "sizing flies and weighs this pod (no kit: the closure books the pod the payload needs)"
NOT_FLOWN_BASIS: Final[str] = ("not in sizing's drag or mass (no kit closure); the CAD and VSPAERO see the grown "
                               "pod")
NO_GROWTH_ROW_TEXT: Final[str] = "fits the sized pod (no growth)"
G_PER_KG: Final[float] = 1e3


@dataclass(frozen=True)
class PodGrowth:
    """`with_payload_m` is the pod the payload needs, or the pod the kit closure built when sizing flies one."""
    payload_name: str
    base_m: PodSize
    with_payload_m: PodSize
    drag_area_ratio: float
    wetted_area_ratio: float
    base_shell_kg: float
    with_shell_kg: float

    @property
    def diameter_ratio(self) -> float:
        return self.with_payload_m[0] / self.base_m[0]

    @property
    def length_ratio(self) -> float:
        return self.with_payload_m[1] / self.base_m[1]

    @property
    def mass_delta_kg(self) -> float:
        return self.with_shell_kg - self.base_shell_kg

    @property
    def grew_diameter(self) -> bool:
        return self.with_payload_m[0] - self.base_m[0] > POD_DIAMETER_TOLERANCE_M

    @property
    def grew_length(self) -> bool:
        return self.with_payload_m[1] - self.base_m[1] > POD_DIAMETER_TOLERANCE_M

    @property
    def past_cap(self) -> str:
        """Which dimension(s) pass the kit's growth cap: "", "diameter", "length" or "diameter and length"."""
        passed = [n for n, r in (("diameter", self.diameter_ratio), ("length", self.length_ratio)) if r > MAX_POD_GROWTH]
        return " and ".join(passed)


def _pod_m(sizing: SizingOutput, bom: SelectedBOM, include_payload: bool) -> PodSize:
    """The pod the parts need, never smaller than the sized pod."""
    diameter: float = max(required_fuselage_diameter_m(sizing, bom, include_payload), sizing.fuselage_diameter_m)
    length: float = max(required_fuselage_length_m(sizing, bom, diameter, include_payload), sizing.fuselage_length_m)
    return diameter, length


def _drag_area_m2(pod: PodSize, req: OperationalRequirements) -> float:
    """The pod's drag area at sizing's own cruise condition (`mission_solver._aero_state`)."""
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    diameter, length = pod
    return fuselage_drag_area_m2(length, diameter, reynolds_number(rho, req.cruise_speed_ms, length, mu))


def is_flown(sizing: SizingOutput) -> bool:
    """True when the kit closure flew a built pod (both built dimensions are set)."""
    return sizing.built_pod_diameter_m is not None and sizing.built_pod_length_m is not None


def parts_pod_m(sizing: SizingOutput, bom: SelectedBOM) -> PodSize:
    """The pod the other parts and sizing need, whatever the payload (never smaller than the sized pod)."""
    return _pod_m(sizing, bom, include_payload=False)


def is_flown_by_kit(sizing: SizingOutput) -> bool:
    """True when the flown pod is a kit's (the kit closure anchors it); a no-kit design flies the payload's pod."""
    return is_flown(sizing) and sizing.kit_pod_anchor_m is not None


def payload_pod_needed_m(sizing: SizingOutput, bom: SelectedBOM) -> Optional[PodSize]:
    """The pod the parts and an internal payload need when the payload grows it past the pod the parts and sizing
    need (what a no-kit design is flown on, as a kit design is flown on its built pod); None for an external payload
    or one that grows neither dimension by more than the pod search's resolution."""
    if internal_payload_box(bom) is None:
        return None
    base: PodSize = _pod_m(sizing, bom, include_payload=False)
    grown: PodSize = _pod_m(sizing, bom, include_payload=True)
    return None if all(g - b <= POD_DIAMETER_TOLERANCE_M for g, b in zip(grown, base)) else grown


def payload_fits_without_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> bool:
    """True for an internal payload that grows the pod in neither dimension (the report says so)."""
    return internal_payload_box(bom) is not None and payload_pod_growth(sizing, bom, req) is None


def no_growth_text(req: OperationalRequirements) -> str:
    return f"payload pod: the {payload_display_name(req.payload_model)} fits inside the sized pod (no growth)"


def payload_pod_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> Optional[PodGrowth]:
    """The growth the internal payload causes, or None for an external payload or one that grows neither dimension
    by more than the pod search's resolution. When the kit closure flew a built pod, that pod is the grown pod, so
    the ratios and the mass cost describe what sizing flew (it is capped at MAX_POD_GROWTH)."""
    if internal_payload_box(bom) is None:
        return None
    base: PodSize = _pod_m(sizing, bom, include_payload=False)
    flown: bool = is_flown(sizing)
    kit_flown: bool = is_flown_by_kit(sizing)
    grown: PodSize = ((sizing.built_pod_diameter_m, sizing.built_pod_length_m) if flown
                      else _pod_m(sizing, bom, include_payload=True))
    if all(g - b <= POD_DIAMETER_TOLERANCE_M for g, b in zip(grown, base)):
        return None
    return PodGrowth(payload_name=payload_display_name(req.payload_model), base_m=base, with_payload_m=grown,
                     drag_area_ratio=_drag_area_m2(grown, req) / _drag_area_m2(base, req),
                     wetted_area_ratio=grown[0] * grown[1] / (base[0] * base[1]),
                     base_shell_kg=pod_shell_kg(sizing.mtow_kg, *base, kit_built=kit_flown),
                     with_shell_kg=pod_shell_kg(sizing.mtow_kg, *grown, kit_built=kit_flown))


def _mm(pod: PodSize) -> str:
    return f"{pod[0] * MM_PER_M:.0f}×{pod[1] * MM_PER_M:.0f} mm"


def _mass_text(growth: PodGrowth) -> str:
    return f"{growth.mass_delta_kg * G_PER_KG:+.0f} g ({growth.with_shell_kg / growth.base_shell_kg - 1:+.0%})"


def pod_growth_text(growth: PodGrowth, flown_by_closure: bool, kit_built: bool = True) -> str:
    past: str = f", {growth.past_cap} {CAP_PHRASE}" if growth.past_cap else ""
    past = past.replace(f", diameter {CAP_PHRASE}", f", {CAP_PHRASE}")  # a diameter-only overshoot keeps the short form
    basis: str = (NO_KIT_FLOWN_BASIS if not kit_built else FLOWN_BASIS) if flown_by_closure else NOT_FLOWN_BASIS
    verb: str = "is built at" if flown_by_closure and kit_built else "needs"
    return (f"payload pod: the {growth.payload_name} inside {verb} {_mm(growth.with_payload_m)} where the other parts "
            f"and the sized pod need {_mm(growth.base_m)} (diameter ×{growth.diameter_ratio:.2f}, length "
            f"×{growth.length_ratio:.2f}{past}); fuselage drag area {growth.drag_area_ratio - 1:+.0%}, pod skin area "
            f"{growth.wetted_area_ratio - 1:+.0%}, pod shell mass {_mass_text(growth)}; {basis}")


def pod_growth_row_text(growth: PodGrowth) -> str:
    """The results row's clause: only the dimension(s) that grow, with the drag and mass cost."""
    ratios: list[str] = ([f"×{growth.diameter_ratio:.2f} D"] if growth.grew_diameter else []) + (
        [f"×{growth.length_ratio:.2f} L"] if growth.grew_length else [])
    return (f"pod {', '.join(ratios)} for it (drag area {growth.drag_area_ratio - 1:+.0%}, "
            f"shell mass {_mass_text(growth)})")
