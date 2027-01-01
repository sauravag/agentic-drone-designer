"""Shared test fixtures, plus test isolation: no test sees the developer's real LLM keys or
provider/model settings.

The design fixtures (`catalog`, `designs`, `g1_layout`, `g1_kit_inputs`,
`g2_kit_inputs`) are shared by the CAD and
fabrication tests; plain helpers live in `tests/cad_helpers.py`. The LLM-env snapshot is taken at import (before any fixture runs) so the opt-in live test
(tests/test_agent_e2e.py with ISR_FORGE_LIVE_LLM=1) can restore it explicitly.
"""

import contextlib
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Iterator, Optional

import pytest

# Task 13n: the test suite runs every closure sequentially (`src.tools.parallel`), so `pytest -n` does not
# oversubscribe the machine; a test that wants workers sets the variable itself.
os.environ.setdefault("ISR_FORGE_WORKERS", "1")

# First, before any app module: the closure cache takes the code's digest as it imports (tests/build_cache.py).
from tests.build_cache import COLD_OPTION, ClosureDiskCache, cache_from_env, summarise

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_pass import round_pod_reason
from tests.reference_designs import (CASES, DESIGN_KNOBS, KIT_DESIGN_CASES, LEVER_END_KNOBS, saved_kit_design)
from tests.round_pods import round_pods, round_pods_for

if TYPE_CHECKING:  # the kit fixtures need build123d; sizing-only tests must collect without it (M5)
    from src.tools.fabrication.tubes import SparPlan

BUILD_CACHE: Final = pytest.StashKey[Optional[ClosureDiskCache]]()
WORKER_COUNTERS_STASH: Final = pytest.StashKey[list[dict[str, Any]]]()  # the controller's: one entry per worker
WORKER_COUNTERS: Final[str] = "closure_cache_counters"  # the key in a worker's `workeroutput`


# ---------------------------------------------------------------------------- the closures' disk cache ---
def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(COLD_OPTION, action="store_true",
                     help="close every design afresh (no stored closure is read; the new ones are stored)")


def pytest_configure(config: pytest.Config) -> None:
    cache = cache_from_env(cold=config.getoption(COLD_OPTION))
    if cache is not None:
        cache.remove_stale_temporaries()
    config.stash[BUILD_CACHE] = cache


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """The known red tests (`tests/expected_failures.py`) are expected failures, each with its after-merge item; strict
    except the few in NOT_STRICT, which flip with machine load."""
    from tests.expected_failures import EXPECTED_FAILURES, NOT_STRICT, is_whole_suite, missing  # noqa: PLC0415

    for item in items:
        reason = EXPECTED_FAILURES.get(item.nodeid)
        if reason is not None:
            item.add_marker(pytest.mark.xfail(strict=item.nodeid not in NOT_STRICT, reason=reason))
    whole = is_whole_suite(config.args, config.rootpath, config.option.keyword, config.option.markexpr)
    if whole and (gone := missing(item.nodeid for item in items)):
        raise pytest.UsageError(f"tests/expected_failures.py lists tests that were not collected: {', '.join(gone)}")


def pytest_collection_finish(session: pytest.Session) -> None:
    cache = session.config.stash.get(BUILD_CACHE, None)
    if cache is not None:
        cache.install()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    cache = item.config.stash.get(BUILD_CACHE, None)
    if cache is not None:
        cache.call_started()
    try:
        yield
    finally:
        if cache is not None:
            cache.call_ended()


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: Any) -> None:
    """xdist controller: keep each worker's cache counters (the worker hands them over in `workeroutput`)."""
    counters = getattr(node, "workeroutput", {}).get(WORKER_COUNTERS)
    if counters is not None:
        node.config.stash[WORKER_COUNTERS_STASH] = [*node.config.stash.get(WORKER_COUNTERS_STASH, []), counters]


def pytest_sessionfinish(session: pytest.Session) -> None:
    """xdist worker: hand the cache's counters to the controller."""
    cache = session.config.stash.get(BUILD_CACHE, None)
    output = getattr(session.config, "workeroutput", None)
    if cache is not None and output is not None:
        output[WORKER_COUNTERS] = cache.counters()


