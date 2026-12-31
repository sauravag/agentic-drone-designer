# Hand-launched flat pod and kit for Group 1: design

Date: 2026-12-31. Status: decisions taken by the owner; the task list is the plan of record.

## Why

Group 1 aircraft are hand-launched and belly-landed, with no landing gear. Today every hand-launched design gets a
round pod, and a round pod gets no laser-cut kit, so no reference design produces a kit. This work gives the first
hand-launched design a flat-sided plywood and balsa pod, and a kit that is READY (every check passes).

## Decisions (the owner's, 2026-12-31)

| Question | Decision |
|---|---|
| Propeller layout | A pusher at the tail: the layout `single_boom_vtail_pusher`, reference `g1_epp_hand`. |
| Which designs | Hand-launched boom-end pushers with a foam (EPP) wing only. Everything else hand-launched keeps its round pod and no kit, including the nose tractor `g1_hand`. |
| Belly | Soft skids glued into slots, one at the front and one at the rear (as the Flightory Moose does). Not field-replaceable. |
| Skid material | EPP foam, on the crush figures the code already holds. |
| Camera | The design's ball gimbal set into the nose tip, looking forward and down, its lowest point above the skid line. No opening in the landing face. The foam nose block becomes a collar round it; the pitot moves to the wing. |
| Landing gear | None. A blunt nose, a nose leg and a steering servo belong to wheels only. |

## Goals

- `g1_epp_hand`, as a user submits it, sizes onto a flat pointed-nose pod and closes with a READY kit.
- The boom, its mounts and the battery trays are checked in a belly landing, not only in flight.
- At the 5 degree landing attitude a skid touches first; the boom-end motor and folded propeller do not.

## Not goals

- A flat pod for the nose tractor, for built-up-wing pushers, for twin wing motors, or for the Group 2 VTOLs.
- Screwed or replaceable skids; TPU or plywood skids; a belly hatch; a catapult.
- Changes to Group 3.

## Anti-goals

- A kit reported READY with a check that was not computed. A check that cannot be computed is "not checked".
- An invented figure. Skid sizes and positions the public pages do not give are stand-ins, labelled with their basis.
- A rule change that moves any other reference design without saying so.

## Approaches considered

1. **Pusher first (chosen).** The propeller is behind the thrower's hand and away from the ground; the nose is free for
   the camera; it matches the designs studied (Talon family). Cost: the boom-end strike and the boom's mounts become
   the central structural problem.
2. Nose tractor with a folding propeller. Simplest pod, but none of the studied belly landers does it, so the nose's
   protection would be our own design.
3. Twin wing tractors (Moose). A layout the app does not build; a much larger task.

## What was measured before starting (master b8402644; details in the scoping note)

- Changing only the pod rule crashes: a flat pod is blunt-nosed today and a blunt nose demands a steering servo.
- With the rule and a pointed nose, the live design closes at 2.128 kg on an 86 x 82 x 636 mm pod, and is refused a
  kit: the boom-end motor strikes 5.8 mm before the belly pad at 5 degrees nose-up.
- The stored test kit (3.067 kg) fails: four boom-mount rows (worst 2.12), tail spars 27.6 mm short of passing through
  the boom, three tray floors in a belly landing (worst 4.64), and the boom is not checked in a belly landing at all
  (180 N, 34 N m worked out but only raised as a fault).
- Moving the cone mount BM-1 aft does not cure the boom. The first cure to try is the boom reaching deeper into the
  full section (BM-2 forward).

## Tasks, in build order

| # | Delivers | Proven by |
|---|---|---|
| 1 | The rule: a hand-launched EPP boom-end pusher gets a flat pod with a pointed nose; every other hand launch stays round. Blunt nose and steering servo keyed on wheels. | Tests first: `g1_epp_hand` sizes flat with no nose length, `g1_hand` and a built-up-wing pusher stay round; the closure ends in a refusal in words, not a crash. Other references unmoved. |
| 2 | Front and rear EPP skids glued into slotted plywood plates; a two-contact landing model; JSBSim contacts at the skids; the boom-end motor clear at 5 degrees. | Hand-worked unit tests; the web rule on the slotted plates; the live design clears. |
| 3 | The boom in a belly landing as a load case, and its mounts made to hold (BM-2 forward first; the wire hole; the pod's sides at the hatch). | The failing rows at 1 or below; the "nothing has checked" fault gone. |
| 4 | The battery tray floors in a belly landing. | The rows at 1 or below. |
| 5 | The V-tail spars through both walls of the boom. | The tail-hold refusal gone. |
| 6 | The gimbal in the nose tip; the pitot on the wing; the nose block as a collar. | The camera above the skid line from 0 to 7 degrees; balance. |
| 7 | Checks of the boom-end motor plate and clamp; a propeller stopper or ESC-brake line in the parts list. | New check rows; the parts-list line. |
| 8 | The live `g1_epp_hand` closes READY; expected failures retired or moved; stored records regenerated; README. Also owns, from Task 1: (a) the wing-box plates reaching the crutch on sizing's own flat pod (0.2 mm on `g1_epp_hand` at its gust rating, 1.5 mm on the Raptor pusher); (b) the avionics bay with no place beside the battery at the default wing station; (c) moving the studies kept on a forced round pod (`epp_spar_inserts`, `wing_capacity_gate`, `foam_gust`; `fabrication_tail`'s V-tail rows move in Task 5) onto the flat pod; (d) the README's final figures. | The closure's readiness; the strict expected failures flip. |

If a cure in task 2 or 3 needs a second ruling in the same area, the choice goes to the owner.

## Left to the builder

Part names, where each check lives, the exact skid stations (stand-ins with a stated basis), and test structure,
within the repository's rules: tests first, frozen dataclasses, type hints, files of 800 lines or fewer, Python 3.11.
