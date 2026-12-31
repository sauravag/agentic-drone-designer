"""Acceptance: a follow-up asked through the API on a reopened run matches the live run, across two restarts, and
"changed from run X" survives a restart. Explore, the follow-up chips and edit-and-rerun too: each live run is kept in
memory, and the API gets a fresh server with nothing but a copy of its folder."""
import copy
import inspect
import json
import math
import shutil
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache, partial
from pathlib import Path
from typing import Any, Callable, Final, Iterator, Mapping, Optional

import pytest

pytest.importorskip("fastapi")

from src.agent import critic, explorer, nodes
from src.agent.design_chat import ChatMessage
from src.agent.explorer import explore_improvement
from src.api.chat_payload import chat_json
from src.api.options_payload import option_cards, options_json
from src.api.rerun_service import DraftRequest, ReviewRequest, draft_json, review
from src.api.suggestions import MAX_REVIEW_CHIPS, suggestions
from src.schemas.assumptions import DesignAssumptions
from src.schemas.changes import ChangeSet
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import CD0_CORRECTION_KEY
from src.schemas.requirements import OperationalRequirements
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.explore_store import write_explored
from src.ui.option_text import is_no_lighter, savings_first
from src.ui.presenters import form_defaults
from src.ui.run_folder import load_run_view
from src.ui.run_lineage import lineage_label_text
from tests.agent_fakes import ScriptedLLM
from tests.api_helpers import api_client, api_settings, copy_run, edit_summary, job_events
from tests.test_design_chat import _checking, _endurance, _final
from tests.test_flight_control import load_design

Q1, Q2 = "What would close it with less mass?", "And at 2.5 h?"
# Each question takes two model calls: one checks a what-if, one answers.
TURN_1 = (_checking(_endurance(3.0)), _final("3 h closes", _endurance(3.0)))
TURN_2 = (_checking(_endurance(2.5)), _final("2.5 h is also worth a look"))


def _post(client, run_id: str, message: str):
    return client.post(f"/api/runs/{run_id}/chat", json={"message": message})


def test_a_follow_up_on_a_reopened_run_matches_the_live_run(tmp_path, catalog, monkeypatch):
    settings = api_settings(tmp_path, catalog)
    live = agent_service.run(settings.outputs_root, catalog, False, False, lambda m: None,
                             requirements=G1_ELECTRIC_FW)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    live_llm, api_llm = (ScriptedLLM(designer_turns=[*TURN_1, *TURN_2]) for _ in range(2))
    monkeypatch.setattr(agent_service, "make_llm", lambda: live_llm)
    first = agent_service.chat(live, (), Q1, catalog)
    second = agent_service.chat(live, (ChatMessage("designer", Q1), first), Q2, catalog)
    monkeypatch.setattr(agent_service, "make_llm", lambda: api_llm)
    with api_client(settings) as client:  # a fresh server: the run exists only on disk
        assert _post(client, live.run_id, Q1).status_code == 200
    with api_client(settings) as client:  # restarted: the first turn comes back from design_chat.json
        second_response = _post(client, live.run_id, Q2)
        assert second_response.status_code == 200
        body = second_response.json()
    assert api_llm.calls == live_llm.calls  # the same briefing, round for round, for both questions
    history = (ChatMessage("designer", Q1), first, ChatMessage("designer", Q2), second)
    assert body["chat"] == chat_json(history, live)


