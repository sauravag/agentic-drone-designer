# AVL cross-check of stability and control (2026-12-28)

Question: could AVL (Athena Vortex Lattice, Drela and Youngren, MIT) improve ISR-Forge's stability and control? This
study runs AVL on two of the app's designs, g1 (pod-and-boom tractor, conventional tail, wheels) and g1_epp_hand
(hand-launched V-tail pusher), and compares it with what the app computes today. It is a cross-check only: nothing is
wired into sizing and no product code changed. Branch `research/avl-check`, from 5dfd47b9.

Provenance: "app" figures are read from the app's own records and code (`scripts/research/avl/dump_app_designs.py`);
"AVL" figures from AVL's runs (`avl_run.py`); the tables come from `compare.py`. Arithmetic of my own (mode metrics
from eigenvalues, the linear model of section 1, the ArduPilot gains recomputed with AVL's derivatives) is marked
"derived". The guidance values are read from the MIL-F-8785C text I opened (section 5.4).

## 1. The tool, from its primary sources

| item | finding | source read |
|---|---|---|
| What it is | "aerodynamic and flight-dynamic analysis of rigid aircraft of arbitrary configuration ... extended vortex lattice model for the lifting surfaces, together with a slender-body model for fuselages and nacelles"; trim; eigenmodes from a "rigid-body, quasi-steady aero model" and a mass file | AVL home page; `avl_doc.txt` |
| Current version | **3.52**, dated 09/02/25 in `version_notes.txt` ("DERMATS moment derivatives for control and design variables were incorrectly in body axes, not stability axes"); `avl3.52.tgz` Last-Modified 3 Sep 2025. 3.51 (05/12/25): "Changed default for trailing leg forces to off" | home page, `version_notes.txt`, HTTP header |
| Distribution | Source tarball for Unix/Win32 (Fortran + C, "requires ... windowing support"); prebuilt executables only for 3.40b: x86-64 macOS, **ARM macOS** (`DARWINM1`), Linux x86-64 (dynamically linked, needs `libX11.so.6`), Windows; a Windows exe for 3.52 | home page; `strings` on the Linux binary |
| Licence | **GNU GPL**: "AVL is released under the GNU General Public License"; source headers: "either version 2 of the License, or (at your option) any later version" | home page, `src/avl.f`, `gpl.txt` |
| Documented limits | thin surfaces, small alpha and beta, trailing legs parallel to x; quasi-steady (pb/2V < 0.1, qc/2V < 0.03); the body model's "boundary conditions are affected only by the freestream and do NOT include induced velocities from the vortex lattice"; "If a fuselage is expected to have little influence ... leave it out ... and add a contribution"; CLAF "1 + 0.77 t/c ... viscous effects will reduce the 0.77 factor" | `avl_doc` (3.50 edition in the tarball) |
| AeroSandbox | The project's AeroSandbox **4.2.10** ships `aerodynamics/aero_3D/avl.py` (class `AVL`). It needs an `avl` executable on PATH (or `avl_command`); it does not ship AVL. It writes the .avl file, runs one operating point and parses the `st` output. **All control surfaces are lumped into one control variable** (`all_deflections`, each surface's deflection as its gain), with no mass file, no trim on a control and no MODE, so it cannot give per-surface control derivatives, trim deflections or eigenmodes. | site-packages source read |

### Installation (what worked)

- **AVL 3.52 built from source on this Mac (Apple silicon)** in the scratch folder, with Homebrew gfortran 16.2.
  XQuartz/X11 is not installed, so I replaced the plot library's X11 back-end (`plotlib/xwin11/Xwin2.c`) with a null
  stub of the same 28 C entry points (every graphics call a no-op; plotting is switched off in every run with
  `plop g`). Then `make gfortranDP` (plot library), `make -f Makefile.gfortran` (EISPACK), `make -f
  Makefile.gfortranDP avl`. The result is a 757 kB binary linked against libgfortran, libquadmath and libSystem only.
  The 3.40b ARM macOS binary also runs as downloaded. Docker was not needed.
- Nothing was installed into the project's venv and `pyproject.toml` is untouched. A scratch venv holds `pypdf` and
  `pillow`, used only to read the MIL-F-8785C scan.
- **Validation on AVL's own sample** (`runs/plane.avl`, `.mass`, `.run` and the stored eigenvalues `plane.eig`, all
  2014): trim run case 1, then MODE.

| mode (plane.eig) | stored | 3.40b binary | 3.52 build (default) | 3.52 build, trailing-leg forces on |
|---|---|---|---|---|
| roll | -12.907 | -12.907 | -12.903 | -12.914 |
| Dutch roll | -0.2463 +- 2.0654i | -0.2462 +- 2.0654i | -0.2493 +- 2.0099i | -0.2401 +- 2.0475i |
| spiral | +0.00923 | +0.00930 | +0.01702 | +0.00943 |
| short period | -7.0458 +- 6.6507i | -7.0408 +- 6.6519i | -7.0556 +- 6.7358i | same |
| phugoid | -0.00405 +- 0.5602i | -0.0066 +- 0.5178i | -0.0065 +- 0.5206i | same |

  The 3.40b binary reproduces the stored roll, Dutch roll, spiral and short period to 0.1 %. My 3.52 build differs in
  the lateral modes because 3.51 switched the trailing-leg forces off by default; with them on it is within 1 % (Dutch
  roll frequency) and 2 % (spiral). The phugoid differs from the 2014 file by 7-8 % in both versions, and I could not
  find why. I take the build as working. The study uses 3.52 at its default, with "trailing legs on" as a sensitivity.
- **What AVL's MODE linearises about.** I rebuilt AVL's eigenvalues with my own linear 6-DOF model
  (`linear_modes.py`: AVL's stability-axis derivatives plus AVL's apparent air mass, which AVL prints). It matches AVL
  to 0.0-1.5 % only when the trim is a glide at gamma = -alpha with no thrust, i.e. the body axis level (g1 cruise:
  roll -38.287 against AVL -38.286; short period -3.788 +- 8.119i against -3.787 +- 8.119i; Dutch roll -1.015 +-
  6.270i against -1.027 +- 6.272i; spiral +0.0752 against +0.0754). In level powered flight (gamma = 0, thrust =
  drag) the spiral and phugoid change materially at the higher alphas, so the mode tables give both. AVL's apparent
  air mass raises g1's Ixx by 11.6 % (0.00668 on 0.0577 kg m^2); the app's JSBSim plant has none.

## 2. What the app computes today

Static and control derivatives come from VSPAERO (OpenVSP 3.56 / VSPAERO 7.2.2, in Docker,
`openvsp_builder.run_vspaero`): a vortex lattice of the lifting surfaces only (alpha -4, 0, 4, 8, 12 deg; beta 5 deg;
each control 10 deg), at the loiter speed and the ceiling, tails drawn level. `stability.py` fits CL_alpha and
Cm_alpha over -4..4 deg and adds two handbook pod terms, Cm_alpha,fus (Nelson eq. 2.45 / Fig. 2.14, digitised Kf) and
Cn_beta,fus (Raymer eq. 16.47). The neutral point is x_ref - Cm_alpha / CL_alpha c_ref, and the packer places the CG
for a static margin in 0.08-0.14 (target 0.11, `TAILED_BAND`). Tails are sized by volume coefficients (V_H 0.50,
V_V 0.04, arm 4 chords; a V-tail is one surface of S_h + S_v at dihedral atan sqrt(S_v / S_h)). `tail_trim.py` turns
the tail nose-down so that cruise trims at zero elevator (Helmbold slopes, NeuralFoil Cm0, elliptic downwash); the kit
is built to it, OpenVSP's model does not have it.

