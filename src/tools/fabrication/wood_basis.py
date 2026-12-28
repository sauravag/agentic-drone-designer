"""Sourced strengths of solid wood for the flat-sided kit's checks (Pa). Each has a `<NAME>_BASIS` with its source."""

from typing import Final

_HANDBOOK: Final[str] = (
    "Wood Handbook, USDA Forest Products Laboratory, FPL-GTR-190 (2010), chapter 5, read 2026-12-23 in a copy at "
    "precisebits.com (the laboratory's own server refused the request)")

FINNISH_PLY: Final[str] = (
    "Handbook of Finnish Plywood, Finnish Forest Industries Federation, the edition after 1991's (file dated January "
    "2002), tests by VTT to EN 789, read 2026-12-24 at "
    "internationalplywood.nl/static/uploads-cms2/Handbook_of_Finnish_plywood.pdf")

BIRCH_FLAT_CRUSH_PA: Final[float] = 4.1e6
BIRCH_FLAT_CRUSH_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, table 5-3a, compression perpendicular to grain at 12 % moisture: paper birch 4,100 kPa, the lowest "
    "of the three birches (yellow 6,700, sweet 7,400). Applied to a nut pulled flat onto birch plywood, whose plies "
    "all lie across the load")

BALSA_SHEAR_PA: Final[float] = 2.1e6
BALSA_SHEAR_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, table 5-5a, balsa (Ochroma pyramidale), specific gravity 0.16, 12 % moisture: shear parallel to "
    "grain 2,100 kPa. An average of tests; the handbook doubts that its table 5-5 represents a species. The kit's "
    "balsa is booked at the same density, 160 kg/m3 (`stringer_density_kg_m3`); a lighter sheet is weaker")

BALSA_CRUSH_PA: Final[float] = 14.9e6
BALSA_CRUSH_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, table 5-5a, balsa, specific gravity 0.16, 12 % moisture: compression parallel to grain 14.9 MPa. An "
    "average of tests. Applied to the pod's cover bent along the pod, whose grain runs that way")

BALSA_STIFFNESS_PA: Final[float] = 3.4e9
BALSA_STIFFNESS_PA_BASIS: Final[str] = (
    "stand-in, 2026-12-24: balsa of 160 kg/m3 along its grain, the figure behind `BIRCH_PLY_OVER_BALSA`, which we know "
    "but could not read again at its source. Used for stiffness only, never for strength")

BIRCH_PLY_BENDING_WORST_PA: Final[float] = 10.6e6
BIRCH_PLY_BENDING_WORST_PA_BASIS: Final[str] = (
    f"{FINNISH_PLY}, table 3-2, birch plywood of 4 mm and 3 plies: characteristic bending strength across the grain of "
    "the face plies. The least of all its directions; applied to one 3 mm sheet that is bent every way at once")

BIRCH_PLY_OVER_BALSA: Final[float] = 2.0
BIRCH_PLY_OVER_BALSA_BASIS: Final[str] = (
    "stand-in, 2026-12-24: how much stiffer the kit's birch plywood is than its balsa along the pod. 6.8 GPa, the lower "
    f"of the two directions of 4 mm birch plywood in tension and compression ({FINNISH_PLY}, table 3-2), over about 3.4 "
    "GPa for balsa of 160 kg/m3, a figure we know but could not read again at its source")

BIRCH_PLY_BENDING_PA: Final[float] = 50.9e6
BIRCH_PLY_BENDING_PA_BASIS: Final[str] = (
    f"{FINNISH_PLY}, table 3-2, birch plywood of 6.5 mm and 5 plies: characteristic bending strength 50.9 MPa with the "
    "grain of the face plies along the span (across it 29.0), the lower 5 % of tests by EN 789. The 4 mm board with 3 "
    "plies has 65.9 along and only 10.6 across. Applied to two 3 mm sheets glued into one panel, the grain of both along "
    "the span: a thicker board of more plies, whose figure is the lower one")

BIRCH_PLY_BENDING_9MM_PA: Final[float] = 45.6e6
BIRCH_PLY_BENDING_9MM_PA_BASIS: Final[str] = (
    f"{FINNISH_PLY}, table 3-2, birch plywood of 9 mm and 7 plies: characteristic bending strength 45.6 MPa with the "
    "grain of the face plies along the span (across it 32.1), read again 2026-12-28 (Task 13p) on the handbook's printed "
    "page 19 (the PDF's 18th page), the table headed 'Table 3-2. Birch plywood'. Applied on the gross section (the "
    "section modulus of the full 9 mm) to three 3 mm sheets of 3 plies glued face to face, 9 plies against the board's "
    "7, the face grain of every sheet along the span, as BIRCH_PLY_BENDING_PA is to two; full bonding over the faces "
    "assumed")

BIRCH_PLY_PLANAR_SHEAR_PA: Final[float] = 3.20e6
BIRCH_PLY_PLANAR_SHEAR_PA_BASIS: Final[str] = (
    f"{FINNISH_PLY}, table 3-7, the same 6.5 mm board: characteristic planar (rolling) shear strength 3.20 MPa along the "
    "face grain. Under the 3.72 MPa of `load_case_basis.PLY_ROLLING_SHEAR_ALLOW_PA`. Riga Plywood Handbook 2022, revised "
    "2025 (finieris.com), has 2.81 for its sanded board, 12 % less")

BALSA_ROLLING_SHEAR_PA: Final[float] = 0.18 * BALSA_SHEAR_PA  # 0.38 MPa
BALSA_ROLLING_SHEAR_PA_BASIS: Final[str] = (
    f"{_HANDBOOK}, 'Rolling shear strength': 'In limited tests, rolling shear strength averaged 18% to 28% of "
    "parallel-to-grain shear values.' The lower end, on balsa's own value. Applied to what is glued to the inner face "
    "of the pod's cover and pulls it up or down, across its grain. No test of balsa itself was found")
