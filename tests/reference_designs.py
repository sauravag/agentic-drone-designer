"""Reference missions shared by the sizing (M2), aero/CAD (M3) and UI tests (defined once in src.ui.examples)."""

import json
from pathlib import Path

from src.schemas.knobs import GUST_RATING_KEY, ROOT_THICKNESS_SCALE_KEY
from src.schemas.components import SelectedBOM
from src.schemas.fpv_catalog.references import OSCAR_LIANG_MOTORS_URL
from src.schemas.fpv_requirements import FpvRequirements
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.ui.examples import (FPV7_SCOUT, G1_EPP_HAND, G1_HAND_LAUNCH, G2_ELECTRIC_VTOL, G2_VTAIL_PUSHER_VTOL,
                             G3_HYBRID_VTOL)

# The wheeled G1 (the flat-pod kit on a nose wheel): an internal test kit only, never offered to users (user decision
# 2026-12-30, Task 18: "Keep as an internal test kit"; Group 1 is hand-launched, requirements.GROUP1_NO_RUNWAY). It
# states no size class (group_constraint None: Group 1 only after sizing), which the Group 1 rule does not read, so it
# still builds; the hand-launched kit replaces it later. The G1 hand-launch reference taken back to its runway: the
# same fields, so it sizes as before. Tests import it from here, the one place.
G1_ELECTRIC_FW: OperationalRequirements = OperationalRequirements.model_validate(
    {**G1_HAND_LAUNCH.model_dump(), "mission_name": "G1 electric fixed-wing", "runway_available": True,
     "launch_method": "auto"})

# Electric quadplane VTOL that fails to close at defaults (copy of the failing g1 run's requirements). A test fixture,
# not a reference mission: the ceiling was raised from 500 m to 550 m (ruling T3-6), the smallest round ceiling whose
# radio horizon (2 m ground antenna: 102.4 km) covers the 100 km radius, so it still fails for a sizing reason (mass
# spiral) rather than at the horizon.
REQ_FAILED: OperationalRequirements = OperationalRequirements(
    mission_name="G1 electric fixed-wing", propulsion_type="electric", airframe_topology="quadplane_vtol",
    payload_mass_kg=5.0, payload_power_w=25.0, endurance_hours=6.0, combat_radius_km=100.0,
    cruise_speed_ms=30.0, service_ceiling_m=550.0, max_stall_speed_ms=13.0, runway_available=False,
)

# The hand-launched EPP pusher with the balsa-and-film wing instead of the foam one: a hand-launched boom-end pusher that
# keeps its round pod (the hand-launched flat pod plan's Task 1, 2026-12-31). A test input only; validated, as
# `examples._variant` does.
BUILT_UP_PUSHER: OperationalRequirements = OperationalRequirements.model_validate(
    {**G1_EPP_HAND.model_dump(), "mission_name": "G1 hand-launched built-up pusher", "wing_material": "built_up"})

CASES: dict[str, OperationalRequirements] = {
    "g1": G1_ELECTRIC_FW, "g2": G2_ELECTRIC_VTOL, "g3": G3_HYBRID_VTOL,
    "g2_vtail": G2_VTAIL_PUSHER_VTOL, "g1_hand": G1_HAND_LAUNCH,
    "g1_epp_hand": G1_EPP_HAND,
}

# Lighter variants added to keep the kit code under test while the reference designs' kits were refused (user,
# 2026-11-25: "accept, kit fixes later"). Not reference missions: test inputs only. G1 at 1.75 h (4.12 kg when chosen;
# 3.93 kg on master 1b5fc51; 3.99 kg at the kit-fix Step 1 re-baseline). Kit-fix Task 12: the g1 reference (2 h)
# carries the tractor kit geometry, and g1_kit now refuses at its wing bolt (K-45/K-47: the plate bolt sits at the
# skin rim); its golden `kit` snapshot (tests/golden.py KIT_CASES) pins that refusal, the one test that still needs it.
# The EPP hand-launch mission as it flew the NextVision Raptor (0.64 kg, 7 W, its datasheet values) before later-queue
# Task 13 swapped the example to the NightHawk2-UZ (user decision 2026-12-10: the Raptor mission does not close on the
# kit's real masses). A test input only: the EPP speed pins and the Raptor's datasheet-booking tests run on it.
RAPTOR_EPP_HAND: OperationalRequirements = G1_EPP_HAND.model_copy(
    update={"payload_model": "NextVision Raptor", "payload_mass_kg": 0.64, "payload_power_w": 7.0})

