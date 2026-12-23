# Real proportions of small pod-and-boom aircraft, against ISR-Forge's new shape rules

Date of all web access: 2026-12-23. Research only; no repository file was changed.

## Short answer

- **4.5 mean chords is on the long side, but real.** The five efficiency-first pod-and-booms measured here (Drela's four gliders, AtlantikSolar) sit at 3.8-4.7. The three foam drones (T2 Cruza, Fighter, Falcon V2) sit at 2.5-2.7. No single-boom aircraft measured here exceeds 4.71.
- **It suits a wing of aspect ratio (AR) about 12, not a low-AR one.** As a share of span, 4.5 chords at AR 12 is 0.375 (real: 0.21-0.52). At AR 9.07 (our hand-launched G1) it is 0.50, which only the T2 Cruza matches.
- Pod slenderness, boom share and tail volumes are inside the real range.

## Definitions

- c = wing area / span (mean chord). Arm = wing MAC quarter-chord to horizontal (or V-) tail MAC quarter-chord.
- Vh = Sh x arm / (S x c); Vv = Sv x fin arm / (S x b). A V-tail's area is split cos^2 / sin^2 of its dihedral.
- Pod L/D = pod length / diameter of a circle with the largest section's area.
- **Boom share = (aircraft tail end - pod end) / total length.** This is how our own 37 % (400 of 1,080 mm) and 16 % (150 of about 950 mm) read in `pod-boom-proposal.png`; it includes boom lying under the tail.

## A. Single-boom pod-and-boom aircraft (direct tests)

| Aircraft | Mass kg | Span m | AR | Taper | Arm / c | Arm / span | Vh | Vv | Pod L/D | Boom share | Boom / pod width | Source, error |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Ours (the old 650 x 115 mm proposal)** | 3-4 | 1.75 | 12 | 0.5 | **4.5** | 0.375 | 0.50 start | 0.04 start | 5.7 | 37 % | about 0.2 (read off our drawing) | spec, plan, knobs.py |
| **Ours (this design, g1: 111 x 106 x 687 mm)** | 3-4 | 1.75 | 12 | 0.5 | **4.5** | 0.375 | 0.50 start | 0.04 start | 5.6 (687 / 121.6 mm) | not drawn yet | not chosen yet | the pod sized from its contents (Task 5), before resizing |
| Allegro-Lite | 0.51 | 2.00 | 11.6 | 0.50 | **3.84** | 0.33 | 0.35 | 0.023 | 7.3 | 66 % | 0.32 | designer's AVL file, +/-1 %; pod from the Airshow model, +/-5 % |
| Bubble Dancer | n/a | 2.96 | 13.5 | 0.32 | **4.29** | 0.32 | 0.43 | 0.027 | 10.9 | 62 % | 0.36 | AVL and body file, +/-1 %; pod +/-3 % |
| SuperGee | n/a | 1.50 | 10.3 | 0.31 | **4.71** | 0.46 | 0.45 | 0.042 | n/a | n/a | n/a | AVL file, +/-1 % |
| Supra | n/a | 3.40 | 17.1 | 0.24 | **4.62** | 0.27 | 0.37 | 0.022 | 13.5 | 56 % | 0.39 | AVL and body file, +/-1 %; pod +/-3 % |
| AtlantikSolar | 6.93 | 5.69 | 18.7 | 1.0 | **4.0** | 0.21 | 0.52 | 0.012 (+/-15 %) | about 9.7 | 57 % | about 0.33 | dimensioned drawing; arm +/-2 %; pod and boom read off, +/-10 % |
| HeeWing T2 Cruza (twin motor) | 1.5-2.5 | 1.20 | 5.1 | 0.57 | **2.7** | 0.52 | 0.71 | 0.05 (+/-20 %) | about 3.8-4.2 | 48 % | 0.15 | maker's top views scaled by its 1,200 mm span and 1,090 mm length; +/-7 % |

Notes
- "n/a" = not available from the source read. Allegro mass is the plan's 515 g.
- Taper is tip chord / root chord; the Drela tips are rounded, so their taper is really a many-panel wing's last chord.
- Drela's plan prints Vh = 0.39 and Vv = 0.024. The AVL file gives 0.35 and 0.023. The printed Vh would need an arm near 30 in; the plan's own drawing scales to about 26 in, the same as the AVL file. I use 0.35.
- T2: retailers give a 420 mm boom tube. That is 39 % of 1,090 mm as a tube length, but part of the tube is inside the pod and tail fitting. Only about 300 mm (28 %) is in the open ahead of the tailplane.
- T2 working: pod 567 x 135 mm, boom about 20 mm, wing area about 0.281 m2, tail about 0.0745 m2. None of these is a published figure.
- **These aircraft are not our mission.** Five of six are gliders or solar aircraft with tiny payloads and thin pods. Only the T2 carries a battery and camera in a boxy pod.

## B. Pods with pusher propellers or twin booms (indirect)

| Aircraft | Span m | AR | Taper | Arm / c | Arm / span | Vh | Vv | Pod L/D | Trust |
|---|---|---|---|---|---|---|---|---|---|
| Standard VTOL UAV, 15 kg, twin boom | 2.80 | 8.4 | 0.66 | 3.16 | 0.38 | 0.51 | 0.044 | 4.8 | Good: sensible, connected; "exact size" is the uploader's word |
| Aerosonde, twin boom, inverted V | 2.92 | 12.7 | 0.65 before the rounded tip | 4.13 | 0.33 | 0.63 | 0.035 | 4.8 | Fair: believable, but not checked against a maker's drawing |
| SkyHunterish, inverted V | 14.8 model units | 5.7 | 0.35 | 2.5 | 0.44 | 0.24 | 0.041 | 5.0 | Low: no booms, tail floats behind the pod |
| Twin boom concept (HCMUT) | 1.60 | 8.7 | 0.35 | 4.31 | 0.49 | 1.67 | 0.093 | 9.7 | Low: tail volumes 2-3 times anything else |
| PUNISHER, competition | 1.52 | 7.3 | 0.74 | 2.86 | 0.39 | 0.47 | 0.043 | 10.2 | Fair: student design |
| eVTOL, 60 kg | 5.21 | 15.9 | multi-panel | 4.55 | 0.29 | 1.27 | 0.037 | 6.8 | Fair; far above our size |

## C. No separate boom (context for the arm only)

| Aircraft | Span m | AR | Arm / c | Arm / span | Vh | Vv | Note |
|---|---|---|---|---|---|---|---|
| MakeFlyEasy Fighter (7-11.5 kg) | 2.43 | 8.1 | 2.7 | 0.33 | 0.51 | n/a | span, area, 1,450 mm fuselage published; the rest read off an isometric drawing, +/-12 % |
| TD-FalconV2, V-tail | 2.10 | 9.4 | 2.5 | 0.27 | 0.42 | 0.015 | uploader says "approximate"; its cited source PDF is gone |
| Micro Talon, V-tail | 0.90 | 6.8 | 1.7 | 0.25 | 0.18 | 0.030 | duplicate fuselages, wings and tails nested in the file |
| Albatross parkflyer | 0.97 | 12.4 | 2.45 | 0.20 | 0.19 | 0.006 | prototype; very small tail |

Also opened: Skywalker X8 VTOL (flying wing, no tail to measure), UAV-RECON (no tail, no units), F04 (no units, concept).

## Pod size against the wing

| Aircraft | Pod length / span | Pod length / c | Pod width / span | Pod width / c |
|---|---|---|---|---|
| **Ours (the old 650 x 115 mm proposal; c 146 mm, span about 1.75 m)** | 0.37 | 4.5 | 0.066 | 0.79 |
| **Ours (this design, g1: 111 wide x 106 high x 687 mm long; same wing)** | 0.39 | 4.7 | 0.063 | 0.76 |
| T2 Cruza | 0.47 | 2.4 | 0.11 | 0.58 |
| Standard VTOL | 0.40 | 3.4 | 0.079 | 0.66 |
| Aerosonde | 0.35 | 4.5 | 0.069 | 0.87 |
| SkyHunterish | 0.51 | 2.9 | 0.10 | 0.58 |
| Allegro-Lite | 0.17 | 2.1 | 0.022 | 0.27 |
| Bubble Dancer | 0.21 | 2.8 | 0.019 | 0.26 |
| AtlantikSolar | 0.15 | 2.8 | 0.014 | 0.27 |

Our pod is sized like the payload-carrying drones, not the gliders. It is long in chords because our chord is short.

## What it says about each rule

| Rule | Verdict | Why |
|---|---|---|
| Arm 4.5 chords | **Supported for AR about 12, at the long end** | gliders and solar 3.8-4.7; foam drones 2.5-2.7; Aerosonde 4.1 |
| Arm 4.5 chords on AR 9 hand-launched designs | **Weak support** | 0.50 of span; only the T2 is there. Hand-thrown AtlantikSolar is 4.0 chords but 0.21 of span; hand-thrown Fighter 2.7 chords |
| Pod L/D 5.7 | **Supported** | payload pods 3.8-5.0, gliders 7.3-13.5; ours lies between |
| Boom share 37 % | **Supported in direction, still on the short side** | every single-boom aircraft here is 48-66 %; the old 16 % is contradicted |
| Boom / pod width about 0.2 | **Supported** | 0.15 (T2) to 0.39; thin-pod gliders are naturally higher |
| Vh 0.50 | **Supported** | 0.35-0.71; MIT notes give 0.30-0.60 |
| Vv 0.04 | **Supported, upper half** | 0.012-0.05; MIT notes give 0.02-0.05 |
| AR 12 | **Supported for endurance designs** | 10-19 there; working drones here 5-9 (Aerosonde 12.7) |
| Taper 0.5 | **Supported** | Allegro 0.50, T2 0.57, Standard VTOL 0.66; range 0.24-1.0 |
| Wing on top of the pod | **No measured evidence** | seat height was not measured |

**Suggestion, a judgement and not a sourced rule:** keep 4.5 for AR about 12, and test 3.5-4.0 beside it, since the trial says a longer boom saves almost no weight. For lower AR, consider also capping the arm at about 0.4 of span.

**The cap of 0.4 of span was not adopted** (ruling, 2026-12-23): two of the real aircraft above exceed it, the T2 Cruza at 0.52 and SuperGee at 0.46. The default stays 4.5 chords; the finished designs are compared at 3.5, 4.0, 4.5 and 5.0 chords.

## OpenVSP test cases

All were opened in OpenVSP 3.56 (isr-forge:latest, no network); wetted-area runs returned results for the seven tried.

1. **Allegro-Lite: best.** CC0, and an independent answer exists: arm/c 3.83 in the model against 3.84 in Drela's AVL file; area within 3 % (the model's is measured along the dihedral).
2. **Standard VTOL UAV.** Closest to a real 15 kg ISR layout. CC BY-SA; it embeds 3 scripts (box, discs), which I blanked before opening.
3. **Aerosonde.** CC0, clean, inverted V on twin booms. Page says metres; the numbers are millimetres.
4. **TD-FalconV2.** CC0, only 3 parts, good for V-tail area handling.

