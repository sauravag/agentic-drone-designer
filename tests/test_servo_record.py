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
    assert near.note == ("output 9; the steering servo's lead plugs into an extension at its hatch, bought as one of "
                         "300 mm, so that the servo comes out with its own lead")  # review-17d I5
    assert far.note == ("output 9; the kit's servo (Tower Pro SG92R) has a 250 mm lead: an extension of 362 mm, "
                        "bought as one of 450 mm")
    assert far.mass_kg == pytest.approx(long.mass_kg + 0.002)  # its two plugs, 1 g each at most (PLUG_BASIS)
    assert near.mass_kg == pytest.approx(run.mass_kg + 0.002)  # the hatch extension's two plugs


def test_g1s_steering_servo_reaches_the_controller_on_its_own_lead():
    """Behind the firewall the run is 209 mm (it was 264, past the lead, and nothing said so)."""
    from src.tools.electrical.wiring import routed_wiring  # noqa: PLC0415
    from tests.test_nose_mount import packed  # noqa: PLC0415

    p = packed("g1")
    run = next(r for r in routed_wiring(p.sizing, p.bom, p.layout, p.result.components) if r.to_part == "nose_servo")
    assert run.length_m <= SG92R.lead_m  # review-17d I5: it still takes an extension at its hatch, to come out by


def test_the_extensions_are_bought_and_costed_in_sold_lengths():
    """Task 17d: an extension is a thing to buy, in a length that is sold (BenchCraft's range at Motion RC, read
    2026-12-30: 150, 300, 450, 600, 900 and 1200 mm), the next one up; on the build sheet's electrical list, and in the
    cost in place of that run's wire and plugs, "not priced" with its reason."""
    import dataclasses  # noqa: PLC0415

    from src.tools.cost.wiring_pricing import wiring_lines  # noqa: PLC0415
    from src.tools.cost.wiring_runs import RunRow  # noqa: PLC0415
    from src.tools.electrical.run_set import SERVO_PLUG, WireRun  # noqa: PLC0415
    from src.tools.electrical.wiring import SOLD_EXTENSIONS_M, electrical_section, with_lead_notes  # noqa: PLC0415

    assert SOLD_EXTENSIONS_M == (0.15, 0.30, 0.45, 0.60, 0.90, 1.20)
    run = WireRun("flight_controller", "aileron_servo_right", 5.0, None, None, 26, 0.654, SERVO_PLUG, 0.004, 3,
                  "signal", None, "output 1", ())
    runs = with_lead_notes((run, dataclasses.replace(run, to_part="aileron_servo_left"),
                            dataclasses.replace(run, to_part="htail_servo_left", length_m=0.785)),
                           ("aileron_servo_right", "aileron_servo_left", "htail_servo_left"))
    said = "\n".join(electrical_section(runs))
    assert "Buy 2 servo extension leads of 450 mm (aileron_servo_right, aileron_servo_left)" in said
    assert "Buy 1 servo extension lead of 600 mm (htail_servo_left)" in said

    class _NoPrices:
        def exact(self, key):
            return []

    rows = [RunRow(r.from_part, r.to_part, r.voltage_v, r.current_a, r.gauge_awg, r.length_m, r.connector,
                   r.conductors, r.kind) for r in runs]
    lines = {line.label: line for line in wiring_lines(rows, _NoPrices(), routed=True)}
    lead = lines["Servo extension lead 450 mm"]
    assert lead.quantity == 2 and "not priced" in (lead.no_estimate_reason or "")
    assert "Servo extension lead 600 mm" in lines
    assert not any(label.startswith("Wire") for label in lines)  # their wire is the leads', not bought by the metre
    assert not any(label.startswith("Connector servo-plug") for label in lines)


