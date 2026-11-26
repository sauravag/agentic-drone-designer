"""Belly landing (spec 6.5/6.6): at the 5° nose-up attitude the belly pad touches first; the gimbal turret, the
propeller (folded for an EPP tractor or a hand-launched pusher: clear; otherwise its tip) and the tail clear, or the
part that strikes is named. Plain side-view geometry (x aft, z up)."""

import math
from dataclasses import replace

import pytest

from src.tools.aero_cad.belly_landing import (BELLY_ATTITUDE_DEG, BellyGeometry, belly_landing_clearance,
                                              pad_contact_length_m, pad_patch_area_m2)
from src.tools.aero_cad.clearance import BELLY_LANDING_PITCH_DEG, always_folds_propeller
from src.tools.aero_cad.layout import PropellerStation

POD_BOTTOM_M = -0.08
TURRET_X_M = (0.03, 0.14)
PAD_X_M = (0.14, 0.60)
TAIL_POINTS = ((0.72, 0.0), (0.94, 0.0))
BOOM_POINTS = ((0.70, -0.02), (1.05, -0.02))
POD_AFT = ((0.63, POD_BOTTOM_M), (0.74, POD_BOTTOM_M / 2.0), (0.78, 0.0))
PUSHER_TIP = (1.09, -0.127)


def _geometry(pad_thickness_m: float, turret_bottom_m: float = POD_BOTTOM_M,
              prop_folds: bool = True) -> BellyGeometry:
    pad_z = POD_BOTTOM_M - pad_thickness_m
    return BellyGeometry(pad=((PAD_X_M[0], pad_z), (PAD_X_M[1], pad_z)),
                         turret=tuple((x, turret_bottom_m) for x in TURRET_X_M), tail=TAIL_POINTS,
                         tail_booms=BOOM_POINTS, pod=POD_AFT, prop_tip=PUSHER_TIP, prop_folds=prop_folds)


def test_attitude_is_phase_twos_belly_landing_pitch() -> None:
    assert BELLY_ATTITUDE_DEG == BELLY_LANDING_PITCH_DEG == 5.0


def test_pad_touches_first_on_a_well_padded_belly() -> None:
    contact = belly_landing_clearance(_geometry(0.015))
    assert contact.pad_touches_first and contact.strike_message is None
    assert all(gap >= 0.0 for _, gap in contact.clearances)


def test_turret_strike_is_named() -> None:
    hanging = -0.13  # a gimbal ball hanging below the pod
    assert belly_landing_clearance(_geometry(0.030, hanging)).pad_touches_first
    contact = belly_landing_clearance(_geometry(0.005, hanging))  # pad too thin
    assert contact.struck == "gimbal turret"
    assert contact.strike_message.startswith("gimbal turret strikes before the belly pad")


def test_pusher_prop_tip_strike_is_named() -> None:
    contact = belly_landing_clearance(_geometry(0.015, prop_folds=False))
    assert contact.struck == "propeller tip"
    assert "propeller tip strikes before the belly pad" in contact.strike_message
    pitch = math.radians(BELLY_ATTITUDE_DEG)
    expected = (PUSHER_TIP[1] * math.cos(pitch) - PUSHER_TIP[0] * math.sin(pitch)) - contact.pad_lowest_m
    assert dict(contact.clearances)["propeller tip"] == pytest.approx(expected)


def test_folded_tractor_prop_counts_as_clear() -> None:
    tractor = PropellerStation(x_m=0.0, y_m=0.0, z_m=0.0, is_pusher=False, diameter_m=0.254)
    assert always_folds_propeller(tractor, "hand", epp_wing=True)  # spec 6.1: an EPP tractor always folds
    assert not always_folds_propeller(tractor, "hand", epp_wing=False)
    assert always_folds_propeller(PropellerStation(1.0, 0.0, 0.0, True, 0.254), "hand", epp_wing=False)
    low_tip = replace(_geometry(0.015), prop_tip=(0.0, -0.5), prop_folds=True)
    contact = belly_landing_clearance(low_tip)
    assert contact.pad_touches_first and "propeller tip" not in dict(contact.clearances)
    assert belly_landing_clearance(replace(low_tip, prop_folds=False)).struck == "propeller tip"


def test_tail_and_boom_strikes_are_named() -> None:
    assert belly_landing_clearance(replace(_geometry(0.015), tail=((0.94, -0.10),))).struck == "tail"
    assert belly_landing_clearance(replace(_geometry(0.015), tail_booms=((1.05, -0.08),))).struck == "tail boom"


def test_contact_length_within_the_stroke_on_a_flat_pad() -> None:
    pad = ((0.14, -0.095), (0.52, -0.095))
    stroke = 0.0075
    expected = stroke / math.sin(math.radians(BELLY_ATTITUDE_DEG))  # aft end first; pad length along body x
    assert pad_contact_length_m(pad, stroke) == pytest.approx(expected)
    assert pad_contact_length_m(pad, 1.0) == pytest.approx(0.38)  # capped by the pad's own length


def test_clearances_are_taken_with_the_pad_crushed() -> None:
    """A part that only just clears the uncrushed pad strikes once the pad crushes by its stroke."""
    geometry = replace(_geometry(0.015), pod=((0.65, POD_BOTTOM_M),))
    uncrushed = belly_landing_clearance(geometry)
    gap = dict(uncrushed.clearances)["pod skin aft of the belly pad"]
    assert uncrushed.pad_touches_first and gap > 0.0
    crushed = belly_landing_clearance(geometry, crush_m=gap + 1e-3)
    assert crushed.struck == "pod skin aft of the belly pad"
    assert dict(crushed.clearances)["pod skin aft of the belly pad"] == pytest.approx(-1e-3)


def test_round_pad_patch_is_a_chord_of_its_section() -> None:
    """On a level pad (attitude 0) every station crushes by the same depth: the patch is the chord width x length."""
    pad, radius, crush = ((0.0, -0.1), (0.4, -0.1)), 0.1, 0.004
    chord = 2.0 * math.sqrt(radius**2 - (radius - crush) ** 2)
    assert pad_patch_area_m2(pad, 1.0, crush, attitude_deg=0.0) == pytest.approx(chord * 0.4, rel=1e-6)
    assert pad_patch_area_m2(pad, 0.02, crush, attitude_deg=0.0) == pytest.approx(0.02 * 0.4)  # width cap