Avoid as references: SkyHunterish (floating tail; labelled mm, 14.8 units span), Micro Talon (duplicate nested parts), HCMUT twin boom (outlying tail volumes), Skywalker X8 (span 17.8 "mm").

## Download and licence terms

- Models download with the page's own "Download .vsp3" button, signed out, in a clean browser profile. No account, API key or direct storage access was used. 13 models, one at a time.
- Each page states a licence. CC0: Falcon, SkyHunterish, Aerosonde, Allegro, HCMUT twin boom, Micro Talon. CC BY-SA: Standard VTOL, eVTOL, PUNISHER, Albatross, F04. CC BY: Skywalker X8. CC BY-NC: UAV-RECON.
- The site's terms (effective 06/23/24) permit users "to post and download OpenVSP models", hold uploaders responsible for copyright, and apply California law.
- A CC0 label is the uploader's claim. It does not prove they held rights in someone else's product shape.
- No licence was noticed for the plans on charlesriverrc.org or the manuals; I did not search for one. The AVL download page links a GPL text; whether it covers the example files was not checked.

## How far to trust this

- Measured from a model: exact for the model, but only as true as the uploader made it.
- Scaled from pictures: T2 +/-7 %, Fighter +/-12 %, assuming undistorted views. These error figures are my estimates.
- The sample is small and picked by availability. It is not a survey.

