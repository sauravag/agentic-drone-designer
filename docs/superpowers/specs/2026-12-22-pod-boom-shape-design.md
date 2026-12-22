# A slimmer pod and a longer boom: short design

Status: approved by the user on 2026-12-22, with approach C (the flat-sided pod with rounded corners).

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
  G1 and 149 mm for the V-tail G1. The rest of the excess is the round shape around a flat battery.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Only lengthen the boom | Small and quick; looks better; the fat pod and its weight stay |
| B | Size the pod from its contents, wing on top, boom set by the wing's chord; pod stays round | Most of the look; about 7-13 % lighter in the trial |
| **C** | **B, plus a flat-sided pod with rounded corners** | **About 10-17 % lighter in the trial; the most work, since every part of the app assumes a round pod** |

**Recommended: C.** Flat plywood sides are also the natural shape for a laser-cut kit. Doing B first and C later would
mean re-checking every reference design twice.

## The design

1. **Pod from its contents.** Width, height and length are the smallest that hold the battery, avionics and an internal
   payload with today's clearances and wood margins. The pack may be arranged longer and narrower when that is lighter.
2. **Section.** A rectangle with rounded corners, tapering at the nose and tail. A camera taller than the pod hangs below
   it, as on real aircraft.
3. **Wing on top.** The wing's centre joint sits in a saddle bolted to the pod's top, removable for transport.
4. **Boom.** Tail arm = 4.5 wing chords by default, starting where the pod ends. The existing gust, strength and flutter
   checks pick the tube; if none passes, the arm shortens and the report says so.
5. **Applies to** the pod-and-boom tractor and the V-tail pusher, with or without VTOL booms, in both wing materials. The
   twin-motor, flying-wing and twin-boom layouts then start from this pod.

## What could go wrong

- **Balance.** A shorter pod leaves less room to slide the battery. The balance check may ask for a longer pod; if so it
  gets one, with the reason in the report.
- **The saddle** carries every wing load, so it needs its own strength checks, sourced like the others.
- **Hand-launched foam aircraft** land on the belly; the pad and nose block must be redone for flat sides.
- **Group 3** (no kit) gets the new shape too, and stays experimental.

## Done when

- The reference designs look like the lower drawing, and every part still fits with no collisions.
- All reference results are re-baselined once, each change with its reason, on the host and in Docker with the simulated
  flight.
- The report shows whether the G1s that now end "not converged" converge. That is a hope, not a promise.

## Not in this design

New layouts, moulded foam, and changing gust or flutter limits.
