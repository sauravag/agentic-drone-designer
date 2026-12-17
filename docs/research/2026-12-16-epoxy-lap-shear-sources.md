# Epoxy lap-shear strength: sourced findings (read 2026-12-17)

Purpose: source two epoxy lap-shear allowables, which come from different rows of the same datasheet.

- `DEFAULT_EPOXY_LAP_SHEAR_PA` (6.89 MPa, from the FRP row; one constant since Task 6c2, user decision 2026-12-17)
  sizes the centreline overwrap lap (`tubes.py`) and the bonded spar insert and sleeve development length. Until
  Task 6c2 the overwrap used a 15 MPa round-down of the aluminium row, and the insert had its own constant
  `spar_inserts.INSERT_BOND_SHEAR_PA` (now deleted). The 15 MPa was unsourced before Task 6a: the materials note lists
  it under "what the tool models today".
- The insert value comes from the wing root capacity addendum of `docs/superpowers/specs/2026-12-16-gust-flutter-design.md`, and
  the ruling of 2026-12-17 below.

## Primary source (used)

| Field | Value |
|---|---|
| Product | 3M Scotch-Weld Epoxy Adhesive DP460 Off-White: a two-part epoxy (amine accelerator) that cures at room temperature |
| Document | 3M "Technical Data Sheet, 3M Scotch-Weld Epoxy Adhesive DP460 Off White", English-US, "Last Revision Date: June, 2024", "Supersedes: May, 2022", 5 pages |
| URL | https://assets.rs-online.com/v1725877262/Datasheets/45319d1a6203ffcf3b04af36acd3395d.pdf (3M's data sheet as hosted by RS Components; file MD5 45319d1a6203ffcf3b04af36acd3395d) |
| Date read | 2026-12-17 (the PDF was downloaded, and its text was extracted with macOS PDFKit and read) |
| Test standard | "Test Method: ASTM D1002, ISO 4587" |
| Value used | Aluminum, MEK/Abrade/MEK: **3,500 lb/in² = 24.1 MPa** |
| Substrate | Aluminium, 25 mm (1 in) wide, 12.7 mm (1/2 in) overlap, 25 × 102 mm substrates, metal 1.3–1.6 mm thick, jaw separation 2.5 mm/min |
| Surface preparation | MEK wipe, abrade, MEK wipe (the TDS's surface preparation "C") |
| Cure | "Dwell Time: 7 d" at "Temperature: 22 °C (72 °F)", tested at 22 °C |

Quoted (TDS page 2, "Typical Performance Characteristics"): "Overlap Shear Strength / Temperature: 22 °C (72 °F) /
Dwell Time: 7 d / Test Method: ASTM D1002, ISO 4587 / Substrate Surface Prep Value / Aluminum MEK/Abrade/MEK 3,500
lb/in²". The same page says: "The following technical information and data should be considered representative or
typical only and should not be used for specification purposes."

The May 2022 revision says the same (3,500 lb/in², ASTM D1002). It was read from
https://cdn.shopify.com/s/files/1/0075/5580/9346/files/datasheet_2565785105.pdf on 2026-12-17.

## Corroborating source (older revision, also lists DP460 NS)

3M "Scotch-Weld Epoxy Adhesives DP460 Off-White • DP460 NS, Technical Data March, 2004", hosted by DragonPlate, a carbon
tube and plate maker: https://DragonPlate.com/Images/uploaded/PDFs/3m%20DP460NS_Data_Sheet.pdf (read 2026-12-17). The
sheet tests to ASTM D 1002-72, on a 0.005–0.008 in bondline. Its cure section says "all bonds, were cured 7 days at 73°F
(23°C) at 50% RH". Results at 73 °F:

| Substrate / prep | DP460 Off-White | DP460 NS |
|---|---|---|
| Aluminium, etched | 4500 psi (31.0 MPa) | 4500 psi (31.0 MPa) |
| Aluminium, MEK/abrade/MEK | 3500 psi (24.1 MPa) | 2670 psi (18.4 MPa) |
| FRP, IPA/abrade/IPA | 1000 psi (6.9 MPa), substrate failure | 1379 psi (9.5 MPa), substrate failure |

## Ruling (the spec's rule)

The lowest sourced metal-substrate value for a room-temperature cure is 18.4 MPa (DP460 NS, MEK/abrade/MEK, 2004
sheet). The value used, from the current revision, is 24.1 MPa. Both are at least 15 MPa, so **15 MPa stays**, as a
conservative round-down. `EPOXY_LAP_SHEAR_SOURCED = True`. **Superseded 2026-12-17 (user decision, Task 6c2):**
the overwrap bonds carbon to carbon, so it uses the composite row below; the 15 MPa is gone, and the overwrap lap and
the goldens that depend on it moved.

## Insert bond allowable (coordinator ruling, 2026-12-17, Task 6a fix round 1)

The spar insert is bonded carbon to carbon, so its allowable comes from the composite row of the same June 2024
sheet, not from the aluminium row or the 15 MPa round-down. The row reads "Fiber-Reinforced Plastic, IPA
Wipe/Abrade/IPA Wipe: 1000 lb/in² (SF)", where SF means substrate failure. It is the June 2024 sheet's only FRP row.
It is also lower than the only other composite value found, which is DP460 NS at 1379 lb/in² on FRP, from the
March 2004 sheet.

- `DEFAULT_EPOXY_LAP_SHEAR_PA` (formerly `spar_inserts.INSERT_BOND_SHEAR_PA`) = 1000 × 6,894.757 Pa/psi = **6.89 MPa**. It is substrate-limited: the
  laminate failed, not the epoxy.
- It is a typical value at 22 °C, not a specification minimum. No temperature knock-down is applied, because none is
  sourced.
- With this value, the g1 hand case (45.7 N·m, one 12×10 insert in a 14×12, FS 1.5) needs a 33.2 mm bond. That is
  still below the 3 × OD minimum of 42 mm.
- With two inserts (12×10 and 10×8 in a 14×12), the outer bond carries both inserts' share, 0.4848 (corrected
  2026-12-17: the inner insert loads through the outer bond). At the same load it needs 42.6 mm, slightly more than
  the 42 mm minimum.

