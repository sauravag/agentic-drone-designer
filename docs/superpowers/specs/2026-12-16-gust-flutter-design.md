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
  and of the lateral gust (sin Γ), and is checked for the larger. CS-VLA 443's yaw radius of gyration K is an
  estimate built when the kit is planned (no layout inertia existed; the CAD inertia comes after the kit,
  `fabrication/yaw_inertia.py`, Task 7 fix round 1): sizing's booked mass items placed on the layout, the wing and
  tails as uniform strips across their projected spans at their aerodynamic centres, booms as uniform rods, the
  cruise propulsion at the propeller and every other item (payload, battery and fuel included) as a uniform rod
  along the fuselage; K = sqrt(I_zz/M) about that estimate's CG, l_t the x distance to the surface's aerodynamic
  centre. K_gt falls back to its 0.88 upper bound when no breakdown is booked, and for the EPP tail spars, which
  sizing books before its breakdown exists. Wing loads from a lateral gust (sideslip) are out of scope.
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

## Wing root capacity (addendum, 2026-12-16)

Status: the user's decisions below are binding (2026-12-16). Items marked **(my call)** have not been checked by the
user yet. Evidence: the Task 6 report (`.superpowers/sdd/2026-12-16-gust-flutter/task-6-report.md`) and the options
study's read-only probes (`root_cap.py`, `root_tc.py`, `nest.py`, `base_mass.py`). The probes ran the repo's own code
with the uncommitted Task 6 gust cases on saved g1 (`tests/data/kit_designs/g1`, fitted pod).

### Why

Task 6 is blocked. When the wing gust cases are switched on, the kits of the reference designs are refused. The cause
is the spar depth at the wing joint: it caps the root tube's OD, and the V_C gust (U_de 15.2 m/s, AEP-83 Ed A UL5.3)
sets g1's load factor to n = 6.227 up and −4.227 down, against n_limit 4 (Task 5 notes). R25 interaction ratio of the
stiffest stock tube that fits the joint depth (above 1 fails):

| design | depth at joint | tube | existing cases | with gusts |
|---|---|---|---|---|
| saved g1 | 15.3 mm | 14×12 | 0.720 | 1.107 |
| saved g2 | 29.6 mm | 28×24 | 0.805 | 1.045 |
| saved g2_vtail | 30.9 mm | 28×24 | 0.897 | 1.154 |
| saved g1_hand | 31.7 mm | 28×24 | 0.258 | 0.561 (passes) |

