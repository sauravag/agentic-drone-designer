"""Stored AVL output for the unit tests (tests/data/avl/<case>/): AVL 3.52 built in the Docker image's avl-build stage,
run 2026-12-28 by `src.tools.avl.run.run_avl` on the saved flight-control fixtures (tests/data/flight_control/<case>/)
at the wing station recovered from VSPAERO's moment reference (the AVL study's method; the records predate the
station) and the CG on the pod axis (z 0; the records predate its height). Files: the three ST files and the head of
AVL's output (banner, mass, the options listing with the trailing-leg forces set on)."""

import json
from pathlib import Path
from typing import Final

from src.schemas.avl import AvlApparentMass, AvlResult
from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.aero_cad import layout as lay
from src.tools.aero_cad.stability import ReferenceGeometry, fuselage_cm_alpha_per_rad
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.avl.model import AvlInputs, AvlMass, is_v_tail
from src.tools.avl.run import (TRACTOR_CONTROLS, V_TAIL_CONTROLS, AvlRunInputs, point_record, trim_requests)
from src.tools.avl.session import parse_apparent
from src.tools.avl.stage import pitch_travel_deg
from src.tools.sizing.aero_model import air_properties
from src.tools.sizing.pod_record import cad_pod

AVL_DATA: Final[Path] = Path(__file__).parent / "data" / "avl"
FLIGHT_DATA: Final[Path] = Path(__file__).parent / "data" / "flight_control"
STATION_SOLVE: Final[tuple[float, float]] = (0.30, 0.40)  # x_ac is linear in the wing station


def load_design(case: str) -> tuple[OperationalRequirements, SizingOutput, SelectedBOM, AeroStabilityOutput,
                                    CADArtifacts]:
    folder = FLIGHT_DATA / case

    def read(name: str, cls: type) -> object:
        return cls.model_validate(json.loads((folder / f"{name}.json").read_text()))  # type: ignore[attr-defined]

    return (read("requirements", OperationalRequirements), read("sizing", SizingOutput),  # type: ignore[return-value]
            read("bom", SelectedBOM), read("aero", AeroStabilityOutput), read("cad", CADArtifacts))


def fixture_layout(case: str) -> lay.AircraftLayout:
    """The saved design's layout at the station VSPAERO's moment reference (the wing's x_ac) gives."""
    _, sizing, bom, aero, cad = load_design(case)

    def at(station: float) -> lay.AircraftLayout:
        return lay.layout_from_sizing(sizing, station, min_pod=cad_pod(cad),
                                      propeller_diameter_m=bom.cruise_propeller.diameter_m)

    a, b = STATION_SOLVE
    first = at(a)
    x_ref = aero.x_np_m + aero.cm_alpha_per_rad / aero.cl_alpha_per_rad * first.wing.mac_m
    return at(a + (x_ref - first.wing.x_ac_m) * (b - a) / (at(b).wing.x_ac_m - first.wing.x_ac_m))


def fixture_run_inputs(case: str) -> AvlRunInputs:
    req, sizing, _, aero, cad = load_design(case)
    layout = fixture_layout(case)
    trim = tail_trim(sizing, layout)
    wing = layout.wing
    rho, _ = air_properties(0.0)
    mass = AvlMass(cad.as_built_mass_kg, cad.x_cg_m, 0.0, cad.ixx_kgm2, cad.iyy_kgm2, cad.izz_kgm2, cad.ixz_kgm2)
    ref = ReferenceGeometry(sizing.wing_area_m2, wing.mac_m, 2 * wing.semi_span_m, wing.x_ac_m)
    model = AvlInputs(layout, sizing.wing_area_m2, aero.cd0, mass, rho, trim.nose_down_deg if trim else 0.0)
    return AvlRunInputs(model,
                        req.cruise_speed_ms, sizing.cl_max, fuselage_cm_alpha_per_rad(layout, ref),
                        pitch_travel_deg(is_v_tail(layout)))


def stored_result(case: str) -> AvlResult:
    """The AvlResult the stored files make, as `run_avl` builds it."""
    inputs = fixture_run_inputs(case)
    v_tail = is_v_tail(inputs.model.layout)
    names = V_TAIL_CONTROLS if v_tail else TRACTOR_CONTROLS
    points = tuple(point_record(r, (AVL_DATA / case / f"st_{r.name}.txt").read_text(), names,
                                inputs.pod_cm_alpha_per_rad) for r in trim_requests(inputs))
    apparent = parse_apparent((AVL_DATA / case / "avl_stdout_head.txt").read_text())
    return AvlResult(version="3.52", chordwise_vortices=12, spanwise_vortices=48, trailing_leg_forces=True,
                     tail="v" if v_tail else "conventional", z_cg_m=0.0,
                     pod_cm_alpha_per_rad=inputs.pod_cm_alpha_per_rad, pitch_travel_deg=inputs.pitch_travel_deg,
                     points=points, apparent_mass=AvlApparentMass(**apparent), seconds=0.0)


def with_avl(case: str) -> tuple[OperationalRequirements, SizingOutput, SelectedBOM, AeroStabilityOutput,
                                 CADArtifacts]:
    """The saved design with its stored AVL record on the CAD record."""
    req, sizing, bom, aero, cad = load_design(case)
    return req, sizing, bom, aero, cad.model_copy(update={"avl": stored_result(case), "z_cg_m": 0.0})