**The overwrap also bonds carbon (decided 2026-12-17, user, Task 6c2).** The centreline overwrap's lap joins carbon
cloth to carbon tube, so the same composite row applies to it. `DEFAULT_EPOXY_LAP_SHEAR_PA` is now 1000 psi (6.89 MPa),
replacing the 15 MPa round-down of the aluminium row. A user's `epoxy_lap_shear_pa` setting still overrides the
overwrap; the insert and sleeve bonds ignore it (as in Task 6a).

## Knock-downs

The task brief named no knock-down factors. These points were recorded for the reviewer. The first review
(2026-12-17) acted on the composite-substrate point: the insert bond now uses the FRP row (see above). The
overwrap's 15 MPa then moved to it as well (user decision, Task 6c2). No temperature knock-down is applied, because none is sourced.

- **Typical, not minimum.** 3M gives typical values, "not for specification purposes". No A- or B-basis allowable
  was found.
- **Composite substrate.** The only composite row, "Fiber-Reinforced Plastic", failed in the substrate at 6.9 MPa
  (Off-White) and 9.5 MPa (NS). So the adhesive is stronger than that figure, and the plastic laminate failed first.
  The sheet does not say what FRP was tested. It was 3.2 mm thick. (My unsourced guess is a glass laminate, but the
  sheet does not say.) No
  carbon-tube lap-shear value was found. For a bonded carbon insert, the limit may be the tube's interlaminar or
  surface-ply shear, not the epoxy. This is unverified.
- **Temperature.** On etched aluminium (2004 sheet), DP460 Off-White falls from 4500 psi at 23 °C to 700–2500 psi at
  82 °C, depending on soak time (4.8–17.2 MPa). All of the tool's checks are at room temperature.
- **Uniform-shear model.** `spar_inserts.insert_bond_length_m` assumes the shear is uniform along the bond. Real lap
  joints peak at their ends (Volkersen). The spec covers this with the 3 × OD minimum development length, and it is
  flagged as an estimate in the module docstring.

## Not used

- West System, Loctite/Hysol and Araldite data sheets were not read in this pass. DP460 alone is enough for the rule.
