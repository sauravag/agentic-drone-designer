# Gust / flutter / crosswind sources for ISR-Forge (verified 2026-12-16)

## 1. STANAG 4703 / AEP-83 (fixed-wing light UAS, MTOW ≤150 kg, impact energy >66 J)
**Edition:** The only public text is **AEP-83 Ed. A v1, Ratification Draft 1** (promulgation letter dated 4 Sep 2014), hosted by UK MOD: https://assets.publishing.service.gov.uk/media/5a7ec5c940f0b62305b83155/20140916-STANAG-4703_AEP-83_A__1_.pdf. Ed. B v1 (24 Nov 2016) superseded it, and a retailer lists STANAG 4703 Ed 3 (2023) as current. Neither later edition is publicly available. (Conf.: high for the Ed A text, medium for edition status.)
Its numbering is **UL.x**, not UL.333/341. Values below are from Ed A, section 1:
- **UL2.1 (dive speed):** "the maximum operating speed [VCmax] should be no more than 0.9 the maximum design speed [VD]". There is no VD/VC ratio. VC is the "design cruise speed", VCmax the "maximum operational speed" and VD the "maximum design speed" (abbreviations list).
- **UL2.2/2.3 (factors of safety):** limit FoS ≥1.0. Control-system FoS ≥1.25 on computed hinge moments. Ultimate FoS ≥1.5 (Hazardous or worse) or ≥1.25 (other structure).
- **UL5.2 (manoeuvre):** symmetric limit load factor ≥3.8 and ≤−1.5. Lower values are allowed "if the UA has design features that make it impossible to intentionally exceed these values".
- **UL5.3 (gust):** symmetrical **vertical and lateral** gusts in level flight. Default values apply "in absence of an alternative compelling rationale":
  - At VC: ±15.2 m/s (50 fps) from sea level to 6096 m. May reduce linearly to 7.6 m/s at 15,240 m.
  - At **VCmax** (not VD): ±7.6 m/s (25 fps) from sea level to 6096 m. May reduce linearly to 3.8 m/s at 15,240 m.
  - "The same values should be used for lateral gust."
- **No gust load-factor formula, no Kg/μg and no tail-specific gust clause** in AEP-83. Loads are to be found "in a rational or conservative manner". It lists CS-VLA, CS-22, STANAG 4671 and ASTM F2245 as source documents. UL47.4 requires the flight-mechanics response to the UL5.3 gust (stall, FCS recovery) to be characterised.
- **UL.8 (aeroservoelasticity):** freedom from flutter, control reversal and divergence "in all configurations. A margin ≥1.22 VD should be applied". Footnote 2: flight flutter tests with excitation "could allow reduction of this margin up to 1.15". "Simplified analytical or computational conservative methods may be used". Flutter flight tests are "not mandatory", but flight-test surveys must not show excessive vibration or flutter. UL.7: dynamic response analysis is needed if monitoring shows it is relevant.

