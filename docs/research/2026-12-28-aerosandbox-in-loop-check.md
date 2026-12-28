# AeroSandbox inside the sizing loop (2026-12-28)

Question: should sizing call AeroSandbox's whole-aircraft methods (`AeroBuildup`, `VortexLatticeMethod`,
`LiftingLine`) as a fast aerodynamic check inside its loop, and if so for which figures? This study measures what they
give on three of the app's designs, against what sizing uses today and against the app's two heavier references,
VSPAERO and AVL, and what they cost. Nothing is wired into sizing and no product code changed. Branch
`research/aerosandbox-check`, from 595fea60.

Provenance. "sizing", "VSPAERO" and "AVL" figures are read from the app's own records of one pipeline run per design
in the Docker image (`scripts/research/aerosandbox/app_probe.py pipeline`: sizing, the as-built closure, the aero /
CAD stage with VSPAERO and AVL 3.52; SITL off). Sizing's drag terms are the app's own functions re-applied to the
inputs of the evaluation that produced the record's CD0 (`drag_terms.py`; they add up to the record's CD0 to 1e-9).
"AeroBuildup" (AB), "VLM" and "LiftingLine" (LL) figures are AeroSandbox's output (`asb_study.py`). The tables come
from `compare.py`; the re-sizing from `mass_effect.py`. Arithmetic of my own (static margin from a neutral point, the
parabolic fits CD = CD0 + k CL^2 over the mission's lift coefficients, the drag ratios) is marked "derived".

**Versions.** Every AeroSandbox table is from **AeroSandbox 4.6.1 / NeuralFoil 0.4.9 / numpy 2.4.6 / CasADi 3.8.2**,
the Docker image's versions (Python 3.11.18, Linux aarch64), run in the image (`--rm`, worktree mounted read-only),
unless marked "4.2.10". The project's Mac venv had AeroSandbox 4.2.10 / NeuralFoil 0.3.3 / numpy 2.5.4 (Python
3.12.14) when this study ran; `pyproject.toml` pins neither ("aerosandbox>=4.2.10", "neuralfoil"). Section 7 gives the
difference between the two versions, and 4.6.1 on macOS (a scratch venv) against the image.

## 1. The tool, from its source

