# ISR-Forge (agentic-drone-designer)

ISR-Forge designs small fixed-wing and VTOL surveillance drones (ISR: intelligence, surveillance and
reconnaissance) from a mission description. You give it a payload, an endurance, a range and a speed. It sizes the
aircraft, picks real off-the-shelf parts, checks the aerodynamics in OpenVSP, builds a 3D CAD model with every part
packed inside, designs a laser-cut kit for the structure, flies the autopilot settings in a simulator, prices the
parts and writes a design report. A critic checks the result against five gates and sends the design back for
changes until it passes or runs out of tries. The full specification is in [REQUIREMENTS.md](REQUIREMENTS.md).

**Zero LLM math.** An LLM (large language model) is optional. When you set a key, it reads a free-text request,
suggests which design knob to turn, and writes the report prose. Every engineering number comes from deterministic
tools. The critic's own rule table always wins on a failed gate, and any number in the LLM's prose that is not in
the computed results is flagged in the report.

![Results view of a converged G1 V-tail pusher design](docs/images/ui-results-summary.png)

*The results view for the G1 V-tail pusher example. The verdict comes first ("Works: 1 kg for 2 h on station, 15 km
radius. Electric, runway take-off."), then what you asked for against what you got: 2.0 h on station with a 22 %
reserve, Group 1, 4.87 kg as built, and all five checks and the simulated flight passed. The Sizing tab gives the
take-off mass as 4.86 kg, and the Aero & CAD tab gives cruise L/D 16.5 and static margin 9.5 %. The screenshot predates
the 2026-12-17 switch of the G1 examples to the 0.64 kg NextVision Raptor, and the G1 V-tail pusher example itself was
retired on 2026-12-26 (a V-tail pusher no longer takes off from a runway); the reference table below has the current
designs.*

![Animated replay of the simulated flight on the 3D model](docs/images/sitl-flight-replay.gif)

*The 3D viewer replaying a simulated flight: take-off, climb, then the roll and pitch test steps.*

### Terms used below

| Term | Meaning |
|---|---|
| MTOW | Maximum take-off mass: the whole aircraft, loaded and fuelled. |
| DoD group | The US Department of Defense size class. Group 1 is under 9.07 kg (20 lb), Group 2 under 24.95 kg (55 lb), Group 3 under 599 kg (1,320 lb). |
| L/D | Lift-to-drag ratio, the main measure of how efficiently the aircraft cruises. |
| Static margin | How far the centre of gravity (CG) sits ahead of the aircraft's neutral point, as a fraction of the wing chord. Positive means stable in pitch. |
| SITL | Software in the loop: the real ArduPilot autopilot code flying a simulated aircraft (JSBSim) on your computer. |
| BOM | Bill of materials: the parts list. COTS means commercial off-the-shelf. |
| As built | The mass of the aircraft as the CAD model and the kit actually build it, as opposed to the mass sizing predicted. |

## What it will and won't design

| | Status |
|---|---|
| **Group 1 and Group 2**, battery-electric or series-hybrid, fixed-wing (Group 1 by hand launch; Group 2 from a runway) or quadplane VTOL (vertical take-off and landing) | Supported. |
| **Laser-cut kits** | No reference design produces a laser-cut kit at present. The kit code builds the flat-sided pod on wheels, which is kept as an internal test kit. The hand-launched foam-wing (EPP) pusher now sizes onto a flat pod, but its kit is still refused (its boom-end motor touches the ground before the belly pad); making that kit ready is the work in progress. Every other design is sized, checked and flown without a kit (its pod is round). |
| **Group 3** | Experimental. Designs are sized, but the results page and the report label them experimental. The models are not validated at this size: there is no Group 3 structure model (masses are extrapolated from small-UAV methods), parked-rotor drag and the high-Reynolds airfoil switch are not recalibrated, high-voltage hybrid buses have no off-the-shelf power module, and convergence is not reliable. No laser-cut kit is built. |
| **FPV quadcopter** (7-inch) | In progress. Step 1 sizes a 7-inch quad and picks its parts list, through the design pipeline only (`src.pipeline.run_design`). It is not in the web form, the command line or the agent yet. 3- to 6-inch quads are refused: no maker publishes thrust tables for those propellers to calibrate on. |
| Twin-boom and flying-wing layouts | Recognised but rejected with "not available yet". |
| **A V-tail pusher on wheels** | Not designed. A V-tail pusher is launched by hand or vertically (quadplane) and lands on its belly or vertically.<br>Its propeller, at the end of the tail boom, would need landing gear so tall to clear the ground that the aircraft would tip over. |
| **A Group 1 aircraft on wheels** | Not designed. Group 1 is hand-launched and lands on its belly, with no landing gear. A stated Group 1 (Size class) is refused a runway take-off: choose hand launch, or Group 2 or 3 for wheels.<br>Not yet refused: with the size class left on auto, a runway design that sizes into Group 1 can still come out a small aircraft on wheels; no reference design offers one. |

The support rule and its wording live in one place, `EXPERIMENTAL_GROUP_NOTE` and `GROUP2_UPPER_KG` in
`src/tools/sizing/topology.py`.

## Quick start

You need Docker. The image bundles OpenVSP and VSPAERO (aerodynamics), ArduPilot ArduPlane and JSBSim (flight
simulation), so the first build is slow.

```bash
cp .env.example .env            # optional: add OPENROUTER_API_KEY or ANTHROPIC_API_KEY
docker compose build
docker compose up web           # the new web UI: http://localhost:8090
docker compose up ui            # the classic Streamlit form: http://localhost:8501
```

Start either one or both: they run the same engine on the same `outputs/` folder. After pulling new code, add
`--build` so the image is rebuilt.

Both are bound to 127.0.0.1, so they are not reachable from your network. Without an LLM key you can still design by
filling in the requirements: the critic then uses its rule table, and the report uses a template narrative.

To run your first design in the classic form:

1. Under **Start from an example**, pick **G1 hand-launched fixed-wing (reference)**.
2. Leave **Avionics** as it is. Loading an example sets every input, avionics included: the reference designs
   carry a Cube Orange+ and no Jetson, and a fresh page starts from the first example, so it does too.
3. Leave **How thorough?** on **Full design with simulated flight (minutes)**, the default in Docker, and press
   **Design aircraft**, and wait for the run to finish.

This example converges (acceptance run of 2026-12-30, Docker): sized at 4.562 kg, it comes out 4.577 kg as built
(+0.3 %), and its simulated flight passes. It gets no laser-cut kit: its pod is round, because it lands on its belly.

![The start page with the G1 V-tail pusher example loaded (an example retired since)](docs/images/ui-mission-form.png)

*The start page reads top to bottom: **Start from an example**, then two tabs, **Fill in the requirements** and
**Describe it in words**, then **How thorough?** (**Quick check** in seconds, or **Full design with simulated
flight** in minutes), then the collapsed **Advanced** section (design assumptions, laser kit settings and run
options), then **Design aircraft**. Every number field has a tooltip. The Group 3 example is labelled experimental.*

This is the classic form. The new web UI is described under "Web API (new UI, in progress)".

The **Run options** tab under **Advanced** holds two switches: **skip the simulated flight** (a full design without
the ArduPilot test) and **show technical log** (the agent's raw tool-call lines in the progress box). Outside Docker
only the quick check can run, so **How thorough?** is greyed there.

While a run is going, the progress box names the step, counts it out of the plan and shows the elapsed time. A full
design has six steps: sizing the aircraft, picking parts, building the 3D model and checking aerodynamics, checking
the design, flying the simulated test, and finding fixes and writing the report. A quick check has four. When the
critic sends the design back, the box returns to step 1 and counts the attempt.

![The progress box during a full design, on step 3 of 6](docs/images/ui-progress.png)

*Progress under the Edit and re-run panel, during a full re-run of the G1 V-tail pusher: "Step 3 of 6: building the
3D model and checking aerodynamics (usually a few minutes) · 0:52".*

## Reading the results

Under the mission name, one line says whether the design works: "Works: …", "Does not pass every check", "Sizes and
passes the checks, but the simulated flight failed", or, when sizing cannot close, a plain sentence with the reason
and the closest fixes. A **Technical detail** expander keeps the raw text one click away.

Below the verdict, an **Asked / Got** table sets each requirement against the result: time on station with the
reserve left at landing, total flight time, range, payload, stall speed, then propulsion, airframe, size class and
launch. Where you left an input on "auto", the Got column names the value the tool picked and marks it "chosen",
with the reason when it switched to a hybrid. The last rows give the weight and span (plus the as-built weight) and
the parts cost. A line under the table counts the checks that passed, failed or were not run, and gives the
simulated-flight result. **Edit and re-run** sits beside the verdict (see "Designer in the loop").

Critic iterations, L/D and static margin are in the eight tabs below.

| Tab | What it shows |
|---|---|
| **Sizing** | The configuration, wing, propulsion and mass summary, and the energy used in each mission phase. |
| **Components** | The parts list with masses, power and a cost range per line, then the cost estimate, avionics notes, link budget, power budget and wiring. |
| **Aero & CAD** | VSPAERO's coefficients and stability derivatives, then the CAD results: static margin, CG, collisions, as-built mass, the laser kit and the inertias. |
| **3D** | An interactive model of the aircraft, with an X-ray view of the packed parts and a replay of the simulated flight. |
| **Flight test** | The SITL roll and pitch step results for the nominal aircraft and two perturbed ones, against their limits: overshoot, settling time and steady offset. |
| **Critic** | The five gates with their status and detail, and every critic iteration. |
| **Report** | The full design report, including the "As built: sized vs built" section. |
| **Files** | Every file of the run, and **Download all files (.zip)**. |

![The Components tab with the parts list and the cost estimate](docs/images/ui-parts-list.png)

*Components: each part with its mass and cost range, then the cost estimate. "Not priced" lines are counted, not
guessed.*

![The Aero & CAD tab](docs/images/ui-aero-cad.png)

*Aero & CAD: VSPAERO derivatives, then the CAD results, with the laser kit's mass and sheets.*

![The Flight test tab with roll and pitch results against their limits](docs/images/ui-flight-test.png)

*Flight test: roll and pitch step results for the worst of three simulated aircraft, including the steady offsets,
then each aircraft in turn (the table scrolls).*

Each step response is held to three limits: overshoot at most 20 % of the step (against the command), settling
within 3.0 s, and a steady offset of at most 10 % of the step. Settling is timed around the response's final value
(the mean of the last second of the window), not around the command: ArduPlane's angle loops leave a small constant
offset in a steady turn that no rate-gain change removes, so that offset is gated on its own. A failure on the offset
alone stops the gain retries. Runs saved before this change show no offset rows.

![The Critic tab with the five gates](docs/images/ui-critic-gates.png)

*Critic: the five gates. The last one, `as_built_agreement`, compares the sized mass with the built mass.*

![The As built section of the design report](docs/images/ui-as-built.png)

*Report, "As built: sized vs built": the G1 V-tail example with its earlier 1 kg payload, from before the
gust loads. The section also lists the load cases the kit is not checked for.*

![The 3D viewer showing the outer shape of the aircraft with the replay controls](docs/images/ui-3d-viewer.png)

*3D: the aircraft's outer shape, with play, speed and camera controls for the flight replay.*

### 3D viewer

Every run that reaches the CAD stage writes `viewer.html`, shown in the **3D** tab. It has three views:

- **Shape** is the opaque outer skin.
- **X-ray** makes the skin transparent to show the structure and every packed part, with a legend (name, colour,
  mass), a hover tooltip and the CG marked.
- **Flight replay** plays the SITL flight back on the model: play/pause, 0.5x to 5x speed, a time slider, a readout
  of altitude, airspeed, roll, pitch and heading, a flight-path trail, and an orbit or chase camera.

The replay is the logged SITL flight, not an animation. `viewer.html` is one self-contained file with no network
access, so it opens offline in any browser and can be shared as is. A failure in the viewer build is a run warning,
not a failed run.

## Designer in the loop

You stay in charge of the numbers the tool would otherwise assume.

**Design assumptions.** The first tab of the collapsed **Advanced** section, above **Design aircraft**, holds the
technology constants the sizing uses. The defaults reproduce the reference results.

| Group | Values (default) |
|---|---|
| Battery current ceilings | Li-ion energy cells 2 C, Li-ion power cells 4 C; LiPo 25 C; high-voltage LiPo 2.73 C; semi-solid-state 2 C |
| Battery cells | allow cells with a tentative datasheet or unconfirmed availability: 0 (no) |
| Reserves | battery reserve 0.20 (of the energy the pack delivers), fuel reserve (hybrid) 0.10 |
| Hybrid engine | BSFC (fuel used per unit of energy) 0.50 kg/kWh |
| Propeller installation | pusher installation factor 0.95 (pusher layouts only) |
| Avionics | Cube Orange+ 0.073 kg; ARK PAB stack 0.166 kg; Jetson companion 0.2 kg; Jetson power 25 W |

Two more constants, the EPP foam densities for panels (45 kg/m³) and blocks (60 kg/m³), are not in the panel; set
them in a `--spec` file's `"assumptions"` object. Each value has validated bounds. The critic treats your reserve as a
floor: it may raise it to pass the reserve gate, but never lowers it.

**Batteries.** Every pack is built from a named cell whose figures were read from its maker's datasheet (Molicel,
Samsung, LG, EVE, Ampace, Tenpower, Amprius), or from the per-cell share of a named maker's pack (Tattu, Gens Ace) where
no cell sheet was found. Each row in the catalogue carries its source, the document's revision and date, a flag when
the sheet is a draft or tentative, and whether a small builder can buy it (with the seller that lists it). The
automatic choice takes only cells with a final datasheet that can be bought; the assumption "allow cells with a
tentative datasheet or unconfirmed availability" admits the others, and the report then names them. A pack of round
cells weighs their datasheet mass plus 15 % (6 cells or fewer), 10 % (7 to 35) or 7 % (36 or more): what 13 commercial
drone packs weigh over their bare cells; a pouch pack 14 %. Its box is its cells' own plus 9 % (round cells, for the
1 mm the cell maker asks between them) or 6 % (pouches), and never shorter than a cell. Silicon-anode cells (Amprius)
borrow the rate, cut-off and cold rules of ordinary cells, and the report says so. The energy a
pack gives is less than its label: a Li-ion cell delivers 87 to 96 % of its rated energy depending on its class and
how hard it is drawn, and 97 % of that to a 3.0 V cut-off; the 20 % reserve is kept from what it delivers. A cell
gives the lower of its maker's continuous current (without a temperature cut-off where the sheet gives one) and the
ceiling for its class above. The automatic choice is Li-ion or LiPo; high-voltage LiPo and semi-solid-state packs
are used only when the requirements ask for them (Battery chemistry), and the report then says no independent test
of them was found. Every report gives the flight time the datasheets' cold figures leave (about 90 % at 0 °C; 70 %
at -10 °C for energy cells; 85 % at -20 °C for power cells). The research, with every source and what could not be
checked: `docs/research/2026-12-27-battery-cells-and-packs.md`.

