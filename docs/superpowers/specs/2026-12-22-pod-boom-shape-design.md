# A slimmer pod and a longer boom: short design

Status: approved by the user on 2026-12-22, with approach C (the flat-sided pod with rounded corners).

**Amended on 2026-12-23 by the user: the wing's tubes pass through the pod's sides** (option B of the comparison in "The
wing joint" below). This replaces "wing on top". Everything else stands. The drawing below still shows the wing on top; Task
17 of the plan replaces it.

![Today's shape and the proposed one, to the same scale](../../images/pod-boom-proposal.png)

## Why

The user: "that pod should not be so fat", and the boom is too short to match any real design. They are right, and the
cause is three rules, not engineering:

- the pod's length comes from the aircraft's weight (0.55 x MTOW^(1/3)), not from what is inside;
- its width is a seventh of its length, then the laser-cut kit widens it, because the wing's structure passes through
  the round pod and the battery has to fit underneath;
- the tail's distance is 0.6 of the pod's length, so a longer boom is only possible with a longer pod.

## What a trial showed

In-memory changes to the sizing model only: no kit, no CAD, no flight. Rough, but the direction is clear.

| Pod and tail arm | Main G1 | V-tail G1 |
|---|---|---|
| As built today (162 x 809 and 181 x 870 mm; tail arm about 3 wing chords) | 3.51 kg | 4.46 kg |
| Same pod, tail arm about 4.7 chords | 3.49 kg | 4.45 kg |
| 140 x 650 mm pod, tail arm about 5 chords | 3.28 kg (-7 %) | 3.88 kg (-13 %) |
| 120 x 650 mm pod, tail arm about 5 chords | 3.15 kg (-10 %) | 3.69 kg (-17 %) |

- **The width is what costs.** Weight and drag follow it closely.
- **A longer boom is worth it for the smaller tail and lower drag, but it saves almost no weight.** Past about 5 chords
  the aircraft gets heavier again.
- **How narrow it can go** (today's kit rules, today's battery): moving the wing on top gives about 141 mm for the main
  G1 and 149 mm for the V-tail G1. The rest of the excess is the round shape around a flat battery. *(Replaced: the pod is
  narrower than that with the tubes inside it, once the battery sits ahead of or behind them. See "The pods".)*

## Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Only lengthen the boom | Small and quick; looks better; the fat pod and its weight stay |
| B | Size the pod from its contents, ~~wing on top~~ wing tubes through the pod's sides, boom set by the wing's chord; pod stays round | Most of the look; about 7-13 % lighter in the trial |
| **C** | **B, plus a flat-sided pod with rounded corners** | **About 10-17 % lighter in the trial; the most work, since every part of the app assumes a round pod** |

These letters are the three approaches of 2026-12-22. "Option B" below is one of two wing joints, a different choice.

**Recommended: C.** Flat plywood sides are also the natural shape for a laser-cut kit. Doing B first and C later would
mean re-checking every reference design twice.

## The design

1. **Pod from its contents.** Width, height and length are the smallest that hold the battery, avionics and an internal
   payload with today's clearances and wood margins. The pack may be arranged longer and narrower when that is lighter.
2. **Section.** A rectangle with rounded corners, tapering at the nose and tail. A camera taller than the pod hangs below
   it, as on real aircraft.
3. **Wing tubes through the pod's sides** (user, 2026-12-23). Each wing half slides on its spar tube and a rear pin. The
   tube's sleeve and the pin sit in two plywood side plates inside the pod, about a quarter of its height below the top. The
   plates are tabbed into the formers and glued in for good, so no bolt carries lift. One nylon bolt keeps each half on. The
   battery sits ahead of or behind the tubes, never under them; the avionics may go under. Hatches in the pod's flat top
   reach the battery and the wing bolts.
   - *Replaced: "The wing's centre joint sits in a saddle bolted to the pod's top, removable for transport."* It was chosen to
     get the wing out of the battery's way. Three reviews each found new weak links in it, and no comparable aircraft uses one.
4. **Boom.** Tail arm = 4.5 wing chords by default, starting where the pod ends. The existing gust, strength and flutter
   checks pick the tube; if none passes, the arm shortens and the report says so. A design that does not balance gets a
   longer pod first, not a shorter arm (see "What could go wrong").
5. **Applies to** the pod-and-boom tractor and the V-tail pusher, with or without VTOL booms, in both wing materials. The
   twin-motor, flying-wing and twin-boom layouts then start from this pod.

## The wing joint: why it changed

Compared on 2026-12-23 for the main G1 and the hand-launched G1
(`.superpowers/sdd/2026-12-22-pod-boom-shape/wing-joint-comparison.md`; weights are estimates):

| | A: bolted saddle on top | **B: tubes through the sides (chosen)** |
|---|---|---|
| Joint's weight, main / hand-launched | 121 / 326 g | **11 / 61 g**, hatches not included |
| In all, with drag | - | **about 145 / 300 g lighter** |
| Load-carrying links no comparable aircraft uses | about 9 | **1** |
| Known example | none found | MakeFlyEasy, up to 13.5 kg, with two tubes rather than a tube and a pin |
| What A did better | the wing breaks away in a crash; the battery can go anywhere; the pod's shell stays whole | |

## The pods

Group 1 pods under option B, before the aircraft is resized. Width, height and joint were found by running today's wing-box
code on flat pods. The two designs marked (E) were not in the comparison and are estimated by the same method, as are all the
lengths past the contents' own.

| Design | Today, round, mm | New, W x H x L, mm | What sets the width | Length to balance (E) | Pod shell, and battery its drag needs |
|---|---|---|---|---|---|
| Main G1 | 162 x 809 | **111 x 103 x 687** | battery 111.3; wing wrap 111.2 | 687 | about 210 g less |
| G1 V-tail (E) | 165 x 856 | **116 x 107 x 707** | battery 116.1; wrap 110.3 | 740 to 780 | about 215 g less |
| G1 hand-launched | 197 x 902 | **123 x 115 x 687** | wing wrap 122.8; battery 121.9 | 750 to 780 | about 300 g less |
| G1 EPP hand-launched (E) | 178 x 858 | **110 x 102 x 643** | battery 110.1; wrap 109.7 | 643, with an arm of 2 to 2.5 chords | about 290 g less |

- They are 2.5 mm lower than in the comparison (106 and 117 mm), because the saddle's deck and nuts no longer need room.
- The widths are to 0.1 mm for a reason: at 111.0 mm the main G1's wrap no longer fits. A heavier wing means a wider pod.
- The balance is a hand calculation, good to a few centimetres of pod. The real search runs in the plan's Task 13.

## What could go wrong

- **Balance.** A shorter pod leaves less room to slide the battery, and the tubes now stand in its way. The balance check may
  ask for a longer pod; if so it gets one, up to a quarter longer, with the reason in the report. Two or three of the four
  G1s are expected to need it. The tail arm is not shortened for balance.
- **The side plates' tabs** pass the wing's whole load to the formers and were never checked, in today's round kits either.
  With today's 3 mm tabs all four G1s are over the limit, round or flat. Thicker tabs and doubled formers cure the flat pods.
- **The battery needs a way out.** The kit has never drawn a hatch. A top opening weakens the pod's shell there, and no check
  covers that; the build sheet says so and asks for a load test.
- **A hard landing** no longer lets the wing break away. The nylon wing bolts may snap; otherwise a side plate, a former or the
  tube cracks inside the pod, where it is harder to see and to repair.
- *Replaced: "The saddle carries every wing load, so it needs its own strength checks."*
- **Hand-launched foam aircraft** land on the belly; the pad and nose block must be redone for flat sides.
- **Group 3** (no kit) gets the new shape too, and stays experimental.

## Done when

- The reference designs look like the lower drawing, but with the wing in the pod's sides, and every part still fits with no
  collisions.
- All reference results are re-baselined once, each change with its reason, on the host and in Docker with the simulated
  flight.
- The report shows whether the G1s that now end "not converged" converge. That is a hope, not a promise.

## Not in this design

New layouts, moulded foam, and changing gust or flutter limits. A second wing tube in place of the pin, as the makers use, is
not in it either: the pin's checks pass.
