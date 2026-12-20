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
| Airframe | auto |
| Airframe layout | pod_boom_tractor |
| Payload | Custom payload |
| Payload mass (kg) | 1.0 |
| Payload power (W) | 15.0 |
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
| liion_specific_energy_wh_kg | 200.0 | 200.0 |  |
| liion_energy_density_wh_l | 250.0 | 250.0 |  |
| liion_max_c_rate | 3.0 | 3.0 |  |
| lipo_specific_energy_wh_kg | 155.0 | 155.0 |  |
| lipo_energy_density_wh_l | 280.0 | 280.0 |  |
| lipo_max_c_rate | 25.0 | 25.0 |  |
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
| MTOW | 4.28 kg |
| Size class (US DoD group) | Group 3 |
| Airframe | fixed wing |
| Layout | Pod-and-boom tractor |
| Launch | runway |
| Propulsion | electric |
| Airfoil | sd7037 |
| Wingspan | 2.03 m |
| Wing area | 0.343 m² |
| Aspect ratio | 12.0 |
| Fuselage (L × D) | 0.89 × 0.13 m |
| Cruise L/D | 18.7 |
| Stall speed (SL) | 13.0 m/s |
| Stall speed at take-off site | 13.0 m/s |
| Loiter speed | 17.2 m/s |
| Empty mass | 1.84 kg |
| Battery mass | 1.44 kg |
| Fuel mass | 0.00 kg |
| Cruise power | 88 W |
| Peak hover power | 0 W |

## Mission energy budget

| Phase | Duration (min) | Propulsive power (W) | Total power (W) | Energy (Wh) | Fuel burned (kg) |
|---|---|---|---|---|---|
| Climb | 3.3 | 273 | 297 | 16.5 | 0.0 |
| Ingress | 13.9 | 64 | 88 | 20.5 | 0.0 |
| Loiter | 120.0 | 62 | 86 | 171.6 | 0.0 |
| Egress | 13.9 | 64 | 88 | 20.5 | 0.0 |

## Propulsion match

| Flight point | Propulsor | RPM | Current (A) | Throttle | Propeller efficiency | Motor efficiency | Tip Mach |
|---|---|---|---|---|---|---|---|
| Climb | cruise | 8086 | 44.7 | 81% | 0.68 | 0.80 | 0.32 |
| Climb (end-of-reserve voltage) | cruise | 8086 | 44.7 | 88% | 0.68 | 0.80 | 0.32 |
| Ingress | cruise | 6073 | 15.6 | 55% | 0.77 | 0.86 | 0.24 |
| Loiter | cruise | 5907 | 15.3 | 53% | 0.76 | 0.86 | 0.23 |
| Egress | cruise | 6073 | 15.6 | 55% | 0.77 | 0.86 | 0.24 |

Hover efficiency is the figure of merit (FM); forward flight is thrust power over shaft power.

### Propulsion estimates

- Generic blade shape: one chord distribution and the NACA 4409 section stand in for every propeller; real propellers of the same diameter and pitch differ by several percent in efficiency.
- Motor constants (winding resistance, no-load current, maximum current) and the KV and ratings derived from them are catalogue estimates; a lift motor's continuous power is taken as 70 % of its peak, and lift thrust ratings are re-derived from that.
- ESC efficiencies and current classes are estimates.
- Cell data (capacity, current limit, voltages) are generic estimates, not a manufacturer's datasheet.
- The hover figure of merit may be about 4-6 % optimistic against published large-rotor data (T-Motor 30-42 in).
- Windmilling drag is not modelled: a propeller gives zero thrust beyond its zero-thrust advance ratio.
- Propeller tables cover tip Mach up to 0.80 and air from 10 km on an ISA+40 day (the highest ceiling and hottest day the requirements allow) to a -30 C sea-level day.

## Bill of materials

