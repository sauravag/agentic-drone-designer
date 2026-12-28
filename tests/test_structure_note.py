"""The closure's structure note says what was built (review minor 2 of Task 13e): a flat kit that is cut but not ready is
not "built", and the record's structure source still names where its masses come from, the cut kit's ledger."""

from types import SimpleNamespace

from src.schemas.requirements import BUILT_UP_WING
from src.tools.as_built import closure
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape

POD = PodShape.flat(0.110, 0.114, 0.715, 0.06)


def _note(refusal: str | None) -> str:
    sizing = SimpleNamespace(wing_material=BUILT_UP_WING, pod=record_of(POD))
    state = SimpleNamespace(sizing=sizing, refusal=refusal, pod_cap_m=0.18)
    built = BuiltMass({"fuselage": 0.6}, POD, 0.12)
    return closure._structure_note(state, built, 4)  # type: ignore[arg-type]


def test_a_ready_kit_is_built_at_the_default_wing_station() -> None:
    assert _note(None).startswith("structure: kit built at the default wing station; pod 120.0 mm")


def test_a_kit_that_is_not_ready_is_cut_but_not_ready() -> None:
    note = _note("BM-C1: the hatch_column_1 crosses this bulkhead")
    assert note.startswith("structure: kit cut but not ready at the default wing station; pod 120.0 mm"), note
    assert "kit built" not in note


def test_the_source_of_a_kit_that_is_not_ready_is_its_cut_kit() -> None:
    # the record's structure source names where the masses come from: the ledger of the kit as cut
    assert closure.KIT_SOURCE == "kit"


def test_a_pod_the_kit_lengthened_says_so_and_why() -> None:
    """Review of Task 13p, item 5: g1's pod search grew the pod from 697 to 757 mm for the nose's lap, and the note
    named the width only."""
    sizing = SimpleNamespace(wing_material=BUILT_UP_WING, pod=record_of(POD))
    state = SimpleNamespace(sizing=sizing, refusal=None, pod_cap_m=0.18)
    longer = PodShape.flat(0.110, 0.114, 0.757, 0.06)
    note = closure._structure_note(state, BuiltMass({"fuselage": 0.6}, longer, 0.12), 2)  # type: ignore[arg-type]
    assert "pod lengthened 715 -> 757 mm by the kit's checks" in note and "40 mm" in note
    assert "lengthened" not in _note(None)
