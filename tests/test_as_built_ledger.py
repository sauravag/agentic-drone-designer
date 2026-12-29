"""As-built ledger mapping and the fixed built-mass input to sizing (kit-fix Task 13, spec 5.2)."""

import math
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FABRICATION_GLUE_DESCRIPTION
from src.schemas.state import SizingOutput
from src.tools.as_built.ledger import UnmappedLedgerItem, kit_ledger, sizing_key
from src.tools.fabrication.kit_mass import kit_mass_items, kit_mass_kg
from src.tools.sizing.built_mass import BUILT_KEYS, BuiltMass
from src.tools.sizing.mass_model import FUSELAGE_FINENESS, SYSTEMS_FRACTION_BASIS
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.pod_shape import PodShape
from tests.reference_designs import G1_CUSTOM_PAYLOAD, saved_kit_design

S = DEFAULT_FABRICATION
POD_SCALE = 1.3
BUILT_WING_KG = 1.0
GEAR_KG = 0.17
WIRING_KG = 0.2


def built_like(base: SizingOutput, pod_scale: float = 1.0, **items: float) -> BuiltMass:
    """A built mass on `base`'s pod (its diameter scaled by `pod_scale`), anchored on the sized pod."""
    pod = PodShape.round_pod(base.fuselage_diameter_m * pod_scale, base.fuselage_length_m)
    return BuiltMass(items=items, pod=pod, pod_anchor_m=base.fuselage_diameter_m)


# The built-ledger tests' synthetic items (a 1.0 kg wing, a 0.6 kg wing) were set against the G1 mission's 4.27 kg
# sizing with its 1.0 kg Custom payload; the Raptor G1 (3.18 kg, wing 0.47 kg, Task 11c) would see its wing doubled,
# so they keep that mission (G1_CUSTOM_PAYLOAD).
@pytest.fixture(scope="module")
def g1_base() -> SizingOutput:
    return size_aircraft(G1_CUSTOM_PAYLOAD)


@pytest.fixture(scope="module")
def g1_built(g1_base: SizingOutput) -> SizingOutput:
    return size_aircraft(G1_CUSTOM_PAYLOAD, built=built_like(g1_base, POD_SCALE, wing=BUILT_WING_KG))


# --------------------------------------------------------------------------------------------- ledger ---
# Task 13: the brief's "g2" builds no kit (the live g2 is Group 3, above the kit cap, K-54). Task 16 (the round kit
# retired): g1's kit is its flat kit as the closure builds it (`g1_kit`); g1_hand and g1_epp_hand get no kit from the
# app, so their flat kits are the synthetic ones of `pod_fixtures` (built without the EPP foam blocks).
def _kit(case: str, g1_kit: Any) -> Any:
    from tests.pod_fixtures import flat_kit  # noqa: PLC0415  (the CAD stack)

    return g1_kit if case == "g1" else flat_kit(case).kit


@pytest.mark.parametrize("case", ["g1", "g1_epp_hand", "g1_hand"])
def test_every_kit_item_maps_once_and_sums_to_kit_mass(case, g1_kit):
    kit = _kit(case, g1_kit)
    ledger = kit_ledger(kit, gear_kg=0.0, wiring_kg=0.0, settings=S)
    assert sum(ledger.values()) == pytest.approx(kit_mass_kg(kit, S), rel=1e-9)
    assert set(ledger) <= set(BUILT_KEYS)


def test_gear_and_wiring_are_booked_under_their_keys(g1_kit):
    ledger = kit_ledger(g1_kit, gear_kg=GEAR_KG, wiring_kg=WIRING_KG, settings=S)
    assert ledger["landing_gear"] == GEAR_KG and ledger["wiring"] == WIRING_KG
    assert sum(ledger.values()) == pytest.approx(kit_mass_kg(g1_kit, S) + GEAR_KG + WIRING_KG, rel=1e-9)
    assert ledger["glue_hardware"] == pytest.approx(next(i.mass_kg for i in kit_mass_items(g1_kit, S)
                                                         if i.name == "glue_hardware"), rel=1e-12)


@pytest.mark.parametrize("gear_kg, wiring_kg", [(-0.1, 0.0), (0.0, math.nan), (math.inf, 0.0)])
def test_ledger_rejects_a_bad_gear_or_wiring_mass(g1_kit, gear_kg, wiring_kg):
    with pytest.raises(ValueError):
        kit_ledger(g1_kit, gear_kg=gear_kg, wiring_kg=wiring_kg, settings=S)


