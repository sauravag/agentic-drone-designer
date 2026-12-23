"""K-36 wing-root choice, fix round 1 (rulings L-6, L-7; review M2, M3, M7, M10): the pod search and the kit pick the
same root, the chain the choice runs includes the root doubler and the wing-box plates, a legacy design keeps its pod
floor, the choice is memoised, and the lift booms' keep-outs are the ones the kit's ribs clear."""

import tempfile
import traceback
from collections import OrderedDict
from pathlib import Path
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import boom_parts, kit_pod, spar_choice
from src.tools.fabrication.build_kit import stiffened_spar_plan
from src.tools.fabrication.spar_choice import clear_spar_choice_cache, wing_spar_choice
from src.tools.fabrication.tubes import InsertionRefusal, KitUnavailable
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_shape import PodShape
from tests.cad_helpers import _fitted_layout
from tests.reference_designs import (G1_CUSTOM_PAYLOAD, KIT_VARIANT_KNOBS, KIT_VARIANTS, LEVER_END_KNOBS,
                                     saved_kit_design)
from tests.test_lightest_stock import MARGINAL_CRUISE_MS, NARROW_HEAVY_STOCK

S = DEFAULT_FABRICATION
POD_STATIONS = (0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55)  # the review's P1 range around the default 0.30


@pytest.fixture(autouse=True)
def _fresh_choice_cache():
    clear_spar_choice_cache()
    yield
    clear_spar_choice_cache()


@pytest.fixture(scope="module")
def g1_kit() -> tuple[Any, Any, float]:
    """The g1_kit variant (the WR-01 case K-36 targets): sizing, BOM and the kit pod's diameter. Master merge: at its
    building root step (`KIT_VARIANT_KNOBS`, x1.09), as the golden builds it: on the Raptor under the V_C gust no
    station builds its wing at x1.00 (merge-logs/g1-kit-variant-probe.log)."""
    req = KIT_VARIANTS["g1_kit"]
    sizing = size_aircraft(req, KIT_VARIANT_KNOBS["g1_kit"])
    with tempfile.TemporaryDirectory() as tmp:
        bom = select_bom(seed_database(Path(tmp) / "cots_catalog.db"), component_needs(sizing, req))
    return sizing, bom, kit_pod.kit_pod(sizing, bom, S).pod.width_m


def _root_od(spar: Any) -> float:
    return spar.segments[0].tube.od_m


# --------------------------------------------------------------------------------------- L-6 (I1) ---
def test_the_pod_search_and_the_kit_pick_the_same_root_for_g1_kit(g1_kit: tuple) -> None:
    """At every pod station where the strict kit builds a wing spar, the pod search's (lenient) choice is the kit's
    root and socket. Final review M7: at least one station must build, or the check would pass on nothing."""
    sizing, bom, diameter = g1_kit
    built: list[float] = []
    for station in POD_STATIONS:
        layout = layout_from_sizing(sizing, station,
                                    PodShape.round_pod(diameter,
                                                       components.required_fuselage_length_m(sizing, bom, diameter)))
        airfoil = load_airfoil(layout.airfoil)
        try:
            kit = wing_spar_choice(sizing, layout, airfoil, S)  # strict, as build_kit
        except KitUnavailable:
            continue  # the kit builds no wing spar at this station
        pod = wing_spar_choice(sizing, layout, airfoil, S, strict_pin=False)  # as the pod search's floor
        assert (pod.segments[0].tube, pod.socket) == (kit.segments[0].tube, kit.socket), station
        built.append(station)
    assert built, "no pod station builds a wing spar: the parity check would check nothing"


# ------------------------------------------------------------------------------------------- L-7 ---
def _marginal_g1(kit_designs: dict) -> tuple[Any, Any, Any]:
    """Saved g1's 2026-11-25 record (1.0 kg Custom payload), the geometry the narrow-heavy stock's margin was probed
    on (test_lightest_stock); saved g1 carries the Raptor since Task 11c."""
    sizing, bom = saved_kit_design("g1_custom")[1:]
    sizing = sizing.model_copy(update={"v_cruise_ms": MARGINAL_CRUISE_MS})
    layout = _fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


