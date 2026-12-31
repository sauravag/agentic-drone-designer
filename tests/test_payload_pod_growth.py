"""Task 8: the pod growth an internal payload causes is measured (drag area and skin area against the pod the other
parts and sizing need) and stated in the report, the results row and the warnings (spec decision 4)."""

import math
from pathlib import Path
from types import SimpleNamespace

import pytest

build123d = pytest.importorskip("build123d")

from src.agent import report  # noqa: E402
from src.pipeline import payload_warnings  # noqa: E402
from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad.components import RADIAL_FIT_MARGIN  # noqa: E402
from src.tools.aero_cad.payload_fit import (PodGrowth, payload_pod_growth, pod_growth_row_text,  # noqa: E402
                                            pod_growth_text)
from src.tools.sizing.mass_model import pod_shell_kg  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.payload_mount import mount_of  # noqa: E402
from src.tools.database.matcher import booked_payload_part, select_bom  # noqa: E402
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH  # noqa: E402
from src.tools.sizing.aero_model import (MISC_DRAG_FACTOR, air_properties, fuselage_drag_area_m2,  # noqa: E402
                                         parasite_drag_coefficient, reynolds_number)
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import sized_pod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import G1_CUSTOM_PAYLOAD, G1_EPP_HAND, G3_HYBRID_VTOL  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
CAP_PHRASE = "past the 1.5× kit pod-growth cap"


def _hyperspectral(round_designs: dict) -> tuple[OperationalRequirements, Design]:
    """g1 with a Custom payload stated as a hyperspectral imager: the imager's class box (0.25 x 0.15 x 0.15 m)
    booked at the stated mass and power, inside behind a belly window (the G1 mission's 1.0 kg Custom: the G1
    reference carries the named Raptor since Task 11c, which books no Custom part)."""
    req = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "hyperspectral"})
    sizing, bom = round_designs["g1"]
    needs = component_needs(sizing, req)
    line = payload_spec("Hyperspectral imager")
    booked = booked_payload_part(line, needs)
    assert booked is not None and mount_of(booked) == "internal_window"
    return req, (sizing, bom.model_copy(update={"payload": line, "payload_booked": booked}))


def test_fuselage_drag_area_matches_the_cd0_buildup() -> None:
    length, wing_area = 1.2, 0.5
    pod = PodShape.round_pod(0.14, length)
    rho, mu = air_properties(500.0)
    reynolds = reynolds_number(rho, 18.0, length, mu)
    cd0 = parasite_drag_coefficient(wing_area, 0.0, 0.0, pod, reynolds, (), 0, 0.0)
    assert cd0 * wing_area / MISC_DRAG_FACTOR == pytest.approx(fuselage_drag_area_m2(pod, reynolds),
                                                               rel=1e-12)


def test_external_payload_reports_no_growth(catalog: Path) -> None:
    sizing = size_aircraft(G1_EPP_HAND)
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    assert payload_pod_growth(sizing, bom, G1_EPP_HAND) is None


def test_hyperspectral_g1_growth(round_designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)
    growth = payload_pod_growth(sizing, bom, req)
    assert growth is not None
    assert growth.with_payload_m.width_m == pytest.approx(2 * math.hypot(0.15, 0.15) / 2 / RADIAL_FIT_MARGIN)
    assert growth.diameter_ratio > MAX_POD_GROWTH
    assert growth.drag_area_ratio > 1 and growth.wetted_area_ratio > 1
    assert growth.diameter_ratio == pytest.approx(growth.with_payload_m.width_m / growth.base_m.width_m)
    assert growth.length_ratio == pytest.approx(growth.with_payload_m.length_m / growth.base_m.length_m)


def test_pod_growth_is_reported_past_the_kit_cap(round_designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)  # a constructed case beyond x1.5 (g3 is only x1.37)
    growth = payload_pod_growth(sizing, bom, req)
    assert growth is not None
    text = pod_growth_text(growth, flown_by_closure=False)
    assert CAP_PHRASE in text and "no kit closure" in text and text.startswith("payload pod: ")
    assert "sizing flies and weighs the built pod" in pod_growth_text(growth, flown_by_closure=True)
    (line,) = [w for w in payload_warnings(req, bom, sizing=sizing) if "payload pod" in w]
    assert line.startswith("payload pod: the Custom payload inside")  # one prefix, not "Payload X: payload pod:"


def test_g3_growth_is_reported_but_stays_under_the_cap(round_designs: dict) -> None:
    sizing, bom = round_designs["g3"]
    growth = payload_pod_growth(sizing, bom, G3_HYBRID_VTOL)
    assert growth is not None and 1 < growth.diameter_ratio < MAX_POD_GROWTH
    assert CAP_PHRASE not in pod_growth_text(growth, flown_by_closure=False)
    assert not [w for w in payload_warnings(G3_HYBRID_VTOL, bom, sizing=sizing) if "payload pod" in w]


def test_report_as_built_section_states_the_pod_growth(round_designs: dict, tmp_path: Path) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)
    sizing = sizing.model_copy(update={"structure_source": "model estimate"})
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=req, sizing=sizing, bom=bom, aero=None,
                                 cad=None, fcs=None, converged=True, iterations=1)
    section = "\n".join(report.as_built_section(inputs))
    assert "payload pod: " in section


