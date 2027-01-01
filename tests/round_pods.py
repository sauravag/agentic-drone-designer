"""Wheeled Group 1 aircraft on the round pod they had before the pod and boom plan's Task 13a, for the tests whose subject
is the round pod's code. Belly landers, aircraft with lift booms, payloads inside and old runs still go through that code,
and g1 and g1_vtail (retired in Task 13g) are the cases its hand sums and pins were worked out on. What the switched aircraft look like is
tested in `test_pod_switch.py` and in the files on flat pods.

The shared fixtures `designs` and `matched_g1` size with `round_pods`. ROUND_POD_FILES size live themselves; `conftest`
wraps each of them whole."""

import contextlib
import sys
from typing import Final, Iterator, Optional
from unittest import mock

from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.sizing import mission_solver

ROUND_POD_FILES: Final[dict[str, str]] = {
    "test_avionics_placement": "mast, pitot and boxes on a round pod's top (flat: test_flat_packing)",
    "test_fabrication_tubes": "the spar and its insertion in a round pod (flat: test_wing_joint, test_flat_wing_box)",
    "test_payload_pod_closure": "the pod a payload inside asks for, kit or no kit; its kit design is g1_epp_hand",
    "test_root_choice": "the round kits' search and kit pick the same root",
    "test_wiring": "routing in a packed round pod (flat: test_flat_packing, test_control_servos)",
    "test_payload_invariant": "every catalogue payload in a round pod sized for it",
    "test_pod_weight": "the weight rates, on the battery that the round g1 carries (3S8P)",
    "test_rematch_on_its_bus": "the closure's bus differs from the matcher's own choice on the round-pod pusher its "
                               "figures were worked on (2.942 kg); on the flat pod (2.707 kg) the two agree",
}


def _forget_closures() -> None:
    """A closed design is cached by its inputs, which do not say what a test has patched."""
    closure = sys.modules.get("src.tools.as_built.closure")
    if closure is not None:
        closure.size_as_built.cache_clear()


@contextlib.contextmanager
def round_pods() -> Iterator[None]:
    with mock.patch.object(mission_solver, "round_pod_reason", lambda *_: "a test of the round pod"):
        yield


def size_on_a_round_pod(req: OperationalRequirements, overrides: Optional[dict[str, float]] = None) -> SizingOutput:
    """`req` sized on the round pod whatever the rule says. For the EPP wing studies pinned on g1_epp_hand (and the
    Raptor pusher) as they sized before the hand-launched EPP pusher got its flat pod (Task 1 of the hand-launched flat
    pod plan, 2026-12-31): their subject is the foam wing and its spar, and their figures are the round-pod design's
    until the flat design settles (that plan's Task 8)."""
    with round_pods():
        return mission_solver.size_aircraft(req, overrides)


@contextlib.contextmanager
def round_pods_for(module: str) -> Iterator[None]:
    if module not in ROUND_POD_FILES:
        yield
        return
    _forget_closures()
    with round_pods():
        yield
    _forget_closures()
