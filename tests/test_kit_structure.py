"""Later-queue Task 12 (item A): the kit-structure sizing model (`sizing.kit_structure`)."""

import importlib.util
import math
import statistics
from pathlib import Path
from types import ModuleType

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.tubes import boom_tube
from src.tools.sizing.kit_structure import (KIT_POD_AREAL_DENSITY_KG_M2, KitStructure, kit_pod,
                                            kit_structure_items)
from src.tools.sizing.layouts import BoomSet
from src.tools.sizing.mass_model import Geometry, _structure_mass
from src.tools.sizing.pod_shape import POD_WETTED_FACTOR, PodShape

S = DEFAULT_FABRICATION
SIZED_POD_M = 0.120  # findings A: g1_epp_hand's sized pod
KIT_POD_M = 0.1656  # ... and the pod its kit builds
POD_LENGTH_M = 0.84
BOOM_LENGTH_M = 0.55
WING_KG, TAIL_KG = 0.70, 0.30
GLUED_WING_KG, GLUED_TAIL_KG = 0.20, 0.05
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "derive_kit_pod_density.py"


def _pod(pod_m: float) -> PodShape:
    return PodShape.round_pod(pod_m, POD_LENGTH_M)


def _geometry(pod_m: float = SIZED_POD_M) -> Geometry:
    return Geometry(wing_area_m2=0.45, aspect_ratio=12.0, wingspan_m=2.32, mean_chord_m=0.194,
                    pod=_pod(pod_m), horizontal_tail_area_m2=0.06,
                    vertical_tail_area_m2=0.03, tail_arm_m=0.8)


def _booms(with_tail: bool = True) -> tuple[BoomSet, ...]:
    tail = (BoomSet(1, BOOM_LENGTH_M, 0.03, "tail_boom"),) if with_tail else ()
    return (*tail, BoomSet(2, 0.9, 0.02, "lift_booms"))


def _items(kit: KitStructure, geom: Geometry, with_tail: bool = True) -> dict[str, float]:
    return kit_structure_items(geom, _booms(with_tail), WING_KG, TAIL_KG, GLUED_WING_KG, GLUED_TAIL_KG, kit)


def _wetted_m2(pod_m: float) -> float:
    return math.pi * pod_m * POD_LENGTH_M * POD_WETTED_FACTOR


def test_pod_is_booked_at_the_kit_floor_when_it_is_wider() -> None:
    kit = KitStructure(S, KIT_POD_M)
    assert kit_pod(_pod(SIZED_POD_M), kit) == _pod(KIT_POD_M)
    items = _items(kit, _geometry())
    assert items["fuselage"] == pytest.approx(KIT_POD_AREAL_DENSITY_KG_M2 * _wetted_m2(KIT_POD_M), rel=1e-12)


def test_pod_keeps_the_sized_diameter_when_the_floor_is_narrower() -> None:
    kit = KitStructure(S, 0.10)
    assert kit_pod(_pod(SIZED_POD_M), kit) == _pod(SIZED_POD_M)
    items = _items(kit, _geometry())
    assert items["fuselage"] == pytest.approx(KIT_POD_AREAL_DENSITY_KG_M2 * _wetted_m2(SIZED_POD_M), rel=1e-12)


def test_tail_boom_is_booked_at_the_r13_stock_tube() -> None:
    """Findings A: R13 takes the widest stock tube within 25 % of the 165.6 mm pod, a 40x36 tube at 0.382 kg/m."""
    tube = boom_tube(0.25 * KIT_POD_M, S)
    assert (tube.od_m, tube.id_m) == (0.040, 0.036)
    per_m = tube.area_m2 * S.carbon_density_kg_m3
    assert per_m == pytest.approx(0.382, abs=5e-4)
    items = _items(KitStructure(S, KIT_POD_M), _geometry())
    assert items["tail_boom"] == pytest.approx(per_m * BOOM_LENGTH_M, rel=1e-12)
    assert "lift_booms" not in items  # lift booms are untouched
    assert "tail_boom" not in _items(KitStructure(S, KIT_POD_M), _geometry(), with_tail=False)


def test_glue_is_booked_at_the_kit_fraction_of_the_glued_structure() -> None:
    items = _items(KitStructure(S, KIT_POD_M), _geometry())
    glued_pod = (KIT_POD_AREAL_DENSITY_KG_M2 - S.fuselage_cover_kg_m2) * _wetted_m2(KIT_POD_M)
    glued = glued_pod + items["tail_boom"] + GLUED_WING_KG + GLUED_TAIL_KG
    assert items["glue_hardware"] == pytest.approx(S.glue_fraction * glued, rel=1e-12)
    assert items["glue_hardware"] > 0.0


