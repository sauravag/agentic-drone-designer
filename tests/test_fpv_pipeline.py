"""FPV parts list and pipeline branch (Task 12): `select_fpv_bom` takes the sized parts by name from the catalogue
database, and `run_design` routes an FpvRequirements to the FPV branch, which stops after the parts list with
FPV_LATER_STEPS_NOTE and refuses aero/CAD or SITL.

Step 1 is 7-inch only (ruling FR-28), so these runs use the real catalogue at 7 in. SCOUT_MINUTES is a FIXTURE
requirement (the scout flight time has no sourced default), not a figure."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Final

import pytest
from pydantic import ValidationError

from src import main, pipeline
from src.pipeline import FPV_LATER_STEPS_NOTE, FpvDesignRun, PipelineError, run_design
from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.fpv_catalog.motors import PROPULSION_GAPS
from src.schemas.fpv_requirements import FPV_NOT_IN_AGENT, FpvRequirements
from src.schemas.fpv_state import FpvBOM, FpvSizingOutput
from src.tools.database.errors import ComponentNotFoundError
from src.tools.fpv.bom import NOT_COUNTED, select_fpv_bom
from src.tools.fpv.limits import FpvSizingError
from src.tools.fpv.sizing import CALIBRATED_PROPELLER_GAP, size_fpv

SCOUT_MINUTES: Final[float] = 5.0  # FIXTURE requirement: below the lightest 7-in set's ~6.2 min
FPV_RUN_FILES: Final[frozenset[str]] = frozenset({"requirements.json", "sizing.json", "bom.json",
                                                  "run_summary.json"})


def _scout(**over: Any) -> FpvRequirements:
    return FpvRequirements(**{"mission_name": "FPV scout", "fpv_profile": "scout", "prop_size_in": 7,
                              "flight_time_min": SCOUT_MINUTES, **over})


@pytest.fixture(scope="module")
def db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("db") / "c.db"
    pipeline.ensure_catalog(path)
    return path


@pytest.fixture(scope="module")
def sized() -> FpvSizingOutput:
    return size_fpv(_scout())


@pytest.fixture(scope="module")
def fpv_run(tmp_path_factory: pytest.TempPathFactory, db_path: Path) -> FpvDesignRun:
    run = run_design(_scout(), outputs_root=tmp_path_factory.mktemp("runs"), db_path=db_path)
    assert isinstance(run, FpvDesignRun)
    return run


# ---- the parts list ----

def test_bom_air_mass_matches_sizing(db_path: Path, sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    assert bom.air_mass_kg + _scout().payload_mass_kg == pytest.approx(sized.mtow_kg)


def test_bom_takes_the_sized_parts_by_name(db_path: Path, sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    assert (bom.motor.name, bom.propeller.name, bom.esc.name, bom.pack.name) == (
        sized.motor_name, sized.propeller_name, sized.esc_name, sized.pack_name)
    assert bom.frame.name == sized.frame_stand_in_name and bom.motor_count == 4
    assert bom.gps is not None and bom.gps.name == sized.gps_name  # a scout carries GPS


def test_bom_unknown_part_name_is_refused(db_path: Path, sized: FpvSizingOutput) -> None:
    with pytest.raises(ComponentNotFoundError, match="no such motor"):
        select_fpv_bom(db_path, sized.model_copy(update={"motor_name": "no such motor"}))


def test_bom_is_frozen(db_path: Path, sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    with pytest.raises(ValidationError):
        bom.notes = ()  # type: ignore[misc]


def test_goggles_are_ground_kit_not_mtow(db_path: Path, sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    assert bom.goggles is not None
    with closing(sqlite3.connect(db_path)) as conn:
        lightest = conn.execute("SELECT MIN(mass_kg) FROM fpv_goggles").fetchone()[0]
    assert bom.goggles.mass_kg == lightest
    assert bom.air_mass_kg == pytest.approx(sized.mtow_kg - _scout().payload_mass_kg)  # goggles not in it


def test_no_goggles_in_the_database_gives_none_with_a_note(tmp_path: Path, sized: FpvSizingOutput) -> None:
    path = tmp_path / "c.db"
    pipeline.ensure_catalog(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("DELETE FROM fpv_goggles")
    bom = select_fpv_bom(path, sized)
    assert bom.goggles is None and any("goggles" in note for note in bom.notes)


def test_left_out_and_unpowered_items_reach_the_bom_as_not_counted_lines(db_path: Path,
                                                                          sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    not_counted = [note for note in bom.notes if note.startswith(NOT_COUNTED)]
    for item in sized.left_out + sized.unpowered:
        assert any(item in note for note in not_counted), item
    assert sized.left_out  # wiring is always left out


def test_sizing_carries_its_left_out_and_unpowered_items(sized: FpvSizingOutput) -> None:
    assert any("wiring" in item.lower() for item in sized.left_out)
    assert all(name in " ".join(sized.notes) for name in sized.unpowered)


def test_unpriced_parts_are_counted_not_invented(db_path: Path, sized: FpvSizingOutput) -> None:
    bom = select_fpv_bom(db_path, sized)
    parts = bom.parts_to_buy
    unpriced = [p for p in parts if p.reference_price_usd == PRICE_NOT_FOUND]
    assert any(note.startswith(f"price list: {len(parts) - len(unpriced)} of {len(parts)} parts priced")
               for note in bom.notes)
    for part in unpriced:
        assert any(note.startswith(NOT_COUNTED) and part.name in note and "price" in note for note in bom.notes)
    assert bom.frame not in parts  # the frame is a mass stand-in, not bought


# ---- the pipeline branch ----

def test_pipeline_routes_fpv_quad_to_the_fpv_branch(fpv_run: FpvDesignRun) -> None:
    run = fpv_run
    assert {p.name for p in run.out_dir.iterdir()} == FPV_RUN_FILES
    summary = json.loads((run.out_dir / "run_summary.json").read_text())
    assert summary["status"] == "ok" and FPV_LATER_STEPS_NOTE in summary["warnings"]
    assert summary["aero_cad"] is False and summary["sitl"] is False
    assert summary["warnings"] == [FPV_LATER_STEPS_NOTE, *run.sizing.notes]


def test_fpv_run_files_round_trip(fpv_run: FpvDesignRun) -> None:
    out = fpv_run.out_dir
    assert FpvRequirements.model_validate_json((out / "requirements.json").read_text()) == fpv_run.requirements
    assert FpvSizingOutput.model_validate_json((out / "sizing.json").read_text()) == fpv_run.sizing
    bom = json.loads((out / "bom.json").read_text())
    assert bom["air_mass_kg"] == pytest.approx(fpv_run.bom.air_mass_kg)
    assert FpvBOM.model_validate({k: v for k, v in bom.items() if k != "air_mass_kg"}) == fpv_run.bom
    assert any(note.startswith(NOT_COUNTED) for note in bom["notes"])


@pytest.mark.parametrize("flags", [{"with_aero_cad": True}, {"with_sitl": True}])
def test_fpv_run_refuses_later_stages(tmp_path: Path, flags: dict[str, bool]) -> None:
    with pytest.raises(PipelineError, match="not built yet"):
        run_design(_scout(), outputs_root=tmp_path / "o", db_path=tmp_path / "c.db", **flags)
    assert not (tmp_path / "o").exists()  # refused before a run folder is claimed


def test_fpv_run_never_reaches_openvsp_or_cost(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               db_path: Path) -> None:
    def _boom(*_: object, **__: object) -> None:
        raise AssertionError("an FPV run must not reach this stage")

    for name in ("run_aero_cad", "run_sitl", "price_run", "size_aircraft", "select_bom", "resolve_stages"):
        monkeypatch.setattr(pipeline, name, _boom)
    run = run_design(_scout(), outputs_root=tmp_path, db_path=db_path)
    assert isinstance(run, FpvDesignRun)


def test_failed_fpv_run_writes_a_failed_summary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                db_path: Path) -> None:
    def _fail(*_: object, **__: object) -> None:
        raise FpvSizingError("no feasible design at 7-inch: FIXTURE")

    monkeypatch.setattr(pipeline, "size_fpv", _fail)
    with pytest.raises(pipeline.DESIGN_ERRORS, match="FIXTURE"):
        run_design(_scout(), outputs_root=tmp_path, db_path=db_path)
    (summary_path,) = tmp_path.glob("*/run_summary.json")
    summary = json.loads(summary_path.read_text())
    assert summary["status"] == "failed" and summary["error"].startswith("FpvSizingError: ")
    assert summary["aero_cad"] is False and summary["sitl"] is False


def test_uncalibrated_size_is_refused_readably_naming_the_gap(tmp_path: Path, db_path: Path) -> None:
    with pytest.raises(pipeline.DESIGN_ERRORS) as caught:
        run_design(_scout(prop_size_in=5), outputs_root=tmp_path, db_path=db_path)
    assert isinstance(caught.value, FpvSizingError)
    gap = PROPULSION_GAPS[(CALIBRATED_PROPELLER_GAP, 5)]
    assert str(caught.value) == f"no feasible design at 5-inch: no offered propellers: {gap}"


# ---- the CLI and the design agent still refuse FPV (step 4) ----

def test_cli_spec_refuses_an_fpv_record_readably(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec = tmp_path / "fpv.json"
    spec.write_text(_scout().model_dump_json())
    assert main.main(["--spec", str(spec)]) == main.EXIT_ERROR
    err = capsys.readouterr().err
    assert FPV_NOT_IN_AGENT in err and "validation error" not in err


def test_design_agent_refuses_fpv_requirements() -> None:
    from src.agent.graph import run_agent

    with pytest.raises(ValueError, match="step 4"):
        run_agent(None, requirements=_scout())  # type: ignore[arg-type]  # refused before the context is used