@pytest.fixture(scope="module")
def lever_end_g1() -> tuple[Any, Any, Any]:
    """Task 17 group (d): under the V_C gust saved g1 builds no root on NARROW_HEAVY_STOCK (the 13 mm tube needs
    x1.10-1.13 at y = 0.104 m), so the root-choice mechanics that need one buildable choice, or every root tried,
    run on g1 at its capacity levers' end (root x1.06, `LEVER_END_KNOBS`): it builds the 16x14 root, and on that
    stock tries 15x13 first (refused at its socket) (task17-logs/d/root-choice-probe.log). Master merge: that g1 flew
    the 1.0 kg Custom payload; on the Raptor (payload placement Task 11c) g1 at x1.06 builds no root on that stock
    ("no stock tube fits the wing at y = 0.544 m"), so it is the Custom G1 mission (`G1_CUSTOM_PAYLOAD`) at x1.06."""
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD, LEVER_END_KNOBS["g1"])
    with tempfile.TemporaryDirectory() as tmp:
        bom = select_bom(seed_database(Path(tmp) / "cots_catalog.db"), component_needs(sizing, G1_CUSTOM_PAYLOAD))
    layout = _fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


def _refusing_for(od_m: float, real: Any, message: str) -> Any:
    def check(layout: Any, spar: Any, *args: Any, **kwargs: Any) -> Any:
        if abs(spar.segments[0].tube.od_m - od_m) < 1e-9:
            raise KitUnavailable(message)
        return real(layout, spar, *args, **kwargs)
    return check


# Injected-refusal stand-ins (Task 17 group (d), coordinator ruling): under the V_C gust no design builds two roots
# with the first refused on the plates or the doubler. Saved g1 builds no root on NARROW_HEAVY_STOCK (the 13 mm tube
# needs x1.10-1.13 at y = 0.104 m); g1 at its levers' end builds only 16x14, on that stock and the default one, and
# custom narrow-heavy tubes fail outboard or at the socket; g1_hand's next root is refused on the overwrap gap
# (task17-logs/d/root-choice-probe*.log, root-choice-custom-probe.log). On a pod 4 mm wider than its kit pod (238 mm,
# not 234 mm) saved g1_hand builds the kit on its 24x20 root and, with that refused, the spar choice selects its
# 28x24 root (d/two-roots-probe.log; the kit build of 28x24 at 238 mm was not probed), so the fallback is tested
# there: the refusal is injected on the first root only.
TWO_ROOT_POD_EXTRA_M = 0.004
FIRST_ROOT_OD_M, NEXT_ROOT_OD_M = 0.024, 0.028


@pytest.fixture(scope="module")
def two_root_g1_hand() -> tuple[Any, Any, Any]:
    # master merge: the old saved g1_hand record (g1_hand_custom since payload placement Task 11c), the stand-in's
    sizing, bom = saved_kit_design("g1_hand_custom")[1:]
    diameter = kit_pod.kit_pod(sizing, bom, S).pod.width_m + TWO_ROOT_POD_EXTRA_M
    layout = layout_from_sizing(sizing, 0.30,
                                PodShape.round_pod(diameter,
                                                   components.required_fuselage_length_m(sizing, bom, diameter)))
    return sizing, layout, load_airfoil(layout.airfoil)


