"""Rib outline helpers: sliver cleanup."""

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.nesting import kerf_outline
from src.tools.fabrication.rib_outline import MIN_OUTLINE_EDGE_M, notched_profile, rect_face, without_slivers

SLIVER_M = 1e-5


def _polygon(points: list[tuple[float, float]]) -> bd.Face:
    return bd.Face(bd.Wire.make_polygon([(x, y, 0.0) for x, y in points], close=True))


def test_a_polygon_sliver_edge_is_closed_up():
    # Arrange: a 10 um edge on the right side of a 40 x 10 mm rectangle
    face = _polygon([(0.0, 0.0), (0.04, 0.0), (0.04, 0.005), (0.04, 0.005 + SLIVER_M), (0.04, 0.01), (0.0, 0.01)])
    assert min(e.length for e in face.outer_wire().edges()) < MIN_OUTLINE_EDGE_M
    # Act
    cleaned = without_slivers(face)
    # Assert
    edges = cleaned.outer_wire().edges()
    assert len(edges) == 5 and min(e.length for e in edges) >= MIN_OUTLINE_EDGE_M
    assert cleaned.area == pytest.approx(face.area, rel=1e-3)


def test_a_face_with_an_arc_is_returned_unchanged():
    # Arrange
    face = bd.Face(bd.Wire([bd.Edge.make_circle(0.01)]))
    # Act / Assert
    assert without_slivers(face) is face


def test_a_face_with_an_inner_wire_is_returned_unchanged():
    # Arrange: a rectangle with a rectangular hole (an inner wire)
    outer = rect_face(0.0, 0.0, 0.04, 0.01)
    face = outer.cut(rect_face(0.01, 0.002, 0.02, 0.008)).faces()[0]
    # Act / Assert
    assert face.inner_wires() and without_slivers(face) is face


# K-32 (kit-fix Task 6): the matched g1_hand's WR-03 at the 3 mm D-box sheet. Its inset nose meets the LE-stock notch
# a hair from the notch corner, leaving a 0.038 mm outline edge that the 75 um kerf offset cannot follow.
G1_HAND_WR03_CHORD_M = 0.4115895019335658
G1_HAND_WR03_WEB_X_M = 0.09029737548339145
G1_HAND_DBOX_SHEET_M = 0.003


def test_the_le_notch_leaves_no_sliver_on_an_inset_rib():
    # Arrange / Act
    face = notched_profile(load_airfoil("mh32"), G1_HAND_WR03_CHORD_M, DEFAULT_FABRICATION,
                           inset_m=G1_HAND_DBOX_SHEET_M, inset_end_x_m=G1_HAND_WR03_WEB_X_M)
    # Assert: no edge below the sliver threshold, and the kerf offset succeeds
    assert min(e.length for e in face.outer_wire().edges()) >= MIN_OUTLINE_EDGE_M
    kerf_outline(face, DEFAULT_FABRICATION.kerf_m)


# K-34 (kit-fix Task 12): a plain (no D-box) mh32 rib whose LE-stock notch leaves a 2.5 um outline edge.
PLAIN_SLIVER_CHORD_M = 0.31197994987468675


def test_the_le_notch_leaves_no_sliver_on_a_plain_rib():
    # Arrange / Act
    face = notched_profile(load_airfoil("mh32"), PLAIN_SLIVER_CHORD_M, DEFAULT_FABRICATION)
    # Assert: the plain outline is cleaned after the cuts too, and the kerf offset succeeds
    assert min(e.length for e in face.outer_wire().edges()) >= MIN_OUTLINE_EDGE_M
    kerf_outline(face, DEFAULT_FABRICATION.kerf_m)


# Task 11c: the G1 reference on the NextVision Raptor, in a Docker CAD re-run's kit pod search: its sd7037 root doubler
# at the 1.5 mm D-box sheet. The cut that makes the D-box nose meets an airfoil vertex 0.137 mm away, and the kernel's
# inward 2D offset of a nose with that edge fails ("2D offset failed with distance -0.0015"): an uncaught crash.
RAPTOR_G1_ROOT_CHORD_M = 0.19048282881102985
RAPTOR_G1_DBOX_SHEET_M = 0.0015
RAPTOR_G1_WEB_X_M = 0.039020707202757465


def test_the_dbox_nose_is_offset_without_its_cut_sliver():
    # Arrange / Act (was: RuntimeError from the offset)
    face = notched_profile(load_airfoil("sd7037"), RAPTOR_G1_ROOT_CHORD_M, DEFAULT_FABRICATION,
                           inset_m=RAPTOR_G1_DBOX_SHEET_M, inset_end_x_m=RAPTOR_G1_WEB_X_M)
    # Assert: an outline with no sliver edge, which the kerf offset can follow
    assert min(e.length for e in face.outer_wire().edges()) >= MIN_OUTLINE_EDGE_M
    kerf_outline(face, DEFAULT_FABRICATION.kerf_m)
