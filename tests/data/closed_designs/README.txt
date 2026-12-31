Three Group 1 references as the app closes them on their own kits (tests/test_side_plate_tabs.py): sizing and parts
list of `closure.size_as_built(CASES[case], knobs, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, catalogue)`, written on
2026-12-23 on feat/pod-boom-shape (pod-boom plan, Task 7), pods still round. Knobs: g1 root thickness x1.03, g1_hand
aspect ratio 9.073724, g1_epp_hand its 9.0 m/s gust rating. (g1_vtail, closed with no knobs, was
retired in Task 13g: a V-tail pusher has no wheels.) They are test inputs for the round kits, not
goldens: closing a design takes minutes, and the round kits' tabs must not move with a later design change.

Regenerated 2026-12-28 (Task 13j fix round 1) on the sourced battery model: g1 and g1_hand with the default assumptions; g1_epp_hand with allow_tentative_or_unconfirmed_cells = 1, since on the default (strict) cells its closure does not close (the kit model at about 5.1 kg finds no spar insertion).

Regenerated 2026-12-29 (Task 17a, after Task 16 retired the round kit) in the image (isr-forge:latest) with
`closure.size_as_built(CASES["g1"], None, ...)` (scratchpad tools/write_closed.py): g1 at the default knobs, 3.9787 kg in
7 passes, on its flat kit (110.0 x 112.0 x 759 mm). The hand-launched records left this folder: the app builds those
designs no kit, and the synthetic flat kits that test the flat kit's rules on them read their own pinned inputs
(tests/data/flat_kit_inputs/README.txt).

Regenerated 2026-12-30 (Task 17a, the one regeneration after the fix lanes) in the image on 01f87a0d, same script: g1 at
the default knobs, 3.98593 kg in 4 passes, Samsung INR21700-50E 6S3P, 10 x 10 in propeller, on its flat kit (110.0 mm
wide, lengthened 693 -> 750 mm); the record carries the saved cruise torque bound (1.176 N m) and no-load rpm. Since the
user's decision of 2026-12-30 the wheeled g1 is no Group 1 product (Group 1 is built without landing gear); this record
is kept as the input of the wheeled test kit (the flat-kit fixture the kit tests run on).
