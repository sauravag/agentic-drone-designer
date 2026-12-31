"""POST /api/runs and GET /api/jobs/{id}/events: real quick-depth runs on the host, plus fake runners for the queue,
the depth checks and the wiring of the run spec."""
import json
import threading
from typing import Any, Final

import pytest

from src import pipeline
from src.agent.parse_preview import FPV_CLARIFICATION
from src.api.jobs import MAX_QUEUED_JOBS, Job, RunHooks
from src.api.run_service import INVALID_SHEET_MESSAGE, PARSE_NOTE_MAX_CHARS, PARSE_NOTES_MAX, RunSpec
from src.api.settings import ApiSettings
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.depth_rules import DOCKER_HINT, NO_SITL_HINT
from src.schemas.fabrication import DEFAULT_FABRICATION
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.kit_form import kit_form
from src.ui.plain_labels import FIELD_LABELS
from src.ui.presenters import form_defaults
from tests.agent_fakes import SRS_DRAFT, SRS_PROMPT, ScriptedLLM
from tests.api_helpers import api_client, api_settings, job_events

TIMEOUT_S: Final[float] = 10.0


def _start(client, **extra) -> str:
    return client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                          **extra}).json()["job_id"]


def _sheet(**changes: Any) -> dict[str, Any]:
    return {**form_defaults(G1_ELECTRIC_FW), **changes}


def test_a_quick_run_streams_steps_stages_and_done(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        start = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick"})
        assert start.status_code == 202 and start.json()["clarification"] is None
        events = job_events(client, start.json()["job_id"])
    kinds = [k for k, _ in events]
    assert kinds[:2] == ["queued", "started"] and kinds[-1] == "done"
    steps = [d for k, d in events if k == "step"]
    assert steps[0]["step_id"] == "size" and {s["total"] for s in steps} == {4}
    stages = [d["name"] for k, d in events if k == "stage"]
    assert stages[0] == "requirements.json" and "sizing.json" in stages
    done = events[-1][1]
    assert done["status"] in ("converged", "not_converged")
    run_dir = tmp_path / "outputs" / done["run_id"]
    assert json.loads((run_dir / "origin.json").read_text()) == {"kind": "form", "parent_run_id": None}


def test_reconnect_replays_from_the_start(tmp_path, catalog):  # Review Focus 5
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = _start(client)
        first = [e for e in job_events(client, job_id) if e[0] != "clock"]  # a clock reading is not part of the log
        assert first == [e for e in job_events(client, job_id) if e[0] != "clock"]
        ids = [_ids(client, job_id) for _ in range(2)]
    assert ids[0] == ids[1] == list(range(len(ids[0])))  # same ids, contiguous: a clock never takes one


def _ids(client, job_id: str) -> list[int]:
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        return [int(line[len("id: "):]) for line in response.iter_lines() if line.startswith("id: ")]


def test_parse_notes_and_origin_travel_with_the_run(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = _start(client, parse_notes=["Cruise speed assumed."], source="description")
        run_id = job_events(client, job_id)[-1][1]["run_id"]
    run_dir = tmp_path / "outputs" / run_id
    assert json.loads((run_dir / "run_summary.json").read_text())["assumption_notes"] == ["Cruise speed assumed."]
    assert json.loads((run_dir / "origin.json").read_text())["kind"] == "description"


def test_invalid_sheet_values_are_422_with_form_labels(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(endurance_hours=99.0), "depth": "quick"})
    assert response.status_code == 422
    assert response.json()["field_errors"][0].startswith(FIELD_LABELS["endurance_hours"])


def test_a_non_number_hand_launch_limit_is_422_not_500(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(hand_launch_max_mtow_kg="heavy"),
                                                  "depth": "quick"})
    assert response.status_code == 422
    assert response.json()["field_errors"][0].startswith(FIELD_LABELS["hand_launch_max_mtow_kg"])


def test_full_depth_without_openvsp_is_409_before_a_folder_exists(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: False)
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "full"})
    assert (response.status_code, response.json()["error"], response.json()["message"]) == \
        (409, "not_started", DOCKER_HINT)
    assert not any((tmp_path / "outputs").glob("*"))


