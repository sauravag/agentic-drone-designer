# Gusts and flutter: design

Status: approved (user, 2026-12-16).
Origin: an aerospace engineer's review ("torsional loads from e.g. gusts look problematic") and a Reddit question on the
sim-to-real gap ("gusts and structural flexibility aren't covered yet"). Supersedes the open "gust method" item in
`2026-12-02-kit-fix-design.md`. Sources: primary documents read directly — docs/research/2026-12-16-gust-flutter-sources.md.

## Why

The flight test flies in still air, and the structure is sized for manoeuvre and hover loads only. Nothing checks gust
loads on the wing or tails, nothing checks the aircraft's response to wind, and nothing estimates flutter. A design that
passes today can fail structurally or lose control in its first gusty flight.

## Goals

- Structural gust loads on the wing spar and the horizontal and vertical tails at the standard's gust speeds, as extra
  load cases in the existing spar/tail checks — a gate.
- A flutter estimate for the wing and each tail surface against a sourced margin — a gate.
- The flight test also flies a steady crosswind and a discrete 1-cosine gust, scored on loss of control and limits — a gate.
- Critic fixes for each, like the other gates.

## Non-goals

Continuous turbulence (user choice: not now); a rational 2-DOF flutter analysis (later; this is the empirical first
step); gust loads on fuselage, booms and VTOL lift rotors; ground-handling crosswind.

## Decisions (user, 2026-12-16)

1. **Gust standard: STANAG 4703** (light fixed-wing UAS). Public text: AEP-83 Ed. A v1, Ratification Draft 1 (2014),
   UK MOD. Gust speeds from **UL5.3**: ±15.2 m/s at V_C and ±7.6 m/s at V_Cmax (sea level to 6096 m), vertical **and
   lateral**. Later editions (Ed B 2016, Ed 3 2023) are not public; the code records that the values are Ed A's.
2. **Flutter: empirical first, flagged** — NACA TN 4197 (Martin, 1958) Eq. 18, against the AEP-83 **UL.8** margin of
   **1.22 V_D**. **Gate only where a surface is inside TN 4197's calibrated range** (panel AR 0.5–3, t/c 1–10 %);
   outside it (most wings) the margin is reported as an advisory estimate. The reference designs' margins are computed
   and shown to the user before the gate semantics are locked.
3. **Flight-test cases: steady crosswind and a discrete 1-cosine gust.**
4. **Gate, with critic fixes.**
5. **Tail flutter stiffness from each tail's own structure** — a GJ estimate from its actual build (spar tube,
   balsa/foam panel, film), with sourced material properties, flagged — like the wing's model.
6. **The gust and crosswind cases fly on all three plants** (nominal, sluggish, hot).

## Decisions from the builder check (my calls; check these)

