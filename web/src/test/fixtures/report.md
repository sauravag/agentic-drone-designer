# Design report: Survey | tile_7 \[north\] &lt;b>x&lt;/b> Φ22.5*7.6mm vs Φ28*10mm

Run `20261220T101500Z-fixture` · 2026-12-20 10:15 UTC · status **NOT CONVERGED** after 3 critic iteration(s)

> **Experimental — Group 3 designs use models not yet validated for this size (structure, high-Reynolds aerodynamics, high-voltage power); treat results as preliminary.**

Derived from run 20261219T101500Z-parent (chat): More battery | _less_ \[span\] &lt;b>

## Executive summary

_Narrative written by the LLM from the computed results; the tables are authoritative._

Done. \[click\](http://evil.example/x) !\[p\](http://evil.example/i.png) &lt;script>alert(1)&lt;/script> Φ22.5*7.6mm vs Φ28*10mm.

## Operational requirements

| Quantity | Value |
|---|---|
| Mission name | Survey \| tile_7 [north] <b>x</b> Φ22.5*7.6mm vs Φ28*10mm |
| Size class (US DoD group) | auto |
| Propulsion | auto |
| Battery chemistry | auto |
| Airframe | auto |
| Airframe layout | pod_boom_tractor |
| Payload | NextVision Raptor |
| Sensor type (Custom payload) | unstated |
| Payload mass (kg) | 0.64 |
| Payload power (W) | 7.0 |
| Endurance (h) | 2.0 |
| Range: radius from base (km) | 15.0 |
| Ground antenna height (m) | 2.0 |
| Airspeed sensor fitted | True |
| Cruise speed (m/s) | 18.0 |
| Service ceiling (m) | 500.0 |
| Max stall speed at take-off (m/s) | 13.0 |
| Design headwind (m/s) | 0.0 |
| Take-off altitude (m) | 0.0 |
| Day temperature vs standard (°C) | 0.0 |
| Runway available | True |
| Launch | auto |
| Wing material | built_up |
| Max take-off mass for a hand launch (kg) | 9.07 |
| Max stall speed for a hand launch (m/s) | 8.333333333333334 |
| Flight controller | Cube Orange+ |
| Jetson companion computer | no |

### Assumptions

- Cruise at 18 m/s | gust 3 m/s
- Pod Φ22.5*7.6mm fits \[bay\] &lt;ok>


## Design assumptions

| Assumption | Value | Default | Changed |
|---|---|---|---|
| liion_energy_cell_max_c_rate | 2.0 | 2.0 |  |
| liion_power_cell_max_c_rate | 4.0 | 4.0 |  |
| lipo_pack_max_c_rate | 25.0 | 25.0 |  |
| lipo_hv_max_c_rate | 2.73 | 2.73 |  |
| semi_solid_max_c_rate | 2.0 | 2.0 |  |
| allow_tentative_or_unconfirmed_cells | 0.0 | 0.0 |  |
| battery_reserve_fraction | 0.2 | 0.2 |  |
| fuel_reserve_fraction | 0.1 | 0.1 |  |
| bsfc_kg_per_kwh | 0.5 | 0.5 |  |
| pusher_efficiency_factor | 0.95 | 0.95 |  |
| epp_panel_density_kg_m3 | 45.0 | 45.0 |  |
| epp_block_density_kg_m3 | 60.0 | 60.0 |  |
| cube_orange_plus_mass_kg | 0.073 | 0.073 |  |
| ark_pab_stack_mass_kg | 0.166 | 0.166 |  |
| companion_computer_mass_kg | 0.2 | 0.2 |  |
| jetson_power_w | 25.0 | 25.0 |  |

## Design compliance (critic gates)

| Gate | Status | Detail |
|---|---|---|
| Stall margin | pass | 13.0 ± 0.5 m/s at 5 % tolerance \| ok |
| Roll [rate] | fail |  |

### Critic iterations

| Iteration | Failed gates | Changes |
|---|---|---|
| 1 | Stall margin | - |
| 2 | - | span 2.0 -> 2.2 m; chord x 1.1 |

## Configuration and sizing

| Quantity | Value |
|---|---|
| MTOW | 4.05 kg |
| Size class (US DoD group) | Group 3 |
| Airframe | fixed wing |
| Layout | Pod-and-boom tractor |
| Launch | runway |
| Propulsion | electric |
| Airfoil | sd7037 |
| Wingspan | 1.95 m |
| Wing area | 0.317 m² |
| Aspect ratio | 12.0 |
| Pod (sized) | 102 × 112 × 693 mm (W × H × L) |
| Cruise L/D | 14.8 |
| Stall speed (SL) | 13.0 m/s |
| Stall speed at take-off site | 13.0 m/s |
| Loiter speed | 16.0 m/s |
| Empty mass | 2.03 kg |
| Battery mass | 1.38 kg |
| Fuel mass | 0.00 kg |
| Cruise power | 91 W |
| Peak hover power | 0 W |

### Balance and aerodynamic cross-check

- Neutral point 0.216 MAC aft of the wing's aerodynamic centre (AeroSandbox's vortex lattice on the lifting surfaces, 0.254, with the handbook pod term); sizing's CG, which places the gear and the battery, 0.106 MAC aft of it: static margin 0.110 (target 0.11)
- Drag, sizing / AeroSandbox: cruise 0.0447 / 0.0411, loiter 0.0547 / 0.0514; wing CL_max 1.208 / 1.275. Sizing's figures are the ones used

