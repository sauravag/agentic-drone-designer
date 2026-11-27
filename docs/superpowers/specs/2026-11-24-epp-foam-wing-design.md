# EPP foam wing and tail for Group 1 hand-launched aircraft — design

Date: 2026-11-24. Status: approved by the user 2026-11-25 ("Proceed with epp design"). Builder check done; answers folded in (marked "user" or
"controller's call"). Queue position (user, 2026-11-25): next, ahead of electrical/avionics phase 2, control hardware and the builder's
pack (the earlier 2026-11-24 order put it after those).
Research basis: `docs/research/2026-11-21-airframe-materials.md` (sections 2, 6.1, 7).
Follows: airframe layouts phase 2 (`docs/superpowers/specs/2026-11-22-airframe-layouts-design.md`), which adds hand
launch, `launch_method`, gear kind "none", the folding-prop note and the 30 % laminar assumption for hand launch.

## 1. Intent

Group 1 field drones are commonly built with expanded polypropylene (EPP) flying surfaces on carbon spars. EPP shrugs
off hand launches and belly landings, which a film-covered balsa rib wing does not. The user wants the tool to design
and output that build: bare EPP wing and tail panels on the existing carbon spars, with the existing plywood fuselage.

## 2. Goals (user's decisions, 2026-11-24)

1. EPP is a wing and tail material for **Group 1 only**. **Hybrid build**: bare EPP wing and tail panels on the
   existing carbon spars; the fuselage stays plywood as today. **No EPO.**
2. Use the research note's EPP estimates. The foam gets **no bending or torsion credit**: the carbon spar carries
   everything, as today.
3. **Hand launch and belly landing only.** A tractor must have a **folding propeller**; a pusher layout is fine.
4. **Hand-launch limits on mass and stall speed become editable assumptions, for every hand-launched design** (not
   only EPP).