def test_changed_from_survives_a_restart(tmp_path, catalog):
    settings = api_settings(tmp_path, catalog)
    change = ChangeSet.model_validate({"label": "Raise endurance", "requirements": {"endurance_hours": 8.0},
                                       "assumptions": {}, "knobs": {}})
    with api_client(settings) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick",
                                                "source": "description"}).json()["job_id"]
        parent_id = job_events(client, job_id)[-1][1]["run_id"]
        parent_dir = settings.outputs_root / parent_id
        child = copy_run(parent_dir, "20261221T230000Z-child")
        edit_summary(child, lineage={"parent_run_id": parent_id, "change_set": change.model_dump(mode="json"),
                                     "change_source": "manual"})
    with api_client(settings) as client:  # restarted: nothing in memory, the parent is loaded from disk
        items = {item["run_id"]: item for item in client.get("/api/runs").json()["items"]}
        detail = client.get(f"/api/runs/{child.name}").json()
    assert items[parent_id]["change_text"] == "from description"
    assert items[child.name]["change_text"] == lineage_label_text(change.label, parent_id, "manual")
    worded = change_text(change, load_run_view(parent_dir), plain=True)
    assert worded != change.label  # so the page text can only have come from the loaded parent
    assert detail["lineage"] == {"text": f"{worded} (from run {parent_id}, edited)", "parent_run_id": parent_id}
    assert items[child.name]["parent_run_id"] == detail["lineage"]["parent_run_id"] == parent_id


# ------------------------------------------------------------------ explore, chips and re-runs: live = reopened ---
AR: Final[str] = "aspect_ratio"
# Away from the defaults, so a reader that falls back to a default cannot pass; the film's mass moves the sizing too.
KIT: Final = FabricationSettings(bed_width_m=0.5, film_kg_m2=0.0612345678901234)
ASSUMED: Final = DesignAssumptions(battery_reserve_fraction=0.22)
RESULT_FILES: Final[tuple[str, ...]] = ("requirements.json", "assumptions.json", "fabrication.json", "sizing.json",
                                        "bom.json", "cost.json", "critic_log.json")
SUMMARY_FACTS: Final[tuple[str, ...]] = ("status", "lineage", "final_overrides", "propulsion_pinned", "run_stages",
                                         "warnings", "non_default_assumptions")
# What a run_summary.json held in the runs saved before the web UI (2026-11).
OLD_SUMMARY_KEYS: Final[tuple[str, ...]] = ("run_id", "status", "converged", "sitl_passed", "iterations",
                                            "final_overrides", "report", "non_default_assumptions", "explorer_note",
                                            "lineage")


def _change(label: str, knobs: Optional[dict[str, float]] = None, assumptions: Optional[dict[str, float]] = None,
            **requirements: Any) -> dict[str, Any]:
    return {"label": label, "requirements": requirements, "assumptions": assumptions or {}, "knobs": knobs or {}}


def _live_run(root: Path, db: Path, requirements: OperationalRequirements = G1_ELECTRIC_FW) -> AgentRunView:
    return agent_service.run(root, db, False, False, lambda _m: None, requirements=requirements,
                             design_assumptions=ASSUMED, fabrication=KIT)


def _live_rerun(view: AgentRunView, change: ChangeSet, source: Any, root: Path, db: Path,
                kit: FabricationSettings = KIT) -> AgentRunView:
    return agent_service.rerun(view, change, source, root, db, False, False, lambda _m: None, fabrication=kit)


def _simulated_aero(patch: pytest.MonkeyPatch) -> None:
    """A VSPAERO that measures more parasite drag than sizing, and too much induced drag on the first pass only: the
    critic books the measured drag (which pins an "auto" powertrain) and raises the aspect ratio by itself."""
    _req, _sizing, _bom, saved_aero, saved_cad = load_design("g1")
    measured: list[float] = []

    def build_aero_cad(state: Any, ctx: Any) -> dict[str, Any]:
        sizing = state["sizing_results"]
        measured.append(1.5 * sizing.cd0)
        induced = (3.0 if len(measured) == 1 else 1.0) / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
        return {"aero_stability": saved_aero.model_copy(update={"cd0": measured[0], "induced_drag_factor": induced}),
                "cad_artifacts": saved_cad}

    real = critic.evaluate_gates
    patch.setattr(nodes, "build_aero_cad", build_aero_cad)
    patch.setattr(critic, "evaluate_gates", lambda *a, **k: [g for g in real(*a, **k) if g.name == "lift_to_drag"])