def test_growth_carries_the_pod_shell_mass_cost(round_designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)
    growth = payload_pod_growth(sizing, bom, req)
    assert growth is not None
    base = pod_shell_kg(sizing.mtow_kg, growth.base_m, kit_built=False)
    grown = pod_shell_kg(sizing.mtow_kg, growth.with_payload_m, kit_built=False)
    assert growth.mass_delta_kg == pytest.approx(grown - base) and growth.mass_delta_kg > 0
    assert f"pod shell mass +{growth.mass_delta_kg * 1000:.0f} g" in pod_growth_text(growth, False)


def test_pod_shell_mass_is_the_models_fuselage_item(round_designs: dict) -> None:
    sizing = round_designs["g1"][0]
    shell = pod_shell_kg(sizing.mtow_kg, sized_pod(sizing), kit_built=False)
    assert shell == pytest.approx(sizing.empty_mass_breakdown["fuselage"], rel=0.05)


def test_flown_pod_quotes_the_built_pod(round_designs: dict) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)
    free = payload_pod_growth(sizing, bom, req)
    built = sizing.model_copy(update={"built_pod_diameter_m": 1.2 * free.base_m.width_m,
                                      "built_pod_length_m": free.with_payload_m.length_m,
                                      "kit_pod_anchor_m": free.base_m.width_m})  # a kit's built pod carries its anchor
    flown = payload_pod_growth(built, bom, req)
    assert flown.with_payload_m == PodShape.round_pod(1.2 * free.base_m.width_m, free.with_payload_m.length_m)
    assert flown.drag_area_ratio < free.drag_area_ratio and flown.diameter_ratio == pytest.approx(1.2)
    assert "is built at" in pod_growth_text(flown, True) and CAP_PHRASE not in pod_growth_text(flown, True)


def _growth(d_ratio: float, l_ratio: float) -> PodGrowth:
    return PodGrowth("Custom payload", PodShape.round_pod(0.1, 1.0),
                     PodShape.round_pod(0.1 * d_ratio, 1.0 * l_ratio), 1.1, 1.1, 0.5, 0.52)


def test_row_text_shows_only_the_dimension_that_grows() -> None:
    assert "×1.00" not in pod_growth_row_text(_growth(1.0, 1.2))
    assert pod_growth_row_text(_growth(1.0, 1.2)).startswith("pod ×1.20 L")
    assert pod_growth_row_text(_growth(1.1, 1.05)).startswith("pod ×1.10 D, ×1.05 L")


def test_length_growth_past_the_cap_is_stated_and_warned(round_designs: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    import src.pipeline as pipeline

    text = pod_growth_text(_growth(1.0, 1.6), False)
    assert "length past the 1.5× kit pod-growth cap" in text
    req, (sizing, bom) = _hyperspectral(round_designs)
    monkeypatch.setattr(pipeline, "payload_pod_growth", lambda *a: _growth(1.0, 1.6))
    assert [w for w in payload_warnings(req, bom, sizing=sizing) if w.startswith("payload pod: ")]


def test_no_bom_means_no_growth_line(round_designs: dict, tmp_path: Path) -> None:
    req, (sizing, _) = _hyperspectral(round_designs)
    sizing = sizing.model_copy(update={"structure_source": "model estimate"})
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=req, sizing=sizing, bom=None, aero=None,
                                 cad=None, fcs=None, converged=True, iterations=1)
    assert "payload pod" not in "\n".join(report.as_built_section(inputs))


def test_closure_flown_report_line_names_the_built_pod(round_designs: dict, tmp_path: Path) -> None:
    req, (sizing, bom) = _hyperspectral(round_designs)
    free = payload_pod_growth(sizing, bom, req)
    # a kit's flown pod always carries its growth-cap anchor (a no-kit design's, Task 12b, has none)
    sizing = sizing.model_copy(update={"structure_source": "kit", "built_pod_diameter_m": 1.2 * free.base_m.width_m,
                                       "built_pod_length_m": free.with_payload_m.length_m,
                                       "kit_pod_anchor_m": free.base_m.width_m})
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=req, sizing=sizing, bom=bom, aero=None,
                                 cad=None, fcs=None, converged=True, iterations=1)
    section = "\n".join(report.as_built_section(inputs))
    assert "is built at" in section and "sizing flies and weighs the built pod" in section


def test_half_built_pod_is_not_flown_in_the_warning_or_the_report(round_designs: dict) -> None:
    """Only a diameter (no length) built: payload_fit treats the pod as not flown, so the warning and the report
    line must say "needs", not "is built at" (one shared predicate)."""
    req, (sizing, bom) = _hyperspectral(round_designs)
    half = sizing.model_copy(update={"built_pod_diameter_m": 0.3, "built_pod_length_m": None})
    warnings = payload_warnings(req, bom, sizing=half)
    assert any("needs" in w and "is built at" not in w for w in warnings if "pod" in w)
    inputs = SimpleNamespace(sizing=half, bom=bom, requirements=req)
    lines = report._pod_growth_lines(inputs)
    assert lines and "is built at" not in lines[0]
