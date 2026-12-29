"""The pod of a saved record as a `PodShape`, the wing's joint as a `WingJoint`, and back. A record from before
`PodRecord` existed has a diameter and a length instead: it reads as the round pod it was."""

from typing import Optional

from src.schemas.pod import PodRecord, WingJointRecord
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint
from src.units import MM_PER_M


def record_of(shape: PodShape) -> PodRecord:
    return PodRecord(width_m=shape.width_m, height_m=shape.height_m, corner_radius_m=shape.corner_radius_m,
                     length_m=shape.length_m, nose_length_m=shape.nose_length_m)


def joint_record_of(joint: WingJoint) -> WingJointRecord:
    return WingJointRecord(socket_od_m=joint.socket_od_m, wrap_length_m=joint.wrap_length_m, boss_m=joint.boss_m,
                           wood_over_m=joint.wood_over_m)


def wing_joint_of(sizing: SizingOutput) -> Optional[WingJoint]:
    """The joint the design's pod was sized for; None without a kit, and for a round pod."""
    record = sizing.wing_joint
    if record is None:
        return None
    return WingJoint(record.socket_od_m, record.wrap_length_m, record.boss_m, record.wood_over_m)


def _shape_of(record: PodRecord) -> PodShape:
    return PodShape(record.width_m, record.height_m, record.corner_radius_m, record.length_m, record.nose_length_m)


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


def on_contents_pod(sizing: SizingOutput) -> SizingOutput:
    """The design on the pod that its contents alone ask for: what the wing joint's wrap widens. Itself with a round
    pod, which sizing never widens for the wrap."""
    if sizing.pod is None or sizing.contents_pod_width_m is None:
        return sizing
    pod = sized_pod(sizing)
    bare = PodShape.flat(min(sizing.contents_pod_width_m, pod.width_m), pod.height_m, pod.length_m, pod.nose_length_m)
    return sizing.model_copy(update={"pod": record_of(bare)})


def built_pod(sizing: SizingOutput) -> Optional[PodShape]:
    """The built pod whose drag and mass sizing was closed on; None for a design sized without one."""
    if sizing.built_pod is not None:
        return _shape_of(sizing.built_pod)
    return _old_round_pod(sizing.built_pod_diameter_m, sizing.built_pod_length_m)


def built_pod_fields(pod: Optional[PodShape]) -> dict[str, object]:
    """The record's fields of a built pod, all of them, so that none is left from another; None clears them. The old two
    hold a flat pod's equivalent diameter and its length. A round pod's record keeps its old form."""
    if pod is None:
        return {"built_pod_diameter_m": None, "built_pod_length_m": None, "built_pod": None}
    return {"built_pod_diameter_m": pod.equivalent_diameter_m, "built_pod_length_m": pod.length_m,
            "built_pod": None if pod.is_round else record_of(pod)}


def cad_pod(cad: CADArtifacts) -> Optional[PodShape]:
    """The pod the CAD packed; None in records saved before the CAD kept it."""
    if cad.pod is not None:
        return _shape_of(cad.pod)
    if cad.built_pod_m is not None:
        return PodShape.round_pod(*cad.built_pod_m)
    return _old_round_pod(cad.fuselage_diameter_m, cad.fuselage_length_m)


def pod_size_text(pod: PodShape) -> str:
    """The pod's size in the words the report, the form and the README use (plan Task 15): a flat-sided pod as
    "110 × 112 × 759 mm (W × H × L)", a round one as "162 mm round × 809 mm"."""
    if pod.is_round:
        return f"{pod.width_m * MM_PER_M:.0f} mm round × {pod.length_m * MM_PER_M:.0f} mm"
    sides = " × ".join(f"{side * MM_PER_M:.0f}" for side in (pod.width_m, pod.height_m, pod.length_m))
    return f"{sides} mm (W × H × L)"