@pytest.fixture(scope="module")
def parents(tmp_path_factory: pytest.TempPathFactory, catalog: Path) -> dict[str, AgentRunView]:
    """The live views: a plain run, one with a knob the user approved, one whose knobs the critic moved."""
    root = tmp_path_factory.mktemp("live_parents")
    plain = _live_run(root, catalog)
    approved = _live_rerun(plain, ChangeSet.model_validate(_change("Slimmer", {AR: 14.0})), "chat", root, catalog)
    with pytest.MonkeyPatch.context() as patch:
        _simulated_aero(patch)
        moved = _live_run(root, catalog)
    assert [view.status for view in (plain, approved, moved)] == ["converged"] * 3
    assert plain.sizing_overrides == {} and approved.lineage.change_set.knobs.aspect_ratio == 14.0
    assert moved.sizing_overrides[AR] == 13.8 and moved.sizing_overrides[CD0_CORRECTION_KEY] > 0
    assert (moved.requirements.propulsion_type, moved.propulsion_pinned) == ("auto", "electric")
    return {"plain": plain, "approved": approved, "critic_moved": moved}


@pytest.fixture(scope="module")
def failed_parent(tmp_path_factory: pytest.TempPathFactory, catalog: Path) -> AgentRunView:
    """A live run that cannot close (its mass spirals), with closing and failing options checked by the real search. Two
    of its levers and no wall-clock budget: enough options of both kinds, in a fraction of the time."""
    mission = OperationalRequirements.model_validate({
        **G1_ELECTRIC_FW.model_dump(), "propulsion_type": "electric", "airframe_topology": "quadplane_vtol",
        "payload_model": "custom", "payload_mass_kg": 1.0, "payload_power_w": 15.0, "endurance_hours": 3.0,
        "combat_radius_km": 50.0, "cruise_speed_ms": 25.0, "service_ceiling_m": 1000.0, "max_stall_speed_ms": 10.0})
    levers = {name: explorer.LEVERS[name] for name in ("endurance", "liion_power_cell_max_c_rate")}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(explorer, "LEVERS", levers)
        patch.setattr(nodes, "explore_closure", partial(explorer.explore_closure, time_budget_s=math.inf))
        view = _live_run(tmp_path_factory.mktemp("live_failed"), catalog, mission)
    assert (view.status, view.explorer_mode) == ("not_converged", "closure")
    assert {option["closes"] for option in view.options} == {True, False}
    return view


