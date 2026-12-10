# Later-queue re-baseline notes

One line per golden, pinned value or reference figure that moves, with the reason.

- G3: sizing goldens gain `power_module_gap` (structured field, no value moved). Files: `tests/data/golden/propulsion_matching/{g1,g2,g3}/sizing.json` (g1, g2: null; g3: "hv_bus", because g3's avionics notes hold the HV bus note "no COTS power module covers the 210 V bus", which is exactly what the legacy derivation from note text gives). `FIXED_WING_GOLDEN_DIGEST` updated.
- F (Task 5): g1 worked example (`docs/research/2026-12-02-g1-cost-worked-example.md`) moves from $11,617.54 - $18,996.80 with 8 lines not priced to $11,744.22 - $19,201.45 with 5: new sourced price rows for the 2S motor, BMS and XT90 (retrieved 2026-12-10). The ESC stays "no estimate" (no sourced 60-90 A airplane ESC at 2S).
