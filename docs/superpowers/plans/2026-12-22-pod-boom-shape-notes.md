# Notes to the pod and boom shape plan: what the switch changed

Started with Task 13a (2026-12-25). Sizing now designs some aircraft with the flat-sided pod.

## Who gets a flat pod

One rule, `sizing/pod_pass.round_pod_reason`, by how the aircraft lands and what it weighs, never by its name.

| Aircraft | Pod | Why |
|---|---|---|
| Rolls on wheels off a runway, Group 1 | flat | what Tasks 1 to 12 were built and checked for |
| Lands on its belly (hand launch) | round, results unchanged | the user, 2026-12-24: until the foam pod exists |
| Lift booms (all Group 2 and 3 references) | round, results unchanged | see "Group 2 and 3" |
| On wheels, past Group 1 | round, results unchanged | see "Group 2 and 3" |

A wheeled Group 1 aircraft that closes only with a round pod keeps it, and its record says why.

## How the loop works

- The pod, the battery's arrangement, the bay's lanes, the wing's joint and the tail boom's tube are held through one mass
  iteration. They are worked out anew from its result until the pod repeats.
- Each cell's pack is weighed together with the pod it needs, so a few long cells no longer make a long pod for free.
- The kit gives back the wing's joint, the boom's tube and any height that its wing box had to add. The first pass has none
  of these; where the wing's joint needs more width than the contents, the first pass is sized once more at that width.
- A kit that can be cut but is not ready to fly is booked with its masses, and its reason goes to the user as a warning.
- Two passes count as the same when pack and tube are the same and every side of the pod and the joint is within 0.5 mm.