def test_unmapped_item_fails():
    with pytest.raises(UnmappedLedgerItem):
        sizing_key("part", "rib", "ZZ-01")


@pytest.mark.parametrize("kind, family, label, key", [
    ("part", "rib", "WR-04A", "wing"), ("part", "rib", "WL-02", "wing"), ("part", "rib", "HR-01", "tail"),
    ("part", "rib", "V-02A", "tail"), ("part", "rib", "VL-01", "tail"),
    ("part", "former", "F-01U", "fuselage"), ("part", "crutch", "C-1-D1", "fuselage"),
    ("part", "bulkhead", "FW-1a", "fuselage"), ("part", "plate", "WM-R", "fuselage"),
    ("part", "plate", "MP-C", "fuselage"), ("part", "plate", "P-battery", "fuselage"),
    ("part", "doubler", "WR-01", "wing"), ("part", "doubler", "WL-PD", "wing"), ("part", "doubler", "WM-RPD", "fuselage"),
    ("part", "clamp", "BC-R1", "lift_booms"),
    ("tube", "spar", "SP-R1", "wing"), ("tube", "socket", "SK-L", "wing"), ("tube", "pin", "PN-R", "wing"),
    ("overwrap", "overwrap", "OW-1", "wing"), ("tube", "tail_spar", "TS-V", "tail"),
    ("tube", "tail_boom", "TB-1", "tail_boom"), ("tube", "lift_boom", "LB-R", "lift_booms"),
    ("linear", "stringer", "ST-3", "fuselage"), ("linear", "le", "LE-WR", "wing"), ("linear", "te", "TE-HL", "tail"),
    ("linear", "le", "LE-V", "tail"),
    ("cover", "dbox", "dbox_wing", "wing"), ("cover", "film", "film_wing", "wing"),
    ("cover", "film", "film_htail", "tail"), ("cover", "film", "film_vtail_pair", "tail"),
    ("cover", "fuselage", "fuselage_cover", "fuselage"),
    ("foam", "panel", "FP-WR2", "wing"), ("foam", "control_surface", "FC-VL1", "tail"),
    ("foam", "panel", "FP-HL1", "tail"), ("foam", "nose_block", "FB-NOSE", "foam_blocks"),
    ("foam", "belly_pad", "FB-BELLY", "foam_blocks"),
    ("glue", "glue_hardware", "glue_hardware", "glue_hardware"), ("gear", "landing_gear", "landing_gear", "landing_gear"),
    ("wiring", "wiring", "wiring", "wiring"),
])
def test_sizing_key_follows_the_mapping_table(kind, family, label, key):
    assert sizing_key(kind, family, label) == key


@pytest.mark.parametrize("kind, family, label, key", [
    ("part", "plate", "WR-SV", "wing"),  # the aileron servo plate sits in the wing panel
    ("part", "doubler", "NP-L", "wing"),  # the wing-bolt nut plate is bonded inside the root rib
    ("part", "plate", "TM-1", "tail"),  # the fin mount on the boom under the fin root (R20)
    ("part", "clamp", "VR-1", "tail"),  # the V-tail root block
    ("part", "plate", "MP-2", "lift_booms"),  # a lift-motor plate on its boom
    ("part", "plate", "MP-B", "tail_boom"),  # the boom-end pusher motor plate and its clamp ring
    ("part", "clamp", "MC-B", "tail_boom"),
])
def test_parts_carried_by_a_surface_or_boom_go_with_it(kind, family, label, key):
    assert sizing_key(kind, family, label) == key


@pytest.mark.parametrize("kind, family, label", [
    ("part", "doubler", "ZZ-1"), ("part", "clamp", "ZZ-1"), ("part", "unknown", "WR-01"),
    ("tube", "unknown", "SP-R1"), ("linear", "le", "LE-ZZ"), ("linear", "unknown", "ST-1"),
    ("cover", "film", "wing_film"), ("cover", "film", "film_canard"), ("cover", "film", "film_wing2"), ("cover", "unknown", "x"), ("foam", "panel", "FP-ZZ1"), ("foam", "unknown", "x"),
    ("unknown", "x", "x"),
])
def test_anything_off_the_table_fails(kind, family, label):
    with pytest.raises(UnmappedLedgerItem):
        sizing_key(kind, family, label)


def test_glue_and_systems_bases_do_not_overlap():
    assert "adhesive" in FABRICATION_GLUE_DESCRIPTION.lower() and "glue" not in SYSTEMS_FRACTION_BASIS.lower()


