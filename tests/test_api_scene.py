"""GET /api/runs/{id}/scene: the aircraft mesh and the flight replay as drawable JSON, with size caps."""
import base64
import json
import os
import shutil
import struct
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from src.api import run_text, scene_payload
from src.api.jobs import JobManager
from src.api.routes_runs import RUN_STILL_WRITING_MESSAGE, UNKNOWN_RUN_MESSAGE
from src.api.run_detail import running_placeholder
from src.api.scene_payload import (NO_POSE_NOTE, NO_SCENE_MESSAGE, SCENE_UNREADABLE_MESSAGE, thin_samples,
                                   triangle_count)
from src.ui.presenters import POD_ROW
from src.ui.run_folder import load_run_view
from tests.api_helpers import TWO_PARTS, planted_scene_run, scene_trace, write_scene_model, write_scene_trace

TRACE_KEYS = ["t_s", "agl_m", "roll_deg", "pitch_deg", "airspeed_ms"]
POSE_KEYS = ["heading_deg", "north_m", "east_m"]
TRUTH = "sitl/attempt_1/jsbsim_truth.json"


def _scene(client: Any, run_id: str) -> dict[str, Any]:
    response = client.get(f"/api/runs/{run_id}/scene")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_scene_carries_the_model_as_drawn_data_and_display_text(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, parts=TWO_PARTS, trace=scene_trace(20, pose=True))
    scene = _scene(client, run_id)
    assert scene["format_version"] == 1 and scene["triangles"] == 3 and len(scene["parts"]) == 2
    assert scene["frame"] == "x_aft_y_right_z_up" and scene["cg_m"] == [0.3861, -0.0012, -0.0071]
    assert scene["parts"][1]["mass_text"] == "0.12 kg" and scene["parts"][0]["mass_text"] is None
    assert [p["triangles"] for p in scene["parts"]] == [2, 1]
    assert scene["parts"][0]["positions_b64"] == TWO_PARTS[0]["positions_b64"]
    assert scene["parts"][0]["indices_b64"] == TWO_PARTS[0]["indices_b64"]
    assert set(scene["parts"][0]) == {"name", "group", "mass_text", "positions_b64", "indices_b64", "triangles"}
    assert scene["cg_text"] == "CG x 0.386 (aft of nose), y -0.001, z -0.007 m · 4.87 kg"
    assert scene["description"].endswith("; 2 parts shown.") and ", wingspan " in scene["description"]
    assert scene["chips"] == []  # a quick run has no CAD rows
    replay = scene["replay"]
    assert [r["key"] for r in replay["readouts"]] == ["t_s", "agl_m", "airspeed_ms", "roll_deg", "pitch_deg",
                                                      "heading_deg"]
    assert replay["notes"] == [] and replay["has_pose"] is True and replay["sitl_passed"] is True
    assert scene["notes"] == []
    assert list(replay["samples"][0]) == TRACE_KEYS + POSE_KEYS  # other trace keys are dropped
    assert len(replay["samples"]) == 20


def test_the_readouts_carry_server_formats_and_units(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    readouts = {r["key"]: r for r in _scene(client, run_id)["replay"]["readouts"]}
    assert readouts["t_s"] == {"key": "t_s", "label": "Time", "format": "%.1f", "unit": "s"}
    assert readouts["airspeed_ms"] == {"key": "airspeed_ms", "label": "Airspeed", "format": "%.1f", "unit": "m/s"}
    # L4: a recorded 359.6 must never read "360°"
    assert readouts["heading_deg"] == {"key": "heading_deg", "label": "Heading", "format": "%.1f", "unit": "°"}


def test_a_run_without_a_model_is_404_with_words(quick_run):
    client, run_id, _ = quick_run
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, "This run has no 3D model.")
    assert response.json()["error"] == "not_found"


def test_an_unknown_or_malformed_run_id_is_404(quick_run):
    client, _, _ = quick_run
    assert client.get("/api/runs/20000101T000000Z-nope/scene").status_code == 404
    assert client.get("/api/runs/..%2F..%2Fetc/scene").status_code == 404


def test_a_run_folder_that_cannot_be_opened_is_404(quick_run):
    client, run_id, folder = planted_scene_run(quick_run)
    (folder / "requirements.json").unlink()
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, UNKNOWN_RUN_MESSAGE)


def test_the_active_run_is_409_busy(quick_run, monkeypatch):
    client, run_id, _ = planted_scene_run(quick_run)
    monkeypatch.setattr(JobManager, "active_run_id", lambda self: run_id)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["error"]) == (409, "busy")
    assert response.json()["message"] == RUN_STILL_WRITING_MESSAGE


