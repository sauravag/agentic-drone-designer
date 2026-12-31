# Flat-sided pod and the wing's joint to it: sourced figures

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

## The wing's loads on the pod

Used by `src/tools/fabrication/wing_joint_loads.py`, for the check of the side plates' tabs (`side_plate_tabs.py`). The loads
were collected for a bolted saddle, which was dropped on 2026-12-23: the wing's tubes pass through the pod's sides. All sources below were opened on 2026-12-23. 14 CFR Part 23 is the 1-1-11
edition: historical, replaced by performance rules in Amendment 23-64, and used here as a published engineering basis.

**Unsymmetrical wing load, 75 %.** 14 CFR 23.349(a)(2),
https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-349.pdf: "For normal, utility,
and commuter categories, in Condition A, assume that 100 percent of the semispan wing airload acts on one side of the
airplane and 75 percent of this load acts on the other side." The acrobatic category takes 60 percent (23.349(a)(1)). In the
diagram of 23.333(d) (same volume, sec23-333, page 221) Condition A is the positive manoeuvre at V_A; the gust point is C.
**The rule does not ask for the unsymmetrical load on top of the gust.** The kit applies it to the gust's moment all the
same. That is deliberately conservative (coordinator's ruling, 2026-12-23, made for the saddle and kept for the side plates'
tabs, which no load test has proven). The CS-VLA 349 text could not be retrieved (EASA's download links returned a web page). Not applied: 23.349(b), the aileron case at two thirds of the manoeuvring load factor.

**Factor of safety, 1.5.** 14 CFR 23.303 (same volume, sec23-301): "Unless otherwise provided, a factor of safety of 1.5
must be used." The loads here are limit loads.

**Fore-and-aft lift.** No new figure: the lift leans forward by CL_max over the wing's lift slope (Helmbold), both from
sizing. Measured from the zero-lift line, it is an upper value of the angle to the pod.

**Lateral gust.** No new figure: the tail's design side load (CS-VLA 443 gust or full deflection, whichever is larger), times
the wing's share of the mass and of the yaw inertia (`yaw_inertia`, an estimate).

**Ground friction, 0.5.** 14 CFR 23.561(c)(3) (same volume, sec23-561), for a landing with the wheels up: "Assuming, in the
absence of a more rational analysis— (i) A downward ultimate inertia force of 3 g; and (ii) A coefficient of friction of
0.5 at the ground." Only the friction is used.
- *Belly landing (EPP designs):* the wing's inertia while the booked pad crushes from the app's own 2.13 m/s sink speed.
- *Wingtip touching first:* a **stand-in**. The app has no such case and no source for one was found. A third of the weight
  rests on the tip, since 23.473(e) lets two thirds stay on the wing ("Wing lift not exceeding two-thirds of the weight
  of the airplane may be assumed to exist throughout the landing impact").

### Plywood glued face to face

Used for a side plate's second tab sheet and its sleeve boss. The glue loads the face plies in their own plane, and ANC-18
gives birch 540 psi = 3.72 MPa there (the "shear across the plies" row and its footnote below). The kit's epoxy figure,
6.89 MPa, is for carbon to carbon, so the check takes the lower one.

## Not used: the bolted saddle, dropped 2026-12-23

Kept as a record. Of the strengths below the code still uses the kit's own edge bearing, panel shear and tension, and the
shear across the plies, above.

### Strengths

**Nylon bolt, 53 MPa in tension, 30.6 MPa in shear.** DuPont's sheet for Zytel 101 L (PA66),
https://static.rapidonline.com/pdf/523661_da_en_01.pdf, read again: "Yield stress 50 mm/min, 23°C 527-11-2 M Pa 83 53", dry
as moulded and at 50 % relative humidity. The shear figure is 53 / sqrt(3), a method. These are **material** figures from
moulded bars, not a rating of a screw. No breaking load for PA66 screws was found (searched 2026-12-23: NBK's table,
https://www.nbk1560.com/en/products/technical/23_plasticscrew_tokusei/, leaves out PA66; Bossard's page did not open).

**Large washers.** ISO 7093-1:2000, Table 1, in the standard's public preview,
https://cdn.standards.iteh.ai/samples/13677/a0dc4c7265a048bcb627747f4d7cadf2/ISO-7093-1-2000.pdf (nominal size; hole min and
max; outside diameter max and min; thickness nominal, max and min, mm): "3 3,20 3,38 9,00 8,64 0,8 0,9 0,7", "4 4,30 4,48
12,00 11,57 1 1,1 0,9", "5 5,30 5,48 15,00 14,57 1 1,1 0,9". Westfield Fasteners' DIN 9021 sheet
(https://www.westfieldfasteners.co.uk/Standards/Washer-od3nom-M.pdf) gives the same diameters. The bearing check uses the
least outside diameter. The standard's washers are steel; a nylon one would bend.

**Threaded inserts.** None: the nuts are captive in plywood plates, so there is no insert strength to source.

**Plywood.** ANC-18, "Design of Wood Aircraft Structures", June 1951,
https://everyspec.com/DoD/DoD-PUBLICATIONS/ANC-18_JUN-1951_50480/ (a scan, read page by page). Birch-birch, three-ply, 0.125 in
(3.2 mm), 15 percent moisture, table 2-13 page 49. The kit's 3 mm birch ply is the nearest match, not the same product.

| Allowable in the code | ANC-18 | Verdict |
|---|---|---|
| edge bearing 15 MPa (kit setting, no source of its own) | crushing strength 3,590 and 3,200 psi; the lowest at any grain angle (eq. 2:51) is 2,866 psi = 19.8 MPa. Under a 1/4 in bolt the proportional limit is about 0.64 of it (figure 2-65) and "Ultimate loads can be assumed to be at least 50 percent above these values" (2.9050) | holds; 24 % below the crushing strength |
| panel shear 7 MPa (kit setting, no source of its own) | F_swx 1,800 psi = 12.4 MPa | holds, in the sheet's own plane only |
| shear across the plies 3.72 MPa (new) | table 2-12, page 46, "Shear in plane of plies": "One-third the shearing strength parallel to grain for the weakest species"; table 2-6, page 21, birch: 1,630 psi | 543 psi, rounded down to 540 |
| bending, grain at any angle, 23.4 MPa | moment at rupture 30.14 in-lb/in with the face grain along the span and 11.015 across it: 79.8 and 29.2 MPa on the full thickness | holds in both directions; 3.4 times too low where the grain runs along the span |

**The deck's face grain runs along the pod**, so its bending uses ANC-18's figures for that direction (table 2-13, page 49,
0.125 in birch): 30.14 in-lb per inch at rupture, 79.8 MPa over the safety factor, and 15.17 at the proportional limit,
40.1 MPa, at the limit load. The second governs. It is there because 14 CFR 23.305(a) wants no "detrimental, permanent
deformation" at the limit load.

The plan checked the deck's punch-through and tabs against the 7 MPa of panel shear. Their loads act across the plies, where
7 MPa is almost twice what ANC-18 gives, so the code uses 3.72 MPa there. Table 2-12's footnote: "These simplified strength
calculations are to be used only as a rough guide in preliminary design work, and are not acceptable for final design when the
results obtained differ considerably from those obtained by the more accurate methods given in this bulletin." The parts read
here give no more accurate figure for shear in the plane of the plies, so the condition can be neither met nor ruled out.
The code therefore sets the peak shear stress (1.5 times the average of a rectangle) against it, keeps 15 percent in hand,
and the build sheet asks for a load test.

**Crushing of the deck's face, 9.51 MPa.** Table 2-12, page 46, "Bearing at right angles to plane of plywood": "Compression
perpendicular to grain"; table 2-6, page 21, birch (Betula spp.), column (13): 1,380 psi. Section 2.1000, page 20, says what it
is: wood has no definite ultimate strength that way, so the stress at the proportional limit, lowered for variability, "was
increased by 50 percent to get design values comparable to those for bending, compression parallel to grain, and shear".

**A sheet bent in its own plane, 19.7 MPa** (the end frames, and the formers over the deck's tabs). The compressed edge gives
way first: eq. 2:51 with table 2-13's 3,590, 3,200 and 1,800 psi is lowest at 49.3 degrees to the grain, 2,866 psi. In
tension the kit's figure is 23.4 MPa. The grain of these parts may then run any way.

### Stand-ins

- An end frame's two sheets stand 4.5 mm (M4) or 6 mm (M5) apart, on spacers of the kit's plywood.
- They are at least two bolt diameters deep under the washer; bending usually asks for more.
- One 30 mm shear tab in the foot of each sheet.
- The former stands the fit clearance, 0.2 mm, outside the frame.
- The washer's load spreads at 45 degrees through the deck on its way to the former.

Rulings, not sources (coordinator, 2026-12-23): every ratio at most 0.85, M4 the smallest bolt, nylon bolts for Group 1 only.

### Why there are shear tabs

A study of a manufacturer's own CAD (MakeFlyEasy, 2026-12-23) found no aircraft that hangs its wing from bolts: two tubes
cross the fuselage and carry the lift in bearing. The bolted saddle has no known example there. So the bolts carry tension
only, tabs carry the loads along and across the pod, and the report should call the saddle unproven and ask for a static
load test before flight.
