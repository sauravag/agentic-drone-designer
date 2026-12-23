"""Whether the web's sheet marks an edit as changed must agree with the review. `small_edits.json` holds edits of real
runs' sheets, each with the rows the review gives (none where it says nothing changed) or its refusal. The web's marks
are tested against the same file (web/src/sheet/smallEdits.test.tsx). Its own file, because the Docker image has the API
tests but no `web/` source."""
import copy
import json
import re
from pathlib import Path
from typing import Any, Final

from scripts.dump_web_fixtures import WEB_FIXTURES_DIR, fixture_text
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.requirements import ARK_JETSON_PAB, HAND_LAUNCH_DEFAULTS
from src.tools.database.matcher import flight_controller_stack
from src.ui.kit_labels import FAMILIES_COLUMN, FAMILY_SEPARATORS, SIGNIFICANT_DIGITS
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE
from tests.api_helpers import copy_run
from tests.test_api_rerun_knobs import _parent as approve_knobs
from tests.test_web_rerun_fixture import coast  # noqa: F401  (a fixture)

WEB_SHEET: Final[Path] = WEB_FIXTURES_DIR.parents[1] / "sheet"


def _with_kit_value(kit: dict[str, Any], key: str, value: Any) -> None:
    """A kit cell's key is "table.row.column"."""
    if key in kit["values"]:
        kit["values"][key] = value
    elif "." in key:
        table, row, column = key.split(".")
        kit[table][int(row)][column] = value
    else:
        kit[key] = value


def _edited(draft: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    """The manual draft's sheet with the edit's values in it, as the web client sends it."""
    sheet = copy.deepcopy({**draft["sheet"], "knobs": {knob["key"]: knob["value"] for knob in draft["knobs"]}})
    for key, value in edit["values"].items():
        if edit["part"] == "kit":
            _with_kit_value(sheet["kit"], key, value)
        else:
            sheet[edit["part"]][key] = value
    return sheet


def _parent_run(client, run_id: str, name: str, inputs: dict[str, Any]) -> str:
    """A copy of the run whose requirements also hold `inputs`; "approved_knob" has an aspect ratio approved."""
    folder = copy_run(client.app.state.settings.outputs_root / run_id, f"20261225T000000Z-{name.replace('_', '-')}")
    path = folder / "requirements.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **inputs}))
    if name == "approved_knob":
        approve_knobs(client, folder.name, {"aspect_ratio": 14.0})
    return folder.name


def test_the_small_edits_have_the_rows_the_review_gives(coast):  # noqa: F811
    client, coast_id = coast
    fixture = json.loads((WEB_FIXTURES_DIR / "small_edits.json").read_text(encoding="utf-8"))
    base = json.loads((WEB_FIXTURES_DIR / "rerun_draft.json").read_text(encoding="utf-8"))["run"]["requirements"]
    drafts: dict[str, dict[str, Any]] = {}
    for name, inputs in fixture["runs"].items():
        run_id = _parent_run(client, coast_id, name, inputs)
        drafts[name] = client.post(f"/api/runs/{run_id}/rerun/draft", json={"source": "manual"}).json()
        assert drafts[name]["run"]["requirements"] == {**base, **inputs}  # what the web tests take the run to be

    def answered(edit: dict[str, Any]) -> dict[str, Any]:
        draft = drafts[edit["run"]]
        answer = client.post(f"/api/runs/{draft['run_id']}/rerun/review", json={
            "source": "manual", "original": None, **_edited(draft, edit)})
        body = answer.json()
        if answer.status_code == 200:
            return {**edit, "rows": body["rows"]["rows"], "refused": None}
        assert body["field_errors"] or "does not change anything" in body["message"], (edit, body)
        return {**edit, "rows": [], "refused": body["field_errors"] or None}

    fresh = {**fixture, "edits": [answered(edit) for edit in fixture["edits"]]}
    assert fixture == fresh, f"small_edits.json is stale; its new text is:\n{fixture_text(fresh)}"


def test_the_web_knows_the_servers_tolerances():
    model = (WEB_SHEET / "sheetModel.ts").read_text(encoding="utf-8")
    limits = re.search(r"HAND_LIMIT_KEYS[^=]*= new Set\(\[(.*?)\]\)", model, re.DOTALL)
    tolerance = re.search(r"HAND_LIMIT_TOLERANCE = ([\d.]+);", model)
    assert limits and set(re.findall(r'"(\w+)"', limits.group(1))) == set(HAND_LAUNCH_DEFAULTS)
    assert tolerance and float(tolerance.group(1)) == HAND_LIMIT_FORM_TOLERANCE
    kit = (WEB_SHEET / "kitModel.ts").read_text(encoding="utf-8")
    digits = re.search(r"SIGNIFICANT_DIGITS = (\d+);", kit)
    assert digits and int(digits.group(1)) == SIGNIFICANT_DIGITS
    assert f"LIST_SEPARATORS = /{FAMILY_SEPARATORS}/" in kit and f'FAMILIES_COLUMN = "{FAMILIES_COLUMN}"' in kit


def test_the_web_knows_the_ark_stack():
    rule = (WEB_SHEET / "arkStack.ts").read_text(encoding="utf-8")
    assert f'ARK_STACK = "{ARK_JETSON_PAB}"' in rule


def test_the_ark_stack_has_its_own_jetson_so_a_separate_one_is_never_fitted():
    """What the note beside the switch says (ARK_NOTE), held against the code that books the parts."""
    ticked, unticked = (flight_controller_stack(ARK_JETSON_PAB, companion, DEFAULT_ASSUMPTIONS)
                        for companion in (True, False))
    assert ticked == unticked and ticked[1] is None and "Jetson" in ticked[0].name
    assert ticked[0].power_w > DEFAULT_ASSUMPTIONS.jetson_power_w