def pytest_terminal_summary(terminalreporter: Any, config: pytest.Config) -> None:
    cache = config.stash.get(BUILD_CACHE, None)
    workers = config.stash.get(WORKER_COUNTERS_STASH, None)
    counters = workers if workers is not None else ([cache.counters()] if cache is not None else [])
    line = summarise(counters)
    if line is not None:
        terminalreporter.write_line(line, yellow="OFF" in line)


def pytest_unconfigure(config: pytest.Config) -> None:
    cache = config.stash.get(BUILD_CACHE, None)
    if cache is not None:
        cache.uninstall()


LLM_ENV_VARS: Final[tuple[str, ...]] = ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "ISR_FORGE_LLM_PROVIDER",
                                        "ISR_FORGE_MODEL", "ISR_FORGE_LLM_BASE_URL", "ISR_FORGE_LLM_API_KEY")
LIVE_LLM_ENV: Final[dict[str, str]] = {k: os.environ[k] for k in LLM_ENV_VARS if os.environ.get(k)}


@pytest.fixture(autouse=True)
def _no_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LLM_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def clear_memos() -> None:
    """Every memo whose key leaves out module constants or internals a test may patch: the wing spar choice, the
    closure's kept kits, the leaf search, the rib outlines and the wing ribs (with the root profiles). Only modules
    already loaded: sizing-only tests must not import the CAD stack (M5)."""
    choice = sys.modules.get("src.tools.fabrication.spar_choice")
    if choice is not None:
        choice.clear_spar_choice_cache()
    kits = sys.modules.get("src.tools.fabrication.closure_kit")  # a test may patch what a cached kit was built with
    if kits is not None:
        kits._kept_choice.cache_clear()
    gear = sys.modules.get("src.tools.gear")  # `_leafed` memoises on its inputs, not the module constants a test patches
    if gear is not None:
        gear._leafed.cache_clear()
    outlines = sys.modules.get("src.tools.fabrication.rib_outline")  # Task 13n: outlines reused by value
    if outlines is not None:
        outlines.clear_outline_cache()
    ribs = sys.modules.get("src.tools.fabrication.wing_parts")
    if ribs is not None:
        ribs.clear_wing_rib_cache()


@pytest.fixture(autouse=True)
def _fresh_spar_choice_cache() -> Iterator[None]:
    """Re-review N2: no test sees a memo an earlier test filled (a monkeypatched chain would otherwise be skipped), and
    none leaves one behind that it filled with something patched (review of the 13n fix round, M3): cleared before and
    after each test."""
    clear_memos()
    yield
    clear_memos()


@pytest.fixture(autouse=True, scope="module")
def _round_pods_where_they_are_the_subject(request: pytest.FixtureRequest) -> Iterator[None]:
    with round_pods_for(request.module.__name__.rsplit(".", 1)[-1]):
        yield


@contextlib.contextmanager
def main_module_kept() -> Iterator[None]:
    """Streamlit's AppTest leaves its temporary script as `__main__`, and a spawned pool worker re-runs the main script:
    left in place, every worker a later test starts dies on it."""
    main_module = sys.modules["__main__"]
    try:
        yield
    finally:
        sys.modules["__main__"] = main_module


@pytest.fixture(autouse=True)
def _main_module_given_back() -> Iterator[None]:
    with main_module_kept():
        yield


# ---------------------------------------------------------------------------- shared design fixtures ---
@pytest.fixture(scope="module")
def catalog(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "cots_catalog.db")