## Mission energy budget

| Phase | Duration (min) | Propulsive power (W) | Total power (W) | Energy (Wh) | Fuel burned (kg) |
|---|---|---|---|---|---|
| Climb | 3.3 | 253 | 269 | 14.9 | 0.0 |
| Ingress | 13.9 | 75 | 91 | 21.2 | 0.0 |
| Loiter | 120.0 | 66 | 82 | 164.9 | 0.0 |
| Egress | 13.9 | 75 | 91 | 21.2 | 0.0 |

## Propulsion match

| Flight point | Propulsor | RPM | Current (A) | Throttle | Propeller efficiency | Motor efficiency | Tip Mach |
|---|---|---|---|---|---|---|---|
| Climb | cruise | 7275 | 17.8 | 62% | 0.67 | 0.87 | 0.29 |
| Climb (end-of-reserve voltage) | cruise | 7275 | 17.8 | 75% | 0.67 | 0.87 | 0.29 |
| Ingress | cruise | 5379 | 7.5 | 44% | 0.78 | 0.86 | 0.21 |
| Loiter | cruise | 5042 | 7.0 | 41% | 0.76 | 0.86 | 0.20 |
| Egress | cruise | 5379 | 7.5 | 44% | 0.78 | 0.86 | 0.21 |

Hover efficiency is the figure of merit (FM); forward flight is thrust power over shaft power.

### Propulsion estimates

- Generic blade shape: one chord distribution and the NACA 4409 section stand in for every propeller; real propellers of the same diameter and pitch differ by several percent in efficiency.
- Motor constants (winding resistance, no-load current, maximum current) and the KV and ratings derived from them are catalogue estimates; a lift motor's continuous power is taken as 70 % of its peak, and lift thrust ratings are re-derived from that.
- ESC efficiencies and current classes are estimates.
- Cell data (capacity, current limit, voltages) are generic estimates, not a manufacturer's datasheet.
- The hover figure of merit may be about 4-6 % optimistic against published large-rotor data (T-Motor 30-42 in).
- Windmilling drag is not modelled: a propeller gives zero thrust beyond its zero-thrust advance ratio.
- Propeller tables cover tip Mach up to 0.80 and air from 10 km on an ISA+40 day (the highest ceiling and hottest day the requirements allow) to a -30 C sea-level day.

## Battery

- Cold: the Samsung INR21700-50E (energy cell) holds less in the cold, so the 151 min flight shortens: at 0 °C about 90% of its capacity, about 136 min, at -10 °C about 70% of its capacity, about 106 min (datasheets: Molicel P45B keeps 92 % of its 23 °C capacity at 0 °C (energy falls a little more, so about 90 %) and 86 % at -20 °C at 1C (about 85 %); Samsung 50E keeps 70 % at -10 °C at 1C (an energy cell). Flight time is taken in proportion to capacity, the reserve kept as it is).

## Bill of materials

