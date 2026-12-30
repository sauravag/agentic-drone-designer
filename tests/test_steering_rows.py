"""Task 17d steps 3 and review-17d C1, M1: the steering servo's mount behind the firewall under the servo's LOAD
torque, each row by hand on g1.

The load (C1): the highest sourced stall, 2.5 kg cm at 4.8 V, scaled to the 5 V servo rail the wiring gives it (a DC
motor's stall torque goes with its voltage): 0.24517 x 5 / 4.8 = 0.25538 N m. The rod's force at full turn: 0.25538 /
(0.012 x cos 20) = 22.65 N, across the pod, at the servo's shaft, 16.5 mm below the ears' upper face: a couple of 373.7
N mm about the pod's axis. The shaft stands 69.2 % of the way from the aft ear's hole to the front one ((118.8 - 99) /
28.6, M1): the front screw takes that share; the torque's couple over the holes 28.6 mm apart, 8.93 N, each.
- Pushed outward, the body bears on the stop NV-2 (10.7 mm high, 22.8 long): B = 22.65 x 16.5 / (2/3 x 10.7) = 52.4 N;
  the ears take B - F = 29.7 N inward.
- Pulled inward, the ears alone: the couple pivots them about their plates' far edge, 6.3 mm from the screws.
NV-1 is two sheets now (NV-1b on it, C1), 6 mm: the screws bear and pull out through 6 mm, the pads bend 6 mm thick."""

import math

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402

LOAD_NM = 2.5 * 0.0980665 * 5.0 / 4.8
F_N = LOAD_NM / (0.012 * math.cos(math.radians(20.0)))
M_NMM = F_N * 16.5
SHARE = (118.8 - 99.0) / 28.6  # the front screw's, the shaft nearer it
COUPLE_N = LOAD_NM * 1e3 / 28.6
TRAY_MM = 6.0
SF = 1.5


def _rows(g1_kit) -> dict[tuple[str, str], object]:
    return {(r.name, r.case): r for r in g1_kit.nose.checks}


def _row(g1_kit, start: str, case_word: str):
    found = [r for (name, case), r in _rows(g1_kit).items() if name.startswith(start) and case_word in case]
    assert found, f"no row '{start}' in a case saying '{case_word}'"
    return found[0]


def test_the_stop_bears_the_body_pushed_outward(g1_kit):
    b = F_N * 16.5 / (2.0 / 3.0 * 10.7)
    row = _row(g1_kit, "the stop NV-2", "outward")
    assert row.load_n == pytest.approx(b, rel=1e-3)
    assert row.ratio == pytest.approx(SF * 2.0 * b / (22.8 * 10.7) / 4.1, rel=1e-3)


def test_the_front_ear_screw_on_its_shank_both_ways(g1_kit):
    b = F_N * 16.5 / (2.0 / 3.0 * 10.7)
    out = _row(g1_kit, "the steering servo's front ear screw in NV-1, on its shank", "outward")
    inward = _row(g1_kit, "the steering servo's front ear screw in NV-1, on its shank", "inward")
    assert out.load_n == pytest.approx(SHARE * (b - F_N) + COUPLE_N, rel=1e-3)
    assert out.ratio == pytest.approx(SF * out.load_n / (2.0 * TRAY_MM) / 15.0, rel=1e-3)
    assert inward.load_n == pytest.approx(SHARE * F_N + COUPLE_N, rel=1e-3)


def test_the_front_ear_screw_pulled_out_and_its_pad_bent(g1_kit):
    pull = SHARE * M_NMM / 6.3
    row = _row(g1_kit, "the steering servo's front ear screw pulled out of NV-1", "inward")
    assert row.load_n == pytest.approx(pull, rel=1e-3)
    assert row.ratio == pytest.approx(SF * pull / (math.pi * 2.0 * TRAY_MM) / 7.0, rel=1e-3)
    pad = _row(g1_kit, "NV-1 bent under the servo's front ear", "inward")
    assert pad.ratio == pytest.approx(SF * 6.0 * SHARE * M_NMM / (7.65 * TRAY_MM**2) / 23.44, rel=2e-3)


def test_the_tray_bent_where_it_meets_the_stop_and_the_cheek(g1_kit):
    bent = _row(g1_kit, "NV-1 bent where it meets the stop and the cheek", "inward")
    assert bent.ratio == pytest.approx(SF * 6.0 * M_NMM / (38.5 * TRAY_MM**2) / 23.44, rel=2e-3)


def test_the_legs_block_beside_the_rods_slot(g1_kit):
    """The block's section at the arm's height, less its notch, its arm's slot and the new pocket, carries the bushings'
    push between them to the firewall's screws in shear, against cast nylon's 69 MPa (NYLON_SHEAR_BASIS)."""
    from src.tools.fabrication.steering_rows import NYLON_SHEAR_BASIS, NYLON_SHEAR_PA  # noqa: PLC0415

    row = _row(g1_kit, "the nose leg's block beside the steering rod's slot", "")
    assert 0.0 < row.ratio < 0.8 and NYLON_SHEAR_PA == 69e6 and "D732" in NYLON_SHEAR_BASIS