**CS-VLA fallback** (EASA Easy Access Rules CS-VLA Amdt 1, Nov 2018, ED Decision 2003/18/RM: https://www.easa.europa.eu/en/downloads/66874/en). Conf.: high.
- **333(c):** Ude ±15.24 m/s at VC and ±7.62 m/s at VD. Gust load factors vary linearly between VC and VD.
- **335:** VC ≥ 2.4√(Mg/S) m/s. VD ≥ 1.25 VC and VD ≥ 1.40 VCmin.
- **337:** n ≥ 3.8 and n ≤ −1.5.
- **341 (Pratt):** n = 1 + (½ρ₀ V a Kg Ude)/(Mg/S).
  - Kg = 0.88μg/(5.3+μg); μg = 2(M/S)/(ρ c̄ a). V is EAS (m/s).
  - a = CNA/rad when wing and tail gust are applied together. Wing CL slope may be used if tail gust is treated separately.
- **425 (horizontal tail):** ΔLht = Kg Ude V aht Sht (1−dε/dα)/16.3 [daN]. Added to the balancing tail load at VF, VC and VD. Also ±7.62 m/s at VF.
- **443 (vertical tail):** lateral gust at VC. Lvt = Kgt Ude V avt Svt/16.3 [daN].
  - Kgt = 0.88μgt/(5.3+μgt); μgt = (2M/(ρ C̄t a_vt S_vt))·(K/lt)².
- **629 (flutter):** rational analysis must show freedom from flutter up to **1.2 VD**. Alternatively, flight flutter tests up to VD (proper damping margin at VD), or FAA Report 45 simplified criteria (conventional configurations only: no T/boom/V-tail). Ground vibration test (GVT) is waived only if VD < 140 kt and both (c) and (d) are applied.

## 2. NACA TN 4197 (D.J. Martin, Feb 1958; supersedes RM L51J30)
Source: https://ntrs.nasa.gov/citations/19930085030 (scanned PDF, read directly). Conf.: high.
- **Basis:** Theodorsen–Garrick formula for "heavy, high-aspect-ratio wings with a low ratio of bending to torsional frequency". Applying it to low-AR, swept or tapered panels is "admittedly stretching the basic formula" (p. 5).
- **Eq. 18 (p. 14):** (Vf/a)² = G_E / [ (39.3 A³ / ((t/c)³(A+2))) · ((λ+1)/2) · (p/p₀) ]
- **Eq. 19 (p. 15):** X = 39.3A³/((t/c)³(A+2)), in **psi** (Fig. 4).
- **Symbols:**
  - Vf: flutter velocity. a: speed of sound.
  - G_E: effective shear modulus (psi) = 6(JG)measured/(c t³) (Eq. 12).
  - A: **panel** aspect ratio of one exposed panel, L/c₀.₅₀.
  - t/c: streamwise thickness ratio. λ: tip/root taper ratio.
  - p/p₀: pressure / sea-level standard pressure.
- **Embedded assumptions:** γ = 1.4 (air). ε = 0.25 (cg behind quarter-chord, as a fraction of chord), with a correction "may be required" if the cg is far from 50% chord. Aspect-ratio correction n = 2. 1/(f₁²f₂²) ≈ (λ+1)/2. Constant t/c and geometrically similar sections.
- **SI:** p/p₀ is dimensionless. Only X carries units: 39.3 psi ≈ 2.71×10⁵ Pa. This is my unit conversion, not stated in the TN.
- **Validity:** The TN calls it a "crude" criterion "to permit a rapid estimate... of the probability" of bending–torsion flutter. It is a chart, not a guarantee (Fig. 3: safe vs. failed missile and tunnel points with a shaded division band).
  - Data: subsonic, transonic and supersonic tunnels plus rocket and bomb-drop tests. "Safe" points reached M ≥ 1.3.
  - Ranges: Fig. 4 covers panel AR 0.5–3.0 and t/c 1–10%. Materials on the G_E axis: wood, Mg, Al, Ti, steel.
  - Caveats: fabricated wings have lower G_E than solid wings. The ordinate is read at the altitude of interest. The data had poor instrumentation. Stall flutter and pitch–bending flutter need different criteria.
- **Secondary:** Z. Howard, "How To Calculate Fin Flutter Speed", *Peak of Flight* #291 (Apogee Components, 19 Jul 2011): https://www.apogeerockets.com/education/downloads/Newsletter291.pdf. Conf.: medium (an industry newsletter, not peer-reviewed).
  - Formula: Vf = a·√( G / [1.337 AR³ P (λ+1) / (2(AR+2)(t/c)³)] ), with G and P (absolute pressure) in psi, a in ft/s, lengths in inches.
  - It states this "is slightly different" from the TN, with "a more accurate term for torsional modulus... plate theory". My arithmetic: 1.337 ≈ 39.3/(2×14.7).
  - It warns that orthotropic wood and hand-laid composites need an extra safety factor, suggests ≥20% margin below Vf, and notes that altitude matters.

## 3. Discrete gust and crosswind
- **CS-VLA 333(c)(2):** U = (Ude/2)(1 − cos(2πS/(25 c̄))), with S = penetration distance (m). That is a fixed gradient of 12.5 c̄. Conf.: high.
- **14 CFR 25.341(a)** (https://www.law.cornell.edu/cfr/text/14/25.341). Conf.: high for structure and Uref; medium for the formula rendering.
  - Shape: U = (Uds/2)[1 − cos(πs/H)] for 0 ≤ s ≤ 2H, with H tuned over 30–350 ft.
  - Gust velocity: Uds = Uref Fg (H/350)^(1/6).
  - Uref: 56 ft/s EAS at sea level, falling to 44 at 15,000 ft and 20.86 at 60,000 ft. At VD, 0.5× those values.
- **MIL-F-8785C** (5 Nov 1980) §3.7.1.3 (p. 48; everyspec scan):
  - v = (vm/2)(1 − cos(πx/dm)) for 0 ≤ x ≤ dm, and v = vm for x > dm.
  - §3.7.2.3: "several values of dm shall be used", each tuned to the airframe and FCS natural frequencies. Conf.: high.
- **Crosswind:**
  - MIL-F-8785C §3.3.7, Table XI (p. 33): take-off and landing in 90° crosswinds. Levels 1–2: Class I 20 kt; Classes II, III, IV 30 kt; water-based 20 kt. Level 3: one-half those values.
  - CS-VLA 233(a): no uncontrollable ground looping in 90° crosswinds up to 18.5 km/h (10 kt).
  - AEP-83 asks only for a declared "maximum allowable crosswind component" with no number. Conf.: high.

## Gaps
- AEP-83 Ed B (2016) and STANAG 4703 Ed 3 (2023) texts were not found publicly. UL clause numbers and values may differ there.
- AEP-83 Ed A has no Pratt formula, no tail-gust clause and no VD/VC ratio. Use CS-VLA as the fallback and state that choice.
- TN 4197 Fig. 3 boundary line: no closed-form equation is given, so the critical value can only be read from the chart (not extracted).
- No peer-reviewed secondary reproduction of TN 4197 was found, only the Apogee newsletter.
- No small-UAS-specific crosswind test criterion was found. ASTM F38 and STANAG 4671 were not checked.
- MIL-HDBK-1797 was not checked. The 14 CFR 25.341 equations were read from a text rendering whose fraction layout was inferred.
