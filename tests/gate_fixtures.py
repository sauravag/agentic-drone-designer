"""Shared builders for the gate-text and results-summary tests."""
from src.schemas.state import CADArtifacts


def cad_artifacts(**update: object) -> CADArtifacts:
    """A valid CAD artifact record; `update` overrides any field."""
    fields = dict(oml_vsp3_path="a.vsp3", oml_step_path="b.step", assembly_step_path="c.step", x_cg_m=0.3,
                  static_margin=0.11, collision_count=0, as_built_mass_kg=5.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                  izz_kgm2=1.0, ixz_kgm2=0.0)
    return CADArtifacts(**{**fields, **update})