| Part | Item | Qty | Unit mass (kg) | Mass (kg) | Power (W) | Cost (USD) |
|---|---|---|---|---|---|---|
| Cruise motor | Outrunner 2212-1713KV | 1 | 0.056 | 0.056 |  | not priced — re-run to price |
| Cruise propeller | Carbon cruise prop 10x8in | 1 | 0.02 | 0.02 |  | not priced — re-run to price |
| Cruise ESC | ESC 60A 2S | 1 | 0.023 | 0.023 |  | not priced — re-run to price |
| Battery | Li-ion 18650 high-drain 2.5Ah 2S16P | 1 | 1.441 | 1.441 |  | not priced — re-run to price |
| Payload | Custom payload (LiDAR mapping unit envelope) | 1 | 1.0 | 1.0 |  | not priced — re-run to price |
| Flight controller | CubePilot Cube Orange+ (ADS-B carrier) | 1 | 0.073 | 0.073 | 2.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| GPS | CubePilot Here3 | 1 | 0.049 | 0.049 | 1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Airspeed sensor | 3DR CAN Airspeed DLVR | 1 | 0.012 | 0.012 | 0.1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Power module | Holybro PM06 V2-14S power module | 1 | 0.024 | 0.024 | 0 (estimate — vendor gives no figure) | not priced — re-run to price |
| RC receiver | TBS Crossfire Nano RX | 1 | 0.001 | 0.001 | 0.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| Datalink (air unit) | Doodle Labs Mini Mesh Rider | 1 | 0.034 | 0.034 | 8 | not priced — re-run to price |
| Total |  |  |  | 2.732 |  |  |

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
| Payload |  | 15.0 W | 15.0 W |  |
| Hotel total |  | 27.1 W | 24.1 W |  |

### Wiring and pod

| Quantity | Value |
|---|---|
| Wiring (sizing estimate) | 0.198 kg (incl. 32 g regulator estimate) |
| Wiring (routed) | 0.222 kg (incl. 32 g regulator estimate) (1.12 x the estimate); the as-built mass books the routed runs |
| Connection table | electrical/connections.csv (from, to, voltage, current, gauge, length, connector) |
| Pod, sized (D x L) | 128 mm x 0.893 m |
| Pod, as built (D x L) | 164 mm x 0.893 m (+36 mm diameter, +0 mm length); the as-built mass and the aerodynamics book this pod |

### Avionics notes

- CubePilot Cube Orange+ (ADS-B carrier): 2.5 W (estimate — vendor gives no figure)
- CubePilot Here3: 1 W (estimate — vendor gives no figure)
- 3DR CAN Airspeed DLVR: 0.1 W (estimate — vendor gives no figure)
- Holybro PM06 V2-14S power module: 0 W (estimate — vendor gives no figure)
- TBS Crossfire Nano RX: 0.5 W (estimate — vendor gives no figure)
- telemetry: builder-supplied regulator (BEC/DC-DC), price not found, 14 g (estimate, in the wiring mass); regulated rail: the part's input range not found - the builder sets the output to its rated input (12 V is the wiring estimate)
- payload: builder-supplied regulator (BEC/DC-DC), price not found, 18 g (estimate, in the wiring mass); regulated rail: the part's input range not found - the builder sets the output to its rated input (12 V is the wiring estimate)


## Aerodynamics and stability (VSPAERO)

| Quantity | Symbol | Value | Unit |
|---|---|---|---|
| Zero-alpha lift | CL0 | 0.2796 |  |
| Lift-curve slope | CLα | 5.807 | /rad |
| Zero-lift drag | CD0 | 0.02425 |  |
| Cruise lift-to-drag | L/D | 16.48 |  |
| Pitch stability | Cmα | -0.8968 | /rad |
| Weathercock stability | Cnβ | 0.06716 | /rad |
| Dihedral effect | Clβ | -0.04367 | /rad |
| Aileron power | Clδa | 0.2689 | /rad |
| Elevator power | Cmδe | -1.182 | /rad |
| Rudder power | Cnδr | -0.0628 | /rad |
| Neutral point | X_np | 0.3388 | m aft of nose |

### Linearised cruise polar

| alpha (deg) | CL | CD | L/D |
|---|---|---|---|
| -4.0 | -0.126 | 0.0248 | -5.1 |
| 0.0 | 0.28 | 0.0272 | 10.3 |
| 4.0 | 0.685 | 0.0419 | 16.4 |
| 8.0 | 1.09 | 0.0689 | 15.8 |
| 12.0 | 1.496 | 0.1083 | 13.8 |

## CAD, mass properties and packaging

| Quantity | Value |
|---|---|
| Static margin | 11.0% |
| CG | 0.319 m aft of nose |
| Interferences | 0 |
| As-built mass | 4.14 kg |
| Laser kit | 0.89 kg, 0 sheets |
| Kit load cases | not checked: cruise-speed torsion, tail gust and landing loads (gear attachment, battery retention) |
| Ixx / Iyy / Izz | 0.0848 / 0.173 / 0.242 kg·m² |
| Ixz | 0.00863 kg·m² |

Files: `oml.step`, `assembly.step`, `oml.vsp3`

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

