Three Group 1 references as the app closes them on their own kits (tests/test_side_plate_tabs.py): sizing and parts
list of `closure.size_as_built(CASES[case], knobs, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, catalogue)`, written on
2026-12-23 on feat/pod-boom-shape (pod-boom plan, Task 7), pods still round. Knobs: g1 root thickness x1.03, g1_hand
aspect ratio 9.073724, g1_epp_hand its 9.0 m/s gust rating. (g1_vtail, closed with no knobs, was
retired in Task 13g: a V-tail pusher has no wheels.) They are test inputs for the round kits, not
goldens: closing a design takes minutes, and the round kits' tabs must not move with a later design change.

Regenerated 2026-12-28 (Task 13j fix round 1) on the sourced battery model: g1 and g1_hand with the default assumptions; g1_epp_hand with allow_tentative_or_unconfirmed_cells = 1, since on the default (strict) cells its closure does not close (the kit model at about 5.1 kg finds no spar insertion).

Regenerated 2026-12-29 (Task 17a, after Task 16 retired the round kit) in the image (isr-forge:latest), each with
`closure.size_as_built(CASES[case], DESIGN_KNOBS.get(case), ...)` (scratchpad tools/write_closed.py): g1 at the
default knobs, 3.9787 kg in 7 passes, on its flat kit (110.0 x 112.0 x 759 mm); g1_hand at AR 9.073724, 4.0304 kg, and
g1_epp_hand at its 9.0 m/s rating, 2.2148 kg, each one pass on the model estimate with no kit (a round pod gets none).
The two hand-launched records are no longer kits' inputs as closed: the flat-kit fixtures (`tests/pod_fixtures.py`) put
them on a flat pod of their own to test the flat kit's rules (foam, runners) on a lighter aircraft.