def test_the_scene_is_json_never_sniffed_or_cached(quick_run):
    client, run_id, _ = planted_scene_run(quick_run)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert response.headers["content-type"] == "application/json"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_a_model_over_the_triangle_cap_is_refused_and_says_where_the_files_are(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_SCENE_TRIANGLES", 2)
    client, run_id, _ = planted_scene_run(quick_run, parts=TWO_PARTS)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert response.status_code == 409 and response.json()["error"] == "too_large"
    assert response.json()["message"] == ("This model has 3 triangles, more than the 2 the page draws. "
                                          "Download viewer.html or the STEP files from the Files tab.")


def test_a_model_at_the_triangle_cap_is_served(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_SCENE_TRIANGLES", 3)
    client, run_id, _ = planted_scene_run(quick_run, parts=TWO_PARTS)
    assert _scene(client, run_id)["triangles"] == 3


def test_a_long_replay_is_thinned_for_display_and_says_so(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_REPLAY_SAMPLES", 10)
    client, run_id, _ = planted_scene_run(quick_run, parts=TWO_PARTS, trace=scene_trace(100, pose=True))
    replay = _scene(client, run_id)["replay"]
    assert len(replay["samples"]) == 10  # L3: exactly the limit, matching the note
    assert replay["samples"][0]["t_s"] == 0.0 and replay["samples"][-1]["t_s"] == 9.9
    assert replay["notes"] == ["The replay shows 10 of 100 recorded samples."]


def test_a_replay_without_pose_drops_heading_and_notes_it(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, trace=scene_trace(5, pose=False))
    replay = _scene(client, run_id)["replay"]
    assert replay["has_pose"] is False and replay["notes"] == [NO_POSE_NOTE]
    assert "heading_deg" not in [r["key"] for r in replay["readouts"]]
    assert all(list(sample) == TRACE_KEYS for sample in replay["samples"])


def test_pose_counts_only_when_every_sample_has_all_three_numeric_keys(quick_run):
    for damage in ({"east_m": None}, {"heading_deg": "north"}, {"north_m": True}):
        trace = scene_trace(4, pose=True)
        trace[2] |= damage
        client, run_id, _ = planted_scene_run(quick_run, trace=trace)
        replay = _scene(client, run_id)["replay"]
        assert replay["has_pose"] is False and all(list(s) == TRACE_KEYS for s in replay["samples"]), damage


def test_thinning_and_no_pose_notes_come_in_order(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "MAX_REPLAY_SAMPLES", 3)
    client, run_id, _ = planted_scene_run(quick_run, trace=scene_trace(7, pose=False))
    assert _scene(client, run_id)["replay"]["notes"] == [NO_POSE_NOTE, "The replay shows 3 of 7 recorded samples."]


def test_sitl_passed_is_copied_from_the_report(quick_run):
    client, run_id, folder = planted_scene_run(quick_run)
    write_scene_trace(folder, scene_trace(2, pose=True), passed=False)
    assert _scene(client, run_id)["replay"]["sitl_passed"] is False
    write_scene_trace(folder, scene_trace(2, pose=True), passed=None)
    assert _scene(client, run_id)["replay"]["sitl_passed"] is None


def test_a_run_without_a_replay_has_replay_null(quick_run):
    client, run_id, _ = planted_scene_run(quick_run)
    assert _scene(client, run_id)["replay"] is None


def test_a_linked_model_file_is_never_read(quick_run):
    client, run_id, folder = planted_scene_run(quick_run)
    real = folder.parent / f"{run_id}-real-model.json"
    (folder / "viewer_model.json").rename(real)
    (folder / "viewer_model.json").symlink_to(real)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, NO_SCENE_MESSAGE)


@pytest.mark.parametrize("content", [b'{"parts": 3}', b"{", b"[1, 2]", b"\xff\xfe not utf-8",
                                     b'{"cg_m": [0, 0, 0], "mass_kg": 1, "parts": [{"group": "skin"}]}',
                                     b'{"cg_m": [NaN, 0, 0], "mass_kg": 1, "parts": []}'])
def test_a_malformed_model_is_404_not_500(quick_run, content):
    client, run_id, folder = planted_scene_run(quick_run)
    (folder / "viewer_model.json").write_bytes(content)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, SCENE_UNREADABLE_MESSAGE)


def test_a_model_that_cannot_be_opened_is_404_not_500(quick_run, monkeypatch):
    client, run_id, _ = planted_scene_run(quick_run)

    def denied(*_args: Any) -> Any:
        raise PermissionError("denied")
    monkeypatch.setattr(run_text, "open_run_file", denied)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, SCENE_UNREADABLE_MESSAGE)


