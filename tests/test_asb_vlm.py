"""Task 13r: AeroSandbox's vortex lattice on the app's lifting surfaces (`aero_cad.asb_vlm`), checked against answers
worked by hand."""

import dataclasses

import pytest

from src.tools.aero_cad.asb_vlm import VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS, VlmModel, vlm_at_cl
from src.tools.aero_cad.layout import PlacedTailSurface, SurfacePlanform

WING = SurfacePlanform(x_le_root_m=0.30, z_root_m=0.0, semi_span_m=0.9, root_chord_m=0.20, tip_chord_m=0.10,
                       dihedral_deg=0.0, is_symmetric=True)
FAR_ABOVE_M = 50.0  # 28 spans: the two surfaces' induced flow on each other is negligible
NP_TOL_MAC = 0.01  # the lattice's own spread at 4 x 4 is under 0.005 MAC (the study's convergence)
CL_REL_TOL = 0.005  # one linear step to the CL: the lattice's lift is linear in alpha to about 0.1 %


def _model(tails: tuple[PlacedTailSurface, ...] = ()) -> VlmModel:
    return VlmModel(wing=WING, tails=tails, wing_airfoil="naca0010", sref_m2=WING.area_m2, cref_m=WING.mac_m,
                    bref_m=2.0 * WING.semi_span_m, x_ref_m=WING.x_ac_m)


def test_the_mesh_is_the_converged_four_by_four():
    assert (VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS) == (4, 4)


def test_a_wing_alone_has_its_neutral_point_at_its_aerodynamic_centre():
    # Arrange: a straight tapered wing, symmetric section (no camber moment)
    # Act
    point = vlm_at_cl(_model(), speed_ms=18.0, altitude_m=0.0, cl=0.3)
    # Assert: the quarter chord of the mean aerodynamic chord
    assert point.cl == pytest.approx(0.3, rel=CL_REL_TOL)
    assert (point.x_np_m - WING.x_ac_m) / WING.mac_m == pytest.approx(0.0, abs=2 * NP_TOL_MAC)


def test_two_equal_surfaces_far_apart_put_the_neutral_point_half_way():
    # Arrange: the same planform 1.0 m behind and far above: equal lift slopes, no mutual downwash, so by hand the
    # neutral point is the mean of the two aerodynamic centres. At zero lift (symmetric sections), so the height
    # between them adds no moment of its own (z x L sin(alpha) has a zero slope there)
    behind = dataclasses.replace(WING, x_le_root_m=WING.x_le_root_m + 1.0, z_root_m=FAR_ABOVE_M)
    tail = PlacedTailSurface(name="htail", control="elevator", planform=behind)
    # Act
    point = vlm_at_cl(_model((tail,)), speed_ms=18.0, altitude_m=0.0, cl=0.0)
    # Assert
    by_hand = 0.5 * (WING.x_ac_m + behind.x_ac_m)
    assert (point.x_np_m - by_hand) / WING.mac_m == pytest.approx(0.0, abs=NP_TOL_MAC)


def test_the_lattice_is_memoised_on_its_exact_inputs():
    first = vlm_at_cl(_model(), speed_ms=18.0, altitude_m=0.0, cl=0.3)
    assert vlm_at_cl(_model(), speed_ms=18.0, altitude_m=0.0, cl=0.3) is first
    assert vlm_at_cl(_model(), speed_ms=18.0, altitude_m=0.0, cl=0.31) is not first