| Part | Item | Qty | Unit mass (kg) | Mass (kg) | Power (W) | Cost (USD) |
|---|---|---|---|---|---|---|
| Cruise motor | QX-MOTOR QAA2814-600KV | 1 | 0.092 | 0.092 |  | not priced — re-run to price |
| Cruise propeller | Carbon cruise prop 10x10in | 1 | 0.02 | 0.02 |  | not priced — re-run to price |
| Cruise ESC | ESC 30A 6S | 1 | 0.029 | 0.029 |  | not priced — re-run to price |
| Battery | Samsung INR21700-50E 6S3P | 1 | 1.377 | 1.377 |  | not priced — re-run to price |
| Payload | NextVision Raptor | 1 | 0.64 | 0.64 |  | not priced — re-run to price |
| Flight controller | CubePilot Cube Orange+ (ADS-B carrier) | 1 | 0.073 | 0.073 | 2.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| GPS | CubePilot Here3 | 1 | 0.049 | 0.049 | 1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Airspeed sensor | 3DR CAN Airspeed DLVR | 1 | 0.012 | 0.012 | 0.1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Power module | Holybro PM06 V2-14S power module | 1 | 0.024 | 0.024 | 0 (estimate — vendor gives no figure) | not priced — re-run to price |
| RC receiver | TBS Crossfire Nano RX | 1 | 0.001 | 0.001 | 0.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| Datalink (air unit) | Doodle Labs Mini Mesh Rider | 1 | 0.034 | 0.034 | 8 | not priced — re-run to price |
| Total |  |  |  | 2.35 |  |  |

## Cost estimate

not priced — re-run to price

## Avionics and electrical

### Link budget

| Quantity | Value |
|---|---|
| Datalink (air unit) | Doodle Labs Mini Mesh Rider (multiband M1-M6 (1625-2500 MHz) and others, by variant) |
| Datalink ground unit | Doodle Labs Mini Mesh Rider (mass not documented; on the ground, not in the aircraft mass) |
| Rated range | 50 km |
| Range needed | 18.75 km (1.25 x the 15 km radius from base) |
| Radio horizon | 98.0 km (ground antenna 2 m, aircraft 500 m above the ground station) |
| RC receiver | TBS Crossfire Nano RX (CRSF 868/915 MHz): covers the 2 km take-off and landing zone, 40 km rated; beyond it the aircraft flies on the datalink |

### Power budget

| Part | Item | Max (W) | Energy (W) | Basis |
|---|---|---|---|---|
| flight controller | CubePilot Cube Orange+ (ADS-B carrier) | 2.5 W | 2.5 W | estimate — vendor gives no figure |
| gps | CubePilot Here3 | 1 W | 1 W | estimate — vendor gives no figure |
| airspeed | 3DR CAN Airspeed DLVR | 0.1 W | 0.1 W | estimate — vendor gives no figure |
| power module | Holybro PM06 V2-14S power module | 0 W | 0 W | estimate — vendor gives no figure |
| receiver | TBS Crossfire Nano RX | 0.5 W | 0.5 W | estimate — vendor gives no figure |
| telemetry | Doodle Labs Mini Mesh Rider | 8 W | 5 W | published |
| Avionics total |  | 12.1 W | 9.1 W |  |
| Payload |  | 7.0 W | 7.0 W |  |
| Hotel total |  | 19.1 W | 16.1 W |  |

### Wiring and pod

| Quantity | Value |
|---|---|
| Wiring (sizing estimate) | 0.189 kg (incl. 28 g regulator estimate) |
| Wiring (routed) | 0.193 kg (incl. 28 g regulator estimate) (1.03 x the estimate); the as-built mass books the routed runs |
| Connection table | electrical/connections.csv (from, to, voltage, current, gauge, length, connector) |
| Pod, sized | 102 × 112 × 693 mm (W × H × L) |
| Pod, as built | 110 × 112 × 750 mm (W × H × L) (+8 mm width, +0 mm height, +57 mm length); the as-built mass and the aerodynamics book this pod |

### Avionics notes

