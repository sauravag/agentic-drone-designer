# FPV quadcopter phase — design

Status: approved by the user, 2026-12-03. Planned one step at a time (plan per step, §8).

## 1. Intent

Add a third airframe family to the tool: small FPV quadcopters with a designed carbon-plate frame, built for one of two
uses the user named:

- **Scout** — a cheap, short-range scout that sits alongside the fixed-wing ISR aircraft. It needs GPS, a return home
  when the radio link is lost, and as much flight time as the size allows.
- **Freestyle** — a pilot-flown acro quad. It needs punch (thrust-to-weight) and low weight; GPS is optional.

The user pointed at the Mark4 5-inch carbon kit (analog video, goggles, GPS) as the kind of aircraft meant. The tool
should design aircraft of that class from requirements, the way it designs fixed-wing aircraft today: size it, pick
real parts, design the frame, write the flight-controller settings, fly it in the simulator, and give a parts list,
cost and build files.

## 2. Decisions the user made

| Decision | Choice |
|---|---|
| Uses | Cheap short-range scout, or freestyle flying |
| Flight software | ArduCopter (reuse the ArduPilot settings, failsafe and simulator pipeline) |
| Frame | Designed by the tool: carbon-plate cut files for a CNC carbon service |

## 3. Goals

1. A new airframe topology, `fpv_quad`, selectable in the requirements, the UI and the design agent.
2. A **mission profile** choice for `fpv_quad`: `scout` or `freestyle`, setting the sizing objective and defaults.
3. Sizing driven by hover, punch and flight time, for 3–7 inch props.
4. A catalogue of real FPV parts with sourced figures: motors, props, 4-in-1 ESCs, cells/packs, ArduPilot-capable
   F405/H743 flight controllers, small GPS (M10 class), ELRS receivers, analog cameras, analog video transmitters, and
   goggles (ground kit).
5. A designed frame: layout, arm and plate thicknesses, and DXF cut files for carbon plate, with a build sheet.
6. ArduCopter settings (frame, motors, rate gains, battery, failsafes) and a simulator flight check.
7. Parts list, cost estimate and report, through the existing machinery.

## 4. Non-goals

- Betaflight or INAV output (possible later phase; freestyle pilots may want it).
- Digital video systems (DJI O3/O4, Walksnail, HDZero) — analog only in this phase, as in the reference kit.
- Hexacopters, octocopters, coaxial layouts, cinewhoops/ducted props, and props under 3 or over 7 inches.
- Crash-load modelling of the frame (see §7.4).
- Autonomous scout missions beyond what ArduCopter gives (loiter, return home, waypoints).
- Any change to fixed-wing or quadplane results.

## 5. Anti-goals