@pytest.mark.parametrize("content", [b"{", json.dumps({"t_s": 0}).encode(), json.dumps([{"t_s": "x"}]).encode(),
                                     b"\xff\xfe", b'[{"t_s": NaN, "agl_m": 0, "roll_deg": 0, "pitch_deg": 0, '
                                                  b'"airspeed_ms": 0}]'])
def test_a_broken_trace_still_shows_the_model(quick_run, content):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    (folder / TRUTH).write_bytes(content)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["triangles"] == 3


HOSTILE_JSON = [b"[" * 200_000 + b"]" * 200_000, b"[" + b"9" * 5_000 + b"]"]  # too deep; an int past the digit limit


@pytest.mark.parametrize("content", HOSTILE_JSON)
def test_hostile_json_in_the_trace_or_report_drops_only_the_replay(quick_run, content):
    for relative in (TRUTH, "sitl_report.json"):
        client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
        (folder / relative).write_bytes(content)
        scene = _scene(client, run_id)
        assert scene["replay"] is None and scene["triangles"] == 3, relative


@pytest.mark.parametrize("content", HOSTILE_JSON)
def test_hostile_json_in_the_model_is_404_not_500(quick_run, content):
    client, run_id, folder = planted_scene_run(quick_run)
    (folder / "viewer_model.json").write_bytes(content)
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, SCENE_UNREADABLE_MESSAGE)


def test_an_empty_trace_has_replay_null(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, trace=[])
    assert _scene(client, run_id)["replay"] is None


def test_a_broken_sitl_report_still_shows_the_model(quick_run):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    (folder / "sitl_report.json").write_text("[")
    assert _scene(client, run_id)["replay"] is None


def test_a_trace_that_cannot_be_opened_still_shows_the_model(quick_run, monkeypatch):
    client, run_id, _ = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    real_open = run_text.open_run_file

    def denied_for_sitl(run_dir: Path, relative: str) -> Any:
        if relative.startswith("sitl"):
            raise PermissionError("denied")
        return real_open(run_dir, relative)
    monkeypatch.setattr(run_text, "open_run_file", denied_for_sitl)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["triangles"] == 3


@pytest.mark.parametrize("attempt", ["../../..", "1/../../x", "1", 1.5, True, {"a": 1}])
def test_a_replay_attempt_that_is_not_an_integer_is_never_followed(quick_run, attempt):
    client, run_id, folder = planted_scene_run(quick_run)
    write_scene_trace(folder, scene_trace(3, pose=True), attempt=attempt)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["triangles"] == 3


@pytest.mark.parametrize("relative", ["sitl", "sitl/attempt_1", TRUTH, "sitl_report.json"])
def test_a_trace_outside_the_run_folder_is_never_read(quick_run, tmp_path, relative):
    """A linked sitl folder, attempt folder, truth file or report is refused, so nothing outside is served."""
    write_scene_trace(tmp_path, scene_trace(3, pose=True))
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    link = folder / relative
    shutil.rmtree(link) if link.is_dir() else link.unlink()
    link.symlink_to(tmp_path / relative)
    assert _scene(client, run_id)["replay"] is None


def test_a_fifo_in_place_of_the_trace_never_blocks(quick_run):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    (folder / TRUTH).unlink()
    os.mkfifo(folder / TRUTH)
    assert _scene(client, run_id)["replay"] is None


def test_the_run_json_links_the_scene(quick_run, monkeypatch):
    client, run_id, _ = quick_run
    assert client.get(f"/api/runs/{run_id}").json()["scene_url"] is None
    client, planted_id, _ = planted_scene_run(quick_run)
    assert client.get(f"/api/runs/{planted_id}").json()["scene_url"] == f"/api/runs/{planted_id}/scene"
    monkeypatch.setattr(JobManager, "active_run_id", lambda self: planted_id)
    assert client.get(f"/api/runs/{planted_id}").json()["scene_url"] is None


def test_a_linked_model_gets_no_scene_link(quick_run, tmp_path):
    client, run_id, folder = planted_scene_run(quick_run, parts=None)
    write_scene_model(tmp_path, TWO_PARTS)
    (folder / "viewer_model.json").symlink_to(tmp_path / "viewer_model.json")
    assert client.get(f"/api/runs/{run_id}").json()["scene_url"] is None


def test_the_running_placeholder_has_no_scene_link():
    assert running_placeholder("20261214T000025Z-x")["scene_url"] is None


