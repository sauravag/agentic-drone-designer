r"""Write the saved flight-control fixtures under tests/data/flight_control/<case>/ (requirements, sizing, bom, aero,
cad JSON, as `tests.test_flight_control.load_design` reads them), each from one sizing + BOM + aero/CAD run of the
current code. Needs the Docker toolchain (OpenVSP/VSPAERO):

    docker run --rm -v "$PWD":/app -w /app isr-forge:latest \
        python scripts/generate_flight_control_fixtures.py [case ...]

Cases: g1 and g2 (the reference missions) and g1_epp_hand (the hand-launched V-tail pusher, sized at its gust rating,
`DESIGN_KNOBS`), the V-tail design of the flight-control tests since Task 13g retired the wheeled g1_vtail (a V-tail
pusher never takes off from a runway), and g1_hand (the hand-launched tractor, written 2026-12-31). No case named: all
four. g1 regenerated 2026-12-28 (Task 13p) as the app designs it at the default settings (PIPELINE_CASES); g1_epp_hand
written 2026-12-26 (Task 13g); g1 before that 2026-12-17 (Task 11c: the G1 references carry the NextVision Raptor); g1
and g2 before it 2026-12-02 on the named avionics (before it 2026-11-25, matched propulsion).
"""

import json
import sys
import tempfile
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel  # noqa: E402

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.requirements import OperationalRequirements  # noqa: E402
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput  # noqa: E402
from src.tools.aero_cad.build import build_aero_cad  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.reference_designs import CASES, DESIGN_KNOBS  # noqa: E402

FIXTURE_CASES: Final[tuple[str, ...]] = ("g1", "g2", "g1_epp_hand", "g1_hand")
PIPELINE_CASES: Final[tuple[str, ...]] = ("g1",)  # Task 13p: g1 as the app designs it (closure, CAD, CAD re-size)
FIXTURE_PREFIX: Final[str] = "fixture"
DATA_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "tests" / "data" / "flight_control"


def _write(folder: Path, name: str, record: BaseModel) -> None:
    path: Path = folder / f"{name}.json"
    computed: set[str] = set(type(record).model_computed_fields)  # derived on load, refused as input
    path.write_text(json.dumps(record.model_dump(mode="json", exclude=computed), indent=2) + "\n")
    print(f"[Tool] fixture: wrote {path}")


def _designed(case: str, tmp: Path) -> tuple[SizingOutput, SelectedBOM, AeroStabilityOutput, CADArtifacts]:
    """`case` as the app designs it (PIPELINE_CASES: the as-built closure, aero/CAD and its CAD re-size, no SITL),
    else sized plainly, selected, built and balanced."""
    req: OperationalRequirements = CASES[case]
    if case in PIPELINE_CASES:
        from src.pipeline import run_design  # noqa: PLC0415  (imports OpenVSP)
        run = run_design(req, tmp / "outputs", tmp / "cots_catalog.db", with_aero_cad=True, with_sitl=False)
        assert run.aero is not None and run.cad is not None, "aero/CAD gave no result"
        return run.sizing, run.bom, run.aero, run.cad.model_copy(update=_relative(run.cad, run.out_dir))
    sizing = size_aircraft(req, DESIGN_KNOBS.get(case))
    bom = select_bom(seed_database(tmp / "cots_catalog.db"), component_needs(sizing, req))
    aero, cad = build_aero_cad(sizing, bom, req.service_ceiling_m, tmp / "aero_cad")
    return sizing, bom, aero, cad.model_copy(update=_relative(cad, tmp / "aero_cad"))


def _relative(cad: CADArtifacts, root: Path) -> dict[str, str]:
    """The run's files are not kept: their paths become "fixture/<relative path>"."""
    return {name: f"{FIXTURE_PREFIX}/{Path(value).relative_to(root)}" for name, value in cad.model_dump().items()
            if isinstance(value, str) and value.startswith(str(root))}


def generate(case: str) -> None:
    """Design `case` (`_designed`), then write its five records."""
    req: OperationalRequirements = CASES[case]
    with tempfile.TemporaryDirectory() as tmp:
        sizing, bom, aero, cad = _designed(case, Path(tmp))
    folder: Path = DATA_DIR / case
    folder.mkdir(parents=True, exist_ok=True)
    for name, record in (("requirements", req), ("sizing", sizing), ("bom", bom), ("aero", aero), ("cad", cad)):
        _write(folder, name, record)
    print(f"[Tool] fixture {case}: as-built {cad.as_built_mass_kg:.3f} kg, SM {cad.static_margin:.3f}, "
          f"kit: {cad.kit_warning or 'built'}")


def main(cases: list[str]) -> None:
    unknown = sorted(set(cases) - set(FIXTURE_CASES))
    if unknown:
        raise SystemExit(f"unknown fixture case(s) {unknown}; known: {list(FIXTURE_CASES)}")
    for case in cases or FIXTURE_CASES:
        generate(case)


if __name__ == "__main__":
    main(sys.argv[1:])
