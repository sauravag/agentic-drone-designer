"""Task 17d step 4: a hatch in the belly under the steering servo, by the hatches' own rules (`hatch`, LID-1's
pattern): its lid on the cover held by four nylon bolts into two nut strips on the cover's inner face, one against the
firewall's back face and one ahead of the chin camera. The servo's ears are 32.5 mm long where the belly between the
firewall and the camera leaves an opening of 36.5 mm with its strips only 7.25 mm further forward: unscrewed, the
servo drops below its tray, slides that far forward under the tray's arm, and comes out; that way is checked."""

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad.servo_record import SG92R  # noqa: E402
from tests.pod_fixtures import S  # noqa: E402

FIREWALL_BACK_M: float = 0.069
CAMERA_FRONT_M: float = 0.129  # g1's chin camera, and its half gap: 124 mm


def _belly(g1_kit):
    found = [h for h in g1_kit.hatches if h.side < 0]
    assert len(found) == 1, [h.label for h in g1_kit.hatches]
    return found[0]


def test_the_belly_hatch_under_the_steering_servo(g1_kit):
    """The opening: the ears and 2 mm round them, x 79.0 to 115.5 mm, y 32.1 +/- 8.3 mm; its strips 69 to 79 (on the
    firewall's back face) and 115.5 to 124 (8.5 mm, an M3 hole and 2.5 mm each side, ahead of the camera)."""
    hatch = _belly(g1_kit)
    assert hatch.label == "LID-2" and hatch.over == ("steering servo",)
    assert (hatch.x0_m, hatch.x1_m) == pytest.approx((0.079, 0.1155), abs=1e-6)
    assert hatch.y_m == pytest.approx(0.026 + 0.5 * SG92R.thick_m, abs=1e-9)
    assert hatch.half_width_m == pytest.approx(0.5 * SG92R.ear_width_m + 0.002, abs=1e-9)
    assert [x for strip in hatch.strips_m for x in strip] == pytest.approx(
        [FIREWALL_BACK_M, 0.079, 0.1155, CAMERA_FRONT_M - 0.005], abs=1e-6)
    assert hatch.slide_m == pytest.approx(0.00725, abs=1e-6)
    labels = {p.label for p in g1_kit.parts}
    assert {"LID-2", "HN-2a", "HN-2b"} <= labels


def test_the_servos_way_out_is_clear(g1_kit):
    """Dropped below its tray, slid forward, and down through the opening: the servo with its ears touches nothing."""
    from src.tools.fabrication.steering_room import way_out_faults  # noqa: PLC0415
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    assert way_out_faults(g1_kit, _fitted_layout(sizing, bom), _belly(g1_kit), S) == []


def test_the_sheet_says_the_hatch_and_the_preflight_check_names_both_lids(g1_kit):
    note = next(n for n in g1_kit.notes if n.startswith("Hatch LID-2"))
    assert "in the belly under the steering servo" in note and "slide it 7 mm forward" in note
    assert "The cover round it is not checked" in note
    check = next(n for n in g1_kit.notes if n.startswith("Before every flight check"))
    assert "LID-1 and LID-2" in check


def test_the_belly_hatch_cuts_the_cover_and_the_belly_stringers_and_the_bolts_are_bought(g1_kit):
    from src.tools.fabrication.hatch import lid_hardware  # noqa: PLC0415

    assert any("8 nylon bolts" in words for words in lid_hardware(g1_kit.hatches))
    hatch = _belly(g1_kit)
    low = [s for s in g1_kit.linear if max(s.start_m[2], s.end_m[2]) < 0.0
           and min(s.start_m[0], s.end_m[0]) < hatch.x1_m and max(s.start_m[0], s.end_m[0]) > hatch.x0_m
           and abs(s.start_m[1] - hatch.y_m) < hatch.half_width_m]
    assert not low  # no belly stringer runs across the opening


def test_the_hard_landing_line_names_only_the_lids_over_the_wing_joint(g1_kit):
    """The wing joint's inspection takes off the top's lids; the belly hatch is the steering servo's, nowhere near."""
    line = next(n for n in g1_kit.notes if n.startswith("After a hard landing"))
    assert line.startswith("After a hard landing take off LID-1 and the wings") and "LID-2" not in line


def test_the_pre_flight_line_counts_every_lids_bolts(g1_kit):
    """review-17d M2: with LID-1 and LID-2 there are 8 bolts, 4 on each lid; the line said 4."""
    lids = [h.label for h in g1_kit.hatches]
    assert lids == ["LID-1", "LID-2"]
    assert any(n.startswith("Before every flight check the 8 bolts (4 on each lid) and the tape of LID-1 and LID-2.")
               for n in g1_kit.notes)


def test_every_lids_nuts_and_bolt_ends_are_drawn_under_their_strips(g1_kit):
    """review-17d, the controller's ruling on I2: a reach row against a strip whose nuts are missing is not a check.
    Each lid's four M3 nuts (DIN 934: 5.5 mm across flats, 2.4 mm high) are drawn under its strips at the hatch's own
    bolt places, with the bolt's end standing through, for the top lid and the belly lid by one rule."""
    from src.tools.fabrication.bolt_stock import M3  # noqa: PLC0415
    from src.tools.fabrication.hatch import nut_solids  # noqa: PLC0415
    from src.tools.fabrication.kit import part_solid  # noqa: PLC0415

    nuts = nut_solids(g1_kit.hatches, g1_kit.parts, S)
    assert len(nuts) == 4 * len(g1_kit.hatches) == 8
    labels = {p.label: p for p in g1_kit.parts}
    for name, solid in nuts:
        strip = part_solid(labels[name.split(" under ")[1]], S).bounding_box()
        box = solid.bounding_box()
        assert strip.min.X <= box.center().X <= strip.max.X
        assert box.size.X >= M3.nut_across_flats_m - 1e-6
        assert box.max.Z <= strip.min.Z + 1e-6 or box.min.Z >= strip.max.Z - 1e-6  # on its inner face


def test_the_belly_lid_laps_the_flat_belly_inboard_and_only_its_outboard_edge_is_short(g1_kit):
    """review-17d M3: the lid was cut symmetric about its opening, so its inboard edge too rested on 0.85 mm of cover,
    though the belly is flat there. Inboard it now takes the whole side lap, short of the cover's web round the nose
    leg's hole; only the outboard edge, at the flat's end, is short, and the sheet says which."""
    from src.tools.fabrication.hatch import BOLT_HATCH_SIDE_LAP_M  # noqa: PLC0415
    from src.tools.fabrication.nose_leg_strength import BELLY_HOLE_M  # noqa: PLC0415
    from src.tools.fabrication.tubes import MIN_WEB_M  # noqa: PLC0415

    hatch = _belly(g1_kit)
    lid = next(p for p in g1_kit.parts if p.label == hatch.label).outline.bounding_box()
    inner = hatch.y_m - hatch.half_width_m
    assert lid.min.Y == pytest.approx(max(inner - BOLT_HATCH_SIDE_LAP_M, 0.5 * BELLY_HOLE_M + MIN_WEB_M), abs=1e-6)
    assert lid.max.Y == pytest.approx(hatch.y_m + hatch.lid_half_width_m, abs=1e-6)
    note = next(n for n in g1_kit.notes if n.startswith(f"Hatch {hatch.label} in the belly"))
    assert "Its outboard edge rests on only" in note
    assert "unclip the steering rod at both its ends" not in note and "unclip the rod's clevis from the horn" in note