- **Flutter speed basis:** true airspeed throughout. V_f from Eq. 18 at the service ceiling (ISA temperature for the speed
  of sound; the requirement's ceiling, or the existing default when none is declared), compared with 1.22·V_D converted
  to TAS at the same altitude — the convention the wing-reversal check already uses.
- **Gust load factor inputs:** MTOW, sea-level density (worst case for load), wing-only lift slope, tails treated
  separately (CS-VLA 341's allowance).
- **Wing gust load case:** its own load case at V_C and at V_Cmax, with q at that speed and the moment and torque built
  the same way as the existing flight case. If it governs, reference designs get heavier tubes — accepted; goldens are
  re-baselined with the reason.
- **Tail gust loads:** each tail surface takes max(existing R35 load, CS-VLA 425/443 gust increment + 1 g balancing
  load); if no balancing load is available from the trim, the gust increment alone is used and the report says so. The
  tail boom (R26) sees the same load. V-tails: each panel takes the panel-normal component of the vertical gust (cos Γ)
  and of the lateral gust (sin Γ), and is checked for the larger. CS-VLA 443's radius of gyration comes from the
  layout's inertia estimate. Wing loads from a lateral gust (sideslip) are out of scope.
- **EPP / foam wings:** the gust load goes to the structure that already carries the manoeuvre load (the foam wing's
  existing checks and rod); flutter GJ from that same structure.
- **SITL injection:** the gust is a uniform wind pulse in time (distance converted at the airspeed). If the bridge does
  not already pass wind-relative airspeed to ArduPilot, sending it is in scope, so the simulated pitot sees the gust.
- **Flight-test structure:** the crosswind and gust are flown on a straight AUTO leg, not the FBWA doublets. Pass:
  no stall, no loss of control; peak bank and pitch within the autopilot's configured limits; cross-track error and
  altitude return within the existing settling time. The gust cases share the existing gain-retune loop; a retune is
  accepted only if every step and gust case passes on every plant.
- **Failing gates:** like every gate — not converged with the shortfall reported, and the critic tries its fixes; kit
  export is blocked only where it is today (no stock tube fits).
- **Factor of safety below AEP-83 UL2.3's 1.5:** a warning, not a gate (the user sets it).
- **One discrete gust gradient (12.5 c̄)**; MIL-F-8785C's multi-gradient tuning is out of scope.

## Calls made without asking (check these)

- **Load-factor method.** AEP-83 gives gust speeds but no formula ("rational or conservative manner") and lists CS-VLA
  among its source documents, so the gust load factor uses **CS-VLA 341** (Pratt):
  n = 1 + ½ρ₀·V·a·K_g·U_de / (W/S), K_g = 0.88 μ_g/(5.3 + μ_g), μ_g = 2(M/S)/(ρ·c̄·a). Tails use **CS-VLA 425**
  (horizontal, with the downwash factor) and **CS-VLA 443** (vertical, lateral gust). CS-VLA's own gust speeds
  (15.24/7.62 m/s) agree with AEP-83's.
- **Speeds.** V_C = the sized cruise speed; V_D = 1.4·V_C (the project's existing `VNE_TO_CRUISE`, which satisfies CS-VLA
  335's V_D ≥ 1.25 V_C); V_Cmax = 0.9·V_D (AEP-83 UL2.1's upper bound). Gust loads are checked at V_C and V_Cmax.
- **Factors of safety** stay the project's existing ultimate factor; AEP-83 UL2.3 asks ≥ 1.5 for hazardous structure —
  the builder checks the existing value meets it and reports if not.
- **Flutter inputs.** G_E from the wing's computed torsional stiffness, G_E = 6·GJ/(c·t³) (TN 4197 Eq. 12); panel aspect
  ratio, thickness ratio and taper from the layout; p/p₀ at the service ceiling (worst case). Flagged as an estimate:
  TN 4197's data cover panel AR 0.5–3 (missile fins) while UAV wings are AR ~8–14 — the underlying Theodorsen–Garrick
  formula is for high-AR wings, but the empirical calibration is not; the report says so.
- **Crosswind magnitude: 10 kt (5.1 m/s)**, borrowed from CS-VLA 233(a) (no small-UAS flight-test value exists; AEP-83
  only asks for a declared maximum). Flagged as borrowed.
- **Discrete gust shape** from CS-VLA 333(c)(2): U = (U_de/2)(1 − cos(2πs/(25 c̄))), gradient 12.5 c̄, with U_de =
  15.2 m/s at cruise, applied once vertically and once laterally mid-cruise.
- **Flight-test pass criteria:** no stall and no loss of control (AEP-83 UL47.4 asks for the gust response — stall and
  recovery — to be characterised); peak bank and pitch within the autopilot's own configured limits; altitude and track
  recover within the existing settling criterion. Scored like today's steps, across the nominal and perturbed plants.
- **Gusts in SITL** go into the exported JSBSim model (the flight test drives ArduPilot from our JSBSim physics, so
  ArduPilot's own SIM_WIND does not apply).
- **Critic fixes.** Gust structural: the spar/tail tube choice already picks the lightest passing stock, so the new load
  cases select a larger tube automatically; if none fits, the existing "no stock spar fits" path reports it. Flutter:
  raise torsional stiffness (add the balsa D-box, then a stiffer spar); if still short, fail with the shortfall reported.
  Flight gust: the existing gain retune loop first, then the tail-volume rule.

## Acceptance

- Unit tests: the Pratt load factor and K_g against a hand-worked CS-VLA example; the tail gust loads; TN 4197 Eq. 18
  against a hand-worked case; the 1-cosine profile.
- The reference designs (g1, g1_vtail, g2_vtail, g3, EPP) are re-run: each passes, or fails a new gate with the
  shortfall reported. Golden changes are re-baselined with the reason recorded.
- SITL: the crosswind and gust cases fly for every reference design in Docker; results and the report show them.
- Every number in code carries its source (document, edition, clause).

## Left to the builder

Where the gust and crosswind are injected in the JSBSim export (atmosphere wind properties vs scripted events), the exact
recovery thresholds, and how results appear in the Flight test and Critic tabs.