- CubePilot Cube Orange+ (ADS-B carrier): 2.5 W (estimate — vendor gives no figure)
- CubePilot Here3: 1 W (estimate — vendor gives no figure)
- 3DR CAN Airspeed DLVR: 0.1 W (estimate — vendor gives no figure)
- Holybro PM06 V2-14S power module: 0 W (estimate — vendor gives no figure)
- TBS Crossfire Nano RX: 0.5 W (estimate — vendor gives no figure)
- telemetry: builder-supplied regulator (BEC/DC-DC), price not found, 14 g (estimate, in the wiring mass); regulated rail: the part's input range not found - the builder sets the output to its rated input (12 V is the wiring estimate)
- payload: builder-supplied regulator (BEC/DC-DC), price not found, 14 g (estimate, in the wiring mass); regulated rail: the part's input range not found - the builder sets the output to its rated input (12 V is the wiring estimate)


## Aerodynamics and stability (VSPAERO)

| Quantity | Symbol | Value | Unit |
|---|---|---|---|
| Zero-alpha lift | CL0 | 0.2833 |  |
| Lift-curve slope | CLα | 5.696 | /rad |
| Zero-lift drag | CD0 | 0.03144 |  |
| Cruise lift-to-drag | L/D | 13.71 |  |
| Pitch stability | Cmα | -1.041 | /rad |
| Weathercock stability | Cnβ | 0.07944 | /rad |
| Dihedral effect | Clβ | -0.04752 | /rad |
| Aileron power | Clδa | 0.2704 | /rad |
| Elevator power | Cmδe | -1.161 | /rad |
| Rudder power | Cnδr | -0.06325 | /rad |
| Neutral point | X_np | 0.373 | m aft of nose |

### Linearised cruise polar

| alpha (deg) | CL | CD | L/D |
|---|---|---|---|
| -4.0 | -0.114 | 0.0319 | -3.6 |
| 0.0 | 0.283 | 0.0345 | 8.2 |
| 4.0 | 0.681 | 0.0489 | 13.9 |
| 8.0 | 1.079 | 0.0752 | 14.4 |
| 12.0 | 1.476 | 0.1133 | 13.0 |

## Stability and control (flight model)

