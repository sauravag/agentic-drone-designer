"""Run the app on the reference designs, read-only, and dump every aerodynamic figure it computes (research only).

    # local: plain sizing and the as-built closure, counted and timed (no OpenVSP, no AVL)
    ISR_FORGE_WORKERS=1 PROP_TABLE_CACHE_DIR=<repo>/.cache/prop_tables PYTHONPATH=. <repo>/.venv/bin/python \
        scripts/research/aerosandbox/app_probe.py local <out_dir> g1 g1_epp_hand g2
    # Docker image: the pipeline through the aero / CAD stage (OpenVSP, VSPAERO, AVL), SITL off
    docker run --rm -v <worktree>:/work:ro -v <out_dir>:/out -w /work -e PYTHONPATH=/work -e ISR_FORGE_WORKERS=1 \
        isr-forge:latest python scripts/research/aerosandbox/app_probe.py pipeline /out g1 g1_epp_hand g2

Every design is the reference mission at default knobs (`tests.reference_designs.CASES`). Recording wrappers
(`drag_terms`) count sizing's aerodynamic evaluations and keep the inputs of the one that gave the record's CD0; in the
Docker run two more keep the balanced layout and mass the AVL step saw and VSPAERO's raw alpha sweep. Nothing in the
app's behaviour changes.
"""

import dataclasses
import json
import os
import platform
import sys
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any, Callable

import drag_terms
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import DEFAULT_WING_STATION, AircraftLayout, layout_from_sizing
from src.tools.aero_cad.stability import ReferenceGeometry, fuselage_cm_alpha_per_rad, fuselage_cn_beta_per_rad
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.sizing import aero_model as am
from src.tools.sizing.layouts import static_margin_band
from src.tools.sizing.topology import resolved_launch_method, surface_laminar_fraction
from tests.reference_designs import CASES


def _environment() -> dict[str, str]:
    return {"python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
            **{name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "casadi")},
            "load_average": " ".join(f"{x:.2f}" for x in os.getloadavg())}


def _layout_dict(layout: AircraftLayout) -> dict[str, Any]:
    record = dataclasses.asdict(layout)
    record["wing"]["mac_m"], record["wing"]["x_ac_m"] = layout.wing.mac_m, layout.wing.x_ac_m
    for placed, row in zip(layout.tail_surfaces, record["tail_surfaces"]):
        row["planform"]["mac_m"], row["planform"]["x_ac_m"] = placed.planform.mac_m, placed.planform.x_ac_m
        row["true_dihedral_deg"] = placed.dihedral_deg
    record["pod"]["profile"] = layout.pod.profile
    return record


def _handbook(sizing: SizingOutput, layout: AircraftLayout) -> dict[str, Any]:
    """The app's handbook pod terms and tail-trim incidence on `layout`, and the sizing-time CG station."""
    wing = layout.wing
    ref = ReferenceGeometry(sizing.wing_area_m2, wing.mac_m, 2.0 * wing.semi_span_m, wing.x_ac_m)
    trim = tail_trim(sizing, layout)
    band = static_margin_band(sizing.airframe_layout)
    return {"pod_cm_alpha_per_rad": fuselage_cm_alpha_per_rad(layout, ref),
            "pod_cn_beta_per_rad": fuselage_cn_beta_per_rad(layout, ref),
            "tail_nose_down_deg": None if trim is None else trim.nose_down_deg,
            "sizing_cg_x_m": wing.x_ac_m - band.target * sizing.mean_chord_m, "band": dataclasses.asdict(band)}


def design_record(case: str, req: OperationalRequirements, sizing: SizingOutput, log: drag_terms.DragLog,
                  propeller_d_m: float) -> dict[str, Any]:
    """Sizing's figures (CD0 by term, e, k, CL_max, slopes, L/D) and the in-loop layout at the default station."""
    call = drag_terms.matching_call(log, sizing.cd0, sizing.wing_area_m2, 0.0)
    if call is None:
        raise RuntimeError(f"{case}: no recorded drag build-up gives the record's CD0 {sizing.cd0:.6f}")
    rho_c, mu_c = am.air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    k = am.induced_drag_factor(sizing.aspect_ratio)
    default = layout_from_sizing(sizing, DEFAULT_WING_STATION, propeller_diameter_m=propeller_d_m)
    re_wing = am.reynolds_number(rho_c, req.cruise_speed_ms, sizing.mean_chord_m, mu_c)
    return {
        "case": case, "requirements": req.model_dump(mode="json"), "sizing": sizing.model_dump(mode="json"),
        "drag_terms": drag_terms.split(call, sizing.cd0), "drag_inputs": drag_terms.inputs_of(call),
        "aero": {"k": k, "oswald_e": sizing.oswald_e, "cl_max_3d": sizing.cl_max,
                 "cl_max_2d": sizing.cl_max / am.CL_MAX_3D_FACTOR, "helmbold_cl_alpha": am.helmbold_lift_slope(
                     sizing.aspect_ratio), "ld_cruise": am.lift_to_drag(sizing.cl_cruise, sizing.cd0, k),
                 "ld_loiter": am.lift_to_drag(sizing.cl_loiter, sizing.cd0, k), "rho_ceiling": rho_c,
                 "mu_ceiling": mu_c, "re_wing_cruise_mean_chord": re_wing,
                 "laminar_fraction": surface_laminar_fraction(resolved_launch_method(req)),
                 "surface_drag_factor": am.surface_drag_factor(req.wing_material)},
        "layout_default_station": _layout_dict(default), "handbook_default_station": _handbook(sizing, default),
        "counts": {"aero_evaluations": len(log.calls), "distinct_geometries": log.distinct(),
                   "induced_factor_calls": log.k_calls},
    }