| item | finding | read in |
|---|---|---|
| Versions | 4.6.1 (PyPI upload 2026-12-28 09:09 UTC) in the image; 4.2.10 (2026-07-05) in the Mac venv. **Five releases between 2026-12-24 and 2026-12-28** (4.3.0, 4.4.0, 4.5.0, 4.6.0, 4.6.1); NeuralFoil 0.4.9 uploaded 2026-12-28 08:39 UTC. The image (built 2026-12-28 18:05 IST) took the release of that morning | PyPI JSON; `pip show` in the image |
| Licence | MIT (AeroSandbox and NeuralFoil) | `aerosandbox-4.2.10.dist-info/licenses`, `pip show` (4.6.1, `License-Expression: MIT`) |
| `AeroBuildup` | "A fast estimate of the aerodynamic forces and moments on a whole airplane, built up from its parts, with friction." Wings: each strip's lift, profile drag and moment from NeuralFoil at the local angle, Re and Mach, "corrected for the finite span" (Raymer/DATCOM CL_3D/CL_2D); control surfaces bend the camber line (4.3.0+); "The flow that wings induce on each other, such as the downwash of the wing on the tail" (4.3.0+; absent in 4.2.10). Induced drag: from the lift and each wing's span efficiency "of a wing with straight edges and no twist, of the same aspect ratio, taper ratio ... and sweep (`e_theo` of Nita and Scholz)"; 4.2.10 also multiplied by Nita-Scholz's k_e_D0 = 0.836, which 4.3.0 removed ("induced drag 16 % lower. Before, it included some viscous drag, which was then counted twice"). Fuselages: slender-body lift and moment (Drela FVA 6.77-6.78) with viscous crossflow (Jorgensen, NASA TR R-474), skin friction Cf = (3.46 log10 Re - 5.6)^-2 times Götten's form factor (corner ratio fixed at 0.5, i.e. round), base and wave drag. Stall: through NeuralFoil's post-stall model per strip | `aero_buildup.py` docstring and code, both versions |
| What AB leaves out (its own words, 4.6.1) | spanwise lift distribution inside a section; twist and chord shape in induced drag; "The influence of fuselages on symmetric wings, of wings on fuselages ... For airplanes with a fuselage, `Cnb` is therefore too low, by 38 % to 73 % for the four airplanes that we checked"; "wings that leave a gap at the fuselage. Their static margins can be off by 10 % of the chord or more"; "Propulsors, ground effect, and interference drag". Known fault (4.4.1 notes): "at Reynolds numbers of about 100,000 ... `AeroBuildup` can give a rudder too little effect" | 4.6.1 docstring; GitHub release v4.4.1 |
| `VortexLatticeMethod` | Lifting surfaces only (no fuselages), camber line, horseshoe vortices, near-field forces; 4.6.1: control surfaces tilt the panel normals "as in AVL" (4.2.11+; ignored in 4.2.10), Trefftz-plane induced drag of each wing, Prandtl-Glauert, optional `include_profile_drag` (NeuralFoil). "It leaves out stall ..., fuselages, propulsors and wave drag" | `vortex_lattice_method.py`, CHANGELOG 4.2.11 and 4.3.0 |
| `LiftingLine` | "each wing section has the lift, drag and moment of its airfoil at its own angle of attack, which includes the downwash of all wings"; "Fuselages have the same forces as in `AeroBuildup`"; "The maximum lift is thus about as accurate as that of NeuralFoil's 2D data, which is often too high". `NonlinearLiftingLine` is the same solved by an optimizer, without fuselages (not run: no fuselage, slower) | `lifting_line.py`, `nonlinear_lifting_line.py` (4.6.1) |
| Derivatives | `run_with_stability_derivatives()`: CL, CD, CY, Cl, Cm, Cn by alpha, beta, p, q, r (per rad, rates nondimensional), `x_np` = x_ref - Cma / CLa c_ref. 4.2.10: finite differences (0.001 deg / 0.001 of the rate scale); 4.6.0: "Stability derivatives are exact ... by automatic differentiation" | code; release v4.6.0 |
| Reynolds range | NeuralFoil; CHANGELOG 4.3.0: "Small airplanes (Reynolds numbers below about 200,000): use `model_size="medium"`. At a Reynolds number of 50,000, the RMS error of `CL` ... is then 0.014, instead of 0.05 with the default size" (AB's default in 4.6.1 is "xsmall"). On static margin: "Expect larger differences if ... the tail has a low Reynolds number". NeuralFoil 0.4: "At Reynolds numbers below about a million, the lift curve of thin airfoils is as uneven near zero lift as that of XFoil, so stability derivatives can change a lot there, and with `model_size`" | CHANGELOG.md (repo, read via the GitHub API) |

## 2. What sizing uses today

All in `src/tools/sizing/aero_model.py`, called from `mission_solver._aero_state` once per aerodynamic evaluation (the
CD0 and k), and `mission_profile` (power, speeds).

| quantity | in the loop | formula and basis |
|---|---|---|
| wing + tail profile drag | NeuralFoil | cd_min of the cruise polar (alpha -5..20 deg, Re rounded to 2 s.f., Mach 0.05; tripped at the laminar fraction for a hand launch) x (S_w + S_t)/S_w; EPP x1.15 (`EPP_SURFACE_DRAG_FACTOR`, "unverified estimate"); blended-root delta. **Constant: no rise of profile drag with CL** |
| pod | formula | Raymer: 0.455/log10(Re)^2.58 x (1 + 60/f^3 + f/400) x Götten corner factor (through AeroSandbox's `fuselage_form_factor`) x wetted area (0.75 x perimeter x length); blunt-nose drag area table |
| booms | formula | same Cf and form factor on each boom tube |
| stopped lift rotors (quadplane) | calibrated | 0.00481 n D^2 / S (`STOPPED_ROTOR_DRAG_COEFF`, calibrated once on G2) |
| misc | factor | x1.15 on the clean sum ("gimbal, antennas, cooling, interference") |
| camera, gear | formula | outside the factor (`camera_drag_area_m2`, `gear_drag.sizing_gear_drag_m2`, runway only) |
| Oswald e, k | formula | Raymer straight wing e = 1.78(1 - 0.045 AR^0.68) - 0.64 (0.706 at AR 12); k = 1/(pi e AR); CD = CD0 + k CL^2 |
| CL_max | NeuralFoil + factor | 0.90 x max 2D CL of the polar at the stall Reynolds number (`CL_MAX_3D_FACTOR`) |
| lift-curve slope | absent in the mission | Helmbold, used after sizing (tail trim, gust and joint loads) |
| L/D cruise, loiter | formula | CL / (CD0 + k CL^2); loiter at CL* = sqrt(CD0/k), floored at 1.2 V_S |
| trim drag | absent | the kit's tail incidence is set after sizing so cruise trims at zero elevator (`tail_trim.py`) |
| balance | assumption | tail by volume coefficients (V_H 0.50, V_V 0.04); sizing's CG (`mass_model.sizing_cg_x_m`, used for the gear and the battery station) is the target margin 0.11 x mean chord ahead of the wing's AC at station 0.30, i.e. **the neutral point is taken to be the wing's AC**. No neutral point or static margin is computed in sizing |
| after CAD | VSPAERO, AVL | VSPAERO (thin-surface lattice, no pod, at loiter speed at the ceiling): CL_alpha, Cm_alpha + Nelson pod term -> x_np, packer balances SM 0.08-0.14; CD0 = OpenVSP ParasiteDrag component build-up + the app's nose, camera and gear terms; k = VSPAERO's induced fit + 0.38 CD0 (Kroo). The critic's L/D gate compares this with sizing at the sizing CLs (+-15 %) and can book a drag-area correction knob. AVL 3.52 (12 x 48, surfaces only, CDp = VSPAERO CD0, sea level, as-built mass and CG) gives the rate and cross derivatives to the flight model |

## 3. The three designs (Docker pipeline, default knobs)

| | g1 | g1_epp_hand | g2 |
|---|---|---|---|
| layout | pod_boom_tractor, wheels | single_boom_vtail_pusher, hand launch, EPP | pod_boom_tractor quadplane (4 stopped rotors, 2 lift booms) |
| sized MTOW / as built | 3.993 / 4.031 kg | 3.491 / 3.749 kg | 22.92 / 22.90 kg |
| wing | 0.3131 m^2, AR 12, MAC 0.1675 m, SD7037 | 0.6659 m^2, AR 12, MAC 0.2443 m, SD7037 | 1.2991 m^2, AR 12, MAC 0.3412 m, MH 32 |
| wing Re at cruise / stall (MAC) | 1.98e5 / 1.49e5 | 2.89e5 / 1.39e5 | 4.94e5 / 3.74e5 |
| tail Re at cruise (MAC) | h-tail 1.2e5, fin 1.9e5 | V-tail 3.4e5 | h-tail 3.5e5, fin 5.7e5 |
| cruise / loiter | 18.0 m/s CL 0.661 / 15.97 m/s CL 0.840 | 18.0 CL 0.272 / 10.41 CL 0.813 | 22.0 CL 0.613 / 19.54 CL 0.777 |
| CAD wing station, SM | 0.40, 0.112 | 0.50, 0.111 | 0.30, 0.110 |
| pipeline time (workers 1, shared machine) | 1112 s | 326 s | 319 s |

The kit of g1_epp_hand is "not ready to build" in this run and g2 has no laser kit (WR-01 pin); both still went
through the CAD stage, so VSPAERO and AVL ran on all three.

**The AeroSandbox model** (`asb_model.py`): the balanced layout as the AVL writer has it: wing from the plane of
symmetry to the tip with the app's airfoil and 3 deg dihedral, no twist, sections at the aileron ends; tails with
NACA 0010, turned nose-down by the app's tail-trim incidence; ailerons, elevator, rudder, ruddervators (a symmetric
"rv_pitch" and an antisymmetric "rv_yaw") on the app's hinge lines; the pod as a `Fuselage` on the app's profile (a
flat pod as a superellipse of the same area); booms as thin bodies with pointed ends; S_ref the app's, c_ref the MAC,
moment reference the as-built CG. Not modelled: gear, stopped rotors, propellers, camera. Flight points: cruise and
loiter at the service ceiling at sizing's CLs; 1.1 V_S at sea level at CL_max / 1.21. Each point untrimmed (controls
at zero) and trimmed (alpha and pitch control for CL and Cm = 0, Newton).