The live references fail as follows. g1 and g1_vtail lose their kits ("no stock tube fits the wing at y = 0.059 /
0.063 m"). g1_epp_hand no longer sizes: the closure checks insertion, and the 55 mm from skin to centreline is less
than 3 × OD for a 20 mm tube, while the 18 mm tube that does fit is too weak. Three findings shape the fix:

- **The shortfall extends past the root.** On g1, the deepest stock tube that fits also fails at y ≈ 0.217 m (12×10,
  ratio 1.030). A fix at the root alone moves the refusal outboard (seen at y = 0.267 m).
- **Only a member that crosses the skin carries the joint moment.** The wing detaches, and its root tube plugs into
  the fuselage socket. Spar caps, a twin spar or a D-box all end at the root rib, so they add nothing at the station
  where g1 fails.
- **The bending capacity each design needs** (multiplier on the deepest fitting tube; an estimate, since the ratio
  is close to the multiplier when bending dominates): g1 1.107 on 14×12, g1_vtail ≈ 1.375, g1_epp_hand ≈ 1.425 on
  18×16.

### Decisions (user, 2026-12-16)

1. **Add structure capacity.** Do not accept lost kits, and do not soften the gust gate.
2. **Bonded nested insert.** The next-smaller stock tube is bonded inside the tube that the depth caps. At the root it
   runs through the skin into the socket. It needs an overlap of at least 3 × OD, and a member may have up to 2
   inserts. The **full combined section** is credited, but only with an epoxy lap-shear strength check over the
   overlap, and that strength must be **sourced**. If no source is found, the insert is still credited, as an
   estimate, and the report warns: "relies on a bonded insert (unverified bond)".
3. **Book the insert mass in sizing**, through the existing as-built closure.
4. **EPP hand-launch wing: an 18 mm insert.** The 18×16 tube takes a 16×14 insert. The insertion is tight (54 mm
   needed of 55 mm available), and the report says so.
5. **Build the thicker root section now, as the second lever.** The root t/c blends to the base section along the
   span. The code does not support this today: each layout has one airfoil, one rib shape, one depth ratio, one
   OpenVSP .dat and one sizing polar. The work touches the layout, the ribs, the OpenVSP wing sections, VSPAERO, the
   sizing drag polar (NeuralFoil per section) and the goldens.

### Lever order

Each lever runs only when the one before it still leaves the wing refused.

1. **Bonded nested inserts** (in the kit and the EPP spar choice, with no knob). A plain stock tube is tried first.
   Only when no plain tube fits and carries the loads at a member's inboard station does the member get one flush
   insert, then a second one nested inside the first. A design that passes today therefore keeps its spar.
   The probes give these numbers:
   - g1: 0.689 at the joint and 0.664 at y = 0.217 m, with one insert.
   - Section modulus: 14×10 is ×1.61 over 14×12, and 18×14 is ×1.69 over 18×16. That covers the multipliers g1_vtail
     (≈ 1.375) and the EPP wing (≈ 1.425) need.
   - Mass: about +25 g of spar on g1 (an estimate).
2. **Root t/c step**, a new critic knob `root_thickness_scale` (it multiplies the base section's thickness).
   - Step: **+0.03 per step, from 1.00 up to a cap of 1.15** (five steps).
   - Basis (probes on g1, with no inserts): ×1.04 at the joint, faded to the base section by y = 0.4 m, still refuses.
     ×1.06 (t/c 9.2 → ~9.75 %) builds: 16×14 root, 18×16 socket, spar 120 g against 110 g for the no-gust plan.
   - A shorter fade, ending at y = 0.25 m, needs ×1.14. The 1.15 cap covers that worst probed case.
   - Drag: NeuralFoil cd_min at Re 1.97e5 is 0.00911 at ×1.0, 0.00921 at ×1.04 and 0.00949 at ×1.137. Area-weighted
     over the blend, ΔCD0 is below 0.5 % (an estimate). **Measured (Task 6e sizing probe; the form, CD0 rises by
     MISC_DRAG_FACTOR × surface finish × the blend-weighted Δcd_min, is pinned by `tests/test_root_blend.py::
     test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors`):** g1's CD0 rises +0.27 % at ×1.06 and +0.78 % at
     ×1.15 (0.018901 → 0.018953 → 0.019049), so the cap exceeds the 0.5 % estimate.
   - Scope: built-up wings only. It does not help the EPP wing, whose limit is insertion, not depth.
     **Superseded 2026-12-17** (decision "the lever order" below): the EPP wing's limit became the sleeve's foam
     reach, which the thicker root extends, so the EPP wing takes this lever too.
3. **Aspect ratio down**: one step of the existing aspect_ratio knob (÷1.15) per critic iteration, down to its bound
   of 4.0. A lower AR lowers the root moment (∝ √AR) and deepens the root (∝ 1/√AR).
   **Correction to the study:** the study called this the "existing" rule, but no such rule exists today.
   `critic._rule_fixes`, read on 2026-12-16, only raises AR, for the L/D gate. This addendum adds the rule.
4. **Refuse**, with the existing text "no stock tube fits the wing at y = … m", followed by the bending-capacity
   multiplier that the deepest fitting tube still needs with two inserts. For example: "… (the 14 mm tube with 2
   bonded inserts needs ×1.12 its bending capacity)". The multiplier is k = (σ/σ_allow) / √(1/FS² − (τ/τ_allow)²),
   the R25 interaction solved for the bending term.

#### Decision 2026-12-17: the lever order, with the pod widened for the centreline overwrap

- **Why.** Task 6d found that under overload the centreline overwrap (106 mm on g1 at the 6.89 MPa composite row)
  no longer fits between the wing-box plates (92 mm). An internal joiner was considered and **dropped**: the two
  half-axes meet at ~6.5°, so a straight joiner is 17.7 mm off at its far end, and the joiner alone would need ×1.93
  / ×1.22 its capacity. The centreline overwrap stays.
- **Decision (user).** The capacity fix comes before the L/D gate's AR increase. The levers run in this order, each
  only when the one before it still leaves the wing refused:
  1. bonded inserts (Tasks 6a–6d; no knob);
  2. the thicker root, `root_thickness_scale`, to its cap (Tasks 6e/6f; rule-only, not a user setting). It applies
     to the EPP wing too (see below);
  3. the pod widened just enough for the centreline overwrap between the wing-box plates (Task 6f2).
     **Ruling 2026-12-18 (controller, after the Task 6f2 probe; supersedes the Task 6e review's "the kit never
     decides" wording):** the kit pod search keeps widening the pod for the overwrap automatically (R24 / T4-1), as
     it already did, so defaults stay byte-identical (it already sets g1_hand's default pod: 191.0 mm, 174.3 mm
     without it). Task 6f2 makes the widening visible:
     - an overwrap that does not fit refuses with cause `overwrap_gap` (`overwrap.OverwrapGap`), with the needed vs
       the available mm between the plates (the text is unchanged);
     - the growth it drives (the built pod less the pod the same search gives with the overwrap's fit unchecked) is
       booked on `SizingOutput.overwrap_pod_growth` with its cost: pod mass (the kit pod model's 1.50 kg/m² areal
       density, `kit_structure.KIT_POD_AREAL_DENSITY_KG_M2` from scripts/derive_kit_pod_density.py, over the wetted
       area the growth adds: about 44 g on g1_hand, 43 g on g1 at n 6.3) and CD0 (sizing's fuselage term). The pod rows (report and results panel) and the run
       warnings show it; it is reporting only.
     The order "thicker root before wider pod" is the critic's (Task 6g): when the pod grew for the overwrap, or the
     spar capacity fell short, it steps `root_thickness_scale` first and keeps a step only if it reduces that growth
     (`overwrap_pod_growth.growth_m`) or shortfall. Probe (n 6.3 on g1): the search alone gives 182.7 mm at ×1.00;
     ×1.06 gives 166.3 mm. **EPP:** at the sizing model (`size_aircraft`), g1_epp_hand at the ×1.425 gust need is
     refused at the root-thickness cap, not by the overwrap (on sizing's own 106.5 mm pod the insert's overlap reach;
     at the 57.4 mm joint of a 132.5 mm pod the centreline socket, "no stock tube can sleeve the 22 mm spar tube as a
     fuselage socket and carry the 113 N·m centreline moment"); a wider pod moves the joint outboard, and with a
     145.8 mm pod the spar builds (MTOW 2.489 → 2.822 kg, CD0 +4.5 %). So 6f2 adds a rule-only `min_pod_diameter_m`
     (sizing's pod honours it; the kit pod and the EPP kit's spar inputs follow from sizing's pod; not a user setting;
     the LLM cannot propose it; 0 = unset, byte-identical). The critic (6g) sets it only when the root is at its 1.15
     cap and the EPP spar refusal at the root persists. Caveat (6f2 report): the closed g1_epp_hand (3.86 kg) is
     built on a 166.7 mm kit pod already, so 6g must re-derive the trigger and the width on the closed design with
     Task 6's real gust cases;
  4. aspect ratio down (the existing knob, to its bound);
  5. refuse, with the multiplier.
- **One bond constant**: `DEFAULT_EPOXY_LAP_SHEAR_PA` = 1000 psi (Task 6c2) for the overwrap, the inserts and the
  sleeve.
- **The EPP wing takes the thicker root (supersedes "Scope: built-up wings only" in lever 2 and "Not applied to EPP
  foam wings" below).** The EPP root is the continuous tube with the bonded sleeve (decision above). At ×1.425 it is
  refused because the foam admits the 18 mm sleeve only to y = 154.8 mm; a thicker root is exactly what extends that
  reach. So the blend law also scales the EPP wing's foam depth envelope (`spar_tube.wing_foam_depth_at`, Task 6e),
  sizing selects the EPP spar on it, and the critic's thickness step is open to the EPP wing. Pinned by
  `tests/test_root_blend.py::test_the_epp_foam_reach_of_the_18mm_sleeve_at_the_reference_scales`: the 18 mm foam
  reach on g1_epp_hand at the 55 mm joint is 154.8 mm at ×1.00, 237.3 mm at ×1.06 and 300.2 mm at ×1.15 (the cap).

#### Decision 2026-12-18 (user, Task 6 fix round 1): a gust rating when the levers stop at a hard limit

- **Trigger.** Any design whose wing-capacity levers stop at a hard requirement limit (6g review I1: the hand-launch
  mass limit, the group limit). Under the real gust cases g1_epp_hand is one: its levers end at 15.5 kg against the
  9.07 kg hand-launch limit.
- **Fallback.** The design is built for the largest V_C gust U <= 15.2 m/s (AEP-83 Ed A UL5.3) that closes within the
  limits (sizes, builds its kit, stays under the mass limit). V_Cmax's gust scales in the same proportion: the spec
  gives it no basis of its own (Ed A's 7.6 m/s is half the V_C value), so it is 7.6 x U / 15.2.
- **Search** (`as_built.gust_rating`): on a 0.1 m/s grid (the standard's own precision) from a floor of 7.6 m/s (the
  standard's lower gust value; a flagged call, below it the design stays refused) to 15.2 m/s, bisected (closing is
  taken as monotone in U), at most 9 closures. It runs with the levers put back where the run's first capacity pass
  found them (the design the user asked for), once per run.
- **Record.** `SizingOutput.gust_rating_ms` (None, and left out of the record, at the full standard); the rule-only
  knob `gust_rating_ms` (never the LLM or the user). The kit and the EPP spar load the rated gusts.
- **Gate.** The capacity gate passes as a warning: "rated to X m/s gust, below STANAG 4703's 15.2 m/s"; the same
  words in the sizing summary (report and results) and the run warnings. A design that meets 15.2 m/s is unchanged.

#### Rulings 2026-12-18 (Task 6 fix round 1)

- **B1.** An `overwrap_gap` refusal is measured by its gap (needed - available, m). A root step is kept only if the
  gap shrinks, and, like the growth, the kit pod search forecasts the gap at the next root scale before the step:
  a step it leaves unchanged is not taken.
- **B2.** No refusal quotes a bending multiplier of 1 or less. When the deepest tube's flush chain carries the
  bending, the refusal is that root's own binding check (insertion, socket, stiffness or the step-down outboard).

### The insert model

- **Section.** An insert is a stock tube whose OD equals its host's ID. Every thin-wall catalogue ID equals the next
  OD, and the socket and step sleeves already rely on this. Bonded flush, the host and its inserts are checked as one
  tube with the host's OD and the innermost insert's ID. This assumes a perfect bond with shared strain, which is why
  the lap-shear check below is required.
- **Torsion.** J is combined the same way.
- **Stiffness is not credited** (R43/R44, reversal, flutter). This is conservative, because the insert only adds
  stiffness. **(my call)**
- **Extent.** All of a member's inserts share one extent **(my call)**:
  - Inboard, the insert starts where the member does. For the root member that is the centreline, so the insert runs
    through the skin into the socket, with a development length equal to the insertion. For an outboard member it is
    the member's R18 overlap start, with a development length of min_insertion_diameters × that member's OD.
  - Outboard, it runs to the last station where the plain member fails, plus a development length L_dev.
    L_dev = max(min_insertion_diameters × host OD, the lap-shear length below), which gives the user's "≥ 3 × OD".
  - The insert must end before the next member's R18 overlap begins, because both would occupy the host's bore.
    If it cannot, that configuration is refused and the next lever runs.
- **Bond check** (in each insert's development lengths, inboard and outboard) **(my call: the formula is a flagged
  estimate)**:
  - The insert's share of the moment is M_i = M · I_i / ΣI, and its share of the torque is T_i = T · J_i / ΣJ.
  - An inner insert takes its load only through the bond outside it. So bond j, between insert j and the tube
    outside it, carries the summed shares of inserts j to n: M_b = Σ_{k ≥ j} M_k and T_b = Σ_{k ≥ j} T_k.
    With one insert, M_b = M_i. **Corrected 2026-12-17: the inner insert loads through the outer bond.** The text
    before had each bond carry only its own insert's share.
  - Through a thin bond at radius r_j (insert j's OD/2), the peak shear stress around the circumference is
    M_b / (π r_j² L), assuming shear stays uniform along the bond. The torque adds T_b / (2π r_j² L).
  - Required: L ≥ FS · (M_b / (π r_j²) + T_b / (2π r_j²)) / τ_lap, the largest over the bonds.
  - A real lap joint peaks at its ends (Volkersen), and this formula ignores that. This is why the 3 × OD minimum
    applies even when the formula asks for less.
  - Hand estimate for g1 at the joint: M 45.7 N·m and a share of 0.378 give M_i ≈ 17.3 N·m and L ≈ 33.2 mm at
    6.89 MPa (`DEFAULT_EPOXY_LAP_SHEAR_PA`, the DP460 sheet's composite row), so the development length is
    42 mm (3 × the 14 mm OD still governs), against ~60 mm of insertion. **Corrected 2026-12-17:** the estimate
    before used the 15 MPa metal-substrate value (L ≈ 15 mm); the insert bond is carbon to carbon (Task 6a ruling).
- **Bond strength.** (**Decided 2026-12-17, user (Task 6c2):** the overwrap joiner bond is sized on the DP460 sheet's
  composite row too, 1000 psi = 6.89 MPa, for the overwrap, insert and sleeve bonds alike
  (`DEFAULT_EPOXY_LAP_SHEAR_PA`); the 15 MPa round-down of the aluminium row below is superseded, and the overwrap lap
  moved with it.) `epoxy_lap_shear_pa` was 15 MPa. It is unsourced: the materials note lists it under "what
  the tool models today".
  - A primary source is required: a datasheet lap-shear value (ASTM D1002 or ISO 4587) for a room-temperature-cure
    laminating or structural epoxy, recorded in `docs/research/`.
  - If the source gives 15 MPa or more, 15 MPa stays, as a conservative round-down, like the carbon-G ruling. The
    overwrap lap then does not move.
  - If the source is lower, the default drops to the sourced value, and the overwrap lap moves too, with the reason
    recorded.
  - If no source is found, 15 MPa stays, flagged as an estimate. Every design with an insert then carries the
    "relies on a bonded insert (unverified bond)" warning in the build sheet, the run warnings and the report.
- **Mass and kit.** Each insert is a cut tube in the kit: role `spar_insert`, label `SP-<side><k>-I<j>`. It is in
  the parts list, the cut list and the build sheet (bond it before the member goes in). Kit mass counts it, so the
  as-built closure books it in sizing (decision 3). The EPP spar's `mass_kg` counts it too.
- **EPP.** The EPP spar choice (`epp_wing_spar`) applies the same fallback, so the closure's insertion-checked path
  finds 18×16 + 16×14 (insertion 54 of 55 mm). The run reports the tight insertion as a note.
  **Superseded 2026-12-17, see below:** the insert in the 18 mm root cannot build on this foam wing.

#### Decision 2026-12-17: EPP root is a continuous 16 mm tube with an 18 mm sleeve

- **Why.** Task 6c found that an insert in the EPP root breaks the reach rule at every overload. The foam thins
  fast, so on g1_epp_hand (joint 55 mm) the 18 mm member runs only from 55 to 155 mm. The 16 mm member's R18
  overlap takes 48 mm of it, which leaves 51.8 mm, less than the insert's 54 mm development (3 × 18 mm).
- **Decision (user, option A).** The next member (16×14) runs continuously from the centreline through the old
  step, and the 18×16 is bonded over its root as a sleeve.
  - The sleeve's span is the flush section 18 over 14 (the continuous tube's ID). Load reaches the inner tube
    through the sleeve bond (the existing bond rule; `DEFAULT_EPOXY_LAP_SHEAR_PA`).
  - Credit, development length and the bond check follow the insert rules. The section is credited to the last
    station where the continuous tube alone fails. The sleeve runs one development length past that.
  - The sleeve must end where the foam still admits its OD (cause `sleeve_reach`). Rule 7 does not apply, because
    there is no step overlap.
  - From the sleeve's end the continuous tube carries alone, and it is checked there like any member start.
  - The sleeve and the continuous tube are booked at their real lengths, with one fewer joint (no R18 overlap at
    the old step).
- **Selection.** For the EPP only, each insert root that fails plain at the joint is built both as a sleeve and
  with inserts, and the lighter that builds is kept (K-36). The sleeve is tried first, so it leads a tied
  refusal. The built-up plan (Task 6b) is unchanged. The sleeve code sits in `spar_insert_plan` beside the insert
  rules.
- **Refusal (ruling, Task 6c fix round 1).** The EPP fallback's refusal comes from the deepest stock tube that fits
  the joint (lever 4): that root's own strongest layout refusal, or, when it carries nothing even with two inserts,
  `capacity_refusal` with its multiplier. Cause, text and multiplier therefore name the same tube. A sleeve
  refusal says what binds: for reach, "the 18 mm sleeve has to reach y = … mm …; the foam admits 18 mm only to
  y = … mm" (or "the continuous … mm tube ends at y = … mm" when that ends first); for bond, "the bonded … mm
  sleeve needs … mm of bond over the continuous … mm tube; the joint gives … mm".
- **Notes.** The insertion note describes the sleeve: "spar root: a 16x14 mm tube continuous from the centreline
  with a bonded 18x16 mm sleeve to y = … mm: insertion … mm of … mm needed (tight)". Every outer member with
  inserts gets its own note (`WingSpar.insert_notes`).
- **Computed result (Task 6c, g1_epp_hand at the 55 mm kit joint; the overload is set through n_limit on the plain
  18×16).**
  - At the gust need, ×1.425, it **still does not build**. The 16 mm tube alone carries only from y ≈ 305 mm, so
    the 18 mm sleeve would have to reach 356.7 mm, and the foam admits 18 mm only to 154.8 mm. That is a
    sleeve_reach refusal, so there is no multiplier.
  - At ×1.15, the lightest is a 16×14 root with a 14×12 insert (0.2035 kg). The sleeve on 16 mm misses: it needs
    379.1 mm against the 351.2 mm admitted.
  - At ×1.02, both 16 mm layouts build, and the insert one is lighter (0.197 kg against 0.206 kg).
  - Under the gusts, the EPP wing therefore reaches the next lever (aspect ratio down, Task 6g). That decision is
    open for the user.

### The blended root section

- **Blend law** **(my call)**:
  - In terms of η = y / semi-span, the scale is s(η) = s_root for η ≤ 0.10. It falls linearly to 1 at η = 0.40, and
    stays 1 outboard.
  - The joint of every reference design lies inside η 0.10 (g1 ≈ 0.06), so the joint gets the full scale. g1's
    fade ends at 0.40 m, as in the probe.
  - The law depends only on the planform, so sizing, the layout, OpenVSP and the kit all see the same wing.
- **Section.** The base section's thickness distribution is scaled about its own camber line, and the camber is
  kept, as the probe did. The camber line, and so the spar line's lean, does not change.
- **Sizing.** The wing's profile drag is the base cd_min plus (cd_min(s_root) − cd_min(1)) × the blend's
  chord-weighted span fraction **(my call: cd is linear in the scale between the two NeuralFoil polars; the probes
  show it is close to linear)**. CL_max stays the base section's (conservative). The tails keep the base polar.
- **Geometry.**
  - The layout carries `root_thickness_scale`.
  - Ribs, the spar depth, the D-box cell and the root fittings use the section at their own station.
  - OpenVSP gets three wing segments (sections at η 0, 0.10, 0.40 and the tip) with a thickened .dat file at the two
    inboard sections. VSPAERO and ParasiteDrag run on that model.
  - **At scale 1.00 every path is byte-identical to today**: a single segment, no extra polar, the same ribs.
- **Not applied** to tails. **Superseded for EPP wings (2026-12-17, see the lever-order decision):** the blend law
  applies to the EPP wing's foam depth envelope and its sizing polar too.

### The critic lever

- A new gate, `wing_capacity`, fails when the kit is refused by the wing spar's station refusal. The packer records
  the refusal's multiplier in `CADArtifacts.wing_capacity_multiplier`.
- An EPP sizing that fails because no spar works (its `SparTubeError` carries the multiplier) becomes a sizing-stage
  failure of kind `wing_capacity`, with the same fixes minus the t/c step. **Superseded 2026-12-17:** with the t/c
  step too (the lever-order decision).
- Its rule fix steps `root_thickness_scale` (built-up wings below the cap), then decreases `aspect_ratio`.
  **Superseded 2026-12-17** (the lever-order decision): `root_thickness_scale` below the cap on any wing, then the
  pod widened for the centreline overwrap (Task 6f2), then `aspect_ratio`.
- When neither can move, the gate is unfixable, and the run ends not converged, with the multiplier in the detail.
- **(my call)** The knob is moved by this rule only: an LLM proposal on it is dropped. This keeps "the LLM never
  does the maths".
- **(my call)** When both gates fail in the same iteration, the structural AR decrease takes precedence over the L/D
  gate's AR increase.
- Kit export is still blocked only by `KitUnavailable`, and now only after two inserts.

### Non-goals

- Spar caps, a twin spar, or crediting the D-box in bending (none of them crosses the joint).
- Thicker-wall stock: no sourced tube of 18 mm OD or less has a wall over 1 mm, except 16×13, which needs 16 mm of
  depth.
- Moving the joint, a centre section, or a wider EPP pod.
- Insert stiffness credit.
- Blended roots on EPP wings or on tails.
- Re-choosing the airfoil.
- g2, g2_vtail and g3 get inserts automatically through the same spar code, but they are Group 3 with no kit for
  other reasons, so there is no acceptance for them.

### Calls made without asking (check these)

- Up to 2 inserts **per member**, all sharing one extent.
- Inserts are only a fallback: they are tried when no plain tube works, so designs that pass are unchanged.
- The bond formula, and L_dev = max(min_insertion_diameters × host OD, the lap-shear length).
- Inserts are not credited in stiffness or flutter.
- The blend law: hold to η 0.10, fade to η 0.40.
- The root t/c step of +0.03 and the cap of 1.15.
- cd is linear in the scale between the two polars, and CL_max is the base section's.
- No blending on EPP wings or tails. **Superseded 2026-12-17 for EPP wings** (user decision, lever order): tails
  only.
- The AR-down rule is new, not existing, and it takes precedence over the L/D AR increase.
- The new gate is `wing_capacity`, and its knob is moved by the rule only.
- This amends the plan's "new knobs: none" for `root_thickness_scale` alone.

### Acceptance

- With the Task 6 gust cases on, at the default knobs: g1 and g1_vtail build kits again, and g1_epp_hand sizes and
  builds through the closure. Each wing has at least one insert where the plain tube fails, and the EPP note states
  the 54/55 mm insertion.
- Unit tests:
  - the flush composite section (14×12 + 12×10 checked as 14×10);
  - the bond length against a hand-worked case;
  - the fallback-only rule (a passing design's spar is unchanged);
  - the refusal text with its multiplier;
  - the blend law and the scaled section (camber unchanged, thickness × s);
  - scale 1.00 byte-identical (layout, ribs, VSP sections, sizing polar);
  - the critic order: inserts, then t/c to 1.15, then AR, then unfixable.
- Every figure is sourced or flagged: the lap-shear source, or the unverified-bond warning; the blend and step
  values as flagged calls.
- Golden moves are recorded with their reasons (Task 17).
