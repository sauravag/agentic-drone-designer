"""Wheeled Group 1 aircraft on the round pod they had before the pod and boom plan's Task 13a, for the tests whose subject
is the round pod's code. Belly landers, aircraft with lift booms, payloads inside and old runs still go through that code,
and g1 and g1_vtail are the cases its hand sums and pins were worked out on. What the switched aircraft look like is
tested in `test_pod_switch.py` and in the files on flat pods.

The shared fixtures `designs` and `matched_g1` size with `round_pods`. ROUND_POD_FILES size live themselves; `conftest`
wraps each of them whole."""

import contextlib
import sys
from typing import Final, Iterator
from unittest import mock

from src.tools.sizing import mission_solver

ROUND_POD_FILES: Final[dict[str, str]] = {
    "test_avionics_placement": "mast, pitot and boxes on a round pod's top (flat: test_flat_packing)",
    "test_fabrication_tubes": "the spar and its insertion in a round pod (flat: test_wing_joint, test_flat_wing_box)",
    "test_payload_pod_closure": "the pod a payload inside asks for, kit or no kit; its kit design is the round g1_vtail",
    "test_root_choice": "the round kits' search and kit pick the same root",
    "test_wiring": "routing in a packed round pod (flat: test_flat_packing, test_control_servos)",
    "test_as_built_closure": ("a closure that settles on a ready kit, its fixed point and its cycles: no flat "
                              "reference does so yet (g1 at root 1.00 has no kit, at 1.06 a kit that is not ready; "
                              "g1_vtail cycles). The flat closure: test_pod_switch"),
    "test_cad_rerun": ("the CAD re-run's mechanics on a design that closes on a ready kit, which no flat reference "
                       "does yet: a cycle-resolved one skips the re-run. The flat re-run's rule: test_pod_switch"),
    "test_payload_invariant": "every catalogue payload in a round pod sized for it",
    "test_pod_weight": "the weight rates, on the battery that the round g1 carries (3S8P)",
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


@contextlib.contextmanager
def round_pods_for(module: str) -> Iterator[None]:
    if module not in ROUND_POD_FILES:
        yield
        return
    _forget_closures()
    with round_pods():
        yield
    _forget_closures()
