"""Task 17d step 3: the steering servo's mount behind the firewall under its real loads, each row by hand on g1.

The stall at full turn: the horn and the arm both 12 mm and parallel, the rod across the pod, so its force is the
servo's torque over the horn's lever, 12 mm x cos 20: 0.157 / 0.011276 = 13.92 N, across the pod. It acts at the horn,
5.8 + 26.7 - 16 = 16.5 mm below the ears' upper face (the horn's arm 5.8 mm below the case's face, the case 26.7 high,
the ears 16 above its foot): a couple of 229.7 N mm about the pod's axis.
- Pushed outward, the body bears on the stop NV-2 (10.7 mm high, 22.8 long), the bearing rising from the ears to the
  stop's foot: B = 13.92 x 16.5 / (2/3 x 10.7) = 32.2 N, its peak 2B / (22.8 x 10.7 mm^2) = 0.264 MPa; the ears take
  B - F = 18.3 N inward, 9.14 N a screw, and the torque's couple over the holes 28.6 mm apart, 5.49 N.
- Pulled inward, nothing but the ears hold it: each screw 6.96 + 5.49 = 12.45 N on its shank; the couple pivots the
  ears about their plates' far edge, 6.3 mm from the screws: 229.7 / 6.3 / 2 = 18.2 N pulling each screw out of NV-1.
  NV-1's pad under each ear (7.65 mm along the pod, 3 mm thick) bends under half the couple; NV-1 and the stop glued
  to the cheek take all of it, across the stop's glued top face (22.8 x 9 mm)."""

import math

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402

F_N = 0.157 / (0.012 * math.cos(math.radians(20.0)))
M_NMM = F_N * 16.5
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


def test_the_ears_screws_on_their_shanks_both_ways(g1_kit):
    b = F_N * 16.5 / (2.0 / 3.0 * 10.7)
    couple = 157.0 / 28.6
    out = _row(g1_kit, "the steering servo's ear screws in NV-1, on their shanks", "outward")
    inward = _row(g1_kit, "the steering servo's ear screws in NV-1, on their shanks", "inward")
    assert out.load_n == pytest.approx(0.5 * (b - F_N) + couple, rel=1e-3)
    assert out.ratio == pytest.approx(SF * out.load_n / (2.0 * 3.0) / 15.0, rel=1e-3)
    assert inward.load_n == pytest.approx(0.5 * F_N + couple, rel=1e-3)


def test_the_ears_screws_pulled_out_and_the_pads_bent(g1_kit):
    pull = M_NMM / 6.3 / 2.0
    row = _row(g1_kit, "the steering servo's ear screws pulled out of NV-1", "inward")
    assert row.load_n == pytest.approx(pull, rel=1e-3)
    assert row.ratio == pytest.approx(SF * pull / (math.pi * 2.0 * 3.0) / 7.0, rel=1e-3)
    pad = _row(g1_kit, "NV-1 bent under the servo's ear", "inward")
    assert pad.ratio == pytest.approx(SF * 6.0 * 0.5 * M_NMM / (7.65 * 9.0) / 23.44, rel=2e-3)


def test_the_tray_and_the_stop_glued_to_the_cheek(g1_kit):
    glue = _row(g1_kit, "the glue of NV-1 and NV-2 to the cheek", "inward")
    stress = 6.0 * M_NMM / (22.8 * 81.0) + F_N / (38.5 * 3.0)
    assert glue.ratio == pytest.approx(SF * stress / 3.72, rel=2e-3)
    bent = _row(g1_kit, "NV-1 bent where it meets the stop and the cheek", "inward")
    assert bent.ratio == pytest.approx(SF * 6.0 * M_NMM / (38.5 * 9.0) / 23.44, rel=2e-3)


def test_the_legs_block_beside_the_rods_slot(g1_kit):
    """The block's section at the arm's height, less its notch, its arm's slot and the new pocket, carries the bushings'
    push between them to the firewall's screws in shear, against cast nylon's 69 MPa (NYLON_SHEAR_BASIS)."""
    from src.tools.fabrication.steering_rows import NYLON_SHEAR_BASIS, NYLON_SHEAR_PA  # noqa: PLC0415

    row = _row(g1_kit, "the nose leg's block beside the steering rod's slot", "")
    assert 0.0 < row.ratio < 0.8 and NYLON_SHEAR_PA == 69e6 and "D732" in NYLON_SHEAR_BASIS


def test_every_steering_row_is_at_most_point_eight_and_the_linkage_rows_hold(g1_kit):
    rows = [r for r in g1_kit.nose.checks if any(w in r.name for w in ("NV-1", "NV-2", "ear screws", "rod's slot"))]
    assert len(rows) >= 8 and max(r.ratio for r in rows) <= 0.8
    names = {r.name: r.ratio for r in g1_kit.nose.checks}
    assert names["the steering servo"] == pytest.approx(0.707, abs=0.002)
    assert names["the steering pin bent"] == pytest.approx(0.807, abs=0.002)
    assert S.safety_factor == SF


def test_the_steering_rod_does_not_buckle(g1_kit):
    """The rod, 1.5 mm music wire (as bought), pinned at its clevises 32.1 mm apart, under the stall's 13.92 N: Euler's
    pi^2 E I / L^2 with E 203 GPa (`nose_leg_strength.STEEL_E_PA`), I = pi d^4 / 64: about 483 N."""
    d, length = 0.0015, 0.026 + 0.5 * 0.0122
    critical = math.pi**2 * 203e9 * math.pi * d**4 / 64.0 / length**2
    row = _row(g1_kit, "the steering rod buckled", "")
    assert row.ratio == pytest.approx(SF * F_N / critical, rel=1e-6) and row.ratio < 0.1
    bought = next(b for b in g1_kit.extras if b.label == "nose steering")
    assert "a 1.5 mm music wire rod" in bought.words
