# Rumoca's aircraft-design study: what ISR-Forge can use (2026-12-14)

Source: <https://cognipilot.github.io/rumoca/user-guide/cfd/aircraft-design.html> (read 2026-12-14), with
<https://cognipilot.github.io/rumoca/user-guide/cfd/flow.html> and <https://github.com/CogniPilot/rumoca>.

## What rumoca is

- A Rust-native **Modelica compiler** (Apache-2.0, CogniPilot org). It turns a Modelica model into a symbolic
  equation set to simulate, differentiate or export as code (Rust, WebGPU, CUDA, CasADi; eFMI for discrete
  controllers).
- Python package `rumoca`, latest **0.11.1** on PyPI (checked 2026-12-14). Pre-1.0; the README asks CFD and
  numerical-methods experts to review its methods.
- **Install check (2026-12-14):**
  - macOS arm64 wheel 0.11.1: **broken**. `import rumoca` fails because `_native.abi3.so` links to
    `/nix/store/.../libiconv.2.dylib`, a path from the maintainers' build machine.
  - Linux aarch64 wheel in the `isr-forge` Docker image (Python 3.11): **works**.

## What the aircraft study does

A preliminary design of a four-seat trainer (300 nmi at 110 kt, 5,000 ft ISA, fixed 180 hp engine, Cessna 172S as
the anchor). Twelve parametric inputs (span, area, taper, dihedral, fuselage length and radius, two tail volumes,
four airfoil parameters).

- **Aerodynamics:** an in-house steady VLM (60 panels), an unsteady VLM, source panels for the body, and a coarse
  3D laminar Navier–Stokes startup. No STEP, STL or OpenVSP geometry import.
- **Sizing optimiser:** a Modelica sizing model with reverse-mode (adjoint) sensitivities, a projected
  backtracking local solver, and an optional twelve-start Halton multistart.
- **Drag-discrepancy refinement:** a trust-region loop (40 trials) that runs the VLM, measures how far its drag is
  from the sizing model's, updates a drag-discrepancy term in the sizing model, and re-sizes. Cruise power went
  from 87.85 kW to 77.33 kW after 15 accepted refinements.
- **Aeroelastics:** a half-span Euler–Bernoulli spar coupled to the VLM, iterated until nodal deflection changes
  by less than 0.01 mm (cruise tip deflection 34 to 39 mm).
- **Its own caveats:** "It does not establish airworthiness"; VLM "experimental validation remain[s] open"; the
  Navier–Stokes run needs "grid, boundary-distance and time-convergence studies … before using it for cruise
  drag"; multistart "gives no certificate of global optimality".

## Verified: rumoca builds differentiable engineering models

A toy level-flight power model (P = ½ρV³S·C_D, C_D = C_D0 + C_L²/(πAe), at S = 0.5 m², AR = 12, m = 4.86 kg,
V = 18 m/s), run in the Docker image:

| Quantity | rumoca | Hand calculation |
|---|---|---|
| P | 49.393 W | 49.39 W |
| dP/dC_D0 | 1786.05 | ½ρV³S = 1786.05 |
| dP/dAR | −1.1394 | −(induced power)/AR = −13.67/12 = −1.139 |

Forward and adjoint modes returned the same gradient (`Model.objective_gradient(objective, mode=...)`).

## How it can help ISR-Forge

### 1. Borrow the drag-discrepancy loop: fixes a known gap (recommended, no new dependency)

Today the critic has **no fix for a parasite-drag L/D gap**. `src/agent/critic.py` names the driver
("the extra drag is mostly parasite") but no knob addresses it: aspect ratio only cuts induced drag. This is why
the G1 4 h hybrid stops at the L/D gate: VSPAERO's C_D0 0.0266 against sizing's 0.0165, because sizing does not
see the 326 mm pod the generator and fuel tank need (later-queue item).

Rumoca's pattern applies directly, using the VSPAERO results ISR-Forge already computes:

1. After a VSPAERO run, form ΔC_D0 = C_D0(VSPAERO) − C_D0(sizing) at the cruise point.
2. Re-run sizing with that correction booked as a named, reported "VSPAERO drag correction" term.
3. Accept the re-sized design only within a trust region (bounded step, at most N refinements), and report each
   step, like the critic's rule-table steps today.

This keeps zero-LLM-maths intact: the correction comes from a deterministic tool, and every number traces to a
VSPAERO run.

### 2. A differentiable sizing backend: a spike, not a commitment

The explorer currently finds design changes by brute-force lever searches, with time budgets of 77 s (closure) and
18 s (improvement). A Modelica version of the sizing closure could return exact gradients of power, mass or
reserve with respect to every design parameter in one adjoint solve, and search with a gradient method plus a
small multistart.

Costs and risks:

- porting the sizing closure to Modelica is large;
- a pre-1.0 Rust/Modelica dependency;
- the macOS wheel is broken today; Docker only.

**Suggested spike:** port only the cruise-power and mass closure for g1, then compare rumoca's optimum and
gradients against today's explorer result and its finite differences.

### 3. Spar–VLM aeroelastic coupling: a reference for the wing-stiffness work

The coupled Euler–Bernoulli spar plus VLM loop is a compact pattern for wing-bending effects on lift and on
aileron effectiveness (the D-box that stops aileron reversal on g1_hand). It is worth reading if that work
resumes; it needs no rumoca dependency.

### Not useful for ISR-Forge now

- **Rumoca's VLM, UVLM and Navier–Stokes as the aero source:** VSPAERO is more mature, reads ISR-Forge's own
  OpenVSP geometry, and rumoca's solvers are self-described as unvalidated.
- **eFMI controller export:** ISR-Forge flies ArduPilot, which needs parameters, not generated controllers.
- **JSBSim, ArduPilot or PX4 integration:** none found.

## Recommendation

1. Implement the **VSPAERO drag-discrepancy refinement** (idea 1) in-house. It closes a real, open gap (the G1 4 h
   hybrid L/D stop) with no new dependency.
2. Run the **differentiable-sizing spike** (idea 2) only if explorer speed or optimality becomes a priority, and
   pin a rumoca version that installs cleanly on both macOS and Linux first.
