"""The kit pod gate (ruling T4-1, re-review minors): a refusal is identified with its numbers blanked, so a colon-less
message that leads with pod-dependent numbers still settles the pod where only that refusal remains, not at the cap."""

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.fabrication import kit_pod  # noqa: E402

START_M, CAP_M = 0.10, 0.15
CURED_BELOW_M = 0.12  # below this pod a pod-curable check refuses too


def _fake_refusal(_sizing: object, _bom: object, d: float, _settings: object) -> str:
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
    monkeypatch.setattr(kit_pod, "kit_refusal", lambda *_: "342 N from the root torque overloads the pin")
    assert kit_pod._kit_gate_diameter_m(None, None, START_M, CAP_M, DEFAULT_FABRICATION) == START_M  # type: ignore[arg-type]
