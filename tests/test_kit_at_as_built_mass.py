"""Review 13p-b, M1: in the CAD stage the plates that carry the wing (checked at sizing's take-off mass,
`tubes.plate_loads`) are judged at the as-built mass too when it is the larger, as the nose and strap rows weigh the
placed parts. The wing's load is n m g / 2, so the worst ratio scales with the mass."""

from dataclasses import dataclass
from typing import Optional

import pytest

from src.tools.aero_cad.cad_packer import as_built_wing_box
from src.tools.fabrication.side_plate_tabs import TabCheck, TabReport


@dataclass(frozen=True)
class _Kit:  # the two fields `as_built_wing_box` reads and writes
    side_plates: Optional[TabReport]
    notes: tuple[str, ...] = ()


def _kit(ratio: float) -> _Kit:
    return _Kit(TabReport(TabCheck("fore former bent along the pod", ratio, "wingtip touching", 100.0), None))


def test_below_one_at_the_as_built_mass_the_kit_stands_with_a_note_of_both_ratios() -> None:
    kit = as_built_wing_box(_kit(0.94), 3.988, 4.026)  # g1 at Task 13p
    assert kit.side_plates.fault is None
    assert kit.notes[-1].endswith(f"{0.94 * 4.026 / 3.988:.3f} at the as-built 4.026 kg")


def test_over_one_at_the_as_built_mass_the_kit_is_not_ready() -> None:
    kit = as_built_wing_box(_kit(0.995), 4.0, 4.04)
    assert kit.side_plates.fault is not None and "Do not build" in kit.side_plates.fault
    assert pytest.approx(1.005, abs=1e-3) == 0.995 * 4.04 / 4.0


def test_a_lighter_as_built_mass_changes_nothing() -> None:
    kit = _kit(0.99)
    assert as_built_wing_box(kit, 4.0, 3.9) is kit


# ------------------------------------------------------------------ review of Task 13r, M1's minor: the spar too


def test_the_spar_s_worst_check_over_one_at_the_as_built_mass_makes_the_kit_not_ready() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    # Arrange: the spar's root member at 0.995 of its strength at sizing's 4.00 kg
    kit = _kit(0.5)
    # Act
    at_built = as_built_spar(kit, ("the spar's 20x16 mm member at y = 0.056 m", 0.995), 4.0, 4.04)
    # Assert
    assert at_built.side_plates.fault is not None and "Do not build" in at_built.side_plates.fault
    assert "spar" in at_built.side_plates.fault


def test_the_spar_s_worst_check_below_one_at_the_as_built_mass_is_a_note() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    at_built = as_built_spar(_kit(0.5), ("the fuselage socket", 0.80), 4.0, 4.04)
    assert at_built.side_plates.fault is None
    assert at_built.notes[-1].endswith(f"{0.80 * 4.04 / 4.0:.3f} at the as-built 4.040 kg")


def test_a_lighter_as_built_mass_leaves_the_spar_alone() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    kit = _kit(0.5)
    assert as_built_spar(kit, ("the fuselage socket", 0.99), 4.0, 3.9) is kit


# ------------------------------------------------- review 13q, M3: every branch of the spar's as-built check


def test_an_over_limit_spar_joins_the_fault_of_side_plates_that_already_fault() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    # Arrange: side plates already refused for their own reason
    kit = _Kit(TabReport(TabCheck("plate over the sleeve", 1.3, "wingtip touching", 100.0), "Do not build: plates"))
    # Act
    at_built = as_built_spar(kit, ("the fuselage socket (22 mm) under the centreline moment", 0.995), 4.0, 4.04)
    # Assert: the plates' reason stays and the spar's is added to the fault, not only to the notes
    fault = at_built.side_plates.fault
    assert fault.startswith("Do not build: plates") and "the fuselage socket (22 mm)" in fault
    assert f"{0.995 * 4.04 / 4.0:.3f} at the as-built 4.040 kg" in fault


def test_a_spar_within_its_limit_leaves_an_existing_fault_as_it_was() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    kit = _Kit(TabReport(TabCheck("plate over the sleeve", 1.3, "wingtip touching", 100.0), "Do not build: plates"))
    at_built = as_built_spar(kit, ("the fuselage socket", 0.80), 4.0, 4.04)
    assert at_built.side_plates.fault == "Do not build: plates"


def test_without_a_side_plate_report_an_over_limit_spar_still_refuses_the_kit_and_says_the_plates_are_not_checked(
) -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    at_built = as_built_spar(_Kit(None), ("the fuselage socket", 0.995), 4.0, 4.04)
    assert at_built.side_plates is not None and at_built.side_plates.worst is None
    assert "Do not build" in at_built.side_plates.fault and "the fuselage socket" in at_built.side_plates.fault
    assert "side plates: not checked" in at_built.side_plates.fault


def test_without_a_side_plate_report_a_spar_within_its_limit_is_a_note_that_says_not_checked() -> None:
    from src.tools.aero_cad.cad_packer import as_built_spar
    at_built = as_built_spar(_Kit(None), ("the fuselage socket", 0.80), 4.0, 4.04)
    assert at_built.side_plates is None
    assert "side plates: not checked" in at_built.notes[-1]
