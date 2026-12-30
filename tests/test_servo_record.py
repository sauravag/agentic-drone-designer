"""The kit's 9 g servo is one record, from its maker's table, used by the nose and the control surfaces alike; and a
servo placed with its ears is checked clear of every part round it and of the pod's skin (task 17d step 1)."""

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.servo_record import SG92R  # noqa: E402


def test_the_record_is_the_makers_table():
    """towerpro.com.tw/product/sg92r-7, read 2026-12-30: B 22.8, C 26.7, D 12.6, E 32.5, F 16, A 34.5 mm."""
    assert (SG92R.long_m, SG92R.high_m, SG92R.ear_width_m) == (0.0228, 0.0267, 0.0126)
    assert (SG92R.over_ears_m, SG92R.ears_up_m, SG92R.shaft_top_m) == (0.0325, 0.016, 0.0345)
    assert SG92R.ear_m == pytest.approx(0.00485)
    assert "stand-ins" in SG92R.basis and "28.6 mm" in SG92R.basis and "5.9 mm" in SG92R.basis


def test_the_nose_and_the_control_surfaces_use_that_one_record():
    from src.tools.aero_cad import nose_gear  # noqa: PLC0415
    from src.tools.fabrication import servo_fit  # noqa: PLC0415

    assert servo_fit.SERVO_M == (SG92R.long_m, SG92R.thick_m, SG92R.high_m)
    assert servo_fit.EAR_M == SG92R.ear_m
    assert servo_fit.EAR_UP_M == (SG92R.ears_up_m, SG92R.ears_up_m + SG92R.ear_thick_m)
    assert sorted(nose_gear.SERVO_SIZE_M) == sorted((SG92R.long_m, SG92R.thick_m, SG92R.high_m))
    assert (nose_gear.SERVO_KG, nose_gear.SERVO_TORQUE_NM) == (SG92R.mass_kg, SG92R.torque_nm)


def test_the_servo_with_its_ears_is_checked_against_the_parts_round_it():
    """A servo upright on a plate's edge with one ear over a block: the ear's 0.45 mm in the block is said, the body
    clear of it is not."""
    import build123d as bd  # noqa: PLC0415

    from src.tools.aero_cad.placed import PlacedComponent  # noqa: PLC0415
    from src.tools.fabrication.servo_room import faults, servo_solids  # noqa: PLC0415

    # body across y from 26.3 to 49.1 mm (22.8 long), its ears 4.85 mm beyond each end: the inner one to y 21.45
    servo = PlacedComponent("nose_servo", "box", SG92R.mass_kg, (SG92R.thick_m, SG92R.long_m, SG92R.high_m),
                            (0.0539, 0.0377, -0.0160), False)
    block = bd.Box(0.0266, 0.003, 0.052, align=(bd.Align.MIN, bd.Align.MIN, bd.Align.CENTER)).moved(
        bd.Location((0.0426, 0.019, 0.0)))  # MB-Rb: y 19 to 22 mm
    said = faults(servo_solids(servo, SG92R, hanging=False), [("MB-Rb", block)])
    assert said == ["the steering servo's ears run 0.55 mm into MB-Rb"]


def test_a_servo_run_longer_than_its_own_lead_is_told_its_extension():
    """Task 17d step 6: the record's lead, 25 cm by its maker; a run to a servo longer than that gets an extension line
    in its note, one as long as it falls short; a run within it gets none."""
    import dataclasses  # noqa: PLC0415

    from src.tools.electrical.run_set import WireRun  # noqa: PLC0415
    from src.tools.electrical.wiring import with_lead_notes  # noqa: PLC0415

    assert SG92R.lead_m == 0.25 and "25 cm" in SG92R.basis
    run = WireRun("flight_controller", "nose_servo", 5.0, None, None, 26, 0.209, "servo plug", 0.004, 3, "signal",
                  None, "output 9", ())
    long = dataclasses.replace(run, to_part="htail_servo_right", length_m=0.612)
    near, far = with_lead_notes((run, long), ("nose_servo", "htail_servo_right"))
    assert near.note == "output 9"
    assert far.note == "output 9; the kit's servo (Tower Pro SG92R) has a 250 mm lead: an extension of 362 mm"


def test_g1s_steering_servo_reaches_the_controller_on_its_own_lead():
    """Behind the firewall the run is 209 mm (it was 264, past the lead, and nothing said so)."""
    from src.tools.electrical.wiring import routed_wiring  # noqa: PLC0415
    from tests.test_nose_mount import packed  # noqa: PLC0415

    p = packed("g1")
    run = next(r for r in routed_wiring(p.sizing, p.bom, p.layout, p.result.components) if r.to_part == "nose_servo")
    assert run.length_m <= SG92R.lead_m and "extension" not in run.note
