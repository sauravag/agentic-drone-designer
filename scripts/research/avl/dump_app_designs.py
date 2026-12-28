"""Dump what the app knows about a design's stability and control to JSON, for the AVL cross-check (read-only use of
the app; run with the project's venv from the repository root):

    PROP_TABLE_CACHE_DIR=<repo>/.cache/prop_tables PYTHONPATH=. <repo>/.venv/bin/python \
        scripts/research/avl/dump_app_designs.py <out_dir> g1 g1_epp_hand

Source of each design: the saved flight-control fixture `tests/data/flight_control/<case>/` (requirements, sizing,
BOM, the stored VSPAERO stability record and the as-built CAD mass record), which is what the JSBSim and ArduPilot
tests fly. The app's current code is then run on it: the layout, the tail-incidence trim, the flight model (the JSBSim
derivatives) and the ArduPilot rate gains. The case is also re-sized at this commit and the headline figures compared,
so the reader knows how current the fixture is.
"""

import json
import math
import sys
import time
from pathlib import Path
from typing import Any

from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.aero_cad import layout as lay
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.stability import ReferenceGeometry, fuselage_cm_alpha_per_rad, fuselage_cn_beta_per_rad
from src.tools.aero_cad.tail_trim import tail_trim, wing_stall_deg
from src.tools.flight_control import param_generator as pg
from src.tools.flight_control.flight_model import FlightModel, build_flight_model
from src.tools.sizing.aero_model import (air_properties, airfoil_cm0, airfoil_zero_lift_deg, helmbold_lift_slope,
                                         reynolds_number)
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME, static_margin_band
from src.tools.sizing.pod_record import cad_pod

REPO: Path = Path(__file__).resolve().parents[3]
FIXTURES: Path = REPO / "tests" / "data" / "flight_control"
STATION_SOLVE_POINTS: tuple[float, float] = (0.30, 0.40)  # x_ac is linear in the wing station


def _load(case: str) -> tuple[OperationalRequirements, SizingOutput, SelectedBOM, AeroStabilityOutput, CADArtifacts]:
    folder: Path = FIXTURES / case

    def read(name: str, cls: Any) -> Any:
        return cls.model_validate(json.loads((folder / f"{name}.json").read_text()))

    return (read("requirements", OperationalRequirements), read("sizing", SizingOutput), read("bom", SelectedBOM),
            read("aero", AeroStabilityOutput), read("cad", CADArtifacts))


def _layout(sizing: SizingOutput, cad: CADArtifacts, bom: SelectedBOM, station: float) -> lay.AircraftLayout:
    return lay.layout_from_sizing(sizing, station, min_pod=cad_pod(cad),
                                  propeller_diameter_m=bom.cruise_propeller.diameter_m)


def _recover_station(sizing: SizingOutput, cad: CADArtifacts, bom: SelectedBOM,
                     aero: AeroStabilityOutput) -> tuple[float, float]:
    """The wing station the CAD packer chose is not in the record. VSPAERO's moment reference was the wing's x_ac
    (`openvsp_builder.flight_condition`), and x_np = x_ref - Cm_alpha / CL_alpha * c_ref (`stability.derive_stability`),
    so x_ref follows from the record, and the station from x_ac being linear in it. Returns (station, x_ref)."""
    a, b = STATION_SOLVE_POINTS
    xa, xb = (_layout(sizing, cad, bom, s).wing.x_ac_m for s in (a, b))
    mac: float = _layout(sizing, cad, bom, a).wing.mac_m
    x_ref: float = aero.x_np_m + aero.cm_alpha_per_rad / aero.cl_alpha_per_rad * mac
    return a + (x_ref - xa) * (b - a) / (xb - xa), x_ref