# The G1 mission as it flew before the user decision of 2026-12-17 moved the G1 references to the NextVision Raptor:
# a 1.0 kg, 15 W Custom payload with no sensor type stated, so an internal nadir box (Decision 2). A test input only:
# the tests whose subject is a Custom payload, or an internal payload in a G1 pod, run on it.
G1_CUSTOM_PAYLOAD: OperationalRequirements = OperationalRequirements.model_validate(
    {**G1_ELECTRIC_FW.model_dump(), "payload_model": "custom", "payload_mass_kg": 1.0, "payload_power_w": 15.0})

# A live design whose kit refuses (Tasks 12-13 review, failure 2): since later-queue Task 7 (K-36, 5fea6f6) g1_kit
# builds a full kit, so the "a kit refusal is no kit, not an exception" tests need another input. G1 at 1 h sizes to
# 3.24 kg, and its smaller wing's best wing bolt (M3 at 35 % chord) gives e/d 2.38 < 2.5 (WR-01) at every pod. A test
# input only. Task 11c: on the Raptor it sizes to 2.43 kg and is refused by its wing spar (no stock tube fits the wing
# outboard), the WR-01 fallbacks having passed its root.
G1_KIT_REFUSED: OperationalRequirements = G1_ELECTRIC_FW.model_copy(
    update={"mission_name": "G1 kit-refusal input (1 h)", "endurance_hours": 1.0})

# Gust-flutter Task 17 (Task 6 decision A): under the full V_C wing gust (15.2 m/s) the Raptor EPP pusher does not
# size (its 40 mm root's socket cannot carry ~679 N·m), so the EPP kit fixtures are built at their own gust rating:
# the largest 0.1 m/s grid value at which the fixture's own path (size_aircraft, then build_kit) builds its kit,
# found with the product's `search_gust_rating` (task17-logs/epp_fixture_rating.log). g1_epp_hand's own rating is
# the closure's (`size_as_built` with `rating_closes`; notes, Task 10: 9.4 -> 9.1 m/s with the stiffer V-tail spars;
# Task 17: 9.1 -> 9.0 m/s with the kit pod density re-derived to its fixed point, 1.50 -> 1.54 kg/m2).
RAPTOR_EPP_PUSHER_RATING_MS: float = 10.1
# The light (0.6 h) pusher of test_foam_parts' note tests: its kit builds at 11.3 m/s, but there the 18 mm root no
# longer seats in sizing's own pod, which the spar-note tests compare against. The largest grid value at which the
# kit builds and its spar seats at sizing's pod (task17-logs/b3/light-spar-only.log; building is not monotone in
# U here: 11.3 and 10.4 build, 11.4, 9.9 and 9.7 are refused on the overwrap, 9.6 builds).
RAPTOR_EPP_LIGHT_PUSHER_RATING_MS: float = 9.6
# The Raptor EPP tractor (test_foam_checks): the largest grid value at which its kit gets past the wing structure to
# the nose-block refusal the test pins (task17-logs/b3/tractor.log; 9.2 and above refuse on the overwrap first).
RAPTOR_EPP_TRACTOR_RATING_MS: float = 9.1
G1_EPP_HAND_GUST_RATING_MS: float = 9.0


def rated(gust_rating_ms: float) -> dict[str, float]:
    """The sizing knobs that build a design at `gust_rating_ms` (Task 6 decision A)."""
    return {GUST_RATING_KEY: gust_rating_ms}