- An invented figure anywhere — motor data, prop data, carbon properties, arm thickness floors. Unsourced stays
  `None` and is reported (the project's standing rule).
- A quad that only "works" because the simulator check is weaker than the fixed-wing one.
- FPV code paths leaking into fixed-wing sizing (goldens for g1/g2/g3 and the kit designs must not move).

## 6. Constraints

- ArduPilot runs on the chosen flight controllers only if the board has an official ArduPilot build; the catalogue
  lists only such boards, each with its board-page source.
- The Docker image builds ArduPlane only today (`Plane-4.7.2`, `./waf plane`). It must also build ArduCopter (a
  pinned `Copter-4.x` tag, `./waf copter`, copy `arducopter`). The image grows; build time grows.
- Carbon plate for frames is bought in standard thicknesses (commonly 1.5–6 mm). Sheet sizes, thicknesses, density and
  allowables come from a supplier datasheet with dates.
- Existing rules hold: TDD, golden discipline, CATALOG_VERSION bumps, cost "never invent", Docker gates.

## 7. How it works

### 7.1 Requirements and mission profile

- `airframe_topology` gains `fpv_quad`. `auto` never picks it (FPV is chosen deliberately).
- New fields used only for `fpv_quad`, with validation that rejects them for other topologies:
  - `fpv_profile: scout | freestyle`
  - `prop_size_in` (3–7) or `auto` (the sizing picks the lightest size meeting the goals)
  - `flight_time_min` (scout: required minimum hover-equivalent endurance; freestyle: optional)
  - `thrust_to_weight_min` (freestyle default and scout default come from sourced FPV practice, or the user's stated
    value; see §9)
  - `payload_mass_kg` / `payload_power_w` stay (the camera and VTX are avionics, not payload).
- Fixed-wing-only fields (`cruise_speed_ms > 8`, `combat_radius_km > 1`, stall speed, ceiling) are not required for
  `fpv_quad`; the validator branches on topology, the way it does for quadplanes.
- `dod_group` still applies by MTOW (all FPV quads land in Group 1).

### 7.2 Sizing

A separate solver for `fpv_quad`, not a branch inside the wing solver:

- Mass build-up: frame (from §7.4), 4 motors, 4 props, 4-in-1 ESC, flight controller, GPS (scout; optional
  freestyle), receiver, camera, VTX, antenna, battery, payload, wiring.
- Hover power from momentum theory with the matched prop's BEMT data (`hover_power_w`, prop tables), reusing the
  quadplane lift-rotor matching (`_role(is_lift=True)`, `_hover_points`) and `build_pack`.
- Constraints: thrust-to-weight ≥ the profile's minimum at full throttle on a sagged pack; flight time ≥ the minimum
  at hover (scout); motor and ESC current within ratings at full throttle; pack C-rate within its rating.
- Objective: scout — lightest design meeting flight time and T/W; freestyle — highest T/W at or below the weight cap
  for its prop size, then lightest. **The cap comes from commercial builds (user's decision):** a sourced all-up
  weight per prop size (3–7 inch) taken from published commercial builds of that class, each cited with a date; the
  user may state a lower cap. A prop size with no sourced comparable has no cap and freestyle at that size asks for one.
- Fixed point: every design is matched at its own MTOW (the kit-fix K-38 rule applies here from the start).

### 7.3 Catalogue

New rows, each with a dated source and a price row (or counted as "not priced"):

- **Motors** for 3–7 inch props: KV, mass, internal resistance, no-load current, max current/power, shaft, mount
  pattern (needed by the frame). Datasheet thrust tables are used to check the motor model.
- **Props**: diameter, pitch, blade count, mass, hub; BEMT tables built like the existing prop tables (geometry from
  the maker where published; unsourced geometry → that prop is not offered).
- **4-in-1 ESCs**: continuous/burst current, cell range, mass, mount pattern (20×20 / 30.5×30.5).
- **Flight controllers**: F405/H743 boards with official ArduPilot builds; mass, mount pattern, cell range, OSD.
- **Analog video**: cameras (mass, size class), VTX (power levels, current), antennas; goggles as ground kit.
- **GPS**: M10-class modules with compass (mass, size).
- **Receivers**: ELRS (mass), as ArduPilot's CRSF input.
- **Packs**: FPV LiPo/Li-ion packs (cells, capacity, mass, C-rating, connector) — or built from cells via
  `build_pack` for Li-ion scout packs.

### 7.4 Frame designer

- **Layout**: true-X for freestyle; stretched-X or deadcat for scout (props clear of the camera view). The rule picks
  the layout from profile and prop size; the user can override.
- **Geometry**: wheelbase from prop diameter plus a sourced prop-to-prop clearance; arm length, motor mount pattern
  from the chosen motor, centre stack mount from the ESC and flight controller (20×20 / 30.5×30.5), standoff height
  from the stack.
- **Parts**: bottom plate, top plate, arms (separate or unibody), camera side plates; standoffs and screws as bought
  parts.
- **Arm sizing**: thickness from (a) bending at the arm root under full motor thrust with a safety factor, and (b) arm
  stiffness (first bending frequency above the motor's rotation rate at hover, so the arm does not resonate). Both use
  carbon plate properties from a supplier datasheet.
- **Crash loads**: not modelled. Arm thickness is also checked against a floor taken from commercial frames of the same
  prop size (each frame's datasheet cited); the report says crash loads are not modelled and the floor is a
  comparable, not a calculation.
- **Output**: DXF cut files (reusing `kit_dxf`, nesting on the carbon sheet size), build sheet, frame mass from plate
  area × sourced density, parts CSV, and kit quantities for cost.

### 7.5 ArduCopter output and simulator

- A sibling params generator for Copter: `FRAME_CLASS=1` (quad) / `FRAME_TYPE` (X; deadcat/stretched map to
  sourced ArduPilot frame types), `MOT_*` (thrust expo, hover throttle from the matched prop/motor, spin min/max),
  `ATC_RAT_*` gains (start from ArduPilot's sourced defaults for the prop size class, then tuned by the simulator
  check), `BATT_*`, `INS_HNTCH_*` (harmonic notch from motor rpm), `FS_THR_ENABLE`/`FS_*` failsafes (scout: return home on
  RC loss; **freestyle: land in place** — user's decision, never disarm in the air), GPS settings (scout).
- The Lua RC-loss script is not needed for Copter (ArduCopter's own throttle failsafe covers it); the existing script
  stays Plane-only.
- Simulator: ArduCopter SITL with the JSON physics bridge and a quad flight model (thrust/torque from the matched
  prop/motor data). Checks: scout — take off, hover, loiter, fly out and return home on simulated RC loss, land;
  freestyle — attitude step response in stabilise/acro (overshoot and settling within limits). Pass/fail limits are
  stated with their basis.
- Docker: add the Copter build stage; image tests assert both binaries.

### 7.6 Cost, report, UI and agent

- Parts list and cost reuse the existing cost lines; the carbon plate is priced by whole sheet from
  `data/prices/materials.csv`; goggles are a ground-kit line.
- The report gets an FPV section (layout, arm sizing, T/W, flight time, the crash-loads note).
- UI: `fpv_quad` in the airframe choice, with the FPV fields shown only for it; the frame panel shows the plates.
- Agent: prompt parsing maps "FPV", "quad", "freestyle", "scout quad" to the new topology and profile.

## 8. Phasing

Delivered as four steps, each with its own reference design and gates:

1. **Requirements, catalogue, sizing** — `fpv_quad`, profiles, FPV catalogue, solver; reference designs `fpv5_free`
   (5-inch freestyle) and `fpv7_scout` (7-inch scout).
2. **Frame designer** — layout, arm/plate sizing, DXF, build sheet, frame mass fed back into sizing.
3. **ArduCopter and simulator** — params, Docker Copter build, SITL flight model and checks.
4. **Cost, report, UI, agent** — and the end-to-end gate.

## 9. Left to the builder (with the rule for each)

- Default T/W minimums and flight-time defaults per profile: from a cited source (e.g. a manufacturer's spec or a
  published FPV guide); if none, the field has no default and the user must state it.
- Prop-to-prop clearance and standoff heights: from commercial frame datasheets.
- Simulator pass limits: start from the fixed-wing limits' basis where it transfers; otherwise from ArduPilot tuning
  guidance, cited.
- Which exact parts populate the catalogue: enough to span 3–7 inch with at least three options per role.

## 10. Calls made after the builder check

These settle what the builder asked; each is the controller's call unless marked as the user's.

1. **Separate FPV catalogue and matcher.** FPV motors, props, 4-in-1 ESCs, packs, flight controllers, video and GPS go
   in their own tables (`fpv_*`). A new FPV matcher reuses the hover physics (`hover_power_w`, `_hover_points`, the
   motor model, BEMT tables) but not `_role`/`match_propulsion` — so FPV parts can never become candidates for the
   fixed-wing and quadplane designs, and their goldens cannot move. A 4-in-1 ESC is one part serving four motors.
2. **Parallel FPV types and a separate pipeline branch.** `FpvRequirements`, `FpvSizingOutput` and `FpvBOM` are new
   models; `OperationalRequirements`, `SizingOutput` and `SelectedBOM` are not loosened. `airframe_topology="fpv_quad"`
   routes the pipeline to an FPV branch that skips OpenVSP/VSPAERO/CAD. Records carry a discriminator so old designs
   load unchanged.
3. **Prop data: the generic BEMT blade, scaled to each prop's sourced diameter, pitch and blade count, gated by a
   published thrust table.** Each prop family is checked against at least one maker thrust table (static thrust and
   power at several throttles); a family whose modelled static thrust misses the table by more than 15 % is not
   offered. The 15 % gate is the controller's call (stated in the report as such).
   *Amended 2026-12-04 (user's decision, "Calibrate on maker data"; rulings FR-24 to FR-26).* The uncorrected blade
   failed the gate: maker CT over table CT at the maker's measured rpm was 1.34–1.39 for the 4-inch prop and 1.08–1.19
   for the 7-inch props, so no per-family correction could hold 15 %. The drive model is therefore calibrated **per
   propeller**:
   - A thrust factor on CT and a power factor on CP for each propeller.
   - For each motor family, a series resistance (the ESC and wiring drop) and a throttle exponent (the motor sees
     throttle^exponent × bus voltage).
   - All four terms are fitted, labelled "fitted" and stored with their provenance. No maker publishes them.
   - The fit is held out by motor/KV: each motor's rows are judged on a fit made without them.

   The gate unit becomes the propeller. A prop is offered only if it has maker tables from at least two motors and
   every held-out row lands within 15 % on both thrust and power (V × I). Sizes with no calibrated prop are declared
   gaps. The FPV tables also get their own density axis, bounded by the FPV take-off limits (5000 m, ISA+40). This
   puts real 4–6 inch hover inside the tables without extrapolation. The fixed-wing tables keep their grid.
4. **Simulator plant: a Python rigid-body quad plant on the existing JSON bridge.** Inertia from the frame designer's
   part layout (plates, motors, stack, pack positions); body drag from a flat-plate estimate of the frame's frontal
   and plan area with a sourced flat-plate drag coefficient (cited). The quad flies the same nominal / hot / sluggish
   perturbation set and gain-retry loop as the fixed-wing check.
5. **Phase 1 frame mass:** a sourced commercial frame mass for the prop size (datasheet, cited) stands in until the
   frame designer lands; phase 2 replaces it with the designed frame's mass, and the two FPV reference designs are
   re-baselined then, as a stated step.
6. **Carbon plate figures:** from a published CFRP plate datasheet (modulus, flexural strength, density). If none
   can be sourced, arms are sized by the commercial-frame floor alone and the report says the bending and stiffness
   checks were not run — never an assumed allowable.
7. **Packs: a catalogued FPV pack table with datasheet mass** (LiPo packs as sold: cells, capacity, mass,
   C-rating, connector), not `build_pack`'s assumed specific energy. `build_pack` stays for the fixed-wing designs.
8. **Reference designs:** `fpv5_free` (5-inch, freestyle, cap from the 5-inch comparables, analog video, no GPS) and
   `fpv7_scout` (7-inch, scout, GPS, flight time and T/W from the sourced defaults or, if none, stated in the spec of
   the reference design with "user-stated" basis).

## 11. Risks

- **Catalogue effort**: FPV parts are many and datasheets are thin; motor internal resistance and prop geometry are
  often unpublished. Mitigation: parts without the needed figures are not offered.
- **Simulator fidelity**: a quad flight model is new; a weak model would make the check meaningless. Mitigation: check
  the model against one published motor/prop thrust table before relying on it.
- **Docker image size/time**: the Copter build adds a stage.
- **Golden safety**: all fixed-wing goldens must stay unchanged; enforced by the existing golden tests.