def _planform(p: lay.SurfacePlanform) -> dict[str, float | bool]:
    return {"x_le_root_m": p.x_le_root_m, "z_root_m": p.z_root_m, "semi_span_m": p.semi_span_m,
            "root_chord_m": p.root_chord_m, "tip_chord_m": p.tip_chord_m, "dihedral_deg": p.dihedral_deg,
            "sweep_deg": p.sweep_deg, "is_symmetric": p.is_symmetric, "area_m2": p.area_m2, "mac_m": p.mac_m,
            "x_ac_m": p.x_ac_m}


def _write_dat(shape: AirfoilShape, path: Path) -> str:
    lines: list[str] = [shape.name] + [f"{x:.6f} {z:.6f}" for x, z in shape.coordinates]
    path.write_text("\n".join(lines) + "\n")
    return path.name


def _model_record(model: FlightModel) -> dict[str, Any]:
    a = model.aero
    return {"aero": {k: getattr(a, k) for k in a.__dataclass_fields__},
            "channels": [{"surface": c.surface, "max_deflection_deg": math.degrees(c.max_deflection_rad),
                          "cl": c.derivatives.cl, "cl_roll": c.derivatives.cl_roll, "cm": c.derivatives.cm,
                          "cn": c.derivatives.cn} for c in model.channels],
            "rho_kgm3": model.rho_kgm3, "v_cruise_ms": model.v_cruise_ms, "v_stall_ms": model.v_stall_ms,
            "wing_area_m2": model.wing_area_m2, "wingspan_m": model.wingspan_m, "mean_chord_m": model.mean_chord_m,
            "tail_arm_m": model.tail_arm_m, "mass_kg": model.mass_kg}


def _resize(case: str, sizing: SizingOutput) -> dict[str, Any]:
    """Size the case at this commit (as the fixture generator does) and compare headline figures with the fixture."""
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES, DESIGN_KNOBS
    start: float = time.perf_counter()
    try:
        now: SizingOutput = size_aircraft(CASES[case], DESIGN_KNOBS.get(case))
    except Exception as exc:  # report, do not hide: the study then rests on the fixture alone
        return {"error": f"{type(exc).__name__}: {exc}"}
    keys = ("mtow_kg", "wing_area_m2", "wingspan_m", "tail_arm_m", "horizontal_tail_area_m2", "vertical_tail_area_m2",
            "v_stall_ms", "cl_max", "airfoil")
    return {"seconds": time.perf_counter() - start,
            "fixture": {k: getattr(sizing, k) for k in keys}, "this_commit": {k: getattr(now, k) for k in keys}}