def test_a_root_whose_wing_box_plates_refuse_gives_way_to_the_next(two_root_g1_hand: tuple,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected-refusal stand-in (see TWO_ROOT_POD_EXTRA_M): the plates refuse only the first root."""
    sizing, layout, airfoil = two_root_g1_hand
    assert _root_od(stiffened_spar_plan(sizing, layout, airfoil, S)) == FIRST_ROOT_OD_M
    clear_spar_choice_cache()
    monkeypatch.setattr(spar_choice, "fuselage_parts",
                        _refusing_for(FIRST_ROOT_OD_M, spar_choice.fuselage_parts, "WM-R: no room (test)"))
    assert _root_od(stiffened_spar_plan(sizing, layout, airfoil, S)) == NEXT_ROOT_OD_M


def test_a_root_whose_root_doubler_refuses_gives_way_to_the_next(two_root_g1_hand: tuple,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected-refusal stand-in (see TWO_ROOT_POD_EXTRA_M): the root doubler refuses only the first root."""
    sizing, layout, airfoil = two_root_g1_hand
    clear_spar_choice_cache()
    assert _root_od(stiffened_spar_plan(sizing, layout, airfoil, S)) == FIRST_ROOT_OD_M  # chosen before the refusal
    clear_spar_choice_cache()  # the choice is memoised: drop it so the injected refusal is seen
    monkeypatch.setattr(spar_choice, "root_doubler",
                        _refusing_for(FIRST_ROOT_OD_M, spar_choice.root_doubler, "WR-01: a hole breaks out (test)"))
    assert _root_od(stiffened_spar_plan(sizing, layout, airfoil, S)) == NEXT_ROOT_OD_M


def test_when_every_root_refuses_the_refusal_names_each(lever_end_g1: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, layout, airfoil = lever_end_g1

    def refuse(layout: Any, spar: Any, *args: Any, **kwargs: Any) -> Any:
        raise KitUnavailable(f"WM-R: no room for the {_root_od(spar) * 1e3:.0f} mm socket (test)")
    monkeypatch.setattr(spar_choice, "fuselage_parts", refuse)
    with pytest.raises(KitUnavailable) as caught:
        stiffened_spar_plan(sizing, layout, airfoil, NARROW_HEAVY_STOCK)
    message = str(caught.value)
    # Task 17 (lever-end g1): the OD-first 15x13 root is refused at its socket before the plates, the 16x14 at the
    # plates; was "WM-R: no room for the 13 mm socket" / "14x12 mm: …" on saved g1
    assert message.startswith("no stock tube can sleeve the 15 mm spar tube as a fuselage socket")
    assert "16x14 mm: WM-R: no room for the 16 mm socket (test)" in message


# ------------------------------------------------------------------------------------------ M2 ---
def test_a_design_without_a_cruise_speed_keeps_the_strength_plan_floor(kit_designs: dict) -> None:
    sizing, bom = kit_designs["g1"]
    legacy = sizing.model_copy(update={"v_cruise_ms": None})
    diameter = kit_pod.kit_pod(sizing, bom, S).pod.width_m
    assert kit_pod._wing_box_floor_m(legacy, kit_pod.round_pod_for(legacy, bom, diameter), S) is not None


# ------------------------------------------------------------------------------------------ M3 ---
def test_the_wing_spar_choice_is_memoised(lever_end_g1: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, layout, airfoil = lever_end_g1
    first = wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK)

    def no_rebuild(*_: Any, **__: Any) -> Any:
        raise AssertionError("a memoised choice must not run the chain again")
    monkeypatch.setattr(spar_choice, "stiffen_spar", no_rebuild)
    assert wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK) == first


# ---------------------------------------------------------------------------------- M7 and M10 ---
@pytest.fixture(scope="module")
def g2_kit(kit_designs: dict) -> tuple[Any, Any, float]:
    sizing, bom = kit_designs["g2"]
    layout = _fitted_layout(sizing, bom)
    spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), S, strict_pin=False)
    return layout, spar, sizing.vtol_thrust_per_motor_n


def test_the_lift_booms_are_mirrored_and_pick_the_same_tube(g2_kit: tuple) -> None:
    layout, spar, thrust = g2_kit
    right, left = sorted(layout.vtol_booms, key=lambda b: -b.y_m)
    assert right.y_m == pytest.approx(-left.y_m) and right.diameter_m == left.diameter_m
    assert (boom_parts.lift_boom_choice(right, layout, thrust, spar, S)
            == boom_parts.lift_boom_choice(left, layout, thrust, spar, S))


def test_the_kits_ribs_clear_the_chosen_booms_keep_out(g2_kit: tuple) -> None:
    layout, spar, thrust = g2_kit
    keep_out = boom_parts.lift_boom_keep_out(layout, S, thrust, spar)
    assert keep_out and not any(zone.contains(y) for zone in keep_out for y in spar.rib_stations_m[1:])
    _, tubes = boom_parts.boom_parts(layout, spar, S, lift_thrust_n=thrust)
    cut: list[TubeStock] = [t.tube for t in tubes if t.role == "lift_boom"]
    chosen = [boom_parts.lift_boom_choice(b, layout, thrust, spar, S) for b in layout.vtol_booms]
    assert cut == chosen  # the clamps are cut for the tubes whose keep-outs the ribs clear


# ---------------------------------------------------------------------------- re-review N1, N3 ---
def _tb_depth(exc: BaseException) -> int:
    return len(traceback.extract_tb(exc.__traceback__))


