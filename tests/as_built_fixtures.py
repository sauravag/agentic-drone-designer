"""Fixture builders for the as-built agreement tests: matched G1 sized on a kit, and a stub CAD."""

from typing import Optional

from src.agent import critic
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE, KIT_SOURCE, MODEL_ESTIMATE
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW

KIT_POD_M: tuple[float, float] = (0.1638, 0.8928)
CAD_POD_M: tuple[float, float] = (0.1650, 0.8950)


def sized_on(mtow: float, source: Optional[str], **update: object) -> SizingOutput:
    """matched G1 with the closure's fields set (a copy: the mass closure is not re-validated)."""
    fields: dict[str, object] = {"mtow_kg": mtow, "structure_source": source, "built_mass_passes": 3}
    if source in (KIT_SOURCE, CYCLE_RESOLVED_KIT_SOURCE):
        fields |= {"built_pod_diameter_m": KIT_POD_M[0], "built_pod_length_m": KIT_POD_M[1],
                   "kit_pod_anchor_m": 0.1371}
    return matched_g1()[0].model_copy(update=fields | update)


def kit_sizing(mtow: float) -> SizingOutput:
    return sized_on(mtow, KIT_SOURCE)


def nokit_sizing(mtow: float) -> SizingOutput:
    return sized_on(mtow, MODEL_ESTIMATE)


def cad(as_built: float, **update: object) -> CADArtifacts:
    fields: dict[str, object] = {"oml_vsp3_path": "a.vsp3", "oml_step_path": "b.step",
                                 "assembly_step_path": "c.step", "x_cg_m": 0.3, "static_margin": 0.11,
                                 "collision_count": 0, "as_built_mass_kg": as_built, "ixx_kgm2": 1.0,
                                 "iyy_kgm2": 1.0, "izz_kgm2": 1.0, "ixz_kgm2": 0.0}
    return CADArtifacts(**(fields | update))


def agreement_gate(sizing: SizingOutput, built: CADArtifacts) -> critic.GateResult:
    """The gate on matched G1's requirements and parts list (the limits K-70 re-checks)."""
    return critic.agreement_gate(sizing, built, G1_ELECTRIC_FW, matched_g1()[1])