def dump(case: str, out_dir: Path) -> Path:
    req, sizing, bom, aero, cad = _load(case)
    station, x_ref = _recover_station(sizing, cad, bom, aero)
    layout = _layout(sizing, cad, bom, station)
    wing = layout.wing
    ref = ReferenceGeometry(sizing.wing_area_m2, wing.mac_m, 2 * wing.semi_span_m, wing.x_ac_m)
    model: FlightModel = build_flight_model(req, sizing, bom, aero, cad)
    trim = tail_trim(sizing, layout)
    rho, mu = air_properties(0.0)
    re_cruise: float = reynolds_number(rho, req.cruise_speed_ms, wing.mac_m, mu)
    re_stall: float = reynolds_number(rho, sizing.v_stall_ms, wing.mac_m, mu)
    wing_foil, tail_foil = load_airfoil(sizing.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    record: dict[str, Any] = {
        "case": case, "layout_name": sizing.airframe_layout, "launch": sizing.launch_method,
        "source": f"tests/data/flight_control/{case} (fixture) + app code at this commit",
        "wing_station": station, "vspaero_x_ref_m": x_ref, "x_ac_wing_m": wing.x_ac_m,
        "wing": _planform(wing), "wing_airfoil": sizing.airfoil, "wing_airfoil_tc": wing_foil.thickness_ratio,
        "wing_airfoil_dat": _write_dat(wing_foil, out_dir / f"{sizing.airfoil}.dat"),
        "root_thickness_scale": layout.root_thickness_scale,
        "tails": [{"name": t.name, "control": t.control, "is_vertical": t.is_vertical,
                   "true_dihedral_deg": t.dihedral_deg, **_planform(t.planform)} for t in layout.tail_surfaces],
        "tail_airfoil": TAIL_AIRFOIL_NAME, "tail_airfoil_tc": tail_foil.thickness_ratio,
        "tail_airfoil_dat": _write_dat(tail_foil, out_dir / f"{TAIL_AIRFOIL_NAME}.dat"),
        "controls": {"aileron_eta": lay.AILERON_ETA, "aileron_chord_fraction": lay.AILERON_CHORD_FRACTION,
                     "tail_eta": lay.TAIL_CONTROL_ETA, "tail_chord_fraction": lay.TAIL_CONTROL_CHORD_FRACTION},
        "pod": {"length_m": layout.pod.length_m, "width_m": layout.pod.width_m, "height_m": layout.pod.height_m,
                "is_round": layout.pod.is_round},
        "booms": [{"x_start_m": b.x_start_m, "length_m": b.length_m, "diameter_m": b.diameter_m, "z_m": b.z_m}
                  for b in layout.tail_booms],
        "propeller": {"x_m": layout.propeller.x_m, "z_m": layout.propeller.z_m, "is_pusher": layout.propeller.is_pusher,
                      "diameter_m": bom.cruise_propeller.diameter_m},
        "mass": {"mass_kg": cad.as_built_mass_kg, "x_cg_m": cad.x_cg_m, "ixx": cad.ixx_kgm2, "iyy": cad.iyy_kgm2,
                 "izz": cad.izz_kgm2, "ixz": cad.ixz_kgm2, "mtow_sized_kg": sizing.mtow_kg},
        "speeds": {"v_cruise_ms": req.cruise_speed_ms, "v_stall_ms": sizing.v_stall_ms, "v_loiter_ms": sizing.v_loiter_ms,
                   "cl_max": sizing.cl_max, "rho": rho, "re_cruise": re_cruise, "re_stall": re_stall},
        "app_static": {"static_margin": cad.static_margin, "band": vars(static_margin_band(sizing.airframe_layout)),
                       "x_np_m": aero.x_np_m, "fuselage_cm_alpha_per_rad": fuselage_cm_alpha_per_rad(layout, ref),
                       "fuselage_cn_beta_per_rad": fuselage_cn_beta_per_rad(layout, ref),
                       "helmbold_wing": helmbold_lift_slope(sizing.aspect_ratio),
                       "airfoil_cm0_cruise": airfoil_cm0(sizing.airfoil, re_cruise),
                       "airfoil_zero_lift_deg_cruise": airfoil_zero_lift_deg(sizing.airfoil, re_cruise),
                       "wing_stall_deg": wing_stall_deg(sizing)},
        "tail_trim": None if trim is None else {"wing_deg": trim.wing_deg, "nose_down_deg": trim.nose_down_deg,
                                                "tail_share": trim.tail_share,
                                                "panel_deg": [trim.panel_deg(t.dihedral_deg)
                                                              for t in layout.tail_surfaces if t.planform.is_symmetric]},
        "vspaero": aero.model_dump(mode="json"),
        "flight_model": _model_record(model),
        "ardupilot": {**pg.fixed_wing_gains(model), **pg.ruddervator_params(model)},
        "resize": _resize(case, sizing),
    }
    path: Path = out_dir / f"{case}_app.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    print(f"[Tool] dump: wrote {path} (wing station {station:.4f})")
    return path


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        raise SystemExit("usage: dump_app_designs.py <out_dir> <case> [case ...]")
    out_dir = Path(argv[0])
    out_dir.mkdir(parents=True, exist_ok=True)
    for case in argv[1:]:
        dump(case, out_dir)


if __name__ == "__main__":
    main(sys.argv[1:])
