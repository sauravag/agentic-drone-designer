"""Plan Task 15's words, done in Task 17a: the report states the pod's shape and size as built, the wing joint and
what governs it, the tail arm, what is not modelled or checked, and for a hand-launched round pod why its kit cannot be
built as drawn (review 13q items 4-5: without claiming a different pod is the only cure)."""

from pathlib import Path

from src.agent import report, report_pod
from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT, round_pod_text
from src.tools.sizing.pod_pass import ROUND_FOR_BELLY
from src.schemas.pod import WingJointRecord
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from tests.as_built_fixtures import cad, kit_sizing
from tests.reference_designs import G1_ELECTRIC_FW, G1_HAND_LAUNCH as G1_HAND

FLAT = PodShape.flat(0.110, 0.112, 0.759)


def _flat_sizing():
    joint = WingJointRecord(socket_od_m=0.016, wrap_length_m=0.064, boss_m=0.003, wood_over_m=0.004)
    return kit_sizing(4.019).model_copy(update={
        "pod": record_of(FLAT), "built_pod": record_of(FLAT), "wing_joint": joint, "tail_arm_m": 0.602,
        "tail_arm_chords": 4.0, "tail_boom_od_m": 0.016, "tail_boom_id_m": 0.014,
        "tail_arm_note": "the arm is 4.0 chords"})


def _text(tmp_path: Path, sizing, cad_, req=G1_ELECTRIC_FW) -> str:
    inputs = report.ReportInputs(run_id="r1", out_dir=tmp_path, requirements=req, sizing=sizing, bom=None, aero=None,
                                 cad=cad_, fcs=None, converged=True, iterations=1)
    return "".join(report_pod.pod_section(inputs))


def test_the_section_gives_the_pod_as_built_with_its_shape_and_sides(tmp_path: Path) -> None:
    text = _text(tmp_path, _flat_sizing(), cad(4.019, pod=record_of(FLAT), pod_length_note="lengthened for balance"))
    assert f"## {report_pod.SECTION_POD}" in text
    assert "flat-sided pod, 110 × 112 × 759 mm (W × H × L) as packed in the CAD" in text
    assert "lengthened for balance" in text


def test_the_section_gives_the_wing_joint_and_its_governing_check(tmp_path: Path) -> None:
    fault = "Do not build this kit as drawn: plate over the sleeve"
    text = _text(tmp_path, _flat_sizing(), cad(4.019, side_plates_checked=True, side_plate_fault=fault))
    assert "16 mm carbon socket" in text and "64 mm carbon overwrap" in text
    assert f"governing check: {fault}" in text


def test_a_ready_joint_says_its_checks_pass_and_where_the_worst_ratio_is_not_recorded(tmp_path: Path) -> None:
    text = _text(tmp_path, _flat_sizing(), cad(4.019, side_plates_checked=True))
    assert "the side plates' checks pass" in text and "worst ratio: not in the run record" in text


def test_the_section_gives_the_tail_arm_and_its_tube(tmp_path: Path) -> None:
    text = _text(tmp_path, _flat_sizing(), cad(4.019))
    assert "tail arm 602 mm (4.0 chords) on a 16 x 14 mm carbon tube; the arm is 4.0 chords" in text


def test_the_section_lists_what_is_not_modelled_or_checked(tmp_path: Path) -> None:
    text = _text(tmp_path, _flat_sizing(), cad(4.019))
    for item in report_pod.NOT_MODELLED:
        assert item in text


def test_a_hand_launched_round_pod_says_there_is_no_kit_and_why(tmp_path: Path) -> None:
    """Task 16: no kit on a round pod; the report gives the refusal's own sentence, and no cure."""
    round_sizing = kit_sizing(4.080).model_copy(update={"pod": record_of(PodShape.round_pod(0.162, 0.809))})
    text = _text(tmp_path, round_sizing, cad(4.169), G1_HAND)
    assert "162 mm round × 809 mm" in text
    assert report.inline(round_pod_text(ROUND_FOR_BELLY)) in text
    assert "wing seat" not in text and "cure" not in text


def test_a_wheeled_flat_pod_has_no_round_pod_paragraph(tmp_path: Path) -> None:
    assert NO_ROUND_KIT not in _text(tmp_path, _flat_sizing(), cad(4.019))