# The knobs the shared plain-sizing fixtures (conftest `designs`, test_wiring `wired`) size a reference at (None: the
# defaults). Task 17: under the full V_C gust g1_epp_hand's kit is refused (centreline overwrap 101 mm vs plates
# 43 mm), so it is sized at its gust rating, where its kit builds (task17-logs/b3/designs-9.1.log; at 9.0 m/s,
# task17-logs/density/run-*.log).
# g1_hand's reference knob (Task 13q: the one place it is held): its capacity levers' end under the V_C wing gust, AR
# 9.073724 at root x1.00 (task6-logs/fix1-lever-walk-g1_hand.log), where the hand-launched tractor has been run since.
G1_HAND_REFERENCE_AR: float = 9.073724
DESIGN_KNOBS: dict[str, dict[str, float]] = {"g1_epp_hand": rated(G1_EPP_HAND_GUST_RATING_MS),
                                             "g1_hand": {"aspect_ratio": G1_HAND_REFERENCE_AR}}

# Task 17 group (d): at the default knobs the V_C wing gust (Task 6) refuses the live g1's and g1_hand's kits; the
# critic's capacity levers recover them. Their recorded lever ends: g1 at root x1.06 (task6-logs/lever-walk-g1.log;
# notes, group (a)), g1_hand at AR 9.073724, root x1.00 (task6-logs/fix1-lever-walk-g1_hand.log; notes, "Lever paths
# under the real gust cases"; `G1_HAND_REFERENCE_AR`). Only tests that need those designs' kits opt in (the
# conftest `lever_end_designs` fixture); `designs` keeps the default knobs.
LEVER_END_KNOBS: dict[str, dict[str, float]] = {"g1": {ROOT_THICKNESS_SCALE_KEY: 1.06},
                                                "g1_hand": DESIGN_KNOBS["g1_hand"]}

G1_KIT_ENDURANCE_H: float = 1.75
# Master merge: the golden's g1_kit (the tractor kit geometry under test since Task 12) carries the Raptor since payload
# placement Task 11c, and under the V_C wing gust (gust-flutter Task 6) its kit is refused at root x1.00, x1.03 and
# x1.06 ("no stock tube fits the wing at y = 0.495 m"); x1.09, the next critic root step, builds it
# (merge-logs/g1-kit-variant-probe.log). A test input, like the variant itself.
KIT_VARIANT_KNOBS: dict[str, dict[str, float]] = {"g1_kit": {ROOT_THICKNESS_SCALE_KEY: 1.09}}
KIT_VARIANTS: dict[str, OperationalRequirements] = {
    "g1_kit": G1_ELECTRIC_FW.model_copy(update={"mission_name": "G1 kit variant (1.75 h)",
                                                "endurance_hours": G1_KIT_ENDURANCE_H}),
}

# Saved records: the reference missions as master df94b76 sized them (before propulsion matching; provenance and the
# command that wrote them: tests/data/kit_designs/README.txt). The kit, CAD-packing and fabrication tests run on them.
# Kit-fix Task 12: the live g1 and g1_hand build their kits again (pinned by test_g1_builds_its_kit_again, the g1 kit
# golden and test_dbox_ladder), but their saved records stay as kit inputs: the packing tests are built on the
# pre-matching BOM (an avionics-tray slider, no routed wiring), which the live designs do not have, and the live
# g1_hand cannot place its GPS mast on the tests' synthetic OML. Saved g2 and g2_vtail stay: their live designs are
# Group 3 and the saved kits' WR-01 pin refusal is the honest answer.
KIT_DESIGN_CASES: tuple[str, ...] = ("g1", "g2", "g2_vtail", "g1_hand")
KIT_DESIGN_DIR: Path = Path(__file__).parent / "data" / "kit_designs"