## 4. Results at cruise

Columns: sizing; AeroSandbox (AB with pod and booms, VLM 12 x 12 inviscid, LL); VSPAERO (the app's record); AVL (the
app's record, cruise trim at sea level and as-built mass; neutral point with the app's Nelson pod term added,
derived). "ref" = AVL where it has the figure, else VSPAERO. Full tables for loiter and 1.1 V_S and the drag split by
part are in section 9.

### 4.1 g1 (CL 0.661)

| quantity | sizing | AB | VLM | LL | VSPAERO | AVL | AB vs sizing | AB vs ref | VLM vs ref | cause |
|---|---|---|---|---|---|---|---|---|---|---|
| CD0 of the parts AB models (wing, tails, pod skin, booms) | 0.0172 | 0.0160 | | 0.0158 | | | -7 % | | | AB: NeuralFoil per strip, Götten FF, its own Cf; no nose term |
| CD0, AB + sizing's other terms (derived) | 0.03211 | 0.03078 | | | 0.03173 | | -4 % | -3 % | | gear 0.0109 (34 % of sizing's CD0) kept from sizing |
| CD at cruise, AB + sizing's other terms | 0.0485 | 0.0450 | | | 0.0486 | | -7 % | -7 % | | AB's lower k |
| L/D at cruise, same | 13.6 | 14.7 | | | 13.6 | | +8 % | +8 % | | |
| Oswald e (fit) | 0.706 | 0.817 | 0.978 | 0.792 | 0.689 | | +16 % | +19 % | | Nita-Scholz e_theo + NeuralFoil's CL-dependence, against Raymer's all-in e; VSPAERO adds 0.38 CD0 to k |
| trim drag at cruise | none | +0.03 % (trimmed against untrimmed CD) | | | | | | | | the tail-trim incidence does its job |
| CL_alpha /rad | 5.32 (Helmbold) | 5.50 | 5.44 | 5.61 | 5.70 | 5.41 | +3 % | +2 % | +1 % | |
| CL_max, wing alone (untrimmed) | 1.208 | 1.289 | | 1.289 | | | +7 % | | | sizing's 0.90 x 2D against AB's finite-wing model |
| neutral point aft of wing AC (MAC) | 0 (assumed) | 0.379 | 0.255 surf. | 0.279 | 0.182 | 0.194 | | +0.19 MAC | | |
| static margin at CAD CG | (0.11 target) | 0.308 | 0.185 surf. | 0.209 | 0.112 | 0.124 | | +0.18 | | AB: tail at Re 1.2e5; see 5.3 |
| static margin, surfaces only | | 0.343 (AB no bodies) | 0.185 | | 0.149 | 0.163 | | +0.18 | +0.022 | |
| pitch trim, cruise (deg) | 0 | -0.12 | -1.10 | +0.65 | | +0.64 (with pod) | | | | |
| Cl_beta | | -0.055 | -0.076 | -0.097 | -0.048 | -0.075 | | -26 % | +1 % | |
| Cn_beta | | 0.137 | 0.101 | 0.157 | 0.081 | 0.078 | | +76 % | +29 % | AB no pod-fin interference; VLM fin |
| CY_beta | | -0.503 | -0.331 | -0.591 | | -0.273 | | +84 % | +21 % | |
| Cl_p | | -0.553 | -0.576 | -0.601 | | -0.575 | | -4 % | +0.1 % | |
| Cn_p | | -0.081 | -0.099 | -0.095 | | -0.093 | | -13 % | +6 % | |
| Cl_r | | 0.136 | 0.132 | 0.145 | | 0.129 | | +5 % | +2 % | |
| Cn_r | | -0.108 | -0.081 | -0.133 | | -0.065 | | +67 % | +26 % | |
| Cm_q | | -22.1 | -13.88 | -17.8 | | -13.84 | | +60 % | +0.3 % | |
| CY_r | | 0.326 | 0.271 | 0.414 | | 0.220 | | +48 % | +23 % | |

