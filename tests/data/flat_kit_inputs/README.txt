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

Cell substituted 2026-12-29 (Task 17a, lane 1's report): g1_hand's records named the LG INR18650 MJ1, removed from the
cells catalogue in e91a34ed (its datasheet gives no continuous rating), so the parts list's wiring could not be checked
("not in the cells catalogue"). The pack was rebuilt, in the same 6S4P arrangement, from the catalogue's Molicel
INR-18650-M35A (the 18650 energy cell that replaced it, 48 g) with the product's own `packs.pack_of`
(scratchpad task17a/tools/substitute_cell.py): bom pack 1.294 -> 1.268 kg, 305.3 -> 300.0 Wh, 21.81 -> 21.60 V, box
152.8 x 76.4 x 50.9 -> 152.4 x 76.2 x 50.8 mm; the sizing record's pack and cell names follow; its masses and its text
notes (which name the MJ1) are left as recorded. The MJ1 is not back in the catalogue.
