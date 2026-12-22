# Flat-sided pod and wing saddle: sourced figures

## Corner drag

Used by `src/tools/sizing/aero_model.py` (`corner_drag_factor`, `CORNER_DRAG_BASIS`).

**Source.** Götten, F.; Havermann, M.; Braun, C.; Marino, M.; Bil, C., "Improved Form Factor for Drag Estimation of
Fuselages with Various Cross Sections", Journal of Aircraft, 2021, DOI 10.2514/1.C036032. The paper itself was not read.
The equation below is the one in aerosandbox 4.2.10 (`fuselage_form_factor` in
`aerodynamics/aero_3D/aero_buildup_submodels/fuselage_aerodynamics_utilities.py`), read on 2026-12-22. Its docstring names
the paper and quotes a coefficient of determination of 0.95.

**Equation.** With `f` the fineness (length over diameter) and `r` twice the corner radius over the body width
(0: a square, 1: a circle):

    FF = (-0.825885 r^0.411795 + 4.0001) f^(-0.340977 r^7.54327 - 2.27920) - 0.013846 r^1.34253 + 1.11029

**How it is used.** Only as a ratio: `FF(f, corner radius / width) / FF(f, circle)`, which multiplies the Raymer form
factor that sizing already used. `f` is the length over the equivalent diameter (the circle of the section's area). A
round pod takes the factor 1 exactly, so its drag does not move.

**Values** (calculated here from the equation, 2026-12-22):

| Fineness | Corner 0.105 of the width | Corner 0.125 of the width | Corner 0.25 of the width |
|---|---|---|---|
| 5 | 1.049 | 1.048 | 1.042 |
| 7 | 1.031 | 1.031 | 1.026 |
| 9 | 1.024 | 1.023 | 1.019 |

The G1's 115.5 × 96.5 × 682 mm pod (fineness 5.76, corner 0.104 of the width) takes 1.041.

**Limits.**

1. The equation was fitted to rounded squares. A pod wider than it is deep is outside the fit, so its factor is an
   approximation.
2. The library's docstring says the fit is on fairly well-shaped fuselages and is over-optimistic for unoptimised ones,
   that it assumes fully turbulent flow, and that it leaves out base separation (other than minor separation at the aft
   closure).
3. The range of fineness the equation was fitted over is unknown here: the paper was not read, only aerosandbox's
   implementation, which states no range. Whether the pods above lie inside it has not been checked.