def test_a_run_past_the_longest_lead_sold_takes_leads_joined_end_to_end():
    """review-17d I6: past the longest sold (1200 mm) the shortfall was bought as one of 1200 mm, silently. Now the
    longest ones and then the shortest that reaches, joined end to end, each with its two plugs, each bought."""
    import dataclasses  # noqa: PLC0415

    from src.tools.cost.wiring_pricing import _extension_lines  # noqa: PLC0415
    from src.tools.cost.price_list import default_price_list  # noqa: PLC0415
    from src.tools.electrical.run_set import WireRun  # noqa: PLC0415
    from src.tools.electrical.wiring import extension_lines, sold_extensions_m, with_lead_notes  # noqa: PLC0415

    assert sold_extensions_m(0.20) == () and sold_extensions_m(0.612) == (0.45,)
    assert sold_extensions_m(1.75) == (1.2, 0.3) and sold_extensions_m(2.9) == (1.2, 1.2, 0.3)
    run = WireRun("flight_controller", "vtail_servo", 5.0, None, None, 26, 1.75, "servo plug", 0.004, 3, "signal",
                  None, "output 4", ())
    (told,) = with_lead_notes((run,), ("vtail_servo",))
    assert told.note == ("output 4; the kit's servo (Tower Pro SG92R) has a 250 mm lead: an extension of 1500 mm, "
                         "longer than any sold: bought as leads of 1200 + 300 mm joined end to end")
    assert told.mass_kg == pytest.approx(run.mass_kg + 4 * 0.001)  # two leads, two plugs each
    buy = extension_lines((told,))
    assert [ln.split(";")[0] for ln in buy] == ["Buy 1 servo extension lead of 300 mm (vtail_servo)",
                                                "Buy 1 servo extension lead of 1200 mm (vtail_servo)"]
    from src.tools.electrical.run_set import SERVO_PLUG  # noqa: PLC0415

    rows = [dataclasses.replace(run, to_part="vtail servo", connector=SERVO_PLUG)]
    priced = {ln.label: ln.quantity for ln in _extension_lines(rows, default_price_list(), ())}
    assert priced == {"Servo extension lead 300 mm": 1, "Servo extension lead 1200 mm": 1}


def test_the_horns_level_and_the_ears_height_say_what_they_rest_on():
    """review-17d M8: HORN_TOP_M was labelled in a comment only, and F read as the ears' underside was nowhere said."""
    from src.tools.aero_cad.nose_gear import HORN_TOP_BASIS  # noqa: PLC0415

    assert "stand-in" in HORN_TOP_BASIS and "2 mm" in HORN_TOP_BASIS
    assert "F (16 mm) is read as the ears' underside" in SG92R.basis and "2.5 mm" in SG92R.basis


def test_the_steering_servo_is_plugged_in_at_its_hatch_so_it_comes_out_with_its_own_lead():
    """review-17d I5: the servo's lead ran to the flight controller under LID-1, about 250 mm aft, and changing the
    servo meant drawing its plug forward through the formers, which nothing checked. Now its lead plugs into an
    extension at the hatch, as long as the run (sold 300 mm for 209): bought, its plugs weighed, and said."""
    import dataclasses  # noqa: PLC0415

    from src.tools.cost.price_list import default_price_list  # noqa: PLC0415
    from src.tools.cost.wiring_pricing import _extended  # noqa: PLC0415
    from src.tools.electrical.run_set import SERVO_PLUG, WireRun  # noqa: PLC0415
    from src.tools.electrical.wiring import extension_lines, with_lead_notes  # noqa: PLC0415

    run = WireRun("flight_controller", "nose_servo", 5.0, None, None, 26, 0.209, SERVO_PLUG, 0.004, 3, "signal",
                  None, "output 9", ())
    (told,) = with_lead_notes((run,), ("nose_servo",))
    assert told.note == ("output 9; the steering servo's lead plugs into an extension at its hatch, bought as one of "
                         "300 mm, so that the servo comes out with its own lead")
    assert told.mass_kg == pytest.approx(run.mass_kg + 0.002)
    assert extension_lines((told,))[0].startswith("Buy 1 servo extension lead of 300 mm (nose_servo)")
    assert _extended(dataclasses.replace(run, to_part="nose servo")) == (0.3,)
    assert default_price_list() is not None
