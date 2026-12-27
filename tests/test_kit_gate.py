"""The kit pod gate (ruling T4-1, re-review minors): a refusal is identified with its numbers blanked, so a colon-less
message that leads with pod-dependent numbers still settles the pod where only that refusal remains, not at the cap."""

from typing import Callable, Optional

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.fabrication import kit_pod  # noqa: E402
from src.tools.fabrication.kit_gate import PodRefusal  # noqa: E402
from src.tools.fabrication.tubes import OTHER_ROOTS_REFUSED  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402

START_M, CAP_M = 0.10, 0.15
CURED_BELOW_M = 0.12  # below this pod a pod-curable check refuses too


def _any_round_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    """The searches below have no design whose parts could set the pod's length."""
    monkeypatch.setattr(kit_pod, "round_pod_for", lambda _s, _b, d: PodShape.round_pod(d, 1.0))


def _stub_refusal(monkeypatch: pytest.MonkeyPatch, text_of: Callable[..., Optional[str]]) -> None:
    """The round search reads `pod_refusal` (Task 13h: the leg branch's early stop asks whether a pod cures it): the
    stub's text as a refusal a wider pod may cure."""
    def refused(*args: object, **kwargs: object) -> Optional[PodRefusal]:
        text = text_of(*args, **kwargs)
        return None if text is None else PodRefusal(text)
    monkeypatch.setattr(kit_pod, "pod_refusal", refused)


def _fake_refusal(_sizing: object, _bom: object, pod: PodShape, _settings: object, **_: object) -> str:
    """Number-first, colon-less refusals whose numbers change with the pod."""
    d = pod.width_m
    if d < CURED_BELOW_M:
        return f"{d * 1e3:.1f} mm wide plates leave no room for the wing bolt"
    return f"{d * 1e3:.0f} mm pod leaves part FB-1 ({d * 300:.1f} x 40 mm) too long for the bed"


def test_refusal_kind_blanks_the_numbers() -> None:
    a = "part F-03 (120.4 x 33 mm with kerf) does not fit the 600 x 400 mm bed"
    b = "part F-03 (131.9 x 35 mm with kerf) does not fit the 600 x 400 mm bed"
    assert kit_pod.refusal_kind(a) == kit_pod.refusal_kind(b)
    assert kit_pod.refusal_kind(a) != kit_pod.refusal_kind("spar insertion 47 mm is shorter than the 48 mm needed")


def test_a_refusal_with_the_roots_marker_but_no_root_wrapper_keeps_its_whole_lead() -> None:
    """rfind finds no " (the " before the marker: the lead is the text up to the marker, not one character short."""
    bare = "spar insertion 99 mm is short" + OTHER_ROOTS_REFUSED + "36x32 mm: x"
    assert kit_pod.refusal_kind(bare) == "spar insertion # mm is short"
    wrapped = "spar insertion 99 mm is short (the 24x20 mm root" + OTHER_ROOTS_REFUSED + "36x32 mm: x)"
    assert kit_pod.refusal_kind(wrapped) == kit_pod.refusal_kind(bare)


def test_identifiers_stay_distinct_and_signs_do_not_split_a_check() -> None:
    assert (kit_pod.refusal_kind("VR-1: the V-tail root runs into BM-1")
            != kit_pod.refusal_kind("VR-1: the V-tail root runs into BM-2"))  # different parts, different refusals
    assert kit_pod.refusal_kind("F-03U: web 1.2 mm") == "F-03U: web # mm"
    assert (kit_pod.refusal_kind("tray offset -0.012 m beyond the rail")
            == kit_pod.refusal_kind("tray offset 0.012 m beyond the rail"))
    assert kit_pod.refusal_kind("moment 1.5e-3 N·m at 47mm") == kit_pod.refusal_kind("moment 2e-2 N·m at 51mm")


def test_number_first_refusal_settles_the_pod_where_only_it_remains(monkeypatch: pytest.MonkeyPatch) -> None:
    _any_round_pod(monkeypatch)
    _stub_refusal(monkeypatch, _fake_refusal)
    d = kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert CURED_BELOW_M <= d < CURED_BELOW_M * (1 + kit_pod.POD_GROWTH_STEP)  # not grown to the cap


def test_refusal_from_the_start_keeps_the_start_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    _any_round_pod(monkeypatch)
    _stub_refusal(monkeypatch, lambda *_, **__: "342 N from the root torque overloads the pin")
    assert kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION) == START_M  # type: ignore[arg-type]


# ------------------------------------------------------------------- kit-fix Task 14: closure interfaces ---
SIZED_M, ANCHOR_M, BASE_M = 0.15, 0.12, 0.05


