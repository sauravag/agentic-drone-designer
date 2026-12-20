"""Reference missions shared by the sizing (M2), aero/CAD (M3) and UI tests (defined once in src.ui.examples)."""

import json
from pathlib import Path

from src.schemas.components import SelectedBOM
from src.schemas.fpv_catalog.references import OSCAR_LIANG_MOTORS_URL
from src.schemas.fpv_requirements import FpvRequirements
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.ui.examples import (FPV7_SCOUT, G1_ELECTRIC_FW, G1_EPP_HAND, G1_HAND_LAUNCH, G1_VTAIL_PUSHER_FW, G2_ELECTRIC_VTOL,
                             G2_VTAIL_PUSHER_VTOL, G3_HYBRID_VTOL)

# Electric quadplane VTOL that fails to close at defaults (copy of the failing g1 run's requirements). A test fixture,
# not a reference mission: the ceiling was raised from 500 m to 550 m (ruling T3-6), the smallest round ceiling whose
# radio horizon (2 m ground antenna: 102.4 km) covers the 100 km radius, so it still fails for a sizing reason (mass
# spiral) rather than at the horizon.
REQ_FAILED: OperationalRequirements = OperationalRequirements(
    mission_name="G1 electric fixed-wing", propulsion_type="electric", airframe_topology="quadplane_vtol",
    payload_mass_kg=5.0, payload_power_w=25.0, endurance_hours=6.0, combat_radius_km=100.0,
    cruise_speed_ms=30.0, service_ceiling_m=550.0, max_stall_speed_ms=13.0, runway_available=False,
)

CASES: dict[str, OperationalRequirements] = {
    "g1": G1_ELECTRIC_FW, "g2": G2_ELECTRIC_VTOL, "g3": G3_HYBRID_VTOL,
    "g1_vtail": G1_VTAIL_PUSHER_FW, "g2_vtail": G2_VTAIL_PUSHER_VTOL, "g1_hand": G1_HAND_LAUNCH,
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
G1_VTAIL_CUSTOM_PAYLOAD: OperationalRequirements = OperationalRequirements.model_validate(
    {**G1_CUSTOM_PAYLOAD.model_dump(), "mission_name": G1_VTAIL_PUSHER_FW.mission_name,
     "airframe_layout": G1_VTAIL_PUSHER_FW.airframe_layout})

# A live design whose kit refuses (Tasks 12-13 review, failure 2): since later-queue Task 7 (K-36, 5fea6f6) g1_kit
# builds a full kit, so the "a kit refusal is no kit, not an exception" tests need another input. G1 at 1 h sizes to
# 3.24 kg, and its smaller wing's best wing bolt (M3 at 35 % chord) gives e/d 2.38 < 2.5 (WR-01) at every pod. A test
# input only. Task 11c: on the Raptor it sizes to 2.43 kg and is refused by its wing spar (no stock tube fits the wing
# outboard), the WR-01 fallbacks having passed its root.
G1_KIT_REFUSED: OperationalRequirements = G1_ELECTRIC_FW.model_copy(
    update={"mission_name": "G1 kit-refusal input (1 h)", "endurance_hours": 1.0})

G1_KIT_ENDURANCE_H: float = 1.75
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

__all__ = ["CASES", "KIT_VARIANTS", "G1_CUSTOM_PAYLOAD", "G1_VTAIL_CUSTOM_PAYLOAD", "KIT_DESIGN_CASES",
           "KIT_DESIGN_DIR", "saved_kit_design", "REQ_FAILED",
           "FPV_CASES", "FPV_REFERENCE_BASIS", "FPV7_SCOUT", "G1_ELECTRIC_FW", "G2_ELECTRIC_VTOL", "G3_HYBRID_VTOL",
           "G1_VTAIL_PUSHER_FW", "G2_VTAIL_PUSHER_VTOL", "G1_HAND_LAUNCH", "G1_EPP_HAND", "G1_KIT_REFUSED"]
