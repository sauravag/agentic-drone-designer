# Design report: Survey | tile_7 \[north\] &lt;b>x&lt;/b> Φ22.5*7.6mm vs Φ28*10mm

Run `20261220T101500Z-fixture` · 2026-12-20 10:15 UTC · status **NOT CONVERGED** after 3 critic iteration(s)

> **Experimental — Group 3 designs use models not yet validated for this size (structure, high-Reynolds aerodynamics, high-voltage power); treat results as preliminary.**

> **Kit not ready to build.** Do not build this kit: it was saved before the check of the side plates' tabs, which carry the wing. Re-run the design to check them.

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
| MTOW | 3.18 kg |
| Size class (US DoD group) | Group 3 |
| Airframe | fixed wing |
| Layout | Pod-and-boom tractor |
| Launch | runway |
| Propulsion | electric |
| Airfoil | sd7037 |
| Wingspan | 1.75 m |
| Wing area | 0.256 m² |
| Aspect ratio | 12.0 |
| Fuselage (L × D) | 0.81 × 0.12 m |
| Cruise L/D | 17.7 |
| Stall speed (SL) | 13.0 m/s |
| Stall speed at take-off site | 13.0 m/s |
| Loiter speed | 16.7 m/s |
| Empty mass | 1.46 kg |
| Battery mass | 1.08 kg |
| Fuel mass | 0.00 kg |
| Cruise power | 67 W |
| Peak hover power | 0 W |

## Mission energy budget

| Phase | Duration (min) | Propulsive power (W) | Total power (W) | Energy (Wh) | Fuel burned (kg) |
|---|---|---|---|---|---|
| Climb | 3.3 | 203 | 219 | 12.2 | 0.0 |
| Ingress | 13.9 | 50 | 67 | 15.4 | 0.0 |
| Loiter | 120.0 | 47 | 63 | 127.0 | 0.0 |
| Egress | 13.9 | 50 | 67 | 15.4 | 0.0 |

## Propulsion match

| Flight point | Propulsor | RPM | Current (A) | Throttle | Propeller efficiency | Motor efficiency | Tip Mach |
|---|---|---|---|---|---|---|---|
| Climb | cruise | 9895 | 22.3 | 80% | 0.63 | 0.87 | 0.31 |
| Climb (end-of-reserve voltage) | cruise | 9895 | 22.3 | 87% | 0.63 | 0.87 | 0.31 |
| Ingress | cruise | 6911 | 8.4 | 53% | 0.76 | 0.88 | 0.22 |
| Loiter | cruise | 6669 | 8.1 | 51% | 0.74 | 0.87 | 0.21 |
| Egress | cruise | 6911 | 8.4 | 53% | 0.76 | 0.88 | 0.22 |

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
| Cruise motor | Outrunner 2212-1288KV | 1 | 0.056 | 0.056 |  | not priced — re-run to price |
| Cruise propeller | Carbon cruise prop 8x8in | 1 | 0.012 | 0.012 |  | not priced — re-run to price |
| Cruise ESC | ESC 30A 3S | 1 | 0.019 | 0.019 |  | not priced — re-run to price |
| Battery | Li-ion 18650 high-drain 2.5Ah 3S8P | 1 | 1.081 | 1.081 |  | not priced — re-run to price |
| Payload | NextVision Raptor | 1 | 0.64 | 0.64 |  | not priced — re-run to price |
| Flight controller | CubePilot Cube Orange+ (ADS-B carrier) | 1 | 0.073 | 0.073 | 2.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| GPS | CubePilot Here3 | 1 | 0.049 | 0.049 | 1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Airspeed sensor | 3DR CAN Airspeed DLVR | 1 | 0.012 | 0.012 | 0.1 (estimate — vendor gives no figure) | not priced — re-run to price |
| Power module | Holybro PM06 V2-14S power module | 1 | 0.024 | 0.024 | 0 (estimate — vendor gives no figure) | not priced — re-run to price |
| RC receiver | TBS Crossfire Nano RX | 1 | 0.001 | 0.001 | 0.5 (estimate — vendor gives no figure) | not priced — re-run to price |
| Datalink (air unit) | Doodle Labs Mini Mesh Rider | 1 | 0.034 | 0.034 | 8 | not priced — re-run to price |
| Total |  |  |  | 2.001 |  |  |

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
| Wiring (sizing estimate) | 0.160 kg (incl. 28 g regulator estimate) |
| Wiring (routed) | 0.187 kg (incl. 28 g regulator estimate) (1.17 x the estimate); the as-built mass books the routed runs |
| Connection table | electrical/connections.csv (from, to, voltage, current, gauge, length, connector) |
| Pod, sized (D x L) | 116 mm x 0.809 m |
| Pod, as built (D x L) | 153 mm x 0.809 m (+37 mm diameter, +0 mm length); the as-built mass and the aerodynamics book this pod |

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
| Zero-alpha lift | CL0 | 0.2806 |  |
| Lift-curve slope | CLα | 5.782 | /rad |
| Zero-lift drag | CD0 | 0.02586 |  |
| Cruise lift-to-drag | L/D | 15.65 |  |
| Pitch stability | Cmα | -0.7599 | /rad |
| Weathercock stability | Cnβ | 0.06378 | /rad |
| Dihedral effect | Clβ | -0.03891 | /rad |
| Aileron power | Clδa | 0.2682 | /rad |
| Elevator power | Cmδe | -1.186 | /rad |
| Rudder power | Cnδr | -0.06253 | /rad |
| Neutral point | X_np | 0.3408 | m aft of nose |

### Linearised cruise polar

| alpha (deg) | CL | CD | L/D |
|---|---|---|---|
| -4.0 | -0.123 | 0.0264 | -4.7 |
| 0.0 | 0.281 | 0.0288 | 9.7 |
| 4.0 | 0.684 | 0.0434 | 15.7 |
| 8.0 | 1.088 | 0.0703 | 15.5 |
| 12.0 | 1.492 | 0.1095 | 13.6 |

## CAD, mass properties and packaging

| Quantity | Value |
|---|---|
| Static margin | 11.3% |
| CG | 0.324 m aft of nose |
| Interferences | 0 |
| As-built mass | 3.20 kg |
| Laser kit | 0.79 kg, 0 sheets, not ready to build |
| Kit load cases | not checked: cruise-speed torsion and landing loads (gear attachment, battery retention) |
| Kit not ready to build | Do not build this kit: it was saved before the check of the side plates' tabs, which carry the wing. Re-run the design to check them |
| Ixx / Iyy / Izz | 0.0577 / 0.135 / 0.181 kg·m² |
| Ixz | 0.00205 kg·m² |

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