def saved_kit_design(case: str) -> tuple[OperationalRequirements, SizingOutput, SelectedBOM]:
    """(requirements, sizing, bom) of a saved kit design under tests/data/kit_designs/<case>/."""
    folder: Path = KIT_DESIGN_DIR / case

    def read(name: str) -> dict:
        return json.loads((folder / f"{name}.json").read_text())

    return (OperationalRequirements.model_validate(read("requirements")), SizingOutput.model_validate(read("sizing")),
            SelectedBOM.model_validate(read("bom")))


def saved_g1_at_its_lever_end() -> tuple[OperationalRequirements, SizingOutput, SelectedBOM]:
    """Saved g1 at the live g1's capacity levers' end (`LEVER_END_KNOBS`, root x1.06). Master merge: since payload
    placement Task 11c saved g1 carries the 0.64 kg Raptor (3.06 kg), and under the V_C wing gust (gust-flutter Task 6)
    its wing is refused at the default root and at x1.03 ("no stock tube fits the wing at y = 0.510 m"); at x1.06, the
    knob the critic reaches on the live g1, it builds (merge-logs/saved-kits-probe.log). The saved record is
    unchanged; conftest's `kit_designs["g1"]` is this design."""
    return saved_g1_at_root_scale(LEVER_END_KNOBS["g1"][ROOT_THICKNESS_SCALE_KEY])


# Master merge: the root step at which saved g1 (the Raptor record) builds a plain root, no spar insert (12x10;
# merge-logs/saved-kits-probe.log): the "a design that passes plain" tests' input (at x1.06 it takes a step pair).
SAVED_G1_PLAIN_ROOT_SCALE: float = 1.09


def saved_g1_at_root_scale(scale: float) -> tuple[OperationalRequirements, SizingOutput, SelectedBOM]:
    """Saved g1 with its sizing record's root thickness scale set to `scale` (a constructed test input)."""
    req, sizing, bom = saved_kit_design("g1")
    return req, sizing.model_copy(update={"root_thickness_scale": scale}), bom


# FPV step-1 references (ruling FR-28: 7 in only). Every requirement figure the reference leaves to a default or sets
# itself is listed with its basis: "sourced: <url>" or "user-stated <date>" (spec 10.8; nothing is invented).
CONTROLLER_CHOSEN_BASIS: str = ("reference-design input chosen by the controller, 2026-12-05 (not a user decision; "
                                "a real scout states its own flight time)")
FPV_CASES: dict[str, FpvRequirements] = {"fpv7_scout": FPV7_SCOUT}
FPV_REFERENCE_BASIS: dict[str, dict[str, str]] = {
    "fpv7_scout": {
        "thrust_to_weight_min": f"sourced: {OSCAR_LIANG_MOTORS_URL} (scout default 3.0: the source's figure for slow "
                                f"aerial photography rigs, >3:1, applied as a floor)",
        "flight_time_min": CONTROLLER_CHOSEN_BASIS},
}

__all__ = ["CASES", "KIT_VARIANTS", "G1_CUSTOM_PAYLOAD", "KIT_DESIGN_CASES",
           "KIT_DESIGN_DIR", "saved_kit_design", "saved_g1_at_its_lever_end", "saved_g1_at_root_scale", "SAVED_G1_PLAIN_ROOT_SCALE", "REQ_FAILED",
           "FPV_CASES", "FPV_REFERENCE_BASIS", "FPV7_SCOUT", "G1_ELECTRIC_FW", "G2_ELECTRIC_VTOL", "G3_HYBRID_VTOL",
           "G2_VTAIL_PUSHER_VTOL", "G1_HAND_LAUNCH", "G1_EPP_HAND", "G1_KIT_REFUSED",
           "RAPTOR_EPP_PUSHER_RATING_MS", "RAPTOR_EPP_LIGHT_PUSHER_RATING_MS", "RAPTOR_EPP_TRACTOR_RATING_MS",
           "G1_EPP_HAND_GUST_RATING_MS", "rated",
           "DESIGN_KNOBS", "LEVER_END_KNOBS", "KIT_VARIANT_KNOBS"]
