"""Task 8: the pod growth an internal payload causes is measured (drag area and skin area against the pod the other
parts and sizing need) and stated in the report, the results row and the warnings (spec decision 4)."""

import math
from pathlib import Path

import pytest

build123d = pytest.importorskip("build123d")

from src.agent import report  # noqa: E402
from src.pipeline import payload_warnings  # noqa: E402
from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.components import RADIAL_FIT_MARGIN  # noqa: E402
from src.tools.aero_cad.payload_fit import payload_pod_growth, pod_growth_text  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.payload_mount import mount_of  # noqa: E402
from src.tools.database.matcher import booked_payload_part, select_bom  # noqa: E402
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH  # noqa: E402
from src.tools.sizing.aero_model import (MISC_DRAG_FACTOR, air_properties, fuselage_drag_area_m2,  # noqa: E402
                                         parasite_drag_coefficient, reynolds_number)
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.reference_designs import G1_ELECTRIC_FW, G1_EPP_HAND, G3_HYBRID_VTOL  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
CAP_PHRASE = "past the 1.5× kit pod-growth cap"


def _hyperspectral(designs: dict) -> tuple[OperationalRequirements, Design]:
    """g1 with a Custom payload stated as a hyperspectral imager: the imager's class box (0.25 x 0.15 x 0.15 m)
    booked at the stated mass and power, inside behind a belly window."""
    req = G1_ELECTRIC_FW.model_copy(update={"payload_sensor_type": "hyperspectral"})
    sizing, bom = designs["g1"]
    needs = component_needs(sizing, req)
    line = payload_spec("Hyperspectral imager")
    booked = booked_payload_part(line, needs)
    assert booked is not None and mount_of(booked) == "internal_window"
    return req, (sizing, bom.model_copy(update={"payload": line, "payload_booked": booked}))


def test_fuselage_drag_area_matches_the_cd0_buildup() -> None:
    length, diameter, wing_area = 1.2, 0.14, 0.5
    rho, mu = air_properties(500.0)
    reynolds = reynolds_number(rho, 18.0, length, mu)
    cd0 = parasite_drag_coefficient(wing_area, 0.0, 0.0, length, diameter, reynolds, (), 0, 0.0)
    assert cd0 * wing_area / MISC_DRAG_FACTOR == pytest.approx(fuselage_drag_area_m2(length, diameter, reynolds),
                                                               rel=1e-12)


def test_external_payload_reports_no_growth(catalog: Path) -> None:
    sizing = size_aircraft(G1_EPP_HAND)
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    assert payload_pod_growth(sizing, bom, G1_EPP_HAND) is None


def test_hyperspectral_g1_growth(designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(designs)
    growth = payload_pod_growth(sizing, bom, req)
    assert growth is not None
    assert growth.with_payload_m[0] == pytest.approx(2 * math.hypot(0.15, 0.15) / 2 / RADIAL_FIT_MARGIN)
    assert growth.diameter_ratio > MAX_POD_GROWTH
    assert growth.drag_area_ratio > 1 and growth.wetted_area_ratio > 1
    assert growth.diameter_ratio == pytest.approx(growth.with_payload_m[0] / growth.base_m[0])
    assert growth.length_ratio == pytest.approx(growth.with_payload_m[1] / growth.base_m[1])


def test_pod_growth_is_reported_past_the_kit_cap(designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(designs)  # a constructed case beyond x1.5 (g3 is only x1.37)
    growth = payload_pod_growth(sizing, bom, req)
    assert growth is not None
    text = pod_growth_text(growth, flown_by_closure=False)
    assert CAP_PHRASE in text and "no kit closure" in text and text.startswith("payload pod: ")
    assert "sizing flies and weighs the built pod" in pod_growth_text(growth, flown_by_closure=True)
    (line,) = [w for w in payload_warnings(req, bom, sizing=sizing) if "payload pod" in w]
    assert line.startswith("Payload Custom payload: payload pod: ")


def test_g3_growth_is_reported_but_stays_under_the_cap(designs: dict) -> None:
    sizing, bom = designs["g3"]
    growth = payload_pod_growth(sizing, bom, G3_HYBRID_VTOL)
    assert growth is not None and 1 < growth.diameter_ratio < MAX_POD_GROWTH
    assert CAP_PHRASE not in pod_growth_text(growth, flown_by_closure=False)
    assert not [w for w in payload_warnings(G3_HYBRID_VTOL, bom, sizing=sizing) if "payload pod" in w]


def test_report_as_built_section_states_the_pod_growth(designs: dict, tmp_path: Path) -> None:
    req, (sizing, bom) = _hyperspectral(designs)
    sizing = sizing.model_copy(update={"structure_source": "model estimate"})
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=req, sizing=sizing, bom=bom, aero=None,
                                 cad=None, fcs=None, converged=True, iterations=1)
    section = "\n".join(report.as_built_section(inputs))
    assert "payload pod: " in section