### 4.2 g1_epp_hand (CL 0.272)

| quantity | sizing | AB | VLM | LL | VSPAERO | AVL | AB vs sizing | AB vs ref | VLM vs ref | cause |
|---|---|---|---|---|---|---|---|---|---|---|
| CD0 of the parts AB models | 0.0216 | 0.0205 | | 0.0206 | | | -5 % | | | sizing's EPP x1.15 has no AB counterpart; AB tripped at the same 0.30 laminar fraction |
| CD0, AB + sizing's other terms | 0.02481 | 0.02354 | | | 0.02533 | | -5 % | -7 % | | |
| CD at cruise, same | 0.0276 | 0.0256 | | | 0.0279 | | -7 % | -8 % | | |
| L/D at cruise, same | 9.86 | 10.61 | | | 9.73 | | +8 % | +9 % | | low cruise CL: profile drag dominates |
| Oswald e (fit) | 0.706 | 0.935 | 1.02 | 0.955 | 0.753 | | +32 % | +24 % | | over CL 0.12-0.91; NeuralFoil's drag bucket flattens the fit |
| CL_alpha | 5.32 | 6.18 | 5.91 | 6.10 | 6.16 | 5.88 | +16 % | +5 % | +1 % | |
| CL_max, wing alone | 1.209 | 1.280 | | 1.298 | | | +6 % | | | |
| static margin at CAD CG | | 0.151 | 0.175 surf. | 0.156 | 0.111 | 0.120 | | +0.03 | | |
| static margin, surfaces only | | 0.167 | 0.175 | | 0.159 | 0.170 | | -0.003 | +0.005 | V-tail at Re 3.4e5: AB agrees |
| pitch trim, cruise | 0 | +0.70 | +0.35 | +0.79 | | +0.48 | | | | |
| Cl_beta / Cn_beta / CY_beta | | -0.102 / 0.0748 / -0.548 | -0.110 / 0.0737 / -0.454 | -0.142 / 0.0887 / -0.618 | -0.111 / 0.0717 | -0.110 / 0.0734 / -0.456 | | -7 / +2 / +20 % | -0.3 / +0.5 / -0.4 % | |
| Cl_p / Cn_p | | -0.614 / -0.0089 | -0.583 / -0.0187 | -0.630 / -0.0200 | | -0.583 / -0.0193 | | +5 / -54 % | +0.1 / -3 % | |
| Cl_r / Cn_r | | 0.089 / -0.0337 | 0.103 / -0.0360 | 0.111 / -0.0477 | | 0.104 / -0.0359 | | -14 / -6 % | -0.9 / +0.1 % | |
| Cm_q / CY_r | | -7.68 / 0.177 | -9.75 / 0.211 | -9.32 / 0.264 | | -9.72 / 0.211 | | -21 / -16 % | +0.3 / -0.1 % | |

### 4.3 g2 (CL 0.613)

| quantity | sizing | AB | VLM | LL | VSPAERO | AVL | AB vs sizing | AB vs ref | VLM vs ref | cause |
|---|---|---|---|---|---|---|---|---|---|---|
| CD0 of the parts AB models | 0.0131 | 0.0121 | | 0.0121 | | | -7 % | | | |
| CD0, AB + sizing's other terms | 0.02365 | 0.02258 | | | 0.02148 | | -5 % | +5 % | | stopped rotors 0.0075 (32 % of CD0) kept from sizing |
| CD at cruise, same | 0.0378 | 0.0356 | | | 0.0349 | | -6 % | +2 % | | |
| L/D at cruise, same | 16.2 | 17.2 | | | 17.5 | | +6 % | -2 % | | |
| Oswald e (fit) | 0.706 | 0.765 | 0.972 | 0.757 | 0.740 | | +8 % | +3 % | | |
| CL_alpha | 5.32 | 5.62 | 5.58 | 5.69 | 5.79 | 5.56 | +6 % | +1 % | +0.4 % | |
| CL_max, wing alone | 1.104 | 1.211 | | 1.191 | | | +10 % | | | MH 32 at Re 3.7e5 |
| static margin at CAD CG | | 0.218 | 0.184 surf. | 0.193 | 0.110 | 0.138 | | +0.08 | | |
| static margin, surfaces only | | 0.241 | 0.184 | | 0.145 | 0.174 | | +0.07 | +0.010 | |
| pitch trim, cruise | 0 | -0.96 | -1.82 | -0.52 | | -0.59 | | | | |
| Cl_beta / Cn_beta / CY_beta | | -0.058 / 0.086 / -0.509 | -0.079 / 0.103 / -0.476 | -0.090 / 0.093 / -0.570 | -0.044 / 0.069 | -0.079 / 0.075 / -0.367 | | -26 / +15 / +39 % | +0.6 / +38 / +30 % | |
| Cl_p / Cn_p | | -0.551 / -0.082 | -0.576 / -0.097 | -0.604 / -0.089 | | -0.575 / -0.091 | | -4 / -10 % | +0.1 / +6 % | |
| Cl_r / Cn_r | | 0.119 / -0.052 | 0.116 / -0.064 | 0.123 / -0.064 | | 0.113 / -0.048 | | +6 / +9 % | +3 / +34 % | |
| Cm_q / CY_r | | -11.6 / 0.225 | -10.29 / 0.290 | -11.45 / 0.295 | | -10.27 / 0.224 | | +13 / +1 % | +0.2 / +30 % | |