@pytest.fixture(scope="session")
def kit_closure_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One catalogue for the tests that close the kit references (`size_as_built` caches on the DB path), so the
    reference agreement closes each reference once per session (Tasks 12-13 review M5)."""
    return seed_database(tmp_path_factory.mktemp("kit_closure_db") / "catalog.db")


Designs = dict[str, tuple[SizingOutput, SelectedBOM]]


def _sized_designs(catalog: Path, knobs: dict[str, dict[str, float]], on_round: bool,
                   kept: Optional[Designs] = None) -> Designs:
    """The references sized with `knobs`; `on_round`: every one on the round pod. `kept`: designs already sized the
    same way, taken over where the pod rule gives the round pod anyway (the same sizing to the last digit)."""
    out: Designs = {}
    for key, req in CASES.items():
        if kept is not None and round_pod_reason(req) is not None:
            out[key] = kept[key]
            continue
        with round_pods() if on_round else contextlib.nullcontext():
            sizing: SizingOutput = size_aircraft(req, knobs.get(key))
        out[key] = (sizing, select_bom(catalog, component_needs(sizing, req)))
    return out


@pytest.fixture(scope="module")
def round_designs(catalog: Path) -> Designs:
    """The references, all on round pods (`round_pods`): for the tests of the round pod's code."""
    return _sized_designs(catalog, DESIGN_KNOBS, True)


@pytest.fixture(scope="module")
def designs(catalog: Path, round_designs: Designs) -> Designs:
    """The references as a user gets them: g1 on a flat pod (Task 13a), g1_epp_hand on a flat pointed one (the
    hand-launched flat pod plan's Task 1, 2026-12-31), the rest on round ones."""
    return _sized_designs(catalog, DESIGN_KNOBS, False, round_designs)


def _at_lever_ends(catalog: Path, base: Designs, on_round: bool) -> Designs:
    lever = _sized_designs(catalog, LEVER_END_KNOBS, on_round)
    return {**base, **{key: lever[key] for key in LEVER_END_KNOBS}}


@pytest.fixture(scope="module")
def lever_end_designs(catalog: Path, designs: Designs) -> Designs:
    """`designs` with g1 and g1_hand sized at their capacity levers' ends (`LEVER_END_KNOBS`), where their kits build
    under the V_C gust (Task 17 group (d)); for the tests that need those kits."""
    return _at_lever_ends(catalog, designs, False)


@pytest.fixture(scope="module")
def round_lever_end_designs(catalog: Path, round_designs: Designs) -> Designs:
    """`lever_end_designs` all on round pods."""
    return _at_lever_ends(catalog, round_designs, True)


@pytest.fixture(scope="module")
def kit_designs(round_designs: Designs) -> Designs:
    """The designs the kit / CAD-packing / fabrication tests of the round pod's kit build (flat kits: `pod_fixtures`):
    the reference designs on round pods, with the ones whose kit the
    matched propulsion refuses (g1, g2, g2_vtail, g1_hand) replaced by their saved pre-matching records, which still
    build one (tests/data/kit_designs/README.txt). The refusals themselves are pinned in test_fabrication_kit."""
    saved = {case: saved_kit_design(case)[1:] for case in KIT_DESIGN_CASES}
    # Task 16 (the round kit retired, 2026-12-29): g1 is the flat g1 as the closure builds it (tests/data/closed_designs),
    # so the kit tests of a rule that still exists run on the flat kit; the saved round records build no kit any more
    from tests.pod_fixtures import closed_design  # noqa: PLC0415  (the CAD stack)
    return {**round_designs, **saved, "g1": closed_design("g1")}


@pytest.fixture()
def g1_layout() -> AircraftLayout:
    """Saved g1's own layout (its record's root, x1.00): the layout-only rows compare the plain section; master merge:
    `kit_designs["g1"]` is saved g1 at root x1.06 (its kit), whose blended root rib is thicker."""
    return layout_from_sizing(saved_kit_design("g1")[1])


KitInputs = tuple[AircraftLayout, AirfoilShape, "SparPlan", FabricationSettings]


def _kit_inputs(designs: dict, case: str, strict_pin: bool = True,
                settings: FabricationSettings = DEFAULT_FABRICATION) -> KitInputs:
    """(layout, airfoil, spar plan, settings) for a reference design, so `wing_ribs(*inputs)` works. The CAD-stack
    imports live here, not at module level (M5). `strict_pin` as `stiffened_spar_plan`."""
    from src.tools.fabrication.build_kit import stiffened_spar_plan
    from tests.cad_helpers import _fitted_layout

    sizing, bom = designs[case]
    layout = _fitted_layout(sizing, bom)
    airfoil = load_airfoil(layout.airfoil)
    spar = stiffened_spar_plan(sizing, layout, airfoil, settings, strict_pin=strict_pin)  # as build_kit
    return layout, airfoil, spar, settings