## Not obtained

- T2 Cruza wing area, chord and tail areas from the maker; its 420 mm boom comes from a retailer listing seen in search results (that page refused a direct read).
- Fighter fin geometry and any dimensioned drawing.
- AeroVironment Raven and Puma: no dimensioned source (datasheet link dead; patent US7699261 has no dimensions).
- HobbyUAV Techpod, a true pod-and-boom: only span 102 in, area 605 sq in, fuselage 45 in, from a search summary (page refused). That implies AR about 17; no tail data.
- Falcon V2 source PDF (link now redirects to another site's home page).

## Sources (all 2026-12-23)

- Airshow pages: https://airshow.openvsp.org/vsp/ followed by I6Kuqh0rV22ZNo5msFiP, l9WkOwdcbEmA1yCJZu0k, r86oNBixF65ksb6qdH3H, Vy78L3YnsxY1OId7Y39x, pTfPTFAvnH23n0WE2ndc, u3NHfVmZN9JEJcACZJGr, jSEzIXYqPgoRdztUW2Cz, R7BkIi4zljSvPn9hIxTG, alenz1glyXHbvxSOvGzd, N0Yp5sAL20HKYox5A0Zv, Ta0B6kcioPNd95fx8atT, vKdLaAsLG4f6l4hGSvuE, iZWwIzztNY2C6FEOvoJj
- Drela AVL examples: https://web.mit.edu/drela/Public/web/avl/runs/ (allegro.avl, bd.avl, supergee.avl, supra.avl, fuseBD.dat, fuseSupra.dat)
- Allegro-Lite plan: https://charlesriverrc.org/articles/on-line-plans/mark-drela-designs/allegro-lite-2m/files/Allegro_Lite.pdf
- MIT design rules, 16 Apr 2009: https://web.mit.edu/16.unified/www/SPRING/systems/Lab_Notes/desrules.pdf
- AtlantikSolar, Fig. 6 and Table 2: https://www.doc.ic.ac.uk/~sleutene/publications/JFR_81hFlight_paper_final-1.pdf
- Fighter manual V1.0: https://cdn.shopify.com/s/files/1/0504/9014/6970/files/User_manual_for_Fighter_V1.0.pdf and https://ardupilot.org/plane/docs/common-makeflyeasy-fighter-vtol.html
- T2 Cruza page, manual and top views: https://www.rotorama.com/product/heewing-t2-cruza-pnp

The scripts, page texts and downloaded models behind these figures are not kept in the repository.