Propeller, motor and hover efficiencies are not assumptions. Sizing matches a real catalogue propeller, motor, ESC
and battery pack to each flight point and takes the efficiency there from a blade-element propeller model and a
motor model. GPS, radios, power module and airspeed sensor are named catalogue parts, and the wiring is estimated
from the geometry. Settings files that still carry the old efficiency or avionics-allowance values load fine; those
values are ignored.

![The design assumptions panel with its default values](docs/images/ui-design-assumptions.png)

*The design assumptions panel, open with its default values.*

**Option explorer.** When a run does not converge, closure mode lists single changes that would close the design:
relaxing the endurance, radius, payload or cruise speed, a different propulsion or airframe, a higher group, or a
higher current ceiling for Li-ion power cells. Options are ranked on the fast model estimate (sizing and parts only, no aerodynamics,
CAD or SITL) within a 55 s budget. Only the chosen option is then closed on its laser-cut kit, and every card says
so: "ranked on the model estimate; kit closure applied to the chosen option". Options the budget did not reach are
marked "not evaluated". Static-margin and L/D failures get no cards; they open the chat instead. On a converged run,
**Explore alternatives** runs improvement mode the same way: levers ranked on the model estimate, the chosen one
kit-closed.

**Design chat.** Ask what-ifs about a run ("what if the reserve were 25 %?"). It needs an LLM key. Every what-if is
checked with the real solver on the model estimate, and the reply says so. Any number in an answer that did not come
from the solver is flagged. Proposals only fill the review panel; nothing runs until you press **Re-run**. A message
uses at most 3 LLM calls, and the conversation is saved with the run.