@pytest.fixture(scope="module")
def g1_kit_inputs(kit_designs: dict) -> KitInputs:
    return _kit_inputs(kit_designs, "g1")


@pytest.fixture(scope="module")
def g2_kit_inputs(kit_designs: dict) -> KitInputs:
    """Task 7 (K-40..K-42): saved g2's kit is refused at its root doubler (no anti-rotation pin station passes the
    sourced e/d; tests/test_fabrication_kit.py pins the reason). Its spar, booms, tail and D-box stay under test with
    the pin at its best, refused, station (`strict_pin=False`); a test that cuts its root doubler or wing-box plates
    asserts the refusal instead."""
    return _kit_inputs(kit_designs, "g2", strict_pin=False)


@pytest.fixture(scope="module")
def g1_hand_kit_inputs(kit_designs: dict) -> KitInputs:
    """Saved g1_hand: Task 7 moved the kit tests that need a built D-box wing here (g2's kit refuses at WR-01)."""
    return _kit_inputs(kit_designs, "g1_hand")


@pytest.fixture(scope="module")
def dbox_stand_in_designs(kit_designs: dict) -> dict[str, tuple[SizingOutput, SelectedBOM]]:
    """`kit_designs`: the D-box stand-in runs on g1's flat kit since Task 16 (it was saved g1_hand_custom's round kit,
    on which its shear factors were calibrated; on g1's wing they give a 2 mm D-box)."""
    return kit_designs


@pytest.fixture(scope="module")
def dbox_stand_in_kit_inputs(dbox_stand_in_designs: dict) -> KitInputs:
    """Saved g1_hand_custom with `cad_helpers.DBOX_STAND_IN_SETTINGS` (Task 17 group (d)): a D-box wing for the D-box
    tests, which no reference design needs under the V_C gust any more."""
    from tests.cad_helpers import DBOX_STAND_IN_SETTINGS

    return _kit_inputs(dbox_stand_in_designs, "g1", settings=DBOX_STAND_IN_SETTINGS)


@pytest.fixture(scope="module")
def dbox_3mm_stand_in_designs() -> dict[str, tuple[SizingOutput, SelectedBOM]]:
    """{"g1_hand_flat": the synthetic flat g1_hand (`pod_fixtures`: its pinned inputs on its flat pod with the joint its
    kit settles, at its balanced station)}: the one flat wing the 3 mm D-box stand-in takes to the 3 mm sheet (Task 17a;
    `cad_helpers.DBOX_3MM_STAND_IN_SHEAR_MODULUS_FACTOR`). The app builds g1_hand no kit; this exercises the rule."""
    from tests.pod_fixtures import FLAT_CASES, closed_design, flat_design  # noqa: PLC0415

    closed, bom = closed_design("g1_hand")
    case = FLAT_CASES["g1_hand"]
    return {"g1_hand_flat": (flat_design(closed, bom, case.pod, case.balanced), bom)}


@pytest.fixture(scope="module")
def dbox_3mm_stand_in_kit_inputs(dbox_3mm_stand_in_designs: dict) -> KitInputs:
    """(layout, airfoil, spar plan, settings) of `dbox_3mm_stand_in_designs["g1_hand_flat"]` with
    `cad_helpers.DBOX_3MM_STAND_IN_SETTINGS`: the ladder's 3 mm sheet (K-32's nesting row)."""
    from src.tools.fabrication.build_kit import stiffened_spar_plan  # noqa: PLC0415
    from tests.cad_helpers import DBOX_3MM_STAND_IN_SETTINGS  # noqa: PLC0415
    from tests.pod_fixtures import FLAT_CASES, flat_layout  # noqa: PLC0415

    sizing, bom = dbox_3mm_stand_in_designs["g1_hand_flat"]
    layout = flat_layout(sizing, bom, FLAT_CASES["g1_hand"].balanced)
    airfoil = load_airfoil(layout.airfoil)
    return layout, airfoil, stiffened_spar_plan(sizing, layout, airfoil, DBOX_3MM_STAND_IN_SETTINGS), \
        DBOX_3MM_STAND_IN_SETTINGS