def _captured_gate(monkeypatch: pytest.MonkeyPatch) -> list[tuple[float, float]]:
    """Stub the slider fit and record the (start, cap) the kit gate search is given."""
    seen: list[tuple[float, float]] = []
    monkeypatch.setattr(kit_pod.components, "required_fuselage_diameter_m", lambda *_: BASE_M)
    monkeypatch.setattr(kit_pod, "_slider_fit_diameter_m", lambda _s, _b, base, _start, _settings, **_: base)

    def gate(_sizing: object, _bom: object, start: float, cap: float, _settings: object, **_: object) -> float:
        seen.append((start, cap))
        return start

    monkeypatch.setattr(kit_pod, "_kit_gate_diameter_m", gate)
    return seen


def test_the_closure_anchor_sets_the_pod_start_and_its_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    seen = _captured_gate(monkeypatch)
    sizing = SimpleNamespace(dod_group=1, pod=None, fuselage_diameter_m=SIZED_M, fuselage_length_m=1.0)
    _any_round_pod(monkeypatch)
    kit_pod.kit_pod(sizing, None, DEFAULT_FABRICATION, anchor_m=ANCHOR_M)  # type: ignore[arg-type]
    kit_pod.kit_pod(sizing, None, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert seen == [(ANCHOR_M, ANCHOR_M * kit_pod.MAX_POD_GROWTH), (SIZED_M, SIZED_M * kit_pod.MAX_POD_GROWTH)]


def test_the_gate_refusal_is_the_default_station_kit_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.fabrication import kit_gate
    from src.tools.fabrication.kit import KitUnavailable
    from tests.reference_designs import saved_kit_design

    _, sizing, bom = saved_kit_design("g1")

    def refuse(*_: object, **__: object) -> None:
        raise KitUnavailable("WR-01: test refusal")

    monkeypatch.setattr(kit_gate, "default_station_kit", refuse)
    # a pod no other test asks for, so the gate's cache cannot answer for the stub
    unique_pod = PodShape.round_pod(0.1234567, 0.9)
    assert kit_gate.kit_refusal(sizing, bom, unique_pod, DEFAULT_FABRICATION) == "WR-01: test refusal"
    assert kit_gate.kit_eligible(sizing) and not kit_gate.kit_eligible(sizing.model_copy(update={"dod_group": 3}))


# ------------------------------------------------------- Task 18 (pod rule): the multi-root wrapper is not a check ---
# The wording of saved g1 at its default knobs under the V_C gust (task18-logs/trail_probe_head.log): the socket check
# refuses at every pod, but only the widest step's message carries `tubes.all_refused`'s "other roots" wrapper.
SOCKET_ONE_ROOT: str = ("no stock tube can sleeve the 14 mm spar tube as a fuselage socket and carry the 56 N·m "
                        "centreline moment (the 14 mm root carries bonded inserts)")
SOCKET_ALL_ROOTS: str = ("no stock tube can sleeve the 12 mm spar tube as a fuselage socket and carry the 56 N·m "
                         "centreline moment (the 12 mm root carries bonded inserts) (the 12x10 mm root; the other roots "
                         "tried were refused too: 14x12 mm: no stock tube can sleeve the 14 mm spar tube as a fuselage "
                         "socket and carry the 56 N·m centreline moment (the 14 mm root carries bonded inserts))")
SOCKET_FROM_M = 0.11  # below this pod an insertion check refuses first


def test_the_other_roots_wrapper_does_not_make_the_same_check_a_different_refusal() -> None:
    assert kit_pod.refusal_kind(SOCKET_ALL_ROOTS) == kit_pod.refusal_kind(SOCKET_ONE_ROOT)
    assert kit_pod.refusal_kind(SOCKET_ALL_ROOTS) != kit_pod.refusal_kind(
        "no stock tube fits the wing at y = 0.059 m (the bonded insert in the 12 mm tube needs 60.6 mm of bond; 59.4 "
        "mm is available)")


def test_the_pod_settles_where_the_socket_check_starts_not_where_its_wording_changes(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def refusal(_sizing: object, _bom: object, pod: PodShape, _settings: object, **_: object) -> str:
        d = pod.width_m
        if d < SOCKET_FROM_M:
            return "no stock tube fits the wing at y = 0.059 m (the bonded insert needs 60.6 mm of bond)"
        return SOCKET_ALL_ROOTS if d > CAP_M * 0.97 else SOCKET_ONE_ROOT

    _any_round_pod(monkeypatch)
    _stub_refusal(monkeypatch, refusal)
    d = kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert SOCKET_FROM_M <= d < SOCKET_FROM_M * (1 + kit_pod.POD_GROWTH_STEP)  # not the near-cap step
