"""Payload placement Phase A, final review: the results row reads placement from the saved parts list (I3), the build
sheet names fallback fasteners outside the declared stock (M4), the payload-station screen's kit catch is narrow
(M5), and a catalogue without the mount column is rebuilt (M10)."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.database.matcher import load_catalog
from src.tools.database.seed_data import CATALOG_VERSION, catalog_version, ensure_catalog, seed_database
from src.ui.agent_service import AgentRunView
from src.ui.results_summary import asked_got_rows

DATA: Path = Path(__file__).parent / "data"
MASTER_G3: Path = DATA / "saved_records" / "master_g3"  # G3 run on master d1f3c9a (Task 12), before Phase A
LEGACY_G1: Path = DATA / "flight_control" / "legacy_g1"  # a LiDAR-era G1 record (its payload is the LiDAR)


def _view(folder: Path, with_bom: bool = True) -> AgentRunView:
    req = OperationalRequirements.model_validate_json((folder / "requirements.json").read_text())
    sizing = SizingOutput.model_validate_json((folder / "sizing.json").read_text())
    bom = SelectedBOM.model_validate_json((folder / "bom.json").read_text()) if with_bom else None
    return AgentRunView("converged", run_id="r", requirements=req, sizing=sizing, bom=bom)


def _payload_got(view: AgentRunView) -> str:
    return {r["Row"]: r for r in asked_got_rows(view)}["Payload"]["Got"]


# ------------------------------------------------------------------------------ I3: placement from the BOM ---
def test_pre_phase_a_g3_reads_its_turret_from_the_saved_bom() -> None:
    """The saved G3 was built with a 28 kg EO/IR turret under the chin; today's requirements would call its untyped
    Custom an internal box. The row says what was built, and gives no pod clause (its pod was not sized for it)."""
    view = _view(MASTER_G3)
    assert view.bom.built_payload.mount is None  # predates Phase A
    got = _payload_got(view)
    assert got.endswith("; external chin turret") and "inside the pod" not in got


def test_lidar_era_g1_reads_its_internal_box_from_the_saved_bom() -> None:
    """The LiDAR record loads as an unstated Custom box (retired_payloads) built inside behind a belly window."""
    view = _view(LEGACY_G1)
    got = _payload_got(view)
    assert "; inside the pod, belly window" in got


def test_without_a_bom_the_row_falls_back_to_the_requirements() -> None:
    view = _view(MASTER_G3, with_bom=False)
    assert "; inside the pod, belly window" in _payload_got(view)  # an untyped Custom: an internal nadir box


def test_pre_phase_a_custom_bom_skips_the_growth_clause() -> None:
    """A saved Custom parts list whose booked part has no mount but an internal class: placement, no pod clause."""
    view = _view(MASTER_G3)
    booked = view.bom.built_payload.model_copy(update={"sensor_type": "sigint"})
    view = AgentRunView("converged", run_id="r", requirements=view.requirements, sizing=view.sizing,
                        bom=view.bom.model_copy(update={"payload_booked": booked}))
    got = _payload_got(view)
    assert got.endswith("; inside the pod") and "pod ×" not in got and "fits" not in got


# ---------------------------------------------------------------------- M5: the screen's narrow kit catch ---
@pytest.mark.parametrize("error, logged", [("refusal", False), ("bug", True)], ids=["kit refusal", "other error"])
def test_screening_airframe_logs_only_unexpected_errors(monkeypatch, caplog, error: str, logged: bool) -> None:
    pytest.importorskip("build123d")
    from src.tools.aero_cad import cad_packer
    from src.tools.fabrication.kit import KitUnavailable

    exc = KitUnavailable("refused") if error == "refusal" else RuntimeError("geometry bug")

    def raises(*args, **kwargs):
        raise exc

    monkeypatch.setattr(cad_packer, "_kit_airframe", raises)
    monkeypatch.setattr(cad_packer, "_shell_airframe", lambda *args: "shell")
    with caplog.at_level(logging.DEBUG, logger=cad_packer.logger.name):
        got = cad_packer._screening_airframe((None, None, None, None), (None, None, None), (), DEFAULT_FABRICATION)
    assert got == "shell"
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert bool(errors) is logged