5. An **EPP nose block** and an **EPP belly pad**.
6. **Route-neutral output**: a STEP file per foam part, root and tip DXF profiles, and a build sheet. **No build-route
   selector** yet (hot wire, CNC, moulding are all the builder's choice).
7. For foam parts, **foam crush and bonded-length checks replace the plywood bearing checks**.
8. A **bare-foam drag penalty**, flagged as an assumption.
9. Approach **A** (user's pick): EPP is a wing-material choice on the mission (section 5).

## 3. Non-goals

- EPO, foam fuselages, sheeted or skinned foam (glass/carbon skins), moulded-part design (moulds, tooling).
- A material library or refactor of the wood/carbon settings (approach B; revisit when Group 2 composites come).
- EPP for Group 2/3, quadplanes or runway take-off.
- A build-route selector or route-specific outputs (G-code, hot-wire templates with lead-ins).
- Coupon testing; the foam values stay the research estimates, flagged.

## 4. Anti-goals

- Crediting the foam with any bending or torsion stiffness or strength.
- Letting an EPP design through that is not Group 1, not hand-launched, or a tractor without a folding prop.
- Changing any existing (`built_up`) design: golden snapshots and reference outputs stay byte-identical (the editable
  hand-launch limits default to today's constants, so no value moves).
- Hiding assumptions: every estimated foam value, the drag penalty and the hand-launch limits are listed as
  assumptions in the report.

## 5. Approaches

- **A. Mission-level `wing_material` choice (picked).** One new requirement field read by sizing, the aero analysis,
  the packer and the kit builder, following the `launch_method` pattern. Smallest consistent change.
- **B. Material library first.** Material records per component, EPP as first non-wood entry. Rejected for now: it
  rewrites the kit and stiffness chain for one new material; better done when Group 2 composites give a second.
- **C. Kit-only setting.** Rejected: sizing would size a balsa wing while the kit builds a foam one, so mass and drag
  disagree.

## 6. Decided design

### 6.1 Requirements and validation
- `OperationalRequirements.wing_material: Literal["built_up", "epp"] = "built_up"`.
- `"epp"` requires a fixed wing with `resolved_launch_method == "hand"`; otherwise a readable validation error
  ("EPP wings are for hand-launched Group 1 fixed-wings").
- (Controller's call) `"epp"` is allowed only on layouts whose kit parts exist (`BUILT_LAYOUT_PARTS`: today the
  conventional tractor and the single-boom V-tail pusher); other layouts get a readable validation error and the UI
  select is disabled for them. Each later layout phase extends EPP when it adds its kit (elevons, inverted V).
- EPP + tractor propeller: the design always carries the folding-propeller requirement (BOM note, build sheet,
  report), not only when the belly clearance needs it. Pusher: unchanged (phase 2 already flags hand-launched
  pushers for a folding prop; a folded prop counts as clear in the belly-pad check, controller's call).
- Group 1 is enforced through the hand-launch mass limit (6.2), which can never exceed the Group 1 ceiling.
- Parser: "EPP", "foam wing" map to `wing_material="epp"`; the UI form gets a Wing material select, enabled when the
  launch is hand. The parse summary echoes it.

### 6.2 Editable hand-launch limits (all hand-launched designs)
- New requirement fields, used only when the launch resolves to hand:
  - `hand_launch_max_mtow_kg`, default `HAND_LAUNCH_MAX_MTOW_KG` (9.07 kg, the Group 1 ceiling), `0 < x <= 9.07`.
  - `hand_launch_max_stall_speed_ms`, default `HAND_LAUNCH_SPEED_MS / HAND_LAUNCH_STALL_MARGIN` (8.33 m/s).
- Sizing uses these instead of the constants (the effective stall cap is the lower of `max_stall_speed_ms` and the
  hand-launch cap; exceeding the mass limit is a readable sizing/critic failure, as today).
- The SITL throw speed follows the stall cap: `throw = HAND_LAUNCH_STALL_MARGIN x cap`, so editing the cap keeps the
  simulated launch consistent with the sizing.
- Shown in the UI under hand launch and listed in the report's assumptions.

### 6.3 Foam properties (fabrication settings, editable; research estimates)
| Setting | Default | Basis |
|---|---|---|
| `epp_panel_density_kg_m3` (wing, tail, control surfaces) | 45 | research 2.1 |
| `epp_block_density_kg_m3` (nose block, belly pad) | 60 | research 2.1 |
| `epp_panel_crush_allow_pa` | 0.21 MPa | 10 % strain, interpolated 30→60 g/l (0.12→0.30 MPa) |
| `epp_block_crush_allow_pa` | 0.30 MPa | 10 % strain at 60 g/l |
| `epp_shear_allow_pa` | 0.30 MPa | [Est] about 0.7 x tensile, lower bound; also the bond-line limit |

Loads use the existing safety factor 1.5 and n_limit 4. All five are flagged "estimate, coupon test recommended".

### 6.4 Sizing
- **Mass:** for EPP, wing and tail structure mass is foam volume x the panel density (per unit planform area about
  0.68 x t/c x mean chord, research 6.1) plus a carbon spar allowance; no film, ribs, stringers or D-box. The kit's
  as-built mass must agree with the sizing mass within the existing gate tolerance.
- **Drag:** a bare-foam penalty `EPP_SURFACE_DRAG_FACTOR = 1.15` multiplies the wing and tail profile drag, on top of
  the 30 % laminar hand-launch assumption, in **both** sizing and the VSPAERO parasite build-up, so the L/D gate
  compares like with like. A named constant, listed in the report's assumptions as unverified.
- Gear: none (hand launch, belly landing), as phase 2 already does.

### 6.5 Kit: EPP path (replaces ribs and covering on foam surfaces only)
- **Wing panels:** one foam core per wing half, split into equal segments no longer than
  `epp_max_panel_length_m` (default 1.0 m, editable), slid on the continuous spar and glued. Spar channel at the
  spar's chord station, sized to the tube OD plus a glue clearance; tube sizing (R24–R25), joint, pin and bolt
  unchanged.
- **Control surfaces** (ailerons, elevator/rudder or ruddervators) cut from the same core at the hinge line,
  bevelled, tape-hinged; servo pockets cut into the panel.
- **Plywood root rib kept** at the fuselage joint (bonded to the foam root face). It still carries the anti-rotation
  pin and wing bolt, and the existing plywood checks still apply there. Likewise the V-tail root block (VR-1).
- **Tail panels** as the wing, on the tail spars.
- **Nose block** (60 g/l): pusher, a conformal block on the pod nose ahead of the gimbal bay; tractor, a chin bumper
  under the motor mount, ahead of the gimbal turret.
- **Belly pad** (60 g/l, `epp_belly_pad_thickness_m`, default 15 mm): conformal to the pod belly from the gimbal bay
  aft to the wing trailing edge. Check: at the belly-landing attitude phase 2 uses, the pad touches first and the
  gimbal turret, the propeller (folded for a tractor, tip for a pusher) and the tail clear the ground; otherwise a
  readable refusal naming what strikes.
- Removed on EPP surfaces: ribs, stringers, LE/TE stock, film, D-box. The fuselage and its laser sheets are
  unchanged.
- **Stiffness (user, 2026-11-24: bigger tube):** R43/R44 checks unchanged, tube alone (no foam credit); the balsa
  D-box fallback does not apply to EPP. For EPP only, a new stiffness step: starting from the strength-sized tube
  (R24–R25), step up through the tube stock until R43 and R44 pass. Strength sizing itself is unchanged; the
  stiffness step can only make the tube larger. The sizing spar allowance follows the stiffness-sized tube. If the
  largest stock tube fails, there is no kit, with the reason. Built-up wings keep today's D-box path unchanged.

### 6.6 Foam checks (replace plywood bearing checks for foam parts)
Wherever a tube or rod bears on a part that EPP replaces (wing and tail rib spar holes), the plywood bearing check is
replaced by:
- **Crush:** the panel's limit load (n_limit x SF) bearing on the spar through the channel, per unit span
  (w(y) / d), must not exceed the panel crush allowable.
- **Bonded length:** the panel's limit lift and pitching moment (airfoil Cm0 plus control deflection) must be carried
  by bond shear over the channel perimeter x bonded length, not exceeding `epp_shear_allow_pa`.
- **Belly pad** (controller's call, flagged): energy check at belly landing. Sink speed 1.5 m/s at the MTOW; the
  kinetic energy must be absorbed within a stroke of 50 % of the pad thickness, over the contact patch at the
  5° nose-up attitude (pad width x the pad length within that stroke), without exceeding the block crush allowable.
- **Nose block** (controller's call, flagged): frontal (nose-in) impact at the stall speed; same energy method over
  the block's frontal area with a stroke of 50 % of its length. Default size 40 mm long, conformal to the nose
  (pusher) or the chin under the motor mount (tractor); `epp_nose_block_length_m` editable.
Each failure takes the existing readable "no kit" path, naming the part and the check.

### 6.7 Outputs (route-neutral)
- `kit/foam/<label>.step` per foam part (panels, control surfaces, nose block, belly pad), aircraft-frame geometry
  with the spar channel and servo pockets.
- `kit/foam/<label>-root.dxf` and `<label>-tip.dxf`: the section profile at each end of each panel, in millimetres,
  with the spar channel, hinge line and a chord reference line.
- Build sheet: a foam-parts table (label, density, volume, mass, span, root/tip chord, channel size), assembly steps
  and the flagged assumptions. Plywood fuselage sheets as today.
- Mass properties: foam parts enter the kit mass from their solids x density.

### 6.8 Reference design and gate
- New example `G1_EPP_HAND` (hand-launched G1, EPP; user 2026-11-27: the single-boom V-tail **pusher**, because a
  tractor's chin bumper cannot pass the nose-in check with the motor at the nose — EPP tractors stay allowed and get a
  readable no-kit; user 2026-11-26: a smaller EPP
  mission, 0.5 kg payload and 1 h endurance, because the 1 kg / 2 h G1 hand-launch mission does not close with an
  honestly sized spar) in `EXAMPLE_MISSIONS` and
  `tests.reference_designs.CASES`.
- Gate: host and Docker suites; the full `--spec` pipeline for the EPP example converges, the kit builds and SITL
  passes; golden snapshots of existing designs unchanged.

### 6.9 Interaction with propulsion matching (added 2026-11-25, after phase 1 of
`docs/superpowers/specs/2026-11-24-propulsion-electrical-avionics-design.md` merged)
- The folding-propeller requirement is already enforced by the matching search for every hand launch: the BOM
  carries a real folding propeller part, not only a note. EPP inherits it; the 6.1 rule stays as a validation
  backstop and the build-sheet note.
- Sizing uses matched propulsive efficiencies; the bare-foam drag factor (6.4) enters the drag the matching
  search sees, so propulsion is matched to the foam aircraft. No separate propulsion change.
- Kit gate risk: after the propulsion re-baseline the built-up G1 hand-launch design no longer builds a kit
  (aileron reversal 26.9 vs 29.0 m/s with the balsa D-box). The EPP stiffness step (6.5) targets exactly that.
  If the `G1_EPP_HAND` kit is blocked by a pre-existing kit limit unrelated to EPP (e.g. the G1 fuselage crutch
  slot), the build reports it to the user instead of changing kit limits (user, 2026-11-25: kit fixes are a
  separate branch).

## 7. Left to the builder
- The spar allowance in the sizing mass model (as long as the as-built mass agrees within the gate).
- Glue clearance, servo-pocket size, hinge bevel, panel split detail.
- File naming within `kit/foam/`, the build-sheet layout.