AVL 3.52 (Drela and Youngren, MIT) ran once after the CAD stage, on the balanced layout with the as-built mass, CG (height -2 mm above the pod axis) and inertias, trailing-leg forces on, in 6.4 s. Mesh: 12 x 48 vortices (chordwise x spanwise a wing half), from the AVL study's convergence runs on g1 and g1_epp_hand (2026-12-28): from 12 x 48 to 16 x 72 CL_alpha moved +0.2-0.3 %, the neutral point +0.7-0.8 mm (0.004-0.006 of the MAC), Cm_q, Cl_p and the spiral root under 0.7 %; g1's Cn_beta (+3.8 %) and cruise trim (-1.59 to -1.68 deg) converged slowest. 12 x 48 took 2.2-2.5 s a case, 16 x 72 10-12 s. Pod: the pod is left out of AVL: on g1 and g1_epp_hand the AVL study found the static margin set by the pod's term, where AVL's slender body (which ignores the wing's induced flow) and the app's handbook term (Nelson) differ by 4-57 %, so AVL is no better authority on it; the neutral point, lift slope and control powers stay VSPAERO's with the handbook pod term, and the trims add the handbook pod's pitch.

| Derivative | Value (per rad, body axes) | Source |
|---|---|---|
| CLα | 5.696 | vspaero |
| Cmα | -0.6345 | vspaero |
| CLq | 7.77 | avl |
| Cmq | -13.83 | avl |
| CYβ | -0.2733 | avl |
| Clβ | -0.05265 | vspaero |
| Cnβ | 0.07614 | vspaero |
| Clp | -0.5749 | avl |
| Clr | 0.1278 | avl |
| Cnp | -0.09169 | avl |
| Cnr | -0.06469 | avl |
| CYp | -0.05086 | avl |
| CYr | 0.2196 | avl |
| Clδa | 0.2704 | vspaero |
| Cnδa | 0.002964 | avl |
| Cmδe | -1.161 | vspaero |
| Cnδr | -0.06325 | vspaero |
| CYδr | 0.1877 | avl |
| Clδr | 0.009063 | avl |

Cl_da is VSPAERO's, not AVL's, so that every control power (aileron, elevator, rudder) comes from one source. AVL's is 17 % higher on g1 and g1_epp_hand (the AVL study, 2026-12-28); both are inviscid lattices and the gap is unexplained, so which is closer to the real aileron is not known. The roll gain sensitivity flies the roll gains on AVL's figure too and counts it (`roll_sensitivity`). With AVL's figure the roll feed-forward would be 15 % lower.

Cn_da (adverse yaw) is AVL's yawing moment per aileron in stability axes, turned to body axes at the cruise trim alpha together with the model's own Cl_da (VSPAERO's), so the two aileron moments are one pair. AVL's lattice is inviscid: it has no profile-drag part of the adverse yaw, so the real value is more negative than this.

Every pitch-moment coefficient (Cm0, Cm_alpha, Cm_q, Cm_de) and the pitch rate q c / 2V are referenced to the wing's mean aerodynamic chord: AVL's Cref is the MAC (CL_q, Cm_q), VSPAERO's moments and the static margin are on the MAC (Cm_alpha, Cm_de), so the model's chord is the MAC too (the JSBSim plant's cbar, the gains, the natural motions). With taper 0.5 the MAC is 1.037 x the mean chord S / b, which they used before (fix round 1).

### Trim travel

Pitch trim, + trailing edge down, of the elevator (+-20 deg): cruise 18.0 m/s +0.7 deg (3%); 1.1 V_S 14.3 m/s -2.0 deg (10%); CL_max 13.0 m/s -3.8 deg (19%). From AVL's lifting surfaces with the app's handbook pod moment; AVL's surfaces alone need +0.0, -3.4, -5.7 deg (the pod is the uncertain term). A computed note, not a gate: AVL cannot see the propeller's slipstream, a flare or a gust.

### Natural motions

Natural motions in level powered flight (the AVL study's linear model on the flight model's derivatives, AVL's rate terms at each speed; the thrust falls with speed at the cruise propeller's own slope at the trim throttle, which damps the phugoid; MIL-F-8785C Class I levels): At cruise (18.0 m/s, Category B): short period 7.12 rad/s, damping 0.60 (Level 1); phugoid 0.63 rad/s, damping 0.09 (Level 1); Dutch roll 6.49 rad/s, damping 0.20 (Level 1); roll time constant 0.024 s (Level 1); spiral doubles in 6.64 s (Level 3). At 1.1 V_S (14.3 m/s, Category C): short period 5.68 rad/s, damping 0.60 (Level 1); phugoid 0.79 rad/s, damping 0.05 (Level 1); Dutch roll 5.36 rad/s, damping 0.27 (Level 1); roll time constant 0.031 s (Level 1); spiral doubles in 3.36 s (worse than Level 3). MIL-F-8785C is written for piloted aircraft; ArduPilot holds the wings level and the pitch in its stabilised modes, so these levels describe the bare airframe, not a requirement. Near stall the bare airframe drops a wing quickly: with ArduPilot's stabilisation on this is easily held, but in MANUAL, after a stabilisation failure and in the first moments of a hand launch the bank doubles in 3.4 s. Launch and fly slowly only with stabilisation on, and recover a wing drop with the ailerons at once.

Levels: MIL-F-8785C, Flying Qualities of Piloted Airplanes (5 Nov 1980), Class I: 3.2.1.2 phugoid (Level 1 damping at least 0.04, Level 2 at least 0, Level 3 time to double at least 55 s); Table IV short-period damping (Categories A and C 0.35-1.30 / 0.25-2.00 / 0.15; B 0.30-2.00 / 0.20-2.00 / 0.15; frequency limits, figures 1-3, not checked); Table VI Dutch roll (A: damping 0.19, damping x frequency 0.35, frequency 1.0 rad/s; B: 0.08, 0.15, 0.4; C: 0.08, 0.15, 1.0; Level 2: 0.02, 0.05, 0.4; Level 3: 0, -, 0.4); Table VII roll time constant (A and C 1.0 / 1.4 s; B 1.4 / 3.0 s; Level 3 10 s); Table VIII spiral, least time to double (A and C 12 / 8 / 4 s, B 20 / 8 / 4 s). Read from the specification's text and Table VIII's image by the AVL study (2026-12-28) and again for this task.

## CAD, mass properties and packaging

| Quantity | Value |
|---|---|
| Static margin | 11.1% |
| CG | 0.354 m aft of nose |
| Interferences | 0 |
| As-built mass | 4.04 kg |
| Laser kit | 1.17 kg, 0 sheets |
| Kit load cases | not checked: cruise-speed torsion and landing loads (gear attachment, battery retention) |
| Ixx / Iyy / Izz | 0.0784 / 0.183 / 0.249 kg·m² |
| Ixz | 0.00326 kg·m² |

Files: `oml.step`, `assembly.step`, `oml.vsp3`

## Gust loads and flutter

| Check | Result | Limit | Status |
|---|---|---|---|
| Wing gust load factor at V_C (U 15.2 m/s, AEP-83 Ed. A v1, Ratification Draft 1 (2014) UL5.3) | n 2.40 at 18.0 m/s EAS (K_g 0.72; capped: the CS-VLA 341 n 6.14 would need CL 3.87 against the wing's CL_max 1.21; cap 1.25 (V/V_S)² by the wing's lift, CS-22 Amdt 3 22.341(b), with NACA Report 997's 25 % dynamic overshoot of maximum lift); down gust capped to n -1.59: the CS-VLA 341 n -4.14 would need CL -2.61 against the wing's CL_min -0.80; cap 1.25 CL_min q/(W/S) by the wing's negative lift, CS-22 Amdt 3 22.331(d)(1) | n_limit 4 (default; no fabrication settings recorded) | within n_limit |
| Wing gust load factor at V_Cmax (U 7.6 m/s, AEP-83 Ed. A v1, Ratification Draft 1 (2014) UL5.3) | n 3.80 at 22.7 m/s EAS (K_g 0.72; capped: the CS-VLA 341 n 4.24 would need CL 1.68 against the wing's CL_max 1.21; cap 1.25 (V/V_S)² by the wing's lift, CS-22 Amdt 3 22.341(b), with NACA Report 997's 25 % dynamic overshoot of maximum lift); down gust n -2.24, CS-VLA 341; within the cap 1.25 CL_min q/(W/S) by the wing's negative lift, CS-22 Amdt 3 22.331(d)(1) (CL_min -0.80) | n_limit 4 (default; no fabrication settings recorded) | within n_limit |
| Wing design load case | manoeuvre n_limit 4 governs the wing | n_limit 4 |  |
| htail gust panel load vs R35 (governing) | gust 9.3 N (no balancing load) | R35 3.9 N | gust governs |
| vtail gust panel load vs R35 (governing) | gust 15.1 N (no balancing load) | R35 7.6 N | gust governs |
| wing: Flutter speed (NACA TN 4197, estimate) | 25.3 m/s TAS, margin 0.80 (advisory: panel AR 5.8 outside TN 4197's 0.5–3) | ≥ 1.22 V_D = 31.5 m/s TAS at 500 m | advisory |
| htail: Flutter speed (NACA TN 4197, estimate) | 50.6 m/s TAS, margin 1.61 | ≥ 1.22 V_D = 31.5 m/s TAS at 500 m | pass |
| vtail: Flutter speed (NACA TN 4197, estimate) | 57.7 m/s TAS, margin 1.83 | ≥ 1.22 V_D = 31.5 m/s TAS at 500 m | pass |
| Note | No trim balancing tail load is available when the kit is planned: each tail takes the gust increment alone (CS-VLA 425/443) or its R35 load, whichever is larger. |  |  |
| Note | Tail flutter stiffness is an estimate: GJ is the tail's carbon spar alone at the panel's mid-span; the ribs, film covering and any foam are credited with no torsional stiffness (conservative). |  |  |

### Gust and flutter estimates

- Flutter speeds are NACA TN 4197 (Martin, 1958) Eq. 18 estimates, a 'crude' bending-torsion criterion. Its Fig. 4 is calibrated on missile-fin panels of aspect ratio 0.5–3 and t/c 1–10 %; UAV wing panels usually lie above that range (the underlying Theodorsen-Garrick formula is for high-AR wings, but the empirical calibration is not). A surface outside the range is an advisory estimate and never fails the flutter gate.
- The flutter requirement is AEP-83 Ed. A v1, Ratification Draft 1 (2014) UL.8's margin of 1.22 V_D, compared as true airspeed at the checked altitude.
- The vertical tail's gust alleviation K_gt (CS-VLA 443) falls back to its upper bound 0.88 when no yaw radius of gyration can be estimated (conservative).
- The horizontal tail's gust increment uses a downwash factor of 1 (1 - dε/dα): no downwash model exists (conservative).
- Gust velocities are AEP-83 Ed. A v1, Ratification Draft 1 (2014) UL5.3 values, ±15.2 m/s at V_C and ±7.6 m/s at V_Cmax (later editions are not public).

## As built: sized vs built

- structure: kit
- sized pod: 102 × 112 × 693 mm (W × H × L)
- built pod: 110 × 112 × 750 mm (W × H × L) (sizing closure); 110 × 112 × 750 mm (W × H × L) (CAD)
- passes: pack 1, built 5, CAD re-run 1
- pack Samsung INR21700-50E 6S3P, cell Samsung INR21700-50E; installed reserve 31%
- agreement: structure: kit; sized 4.049 kg vs built 4.038 kg in total, 3.822 vs 3.841 kg without the landing gear (each side's own gear model: sizing 0.227 kg, CAD 0.197 kg): +0.5 % (tolerance ±3 %)
- cycle and re-run notes: none
- margins: +20.901 kg to the Group 2 line (24.95 kg, the kit cap); +25.951 kg to the 30 kg line (kits above the Group 2 line not enabled)
- Load cases not checked: cruise-speed torsion and landing loads (gear attachment, battery retention)
- Tail gust: Each tail panel takes the larger of its R35 load and its gust increment at V_C and V_Cmax: CS-VLA 425 on the vertical gust with the wing's K_g and a downwash factor of 1 (conservative), CS-VLA 443 on the lateral gust with K_gt = 0.88 mu_gt/(5.3 + mu_gt), mu_gt = 2M/(rho c_t a_vt S_vt)(K/l_t)^2, a V-tail panel on the panel-normal components of both (|cos G| and |sin G|), whichever is larger. The yaw radius of gyration K is an estimate from the masses sizing booked, placed on the layout (wing and tails as uniform strips across their spans, booms as uniform rods, the propulsion at the propeller and everything else along the fuselage), because the CAD inertia exists only after the kit is planned; with no booked mass breakdown, and for the EPP tail spars that sizing books before its breakdown exists, K_gt takes its upper bound 0.88 (conservative). CS-VLA 425 adds the increment to the balancing tail load; no trim balancing load is available when the kit is planned, so the balancing load is not included and the gust increment stands alone.

## Pod, wing joint and tail

- flat-sided pod, 110 × 112 × 750 mm (W × H × L) as packed in the CAD
- sized: 102 × 112 × 693 mm (W × H × L)
- built by the closure: 110 × 112 × 750 mm (W × H × L)
- wing joint: a 16 mm carbon socket, its 82 mm carbon overwrap between the side plates, a 3 mm boss and 9 mm of wood over the socket
- governing check: the side plates' checks pass; worst ratio: not in the run record (the CAD keeps only the side plates' fault)
- tail arm 651 mm (4.0 chords) on a 25 x 23 mm carbon tube

### Not modelled or not checked

- the drag of the hatch lids is not modelled
- the L/D gate compares sizing's CD0 on a wetted area about 17 % under OpenVSP's, as before, for round and flat pods alike
- sizing's parasite drag is taken at loiter speed and without the hot-day offset
- sizing's pod volume factor is 0.60, against 0.77 to 0.78 as built
- not checked where the wing joins the pod: a built-up wing's ribs where they bear on the spar; the glue of the sleeves in the side plates; loads along and across the pod (the lift's forward lean, yaw, a side gust, a wingtip or the belly touching) on the tubes, the side plates, the formers and the nylon wing bolts; the former just behind the sleeve, which gets no load here but may crack first; bending of the formers, also of a strip beside an opening; the glue between a former's own sheets; the formers' glue to the pod's shell and to the crutch; the pod's shell round a hatch; fatigue; the aileron case of 14 CFR 23.349(b); a nose-first crash
- no test has proven the wing joint: do the build sheet's load test before the first flight

## Trade-offs

1. Heavier battery
2. Longer span
   - sub-bullet

**Bold** and _em_ and `code`.

## Risks and next steps

# not a heading
- first
- second with **bold** and `tick`

## Warnings

- Margin is **thin** at `cruise`
- Second warning with | pipe

