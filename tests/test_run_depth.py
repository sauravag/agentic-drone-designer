"""The run-depth choice: the "How thorough?" radio and "skip the simulated flight" map onto the two stage flags."""

from src.ui.run_depth import stage_flags


def test_stage_flags_map_depth_and_skip() -> None:
    assert stage_flags("quick", False, True, True) == (False, False)
    assert stage_flags("full", False, True, True) == (True, True)
    assert stage_flags("full", True, True, True) == (True, False)
    assert stage_flags("full", False, False, False) == (False, False)