# ----------------------------------------------------------------------------------------- built mass ---
@pytest.mark.parametrize("items, diameter, length, anchor", [
    ({"avionics": 0.1}, 0.1, 1.0, 0.1), ({"wing": -0.1}, 0.1, 1.0, 0.1), ({"wing": math.nan}, 0.1, 1.0, 0.1),
    ({"wing": 0.1}, 0.0, 1.0, 0.1), ({"wing": 0.1}, 0.1, -1.0, 0.1), ({"wing": 0.1}, 0.1, 1.0, math.inf),
])
def test_built_mass_rejects_bad_inputs(items, diameter, length, anchor):
    with pytest.raises(ValueError):
        BuiltMass(items=items, pod=PodShape.round_pod(diameter, length), pod_anchor_m=anchor)


def test_built_mass_is_frozen():
    built = BuiltMass(items={"wing": 0.5}, pod=PodShape.round_pod(0.1, 0.8), pod_anchor_m=0.1)
    with pytest.raises(TypeError):
        built.items["wing"] = 1.0  # type: ignore[index]
    assert hash(built) == hash(BuiltMass(items={"wing": 0.5}, pod=PodShape.round_pod(0.1, 0.8),
                                         pod_anchor_m=0.1))


def test_built_items_replace_breakdown_and_wider_pod_adds_drag(g1_base, g1_built):
    assert g1_built.empty_mass_breakdown["wing"] == pytest.approx(BUILT_WING_KG)
    assert g1_built.cd0 > g1_base.cd0
    # Task 13: the brief's `== approx(base, rel=0.05)` fails on physics, not on the pod: the 1.0 kg wing and the wider
    # pod's drag raise MTOW about 18 %, and the sized diameter follows the sized geometry (length / fineness, +5.7 %).
    # What must hold is that the geometry diameter is the sized one, never the built pod's.
    assert g1_built.fuselage_diameter_m == pytest.approx(g1_built.fuselage_length_m / FUSELAGE_FINENESS, rel=1e-12)
    assert g1_built.fuselage_diameter_m < g1_built.built_pod_diameter_m


def test_built_sizing_reports_the_kit_pod_and_source(g1_base, g1_built):
    assert g1_built.structure_source == "kit"
    assert g1_built.built_pod_diameter_m == pytest.approx(g1_base.fuselage_diameter_m * POD_SCALE)
    assert g1_built.built_pod_length_m == pytest.approx(g1_base.fuselage_length_m)
    assert g1_built.kit_pod_anchor_m == pytest.approx(g1_base.fuselage_diameter_m)
    assert g1_built.built_mass_passes is None  # the closure (Task 14) counts its passes


def test_glue_is_added_and_unbuilt_keys_keep_the_model(g1_base):
    built = size_aircraft(G1_CUSTOM_PAYLOAD, built=built_like(g1_base, wing=0.6, glue_hardware=0.05))
    breakdown = built.empty_mass_breakdown
    assert breakdown["glue_hardware"] == pytest.approx(0.05) and breakdown["wing"] == pytest.approx(0.6)
    assert set(breakdown) == set(g1_base.empty_mass_breakdown) | {"glue_hardware"}
    assert built.mtow_kg == pytest.approx(sum(breakdown.values()) + built.payload_mass_kg + built.battery_mass_kg
                                          + built.fuel_mass_kg, rel=1e-9)


def test_same_pod_same_masses_reproduces_the_model_design(g1_base):
    """A built mass equal to sizing's own breakdown on sizing's own pod is the model design (the fixed point is
    unchanged when nothing moves)."""
    structure = {k: v for k, v in g1_base.empty_mass_breakdown.items() if k in BUILT_KEYS}
    built = size_aircraft(G1_CUSTOM_PAYLOAD, built=built_like(g1_base, **structure))
    assert built.mtow_kg == pytest.approx(g1_base.mtow_kg, rel=1e-9)
    assert built.cd0 == pytest.approx(g1_base.cd0, rel=1e-9)


def test_legacy_sizing_has_no_built_mass():
    _, sizing, _ = saved_kit_design("g1")
    assert sizing.structure_source is None and sizing.built_pod_diameter_m is None
    assert sizing.built_pod_length_m is None and sizing.kit_pod_anchor_m is None and sizing.built_mass_passes is None


def test_model_sizing_has_no_built_mass(g1_base):
    assert g1_base.structure_source is None and g1_base.built_pod_diameter_m is None
    assert "glue_hardware" not in g1_base.empty_mass_breakdown
