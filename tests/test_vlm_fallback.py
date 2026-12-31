"""Task 13r: without AVL, the flight model takes Cl_p, Cm_q, Cl_r, Cn_p and Cl_beta from AeroSandbox's vortex lattice
on the balanced layout (as the AVL model is built), each marked `asb_vlm`; the rest stay as they were. With AVL nothing
changes (stored AVL output, tests/avl_fixtures.py)."""

import pytest

from src.tools.aero_cad.asb_vlm import VLM_SOURCE
from src.tools.avl.stage import vlm_rates_record
from src.tools.flight_control.aero_coefficients import (AVL, AVL_TERMS, FORMULA_SOURCES, VLM_TERMS,
                                                        estimate_note)
from src.tools.flight_control.flight_model import build_flight_model
from tests.avl_fixtures import fixture_run_inputs, load_design, with_avl

# The study's spread of the lattice against AVL on these terms (0.1-6 %), with room for the fixtures' older layouts
AGAINST_AVL_REL = 0.10
# Cn_p is small near zero lift (g1_epp_hand cruises at CL 0.27): there it is held to a few thousandths. Measured on
# these fixtures: g1 -2.9 %, g1_epp_hand +15 % (-0.0240 against -0.0209); the formula's -CL/8 is -0.034 there
CN_P_ABS = 0.005


def _without_avl(case: str):  # type: ignore[no-untyped-def]
    req, sizing, bom, aero, cad = load_design(case)
    record = vlm_rates_record(fixture_run_inputs(case))
    # the regenerated fixtures carry their AVL result (Task 17a): taken off, as these tests are about a design without it
    return req, sizing, bom, aero, cad.model_copy(update={"asb_vlm": record, "z_cg_m": 0.0, "avl": None})


def test_the_five_terms_come_from_the_lattice_and_say_so() -> None:
    # Arrange
    req, sizing, bom, aero, cad = _without_avl("g1")
    # Act
    a = build_flight_model(req, sizing, bom, aero, cad).aero
    # Assert
    v = cad.asb_vlm
    assert (a.cl_p, a.cm_q, a.cl_r, a.cn_p, a.cl_beta) == (v.cl_p, v.cm_q, v.cl_r, v.cn_p, v.cl_beta)
    assert {name: a.source_of(name) for name in VLM_TERMS} == {name: VLM_SOURCE for name in VLM_TERMS}
    others = {name: a.source_of(name) for name in AVL_TERMS if name not in VLM_TERMS}
    assert others == {name: FORMULA_SOURCES[name] for name in others}  # fin terms and controls as before
    assert not a.from_avl
    note = estimate_note(a)
    assert note is not None and "AeroSandbox" in note and "Cl_p" in note


@pytest.mark.parametrize("case", ["g1", "g1_epp_hand"])
def test_the_lattice_s_terms_are_close_to_avl_s(case: str) -> None:
    # Arrange
    avl = with_avl(case)[4].avl.point("cruise")
    # Act
    v = vlm_rates_record(fixture_run_inputs(case))
    # Assert
    for name in ("cl_p", "cm_q", "cl_r", "cl_beta"):
        assert getattr(v, name) == pytest.approx(getattr(avl, name), rel=AGAINST_AVL_REL), name
    assert v.cn_p == pytest.approx(avl.cn_p, abs=CN_P_ABS)


def test_with_avl_the_model_is_unchanged_and_names_no_lattice() -> None:
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    # Act
    a = build_flight_model(req, sizing, bom, aero, cad).aero
    # Assert
    assert cad.asb_vlm is None and all(a.source_of(name) == AVL for name in AVL_TERMS)
    assert estimate_note(a) is None


# ------------------------------------------------------------------ review of Task 13r, M1 and M5


def test_the_fallback_runs_the_lattice_at_its_finer_mesh() -> None:
    """M1: the 4 x 4 mesh is not converged for Cn_p (g1_epp_hand -0.0224 at 4 x 4, -0.0206 at 8 x 8 and 12 x 12, AVL
    -0.0193); the once-per-CAD fallback runs 8 x 8, the in-loop balance stays 4 x 4."""
    from src.tools.aero_cad.asb_vlm import FALLBACK_PANELS
    record = vlm_rates_record(fixture_run_inputs("g1_epp_hand"))
    assert (record.chordwise_panels, record.spanwise_panels) == FALLBACK_PANELS == (8, 8)


def test_with_avl_the_flight_model_is_byte_for_byte_the_one_without_a_lattice_record() -> None:
    """M5: with AVL the lattice changes nothing: the whole flight model, not only its source labels."""
    # Arrange
    req, sizing, bom, aero, cad = with_avl("g1")
    with_record = cad.model_copy(update={"asb_vlm": vlm_rates_record(fixture_run_inputs("g1"))})
    # Act
    plain = build_flight_model(req, sizing, bom, aero, cad)
    other = build_flight_model(req, sizing, bom, aero, with_record)
    # Assert
    assert repr(other) == repr(plain)