@pytest.fixture(scope="module")
def g1_lever_end_kit_inputs(round_lever_end_designs: dict) -> KitInputs:
    """g1 at its capacity levers' end (`LEVER_END_KNOBS`, Task 17 group (d)), on the round pod, as `kit_designs`."""
    return _kit_inputs(round_lever_end_designs, "g1")


@pytest.fixture(scope="module")
def vtail_hand(designs: Designs) -> tuple[SizingOutput, SelectedBOM]:
    """The hand-launched V-tail pusher (g1_epp_hand: EPP wing, flat pointed pod since 2026-12-31, at its gust rating)
    with its matched BOM.
    Task 13g: it took over the V-tail pusher tests of the retired wheeled g1_vtail (a V-tail pusher has no wheels)."""
    return designs["g1_epp_hand"]


@pytest.fixture(scope="module")
def vtail_g2(kit_designs: dict) -> tuple[SizingOutput, SelectedBOM]:
    """The G2 mission (quadplane) as a single-boom V-tail pusher: its saved pre-matching record (kit_designs)."""
    return kit_designs["g2_vtail"]


@pytest.fixture(scope="module")
def vtail_hand_sizing(vtail_hand: tuple[SizingOutput, SelectedBOM]) -> SizingOutput:
    return vtail_hand[0]


@pytest.fixture()
def no_kit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force the shell-model fallback (as if the kit could not be built)."""
    from src.tools.aero_cad import cad_packer
    from src.tools.fabrication.kit import KitUnavailable

    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise KitUnavailable("forced by the test")
    monkeypatch.setattr(cad_packer, "build_kit", unavailable)


@pytest.fixture(scope="module")
def packed(kit_designs: dict, tmp_path_factory: pytest.TempPathFactory):
    """Pack a reference design once per module (the kit is rebuilt inside every pack)."""
    from src.tools.aero_cad import cad_packer
    from tests.cad_helpers import _pack

    cache: dict[str, cad_packer.PackingResult] = {}

    def get(case: str) -> cad_packer.PackingResult:
        if case not in cache:
            cache[case] = _pack(kit_designs, case, tmp_path_factory.mktemp(f"pack_{case}"))
        return cache[case]
    return get


@pytest.fixture(scope="module")
def g1_kit(kit_designs, g1_kit_inputs):
    from tests.cad_helpers import _build

    return _build(kit_designs, g1_kit_inputs, "g1")


@pytest.fixture(scope="module")
def g1_hand_kit(kit_designs, g1_hand_kit_inputs):
    """Saved g1_hand: a built kit with the D-box (Task 7: the D-box kit tests moved here from g2)."""
    from tests.cad_helpers import _build

    return _build(kit_designs, g1_hand_kit_inputs, "g1_hand")
@pytest.fixture(scope="module")
def quick_run(tmp_path_factory: pytest.TempPathFactory, catalog: Path) -> Iterator[tuple[Any, str, Path]]:
    """One quick G1 run through the API; yields (client, run_id, run_dir) with the client still open.

    fastapi is the optional `api` extra and the Docker image does not install it, so its imports stay inside the
    fixture: a top-level import here would break collection of every test session without the extra."""
    pytest.importorskip("fastapi")
    from tests.reference_designs import G1_ELECTRIC_FW
    from src.ui.presenters import form_defaults
    from tests.api_helpers import api_client, api_settings, job_events

    root = tmp_path_factory.mktemp("detail")
    with api_client(api_settings(root, catalog)) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                "depth": "quick"}).json()["job_id"]
        kind, done = job_events(client, job_id)[-1]
        assert kind == "done"
        yield client, done["run_id"], root / "outputs" / done["run_id"]


@pytest.fixture(scope="module")
def quick_view(quick_run: tuple[Any, str, Path]) -> Any:
    """The `AgentRunView` of the quick G1 run."""
    from src.ui.run_folder import load_run_view

    return load_run_view(quick_run[2])
