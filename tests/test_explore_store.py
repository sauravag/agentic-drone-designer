"""explore.json: what the web UI's last explore found, kept in the run folder."""
import json
import math
import os

import pytest

from src.ui import explore_store
from src.ui.explore_store import EXPLORE_FILE, EXPLORE_MAX_BYTES, read_explored, write_explored

RUN_ID = "20261222T000001Z-store"
CHANGE = {"label": "x", "requirements": {"endurance_hours": 1.0}, "assumptions": {}, "knobs": {}}
OPTIONS = [{"closes": True, "change": CHANGE, "result": {"mtow_kg": 2.5, "dod_group": 1}},
           {"closes": False, "change": CHANGE, "result": {"reason": "too heavy"}}]


def test_what_is_written_is_read_back_in_order(tmp_path):
    write_explored(tmp_path, RUN_ID, OPTIONS)
    assert json.loads((tmp_path / EXPLORE_FILE).read_text()) == {"run_id": RUN_ID, "options": OPTIONS}
    assert read_explored(tmp_path) == tuple(OPTIONS)
    assert [p.name for p in tmp_path.iterdir()] == [EXPLORE_FILE]  # no temp file left


def test_never_explored_differs_from_nothing_found(tmp_path):
    assert read_explored(tmp_path) is None
    write_explored(tmp_path, RUN_ID, [])
    assert read_explored(tmp_path) == ()


def test_exploring_again_replaces_the_result(tmp_path):
    write_explored(tmp_path, RUN_ID, OPTIONS)
    write_explored(tmp_path, RUN_ID, OPTIONS[:1])
    assert read_explored(tmp_path) == tuple(OPTIONS[:1])


def test_a_number_json_cannot_hold_is_refused_and_the_old_file_stays(tmp_path):
    write_explored(tmp_path, RUN_ID, OPTIONS)
    with pytest.raises(ValueError):
        write_explored(tmp_path, RUN_ID, [{"mtow_saved_kg": math.nan}])
    assert read_explored(tmp_path) == tuple(OPTIONS)


@pytest.mark.parametrize("text", ["", "{", "[]", "7", "null", "{}", '{"options": null}', '{"options": {"a": 1}}',
                                  '{"options": "abc"}', "[" * 200_000])
def test_a_file_without_an_options_list_reads_as_never_explored(tmp_path, text):
    (tmp_path / EXPLORE_FILE).write_text(text)
    assert read_explored(tmp_path) is None


def test_an_oversized_file_reads_as_never_explored(tmp_path):
    write_explored(tmp_path, RUN_ID, OPTIONS)
    path = tmp_path / EXPLORE_FILE
    path.write_text(path.read_text() + " " * EXPLORE_MAX_BYTES)
    assert read_explored(tmp_path) is None


def test_a_link_or_a_fifo_is_never_opened(tmp_path):
    (tmp_path / "elsewhere.json").write_text(json.dumps({"options": OPTIONS}))
    (tmp_path / EXPLORE_FILE).symlink_to(tmp_path / "elsewhere.json")
    assert read_explored(tmp_path) is None
    (tmp_path / EXPLORE_FILE).unlink()
    os.mkfifo(tmp_path / EXPLORE_FILE)
    assert read_explored(tmp_path) is None


def test_only_usable_options_are_read(tmp_path):
    (tmp_path / EXPLORE_FILE).write_text(json.dumps({"options": [7, OPTIONS[0], None, {}]}))
    assert read_explored(tmp_path) == (OPTIONS[0],)


def test_a_file_of_only_damaged_options_reads_as_never_explored(tmp_path):
    """Not as "nothing found", which nobody checked."""
    (tmp_path / EXPLORE_FILE).write_text(json.dumps({"options": [7, {}]}))
    assert read_explored(tmp_path) is None


def test_a_file_without_an_options_list_is_warned_about_once(tmp_path, caplog):
    (tmp_path / EXPLORE_FILE).write_text('{"options": 3}')
    for _ in range(3):
        read_explored(tmp_path)
    assert len([r for r in caplog.records if explore_store.EXPLORE_FILE in r.getMessage()]) == 1
