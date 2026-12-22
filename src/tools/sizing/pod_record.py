"""The pod of a saved record as a `PodShape`, and back. A record from before `PodRecord` existed has a diameter and a
length instead: it reads as the round pod it was."""

from typing import Optional

from src.schemas.pod import PodRecord
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.sizing.pod_shape import PodShape


def record_of(shape: PodShape) -> PodRecord:
    return PodRecord(width_m=shape.width_m, height_m=shape.height_m, corner_radius_m=shape.corner_radius_m,
                     length_m=shape.length_m)


def _shape_of(record: PodRecord) -> PodShape:
    return PodShape(record.width_m, record.height_m, record.corner_radius_m, record.length_m)


def _old_round_pod(diameter_m: Optional[float], length_m: Optional[float]) -> Optional[PodShape]:
    """The round pod of an old record's two fields; None unless it has both."""
    if diameter_m is None or length_m is None:
        return None
    return PodShape.round_pod(diameter_m, length_m)


def sized_pod(sizing: SizingOutput) -> PodShape:
    """The pod sizing gave the design."""
    if sizing.pod is not None:
        return _shape_of(sizing.pod)
    return PodShape.round_pod(sizing.fuselage_diameter_m, sizing.fuselage_length_m)


def built_pod(sizing: SizingOutput) -> Optional[PodShape]:
    """The built pod whose drag and mass sizing was closed on; None for a design sized without one."""
    if sizing.built_pod is not None:
        return _shape_of(sizing.built_pod)
    return _old_round_pod(sizing.built_pod_diameter_m, sizing.built_pod_length_m)


def cad_pod(cad: CADArtifacts) -> Optional[PodShape]:
    """The pod the CAD packed; None in records saved before the CAD kept it."""
    if cad.pod is not None:
        return _shape_of(cad.pod)
    if cad.built_pod_m is not None:
        return PodShape.round_pod(*cad.built_pod_m)
    return _old_round_pod(cad.fuselage_diameter_m, cad.fuselage_length_m)