def test_kit_structure_books_with_the_runs_fabrication_settings() -> None:
    """Review Focus 1: the run's settings, not the defaults: no glue at glue_fraction 0, the boom at its carbon."""
    settings = S.model_copy(update={"glue_fraction": 0.0, "carbon_density_kg_m3": 2.0 * S.carbon_density_kg_m3})
    items = _items(KitStructure(settings, KIT_POD_M), _geometry())
    default = _items(KitStructure(S, KIT_POD_M), _geometry())
    assert items["glue_hardware"] == 0.0
    assert items["tail_boom"] == pytest.approx(2.0 * default["tail_boom"], rel=1e-12)


@pytest.mark.parametrize("floor", [0.0, -0.1, math.nan, math.inf])
def test_rejects_a_non_positive_pod_floor(floor: float) -> None:
    with pytest.raises(ValueError, match="pod floor"):
        KitStructure(S, floor)


def test_rejects_a_glued_share_outside_its_item() -> None:
    with pytest.raises(ValueError, match="glued wing"):
        kit_structure_items(_geometry(), _booms(), WING_KG, TAIL_KG, WING_KG + 0.1, GLUED_TAIL_KG,
                            KitStructure(S, KIT_POD_M))


def test_the_kit_model_covers_epp_designs_only() -> None:
    """Ruling L-13: a built-up design (no EPP structure) keeps the generic model; the kit model refuses it."""
    with pytest.raises(ValueError, match="EPP"):
        _structure_mass(3.0, _geometry(), _booms(), None, KitStructure(S, KIT_POD_M))


def _derivation() -> ModuleType:
    spec = importlib.util.spec_from_file_location("derive_kit_pod_density", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pod_areal_density_matches_the_kit_pods(kit_closure_db: Path) -> None:
    """Guard: the committed derivation's mean, recomputed on today's kits, is the constant to 3 s.f. Ruling L-16: on
    the EPP kit pod only (one closure, ~100 s cold, was four at 353 s), on the session catalogue the reference
    agreement test closes g1_epp_hand on too, so a full run closes it once (Tasks 12-13 review M5)."""
    pytest.importorskip("build123d")
    script = _derivation()
    densities = script.kit_pod_densities(kit_closure_db)
    assert set(densities) == {"g1_epp_hand"}
    assert script.rounded(statistics.fmean(densities.values())) == KIT_POD_AREAL_DENSITY_KG_M2


def test_the_foam_blocks_are_booked_on_the_kit_pod_as_the_pod_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 13q (g1_epp_hand's ledger at equal geometry): the kit-structure model booked the pod at the kit's floor but
    the belly pad and nose block on the sized pod (0.084 kg against the kit's 0.137 kg on a 170 mm pod)."""
    from src.tools.sizing import mass_model
    from src.tools.sizing.epp_mass import EppFoam
    from src.tools.sizing.layouts import layout_spec
    # Arrange: the spars stubbed out; record the pod the blocks are sized on
    pods: list[PodShape] = []
    monkeypatch.setattr(mass_model, "wing_spar_inputs", lambda *a, **k: None)
    monkeypatch.setattr(mass_model, "epp_wing_spar_mass_kg", lambda *a, **k: 0.10)
    monkeypatch.setattr(mass_model, "epp_tail_spar_mass_kg", lambda *a, **k: 0.02)
    monkeypatch.setattr(mass_model, "epp_block_mass_kg", lambda mtow, pod, *a: pods.append(pod) or 0.05)
    foam = EppFoam(45.0, 60.0, 0.09, 0.10, 18.0, 8.3, 12.0, wing_airfoil="sd7037", v_stall_takeoff_ms=8.3)
    geom = _geometry()
    geom = Geometry(**{**geom.__dict__, "tail_surfaces": mass_model._tail_surfaces(
        layout_spec("single_boom_vtail_pusher"), 0.06, 0.03, 0.8)})
    # Act
    _structure_mass(2.0, geom, _booms(), foam, KitStructure(S, KIT_POD_M))
    _structure_mass(2.0, geom, _booms(), foam, None)
    # Assert: on the kit pod with the kit model, on the sized pod without it
    assert [pod.width_m for pod in pods] == [pytest.approx(KIT_POD_M), pytest.approx(SIZED_POD_M)]
