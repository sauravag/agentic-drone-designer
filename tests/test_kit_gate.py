"""The kit pod gate (ruling T4-1, re-review minors): a refusal is identified with its numbers blanked, so a colon-less
message that leads with pod-dependent numbers still settles the pod where only that refusal remains, not at the cap."""

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.fabrication import kit_pod  # noqa: E402

START_M, CAP_M = 0.10, 0.15
CURED_BELOW_M = 0.12  # below this pod a pod-curable check refuses too


def _fake_refusal(_sizing: object, _bom: object, d: float, _settings: object, **_: object) -> str:
    """Number-first, colon-less refusals whose numbers change with the pod."""
    if d < CURED_BELOW_M:
        return f"{d * 1e3:.1f} mm wide plates leave no room for the wing bolt"
    return f"{d * 1e3:.0f} mm pod leaves part FB-1 ({d * 300:.1f} x 40 mm) too long for the bed"


def test_refusal_kind_blanks_the_numbers() -> None:
    a = "part F-03 (120.4 x 33 mm with kerf) does not fit the 600 x 400 mm bed"
    b = "part F-03 (131.9 x 35 mm with kerf) does not fit the 600 x 400 mm bed"
    assert kit_pod.refusal_kind(a) == kit_pod.refusal_kind(b)
    assert kit_pod.refusal_kind(a) != kit_pod.refusal_kind("spar insertion 47 mm is shorter than the 48 mm needed")


def test_identifiers_stay_distinct_and_signs_do_not_split_a_check() -> None:
    assert (kit_pod.refusal_kind("VR-1: the V-tail root runs into BM-1")
            != kit_pod.refusal_kind("VR-1: the V-tail root runs into BM-2"))  # different parts, different refusals
    assert kit_pod.refusal_kind("F-03U: web 1.2 mm") == "F-03U: web # mm"
    assert (kit_pod.refusal_kind("tray offset -0.012 m beyond the rail")
            == kit_pod.refusal_kind("tray offset 0.012 m beyond the rail"))
    assert kit_pod.refusal_kind("moment 1.5e-3 N·m at 47mm") == kit_pod.refusal_kind("moment 2e-2 N·m at 51mm")


def test_number_first_refusal_settles_the_pod_where_only_it_remains(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kit_pod, "kit_refusal", _fake_refusal)
    d = kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert CURED_BELOW_M <= d < CURED_BELOW_M * (1 + kit_pod.POD_GROWTH_STEP)  # not grown to the cap


def test_refusal_from_the_start_keeps_the_start_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kit_pod, "kit_refusal", lambda *_, **__: "342 N from the root torque overloads the pin")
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
    sizing = SimpleNamespace(dod_group=1, fuselage_diameter_m=SIZED_M)
    kit_pod.kit_fuselage_diameter_m(sizing, None, DEFAULT_FABRICATION, anchor_m=ANCHOR_M)  # type: ignore[arg-type]
    kit_pod.kit_fuselage_diameter_m(sizing, None, DEFAULT_FABRICATION)  # type: ignore[arg-type]
    assert seen == [(ANCHOR_M, ANCHOR_M * kit_pod.MAX_POD_GROWTH), (SIZED_M, SIZED_M * kit_pod.MAX_POD_GROWTH)]


def test_the_gate_refusal_is_the_default_station_kit_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.fabrication import kit_gate
    from src.tools.fabrication.kit import KitUnavailable
    from tests.reference_designs import saved_kit_design

    _, sizing, bom = saved_kit_design("g1")

    def refuse(*_: object, **__: object) -> None:
        raise KitUnavailable("WR-01: test refusal")

    monkeypatch.setattr(kit_gate, "default_station_kit", refuse)
    unique_pod_m = 0.1234567  # a pod no other test asks for, so the gate's cache cannot answer for the stub
    assert kit_gate.kit_refusal(sizing, bom, unique_pod_m, DEFAULT_FABRICATION) == "WR-01: test refusal"
    assert kit_gate.kit_eligible(sizing) and not kit_gate.kit_eligible(sizing.model_copy(update={"dod_group": 3}))