def test_every_steering_row_is_at_most_point_eight_and_the_linkage_rows_hold(g1_kit):
    reach = [r for r in g1_kit.nose.checks if r.name.startswith("a 3 mm driver's reach")]  # review-17d I2: a clearance
    rows = [r for r in g1_kit.nose.checks if any(w in r.name for w in ("NV-1", "NV-2", "ear screw", "rod's slot",
                                                                        "steering")) and r not in reach]
    assert len(rows) >= 10 and max(r.ratio for r in rows) <= 0.8, max(rows, key=lambda r: r.ratio)
    assert len(reach) == 2 and max(r.ratio for r in reach) <= 1.0  # clear, not by the structural rows' 0.8
    names = {r.name: r for r in g1_kit.nose.checks}
    assert names["the steering servo"].ratio == pytest.approx(0.712, abs=0.002)  # what it can do: the lower stall
    pin = names["the steering pin bent"]
    assert pin.load_n == pytest.approx(LOAD_NM / 0.008, rel=1e-6)  # the load: the higher stall at the rail


def test_the_record_keeps_what_the_servo_can_do_and_the_load_it_puts_on_the_structure():
    from src.tools.aero_cad.servo_record import SG92R  # noqa: PLC0415
    from src.tools.fabrication.steering_rows import load_torque_nm  # noqa: PLC0415

    assert SG92R.torque_nm == pytest.approx(0.157) and SG92R.stall_high_nm == pytest.approx(2.5 * 0.0980665)
    assert SG92R.stall_high_v == 4.8 and load_torque_nm() == pytest.approx(LOAD_NM)


def test_the_steering_rod_does_not_buckle(g1_kit):
    """The rod, 1.5 mm music wire (as bought), pinned at its clevises 32.1 mm apart, under the stall's 13.92 N: Euler's
    pi^2 E I / L^2 with E 203 GPa (`nose_leg_strength.STEEL_E_PA`), I = pi d^4 / 64: about 483 N."""
    d, length = 0.0015, 0.026 + 0.5 * 0.0122
    critical = math.pi**2 * 203e9 * math.pi * d**4 / 64.0 / length**2
    row = _row(g1_kit, "the steering rod buckled", "")
    assert row.ratio == pytest.approx(SF * F_N / critical, rel=1e-6) and row.ratio < 0.1  # at the load torque
    bought = next(b for b in g1_kit.extras if b.label == "nose steering")
    assert "a 1.5 mm music wire rod" in bought.words


def test_the_shopping_line_names_the_torque_range_the_structure_is_checked_for(g1_kit):
    """C1: "1.6 kg cm or more" invited a stronger servo than the structure is checked for."""
    servo = next(b for b in g1_kit.extras if b.label == "nose servo")
    assert "or more" not in servo.words
    assert "1.6 to 2.5 kg cm at 4.8 V" in servo.words and "no stronger: what holds it is checked for 2.6 kg cm" in \
        servo.words


def test_the_ear_screws_are_long_enough_for_the_doubled_tray(g1_kit):
    """C1: NV-1 and NV-1b, 6 mm, under the ears, 2.5: the servo's own screws are not said to reach through both."""
    servo = next(b for b in g1_kit.extras if b.label == "nose servo")
    assert "two 2 mm wood screws at least 8.5 mm long" in servo.words


def test_the_sheet_and_the_list_name_the_pin_as_drawn(g1_kit):
    """C1: the pin is 2.5 mm; the words took it as 2 by hand."""
    steering = next(b for b in g1_kit.extras if b.label == "nose steering")
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "a pin of 2.5 mm music wire" in steering.words and "steering pin, 2.5 mm music wire" in sheet


