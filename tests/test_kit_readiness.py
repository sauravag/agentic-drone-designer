"""A kit whose side plates are too weak to carry the wing must not read as ready to build anywhere the user looks: the
warnings, the report, the Streamlit pages, the web page's JSON, the history and the finished job."""

import json
from pathlib import Path
from typing import Any, Final, Optional

import pytest

from src import pipeline
from src.agent import report
from src.api import jobs, run_detail
from src.api.stage_cards import stage_card
from src.schemas.state import CADArtifacts
from src.schemas.kit_readiness import NOT_READY_LABEL, UNCHECKED_FAULT, kit_fault, kit_fault_headline
from src.tools.sizing.mission_solver import size_aircraft
from src.ui import finish_line, history, presenters, progress, results_panel
from src.ui.agent_service import AgentRunView
from src.ui.results_summary import VERDICT_LABELS, verdict
from src.ui.run_index import list_runs
from tests.gate_fixtures import cad_artifacts
from tests.reference_designs import G1_ELECTRIC_FW

FAULT: Final[str] = ("Do not build this kit as drawn: the side plates WM-L and WM-R, which carry the wing, are too "
                     "weak. In unsymmetrical lift one tab carries 155 N, 1.7 times the limit")
WEAK: Final[dict[str, Any]] = {"kit_mass_kg": 0.9, "side_plates_checked": True, "side_plate_fault": FAULT}
SOUND: Final[dict[str, Any]] = {"kit_mass_kg": 0.9, "side_plates_checked": True}
RUN_ID: Final[str] = "20261223T120000Z-weak"


@pytest.fixture(scope="module")
def sizing() -> Any:
    return size_aircraft(G1_ELECTRIC_FW)


def _view(sizing: Any, cad: Optional[CADArtifacts], status: str = "converged") -> AgentRunView:
    return AgentRunView(status, run_id=RUN_ID, requirements=G1_ELECTRIC_FW, sizing=sizing, cad=cad)


def _kit_dir(tmp_path: Path) -> str:
    (tmp_path / "kit" / "sheets").mkdir(parents=True)
    (tmp_path / "kit" / "sheets" / "birch-ply-3-mm-1.dxf").write_text("0\nEOF\n")
    return str(tmp_path / "kit")


# ------------------------------------------------------------------------------------------- the one source ---
def test_only_a_kit_whose_side_plates_pass_is_ready() -> None:
    assert kit_fault(None) is None and kit_fault(cad_artifacts()) is None  # no kit, nothing to build
    assert kit_fault(cad_artifacts(**SOUND)) is None
    assert kit_fault(cad_artifacts(**WEAK)) == FAULT
    assert kit_fault_headline(cad_artifacts(**WEAK)).startswith(FAULT.split(". ")[0] + ". ")


def test_a_kit_saved_before_the_check_is_not_taken_as_ready() -> None:
    old = CADArtifacts.model_validate(cad_artifacts(kit_mass_kg=0.9).model_dump(mode="json"))
    assert kit_fault(old) == UNCHECKED_FAULT and "Re-run" in UNCHECKED_FAULT
    assert kit_fault_headline(old) == f"{UNCHECKED_FAULT}."  # whole: a saved run's warnings know nothing of it
    # and a record without a kit keeps its old form
    assert not [key for key in cad_artifacts().model_dump() if key.startswith("side_plate")]


# ------------------------------------------------------------------------------------ warnings and the report ---
def test_the_runs_warnings_say_it(sizing: Any) -> None:
    def said(cad: CADArtifacts) -> list[str]:
        return [w for w in pipeline.design_warnings(sizing, None, cad) if w.startswith(NOT_READY_LABEL)]
    assert said(cad_artifacts(**WEAK)) == [f"{NOT_READY_LABEL}: {FAULT}."]
    assert said(cad_artifacts(**SOUND)) == []


def _report(tmp_path: Path, sizing: Any, cad: CADArtifacts) -> tuple[str, str]:
    inputs = report.ReportInputs(run_id=RUN_ID, out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing, bom=None,
                                 aero=None, cad=cad, fcs=None, converged=True, iterations=1)
    return report.render(inputs, report.fallback_narrative(inputs, "no LLM")), report.facts(inputs)


def test_the_report_says_it_at_the_top_and_beside_the_kit(tmp_path: Path, sizing: Any) -> None:
    text, facts = _report(tmp_path, sizing, cad_artifacts(**WEAK, kit_dir=_kit_dir(tmp_path)))
    head = text.split("## Executive summary")[0]
    assert NOT_READY_LABEL in head and "WM-L and WM-R" in head
    kit_section = text.split("## CAD, mass properties and packaging")[1].split("\n## ")[0]
    assert presenters.NOT_READY_TEXT in kit_section and "155 N" in kit_section
    assert NOT_READY_LABEL in facts  # what the narrative's writer is given
    sound, _ = _report(tmp_path, sizing, cad_artifacts(**SOUND, kit_dir=str(tmp_path / "kit")))
    assert NOT_READY_LABEL not in sound and presenters.NOT_READY_TEXT not in sound


