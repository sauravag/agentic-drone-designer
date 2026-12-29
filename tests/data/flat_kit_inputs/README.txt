Test inputs for the SYNTHETIC flat kits of the hand-launched designs (`tests/pod_fixtures.py`: `closed_design` for
g1_hand and g1_epp_hand). The app builds no kit for these designs: they are hand-launched, so their pod is round, and no
laser-cut kit is made on a round pod (Task 16, the user's decision of 2026-12-29; `tests/test_round_pod_no_kit.py`).
These records exist only to put a foam-winged V-tail pusher (g1_epp_hand) and a hand-launched built-up tractor (g1_hand)
on a flat pod, so that the flat kit's rules (foam blocks and runners, the V-tail pusher's boom end, the wing box on a
lighter aircraft) keep their tests.

Pinned 2026-12-29 (Task 17a): the records written on 2026-12-28 by the Task 13j fix round 1 (git df08a5e0,
tests/data/closed_designs/), which the flat-kit tests were calibrated on: g1_hand 4.2277 kg (LG INR18650 MJ1 cells),
g1_epp_hand 3.0670 kg (Amprius SA112). They are not the app's current sizing of these designs and are not to follow it:
regenerate them only deliberately, with the tests that read them.