def test_the_tray_is_held_between_the_stop_and_a_cap_so_its_couple_bears_and_shears(g1_kit):
    """review-17d I4: the tray-to-stop glue was checked in peel against a shear allowable, and no flatwise-tension
    allowable is read. The couple is now carried in bearing: NV-1 lies between the stop below and the cap NV-3 above,
    both 9 mm wide (three sheets on edge from the cheek), so the tray turning presses one edge down on the stop and the
    other up into the cap: two triangles over 9 mm, their resultants 3 mm apart, F = M / 3 mm. The cap and the stop
    hold to the cheek by their glue in shear."""
    from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: PLC0415
    from src.tools.fabrication.kit import part_solid  # noqa: PLC0415
    from src.tools.fabrication.side_plate_tabs import ply_glue_pa  # noqa: PLC0415

    labels = {p.label: p for p in g1_kit.parts}
    assert {"NV-3a", "NV-3b", "NV-3c"} <= set(labels)
    caps = [labels[f"NV-3{c}"] for c in "abc"]
    stop = part_solid(labels["NV-2a"], S).bounding_box()
    doubler = part_solid(labels["NV-1b"], S).bounding_box()
    for cap in (part_solid(c, S).bounding_box() for c in caps):
        assert (cap.min.X, cap.max.X) == pytest.approx((stop.min.X, stop.max.X), abs=1e-6)
        assert cap.min.Z == pytest.approx(doubler.max.Z, abs=1e-6) and cap.size.Z == pytest.approx(0.006, abs=1e-6)
    force = M_NMM / 3.0
    bearing = _row(g1_kit, "NV-1 pressed on the stop NV-2 and into the cap NV-3", "")
    assert bearing.load_n == pytest.approx(force, rel=1e-3)
    assert bearing.ratio == pytest.approx(SF * 2.0 * force / (22.8 * 9.0) / 4.1, rel=1e-3)
    cap_glue = _row(g1_kit, "the glue of the cap NV-3 to the cheek, in shear", "")
    assert cap_glue.ratio == pytest.approx(SF * force / (22.8 * 6.0) / (ply_glue_pa(S) * 1e-6), rel=1e-3)
    stop_glue = _row(g1_kit, "the glue of the stop NV-2 to the cheek, in shear", "")
    assert stop_glue.ratio == pytest.approx(cap_glue.ratio * 6.0 / 10.7, rel=1e-3)
    names = {r.name for r in g1_kit.nose.checks}
    assert not any("glue of NV-1 and NV-2 to the cheek" in n for n in names)
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "the glue of NV-1 on the stop NV-2 across its face (in peel)" in sheet


def test_the_stop_reaches_the_servos_body_packed_where_the_pod_is_wider(g1_kit):
    """review-17d I3: the stop is placed from the cheek inward and the servo from the leg, so a gap opens between them
    as the pod widens (0.3 mm on one kit, 1.4 mm on the packed g1); the outward rows assume the body bears on the
    stop. The gap is packed, told to the builder, and the rows say it."""
    from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: PLC0415
    from src.tools.fabrication.kit import part_solid  # noqa: PLC0415

    inner = part_solid(next(p for p in g1_kit.parts if p.label == "NV-2c"), S).bounding_box().min.Y
    servo = next(b for b in g1_kit.extras if b.label == "nose servo")
    body = servo.center_m[1] + 0.5 * 0.0122
    packing = inner - body
    out = _row(g1_kit, "the stop NV-2 crushed by the servo's body", "outward")
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    if packing > 0.0002:
        assert f"(the body on the stop, packed {packing * 1e3:.1f} mm)" in out.case
        assert (f"glue a packing strip {packing * 1e3:.1f} mm thick (veneer or card) on NV-2c's inner face, so that "
                "the servo's body bears on the stop") in sheet
    else:
        assert out.case.endswith("(the body on the stop)") and "packing strip" not in sheet


def test_the_ear_screws_have_pilot_holes_and_a_driver_reaches_each_through_the_hatch(g1_kit):
    """review-17d I2: the screws were said to be driven "from below", but the front one is above the horn and the aft
    one 3.3 mm behind the hatch's edge, over HN-2b; NV-1 had no holes. Cut, they would leave 1.95 mm to the notch, so
    the sheet says to drill them through the ears' holes with the servo held; the ears are screwed before the horn goes
    on, and the horn comes off first to change the servo; and
    each screw's driver, a 3 mm shank from inside the opening to the screw's head, is a row: its least clearance to
    the servo's body and to the opening's edge."""
    names = {r.name: r for r in g1_kit.nose.checks}
    for end in ("front", "aft"):
        row = names[f"a 3 mm driver's reach to the {end} ear screw through the hatch"]
        assert 0.0 < row.ratio <= 1.0
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert "screw the ears up into NV-1 before the horn goes on" in sheet
    assert "take the horn off first" in sheet
    assert ("drill the two pilot holes up into NV-1 and NV-1b through the ears' holes, the servo held in NV-1's "
            "notch, before the belly's cover goes on") in sheet


def test_the_sheet_says_how_the_aft_ear_screw_is_reached_and_by_how_much(g1_kit):
    """The controller's ruling (a) on the aft ear screw: a scallop in HN-2b cannot keep 2.5 mm from its nuts (they
    cover the strip's width but 0.2 mm). The row stays; the sheet tells the builder its figure and the driver the kit
    assumes (a 3 mm shank, a stand-in)."""
    row = next(r for r in g1_kit.nose.checks if r.name == "a 3 mm driver's reach to the aft ear screw through the hatch")
    sheet = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    assert (f"the aft ear screw is reached through the hatch's aft end with a driver no thicker than 3 mm (what the "
            f"kit assumes), aimed forward: it clears the nut strip by {row.load_n:.1f} mm") in sheet
