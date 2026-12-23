"""Whether the web's sheet marks an edit as changed must agree with the review. `small_edits.json` holds small edits of a
real run's sheet, each with the row the review gives it, or null where the review says nothing changed. The web's marks
are tested against the same file (web/src/sheet/smallEdits.test.tsx). Its own file, because the Docker image has the API
tests but no `web/` source."""
import copy
import json
import re
from pathlib import Path
from typing import Any, Final, Optional

from scripts.dump_web_fixtures import WEB_FIXTURES_DIR, fixture_text
from src.schemas.requirements import HAND_LAUNCH_DEFAULTS
from src.ui.kit_labels import FAMILIES_COLUMN, FAMILY_SEPARATORS, SIGNIFICANT_DIGITS
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE
from tests.test_web_rerun_fixture import coast  # noqa: F401  (a fixture)

WEB_SHEET: Final[Path] = WEB_FIXTURES_DIR.parents[1] / "sheet"


def _edited(sheet: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    """The manual draft's sheet with one value changed, as the web client sends it. A kit cell's key is
    "table.row.column"."""
    edited = copy.deepcopy(sheet)
    part, key, value = edit["part"], edit["key"], edit["value"]
    if part != "kit":
        edited[part][key] = value
    elif key in edited["kit"]["values"]:
        edited["kit"]["values"][key] = value
    elif "." in key:
        table, row, column = key.split(".")
        edited["kit"][table][int(row)][column] = value
    else:
        edited["kit"][key] = value
    return edited


def test_the_small_edits_have_the_rows_the_review_gives(coast):  # noqa: F811
    client, run_id = coast
    draft = client.post(f"/api/runs/{run_id}/rerun/draft", json={"source": "manual"}).json()

    def row(edit: dict[str, Any]) -> Optional[list[str]]:
        answer = client.post(f"/api/runs/{run_id}/rerun/review", json={
            "source": "manual", "original": None, "knobs": {}, **_edited(draft["sheet"], edit)})
        body = answer.json()
        if answer.status_code == 422:
            assert "does not change anything" in body["message"], (edit, body)
            return None
        (only,) = body["rows"]["rows"]
        return only

    edits = json.loads((WEB_FIXTURES_DIR / "small_edits.json").read_text(encoding="utf-8"))
    fresh = [{**edit, "row": row(edit)} for edit in edits]
    assert any(edit["row"] is None for edit in fresh) and any(edit["row"] for edit in fresh)
    assert edits == fresh, f"small_edits.json is stale; its new text is:\n{fixture_text(fresh)}"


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