def test_the_description_and_chips_come_from_the_presenters(quick_run, monkeypatch):
    _, _, folder = planted_scene_run(quick_run)
    view = load_run_view(folder)
    monkeypatch.setattr(scene_payload, "cad_rows", lambda cad, fab: [("Kit", "x"), ("Static margin", "12.0%")])
    payload = scene_payload.scene_payload(folder, replace(view, cad=object()))
    assert payload["chips"] == [{"label": "Static margin", "value": "12.0%"}]
    assert scene_payload.scene_description(replace(view, sizing=None), 4) == "4 parts shown."
    sizing = dict(scene_payload.sizing_summary(view.sizing))
    assert payload["description"] == (f"{sizing['Layout']}, wingspan {sizing['Wingspan']}, "
                                       f"pod {sizing[POD_ROW]}; 2 parts shown.")


def test_triangle_count_reads_the_base64_length_only():
    assert triangle_count(base64.b64encode(struct.pack("<6I", *range(6))).decode()) == 2
    assert triangle_count("") == 0
    for count in (1, 2, 3, 7):  # every padding length
        assert triangle_count(base64.b64encode(struct.pack(f"<{count * 3}I", *range(count * 3))).decode()) == count


def test_thin_samples_keeps_exactly_the_limit_with_both_ends():
    samples = list(range(100))
    assert thin_samples(samples, 100) == samples and thin_samples(samples, 200) == samples
    thinned = thin_samples(samples, 10)
    assert thinned == [round(i * 99 / 9) for i in range(10)] and thinned[0] == 0 and thinned[-1] == 99
    assert len(set(thinned)) == 10 and thin_samples(list(range(5)), 2) == [0, 4]
    with pytest.raises(ValueError):
        thin_samples(samples, 1)


# Coordinator rulings after the first review: top-level notes in words, byte caps before reading, charts via
# open_run_file.

def test_a_scene_with_a_replay_has_empty_top_level_notes(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    assert _scene(client, run_id)["notes"] == []


def test_a_quick_run_says_why_there_is_no_replay(quick_run):
    client, run_id, _ = planted_scene_run(quick_run)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["notes"] == [scene_payload.QUICK_NO_REPLAY_NOTE]


@pytest.mark.parametrize("depth, note", [("full_no_flight", "NO_FLIGHT_NO_REPLAY_NOTE"),
                                         ("full", "REPLAY_MISSING_NOTE"), (None, "REPLAY_MISSING_NOTE")])
def test_a_run_without_a_trace_says_why_by_depth(quick_run, monkeypatch, depth, note):
    monkeypatch.setattr(scene_payload, "run_depth_of", lambda view: depth)
    client, run_id, _ = planted_scene_run(quick_run)
    expected = [] if note is None else [getattr(scene_payload, note)]
    assert _scene(client, run_id)["notes"] == expected


def test_a_full_run_whose_trace_is_absent_says_so(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "run_depth_of", lambda view: "full")
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    (folder / TRUTH).unlink()
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["notes"] == [scene_payload.REPLAY_MISSING_NOTE]


@pytest.mark.parametrize("content", [b"{", b"\xff\xfe", *HOSTILE_JSON])
def test_an_unreadable_trace_is_stated_in_words(quick_run, content):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    (folder / TRUTH).write_bytes(content)
    scene = _scene(client, run_id)
    assert scene["replay"] is None
    assert scene["notes"] == ["The simulated flight's log could not be read, so there is no replay."]


def test_the_byte_caps_follow_the_triangle_and_sample_caps():
    assert scene_payload.MAX_MODEL_BYTES == 400_000 * 64 * 2 == 51_200_000
    assert scene_payload.MAX_TRACE_BYTES == 5_000 * 400 * 16 == 32_000_000


def _sparse(path: Path, size: int) -> None:
    """Grow `path` to `size` bytes without writing them (a sparse file): the size check must refuse it unread."""
    with path.open("r+b") as handle:
        handle.truncate(size)


def test_a_model_file_over_the_byte_cap_is_refused_before_reading(quick_run, monkeypatch):
    client, run_id, folder = planted_scene_run(quick_run)
    _sparse(folder / "viewer_model.json", scene_payload.MAX_MODEL_BYTES + 1)
    monkeypatch.setattr(scene_payload, "check_model", lambda *_: pytest.fail("the model was read"))
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["error"]) == (409, "too_large")
    assert response.json()["message"] == ("This model's file is 48.8 MB, more than the 48.8 MB the page draws. "
                                          "Download viewer.html or the STEP files from the Files tab.")