**Edit and re-run.** The button beside the verdict opens a panel titled "Edit run #n and re-run" with every
requirement filled in from that run. A changed field moves to the top and shows the old value with an arrow; the
rest stay in an **All inputs** list. The new run keeps the parent's depth and kit settings, whatever the start page
is set to now, and the panel's caption says so. **Re-run** starts it; **Cancel** closes the panel.

This panel edits the mission inputs only. To change design assumptions or laser kit settings on a re-run, use the new
web UI, whose sheet holds all of them.

Four things need a new design in both UIs: the mission name, the sensor type of a Custom payload, the EPP foam
densities, and a chosen size class back to "auto".

![The Edit and re-run panel with the endurance changed](docs/images/ui-edit-rerun.png)

*Edit and re-run on the G1 V-tail pusher: endurance changed from 2 h to 2.5 h, at the parent's depth (Full).*

**Linked re-runs and design history.** Choosing an option, accepting a chat proposal or using **Edit and re-run**
fills the review panel with the change. **Re-run** starts a new run linked to its parent. The **Design history** is
a table of every run of the session: its number, the change and the run it came from, the depth, the result, the
weight, the time on station and the cost. Each change is described against its parent run, not the row above.
**Open** on a row shows that run and loads its inputs, kit settings and depth back into the start page.

![The design history table with three runs](docs/images/ui-history.png)

*A session of three runs. #1 is the G1 V-tail pusher example (Full, works, 4.9 kg). #2 is an edit of #1, endurance
2 → 2.5 h (Full, works, 5.8 kg); its simulated flight now passes too, since the autopilot's trim throttle is read only
after the take-off overspeed has bled off. #3 comes from the form, endurance 2.5 → 3 h as a quick check (Quick,
works, 7.2 kg). Taken with the earlier 1 kg G1 V-tail example.*

### Avionics stack

The **Avionics** column picks the flight-control stack:

- **Cube Orange+**: the flight controller alone (73 g). A separate **Jetson Orin NX companion** (0.2 kg, 25 W) is
  optional and off by default; the examples leave it off.
- **ARK Jetson PAB**: an ARKV6X flight controller and a Jetson Orin NX 16 GB on one board stack (166 g with
  heatsink, 25 W). The Jetson is built in, so the companion box greys out.

A description can choose too ("ARK", "Cube", "autonomous", "no companion computer"). The Jetson's power is drawn for
the whole flight and its mass goes into the CAD avionics tray, so it shows up in endurance, MTOW and the CG. Figures
were researched 2026-11-18 from arkelectron.com, docs.px4.io, retailer listings and NVIDIA's announcements; the
design spec lists them in full.

### Payload catalogue

The **Payload** column picks a researched NextVision or SIYI gimbal, a generic sensor class (SAR, imagers, relay,
heavy turrets and others), or **Custom payload**. A named model is always sized, built and wired at its datasheet
mass and power. To use other numbers, choose **Custom payload**: it is sized and built at the mass and power you
state, and the parts list shows the matching generic class as a size and power reference. A description can name a
model ("carry a SIYI ZT30").

| Gimbal | Type | Mass (kg) | Power (W, typical) |
|---|---|---|---|
| NextVision DragonEye2 | EO/IR | 0.125 | 3.5 |
| NextVision X80 | EO | 0.145 | 4.5 |
| NextVision Starling | EO/IR | 0.18 | 6 |
| NextVision Starling-LRF | EO/IR | 0.23 | 6 |
| NextVision Stinger | EO/IR | 0.23 | 7 |
| NextVision NightHawk2 | EO/IR | 0.25 | 8 |
| NextVision Swift | EO/IR | 0.29 | 6 |
| NextVision NightHawk2-V | EO/IR | 0.32 | 5 |
| NextVision NightHawk2-UZ | EO/IR | 0.32 | 6 |
| NextVision Raptor | EO/IR | 0.64 | 7 |
| NextVision Condor | EO/IR | 1.5 | 12 |
| NextVision Raven 2.5 | EO/IR | 2.15 | 20 |
| SIYI A8 mini | EO | 0.095 | 5 |
| SIYI ZT6 | EO/IR | 0.197 | 6.5 |
| SIYI ZR10 | EO | 0.381 | 4 |
| SIYI UniPod NV10 | EO | 0.498 | 15 |
| SIYI UniPod MT11 | EO/IR | 0.5335 | 11.4 |
| SIYI ZR30 | EO | 0.668 | 5 |
| SIYI ZT30 | EO/IR | 0.854 | 9 |

Researched 2026-11-18 from nextvision-sys.com, siyi.biz and Reebot's MT11 page (NV10 mass corrected 2026-12-02);
the values are in `src/schemas/payload_catalog.py`. NextVision does not say what its masses include (probably the
bare camera, so add your mount). SIYI's ZT6, ZR30, ZT30 and MT11 figures include their plate, mount or board. Peak
draw is not modelled. Prices for these gimbals come from the cost estimate, below.

### Choosing the LLM

The provider and model are configuration. Every adapter returns schema-validated objects, so any model that supports
structured outputs works.