| quantity (JSBSim / ArduPilot) | status | method or basis |
|---|---|---|
| CL0, CL_alpha | computed | VSPAERO fit |
| Cm_alpha | computed | -CL_alpha x as-built SM (VSPAERO + Nelson pod) |
| Cm0 | assumed | set so cruise trims at zero elevator ("tail incidence set so the cruise point trims with zero elevator") |
| CD0 | computed | OpenVSP ParasiteDrag plus the app's nose, camera and gear terms |
| k (induced) | formula | sizing's 1/(pi e AR), not VSPAERO's |
| CL_q, Cm_q | formula | 2 eta a_h V_h; -2 eta a_h V_h (l/c) x 1.1 (eta 0.9, a_h Helmbold at AR 4) |
| CL_de | derived / computed | -Cm_de c / l_t (tractor); VSPAERO panel CL (V-tail) |
| Cm_de, Cl_da, Cn_dr; V-tail panel Cm, Cn, Cl, CL | computed | VSPAERO, 10 deg deflection |
| CY_beta | formula | -eta a_v S_v / S (fin only) |
| Cl_beta | computed | VSPAERO (no pod) |
| Cn_beta | computed | VSPAERO + Raymer pod term |
| Cl_p | formula | strip theory -(CL_alpha/12)(1 + 3 lambda)/(1 + lambda) |
| Cn_r | formula | -2 eta a_v V_v (l/b) - CD0/4 |
| Cl_r, Cn_p | **assumed** | CL/4 and -CL/8 (`ROLL_YAW_CL_FACTOR_*`, "strip theory") |
| Cn_da | **assumed** | -0.2 CL Cl_da (`ADVERSE_YAW_FACTOR`) |
| CY_p, CY_r, CY_dr, Cl_dr (tractor), alpha-dot terms | absent | not in the JSBSim file |
| deflection limits | assumed | aileron, elevator, ruddervator +-20 deg, rudder +-25 deg; V-tail mixed at MIXING_GAIN 0.5, so a full pitch command moves each panel 10 deg |
| trim deflection | not computed | zero at cruise by construction; nothing near stall |
| take-off rotation | geometry only | gear clears propeller and tail at 12 deg (`gear.py`); no elevator-power check |
| dynamic modes | **none** | no short-period, phugoid, Dutch-roll, roll or spiral figure in `src/`. The only dynamic check is the closed-loop SITL doublet (overshoot < 20 %, settling < 3 s) flown on this same JSBSim plant, which `flight_model.py` says "checks the closed loop ..., not the derivative estimates" |
| ArduPilot gains | computed | `param_generator.fixed_wing_gains`: RLL_RATE_FF = -L_p / L_da (L_p from Cl_p, L_da from Cl_da), P by rate-pole placement; pitch from Cm_de, Cm_q, Cm_alpha, CL_alpha |

## 3. The two designs

Both come from the saved flight-control fixtures (`tests/data/flight_control/<case>/`: requirements, sizing, BOM, the
**stored VSPAERO record** and the as-built CAD mass record), which are what the JSBSim and ArduPilot tests fly. The
app's current code was run on them (layout, tail trim, flight model, ArduPilot gains). The CAD record does not keep the
packed wing station, so I recovered it from VSPAERO's moment reference (the wing's x_ac): 0.34999 (g1) and 0.49999
(g1_epp_hand), both scan stations (0.35, 0.50) to 1e-5, which confirms the reconstruction.

- **g1_epp_hand** sizes at this commit (gust rating 9.0 m/s) to the fixture's figures exactly (2.4386 kg MTOW, 0.4770
  m^2, tail arm 0.4442 m). Its as-built mass is 2.838 kg, 16.4 % over the sized MTOW, so at the app's CL_max 1.179 its
  stall speed is 8.99 m/s, not the sized 8.33. Its 10 m/s hand-launch throw is then CL 0.953 (derived), 1.11 V_s.
- **g1's fixture is stale.** It is the 2026-12-17 design (3.181 kg, 0.2556 m^2, span 1.751 m, tail arm 0.485 m). At
  this commit g1 sizes to 4.134 kg, 0.3317 m^2, span 1.995 m, tail arm 0.665 m. A current g1 needs the Docker CAD stage
  (VSPAERO and packing) for its as-built mass and inertias, which I did not run. So the g1 comparison is of the design
  the flight-control tests fly today. The method findings carry over; the numbers would not.
- The CAD record has no CG height. I put the CG on the pod axis (z = 0) and ran a variant with it at the wing root
  (z = +0.038 / +0.037 m).

| | g1 | g1_epp_hand |
|---|---|---|
| as-built mass, x_cg | 3.203 kg, 0.3238 m | 2.838 kg, 0.4321 m |
| Ixx, Iyy, Izz, Ixz (kg m^2) | 0.0577, 0.1350, 0.1810, 0.00205 | 0.1670, 0.2401, 0.3848, 0.01647 |
| wing | 0.2556 m^2, span 1.751 m, chords 0.1946/0.0973, MAC 0.1513, dihedral 3 deg, SD7037, LE 0.2831 m | 0.4770 m^2, span 2.393 m, chords 0.2658/0.1329, MAC 0.2068, dihedral 3 deg, SD7037, LE 0.3701 m |
| tail | H 0.0384 m^2 (span 0.392 m), fin 0.0369 m^2 (0.235 m), NACA 0010; tail incidence -2.52 deg | V 0.2098 m^2, panels 0.458 m at 44.4 deg, NACA 0010; panel incidence -0.85 deg |
| controls | ailerons eta 0.55-0.95, 25 % chord; elevator, rudder eta 0.05-0.95, 35 % chord | ailerons the same; ruddervators eta 0.05-0.95, 35 % chord |
| speeds | cruise 18 m/s (CL 0.619); V_s 13.0 m/s at CL_max 1.179 | cruise 18 m/s (CL 0.294); V_s 8.33 sized, 8.99 as built |
| app static margin | 0.1125 (x_np 0.3408 m) | 0.1102 (x_np 0.4549 m) |

## 4. The model in AVL