Figures: drag polars at cruise speed at the ceiling (sizing, VSPAERO, AB with and without bodies, AB's fit with
sizing's other terms, VLM inviscid and with profile drag, LL; AB's trimmed cruise and loiter points).

![g1: drag polars](images/2026-12-28-aerosandbox-g1.png)
![g1_epp_hand: drag polars](images/2026-12-28-aerosandbox-g1_epp_hand.png)
![g2: drag polars](images/2026-12-28-aerosandbox-g2.png)

## 5. What the comparison says

### 5.1 Drag (measured)

- On the parts it models, AeroBuildup's zero-lift drag is 5-7 % below sizing's (all three). Both rest on NeuralFoil
  for the surfaces and Götten's form factor for the pod, so this is not an independent check: the differences are the
  per-strip Reynolds numbers, AB's skin-friction line for the pod and booms, and sizing's EPP factor and blunt nose.
- AB models none of the terms that make sizing's CD0 large on two designs: **the gear is 34 % of g1's CD0** (0.0109),
  **the stopped rotors 32 % of g2's** (0.0075), plus the 15 % misc factor and the camera. "AeroBuildup alone" therefore
  has an L/D 22-61 % above sizing's and VSPAERO's; it cannot replace the build-up, only its surface and pod terms.
- AB's lift-dependent drag is lower: e (fitted over the mission's CLs) 0.77-0.94 against sizing's 0.706, and against
  VSPAERO's 0.69-0.75 (which includes Kroo's 0.38 CD0). AB's induced part is Nita-Scholz's inviscid e_theo since 4.3.0;
  the viscous part comes from NeuralFoil's drag rising with CL.
- Trim drag at cruise is -1.0 % to +0.6 % of CD (AB, trimmed against untrimmed); at loiter +1.8 % (g1), +1.2 % (g1_epp_hand),
  +1.6 % (g2). Sizing's omission of trim drag costs little, because the kit's tail incidence trims cruise.