| Setting | Meaning |
|---|---|
| `OPENROUTER_API_KEY` | use [OpenRouter](https://openrouter.ai/models): any model it lists with structured outputs |
| `ANTHROPIC_API_KEY` | use Claude directly through the Anthropic SDK |
| `ISR_FORGE_LLM_BASE_URL`, `ISR_FORGE_LLM_API_KEY` | use your own OpenAI-compatible router (see below) |
| `ISR_FORGE_LLM_PROVIDER` | `openrouter`, `anthropic` or `custom`; unset picks `custom` if `ISR_FORGE_LLM_BASE_URL` is set, else whichever key is set (OpenRouter first) |
| `ISR_FORGE_MODEL` | model id in the provider's naming, e.g. `openai/gpt-5.6-sol`, `google/gemini-3.8-flash` |

Defaults: `anthropic/claude-opus-5.5` on OpenRouter, `claude-opus-5-5` on Anthropic. These are set **only** in
`.env` (or the shell on the host). The CLI and the web form show the active provider and model but cannot change
them, so a form user cannot pick a model billed to your key. Restart `docker compose up web` (or `ui`) after editing `.env`.
OpenRouter requests set `provider.require_parameters`, so they only reach hosts that enforce the JSON schema; a model
with no such host fails with a clear error instead of returning free text.

**Your own router** (Bifrost, LiteLLM, vLLM or anything else that speaks the OpenAI Chat Completions format):

```
ISR_FORGE_LLM_PROVIDER=custom
ISR_FORGE_LLM_BASE_URL=https://your-router.example.com/v1
ISR_FORGE_LLM_API_KEY=...
ISR_FORGE_MODEL=openai/gpt-5.6-sol      # the name your router uses; there is no default
```

- The router and the model must support strict JSON-schema output (`response_format`): every call relies on it.
- From Docker, a router on your own machine is `http://host.docker.internal:PORT/v1`, not `localhost`.
- Plain `http` to another machine works but logs a warning, since the key and prompts travel unencrypted.
- For a private certificate authority, point `SSL_CERT_FILE` at its CA bundle (in Docker, mount the file too).
- Mission text and design data go to this router, which may log them.

## Configurations

**Airframe layout.** Two layouts are built, each as a fixed-wing and as a quadplane VTOL:

- **Pod-and-boom tractor** (`pod_boom_tractor`): a pod, a centre tail boom, a conventional tail, and the propeller
  on the nose.
- **Single-boom V-tail pusher** (`single_boom_vtail_pusher`): the same pod and boom with a V-tail and the propeller
  behind the boom end. It is launched by hand or vertically, never from a runway (no wheels: see "What it will and
  won't design"). The V-tail is one mirrored pair of ruddervators sized from the horizontal and vertical tail
  volumes. Cruise efficiency takes the pusher installation factor (0.95). ArduPilot mixes the pair as a V-tail. The
  kit code for it (a V-tail root block, per-panel spars and ribs, a boom-end motor plate and clamp) is kept for the
  flat-pod work; no reference design produces a kit at present (see "The pod"). The parser maps "V-tail" with
  "pusher" to it.

**The pod.** A stated Group 1 aircraft never takes off from a runway (the user's decision of 2026-12-30: the form, the
API and the agent refuse it). A flat-sided pod, given as width × height × length, arises for a Group 1 aircraft with
its payload outside in two cases: a runway aircraft whose size class is left on automatic (the wheeled G1 test kit:
110 × 112 × 750 mm as built, its nose blunt for the nose wheel's leg), and a hand-launched V-tail pusher with an EPP
wing (the owner's decision of 2026-12-31; its nose is pointed, since it has no wheels). Every other design keeps a
round pod, given as its diameter and length: any other hand-launched aircraft lands on its belly, and a flat pod that
lands on its belly is made only for a pusher with its propeller at the end of the tail boom and an EPP wing; a
quadplane has lift booms; an internal payload, or Group 2 and up, was never checked on a flat pod's kit. **No kit is
made on a round pod** (the user's decision of 2026-12-29): those designs are sized once on the model estimate, and
their reports say "no kit" with the reason. The pod is
sized on its contents, widened when the wing joint's carbon overwrap needs more room between the plates that hold the
wing, and lengthened when the CAD's balance search needs it; the report says which and why. The wing joint (socket,
overwrap, boss, wood over the socket) and the check that governs it, the tail arm in chords and millimetres with its
tube, the trim travel, the natural motions, the battery, the loads with the gust cap, and what is not modelled or
checked are in the report's "Pod, wing joint and tail", "Stability and control (flight model)", "Battery" and "Gust loads and
flutter" sections.

Both layouts use the 8-14 % static-margin band (target 11 %). Tail surfaces sit on the centreline; the lateral
offset that twin booms need is not built yet.

**Launch method.** `auto` picks a runway fixed-wing if there is a runway, else a VTOL quadplane. `runway` and `hand`
force one. A V-tail pusher is refused a runway take-off, and so is a stated Group 1 (it is hand-launched). A hand launch is a thrown fixed-wing: no runway, no VTOL, Group 1 only, MTOW at most 9.07 kg. SITL flies
it as a 10 m/s throw from 2 m at 10° nose-up. To keep the throw 1.2 times above stall, the stall speed is capped at
10 / 1.2 = 8.33 m/s by default, so a hand-launched design gets a larger wing. The form shows both limits and lets you
edit them (the mass only downwards). A hand-launched design is also drag-sized for a 30 % laminar boundary layer on
its wing and tails, in both sizing and VSPAERO, so the L/D gate compares like with like. Runway and VTOL designs
stay fully turbulent in VSPAERO.

**Wing material.** A built-up wing (balsa ribs and film) is the default. A hand-launched V-tail pusher can instead
have an **EPP foam** wing and tail on a carbon spar. EPP is expanded polypropylene, a tough, crushable foam.

**Landing gear.** One rule (`src/tools/gear.py`) serves sizing, the kit and the flight model. Runway and VTOL aircraft
get a tricycle gear tall enough for ground and propeller-tip clearance. A hand-launched aircraft has no gear, and
its parts list takes a folding propeller for the belly landing.

## Reference designs

The five examples in the form are the reference designs the test suite uses. All five carry no Jetson. The rows were run
on 2026-12-29 after the round kit was retired (Docker, `python -m src.main --spec`, aero/CAD and SITL on, default
iterations; no LLM: `--spec` runs the rule-based critic).

The V-tail pushers are the hand-launched EPP design, which lands on its belly, and the G2 quadplane, which takes off
and lands vertically. Neither has wheels: a V-tail pusher on a runway needs gear so tall that it tips over, so the G1
V-tail pusher on wheels was retired on 2026-12-26 (the user's decision). Group 1 has no wheels either: it is
hand-launched and lands on its belly (2026-12-30, the user's decision), so the G1 electric fixed-wing on a runway is no
longer an example; its flat-pod kit on wheels is kept only as an internal test kit. No reference design gets a
laser-cut kit at present: no kit is made on a round pod (2026-12-29), and the hand-launched EPP pusher's flat pod
(2026-12-31) is refused its kit until the work in progress makes it ready.

| Example | MTOW kg (group) | Pod | Laser kit | As built kg | Result |
|---|---|---|---|---|---|
| G1 hand-launched fixed-wing | 4.562 (G1) | 130 mm round × 912 mm | no kit: round pod (it lands on its belly, and a flat pod that can land on its belly does not exist yet) | 4.577 | **converged**, SITL pass. Molicel P50B 4S4P; static margin 0.110; L/D 10.9. |
| G1 hand-launched EPP fixed-wing | 2.135 (G1) | 89 × 82 × 636 mm flat, pointed nose | no kit: refused (the boom-end motor strikes 5.4 mm before the belly pad at 5° nose-up) | not re-run since the flat pod | not re-run since the flat pod (on its earlier 102 mm round pod it converged with a SITL pass). Samsung 50E 4S2P. |
| G2 electric quadplane | 22.917 (G2) | 236 mm round × 1562 mm | no kit: round pod (lift booms) | 22.901 | **converged**, SITL pass. Molicel P50B 12S10P; static margin 0.110; L/D 17.8. |
| G2 V-tail pusher quadplane | 24.185 (G2) | 236 mm round × 1591 mm | no kit: round pod (lift booms) | 24.253 | **converged**, SITL pass (gain scale 1.33). Molicel M35A 12S16P; static margin 0.081; L/D 17.9. |
| G3 hybrid quadplane (experimental) | 343.32 (G3) | 716 mm round × 4399 mm | no kit (Group 3; round pod) | 343.22 | not converged: VSPAERO L/D 19.5 against sizing's 14.8 (+31 %), outside the ±15 % gate; static margin 0.098. No SITL. |

Figures from the acceptance runs of 2026-12-30 (Docker image, simulated flight on). G3 moved from 342.08 kg because the
derived motor ratings were regenerated on the pinned propeller tables; it was not worked on.

The payload placement re-runs of 2026-12-15 to 17 are recorded in
[docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md](docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md).
Before payload placement, the same run reproduced the earlier figures exactly (the retired G1 V-tail: 4.857 kg sized,
4.868 kg built, a +0.4 % gap). The G1 rows were sized for a 1.0 kg Custom payload until 2026-12-17, when the user moved the G1
examples to the NextVision Raptor (0.64 kg, 7 W) and the LiDAR left the catalogue.

Hybrids book their generator from catalogue rows instead of a fixed 700 W/kg. Small series hybrids pick from sourced
gensets of 3 kW or less (for example the LaunchPoint HPS015, see
[docs/research/2026-12-10-hybrid-small-parts.md](docs/research/2026-12-10-hybrid-small-parts.md)); the G3 hybrid's
12 kW generator still rests on estimated rows.

### Sample designs

Three-views from the reference designs' CAD (the same figure that goes into the PDF report). The red blocks are the
packed components and the cross is the CG. These pictures predate the kit-fix re-baseline, so their masses differ
slightly from the table above.

| | |
|---|---|
| ![G1 hand-launched three-view](docs/images/design-g1-hand-launched-three-view.png) | ![G2 V-tail pusher quadplane three-view](docs/images/design-g2-vtail-pusher-quadplane-three-view.png) |
| *G1 hand-launched fixed-wing.* | *G2 V-tail pusher quadplane (VTOL).* |

## Critic gates

1. **Static margin** within the layout's band, 8-14 %.
2. **L/D**: VSPAERO's L/D within ±15 % of the sizing L/D at the cruise and loiter lift coefficients (VSPAERO's
   inviscid induced drag gets Kroo's viscous term, k + 0.38·CD0).
3. **Collisions and group**: no CAD collisions, and MTOW inside the DoD group limit.
4. **Energy reserve** at least 15 % (installed battery margin for electric, fuel reserve for hybrid).
5. **As-built agreement**: for a kit-built design, the as-built mass within ±3 % of the sized MTOW, with the landing
   gear taken off both sides. A design without a kit is "not gated". When a kit has no self-consistent mass (sizing
   and kit keep swapping between two states), the gap is shown as a warning. If such a kit is heavier than sized,
   the stall speed, hand-launch limits, kit cap and reserve are re-checked at the built mass, and a broken limit
   fails the gate.

A failed gate sends the design back to sizing with adjusted knobs (aspect ratio, fuselage length, tail volumes,
reserve), up to 8 iterations. The reserve knob may only go up.

### VSPAERO drag correction

When the L/D gate fails low because VSPAERO finds more zero-lift drag (CD0) than sizing's drag build-up, none of the
knobs above can fix it. The critic then books the gap as a measured correction: a drag area in m²
(`cd0_correction_area_m2`), equal to (VSPAERO CD0 − sizing CD0) × wing area, and the aircraft is re-sized with it.
Sizing adds it as area / wing area, so it rescales as the wing changes, and the wing, battery or fuel and mass all
respond. It is measured, never proposed by the LLM.

- **Refusal.** If VSPAERO's CD0 is more than 2× sizing's build-up, nothing is applied and the gate says "VSPAERO's
  zero-lift drag is N× sizing's; check the geometry": a gap that large points at a broken geometry, not at drag
  sizing missed. Other failing gates still get their moves.
- **Step limit.** The correction moves by at most one build-up's worth of drag area per iteration, either way, so a
  large gap is closed over several iterations and an overshoot can be taken back.
- **Pinned powertrain.** On `auto` propulsion, once a correction is booked the run keeps the powertrain it was
  measured on (a hybrid's generator pod should not penalise the electric attempt). A reopened run keeps it too.
- **Visible.** The critic iterations show the move with the source "measured"; the Sizing tab adds "Zero-lift drag
  CD0: build-up … + VSPAERO correction … = …"; the L/D gate detail says the sizing includes the correction; the run
  warns "Re-sized on VSPAERO's parasite drag".
- A designer's change (Edit and re-run, a chat proposal) drops the correction, so the next run measures it again.
  Designs whose L/D gate already passes are unchanged.

**The figures of this example are out of date since 2026-12-20**, when payload placement was merged: sizing now flies
the pod the payload needs, so VSPAERO's L/D is within 4 % and no correction is booked (Docker, master of 2026-12-22,
1 kg payload, SITL off). The mission no longer converges either: 9.05 kg sized, 9.12 kg as built, over the 9.07 kg
Group 1 limit. The text and picture below show what the correction did then.

The open case it was built for is a G1 mission at 4 h on auto propulsion, which sizes as a series hybrid. Its 326 mm
generator-and-fuel pod gives VSPAERO a CD0 of 0.0266 against sizing's 0.0165, and before the correction it stopped at
the L/D gate (−22 %). With it, it converged in 2 critic iterations: a correction of 0.00666 m² (+0.0100 CD0 on a 0.666 m²
wing), MTOW 8.33 kg (Group 1), four gates passed (the as-built gate is not gated: no kit) and SITL passed. Figures from the Docker run recorded in
[docs/superpowers/plans/2026-12-15-vspaero-drag-correction-notes.md](docs/superpowers/plans/2026-12-15-vspaero-drag-correction-notes.md);
the design is in
[docs/superpowers/specs/2026-12-15-vspaero-drag-correction-design.md](docs/superpowers/specs/2026-12-15-vspaero-drag-correction-design.md).

![The Critic tab of the G1 4 h hybrid, with the measured VSPAERO drag correction](docs/images/ui-drag-correction.png)

*The G1 4 h hybrid re-run for this README on master in the web form (Docker, Full depth): the warning "Re-sized on
VSPAERO's parasite drag", the gates passing (L/D 15.4 against 15.3 at cruise), and iteration 1's measured move
`cd0_correction_area_m2 0 -> 0.00666 (measured: VSPAERO CD0 0.0266 vs sizing 0.0165)`. It sizes 8.33 kg as a
series hybrid and passes SITL, the same figures as the notes.*

## Building the laser-cut kit

No reference design gets a kit at present (see "What it will and won't design"): the kit code builds the flat-sided
pod on wheels, kept as an internal test kit; the hand-launched EPP pusher's flat pod is refused its kit for now. That pod gets a laser-cut internal structure: plywood ribs, formers, crutch and wing-mount plates cut from sheet, with stock carbon tubes for the spars and booms. Everything is in `kit/` inside the
run folder:

- `kit/sheets/<stock>-<n>.dxf`: one file per sheet, in millimetres, with parts nested on the bed. Layers are
  `CUT_OUTER` (outlines), `CUT_INNER` (holes and slots) and `ENGRAVE` (labels). Outlines are kerf-compensated, so
  slots press-fit.
- `kit/build_sheet.md`: the parts, the tubes to cut, glued joins, covering, wing stiffness checks and the kit mass,
  including the carbon overwrap lay-up for the centreline joint.
- `kit/parts.csv`: the parts list.

![Laser-cut sheet layout of a V-tail pusher kit](docs/images/laser-kit-sheet-birch-ply-3mm.png)

*One 3 mm birch ply sheet of a V-tail pusher kit as written to DXF, from before the round kit was retired: red is the
outer cut, blue the holes and slots. No reference design produces a kit at present.*

**Sizing closes on the kit.** The kit's own mass replaces sizing's structure estimate, and sizing repeats until the
two agree. The CAD then re-runs once if the kit or pod moved by more than 0.5 % of MTOW or 0.5 mm. The report's
"As built: sized vs built" section and gate 5 show how close sized and built mass ended up. A design that grows past
Group 1 on the way closes on the round pod instead, without a kit.

**The gust case.** The wing's up-gust load factor is the CS-VLA 341 (Pratt) figure at V_C and V_Cmax, capped at
1.25 (V/V_S)², the most the wing can lift with a 25 % dynamic overshoot (CS-22 22.341(b), NACA Report 997). These wings
are so lightly loaded that the uncapped gust would need about three times their maximum lift. The down gust, 2 − n by
Pratt, is capped the same way by the wing's negative maximum lift: no more negative than 1.25 × (−0.8) q / (W/S), with
CS-22 22.331(d)(1)'s −0.8 for the maximum negative lift coefficient. The report gives both gusts before and after the
cap. The tail gust loads (CS-VLA 425 and 443) are checked against each tail's manoeuvre load.

The aileron's pitching-moment increment about the quarter chord is in the wing's torsion (CS-VLA 349(b); CS-VLA 455
gives the throws: the full throw at V_A, a third of it at V_D), and the tail's manoeuvre load takes a third of the throw
at V_D as well.

**What a kit is not checked for.** Cruise-speed torsion and landing loads (gear attachment, battery retention) are not
checked, and every kit says so. Kits above the Group 2 line are not enabled.

To change the bed, kerf, sheet and tube stock or the structural allowables, use the **Laser kit settings** tab under
**Advanced** in the classic form or the **Laser kit settings** section of the new UI's mission sheet, or pass
`--fabrication PATH` (a `FabricationSettings` JSON) on the command line. A Group 3 design, or one where no stock tube
passes the checks or a part does not fit the bed, gets no kit; the run falls back to the model estimate and the report
says why.

## Cost estimate

Every run with a parts list also writes `cost.json` and shows a **Cost estimate** in the report, the PDF and the
Components tab. It gives a low-high USD range per line, subtotals, an air-vehicle total and a separate ground kit
(the datalink ground unit; the RC transmitter is not priced). The basis is one aircraft at retail prices, without
shipping, tax, labour, tooling, certification or spares.

Prices come from dated, sourced rows in `data/prices/*.csv` (each row has a source URL, retrieval date and VAT basis).
They are never fetched at run time. A named product takes the min-max of its own rows. Other items take the range of
two to four comparable products, widened by 25 % when there are fewer than three. Wire and connectors are bought in
whole spools and packs, and the airframe is priced from the kit's sheets, tubes and strips. Anything without a sourced
price says "no estimate" and is counted; a run without a kit says "excludes airframe". The method is checked by hand
in `docs/research/2026-12-02-g1-cost-worked-example.md`.

Rows go stale. `python -m src.tools.cost.price_list --check [--max-age-days N] [--network]` lists stale, unpriced and
(with `--network`) dead-URL rows. It never rewrites a price.

## Command line

```bash
docker compose run --rm isr-forge python -m src.main \
  "Design a runway-independent Group 2 VTOL ISR drone with a 3.5 kg EO/IR gimbal, 6-hour endurance, and 80 km datalink radius"

docker compose run --rm isr-forge python -m src.main --spec requirements.json --no-sitl
```

A free-text request needs an LLM key; `--spec` does not. `--spec` accepts an optional top-level `"assumptions"`
object next to the requirements. Give only the values you want to change; unknown names and out-of-range values are
rejected.

```json
{
  "mission_name": "Group 2 VTOL ISR",
  "...": "other OperationalRequirements fields",
  "assumptions": {"liion_specific_energy_wh_kg": 250, "fuel_reserve_fraction": 0.15}
}
```

| Option | Meaning |
|---|---|
| `--spec FILE` | `OperationalRequirements` JSON instead of a description (no LLM needed) |
| `--fabrication FILE` | `FabricationSettings` JSON for the laser-cut kit (defaults when omitted) |
| `--no-aero` / `--no-sitl` | skip OpenVSP and CAD (and therefore SITL) / skip only the SITL flight test |
| `--max-iterations N` | critic loop cap, 0-50 (default 8) |
| `--outputs DIR`, `--db PATH`, `--quiet` | run folders root, COTS catalogue path, less output |

After a non-converged run the CLI also prints the options that would close the design (the same explorer as the web
form). Exit codes: `0` converged, `1` not converged or SITL failed, `2` clarification needed, `3` error. An FPV spec
is refused with a message saying FPV is not in the CLI yet.

## Web API (new UI, in progress)

A new web UI is being built to replace the Streamlit form: a React front end over a thin FastAPI back end that calls
the same engine. The design is in
[docs/superpowers/specs/2026-12-15-web-ui-design.md](docs/superpowers/specs/2026-12-15-web-ui-design.md). Phase 1, the
API, and the setup, designing, results, history and design chat screens are merged, with exploring, re-runs and the kit
settings. The Streamlit app stays until the new UI is ready to replace it.

`docker compose up web` serves the page and the API together on http://localhost:8090, with full depth and the simulated
flight. To run the API on the host:

```bash
.venv/bin/pip install -c requirements.lock -e '.[physics,agent,ui,report,api]'
.venv/bin/python -m src.api.server            # http://127.0.0.1:8090 (--host, --port to change)
```

The `api` extra adds FastAPI and uvicorn. On the host the API runs quick checks only, like the Streamlit form;
`GET /api/meta` says whether full depth (OpenVSP) and SITL are available. To serve the page from the same process on the
host, build it (`cd web && npm ci && npm run build`) and set `ISR_FORGE_WEB_DIR=web/dist`; the Docker image sets it to
its own copy. The page is sent with a content security policy that allows only this server's own files.

| Endpoint | What it does |
|---|---|
| `GET /api/meta` | the active LLM (or why none is available), whether OpenVSP/CAD and SITL are available, and the depths on offer |
| `GET /api/schema` | the mission fields with labels, units, bounds and choices; the default assumptions and kit settings |
| `GET /api/references`, `GET /api/references/{id}/image` | the seven reference designs and their pictures |
| `POST /api/parse` | a description (up to 2,000 characters, 20 calls a minute) → the fields it states, or a clarification question; needs an LLM key and starts no run |
| `POST /api/runs` | start a run from the mission sheet at a depth (`quick`, `full_no_flight`, `full`) → a job id |
| `GET /api/jobs/{job_id}/events` | Server-Sent Events: the progress steps and stage files as they land, then `done` with the run id (or an error) |
| `GET /api/runs` | the history from the run folders, newest first, 50 per page; it survives restarts |
| `GET /api/runs/{run_id}` | the run as JSON: the display rows the results view shows, plus raw arrays for charts |
| `POST /api/runs/{run_id}/chat` | one design chat turn (question, checked what-ifs, optional proposal), saved with the run; needs an LLM key |
| `POST /api/runs/{run_id}/explore` | what would make a design that works lighter, saved as `explore.json`; one at a time for the whole server (409 while one runs) |
| `POST /api/runs/{run_id}/rerun/draft` | the mission sheet and kit settings of a run, ready to edit; for an option or a chat proposal, also its review |
| `POST /api/runs/{run_id}/rerun/review` | an edited sheet → the old and new values and the change to run, or every problem with it (422); starts nothing |
| `POST /api/runs/{run_id}/rerun` | run the reviewed change with the reviewed kit settings → a job id |
| `GET /api/runs/{run_id}/files/{path}`, `GET /api/runs/{run_id}/viewer` | a run file, and the 3D viewer for a sandboxed iframe |

One design worker runs the designs one at a time (OpenVSP and SITL are one per process), with at most 5 waiting.
The server listens on 127.0.0.1 and accepts only `127.0.0.1` and `localhost` as hosts (`ISR_FORGE_ALLOWED_HOSTS` to
change), refuses state-changing requests from another origin, and returns user and LLM text verbatim. Run folders
and the catalogue come from `ISR_FORGE_OUTPUTS` and `ISR_FORGE_DB` (defaults `outputs/` and the usual catalogue).

### Explore, edit and re-run, and kit settings

On a design that works, **Explore alternatives** checks what would make it lighter and saves the answer to the run
folder. **Edit and re-run** reopens the mission sheet with that run's values, marks what you change, and lists old → new
before anything runs; chat proposals and explore options open the same review. The laser kit settings are a section of
the mission sheet.

1. **Explore alternatives** is on the Overview tab, under the verdict, and also a button in the design chat's column. It
   checks sizing and the parts list only, and can take a few minutes. One check runs at a time for the whole server. You
   may leave the page: the check goes on, and its answer is there when you open the run again. Its time is limited, so
   while a design is running it may mark some changes "not checked (ran out of time)"; explore again when the design has
   finished. Exploring again replaces the saved answer.
2. A run that did not close lists the changes that would close it instead. **Select** on any option opens its review.
3. **Edit and re-run** needs a finished design. Change the sheet, then press **Review changes**. If something is wrong,
   every problem is listed at once and marked at its field.
4. **Review the change** lists each old and new value, the depth and which kit settings are used. **Re-run** starts a new
   run linked to the original, which stays as it is. **Edit the values** goes back to the sheet; **Cancel** drops the edits.
5. A re-run is as thorough as the original. If this machine cannot run that depth (a full design outside Docker), the
   review says so and **Re-run** is off. For an older run that does not record its depth, the mission
   sheet shows the depth choices.
6. **Laser kit settings** apply to a new design or a re-run. A re-run starts from the original's settings; an older run
   that does not record them starts from the defaults, and the review says so. The same goes for the design
   assumptions. Settings too large for the form (over 100 tubes, for example) can't be edited, but a re-run keeps them.

Exploring, options and re-runs need no LLM key. Only the design chat does, and without a key its suggestions are off and
say why. What a re-run cannot change is listed under "Designer in the loop".

### Web UI (development)

Needs Node 22.12+ (`web/package.json` `engines`).

```bash
.venv/bin/python -m src.api.server     # API on http://127.0.0.1:8090
cd web && npm ci && npm run dev        # UI on http://127.0.0.1:5173 (proxies /api; ISR_FORGE_API to change)
```

The Setup screen works (references, mission sheet, description parsing, Design aircraft). The Designing screen
streams the run (steps, stage cards, technical log), survives reloads and dropped connections, and lists unfinished
runs under "Running now". When a design finishes, the Results screen shows the overview (verdict, key numbers, a
built-in 3D view with X-ray and flight replay, design checks, flight test, mass and cost) and the Sizing, Components,
Aero & CAD, 3D, Flight test, Critic, Report and Files tabs, with every file and the whole run as a zip. Earlier runs
open from the left rail (every run on disk, 50 at a time, each with where it came from), even after a restart, and
behave like the live run. The results dock holds the run's design chat: ask a follow-up and the assistant checks
what-ifs with sizing + catalog before it answers; the chat is saved to the run folder in the same `design_chat.json`
the Streamlit app writes (each UI adds its turns to what is already saved, so neither erases the other's; only two
questions saved in the same instant can lose one, the last writer's). `cd web && npm test` runs the front-end tests.

Known behaviour: Watch keeps the draft. After watching a run from "Running now", the sheet stays read-only with your
draft in it; once that run ends, "Back to the mission sheet" brings the draft back to edit (New design clears it).

To try a slow or failing run by hand, start the API with a dev runner: `ISR_FORGE_SLOW_RUN_DELAY_S=15
.venv/bin/python -m src.api.server --design-runner scripts.dev_runners:slow_run` (or `scripts.dev_runners:failing_run`).
To see the Results screen with every stage on the host, replay a saved full-depth run with
`ISR_FORGE_REPLAY_RUN_DIR=outputs/<run> .venv/bin/python -m src.api.server --design-runner scripts.dev_runners:replay_run`:
Design aircraft then copies that folder as a new run instead of designing.

## What a run produces

Each run writes `outputs/<UTC timestamp>-<mission>/`:

| File | Contents |
|---|---|
| `design_report.md` | requirements and assumptions, critic gates and iterations, sizing, energy budget, parts and cost, VSPAERO results, the stability section (every flight-model derivative with its source, AVL's pitch trim travel and natural motions, the roll gain sensitivity), CAD and inertia, as built vs sized, SITL results, warnings |
| `avl/` | the AVL run: its input files (`design.avl`, `design.mass`, the airfoils), its stability-derivative listings for the three trims and its output (`avl_stdout.txt`) |
| `design_report.pdf` | the same report typeset, with figures: a three-view of the packed aircraft, the mission power profile, the drag polars and the SITL roll/pitch responses. A missing or failed figure is left out; if the PDF cannot be written, the run logs why and keeps the Markdown report. |
| `bom.json`, `cost.json` | selected COTS parts and the cost estimate |
| `oml.step`, `oml.vsp3`, `assembly.step` | outer mould line, and the internal structure with packed components |
| `viewer_model.json`, `viewer.html` | the display mesh and CG, and the self-contained 3D viewer with the SITL flight inlined |
| `kit/sheets/*.dxf`, `kit/build_sheet.md`, `kit/parts.csv` | the laser-cut kit (Group 1-2 designs) |
| `ardupilot.param` | ArduPlane / QuadPlane parameters flown in SITL |
| `sitl_report.json` | take-off, transition and roll/pitch step telemetry and metrics |
| `critic_log.json`, `run_summary.json` | every critic pass and the final status |
| `requirements.json`, `sizing.json`, `aero.json`, `cad.json`, `fcs.json` | stage outputs |
| `assumptions.json` | the design assumptions the run used |
| `fabrication.json` | the laser kit settings the run used |
| `options.json` | explorer options with their results (when the explorer ran) |
| `explore.json` | the alternatives found by **Explore alternatives** in the new web UI (the classic form keeps its own in the session) |
| `design_chat.json` | the design chat (once you chat in the web form) |
| `origin.json` | where a run started through the web API came from (form, description or re-run) and its parent run |

`run_summary.json` also records what reopening a run needs: the final overrides, the explorer's mode when it ran and,
after a drag correction, the pinned powertrain.

**Download all files (.zip)** in the Files tab exports the whole run as `<run id>.zip`, plus `design.json`: a
versioned record (`"format": "isr-forge-design"`, `"format_version": 1`) of everything the results view shows. It is
built when you download and exists only inside the zip.

## Known limitations

- **Group 3 is experimental**, and the Group 3 reference does not converge (L/D gate). See "What it will and won't
  design".
- **The drag correction is one-sided.** It closes a gap where VSPAERO's zero-lift drag is higher than sizing's. A
  VSPAERO L/D above sizing's (the G3 case) or an induced-drag gap is not corrected.
- **Kit load cases are incomplete**: cruise-speed torsion, tail gust and landing loads are not checked.
- **No reference design gets a laser-cut kit.** The kit code builds the flat pod on wheels, kept as an internal
  test kit since Group 1 has no wheels (the user's decision of 2026-12-30). The hand-launched EPP pusher sizes onto a
  flat pod with a pointed nose (2026-12-31), but its kit is refused: its boom-end motor strikes before the belly pad at
  5° nose-up. Other hand-launched designs, quadplanes, designs with an internal payload and anything past Group 1 have
  a round pod and get no kit (2026-12-29). All of them are sized on the model estimate, checked and flown in
  simulation. A ready kit for the hand-launched EPP pusher is the work in progress.
- **FPV quads** are sizing and parts list only, 7-inch only, and pipeline only.
- The COTS catalogue is representative, not vendor-verified. A Custom payload is matched to the next generic class up
  for the parts list; the design is still sized at your stated mass and power, and the run says so.
- VSPAERO's vortex-lattice drag omits lift-rotor and nacelle drag, so quadplane L/D reads optimistic.
- The design wind is a steady headwind on ingress and egress only; loiter and climb ignore it, and gusts are not
  modelled. Hot-and-high settings (take-off altitude, ISA offset) set hover, VTOL and stall density; SITL still flies
  a standard day.
- **Stability and control from AVL.** One AVL run after the CAD stage (Docker only) gives the flight model its roll
  and yaw rate and cross derivatives (Cl_p, Cl_r, Cn_p, Cn_r, adverse yaw, side force terms, CL_q, Cm_q), which the
  ArduPilot roll and pitch gains use, a pitch trim note at cruise, 1.1 V_S and CL_max, and the natural motions beside
  MIL-F-8785C's levels (written for piloted aircraft: information, not a gate). The neutral point, lift slope and
  control powers stay VSPAERO's with the handbook pod terms: AVL is no better authority on the pod. A trim needing
  more pitch travel than the controls give refuses the kit. Outside Docker the derivatives are formula estimates and
  the report says so. AVL sees no viscous losses, propeller slipstream, stall or pod effect on the wing.
- SITL perturbs roll and pitch only: ±30 % aileron/elevator power and damping, ±20 % inertia, and both static-margin
  limits. Yaw and the VTOL rotors are not perturbed, and the VTOL transition is checked on the nominal flight only.

## Development

```bash
python3.11 -m venv .venv && .venv/bin/pip install -c requirements.lock -e '.[physics,agent,ui,dev,report,api]'   # everything but OpenVSP/ArduPilot, at the image's versions
.venv/bin/python -m pytest -q                                                   # OpenVSP/SITL tests skip on the host
docker run --rm --init -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider   # full suite
```

On the host, `streamlit run src/ui/app.py` runs the web form with sizing and the parts list only; aerodynamics, CAD
and SITL need the Docker image.

**AeroSandbox and NeuralFoil versions.** Sizing's airfoil polars come from NeuralFoil through AeroSandbox, and its
balance estimate and cross-checks from AeroSandbox's own methods, so their versions change the designs. Both are pinned
(`pyproject.toml`, `requirements.lock`): AeroSandbox 4.6.1, published on 2026-12-28 as the fifth release in four days
(4.3.0 to 4.6.1, from 2026-12-24), and NeuralFoil 0.4.9. Results change between versions: from 4.2.10 / 0.3.3, g1's
plain sizing moved -0.44 % in mass and AeroBuildup's drag -8 % (the AeroSandbox study,
`docs/research/2026-12-28-aerosandbox-in-loop-check.md`, section 7). An upgrade is a deliberate change that re-baselines
the fixtures and goldens; `tests/test_neuralfoil_pins.py` fails first when one slips in. In the Docker image the BLAS
runs one thread a process (`OPENBLAS_NUM_THREADS=1`): with a thread per host CPU, AeroSandbox's vortex lattice ran
10-50 times slower there.

**Propeller tables.** Propulsion matching reads each catalogue propeller's thrust and power from a table built by the
blade-element model (a few seconds per propeller, about six minutes for the whole catalogue). Tables are built on
first use and cached as JSON in `.cache/prop_tables/`, or the folder named by `PROP_TABLE_CACHE_DIR`. Warm the cache
once so the first design run is not slow:

```bash
.venv/bin/python -m src.tools.propulsion.prop_tables --warm
```

The Docker image builds its tables at build time into `/opt/prop_tables`, outside the mounted folders, so they always
match the image's code. Changing the propeller model or its grid changes the cache key, so stale tables are rebuilt,
never reused.

**Worktrees.** Feature branches are worked on in git worktrees under `.worktrees/` in the repository root
(`git worktree add -b <branch> .worktrees/<name> master`). The folder is git-ignored and should also stay out of the
Docker build context (`.dockerignore`). Each worktree has its own `outputs/`.

The agent tests use a scripted LLM (no network, no cost). The OpenRouter adapter is tested through the real `openai`
SDK against a mock HTTP transport. `ISR_FORGE_LIVE_LLM=1` plus an API key runs the end-to-end test against the
configured provider and model.

## License

ISR-Forge is released under the [MIT license](LICENSE): use, copy, change and redistribute it for any purpose, as
long as the copyright notice and license text stay with every copy or substantial portion of it.

Third-party components keep their own licenses. The 3D viewer bundles three.js (MIT, see
`src/viewer/vendor/LICENSE`). The Docker image builds OpenVSP (NASA Open Source Agreement 1.3), ArduPilot (GPL-3.0)
and JSBSim (LGPL-2.1) from their sources; they are not part of this repository, and redistributing the image means
following their terms.

### Attributions

- **AVL** (Athena Vortex Lattice) 3.52, by Mark Drela and Harold Youngren, MIT, released under the GNU General Public
  License, version 2 or (at your option) any later version: <https://web.mit.edu/drela/Public/web/avl/>. The Docker
  image contains this GPL program, built from its unmodified source (the tarball `avl3.52.tgz`, checked against the
  SHA-256 in the Dockerfile), plus a stub for its plot library: `docker/avl/Xwin2_null.c` replaces the plot library's
  X11 back-end with functions that do nothing, so AVL builds without X11; ISR-Forge never plots. The image keeps the
  source tarball, the stub, the full text of the GNU GPL v2 (`COPYING-GPL-2.txt`, from the base image's Ubuntu
  `base-files` package, checked against a SHA-256 in the Dockerfile) beside AVL's own licence notice
  (`AVL-GPL-NOTICE.txt`), and its plot library's LGPL text in `/opt/avl/`, so anyone who receives the image also has
  the licence and the source it was built from. Neither AVL's source nor its binary is part of this
  repository.