def _timed(run: Callable[[], Any]) -> tuple[Any, float]:
    start = time.perf_counter()
    result = run()
    return result, time.perf_counter() - start


def local(out_dir: Path, case: str) -> None:
    """Plain sizing twice (cold, warm) and the closure once, each counted; the plain sizing's record is dumped."""
    from src.tools.as_built.closure import size_as_built
    from src.tools.sizing.mission_solver import size_aircraft
    req = CASES[case]
    timings: dict[str, Any] = {}
    for label in ("plain_cold", "plain_warm"):
        log, restore = drag_terms.capture()
        sizing, seconds = _timed(lambda: size_aircraft(req, None))
        restore()
        timings[label] = {"seconds": seconds, "aero_evaluations": len(log.calls), "distinct": log.distinct(),
                          "mtow_kg": sizing.mtow_kg}
    record = design_record(case, req, sizing, log, 0.0)
    log_c, restore = drag_terms.capture()
    closed, seconds = _timed(lambda: size_as_built(req, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                                                   out_dir / "catalog.db"))
    restore()
    timings["closure"] = {"seconds": seconds, "aero_evaluations": len(log_c.calls), "distinct": log_c.distinct(),
                          "mtow_kg": closed.sizing.mtow_kg}
    record["closure_sizing"] = closed.sizing.model_dump(mode="json")
    record.update(environment=_environment(), timings=timings)
    _write(out_dir / f"{case}_local.json", record)


def _vspaero_capture() -> tuple[dict[float, Any], Callable[[], None]]:
    """Keep VSPAERO's raw cases per wing station (the balance search runs it at several)."""
    from src.tools.aero_cad import openvsp_builder as ob
    seen: dict[float, Any] = {}
    original = ob.derive_stability

    def wrapper(cases: Any, ref: Any, layout: AircraftLayout, cd0: float, cl_cruise: float) -> Any:
        seen[layout.wing_station] = {"sweep": [dataclasses.asdict(c) for c in cases.sweep],
                                     "beta": dataclasses.asdict(cases.beta), "ref": dataclasses.asdict(ref),
                                     "cd0": cd0}
        return original(cases, ref, layout, cd0, cl_cruise)

    ob.derive_stability = wrapper
    return seen, lambda: setattr(ob, "derive_stability", original)


def _avl_capture() -> tuple[list[dict[str, Any]], Callable[[], None]]:
    """Keep the balanced layout and the mass properties the CAD stage hands to AVL."""
    from src.tools.aero_cad import build
    seen: list[dict[str, Any]] = []
    original = build.avl_after_cad

    def wrapper(sizing: SizingOutput, layout: AircraftLayout, aero: Any, mass: Any, out_dir: Path) -> Any:
        seen.append({"layout": layout, "mass": {"mass_kg": mass.mass_kg, "cg_m": list(mass.cg_m)}})
        return original(sizing, layout, aero, mass, out_dir)

    build.avl_after_cad = wrapper
    return seen, lambda: setattr(build, "avl_after_cad", original)


def pipeline(out_dir: Path, case: str) -> None:
    """The pipeline through the aero / CAD stage; the closed design's record with VSPAERO, AVL and the balanced layout."""
    from src.pipeline import run_design
    req = CASES[case]
    log, restore_drag = drag_terms.capture()
    vsp, restore_vsp = _vspaero_capture()
    avl, restore_avl = _avl_capture()
    try:
        run, seconds = _timed(lambda: run_design(req, outputs_root=out_dir / "runs", db_path=out_dir / "catalog.db",
                                                 with_aero_cad=True, with_sitl=False))
    finally:
        restore_drag(), restore_vsp(), restore_avl()
    record = design_record(case, req, run.sizing, log, run.bom.cruise_propeller.diameter_m)
    balanced: AircraftLayout = avl[-1]["layout"]
    record.update(
        environment=_environment(), pipeline_seconds=seconds, run_dir=str(run.out_dir),
        bom_cruise_propeller_m=run.bom.cruise_propeller.diameter_m,
        vspaero=run.aero.model_dump(mode="json"), vspaero_raw=vsp.get(balanced.wing_station),
        cad={k: v for k, v in run.cad.model_dump(mode="json").items() if not k.endswith("_path") and k != "kit_dir"},
        balanced_layout=_layout_dict(balanced), handbook_balanced=_handbook(run.sizing, balanced),
        balanced_mass=avl[-1]["mass"], warnings=list(run.warnings))
    _write(out_dir / f"{case}_pipeline.json", record)


def _write(path: Path, record: dict[str, Any]) -> None:
    path.write_text(json.dumps(record, indent=1, default=str) + "\n")
    print(f"[Tool] app_probe: wrote {path}", flush=True)


def main(argv: list[str]) -> None:
    if len(argv) < 3 or argv[0] not in ("local", "pipeline"):
        raise SystemExit("usage: app_probe.py local|pipeline <out_dir> <case> [case ...]")
    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    run: Callable[[Path, str], None] = local if argv[0] == "local" else pipeline
    for case in argv[2:]:
        run(out_dir, case)


if __name__ == "__main__":
    main(sys.argv[1:])
