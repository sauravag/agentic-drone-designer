# Carbon tube shear modulus G: sourced findings (checked 2026-12-16)

## Verified numbers
| # | Value | Applies to | Source | Confidence |
|---|---|---|---|---|
| 1 | GXY = 800,000 (psi inferred; page has Imperial/Metric toggle, units unlabeled) = 5.5 GPa; EX = 1.94E7 psi = 134 GPa | Rock West pultruded UD tube, all fibres 0 deg. Vendor Classical Lamination Theory estimate, "reference only, not guaranteed", no test data | https://www.rockwestcomposites.com/t-rnd-078-l72.html (fetched 2026-12-16, undated) | Medium. Vendor CLT, not measured, fibre/resin inputs not stated |
| 2 | GXY = 2,812,000 (psi inferred) = 19.4 GPa; EX = 2.209E7 psi = 152 GPa; EY = 6.929E6 psi = 47.8 GPa | Rock West product 46626, 2.75 in tube, "Rev NC", 35-ply mixed layup (about 60% 0 deg, plus 45/-45 pairs, 4 plies 90 deg, 0/90 outer ply). Not pure +-45 | https://www.rockwestcomposites.com/46626.html (CLT, "reference only") | Medium-low. Layup is mixed, so it is a bound for a mostly-0 deg wrapped tube, not a +-45 tube |
| 3 | G12 = 5 GPa (E1 = E2 = 70 GPa listed in the same table, so a generic or woven-style entry); in-plane shear strength 90 MPa | "Standard carbon fiber" lamina in a PMC article table | https://pmc.ncbi.nlm.nih.gov/articles/PMC5976490/table/T2 (via search snippet only; page blocked, material not identified) | Low. Not traceable to a named material |

The user's 5 GPa matches #1 and #3. For pultruded UD it is reasonable, but it is still not a measured value.

## Qualitative support (no numbers)
- Rock West, same page as #1: UD pultruded tubes "are not good for torque transfer OR crush resistance". The page lists +-45 plies for torsion and 90 deg plies for crush.
- Easy Composites, https://www.easycomposites.co.uk/learning/carbon-fibre-tubes-explained: in a 5 N·m torsion test both pultruded and roll-wrapped tubes "performed poorly", with roll-wrapped "slightly out performing" pultruded. Hoop fibres "improve the torsional resistance slightly". No rotation values and no G given. Roll-wrapped there is a mostly-0 deg tube with hoop layers, not a +-45 tube.
- DragonPlate, https://dragonplate.com/Braided-Carbon-Fiber-Tube: braided tubes claimed superior in torsion to pultruded. This is marketing, with no G.

## Not found
- No G or torsional stiffness (GJ) datasheet from DragonPlate, CST, Goodwinds, Clearwater or Easy Composites.
- No G12 for T300/epoxy or T700/epoxy. Hexcel 8552 (hexcel.com/wp-content/uploads/2026/01/HexPly_8552_us_DataSheet.pdf), Toray T700S (toraycma.com/wp-content/uploads/T700S-Data-Sheet.pdf) and the NCAMP AS4/8552 report CAM-RP-2010-002 Rev A (wichita.edu .../hexcel-8552/AS4-Unitape-2.pdf) are PDFs that could not be text-extracted here. The numbers must be read by hand. The Toray sheet does list in-plane shear strength 136 MPa and a 0 deg modulus of 134 GPa at 60% Vf (via search summary, so not independently read).
- No CMH-17 tabulated G12 value was read.
- No measured +-45 carbon tube G.
- A web-search aside claimed [+-45]s carbon/epoxy Gxy is "4-6 GPa". It was unsourced and is physically wrong (it is typically well above UD G12), so I disregard it.

## Recommendation
- **Pultruded UD tube default: G = 5.5 GPa (source #1)**, rounded to 5 GPa. Treat it as an estimate of the matrix-dominated G12 of UD carbon/epoxy at a high fibre fraction. For conservative flutter or torsion, 4 to 5 GPa is defensible. Cite Rock West CLT and mark it "estimate, not tested".
- **Roll-wrapped tube: no sourced default.** The only data point is #2 (19.4 GPa), and that is for a mixed layup with about 15% of plies at +-45. Torsional G depends on the actual fraction of +-45 or woven plies, which vendors do not publish for RC-grade tubes. Easy Composites measured only a slight torsional advantage over pultruded. Suggest 6 to 8 GPa as a cautious engineering assumption. This is my own judgement, unsourced. Use 19 GPa only if the vendor confirms a +-45 torsion layup. Rock West's "Torsion" prepreg tubes (e.g. https://www.rockwestcomposites.com/46725.html) are the +-45-type product, and their page GXY should be read directly.
- Best next step: read the NCAMP/CMH-17 AS4/8552 G12 by hand, or use a CLT calculation with the real ply schedule, since G for wrapped tubes is layup-driven.