def test_full_depth_without_sitl_is_409_with_the_sitl_hint(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)
    monkeypatch.setattr(pipeline, "sitl_available", lambda: False)
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "full"})
    assert (response.status_code, response.json()["message"]) == (409, NO_SITL_HINT)


def test_the_runner_gets_the_spec_and_the_steps_match_the_depth(tmp_path, catalog, monkeypatch):
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)
    seen: list[RunSpec] = []
    def runner(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        seen.append(spec)
        hooks.progress("run_sizing (iteration 0, overrides none)")
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), runner) as client:
        job_id = _start(client, depth="full_no_flight", parse_notes=["[x](http://evil)\nassumed"])
        events = job_events(client, job_id)
    spec = seen[0]
    assert (spec.with_aero_cad, spec.with_sitl) == (True, False)
    assert spec.requirements.mission_name == G1_ELECTRIC_FW.mission_name
    assert spec.parse_notes == ("[x](http://evil)\nassumed",)
    assert [d["total"] for k, d in events if k == "step"] == [5]


def test_hostile_text_round_trips_verbatim_through_parse_run_list_and_detail(tmp_path, catalog, monkeypatch):
    # The API returns text verbatim; every client renders strings as text nodes (spec decision 12).
    name = "Recon [north] <A> \\ *x*"
    note = "Ambiguity noted by the parser: [y](http://e) <b>z</b> \\ *w*"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    draft = SRS_DRAFT.model_copy(update={"mission_name": name, "ambiguities": ["[y](http://e) <b>z</b> \\ *w*"]})
    monkeypatch.setattr(agent_service, "make_llm", lambda: ScriptedLLM(draft=draft))
    with api_client(api_settings(tmp_path, catalog)) as client:
        parsed = client.post("/api/parse", json={"text": SRS_PROMPT}).json()
        assert parsed["fields"]["mission_name"] == name and note in parsed["notes"]
        monkeypatch.setattr(agent_service, "make_llm", lambda: None)  # the design itself runs without an LLM
        job_id = _start(client, requirements=_sheet(mission_name=parsed["fields"]["mission_name"]),
                        parse_notes=[note], source="description")
        run_id = job_events(client, job_id)[-1][1]["run_id"]
        listed = client.get("/api/runs").json()["items"]
        detail = client.get(f"/api/runs/{run_id}").json()
    assert [item["mission_name"] for item in listed if item["run_id"] == run_id] == [name]
    assert detail["record"]["requirements"]["mission_name"] == name
    assert detail["record"]["assumptions"] == [note] and detail["texts"]["assumptions"] == [note]


def test_an_fpv_request_comes_back_as_a_clarification(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": {"airframe_topology": "fpv_quad"}, "depth": "quick"})
    assert response.status_code == 200 and response.json() == {"job_id": None, "clarification": FPV_CLARIFICATION}


def test_too_many_parse_notes_are_422(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        too_many = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                  "parse_notes": ["n"] * (PARSE_NOTES_MAX + 1)})
        too_long = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                  "parse_notes": ["n" * (PARSE_NOTE_MAX_CHARS + 1)]})
    assert (too_many.status_code, too_long.status_code) == (422, 422)


def test_a_bad_parent_run_id_or_extra_key_is_422(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        bad_parent = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                    "parent_run_id": "../etc"})
        extra = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                               "prompt": "a plane"})
    assert (bad_parent.status_code, extra.status_code) == (422, 422)


def test_a_full_queue_is_409_busy(tmp_path, catalog):
    entered, gate = threading.Event(), threading.Event()
    def runner(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), runner) as client:
        try:
            assert client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick"}).status_code == 202
            assert entered.wait(TIMEOUT_S)  # the first job is running, so the next ones wait
            for _ in range(MAX_QUEUED_JOBS):
                assert client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick"}).status_code == 202
            response = client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick"})
        finally:
            gate.set()
    assert (response.status_code, response.json()["error"]) == (409, "busy")


def test_unknown_job_is_404(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.get("/api/jobs/nope/events")
    assert (response.status_code, response.json()["error"]) == (404, "not_found")


def test_unfinished_jobs_are_listed_with_their_mission_name(tmp_path, catalog):
    gate, entered = threading.Event(), threading.Event()
    def blocking(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), blocking) as client:
        assert client.get("/api/jobs").json() == {"jobs": []}
        job_id = _start(client)
        assert entered.wait(TIMEOUT_S)
        assert client.get("/api/jobs").json() == {"jobs": [{"job_id": job_id, "state": "running", "run_id": None,
                                                            "mission_name": G1_ELECTRIC_FW.mission_name}]}
        gate.set()
        job_events(client, job_id)