`avl_model.py` writes each design from the dump. The wing is a YDUPLICATE surface from the plane of symmetry to the
tip, with sections at the aileron ends and the SD7037 camber line from the app's own coordinates at every section. The
tail surfaces sit where the layout puts them, NACA 0010, turned nose-down by the app's `tail_trim` incidence. The
controls use the app's hinge lines (x/c 0.75 aileron, 0.65 tail) over the app's span fractions. The V-tail is one
YDUPLICATE surface with two control variables, pitch (both trailing edges down) and yaw (right down, left up); one
panel alone is half their sum or difference. CLAF is 1 (thin-airfoil slope, as VSPAERO's lattice). Sref, Cref and
Bref are the app's wing area, MAC and span; Xref is the app's CG; CDp is the app's CD0. The mass file is one item at
the app's CG with the app's inertias (AVL's Ixz, +sum m x z in x-aft/z-up axes, is the app's convention: checked in
`amass.f`).

**The pod.** The baseline omits it, as VSPAERO's run does, and the comparison takes the app's handbook pod terms out of
the app's figures where it compares like with like. A variant adds the pod as AVL's slender body (the app's pod
profile, round, the built diameter). I do not consider the slender body proven for these pods (0.15 m diameter on a
0.74-0.81 m pod, the wing root inside the body radius, where AVL's manual says the flow "will not be correct"), so it
is a second opinion on the pod term, not the answer. The booms (20-40 mm) are omitted in every run.

Runs: level-flight trims at the as-built mass (alpha to CL = W/qS, aileron to Cl = 0, pitch control to Cm = 0, yaw
control to Cn = 0) at cruise (18 m/s), near stall (CL_max / 1.1^2, i.e. 1.1 V_s as built) and at CL_max (the control
demand there; AVL cannot predict stall). Then `st`, `fs` (strip loads) and MODE.

**Convergence** (tables in section 9): from 12x48 to 16x72 vortices (chordwise x spanwise per wing half) CL_alpha
moves +0.2-0.3 %, x_np +0.8 mm (g1) and +0.7 mm (g1_epp_hand), i.e. static margin +0.006 and +0.004 of MAC; Cm_q,
Cl_p and the spiral root move under 0.7 %. g1's Cn_beta (+3.8 %) and its cruise elevator trim (-1.59 to -1.68 deg)
converge slowest. The tables use 12x48: the lattice fixes the static margin to about +-0.01 of MAC, much less than the
pod question below.

## 5. Results

The generated tables for both designs are in full in section 9. The headlines:

### 5.1 g1 (tractor, conventional tail)

| quantity | app | AVL (surfaces) | diff | AVL + pod body | cause |
|---|---|---|---|---|---|
| static margin (of MAC) | 0.113 | 0.236 (0.242 at 16x72) | +110 % | 0.0955 | the pod. VSPAERO's own surfaces-only figure is 0.194 (AVL 4.3 % MAC more); the app's Nelson pod term (+0.469 /rad) takes it to 0.113, AVL's slender body (+0.734 /rad, +57 %) to 0.096 |
| CL_alpha (/rad) | 5.782 | 5.498 | -4.9 % | 5.921 | VSPAERO 5 % above AVL on the same surfaces (cause not isolated); the pod adds 0.42 |
| Cm_alpha at CG (/rad) | -0.651 | -1.299 | -100 % | -0.565 | as the static margin |
| Cm_q | -12.78 | -12.20 | +4.6 % | -11.15 | formula agrees |
| CL_q | 3.49 | 8.30 | +137 % | 7.80 | formula has the tail only; AVL includes the wing (small effect on the modes) |
| CY_beta | -0.375 | -0.306 | +18 % | -0.314 | fin-only formula |
| Cl_beta | -0.0389 | -0.0482 | -24 % | -0.0626 | VSPAERO lower; the high wing on the pod adds dihedral effect; trailing-leg forces: -0.072 |
| Cn_beta | 0.0638 | 0.0763 | +20 % | 0.0262 | pod: Raymer -0.026 against AVL body -0.050 (2x) |
| **Cl_p** | **-0.803** | **-0.572** | **+29 %** | -0.573 | strip-theory formula with the 3D CL_alpha overstates roll damping |
| Cn_r | -0.0640 | -0.0580 | +9 % | -0.0484 | formula close |
| Cl_r (CL/4) | 0.155 | 0.164 | +6 % | 0.158 | assumption close here |
| Cn_p (-CL/8) | -0.0774 | -0.0552 | +29 % | -0.0525 | assumption too large |
| CY_p, CY_r | 0, 0 | -0.083, 0.221 | absent | -0.091, 0.122 | not in JSBSim |
| Cm_de | -1.186 | -1.181 | +0.4 % | -1.134 | agrees |
| Cl_da | 0.268 | 0.315 | +17 % | 0.316 | VSPAERO lower (AVL is inviscid) |
| Cn_da (-0.2 CL Cl_da) | -0.0332 | -0.0155 | +53 % | -0.0143 | assumed adverse yaw is 2x AVL's (AVL has no profile-drag part) |
| Cn_dr | -0.0625 | -0.0637 | -1.8 % | -0.0617 | agrees |
| Cl_dr | 0 | 0.0074 | absent | 0.0077 | small |
| elevator to trim, cruise (deg) | 0 (by construction) | -1.59 | | +0.84 | the tail-trim rule is within 1.6 deg; without its incidence AVL needs -5.35 |
| near stall, 14.35 m/s | -2.0 (flight model) | -6.51 (33 % of 20) | | -1.31 | Cm_alpha |
| at CL_max, 13.04 m/s | -3.15 | -9.85 (49 % of 20) | | n/a | margin left |
| RLL_RATE_FF, RLL_RATE_P | 0.328, 0.164 | 0.199, 0.100 | -39 % | | derived with the app's formulas and AVL's Cl_p, Cl_da |

Modes at cruise (wn rad/s, zeta; spiral time to double). "level" = AVL's derivatives in level powered flight
(`linear_modes.py`), "MODE" = AVL's own (glide), "app" = the JSBSim plant's derivatives in the same linear model.

| mode | app JSBSim plant | AVL level | AVL MODE | AVL + pod, level | MIL-F-8785C Class I |
|---|---|---|---|---|---|
| short period | 7.08, 0.57 | 8.97, 0.42 | 8.96, 0.42 | 6.53, 0.59 | zeta 0.30-2.0 (B), 0.35-1.30 (A, C): all Level 1 |
| phugoid | 0.649, 0.017 | 0.714, 0.021 | 0.716, 0.044 | 0.647, 0.008 | zeta >= 0.04 for Level 1: Level 2 in level flight (thrust held constant), Level 1 in AVL's glide |
| Dutch roll | 5.88, 0.199 | 6.36, 0.162 | 6.36, 0.162 | 4.12, 0.209 | Cat A zeta 0.19, zeta wn 0.35, wn 1.0; Cat B 0.08, 0.15, 0.4: AVL's 0.162 is Level 1 for B, Level 2 for A |
| roll tau (s) | 0.017 | 0.026 | 0.026 | 0.026 | <= 1.0 s: all Level 1 |
| spiral, T2 (s) | 6.8 | 6.3 | 9.2 | 23.3 | Cat B 20 / 8 / 4 s (Levels 1/2/3): Level 3, except with the pod (Level 1) and AVL's glide (Level 2) |

Near stall (14.35 m/s): spiral T2 4.1 s (app), 3.2 s (AVL level: worse than Level 3), 8.8 s (AVL + pod); phugoid
zeta -0.006 (app), 0.007 (AVL level), -0.012 (AVL + pod).

![g1: modes and pitch trim](images/2026-12-28-avl-g1.png)

### 5.2 g1_epp_hand (V-tail pusher, hand launch)

| quantity | app | AVL (surfaces) | diff | AVL + pod body | cause |
|---|---|---|---|---|---|
| static margin | 0.110 | 0.172 (0.176 at 16x72) | +56 % | 0.116 | the pod: VSPAERO surfaces-only 0.163 (AVL 1.0 % MAC more); Nelson +0.320 /rad and AVL body +0.307 /rad agree within 4 % |
| CL_alpha | 6.105 | 5.840 | -4.4 % | 6.053 | as g1 |
| Cm_alpha | -0.673 | -1.007 | -50 % | -0.700 | as the margin |
| Cm_q | -8.56 | -10.01 | -17 % | -10.25 | V-tail damping by the projected-area formula is low |
| CL_q | 3.49 | 9.64 | +176 % | 9.38 | tail-only formula |
| CY_beta | -0.559 | -0.435 | +22 % | -0.422 | formula |
| Cl_beta | -0.1063 | -0.0997 | +6 % | -0.1041 | agrees (the V-tail above the CG) |
| Cn_beta | 0.0708 | 0.0735 | +4 % | 0.0536 | pod: Raymer -0.009 against AVL body -0.020 |
| **Cl_p** | **-0.848** | **-0.583** | **+31 %** | -0.583 | strip-theory formula |
| Cn_r | -0.0452 | -0.0373 | +17 % | -0.0389 | formula |
| **Cl_r (CL/4)** | **0.0735** | **0.109** | **+48 %** | 0.112 | the assumption misses the high V-tail's share |
| **Cn_p (-CL/8)** | **-0.0368** | **-0.0190** | **+48 %** | -0.0197 | assumption about 2x too large |
| CY_p, CY_r | 0, 0 | -0.138, 0.210 | absent | -0.137, 0.174 | not in JSBSim |
| pitch power, both panels Cm (/rad) | -1.732 | -1.843 | -6.4 % | -1.841 | VSPAERO vs AVL |
| yaw power, Cn (L down, R up) | -0.0860 | -0.0944 | -9.7 % | -0.0941 | |
| roll from yaw command, Cl | 0.0528 | 0.0618 | +17 % | 0.0613 | the V-tail's adverse roll: 0.65 of the yaw power (AVL), 0.61 (app) |
| one panel: Cm, Cn, Cl, CL (right) | -0.861, 0.0435, -0.0267, 0.437 | -0.922, 0.0472, -0.0309, 0.459 | -7, +8, -16, +5 % | about AVL | |
| Cl_da, Cn_da | 0.271, -0.0159 | 0.316, -0.0072 | +17 %, +55 % | 0.316, -0.0077 | as g1 |
| ruddervator pitch to trim, cruise (deg) | 0 (by construction) | +0.40 | | +0.14 | tail-trim rule within 0.4 deg; without its incidence -0.79 |
| near stall, 9.89 m/s (1.1 V_s as built) | -2.62 | **-4.43 (44 % of 10)** | | -3.22 | through the 0.5 mixer a full pitch command is 10 deg a panel |
| at CL_max, 8.99 m/s | -3.41 | **-6.25 (63 % of 10)** | | n/a | 3.75 deg of pitch left for manoeuvre, gust and flare |
| RLL_RATE_FF, RLL_RATE_P | 0.468, 0.234 | 0.276, 0.138 | -41 % | | derived as for g1 |

| mode (cruise) | app JSBSim plant | AVL level | AVL MODE | AVL + pod, level | Level |
|---|---|---|---|---|---|
| short period | 9.69, 0.78 | 10.12, 0.71 | 10.11, 0.71 | 9.31, 0.80 | all Level 1 |
| phugoid | 0.578, 0.060 | 0.624, 0.055 | 0.624, 0.057 | 0.565, 0.064 | all Level 1 |
| Dutch roll | 6.89, 0.204 | 6.67, 0.159 | 6.68, 0.162 | 5.83, 0.183 | Level 1 Cat B; AVL Level 2 for Cat A |
| roll tau (s) | 0.013 | 0.023 | 0.023 | 0.023 | Level 1 |
| spiral, T2 (s) | **135.6** | **13.8** | 14.6 | 23.0 | Cat B: app Level 1, AVL Level 2 (pod: 1) |

Near stall (9.89 m/s): spiral T2 6.5 s (app), **2.6 s (AVL level)**, 4.5 s (AVL MODE), 3.5 s (AVL + pod): worse than
Level 3 in AVL in level flight, with or without the pod. Phugoid zeta -0.050 (app), -0.045 (AVL level), -0.047 (AVL +
pod): mildly divergent, T2 about 13-14 s, in all three.

![g1_epp_hand: modes and pitch trim](images/2026-12-28-avl-g1_epp_hand.png)

### 5.3 Loads on the surfaces

Peak local cl from AVL's strips at CL_max: h-tail -0.30 (g1), V-tail -0.37 (g1_epp_hand); wing 1.34 and 1.33, at the
root (no pod, so the root carries the most). AVL sees no tail near stall in trimmed flight; the wing would stall root
first by this measure, but the pod (omitted) changes the root.

### 5.4 The guidance used

MIL-F-8785C, *Flying Qualities of Piloted Airplanes*, 5 November 1980, read from a scan of the specification (text
extracted, and the Table VIII image read): 3.2.1.2 phugoid (Level 1 zeta >= 0.04, Level 2 >= 0, Level 3 T2 >= 55 s);
Table IV short-period damping (Cat A and C 0.35-1.30, Cat B 0.30-2.00 at Level 1); Table VI Dutch roll (Class I Cat A
zeta 0.19, zeta wn 0.35, wn 1.0; Cat B 0.08, 0.15, 0.4; Level 2 0.02, 0.05, 0.4); Table VII roll-mode time constant
(Class I Cat A and C 1.0 s, Cat B 1.4 s at Level 1); Table VIII spiral minimum time to double (Cat A and C 12 / 8 / 4
s, Cat B 20 / 8 / 4 s for Levels 1 / 2 / 3). **It is written for piloted, manned aircraft**; ISR-Forge's aircraft fly
on ArduPilot, which holds bank and pitch in its stabilised modes. The levels are a yardstick for the bare airframe, not
a requirement. I did not check the short-period frequency limits (figures 1-3 of the spec, not extracted).

## 6. Judgement

**Where the app agrees.** The control powers that VSPAERO measures agree with AVL within 0.4-10 % (Cm_de -0.4 % on g1;
the V-tail's pitch, yaw and per-panel pitch, yaw and lift terms 5-11 %; Cn_dr 2 %), and CL_alpha within 5 %. The
tail-incidence rule in `tail_trim.py` does what it says: with the app's incidence AVL trims cruise at -1.6 deg (g1) and
+0.4 deg (g1_epp_hand) instead of 0; without it -5.3 and -0.8 deg. Cm_q on g1 (4.6 %), Cl_r on g1 (6 %), Cn_r (9-17 %)
and the V-tail's Cl_beta (6 %) are close. No design has a tail anywhere near stall in trimmed flight.

**The static margin hinges on the pod, not on the lifting surfaces.** On the surfaces alone VSPAERO and AVL agree to
4.3 % MAC (g1) and 1.0 % MAC (g1_epp_hand). Everything else is the pod's destabilising moment. On g1_epp_hand the app's
Nelson term and AVL's slender body agree within 4 %, and the margins are 0.110 and 0.116. On g1 AVL's slender body is
57 % stronger than Nelson's and gives a margin of 0.096 against the app's 0.113: still inside the band (0.08-0.14),
1.7 % MAC less. AVL is not a better authority on the pod than the handbook (its body ignores the wing's induced flow),
so the honest reading is that the app's margin is right to within the pod model, about +-0.02 MAC on g1. The pod's
share of Cn_beta also differs by 2x (Raymer -0.026 against AVL -0.050 on g1), which matters for the spiral below.

**Assumed constants that AVL shows to be materially off**, and what they do:
- **Cl_p** is 29-31 % too strong (strip theory with the 3D lift slope), and **Cl_da** 17 % too weak (VSPAERO against
  AVL; AVL is inviscid, so the truth is probably between). Together they make the roll feed-forward the app writes,
  RLL_RATE_FF = -L_p / L_da, 1.65-1.7 times what AVL's derivatives give (0.328 against 0.199 on g1, 0.468 against
  0.276 on g1_epp_hand), and RLL_RATE_P likewise. The app's SITL test cannot see this, as it flies the same
  derivatives. On the real aircraft, if AVL is right, a roll-rate demand would get 65-70 % too much aileron at first
  (overshoot) until the integrator settles; the SITL's retry rule lowers gains only when its own plant overshoots. The
  roll mode itself is so fast (tau 0.013-0.026 s, against the 0.05 s servo lag the app models) that the bare-airframe
  roll-damping error does not matter for stability, only for the gain arithmetic.
- **Cn_p = -CL/8 and Cl_r = CL/4** are up to 29-48 % off; **Cn_da = -0.2 CL Cl_da** is twice AVL's inviscid adverse
  yaw; **CY_p, CY_r** are absent. On the V-tail they make the JSBSim plant's spiral almost neutral (T2 136 s at cruise)
  where AVL gives 13.8 s, and 6.5 s against 2.6 s near stall. The simulated aircraft is spirally more stable than AVL's,
  so the SITL would not show a wing drop that the real airframe would have with the stabilisation off.
- **Cm_alpha** in JSBSim (-CL_alpha x SM) is right only as far as the pod term is (above). With AVL's surfaces and no
  pod it would be 50-100 % stiffer. It sets the trim demand: the flight model expects -2.0 deg of elevator near stall on
  g1 and -2.6 deg of ruddervator on g1_epp_hand; AVL needs -6.5 and -4.4 deg without the pod, -1.3 and -3.2 deg with it.
- CL_q (tail-only formula, 2.4-2.8 x below AVL) and Cm_q on the V-tail (17 % weak) are errors too, but they hardly move
  the modes (short-period zeta 0.57 app against 0.42-0.59 in AVL on g1).

**Real stability or control problems the app does not see:**
- **Spiral divergence**, on both designs, in every model: at cruise T2 6.3-23 s (g1) and 13.8-23 s (g1_epp_hand) in
  level flight; near stall 3.2-8.8 s (g1) and **2.6-3.5 s (g1_epp_hand)**, worse than MIL-F-8785C Level 3 (4 s) for
  the V-tail with or without the pod. With ArduPilot holding the wings level this is easily controlled; it matters in
  MANUAL, after a stabilisation failure, and right after a hand launch at 1.1 V_s. The app checks no mode, so it cannot
  report this.
- **V-tail pitch authority at low speed.** Through ArduPilot's 0.5 mixer the ruddervators have 10 deg of pitch each.
  Trim near stall takes 44 % of it (AVL, no pod) or 32 % (with the pod), and 63 % at CL_max (no pod), against the
  flight model's 26 % and 34 %. That is not a failure, but the app's model understates the trim demand by about 40 %
  and gives no figure for what is left at the hand-launch speed. AVL cannot see the extra demand of a pusher's inflow or
  a flare.
- **Phugoid** near stall is mildly divergent in level flight (zeta -0.045 to -0.050 on g1_epp_hand, -0.006 to -0.012
  on g1, against +0.007 in AVL level on g1), with thrust held constant with speed (a real propeller's thrust falls with
  speed, which adds damping). ArduPilot's TECS controls this; information only.
- g1 has moved on since its fixture (4.134 against 3.181 kg): the JSBSim and ArduPilot tests fly an out-of-date g1.
  Information only.

**What AVL cannot see.** Viscous effects (profile drag in Cn_da, the loss of aileron and elevator effectiveness in the
boundary layer, Re 1.2-2.5e5 here); stall and CL_max; propeller slipstream on g1's tail (the tractor's 8-inch disc
washes the h-tail and fin, raising their effectiveness with throttle) and the pusher's inflow through g1_epp_hand's
V-tail; the pod, unless modelled, and then only as an ideal slender body without the wing's induced flow; the booms;
unsteady (alpha-dot) terms; aeroelastic twist (the OpenAeroStruct study found 2.5 deg of washout at 1 g on g1's spar,
which would change trim and Cl_p); ground effect and take-off rotation. The app sees none of these either.

**Run time and cost.** One AVL run case (trim, derivatives, strip loads, eigenmodes) takes 2.2-2.5 s at 12x48, 0.4-0.5
s at 8x32 (static margin within 0.01 MAC of 12x48) and 10-12 s at 16x72. The full study (5 meshes, 3 trims, 4
sensitivity variants x 2 trims) took 43 s (g1) and 39 s (g1_epp_hand); the app dump 10 s (9 s of it re-sizing). A
routine check of three trims with modes would take about 2-8 s a design. Costs of routine use:
- Dependency: one Fortran executable, 757 kB (my 3.52 build, which also needs libgfortran) or the 1 MB 3.40b Linux
  x86-64 binary (needs libX11). The Docker image is 4.28 GB today; the addition is a few MB, but the Linux binary is
  x86-64 only, so an arm64 image would need a build from source with gfortran (and the X11 stub or libX11). Not tested
  in Docker.
- Licence: GPL v2 or later. Running it as a separate executable is how AeroSandbox uses it; shipping the binary in the
  image brings the GPL's source obligations for AVL itself. Worth a check before shipping, not before an offline study.
- Code: AeroSandbox's wrapper is not enough (one lumped control, no mass, no trim, no modes); the study's writer, runner
  and parser are about 340 lines (`avl_model.py`, `avl_run.py`). Keystroke-driven I/O is brittle across AVL versions
  (3.51 changed a default that moves the sample's spiral root by 80 %).

## 7. Recommendation

On these two designs AVL confirms VSPAERO's control powers and lift slope within about 10 %, and the static margin
within the uncertainty of the pod model (which AVL does not settle), so it adds little as a second static-stability
check. Where it adds most is the derivatives the app assumes: Cl_p, Cn_p, Cl_r, Cn_da, CY_p and CY_r are off by up to
29-55 % or absent, which puts the roll gains the app writes 65-70 % high and hides the V-tail's spiral divergence from
the SITL. I would **use AVL as the source of the flight model's rate and cross derivatives, with an eigenmode report,
run once after the CAD stage in Docker, not inside the sizing loop**, keeping VSPAERO for CL_alpha and the control
powers. That is the user's decision; a cheaper first step is to correct the Cl_p formula and the CL/4, -CL/8 and -0.2
constants in `flight_model.py`, and to regenerate the stale g1 fixture.

## 8. What I could not do or verify

- g1's fixture is not today's g1 (3.18 against 4.13 kg); I did not run the Docker CAD stage for the current g1.
- The CG height is not in the CAD record; z = 0 was assumed (the wing-root variant moves g1's surfaces-only margin from
  0.236 to 0.199 and the modes by under 10 %).
- The pod's contribution is uncertain by about a factor of 1.5-2 on g1 (Nelson against AVL's slender body), and no
  flight or tunnel data were available to decide; the booms were not modelled.
- VSPAERO's lifting-surface neutral point is 4.3 % MAC ahead of AVL's on g1 (1.0 % on g1_epp_hand) and its CL_alpha 5 %
  higher on both; I could not isolate the cause without rerunning VSPAERO.
- The phugoid of AVL's sample differs from its 2014 stored file by 7-8 % in both versions; unexplained.
- The modes "in level flight" come from my linear model with AVL's derivatives (checked against AVL's MODE to 0-1.5 %
  in AVL's own trim); thrust is held constant with speed and along the stability axis.
- MIL-F-8785C's short-period frequency limits (figures) were not read; Table VIII was read from the scan's image, the
  rest from its OCR text. The guidance is for piloted aircraft.
- The Linux binary and a Docker build were not tested; the image-size figure is an estimate.
- The 3.52 build uses a null X11 stub in place of the plot library's back-end; AVL's numerics are untouched and the
  sample validation passes.

## Files

- `scripts/research/avl/dump_app_designs.py` (project venv; read-only use of the app)
- `scripts/research/avl/avl_model.py`, `avl_run.py` (standard library; run AVL)
- `scripts/research/avl/linear_modes.py`, `compare.py` (numpy, matplotlib)
- `scripts/research/avl/inputs/<case>/`: the AVL files for both designs (base and with the pod body), the airfoils, and
  the app dump they were written from
- `docs/research/images/2026-12-28-avl-g1.png`, `2026-12-28-avl-g1_epp_hand.png`

To reproduce:

    PROP_TABLE_CACHE_DIR=<repo>/.cache/prop_tables PYTHONPATH=. <repo>/.venv/bin/python \
        scripts/research/avl/dump_app_designs.py <work> g1 g1_epp_hand
    cd scripts/research/avl
    python3 avl_run.py <avl> <work>/g1_app.json <work>/g1 <work>/g1_avl.json
    <repo>/.venv/bin/python compare.py <work>/g1_app.json <work>/g1_avl.json <work>/tables_g1.md \
        ../../../docs/research/images/2026-12-28-avl-g1.png
    (and the same for g1_epp_hand)

## 9. Generated tables (compare.py, unedited)

### g1

#### Neutral point and static margin (x aft of nose, m; SM of MAC)

| source | x_np | SM | diff vs app |
|---|---|---|---|
| app (as built: VSPAERO lifting surfaces + Nelson pod term) | 0.3408 | 0.113 | - |
| VSPAERO lifting surfaces alone (stored fixture, pod term removed) | 0.3531 | 0.194 | +72.1 % |
| AVL lifting surfaces, 12x48 (base) | 0.3596 | 0.236 | +110.0 % |
| AVL lifting surfaces, 16x72 (finest) | 0.3604 | 0.242 | +114.9 % |
| AVL with the pod as slender body, 12x48 | 0.3383 | 0.0955 | -15.2 % |

#### Pod terms: app handbook vs AVL slender body (with minus without)

| term | app | AVL body | diff |
|---|---|---|---|
| Cm_alpha of the pod (per rad) | 0.4689 | 0.7341 | +56.6 % |
| Cn_beta of the pod (per rad) | -0.02593 | -0.05016 | -93.4 % |
| CL_alpha added by the pod (per rad) | 0 (not modelled) | 0.4225 | n/a |

#### Derivatives at cruise: JSBSim export vs AVL

| derivative | app basis | JSBSim | AVL | diff | AVL+pod | diff |
|---|---|---|---|---|---|---|
| cl_alpha | VSPAERO (fit -4..4 deg) | 5.782 | 5.498 | -4.9 % | 5.921 | +2.4 % |
| cl_q | formula 2 eta a_h V_h | 3.495 | 8.297 | +137.4 % | 7.802 | +123.2 % |
| cm_alpha | -CL_alpha x as-built SM | -0.6507 | -1.299 | -99.7 % | -0.5651 | +13.2 % |
| cm_q | formula -2 eta a_h V_h (l/c) x 1.1 | -12.78 | -12.2 | +4.6 % | -11.15 | +12.8 % |
| cy_beta | formula -eta a_v S_v/S (fin only) | -0.3745 | -0.3061 | +18.3 % | -0.3138 | +16.2 % |
| cl_beta | VSPAERO (no pod) | -0.03891 | -0.0482 | -23.9 % | -0.06256 | -60.8 % |
| cn_beta | VSPAERO + Raymer pod term | 0.06378 | 0.07633 | +19.7 % | 0.02617 | -59.0 % |
| cl_p | strip theory -(a/12)(1+3l)/(1+l) | -0.8031 | -0.5723 | +28.7 % | -0.5732 | +28.6 % |
| cn_r | formula (fin volume) - CD0/4 | -0.06399 | -0.05796 | +9.4 % | -0.04842 | +24.3 % |
| cl_r | assumed CL/4 | 0.1548 | 0.1645 | +6.2 % | 0.158 | +2.1 % |
| cn_p | assumed -CL/8 | -0.07741 | -0.05524 | +28.6 % | -0.05253 | +32.1 % |
| cy_p | absent (0 in JSBSim) | 0 | -0.08346 | n/a | -0.09093 | n/a |
| cy_r | absent (0 in JSBSim) | 0 | 0.2207 | n/a | 0.1218 | n/a |
| cm_delta_e | VSPAERO | -1.186 | -1.181 | +0.4 % | -1.134 | +4.4 % |
| cl_delta_e | derived -Cm_de c / l_t | 0.3567 | 0.3897 | +9.3 % | 0.3737 | +4.8 % |
| cl_delta_a | VSPAERO | 0.2682 | 0.3145 | +17.3 % | 0.3159 | +17.8 % |
| cn_delta_a | assumed -0.2 CL Cl_da | -0.03322 | -0.01547 | +53.4 % | -0.01427 | +57.1 % |
| cn_delta_r | VSPAERO | -0.06253 | -0.06366 | -1.8 % | -0.06171 | +1.3 % |
| cl_delta_r | absent (0) | 0 | 0.007391 | n/a | 0.007678 | n/a |

#### Pitch trim (deg, + trailing edge down)

| case | V m/s | CL | alpha AVL | app model | AVL | AVL+pod | authority | AVL used |
|---|---|---|---|---|---|---|---|---|
| cruise | 18.00 | 0.619 | 3.84 | -0 | -1.59 | 0.845 | 20 | 8 % |
| near_stall | 14.35 | 0.974 | 7.92 | -2 | -6.51 | -1.31 | 20 | 33 % |
| stall | 13.04 | 1.179 | 10.35 | -3.15 | -9.85 | n/a | 20 | 49 % |

#### Modes (wn rad/s / zeta; Dutch roll also zeta*wn; roll tau s)

cruise

| source | short period | phugoid | Dutch roll | roll tau | spiral | spiral level |
|---|---|---|---|---|---|---|
| AVL MODE (body level, glide) | 8.96 / 0.42 | 0.716 / 0.044 | 6.36 / 0.162 / 1.03 | 0.026 | +0.0754: T2 9.2 s | B 2, A/C 2 |
| AVL derivatives, level flight | 8.97 / 0.42 | 0.714 / 0.021 | 6.36 / 0.162 / 1.03 | 0.026 | +0.1106: T2 6.3 s | B 3, A/C 3 |
| AVL + pod body, level flight | 6.53 / 0.59 | 0.647 / 0.008 | 4.12 / 0.209 / 0.86 | 0.026 | +0.0298: T2 23.3 s | B 1, A/C 1 |
| app JSBSim plant | 7.08 / 0.57 | 0.649 / 0.017 | 5.87 / 0.199 / 1.17 | 0.017 | +0.1025: T2 6.8 s | B 3, A/C 3 |

near_stall

| source | short period | phugoid | Dutch roll | roll tau | spiral | spiral level |
|---|---|---|---|---|---|---|
| AVL MODE (body level, glide) | 7.65 / 0.39 | 0.910 / 0.056 | 5.09 / 0.223 / 1.14 | 0.034 | +0.1310: T2 5.3 s | B 3, A/C 3 |
| AVL derivatives, level flight | 7.68 / 0.39 | 0.907 / 0.007 | 5.11 / 0.229 / 1.17 | 0.034 | +0.2195: T2 3.2 s | B worse than 3, A/C worse than 3 |
| AVL + pod body, level flight | 5.90 / 0.53 | 0.849 / -0.012 | 3.43 / 0.279 / 0.95 | 0.033 | +0.0787: T2 8.8 s | B 2, A/C 2 |
| app JSBSim plant | 5.67 / 0.57 | 0.809 / -0.006 | 4.70 / 0.213 / 1.00 | 0.021 | +0.1678: T2 4.1 s | B 3, A/C 3 |

#### Roll-rate gains (param_generator formulas)

|  | app | with AVL | diff |
|---|---|---|---|
| L_p roll damping (1/s) | -60.15 | -42.86 | +28.7 % |
| L_da roll power (1/s^2 per rad) | 412.9 | 484.2 | +17.3 % |
| RLL_RATE_FF | 0.3277 | 0.1992 | -39.2 % |
| RLL_RATE_P | 0.1639 | 0.09959 | -39.2 % |
| RLL_RATE_FF the app writes (check) | 0.3277 |  |  |

#### Peak local cl per surface (AVL strips)

| case | surface | peak cl | at |
|---|---|---|---|
| cruise | Wing | 0.679 | y 0.430 z 0.061 |
| cruise | Htail | -0.200 | y 0.019 z 0.000 |
| cruise | Fin | -0.000 | y 0.000 z 0.002 |
| near_stall | Wing | 1.088 | y 0.000 z 0.038 |
| near_stall | Htail | -0.250 | y 0.036 z 0.000 |
| near_stall | Fin | -0.000 | y 0.000 z 0.002 |
| stall | Wing | 1.344 | y 0.000 z 0.038 |
| stall | Htail | -0.298 | y 0.036 z 0.000 |
| stall | Fin | -0.000 | y 0.000 z 0.002 |

#### Lattice convergence (cruise)

| mesh | CLa | Xnp | SM | Cmq | Clp | Cnb | pitch trim | spiral re | s |
|---|---|---|---|---|---|---|---|---|---|
| 4 x 12 | 5.3588 | 0.3490 | 0.1662 | -11.913 | -0.5743 | 0.0727 | +0.917 | +0.0740 | 0.03 |
| 6 x 20 | 5.4502 | 0.3559 | 0.2120 | -12.082 | -0.5729 | 0.0722 | -0.843 | +0.0744 | 0.12 |
| 8 x 32 | 5.4804 | 0.3582 | 0.2275 | -12.165 | -0.5724 | 0.0735 | -1.382 | +0.0747 | 0.52 |
| 12 x 48 | 5.4980 | 0.3596 | 0.2363 | -12.200 | -0.5723 | 0.0763 | -1.591 | +0.0754 | 2.53 |
| 16 x 72 | 5.5097 | 0.3604 | 0.2419 | -12.218 | -0.5723 | 0.0792 | -1.680 | +0.0759 | 11.68 |

#### Sensitivities (12x48)

| variant | case | SM | Clb | Cnb | pitch trim | spiral re (MODE) | Dutch roll (MODE) |
|---|---|---|---|---|---|---|---|
| base | cruise | 0.236 | -0.0482 | 0.0763 | -1.59 | +0.0754 | -1.027 6.272 |
| base | near_stall | 0.284 | -0.0411 | 0.0725 | -6.51 | +0.1310 | -1.136 4.965 |
| with_body | cruise | 0.095 | -0.0626 | 0.0262 | +0.84 | +0.0008 | -0.857 4.028 |
| with_body | near_stall | 0.136 | -0.0589 | 0.0240 | -1.31 | +0.0072 | -0.929 3.281 |
| z_cg_at_wing_root | cruise | 0.199 | -0.0415 | 0.0760 | -1.18 | +0.0768 | -1.029 6.237 |
| z_cg_at_wing_root | near_stall | 0.215 | -0.0346 | 0.0720 | -5.04 | +0.1347 | -1.129 4.916 |
| no_tail_incidence | cruise | 0.237 | -0.0482 | 0.0766 | -5.35 | +0.0753 | -1.028 6.282 |
| no_tail_incidence | near_stall | 0.286 | -0.0411 | 0.0727 | -10.31 | +0.1310 | -1.136 4.973 |
| trailing_leg_forces | cruise | 0.236 | -0.0720 | 0.0796 | -1.59 | +0.0579 | -1.025 6.511 |
| trailing_leg_forces | near_stall | 0.284 | -0.0805 | 0.0815 | -6.51 | +0.0887 | -1.138 5.475 |

### g1_epp_hand

#### Neutral point and static margin (x aft of nose, m; SM of MAC)

| source | x_np | SM | diff vs app |
|---|---|---|---|
| app (as built: VSPAERO lifting surfaces + Nelson pod term) | 0.4549 | 0.11 | - |
| VSPAERO lifting surfaces alone (stored fixture, pod term removed) | 0.4658 | 0.163 | +47.6 % |
| AVL lifting surfaces, 12x48 (base) | 0.4678 | 0.172 | +56.4 % |
| AVL lifting surfaces, 16x72 (finest) | 0.4685 | 0.176 | +59.8 % |
| AVL with the pod as slender body, 12x48 | 0.456 | 0.116 | +4.9 % |

#### Pod terms: app handbook vs AVL slender body (with minus without)

| term | app | AVL body | diff |
|---|---|---|---|
| Cm_alpha of the pod (per rad) | 0.3204 | 0.3072 | -4.1 % |
| Cn_beta of the pod (per rad) | -0.008766 | -0.01995 | -127.6 % |
| CL_alpha added by the pod (per rad) | 0 (not modelled) | 0.2132 | n/a |

#### Derivatives at cruise: JSBSim export vs AVL

| derivative | app basis | JSBSim | AVL | diff | AVL+pod | diff |
|---|---|---|---|---|---|---|
| cl_alpha | VSPAERO (fit -4..4 deg) | 6.105 | 5.84 | -4.4 % | 6.053 | -0.9 % |
| cl_q | formula 2 eta a_h V_h | 3.495 | 9.639 | +175.8 % | 9.379 | +168.4 % |
| cm_alpha | -CL_alpha x as-built SM | -0.673 | -1.007 | -49.6 % | -0.6997 | -4.0 % |
| cm_q | formula -2 eta a_h V_h (l/c) x 1.1 | -8.565 | -10.01 | -16.8 % | -10.25 | -19.7 % |
| cy_beta | formula -eta a_v S_v/S (fin only) | -0.5591 | -0.4346 | +22.3 % | -0.4224 | +24.4 % |
| cl_beta | VSPAERO (no pod) | -0.1063 | -0.09966 | +6.3 % | -0.1041 | +2.1 % |
| cn_beta | VSPAERO + Raymer pod term | 0.07079 | 0.07351 | +3.8 % | 0.05356 | -24.3 % |
| cl_p | strip theory -(a/12)(1+3l)/(1+l) | -0.848 | -0.583 | +31.3 % | -0.5827 | +31.3 % |
| cn_r | formula (fin volume) - CD0/4 | -0.04518 | -0.03733 | +17.4 % | -0.03892 | +13.9 % |
| cl_r | assumed CL/4 | 0.07351 | 0.109 | +48.3 % | 0.1123 | +52.7 % |
| cn_p | assumed -CL/8 | -0.03676 | -0.019 | +48.3 % | -0.01967 | +46.5 % |
| cy_p | absent (0 in JSBSim) | 0 | -0.1375 | n/a | -0.1372 | n/a |
| cy_r | absent (0 in JSBSim) | 0 | 0.2095 | n/a | 0.1742 | n/a |
| cm_delta_e | VSPAERO panels (L+R or L-R) | -1.732 | -1.843 | -6.4 % | -1.841 | -6.3 % |
| cl_delta_e | VSPAERO panels (L+R or L-R) | 0.87 | 0.9183 | +5.6 % | 0.916 | +5.3 % |
| cl_delta_a | VSPAERO | 0.2707 | 0.3159 | +16.7 % | 0.3161 | +16.8 % |
| cn_delta_a | assumed -0.2 CL Cl_da | -0.01592 | -0.007162 | +55.0 % | -0.007678 | +51.8 % |
| cn_delta_r | VSPAERO panels (L+R or L-R) | -0.08599 | -0.09437 | -9.7 % | -0.09414 | -9.5 % |
| cl_delta_r | VSPAERO panels (L+R or L-R) | 0.05285 | 0.06182 | +17.0 % | 0.06131 | +16.0 % |
| right panel Cm per rad | VSPAERO panel case | -0.8614 | -0.9217 | -7.0 % | -0.9205 | -6.9 % |
| right panel Cn per rad | VSPAERO panel case | 0.04354 | 0.04718 | +8.4 % | 0.04707 | +8.1 % |
| right panel Cl per rad | VSPAERO panel case | -0.02672 | -0.03091 | -15.7 % | -0.03065 | -14.7 % |
| right panel CL per rad | VSPAERO panel case | 0.4372 | 0.4592 | +5.0 % | 0.458 | +4.8 % |
| left panel Cm per rad | VSPAERO panel case | -0.871 | -0.9217 | -5.8 % | -0.9205 | -5.7 % |
| left panel Cn per rad | VSPAERO panel case | -0.04245 | -0.04718 | -11.2 % | -0.04707 | -10.9 % |
| left panel Cl per rad | VSPAERO panel case | 0.02612 | 0.03091 | +18.3 % | 0.03065 | +17.3 % |
| left panel CL per rad | VSPAERO panel case | 0.4328 | 0.4592 | +6.1 % | 0.458 | +5.8 % |

#### Pitch trim (deg, + trailing edge down)

| case | V m/s | CL | alpha AVL | app model | AVL | AVL+pod | authority | AVL used |
|---|---|---|---|---|---|---|---|---|
| cruise | 18.00 | 0.294 | 0.33 | -2.19e-16 | 0.404 | 0.144 | 10 | 4 % |
| near_stall | 9.89 | 0.974 | 7.83 | -2.62 | -4.43 | -3.22 | 10 | 44 % |
| stall | 8.99 | 1.179 | 10.19 | -3.41 | -6.25 | n/a | 10 | 63 % |

#### Modes (wn rad/s / zeta; Dutch roll also zeta*wn; roll tau s)

cruise

| source | short period | phugoid | Dutch roll | roll tau | spiral | spiral level |
|---|---|---|---|---|---|---|
| AVL MODE (body level, glide) | 10.11 / 0.71 | 0.624 / 0.057 | 6.68 / 0.162 / 1.08 | 0.023 | +0.0476: T2 14.6 s | B 2, A/C 1 |
| AVL derivatives, level flight | 10.12 / 0.71 | 0.624 / 0.055 | 6.67 / 0.159 / 1.06 | 0.023 | +0.0503: T2 13.8 s | B 2, A/C 1 |
| AVL + pod body, level flight | 9.31 / 0.80 | 0.565 / 0.064 | 5.83 / 0.183 / 1.07 | 0.023 | +0.0301: T2 23.0 s | B 1, A/C 1 |
| app JSBSim plant | 9.69 / 0.78 | 0.578 / 0.060 | 6.89 / 0.204 / 1.41 | 0.013 | +0.0051: T2 135.6 s | B 1, A/C 1 |

near_stall

| source | short period | phugoid | Dutch roll | roll tau | spiral | spiral level |
|---|---|---|---|---|---|---|
| AVL MODE (body level, glide) | 6.25 / 0.64 | 1.190 / 0.002 | 4.08 / 0.272 / 1.11 | 0.044 | +0.1526: T2 4.5 s | B 3, A/C 3 |
| AVL derivatives, level flight | 6.33 / 0.64 | 1.178 / -0.045 | 4.11 / 0.280 / 1.15 | 0.044 | +0.2666: T2 2.6 s | B worse than 3, A/C worse than 3 |
| AVL + pod body, level flight | 5.95 / 0.70 | 1.107 / -0.047 | 3.68 / 0.299 / 1.10 | 0.043 | +0.1979: T2 3.5 s | B worse than 3, A/C worse than 3 |
| app JSBSim plant | 5.49 / 0.78 | 1.016 / -0.050 | 3.89 / 0.225 / 0.87 | 0.024 | +0.1067: T2 6.5 s | B 3, A/C 3 |

#### Roll-rate gains (param_generator formulas)

|  | app | with AVL | diff |
|---|---|---|---|
| L_p roll damping (1/s) | -76.41 | -52.53 | +31.3 % |
| L_da roll power (1/s^2 per rad) | 367 | 428.4 | +16.7 % |
| RLL_RATE_FF | 0.4684 | 0.2759 | -41.1 % |
| RLL_RATE_P | 0.2342 | 0.138 | -41.1 % |
| RLL_RATE_FF the app writes (check) | 0.4684 |  |  |

#### Peak local cl per surface (AVL strips)

| case | surface | peak cl | at |
|---|---|---|---|
| cruise | Wing | 0.343 | y 0.610 z 0.069 |
| cruise | Vtail | -0.198 | y 0.014 z 0.014 |
| near_stall | Wing | 1.077 | y 0.001 z 0.037 |
| near_stall | Vtail | -0.322 | y 0.017 z 0.017 |
| stall | Wing | 1.327 | y 0.001 z 0.037 |
| stall | Vtail | -0.369 | y 0.017 z 0.017 |

#### Lattice convergence (cruise)

| mesh | CLa | Xnp | SM | Cmq | Clp | Cnb | pitch trim | spiral re | s |
|---|---|---|---|---|---|---|---|---|---|
| 4 x 12 | 5.7715 | 0.4661 | 0.1645 | -9.889 | -0.5884 | 0.0744 | +0.491 | +0.0476 | 0.02 |
| 6 x 20 | 5.8555 | 0.4693 | 0.1796 | -10.026 | -0.5857 | 0.0740 | +0.266 | +0.0477 | 0.10 |
| 8 x 32 | 5.8341 | 0.4676 | 0.1718 | -9.970 | -0.5837 | 0.0736 | +0.349 | +0.0476 | 0.42 |
| 12 x 48 | 5.8396 | 0.4678 | 0.1724 | -10.006 | -0.5830 | 0.0735 | +0.404 | +0.0476 | 2.18 |
| 16 x 72 | 5.8558 | 0.4685 | 0.1761 | -10.059 | -0.5826 | 0.0735 | +0.431 | +0.0476 | 10.58 |

#### Sensitivities (12x48)

| variant | case | SM | Clb | Cnb | pitch trim | spiral re (MODE) | Dutch roll (MODE) |
|---|---|---|---|---|---|---|---|
| base | cruise | 0.172 | -0.0997 | 0.0735 | +0.40 | +0.0476 | -1.084 6.590 |
| base | near_stall | 0.246 | -0.0861 | 0.0725 | -4.43 | +0.1526 | -1.110 3.924 |
| with_body | cruise | 0.116 | -0.1041 | 0.0536 | +0.14 | +0.0258 | -1.091 5.729 |
| with_body | near_stall | 0.185 | -0.0935 | 0.0523 | -3.22 | +0.0924 | -1.064 3.489 |
| z_cg_at_wing_root | cruise | 0.165 | -0.0929 | 0.0735 | +0.40 | +0.0481 | -1.097 6.588 |
| z_cg_at_wing_root | near_stall | 0.199 | -0.0794 | 0.0712 | -3.76 | +0.1557 | -1.110 3.874 |
| no_tail_incidence | cruise | 0.173 | -0.0997 | 0.0735 | -0.79 | +0.0474 | -1.081 6.587 |
| no_tail_incidence | near_stall | 0.246 | -0.0862 | 0.0725 | -5.62 | +0.1525 | -1.108 3.926 |
| trailing_leg_forces | cruise | 0.172 | -0.1080 | 0.0737 | +0.40 | +0.0433 | -1.074 6.613 |
| trailing_leg_forces | near_stall | 0.246 | -0.1238 | 0.0823 | -4.43 | +0.1190 | -1.095 4.284 |