def test_a_cached_refusal_does_not_grow_its_traceback(kit_designs: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, layout, airfoil = _marginal_g1(kit_designs)

    def refuse(*_: Any, **__: Any) -> Any:
        raise KitUnavailable("WM-R: no room (test)")
    monkeypatch.setattr(spar_choice, "fuselage_parts", refuse)
    depths = []
    for _ in range(3):
        with pytest.raises(KitUnavailable) as caught:
            wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK)
        depths.append(_tb_depth(caught.value))
    assert depths[1] == depths[2]  # each cache hit raises with a fresh traceback, not an ever-longer one


def test_a_cached_refusal_is_raised_as_a_fresh_copy(kit_designs: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    """Final review minor: the memoised refusal is never raised itself, so its traceback and context are not shared
    between callers; each caller gets an equal copy (same type, args and keyword-only attributes)."""
    sizing, layout, airfoil = _marginal_g1(kit_designs)

    def refuse(*_: Any, **__: Any) -> Any:
        raise InsertionRefusal("WM-R: no room (test)", needed_m=0.1, available_m=0.08)
    monkeypatch.setattr(spar_choice, "fuselage_parts", refuse)
    caught: list[KitUnavailable] = []
    for _ in range(3):
        with pytest.raises(KitUnavailable) as raised:
            wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK)
        caught.append(raised.value)
    assert len({id(c) for c in caught}) == 3  # one instance per raise, including the first (never the cached one)
    assert all(type(c) is type(caught[0]) and c.args == caught[0].args for c in caught)
    assert all(vars(c) == vars(caught[0]) for c in caught)  # keyword-only attributes ride along


def test_a_lenient_ask_caches_its_strict_choice(lever_end_g1: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, layout, airfoil = lever_end_g1
    lenient = wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK, strict_pin=False)

    def no_rebuild(*_: Any, **__: Any) -> Any:
        raise AssertionError("the strict choice a lenient ask made must be served from the memo")
    monkeypatch.setattr(spar_choice, "stiffen_spar", no_rebuild)
    assert wing_spar_choice(sizing, layout, airfoil, NARROW_HEAVY_STOCK) == lenient


# ------------------------------------------------------------------------------------ final review M1 ---
class _LockCheckedCache(OrderedDict):  # type: ignore[type-arg]
    """An OrderedDict that fails when it is read or written without `spar_choice._CHOICE_LOCK` held."""

    def _held(self) -> None:
        assert spar_choice._CHOICE_LOCK.locked(), "the spar choice cache was touched without its lock"

    def __contains__(self, key: object) -> bool:
        self._held()
        return super().__contains__(key)

    def __getitem__(self, key: Any) -> Any:
        self._held()
        return super().__getitem__(key)

    def get(self, key: Any, default: Any = None) -> Any:
        self._held()
        return super().get(key, default)

    def __setitem__(self, key: Any, value: Any) -> None:
        self._held()
        super().__setitem__(key, value)

    def move_to_end(self, key: Any, last: bool = True) -> None:
        self._held()
        super().move_to_end(key, last)

    def popitem(self, last: bool = True) -> Any:
        self._held()
        return super().popitem(last)

    def clear(self) -> None:
        self._held()
        super().clear()


class _Keyed:
    """A stand-in with what the cache key reads (`model_dump_json`, `name`, `coordinates`)."""

    def __init__(self, tag: str) -> None:
        self.tag, self.name, self.coordinates = tag, tag, ()

    def model_dump_json(self) -> str:
        return self.tag


def test_the_spar_choice_cache_is_only_touched_under_its_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Final review M1: Streamlit sessions run on threads, so the memo's get, insert, move_to_end and eviction all run
    under one lock (another thread's eviction between the insert and `move_to_end` raised KeyError)."""
    monkeypatch.setattr(spar_choice, "_CHOICE_CACHE", _LockCheckedCache())
    monkeypatch.setattr(spar_choice, "CHOICE_CACHE_SIZE", 1)  # every new key evicts the last one
    monkeypatch.setattr(spar_choice, "_choose", lambda sizing, *_: f"plan for {sizing.tag}")
    layout, airfoil, settings = _Keyed("layout"), _Keyed("airfoil"), _Keyed("settings")
    for tag in ("a", "b", "a"):
        assert wing_spar_choice(_Keyed(tag), layout, airfoil, settings) == f"plan for {tag}"  # type: ignore[arg-type]
    clear_spar_choice_cache()