def test_a_quick_runs_stage_events_carry_cards(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        events = job_events(client, _start(client))
    cards = {d["name"]: d["card"] for k, d in events if k == "stage"}
    assert cards["sizing.json"]["title"] == "Sizing" and cards["requirements.json"] is None


def test_the_jobs_list_keeps_submit_order_and_drops_finished_jobs(tmp_path, catalog):
    gate, entered = threading.Event(), threading.Event()
    def blocking(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), blocking) as client:
        first = _start(client)
        assert entered.wait(TIMEOUT_S)
        second = _start(client)
        listed = client.get("/api/jobs").json()["jobs"]
        assert [(j["job_id"], j["state"]) for j in listed] == [(first, "running"), (second, "queued")]
        assert listed[1]["run_id"] is None
        gate.set()
        job_events(client, first)
        job_events(client, second)
        assert client.get("/api/jobs").json() == {"jobs": []}


def test_a_job_whose_snapshot_says_finished_is_not_listed_even_if_its_state_still_reads_running(
        tmp_path, catalog, monkeypatch):
    gate, entered = threading.Event(), threading.Event()
    def blocking(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        entered.set()
        gate.wait(TIMEOUT_S)
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), blocking) as client:
        job_id = _start(client)
        assert entered.wait(TIMEOUT_S)
        assert [j["job_id"] for j in client.get("/api/jobs").json()["jobs"]] == [job_id]
        monkeypatch.setattr(Job, "unfinished_summary", lambda self: None)  # it finished just after unfinished()
        assert client.app.state.jobs.get(job_id).state == "running"
        assert client.get("/api/jobs").json() == {"jobs": []}
        gate.set()
        job_events(client, job_id)


def _spec_of(client_args, requirements, **extra) -> RunSpec:
    tmp_path, catalog = client_args
    seen: list[RunSpec] = []

    def runner(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        seen.append(spec)
        return AgentRunView("converged", run_id=None)

    with api_client(api_settings(tmp_path, catalog), runner) as client:
        resp = client.post("/api/runs", json={"requirements": requirements, "depth": "quick", **extra})
        assert resp.status_code == 202
        job_events(client, resp.json()["job_id"])
    return seen[0]


def test_a_run_without_payload_model_keeps_the_stated_sensor(tmp_path, catalog):
    sheet = {k: v for k, v in _sheet().items() if k != "payload_model"}
    spec = _spec_of((tmp_path, catalog), {**sheet, "payload_sensor_type": "multispectral"})
    assert spec.requirements.payload_sensor_type == "multispectral"


def test_a_dropped_sensor_travels_as_a_run_note(tmp_path, catalog):
    from src.ui.presenters import SENSOR_DROPPED_NOTE
    sheet = _sheet(payload_model="SIYI ZT30", payload_sensor_type="multispectral")
    spec = _spec_of((tmp_path, catalog), sheet, parse_notes=["kept"])
    assert spec.requirements.payload_sensor_type is None
    assert spec.parse_notes == ("kept", SENSOR_DROPPED_NOTE)


def test_a_sheet_asking_for_the_removed_lidar_runs_unstated_with_a_note(tmp_path, catalog):
    from src.schemas.retired_payloads import LIDAR_REMOVED_NOTE
    sheet = {k: v for k, v in _sheet(payload_sensor_type="lidar").items() if k != "payload_model"}  # a Custom sheet
    spec = _spec_of((tmp_path, catalog), sheet)
    assert (spec.requirements.payload_model, spec.requirements.payload_sensor_type) == ("custom", None)
    assert spec.parse_notes == (LIDAR_REMOVED_NOTE,)


def _kit(**values: Any) -> dict[str, Any]:
    form = kit_form(DEFAULT_FABRICATION)
    return json.loads(form.model_copy(update={"values": {**form.values, **values}}).model_dump_json(by_alias=True))


def test_kit_settings_reach_the_run(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = _start(client, kit=_kit(bed_width_m=500.0))
        run_id = job_events(client, job_id)[-1][1]["run_id"]
    recorded = json.loads((tmp_path / "outputs" / run_id / "fabrication.json").read_text())
    assert recorded["bed_width_m"] == 0.5 and recorded["bed_height_m"] == DEFAULT_FABRICATION.bed_height_m


def test_an_untouched_kit_is_the_default_kit(tmp_path, catalog):
    seen: list[RunSpec] = []
    def runner(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
        seen.append(spec)
        return AgentRunView("converged", run_id=None)
    with api_client(api_settings(tmp_path, catalog), runner) as client:
        job_events(client, _start(client, kit=_kit()))
    assert seen[0].fabrication == DEFAULT_FABRICATION


def test_kit_errors_are_422_in_the_panels_words(tmp_path, catalog):
    kit = _kit()
    kit["sheets"] = [{**row, "Families": row["Families"].replace("rib", "").strip(", ")} for row in kit["sheets"]]
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(endurance_hours=99.0), "depth": "quick",
                                                  "kit": kit})
    body = response.json()
    assert response.status_code == 422 and body["message"] == INVALID_SHEET_MESSAGE
    assert body["field_errors"][0].startswith(FIELD_LABELS["endurance_hours"])
    assert "Laser kit: part family 'rib' must be on exactly one sheet, found 0" in body["field_errors"]


def test_a_kit_and_a_fabrication_together_are_422(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick", "kit": _kit(),
                                                  "fabrication": DEFAULT_FABRICATION.model_dump(mode="json")})
    assert response.status_code == 422
    assert response.json()["message"] == "Send the kit settings as kit or as fabrication, not both."
    assert response.json()["field_errors"] == []