- With sizing's other terms kept, AB's polar gives 6-8 % less drag at cruise than sizing, and -8 % to +2 % against VSPAERO.
- **Effect on mass** (clean in-memory re-sizing: `parasite_drag_coefficient` and `induced_drag_factor` multiplied by
  AB's ratios at every evaluation; plain sizing at default knobs, Docker image; `mass_effect.py`). Ratios (derived):
  r_CD0 0.959 / 0.949 / 0.955, r_k 0.864 / 0.755 / 0.923 for g1 / g1_epp_hand / g2.

| design | baseline MTOW | CD0 only | k only | both | cruise power, both | battery energy, both | propulsion set |
|---|---|---|---|---|---|---|---|
| g1 | 3.951 kg | 3.906 (-1.2 %) | 3.751 (-5.1 %) | **3.723 (-5.8 %)** | 95.1 -> 84.2 W (-11.4 %) | -11.5 % | 6S QAA2814 -> 4S 2212 |
| g1_epp_hand | 2.238 kg | 2.238 (0) | 2.074 (-7.3 %) | **2.135 (-4.6 %)** | 85.1 -> 79.9 W (-6.1 %) | -9.0 % | 4S 2212 -> 2S 1806 |
| g2 | 22.86 kg | 22.86 (0) | 22.86 (0) | **21.85 (-4.4 %)** | 489 -> 460 W (-6.0 %) | -6.1 % | 12S 5025 -> 8S 4120 |

  The steps (CD0 alone moves nothing on two designs, "both" is heavier than "k only" on g1_epp_hand) are the discrete
  pack and propulsion sets, not the aerodynamics. (Plain sizing; g1_epp_hand's baseline 2.238 kg differs from the
  pipeline's 3.49 kg closed design, which the closure sizes on the kit-structure model and the kit's ledger.)
- **Direction against real flight data.** The app's cruise power reads about 10 % low against Believer flight data
  (`.worktrees/believer/docs/research/2026-12-26-believer-1960-measurements.md`: "log A: 1.18 x predicted; C:
  1.06-1.10; D: 1.03"). AeroBuildup's drag would lower cruise power by a further 6-11 %: **the wrong way.** I did not
  model the Believer itself.

### 5.2 Lift and stall (measured, then judgement)

- CL_alpha: AB and LL within 1-6 % of VSPAERO and AVL; sizing's Helmbold slope (not used in the mission) is 3-16 % lower.
- CL_max of the wing alone (untrimmed sweep at V_S, sea level): AB 1.211-1.289 and LL 1.191-1.298 against sizing's
  1.104-1.209, i.e. **6-10 % higher**; the finite-wing knock-down implied is 0.96 (AB; SD7037 at 1.49e5: 1.289 against
  NeuralFoil 0.4.9's 2D 1.343 at 1.5e5 in `polar_versions.py`) against sizing's 0.90. The whole aircraft untrimmed reaches
  1.34-1.44 because the tail lifts at high alpha with the elevator at zero; that is not a usable CL_max.
- Judgement: LL's own docstring says NeuralFoil's maximum lift "is often too high", and both 3D methods inherit it.
  Sizing's 0.90 is the conservative side; a 6-10 % higher CL_max would shrink the wing and is not better founded.

### 5.3 Balance (measured, then judgement)

- **Sizing's balance assumption is far off.** Sizing places its CG 0.11 mean chord ahead of the wing's AC, i.e. it
  takes the neutral point at the wing AC. VSPAERO + Nelson puts the neutral point 0.16-0.18 MAC aft of the wing AC on
  the balanced layouts, AVL + Nelson 0.17-0.19 MAC. Trimmed at sizing's CG on the in-loop layout (station 0.30), the
  VLM's surfaces-only margin is 0.365 / 0.327 / 0.353 and AB's 0.452 / 0.315 / 0.376 (g1 / g1_epp_hand / g2), with
  elevator trims of -7.4 / -1.5 / -7.0 deg (VLM): sizing's CG, which places the gear and the battery, is about 0.2 MAC
  too far forward. The CAD packer corrects the real balance later (all three ended at SM 0.110-0.112).
- **VLM (4.6.1) neutral point, lifting surfaces only, against AVL's**: +0.022 (g1), +0.005 (g1_epp_hand), +0.010 (g2)
  MAC; against VSPAERO's +0.036, +0.017, +0.040 MAC. With the app's Nelson pod term added (derived) it would be within
  about 0.02-0.04 MAC of the post-CAD figures. It is almost independent of the station: VLM's NP aft of the wing AC
  is 0.259 / 0.221 / 0.247 MAC in the loop (station 0.30) against 0.255 / 0.221 / 0.233 after CAD (stations 0.40 /
  0.50 / 0.30); the Nelson pod term does depend on the station (g1: 0.115 /rad at 0.30, 0.211 /rad at 0.40).
- **AeroBuildup's neutral point is not usable on g1**: surfaces-only margin 0.343 against AVL's 0.163 (+0.18 MAC), g2
  +0.07 MAC, g1_epp_hand -0.003. With model_size "large" g1's AB neutral point moves 13 mm (0.08 MAC). g1's h-tail
  flies at Re 1.2e5, NACA 0010 near zero lift: exactly where the CHANGELOG warns ("Expect larger differences if ... the
  tail has a low Reynolds number"; NeuralFoil 0.4: thin airfoils' lift curve "uneven near zero lift", "stability
  derivatives can change a lot there, and with `model_size`"). AB's pod is also weaker than Nelson's: with the bodies
  the AB margin falls by 0.035 / 0.016 / 0.023 MAC, Nelson's term moves VSPAERO's by 0.037 / 0.048 / 0.035.

### 5.4 Lateral and rate derivatives against AVL (measured)

- **VLM (4.6.1) against AVL**: Cl_p within 0.1 % on all three; Cm_q within 0.3 %; Cl_r 1-3 %; Cn_p 3-6 %; Cl_beta
  0.3-1 %. On the V-tail (g1_epp_hand) every lateral derivative is within 0.5 %. On the conventional tails the fin
  terms differ: Cn_beta +29 % / +38 %, CY_beta +21 % / +30 %, Cn_r +26 % / +34 %, CY_r +23 % / +30 % (g1 / g2). Cause
  not isolated (both are lattices; AeroSandbox's fin is a separate one-sided `Wing` from the boom upward, AVL's a
  separate surface; the 4.6.1 docstring says a fin standing on a tail needs a cross-section there).
- For scale: the formulas the flight model falls back on without AVL were 29-31 % off in Cl_p and 6-48 % in Cn_p and
  Cl_r on the AVL study's designs (`.worktrees/avl-check/docs/research/2026-12-28-avl-stability-check.md`, 5.1-5.2).
- AB is not a substitute: Cm_q +60 % (g1), Cn_p -54 % (g1_epp_hand), Cn_beta +76 % (g1); LL is between.
- Not compared: control derivatives (Cl_da, Cm_de, Cn_dr, the ruddervator mixes); I ran trims, not control sweeps.

## 6. Cost

Wall time per call (median of 5 after a first call, seconds). Docker: image, 3 CPUs, host load average 9-20 during
the runs (`uptime`). macOS: scratch venv with the same versions, load 11-12.

| call | Docker (Linux aarch64) | macOS arm64 |
|---|---|---|
| AB `run()` | 0.012-0.017 (first 0.24-0.27) | 0.013-0.014 (first 0.35) |
| AB `run_with_stability_derivatives()` | 0.023-0.031 | 0.025-0.030 |
| LL `run()` / derivatives | 0.019-0.027 / 0.038-0.073 | 0.018 / 0.039-0.046 |
| VLM 12 x 12 `run()` / derivatives | 6.5-10.5 / 7.5-11.0 | 0.52-0.59 / 0.56-0.60 |
| VLM 4 x 4 (converged, below) | 0.8-2.2 | 0.015 |
| one design's whole study (both layouts, ~600 analyses) | 15-45 min | 15 min |
| first AB call in a fresh process (imports, NeuralFoil load) | | 7.4 s (one measurement) |

The VLM is 20-60x slower in the image than on the Mac at the same version and resolution; I did not find why (the
container's BLAS under a CPU limit is the likely place).

**VLM convergence** (cruise, chordwise x spanwise per section; three sections a wing half): from 4 x 4 to 16 x 20 the
neutral point moves 0.8 mm (g1), 0.7 mm (g1_epp_hand), 0.8 mm (g2), i.e. under 0.005 MAC; CL_alpha 0.15 %, Cl_p 0.3 %,
Cn_beta 1.1 %. 4 x 4 is enough for a check.

**Evaluations per sizing** (recording wrapper on `parasite_drag_coefficient`, ISR_FORGE_WORKERS=1):

| run | aerodynamic evaluations | distinct geometries (12 s.f.) | time today |
|---|---|---|---|
| g1 plain sizing (Mac venv, 4.2.10) | 1,768 | 1,109 | 2.7 s cold, 0.9 s warm |
| g1 as-built closure (Mac venv, 4.2.10) | 4,890 | 2,401 | 140 s with one worker (load 12) |
| g1 full pipeline: closure, CAD re-run re-sizing (image) | 8,312 | 4,085 | |
| g1_epp_hand / g2 full pipeline (image) | 5,379 / 2,209 | 3,187 / 1,816 | |

What an in-loop call would add (derived): one AB `run()` per evaluation, ~0.014 s x 1,768 = **~25 s per plain g1
sizing** (10-25x today's), ~16 s memoised on geometry, ~68 s per serial closure. With derivatives, double. A VLM per
evaluation is out of the question in the image. Called once per settled sizing pass (the converged geometry), the cost
is one AB or one 4 x 4 VLM call, 0.02-2 s. Memoising on the geometry works: AB is a pure function of the geometry and
the operating point.

**Determinism.** The same study on the same g1 record in the image (Linux, Python 3.11, numpy 2.4.6) and on macOS
(Python 3.12, numpy 2.5.5), both AeroSandbox 4.6.1 / NeuralFoil 0.4.9: the largest relative difference over every
stored number is 3.2e-7, on a trim residual Cm of 1.8e-8; the polars of `polar_versions.py` agree to 1e-15. **Across
platforms at one version it is deterministic; across versions it is not** (section 7).

**Smoothness.** AB's CD over 101 steps of 0.01 deg in alpha and of 0.04 % in speed (Reynolds) around cruise: the
largest second difference is within 3-10 % of the median one on all three designs (e.g. g1 alpha 9.6e-8 against 9.3e-8):
no jumps. 4.6.0 made AB's remaining switches smooth ("analysis_confidence is a smooth minimum ... Two more switches in
`AeroBuildup` are smooth"). The jumps in section 5.1's mass table come from the pack and propulsion sets.

## 7. Versions: 4.2.10 / 0.3.3 against 4.6.1 / 0.4.9 (measured)

**NeuralFoil polars as sizing calls them** (`polar_versions.py`: the app's alpha sweep, Mach 0.05, the library's
default model size, which changed from "large" to "medium"): SD7037 CL_max +2.1 to +2.5 % at Re 1e5-3e5, cd_min -0.3
to -3.7 %, zero-lift angle by up to 0.09 deg; MH 32 CL_max -0.4 to +0.5 %, cd_min +0.1 to **-6.9 %** (Re 1e5); NACA
0010 CL_max 0 to +0.7 %, cd_min -0.5 to -3.2 %. These feed sizing directly: g1's plain sizing gives 3.969 kg on the
Mac venv (4.2.10) and 3.951 kg in the image (4.6.1), -0.44 %; the closures 3.972 kg (Mac) and 3.993 kg (image pipeline).

**AeroSandbox's 3D methods** (g1, in-loop layout, cruise; 4.2.10 Mac venv against 4.6.1): AB CD -8.1 % (0.03137 ->
0.02883), its induced drag -16 % (0.01360 -> 0.01141, as the 4.3.0 notes say), Cn_beta +64 %, Cl_p -11 %, Cl_beta
-18 %, neutral point -3.9 mm; VLM CD +7.8 % (0.01045 -> 0.01126) and **4.2.10's VLM has no control surfaces** (no
trim); 4.2.10's LiftingLine gives Cl_p = -0.0016 and Cn_r = -0.0025 (unusable) and CL_max 1.10 against 1.38.

**Changelog (CHANGELOG.md at the repo head and the GitHub releases, read 2026-12-28)**: 4.2.11 "VortexLatticeMethod now
models control surface deflections, which it used to ignore"; 4.3.0 "many results change ... The largest changes are
in AeroBuildup: airplanes with a tail have a smaller static margin, and induced drag is about 16 % lower", wing-on-tail
downwash, fuselages "destabilize less", control surfaces bend the camber line, NeuralFoil 0.4 ("the median change is at
most 0.006 in CL and 1.4 % in CD"), defaults "one size smaller"; 4.3.1 V-tails "CL rises by 5 % and CD by 18 %, and
the side force and the roll damping get 38 % smaller"; 4.4.0 airfoils near stall, induced drag of one-sided wings
(fins); 4.5.0 airfoil and twist blending between sections; 4.6.0 exact derivatives, transition inputs (`n_crit`,
`xtr_*`) in the 3D analyses; 4.6.1 "requires NeuralFoil 0.4.8 or newer ... other results change at most by rounding,
except ... VortexLatticeMethod on panels shorter than about a millimeter".

## 8. Recommendation

Measured facts are in sections 4-7; what follows is judgement.

**Replace: nothing.**
- CD0: AB's surface and pod drag rests on the same NeuralFoil polars and Götten form factor as sizing's and differs by
  5-7 %; it models none of gear, stopped rotors, camera, misc (a third of the CD0 on g1 and g2). It is not better
  founded, and it moves cruise power the wrong way against the only flight data the project has.
- Oswald e: AB's 0.77-0.94 is an inviscid planform estimate plus NeuralFoil's drag rise; sizing's 0.706 is an
  empirical all-in figure that VSPAERO + Kroo confirms within 2-7 %. Using AB's would lower mass 4-6 % and cruise power
  6-11 % against data that say the app is already 10 % low.
- CL_max: AB / LL are 6-10 % above sizing's rule and inherit NeuralFoil's optimism (LL's own words). Keep 0.90.

**Cross-check, and report a note when they disagree** (one call per settled sizing pass, not per evaluation):
- Drag at the cruise and loiter CLs, AB's polar plus sizing's own gear / rotor / camera / misc terms, against sizing's
  polar: note when they differ by more than 10 % (they differ by 6-8 % on all three today, so a 10 % band would be
  silent on these designs).
- CL_max of the wing alone: note when AB's is below sizing's (sizing would then not be conservative) or more than 15 %
  above it.
- Trim at cruise and near stall at the balanced CG is not available before CAD; leave trim to AVL after CAD.

**Add: an in-loop balance estimate**, from the VLM (4.6.1) on the lifting surfaces plus the app's Nelson pod term at the
sizing station, not from AeroBuildup. Use it to place sizing's CG (`sizing_cg_x_m`) at the target margin ahead of that
neutral point instead of ahead of the wing AC; that moves the CG sizing uses for the gear and the battery station aft
by about 0.2 MAC. Expected agreement with the post-CAD VSPAERO / AVL neutral point: 0.02-0.04 MAC on these designs.
Cost: one 4 x 4 VLM per settled pass (0.015 s on the Mac, 1-2 s in the image as it is), memoised on geometry.

**AVL fallback: yes, for the rate derivatives**, VLM (4.6.1) instead of the formulas when the AVL binary is missing:
Cl_p, Cm_q, Cl_r, Cn_p, Cl_beta within 0.1-6 % of AVL on all three designs, where the formulas were off by 29-31 % (Cl_p) and up to 48 % (Cn_p, Cl_r).
Keep a note that on conventional fins Cn_beta, CY_beta, Cn_r, CY_r were 21-38 % above AVL; and check the control
derivatives first (not compared here).

**Effect on mass of the recommendation as made: none** (no figure is replaced). The balance estimate moves the gear
and battery station, which changes the gear's drag and mass a little; I did not size that. Had AB's drag replaced
sizing's: g1 -5.8 %, g1_epp_hand -4.6 %, g2 -4.4 % MTOW, each on a different propulsion set (table in 5.1).

**Before any of it: pin the versions** (aerosandbox==4.6.1, neuralfoil==0.4.9) in `pyproject.toml`. Five AeroSandbox
releases in four days changed AB's induced drag by 16 %, its Cn_beta by 64 % and sizing's own polars by up to 7 %.

**Risks.**
- Validity: g1's tail at Re 1.2e5 is where AB's neutral point fails (0.18 MAC off) and depends on NeuralFoil's model
  size; the VLM, being inviscid, does not have that problem but does not see low-Re lift loss either.
- Fuselage model: AB's pod is a body of revolution (corners only through an equal-area superellipse here); its
  pod-wing and pod-fin interference are absent (AB's own Cn_beta warning). Gear, wheels, propellers, stopped rotors are
  not modelled by any AeroSandbox method.
- Trim drag: small here (under 2 %) because the kit's tail incidence trims cruise; a design without that incidence would
  carry more.
- Speed in the image: the VLM is 20-60x slower there than on the Mac.

## 9. What I could not do or verify

- The full loiter and 1.1 V_S tables and the drag split by part are in `compare.py`'s `tables.md` (scratch); the
  headlines are in section 5. Near-stall AVL trims were not compared with AeroSandbox's.
- Control derivatives were not compared; the VLM's control power is untested here.
- Counts of plain sizing and of the closure were measured on the Mac venv (4.2.10), the pipeline counts in the image
  (4.6.1); the count depends on the iteration, not on the version, but I did not re-measure the plain count in 4.6.1.
- The cause of the VLM's fin-term difference to AVL on conventional tails, and of the VLM's slowness in the image.
- The Believer was not modelled; the "wrong way" finding is only about the direction of the change on our designs.
- The mass effect is a plain sizing with uniform ratios, not a closure, and the ratios were taken on the closed design.
- NonlinearLiftingLine was not run.
