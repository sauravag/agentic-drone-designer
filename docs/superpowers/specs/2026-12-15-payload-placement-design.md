# Payload placement: design

Status: approved (user, 2026-12-15).
Origin: an aerospace engineer's review of ISR-Forge designs ("payload boxes are showing as outside the aerodynamic
mould line"). A code survey confirmed it is real, not a viewer artefact.

## Why

Every payload is placed as an external chin turret at x = 0.04·L, flush with the belly at full pod radius
(`placed.py`), marked `is_internal=False` and skipped by the containment check (`components.py`). At that station the
nose radius is about 0.12·D, so every catalogue payload pierces the g1/g2/g3 pods by roughly 50–280 mm. The pod is also
sized without the payload (`required_fuselage_diameter_m` / `_length_m`), the turret's drag is only covered by the
generic misc factor, and the saved g1/g2 designs carry a LiDAR (since removed, Decision 5) and a hyperspectral imager drawn as turrets because the
sensor type of a custom payload is never known. The geometry the goldens lock in cannot be built.

## Goals

- Every payload that should be inside the airframe is inside it, and the containment check proves it.
- The pod is sized for the payload it carries; if that needs more growth than today's cap, the pod grows and the report
  says so (user decision).
- External turrets are modelled honestly: exposed drag, a fairing with mass, and clearance checks.
- A custom payload says what kind of sensor it is (user decision), so placement never guesses.

## Non-goals

- Retractable gimbals, radomes as separate parts, antenna placement for SIGINT/relay (antennas stay as today).
- Optimising pod shape for drag (that belongs to the later "optimise once the spec is met" work).

## Decisions (user, 2026-12-15)

1. **Placement by type, internal first.** A `mount` property is derived from the payload's sensor type:
   - *internal*: nadir sensors (mapping/multispectral/hyperspectral camera), Mini SAR, SIGINT, comms relay —
     inside the pod, centred in the constant section, looking out through a belly window where the sensor needs one;
   - *external*: EO / EO-IR gimbals and turrets, and the SAR/GMTI pod.
   Phase A (internal) is built and merged first; Phase B (external turret) second.
2. **Sensor type is an input.** The mission sheet gains a sensor-type choice for custom payloads (catalogue payloads
   already carry one); the chat parser can fill it. Default for a custom payload with no type: internal nadir box
   (the conservative case: it must fit inside).
3. **Gimbal position decided by layout.** Chin on pusher layouts (no prop ahead), mid-belly near the CG on tractor
   layouts (clear of the prop disc and slipstream).
4. **The pod grows to fit an internal payload**, past `MAX_POD_GROWTH` if needed; the report and results show the
   growth and its drag/mass cost.

## Decisions (user, 2026-12-17)

5. **The LiDAR is removed from the payload catalogue and the sensor types.** "Only the LiDAR should be removed. EO and
   EO/IR should be kept": every other catalogue payload stays. A saved record that names the LiDAR (its model, a
   Custom payload's sensor type, or a parts-list row) still loads, read as a Custom payload with no sensor type stated
   (an internal nadir box, the mount the LiDAR had), and the reader says so in a plain note
   (`src/schemas/retired_payloads.py`).
6. **The G1, G1 V-tail and G1 hand-launched reference designs carry the NextVision Raptor** (catalogue, 0.64 kg, 7 W,
   eo_ir): an external chin gimbal, as before Phase A; Phase B models turrets. They no longer carry an internal
   payload, so the Phase A acceptance run moves to G2, whose hyperspectral imager is internal.

## Calls made without asking (check these)

- **Belly-landed / hand-launched airframes with an external gimbal**: the gimbal is mid-belly and its lowest point must
  sit above a landing line (a named clearance); if it cannot, the design reports it rather than silently building it.
- **Turret drag** uses a drag coefficient from a cited source (e.g. Hoerner's bluff-body data), recorded with its source;
  if no source is found it is a flagged research estimate, per "never invent a figure".
- **An untyped Custom payload's envelope** (Task 11c, controller ruling under Decision 2): it is an internal nadir
  box, so its size reference is the lightest *internal-mount* generic class at or above its mass (1.0 kg: the Comms
  relay radio, 0.18 x 0.12 x 0.06 m; not the EO/IR 30x zoom gimbal), and its booked part keeps no sensor type (never
  the class's: no EO/IR label or EO/IR price comparables). When no internal class is at or above its mass (the
  heaviest is the 3 kg Hyperspectral imager; G3's 20 kg payload), the match falls back to every class, as before;
  the booked part stays an unstated internal nadir box.
- **Kit window**: a rectangular cut-out under the sensor, framed by the sensor's own tray (the kit has no belly
  panel). The aperture is the sensor footprint less a ledge each side (the kit's minimum web, a flagged estimate), on
  which the sensor rests; the cover loses the same rectangle. A stringer that partly overlaps the window is cut back at
  its edges (split into pieces either side); one wholly inside it is dropped.

## Approach (per phase)

**Phase A — internal payloads.** Mark internal payloads `is_internal=True`, place them in the constant section by the
local skin radius, include them in `required_fuselage_diameter_m` / `_length_m` and the kit-pod search, let the packer
re-solve battery/bay positions, and cut the kit window. Touches `placed.py`, `components.py`, `cad_packer.py`,
`kit_pod.py`, `kit_gate.py`, `placement.py`, `wiring_estimate.py`, `foam_parts.py`, the payload schema and the sheet.

**Phase B — external turrets.** Model the exposed part as part of the outer skin with its own drag term (and remove
it from the misc factor), a weighed fairing in the kit, and clearance checks against motor, prop disc and slipstream,
booms, gear and the landing line. Touches `aero_model.py`, the OML/OpenVSP geometry, `components.py`, the viewer, the
kit and the report.

## Acceptance

- Invariant test: for every catalogue payload × every enabled (layout, topology), internal payloads fit radially and
  axially, and on a few built skins `containment_violations == 0`; external turrets keep everything but the declared
  exposed part inside and collide with nothing.
- Unit tests: sensor type → mount; layout → gimbal station; turret drag term.
- Goldens that change (g1/g2/g3 sizing and layout; g1/g2 kit, params, jsbsim, vsp_geometry; g1_kit) are re-baselined
  with the reason recorded in `tests/golden.py`, as earlier re-baselines were.
- A fresh g2 run shows the Hyperspectral imager inside the pod with a belly window, and the report states the pod
  growth (Decision 6: the g1 mapping run with the LiDAR is retired).

## Left to the builder

Exact window margin and frame, the landing-line clearance value (sourced), constant-section station choice when the
bay is crowded, and how the sheet presents the sensor-type list.