@pytest.mark.parametrize("bad", ["1e999", '"abc"'])
def test_a_non_finite_or_text_kit_number_is_422(tmp_path, catalog, bad):
    raw = json.dumps({"requirements": _sheet(), "depth": "quick", "kit": _kit(bed_width_m=0.0)}).replace(
        '"bed_width_m": 0.0', f'"bed_width_m": {bad}')
    assert f'"bed_width_m": {bad}' in raw
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", content=raw, headers={"content-type": "application/json"})
    assert response.status_code == 422


BLANK_TUBE = {"OD (mm)": None, "ID (mm)": None}


@pytest.mark.parametrize("edits, error", [
    ({"rods": "1" * 501}, "Rod diameters: Use at most 500 characters"),
    ({"dbox": "1" * 501}, "D-box sheets: Use at most 500 characters"),
    ({"tubes": [{"OD (mm)": 6, "ID (mm)": 4}] * 101}, "Tube stock takes at most 100 rows"),
    ({"tubes": [BLANK_TUBE, {"OD (mm)": "6", "ID (mm)": 4}]}, "Tube row 1: OD (mm): Enter a number"),
    ({"sheets": [{"Name": "n" * 201}]}, "Sheet row 1: Name: Use at most 200 characters"),
    ({"values": {"bed_width_m": "abc"}}, "Bed width (mm): Enter a number"),
    ({"values": {"bed_width": 1}}, "unknown setting 'bed_width'"),
])
def test_what_the_kits_shape_refuses_is_said_in_the_panels_words(tmp_path, catalog, edits, error):
    """Rows are counted as every other kit error counts them: without the wholly blank ones."""
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick",
                                                  "kit": {**_kit(), **edits}})
    assert response.status_code == 422 and response.json()["field_errors"] == [f"Laser kit: {error}"]


def test_a_kit_that_is_no_kit_is_422_in_words(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        for kit in ("x", {**_kit(), "extra": 1}, {**_kit(), "tubes": ["x"]}, {**_kit(), "tubes": 3}):
            response = client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick", "kit": kit})
            assert response.status_code == 422
            assert all(e.startswith("Laser kit: ") for e in response.json()["field_errors"])


def test_an_overflowing_kit_value_is_422(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        response = client.post("/api/runs", json={"requirements": _sheet(), "depth": "quick",
                                                  "kit": _kit(sigma_allow_pa=1e305)})
    assert response.status_code == 422 and response.json()["message"] == INVALID_SHEET_MESSAGE
    assert response.json()["field_errors"][0].endswith(": number is too large")