# --------------------------------------------------------------------------------------------- both UIs ---
def test_the_verdict_is_not_works(sizing: Any) -> None:
    found = verdict(_view(sizing, cad_artifacts(**WEAK)))
    assert found.kind == "kit_not_ready" and VERDICT_LABELS[found.kind] == "Kit not ready"
    assert "✅" not in found.sentence and "Do not build this kit as drawn" in found.sentence
    assert verdict(_view(sizing, cad_artifacts(**SOUND))).kind == "works"
    assert verdict(_view(sizing, None)).kind == "works"  # a quick run has no kit
    # a worse verdict stays
    assert verdict(_view(sizing, cad_artifacts(**WEAK), "converged_sitl_failed")).kind == "flight_test_failed"
    assert verdict(_view(sizing, cad_artifacts(**WEAK), "not_converged")).kind == "does_not_close"


def test_the_streamlit_pages_show_a_warning(sizing: Any) -> None:
    weak = _view(sizing, cad_artifacts(**WEAK))
    assert results_panel.VERDICT_WIDGETS[verdict(weak).kind] == "warning"
    assert finish_line.finish_mark(weak) == "⚠"
    assert progress.status_label(weak) == "Run finished: kit not ready"
    assert history.history_rows([weak], {})[0]["Result"] == "Kit not ready"


def test_the_kits_own_lines_say_it(tmp_path: Path) -> None:
    folder = _kit_dir(tmp_path)
    weak, sound = cad_artifacts(**WEAK, kit_dir=folder), cad_artifacts(**SOUND, kit_dir=folder)
    assert presenters.kit_summary(weak).endswith(presenters.NOT_READY_TEXT)
    assert dict(presenters.cad_rows(weak))[NOT_READY_LABEL] == FAULT
    assert presenters.NOT_READY_TEXT not in presenters.kit_summary(sound)
    assert NOT_READY_LABEL not in dict(presenters.cad_rows(sound))


def test_the_web_pages_json_says_it(tmp_path: Path, sizing: Any) -> None:
    view = _view(sizing, cad_artifacts(**WEAK, kit_dir=_kit_dir(tmp_path)))
    shown = run_detail._summary(view)["verdict"]
    assert (shown["kind"], shown["label"]) == ("kit_not_ready", "Kit not ready")
    assert presenters.NOT_READY_TEXT in run_detail._texts(view)["kit_summary"]
    assert any(NOT_READY_LABEL in row for row in run_detail._tables(view)["cad"]["rows"])
    assert jobs._done_data(view)["status_label"] == "Kit not ready"
    assert jobs._done_data(_view(sizing, cad_artifacts(**SOUND)))["status_label"] == "Works"


def test_the_web_pages_kit_card_is_not_neutral(tmp_path: Path) -> None:
    (tmp_path / "cad.json").write_text(cad_artifacts(**WEAK).model_dump_json())
    card = stage_card(tmp_path, "cad.json")
    assert card.tone == "fail" and NOT_READY_LABEL.lower() in card.headline.lower()
    (tmp_path / "cad.json").write_text(cad_artifacts(**SOUND).model_dump_json())
    assert stage_card(tmp_path, "cad.json").tone == "info"


@pytest.mark.parametrize(("status", "label"), [("converged", "Kit not ready"),
                                               ("converged_sitl_failed", "Flight test failed")])
def test_the_history_row_says_it(tmp_path: Path, status: str, label: str) -> None:
    folder = tmp_path / RUN_ID
    folder.mkdir()
    (folder / "requirements.json").write_text(G1_ELECTRIC_FW.model_dump_json())
    summary = {"status": status, "kit_not_ready": True}
    (folder / "run_summary.json").write_text(json.dumps(summary))
    assert list_runs(tmp_path).items[0].status_label == label
    (folder / "run_summary.json").write_text(json.dumps({"status": "converged", "kit_not_ready": False}))
    assert list_runs(tmp_path).items[0].status_label == "Works"


def test_a_history_row_saved_before_the_check_does_not_read_as_working(tmp_path: Path) -> None:
    """Its summary has no mark. A build sheet in its folder means it has a kit, which nobody checked: the row says what
    the opened run says."""
    folder = tmp_path / RUN_ID
    (folder / "kit").mkdir(parents=True)
    (folder / "requirements.json").write_text(G1_ELECTRIC_FW.model_dump_json())
    (folder / "run_summary.json").write_text(json.dumps({"status": "converged"}))
    assert list_runs(tmp_path).items[0].status_label == "Works"  # an emptied kit folder: that run built no kit
    (folder / "kit" / "build_sheet.md").write_text("# Laser-cut kit build sheet\n")
    assert list_runs(tmp_path).items[0].status_label == "Kit not ready"
    (folder / "run_summary.json").write_text(json.dumps({"status": "not_converged"}))
    assert list_runs(tmp_path).items[0].status_label == "Does not close"