def test_a_trace_over_the_byte_cap_is_a_note_and_the_model_still_shows(quick_run):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    _sparse(folder / TRUTH, scene_payload.MAX_TRACE_BYTES + 1)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["triangles"] == 3
    assert len(scene["notes"]) == 1 and scene["notes"][0].startswith("The simulated flight's log is ")
    assert scene["notes"][0].endswith(", so there is no replay.")


def test_the_charts_never_follow_a_linked_trace(quick_run, tmp_path):
    write_scene_trace(tmp_path, scene_trace(3, pose=True))
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    assert client.get(f"/api/runs/{run_id}").json()["charts"]["flight_trace"] is not None
    (folder / TRUTH).unlink()
    (folder / TRUTH).symlink_to(tmp_path / TRUTH)
    assert client.get(f"/api/runs/{run_id}").json()["charts"]["flight_trace"] is None


def test_the_charts_drop_an_oversized_or_hostile_trace(quick_run):
    client, run_id, folder = planted_scene_run(quick_run, trace=scene_trace(3, pose=True))
    _sparse(folder / TRUTH, scene_payload.MAX_TRACE_BYTES + 1)
    assert client.get(f"/api/runs/{run_id}").json()["charts"]["flight_trace"] is None
    (folder / TRUTH).write_bytes(HOSTILE_JSON[0])
    response = client.get(f"/api/runs/{run_id}")
    assert response.status_code == 200 and response.json()["charts"]["flight_trace"] is None


# Review fix round 1: a JSON integer too large for a float (OverflowError in math.isfinite and in "%.2f").
BIG_INT = 10 ** 400


def _model_with(**changes: Any) -> dict[str, Any]:
    model = {"frame": "x_aft_y_right_z_up", "cg_m": [0.3, 0.0, 0.0], "mass_kg": 4.0, "parts": [dict(TWO_PARTS[0])]}
    return {**model, **changes}


@pytest.mark.parametrize("model", [_model_with(mass_kg=BIG_INT), _model_with(cg_m=[BIG_INT, 0, 0]),
                                   _model_with(parts=[{**TWO_PARTS[1], "mass_kg": BIG_INT}])],
                         ids=["mass_kg", "cg_m", "part_mass_kg"])
def test_a_huge_integer_in_the_model_is_404_on_scene_and_200_on_the_run(quick_run, model):
    client, run_id, folder = planted_scene_run(quick_run)
    (folder / "viewer_model.json").write_text(json.dumps(model))
    response = client.get(f"/api/runs/{run_id}/scene")
    assert (response.status_code, response.json()["message"]) == (404, SCENE_UNREADABLE_MESSAGE)
    assert client.get(f"/api/runs/{run_id}").status_code == 200


def test_a_huge_integer_in_a_trace_key_drops_the_replay_on_both_routes(quick_run):
    trace = scene_trace(3, pose=True)
    trace[1]["agl_m"] = BIG_INT
    client, run_id, _ = planted_scene_run(quick_run, trace=trace)
    scene = _scene(client, run_id)
    assert scene["replay"] is None and scene["notes"] == [scene_payload.REPLAY_UNREADABLE_NOTE]
    response = client.get(f"/api/runs/{run_id}")
    assert response.status_code == 200 and response.json()["charts"]["flight_trace"] is None


def test_a_huge_integer_in_a_pose_key_means_no_pose_on_both_routes(quick_run):
    trace = scene_trace(3, pose=True)
    trace[1]["heading_deg"] = BIG_INT
    client, run_id, _ = planted_scene_run(quick_run, trace=trace)
    replay = _scene(client, run_id)["replay"]
    assert replay["has_pose"] is False and replay["notes"] == [NO_POSE_NOTE]
    assert client.get(f"/api/runs/{run_id}").status_code == 200


def test_a_run_with_no_recorded_depth_and_no_trace_still_says_why(quick_run, monkeypatch):
    monkeypatch.setattr(scene_payload, "run_depth_of", lambda view: None)
    client, run_id, _ = planted_scene_run(quick_run)
    assert _scene(client, run_id)["notes"] == [scene_payload.REPLAY_MISSING_NOTE]


@pytest.mark.parametrize("depth", ["full", None])
def test_a_flight_test_that_completed_no_flight_says_so(quick_run, monkeypatch, depth):
    monkeypatch.setattr(scene_payload, "run_depth_of", lambda view: depth)
    client, run_id, folder = planted_scene_run(quick_run)
    write_scene_trace(folder, scene_trace(3, pose=True), passed=False, attempt=None)
    scene = _scene(client, run_id)
    assert scene["replay"] is None
    assert scene["notes"] == ["The simulated flight test did not complete a flight, so there is no replay."]