@contextmanager
def _unhurried_searches() -> Iterator[list[tuple[Any, Any]]]:
    """Explore without its wall-clock budget (a busy machine would cut a search short); yields each search's
    arguments."""
    searches: list[tuple[Any, Any]] = []

    def unhurried(*args: Any, **kwargs: Any) -> Any:
        searches.append((args, kwargs))
        return explore_improvement(*args, time_budget_s=math.inf, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(agent_service, "explore_improvement", unhurried)
        yield searches


@pytest.fixture(scope="module")
def live_explored(parents: dict[str, AgentRunView], catalog: Path) -> Callable[[str], tuple[list[Any], Any]]:
    """What exploring a live parent finds, and the arguments of its search. A search takes long, so each parent is
    searched once and every test gets a copy of the answer."""
    @cache
    def explored(parent: str) -> tuple[list[Any], Any]:
        with _unhurried_searches() as searches:
            found = _as_json([option.to_json() for option in agent_service.explore(parents[parent], catalog)])
        search, = searches
        return found, search

    return lambda parent: (copy.deepcopy(explored(parent)[0]), explored(parent)[1])


def _reopened_at(tmp_path: Path, catalog: Path, live: AgentRunView):
    """Settings of a server whose outputs hold only a copy of the live run's folder."""
    settings = api_settings(tmp_path / "server", catalog)
    settings.outputs_root.mkdir(parents=True)
    shutil.copytree(live.out_dir, settings.outputs_root / live.run_id)
    return settings


def _as_json(value: Any) -> Any:
    return json.loads(json.dumps(value))


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def _detail(client: Any, run_id: str) -> dict[str, Any]:
    return _ok(client.get(f"/api/runs/{run_id}"))


@contextmanager
def _recorded_engine_inputs() -> Iterator[list[dict[str, Any]]]:
    """Everything each run gives the engine, in order; the runs still happen."""
    seen: list[dict[str, Any]] = []
    real = agent_service._run_agent
    signature = inspect.signature(real)

    def spy(*args: Any, **kwargs: Any) -> AgentRunView:
        given = dict(signature.bind(*args, **kwargs).arguments)
        context = given.pop("ctx_args")
        seen.append({**given, **{name: context[name] for name in ("with_aero_cad", "with_sitl", "max_iterations",
                                                                  "db_path")}})
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(agent_service, "_run_agent", spy)
        yield seen


@pytest.fixture
def engine_inputs() -> Iterator[list[dict[str, Any]]]:
    with _recorded_engine_inputs() as seen:
        yield seen


@pytest.fixture(scope="module")
def failed_parents_child(tmp_path_factory: pytest.TempPathFactory, catalog: Path,
                         failed_parent: AgentRunView) -> tuple[AgentRunView, dict[str, Any]]:
    """The live re-run of the failed parent's first closing option, and what it gave the engine."""
    first = next(option for option in failed_parent.options if option["closes"])
    with _recorded_engine_inputs() as seen:
        child = _live_rerun(failed_parent, ChangeSet.model_validate(first["change"]), "option",
                            tmp_path_factory.mktemp("live_child"), catalog)
    given, = seen
    return child, given


@pytest.mark.parametrize("parent", ["plain", "approved", "critic_moved"])
def test_explore_on_a_reopened_run_matches_the_live_run(tmp_path, catalog, parents, live_explored, parent):
    live, (found, live_search) = parents[parent], live_explored(parent)
    cards = option_cards(found, live, saving=True)
    assert cards["cards"] and any(option["kit_closed"] and option["closes"] for option in found)
    before, after = options_json(live, None), options_json(live, found)
    assert [chip["kind"] for chip in suggestions(live, before, None)] == ["explore"]
    assert {chip["kind"] for chip in suggestions(live, after, found)} == {"review"}

    settings = _reopened_at(tmp_path, catalog, live)
    with _unhurried_searches() as searches, api_client(settings) as client:  # a fresh server
        opened = _detail(client, live.run_id)
        assert (opened["options"], opened["suggestions"]) == (before, suggestions(live, before, None))
        explored = _ok(client.post(f"/api/runs/{live.run_id}/explore"))
    with api_client(settings) as client:  # and a third: the answer comes back from explore.json
        reread = _detail(client, live.run_id)
    assert explored["options"]["alternatives"] == cards and explored["warning"] is None
    for answer in (explored, reread):
        assert (answer["options"], answer["suggestions"]) == (after, suggestions(live, after, found))
    api_search, = searches
    assert api_search == live_search and live_search[0][3] == KIT  # the run's knobs, pinned powertrain and kit too


@dataclass(frozen=True)
class Rerun:
    """A re-run as the user makes it on the page, and the change set it must come to on the live run."""
    parent: str
    expected: dict[str, Any]
    source: str = "manual"
    proposal: Optional[dict[str, Any]] = None
    requirements: Mapping[str, Any] = field(default_factory=dict)  # what the user types over the sheet
    assumptions: Mapping[str, Any] = field(default_factory=dict)
    kit: Mapping[str, Any] = field(default_factory=dict)  # in the panel's units
    settings: FabricationSettings = KIT


RERUNS: Final[dict[str, Rerun]] = {
    "manual": Rerun("plain", _change("Endurance (h) 2 → 1.5; Battery reserve 0.22 → 0.25",
                                     assumptions={"battery_reserve_fraction": 0.25}, endurance_hours=1.5),
                    requirements={"endurance_hours": 1.5}, assumptions={"battery_reserve_fraction": 0.25}),
    "kit": Rerun("plain", _change("Kit settings: Bed height (mm) 400 → 300"), kit={"bed_height_m": 300},
                 settings=KIT.model_copy(update={"bed_height_m": 0.3})),
    "chat_knob": Rerun("plain", _change("Slimmer", {AR: 14.0}), "chat", _change("Slimmer", {AR: 14.0})),
    "manual_on_an_approved_knob": Rerun("approved", _change("Endurance (h) 2 → 1.5", {AR: 14.0}, endurance_hours=1.5),
                                        requirements={"endurance_hours": 1.5}),
    "chat_on_an_approved_knob": Rerun("approved", _change("Shorter", {AR: 12.0}, endurance_hours=1.5), "chat",
                                      _change("Shorter", endurance_hours=1.5)),
    "manual_on_critic_moved_knobs": Rerun("critic_moved", _change("Endurance (h) 2 → 1.5", endurance_hours=1.5),
                                          requirements={"endurance_hours": 1.5}),
}


def _draft_body(source: str, proposal: Optional[dict[str, Any]]) -> dict[str, Any]:
    return {"source": source} if proposal is None else {"source": source, "change": proposal}


def _review_body(draft: dict[str, Any], case: Optional[Rerun] = None) -> dict[str, Any]:
    """The draft's sheet as the page posts it back, with what the user typed in `case`."""
    sheet = copy.deepcopy(draft["sheet"])
    requirements, assumptions, kit = (case.requirements, case.assumptions, case.kit) if case else ({}, {}, {})
    return {"source": draft["source"], "original": draft["change"],
            "requirements": {**sheet["requirements"], **requirements},
            "design_assumptions": {**sheet["design_assumptions"], **assumptions},
            "knobs": {knob["key"]: knob["value"] for knob in draft["knobs"]},
            "kit": {**sheet["kit"], "values": {**sheet["kit"]["values"], **kit}}}


def _api_rerun(client: Any, run_id: str, reviewed: dict[str, Any], source: str, **extra: Any) -> str:
    """Run exactly what the review returned; the new run's id."""
    body = {"source": source, "change": reviewed["change"], "kit": reviewed["kit"], **extra}
    events = job_events(client, _ok(client.post(f"/api/runs/{run_id}/rerun", json=body), 202)["job_id"])
    assert events[-1][0] == "done", events[-1]
    return events[-1][1]["run_id"]


def _results(folder: Path) -> dict[str, Any]:
    """The run's results as its files hold them; every file must be there."""
    summary = json.loads((folder / "run_summary.json").read_text())
    return {**{name: json.loads((folder / name).read_text()) for name in RESULT_FILES},
            **{name: summary[name] for name in SUMMARY_FACTS}}


@pytest.mark.parametrize("name", list(RERUNS))
def test_a_rerun_of_a_reopened_run_matches_the_live_run(tmp_path, catalog, parents, engine_inputs, name):
    case = RERUNS[name]
    live, run_id = parents[case.parent], parents[case.parent].run_id
    expected = ChangeSet.model_validate(case.expected)
    live_child = _live_rerun(live, expected, case.source, tmp_path / "live", catalog, case.settings)

    settings = _reopened_at(tmp_path, catalog, live)
    asked = _draft_body(case.source, case.proposal)
    with api_client(settings) as client:  # a fresh server for each step: nothing is carried but what the page holds
        draft = _ok(client.post(f"/api/runs/{run_id}/rerun/draft", json=asked))
    assert draft == _as_json(draft_json(live, DraftRequest.model_validate(asked), False, False))
    sheet = _review_body(draft, case)
    with api_client(settings) as client:
        reviewed = _ok(client.post(f"/api/runs/{run_id}/rerun/review", json=sheet))
    assert reviewed == _as_json(review(live, ReviewRequest.model_validate(sheet)))
    with api_client(settings) as client:
        child_id = _api_rerun(client, run_id, reviewed, case.source)

    given_live, given_api = engine_inputs
    assert given_api == given_live and given_api["lineage"].change_set == expected
    live_results = _results(live_child.out_dir)
    assert live_results != _results(live.out_dir)  # the change did something
    api_results = _results(settings.outputs_root / child_id)
    for key, value in live_results.items():
        assert api_results[key] == value, key
    assert load_run_view(settings.outputs_root / child_id).status == live_child.status


def test_the_alternative_closed_on_the_runs_knobs_reruns_alike_on_a_reopened_run(tmp_path, catalog, parents,
                                                                                 live_explored, engine_inputs):
    """From the chip the page shows after exploring: the approved knob is kept for the alternative explore closed on
    the kit with it, and goes back to the default for one it only ranked."""
    live, (found, _search) = parents["approved"], live_explored("approved")
    settings = _reopened_at(tmp_path, catalog, live)
    with _unhurried_searches(), api_client(settings) as client:
        chips = _ok(client.post(f"/api/runs/{live.run_id}/explore"))["suggestions"]
    write_explored(tmp_path, live.run_id, found)  # the live run explored, in a folder of its own
    explored_live = AgentRunView(**{**vars(live), "out_dir": tmp_path})
    closing = [option for option in savings_first(found) if option["closes"] and not is_no_lighter(option)]
    assert [option["kit_closed"] for option in closing[:2]] == [True, False]
    assert len(chips) == min(len(closing), MAX_REVIEW_CHIPS)
    for chip, option, knob in zip(chips, closing, (14.0, 12.0)):
        proposal = ChangeSet.model_validate(option["change"])
        asked = _draft_body(chip["source"], chip["change"])
        expected = proposal.model_copy(update={"knobs": proposal.knobs.model_copy(update={AR: knob})})
        with api_client(settings) as client:
            draft = _ok(client.post(f"/api/runs/{live.run_id}/rerun/draft", json=asked))
            assert draft == _as_json(draft_json(explored_live, DraftRequest.model_validate(asked), False, False))
            _api_rerun(client, live.run_id, draft["review"], chip["source"])
        _live_rerun(live, expected, "option", tmp_path / "live", catalog)
        given_api, given_live = engine_inputs[-2:]
        assert given_api == given_live and given_live["sizing_overrides"] == {AR: knob}


@pytest.mark.parametrize("summary_keys", ["no_explorer_mode", "as_in_2026_11"])
def test_an_older_run_with_closing_options_reopens_and_reruns_as_the_live_run(
        tmp_path, catalog, failed_parent, failed_parents_child, engine_inputs, summary_keys):
    live, run_id = failed_parent, failed_parent.run_id
    settings = _reopened_at(tmp_path, catalog, live)
    path = settings.outputs_root / run_id / "run_summary.json"
    summary = json.loads(path.read_text())
    dropped = {"explorer_mode"} if summary_keys == "no_explorer_mode" else set(summary) - set(OLD_SUMMARY_KEYS)
    assert "explorer_mode" in summary and dropped
    path.write_text(json.dumps({key: value for key, value in summary.items() if key not in dropped}))

    options = options_json(live, None)
    chips = suggestions(live, options, None)
    assert options["closure"]["cards"] and {chip["kind"] for chip in chips} == {"chat", "review"}
    with api_client(settings) as client:
        opened = _detail(client, run_id)
        assert (opened["options"], opened["suggestions"]) == (options, chips)
        chip = next(chip for chip in chips if chip["kind"] == "review")
        asked = _draft_body(chip["source"], chip["change"])
        draft = _ok(client.post(f"/api/runs/{run_id}/rerun/draft", json=asked))
        live_draft = _as_json(draft_json(live, DraftRequest.model_validate(asked), False, False))
        depth_unknown = "run_stages" in dropped  # then the user is asked for it, and the caption cannot name it
        assert (draft["depth"]["recorded"] is None) is depth_unknown
        if depth_unknown:
            at_depth = " It is as thorough as the original (Quick)."
            assert at_depth in live_draft["review"]["caption"]
            live_draft["depth"] = draft["depth"]
            live_draft["review"]["caption"] = live_draft["review"]["caption"].replace(at_depth, "")
        assert draft == live_draft and draft["review"]["rows"]["rows"]
        assert _ok(client.post(f"/api/runs/{run_id}/rerun/review", json=_review_body(draft))) == draft["review"]
        child_id = _api_rerun(client, run_id, draft["review"], chip["source"],
                              **({"depth": "quick"} if depth_unknown else {}))
    live_child, given_live = failed_parents_child
    given_api, = engine_inputs
    assert given_api == given_live and given_api["fabrication"] == KIT
    assert _results(settings.outputs_root / child_id) == _results(live_child.out_dir)
