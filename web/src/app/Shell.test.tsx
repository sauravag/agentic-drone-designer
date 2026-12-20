import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { ActiveJob, Meta, RunRequestBody } from "../api/types";
import { CONNECTING_TEXT } from "../progress/DesigningView";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import { fakeFetch, type FakeCall, type FakeRoutes } from "../test/fakeFetch";
import { ControlledSse } from "../test/fakeStream";
import { META_DOCKER, META_HOST, parseResponse, RAW_JOB_EVENTS, REFERENCES, RUN_PAGE, SCHEMA, sseBody }
  from "../test/fixtures";
import { ALREADY_STARTING_MESSAGE } from "../run/useStartRun";
import {
  DESIGNING_COMPOSER_REASON, DESIGNING_SHEET_REASON, ENDED_COMPOSER_REASON, ENDED_SHEET_REASON, RESUMED_SHEET_REASON,
  Shell,
} from "./Shell";

const ENDURANCE = "Endurance (h)";
const RANGE = "Range: radius from base (km)";
const JOBS_PATH = "/api/jobs";
const HISTORY_PATH = "/api/runs?page=1";
const HISTORY: FakeRoutes = {
  [`GET ${HISTORY_PATH}`]: { status: 200, json: RUN_PAGE },
  [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [] } },
};
const EVENTS_J1 = "/api/jobs/j1/events";
/** j1 is accepted and its stream replays the whole fixture run, ending on "done". */
const STARTED: FakeRoutes = {
  "POST /api/runs": { status: 202, json: { job_id: "j1", clarification: null } },
  [`GET ${EVENTS_J1}`]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) },
};
const FINISHED = "Design finished: Works";
const FIX_ONE = "Fix 1 field on the sheet first.";

beforeEach(() => {
  // jsdom has no layout, so it has no scrollIntoView; the thread calls it for each new entry.
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderShell(meta: Meta, routes: FakeRoutes) {
  const { calls } = fakeFetch({ ...HISTORY, ...routes });
  const user = userEvent.setup();
  render(<Shell meta={meta} schema={SCHEMA} references={REFERENCES} />);
  return { calls, user };
}

const sheet = (): HTMLElement => screen.getByRole("complementary", { name: "Mission sheet" });
const log = (): HTMLElement => screen.getByRole("log", { name: "Conversation" });
const sheetDesign = (): HTMLElement => within(sheet()).getByRole("button", { name: "Design aircraft" });
const sheetToggle = (): HTMLElement => within(sheet()).getByRole("button", { name: "Fields" });
// The sheet has a <header> too, so the top bar is found from its heading, the mission name.
const topBar = (): HTMLElement => screen.getByRole("heading", { level: 1 }).closest("header") as HTMLElement;
const rowOf = (label: string): HTMLElement => screen.getByLabelText(label).closest(".sheet-row") as HTMLElement;
const finishedHeading = (): Promise<HTMLElement> => screen.findByRole("heading", { name: FINISHED });
const designingHeading = (): Promise<HTMLElement> => screen.findByRole("heading", { name: "Designing" });
const runBody = (calls: FakeCall[]): RunRequestBody =>
  calls.find((c) => c.method === "POST" && c.path === "/api/runs")!.body as RunRequestBody;

/** j1 is accepted and its stream stays open: the test pushes events into `sse`. */
function streaming(sse: ControlledSse): FakeRoutes {
  return { ...STARTED, [`GET ${EVENTS_J1}`]: { response: () => sse.response() } };
}

/** Pushes the fixture events with these seqs into an open stream and lets the page apply them. */
async function pushEvents(sse: ControlledSse, from: number, to: number): Promise<void> {
  await act(async () => {
    sse.push(sseBody(RAW_JOB_EVENTS.filter((e) => e.seq >= from && e.seq <= to)));
  });
}

/** Holds every answer for `path` until the returned release is called, so that call stays in flight. */
function holdRoute(path: string): () => void {
  let release = (): void => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const routed = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (input === path) await gate;
    return routed(input, init);
  });
  return () => release();
}

const SIX_HOURS = parseResponse({
  fields: { endurance_hours: 6 }, chips: [{ field: "endurance_hours", label: "Endurance", text: "6 h" }],
});

async function setField(user: ReturnType<typeof userEvent.setup>, label: string, text: string): Promise<void> {
  const input = screen.getByLabelText(label);
  await user.clear(input);
  await user.type(input, text);
  await user.tab();
}

test("pick a reference, edit by hand, undo, then design: the run carries the sheet values", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);

  await user.click(screen.getByRole("button", { name: REFERENCES[1]!.name }));
  // Every sheet field now says "reference"; only the assumption rows (not part of a reference) stay "default".
  const fieldRows = [...sheet().querySelectorAll(".sheet-row")].filter((row) => row.querySelector("[id^='field-']"));
  expect(fieldRows).toHaveLength(Object.keys(SCHEMA.defaults).length);
  for (const row of fieldRows) expect(within(row as HTMLElement).getByText("reference")).toBeInTheDocument();
  await setField(user, ENDURANCE, "9");
  expect(within(rowOf(ENDURANCE)).getByText("edited")).toBeInTheDocument();
  await user.click(within(log()).getByRole("button", { name: `Undo: put back ${ENDURANCE}` }));
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("3.0");
  await user.click(sheetDesign());

  const body = runBody(calls);
  expect(body).toMatchObject({ depth: "quick", source: "form", parse_notes: [] });
  expect(body.requirements).toMatchObject(REFERENCES[1]!.requirements);
  expect(await finishedHeading()).toBeInTheDocument();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText("Draft")).not.toBeInTheDocument();
});

test("describe, then edit a chat field by hand: the run sends only the notes that still hold", async () => {
  const parsed = parseResponse({
    fields: { combat_radius_km: 40, endurance_hours: 6 },
    chips: [{ field: "combat_radius_km", label: "Range", text: "40 km" }],
    notes: ["Read from the request: radius, endurance.", "Mission radius taken as half the stated total range (80 km).",
      "Cruise speed not stated: assumed 18 m/s."],
    note_fields: [[], ["combat_radius_km"], ["cruise_speed_ms"]],
  });
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: parsed }, ...STARTED });

  await user.type(screen.getByLabelText("Describe the mission"), "Watch the coast for 6 hours, 80 km round trip{Enter}");
  expect(await within(rowOf(RANGE)).findByText("from chat")).toBeInTheDocument();
  await setField(user, RANGE, "50");
  await user.click(sheetDesign());

  const body = runBody(calls);
  expect(body.parse_notes).toEqual(["Read from the request: radius, endurance."]);
  expect(body.source).toBe("description");
  expect(body.depth).toBe("full");
  expect(body.requirements).toMatchObject({ combat_radius_km: 50, endurance_hours: 6 });
});

test("the composer caps text at the schema's limit and shows a preview without filling the sheet", async () => {
  const parsed = parseResponse({
    fields: { endurance_hours: 6 }, chips: [{ field: "endurance_hours", label: "Endurance", text: "6 h" }],
  });
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: parsed } });

  expect(screen.getByText(`0 / ${SCHEMA.limits.description_max_chars}`)).toBeInTheDocument();
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station");
  await user.click(screen.getByRole("button", { name: "Preview" }));

  expect(await screen.findByText("Endurance: 6 h")).toBeInTheDocument();
  expect(screen.getByText("Send to fill the sheet.")).toBeInTheDocument();
  expect(within(rowOf(ENDURANCE)).getByText("default")).toBeInTheDocument();
  expect(calls.filter((c) => c.path === "/api/parse")).toHaveLength(1);
});

test("no LLM: the sheet and Design aircraft still work", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);

  expect(screen.getByLabelText("Describe the mission")).toBeDisabled();
  expect(screen.getByText(/No LLM key is set\. See “Choosing the LLM” in the README\./)).toBeInTheDocument();
  await user.click(sheetDesign());

  const body = runBody(calls);
  expect(body).toEqual({ requirements: SCHEMA.defaults, depth: "quick", parse_notes: [], source: "form" });
  expect(await finishedHeading()).toBeInTheDocument();
});

test("an invalid field disables Design aircraft with the reason", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);

  await setField(user, ENDURANCE, "999");

  const designs = screen.getAllByRole("button", { name: "Design aircraft" });
  expect(designs).toHaveLength(2);
  for (const design of designs) {
    expect(design).toHaveAttribute("aria-disabled", "true");
    expect(design).toHaveAccessibleDescription(FIX_ONE);
  }
  await user.click(designs[0]!);
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  expect(screen.getByLabelText(ENDURANCE)).toHaveFocus();
});

test("an invalid assumption blocks Design aircraft too", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  const label = SCHEMA.assumptions.groups[0]!.fields[0]!.label;

  await user.click(screen.getByText("Design assumptions", { exact: false }));
  await setField(user, label, "-5");

  expect(sheetDesign()).toHaveAttribute("aria-disabled", "true");
  expect(sheetDesign()).toHaveAccessibleDescription(FIX_ONE);
});

test("pressing a blocked Design while the sheet is collapsed opens the sheet at the first problem", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await setField(user, ENDURANCE, "999");
  await user.click(sheetToggle());
  expect(screen.queryByLabelText(ENDURANCE)).not.toBeInTheDocument();

  await user.click(within(topBar()).getByRole("button", { name: "Design aircraft" }));

  expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(screen.getByLabelText(ENDURANCE)).toHaveFocus());
});

test("a 422 on start lists the field errors in the thread", async () => {
  const { user } = renderShell(META_HOST, {
    "POST /api/runs": { status: 422, json: { error: "invalid", message: "The request is not valid.",
      field_errors: [`${ENDURANCE}: Input should be less than or equal to 48`, "request: Field required"] } },
  });

  await user.click(sheetDesign());

  const thread = log();
  expect(await within(thread).findByText("The request is not valid.")).toBeInTheDocument();
  expect(within(thread).getByText("request: Field required")).toBeInTheDocument();
  // Every field error is listed in the thread; one that names a sheet field is also marked on that field.
  expect(within(thread).getByText(`${ENDURANCE}: Input should be less than or equal to 48`)).toBeInTheDocument();
  // Announced once, by the thread's log; on the field it is the input's description, not a second alert.
  expect(screen.getByLabelText(ENDURANCE)).toHaveAccessibleDescription(/Input should be less than or equal to 48/);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  // The field's server error goes once the field changes.
  await setField(user, ENDURANCE, "4");
  expect(screen.getByLabelText(ENDURANCE)).not.toHaveAccessibleDescription(/Input should be/);
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
});

test("an FPV clarification on start lands in the thread as a question", async () => {
  const question = "ISR-Forge designs fixed-wing aircraft and quadplanes, not FPV quads. Which do you want?";
  const { user } = renderShell(META_HOST, { "POST /api/runs": { status: 200, json: { job_id: null,
    clarification: question } } });

  await user.click(sheetDesign());

  expect(await within(log()).findByText(question)).toBeInTheDocument();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("New design clears the thread and puts the defaults back", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await user.click(screen.getByRole("button", { name: REFERENCES[2]!.name }));
  await user.click(sheetDesign());
  await finishedHeading();

  await user.click(screen.getByRole("button", { name: "New design" }));

  expect(screen.queryByRole("heading", { name: FINISHED })).not.toBeInTheDocument();
  expect(within(log()).queryByText(/Started from/)).not.toBeInTheDocument();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.0");
  expect(within(rowOf(ENDURANCE)).getByText("default")).toBeInTheDocument();
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("Start from defaults posts its note and resets a reference", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await user.click(screen.getByRole("button", { name: REFERENCES[2]!.name }));

  await user.click(screen.getByRole("button", { name: "Start from defaults" }));

  expect(within(log()).getByText("Started from the defaults.")).toBeInTheDocument();
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.0");
});

test("the chosen depth starts at the most thorough one and the run uses the depth picked", async () => {
  const { calls, user } = renderShell(META_DOCKER, STARTED);
  expect(screen.getByRole("radio", { name: META_DOCKER.depths[2]!.label })).toBeChecked();

  await user.click(screen.getByRole("radio", { name: META_DOCKER.depths[0]!.label }));
  await user.click(sheetDesign());

  expect(runBody(calls).depth).toBe("quick");
});

test("picking a catalogue payload brings its datasheet mass in the same edit", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  const payload = SCHEMA.payloads[0]!;

  await user.selectOptions(screen.getByRole("combobox", { name: SCHEMA.labels.payload_model! }), payload.label);
  expect(within(log()).getAllByRole("button", { name: "Undo: put back 3 fields" })).toHaveLength(1);
  await user.click(sheetDesign());

  expect(runBody(calls).requirements).toMatchObject({ payload_model: payload.value, payload_mass_kg: payload.mass_kg,
    payload_power_w: payload.power_w });
});

test("the top bar shows the mission name verbatim, the Draft pill and the theme switch", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  expect(within(topBar()).getByText(SCHEMA.defaults.mission_name as string)).toBeInTheDocument();

  await setField(user, "Mission name", "<img src=x onerror=alert(1)>");

  expect(within(topBar()).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(topBar().querySelector("img")).toBeNull();
  expect(within(topBar()).getByText("Draft")).toBeInTheDocument();
  expect(within(topBar()).getByRole("button", { name: /^Theme:/ })).toBeInTheDocument();
});

test("the rail shows the draft and earlier runs, and says when history has more", async () => {
  fakeFetch({ "GET /api/runs?page=1": { status: 200, json: { ...RUN_PAGE, has_more: true } } });
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  const rail = screen.getByRole("navigation");

  expect(await within(rail).findByText("Coast watch")).toBeInTheDocument();
  expect(within(rail).getByText(`Showing the latest ${RUN_PAGE.items.length}.`)).toBeInTheDocument();
  expect(within(rail).getByText(SCHEMA.defaults.mission_name as string)).toBeInTheDocument();
});

test("reference and defaults notes offer no Undo; only hand edits do", async () => {
  const { user } = renderShell(META_HOST, STARTED);

  await user.click(screen.getByRole("button", { name: REFERENCES[0]!.name }));
  await user.click(screen.getByRole("button", { name: "Start from defaults" }));

  expect(within(log()).getByText(/^Started from G1 electric fixed-wing \(reference\)/)).toBeInTheDocument();
  expect(within(log()).getByText("Started from the defaults.")).toBeInTheDocument();
  expect(within(log()).queryByRole("button", { name: /^Undo/ })).not.toBeInTheDocument();
});

test("Undo is refused once a later write has changed the same field", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await setField(user, ENDURANCE, "9");
  const undo = within(log()).getByRole("button", { name: `Undo: put back ${ENDURANCE}` });
  expect(undo).toBeEnabled();

  await user.click(screen.getByRole("button", { name: REFERENCES[2]!.name }));

  expect(undo).toBeDisabled();
  expect(undo).toHaveAccessibleDescription("Changed since this edit");
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("12.0");
});

test("New design during a parse cancels it, and its late answer fills nothing", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS } });
  const release = holdRoute("/api/parse");
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station{Enter}");

  await user.click(screen.getByRole("button", { name: "New design" }));
  await act(async () => {
    release();
  });

  expect(calls.find((c) => c.path === "/api/parse")!.init.signal?.aborted).toBe(true);
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.0");
  expect(sheet().querySelector(".sheet-row[data-origin='chat']")).toBeNull();
  expect(screen.queryByText(/^Understood/)).not.toBeInTheDocument();
  // The cancelled parse no longer holds the composer: its text is still there to send again.
  await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
});

test("Design waits while a parse is in flight, with the reason, and starts nothing", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS }, ...STARTED });
  const release = holdRoute("/api/parse");
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station{Enter}");

  expect(sheetDesign()).toHaveAttribute("aria-disabled", "true");
  expect(sheetDesign()).toHaveAccessibleDescription("Waiting for the description to be read…");
  await user.click(sheetDesign());
  expect(calls.some((c) => c.path === "/api/runs")).toBe(false);

  await act(async () => {
    release();
  });
  await waitFor(() => expect(sheetDesign()).not.toHaveAttribute("aria-disabled"));
  await user.click(sheetDesign());
  expect(runBody(calls).requirements).toMatchObject({ endurance_hours: 6 });
});

test("while designing, the composer says why it is off and the sheet is read-only", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS },
    ...streaming(new ControlledSse()) });
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station");
  await user.click(sheetDesign());
  await designingHeading();

  const box = screen.getByLabelText("Describe the mission");
  expect(box).toBeDisabled();
  expect(box).toHaveAccessibleDescription(DESIGNING_COMPOSER_REASON);
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  await user.type(box, "{Enter}");
  expect(calls.some((c) => c.path === "/api/parse")).toBe(false);

  await user.click(sheetToggle());
  const endurance = screen.getByLabelText(ENDURANCE);
  expect(endurance).toBeDisabled();
  expect(within(sheet()).getByText(DESIGNING_SHEET_REASON)).toBeInTheDocument();
  await user.type(endurance, "9");
  expect(endurance).toHaveValue("2.0");
});

test("after Design, focus lands on the designing heading so the start is announced", async () => {
  const { user } = renderShell(META_HOST, streaming(new ControlledSse()));

  await user.click(sheetDesign());

  const heading = await screen.findByRole("heading", { name: "Designing" });
  expect(heading).toHaveAttribute("tabindex", "-1");
  await waitFor(() => expect(heading).toHaveFocus());
});

test("after Undo, focus moves to the note's Undone in place of the button", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await setField(user, ENDURANCE, "9");

  await user.click(within(log()).getByRole("button", { name: `Undo: put back ${ENDURANCE}` }));

  expect(within(log()).getByText("Undone")).toHaveFocus();
});

test("a blank mission name shows the rail's Untitled mission placeholder in the top bar too", async () => {
  const { user } = renderShell(META_HOST, STARTED);

  await user.clear(screen.getByLabelText("Mission name"));
  await user.tab();

  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Untitled mission");
  expect(within(screen.getByRole("navigation")).getByText("Untitled mission")).toBeInTheDocument();
});

test("while a design is starting, the composer is busy and Send can't fire", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS }, ...STARTED });
  const release = holdRoute("/api/runs");
  const box = screen.getByLabelText("Describe the mission");
  await user.type(box, "Six hours on station");

  await user.click(sheetDesign());
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  await user.type(box, "{Enter}");
  expect(calls.some((c) => c.path === "/api/parse")).toBe(false);

  await act(async () => {
    release();
  });
  expect(await finishedHeading()).toBeInTheDocument();
});

test("a second Design press before a re-render never aborts the accepted start", async () => {
  const { calls } = renderShell(META_HOST, STARTED);
  const release = holdRoute("/api/runs");
  const design = sheetDesign();

  act(() => {
    design.click();
    design.click();
  });
  await act(async () => {
    release();
  });

  const posts = calls.filter((c) => c.path === "/api/runs");
  expect(posts).toHaveLength(1);
  expect(posts[0]!.init.signal?.aborted).toBe(false);
  expect(await finishedHeading()).toBeInTheDocument();
  expect(screen.queryByText(ALREADY_STARTING_MESSAGE)).not.toBeInTheDocument();
});

test("Design waiting on a Preview says so", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS }, ...STARTED });
  const release = holdRoute("/api/parse");
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station");

  await user.click(screen.getByRole("button", { name: "Preview" }));

  expect(sheetDesign()).toHaveAttribute("aria-disabled", "true");
  expect(sheetDesign()).toHaveAccessibleDescription("Waiting for the description preview…");
  await user.click(sheetDesign());
  expect(calls.some((c) => c.path === "/api/runs")).toBe(false);
  await act(async () => {
    release();
  });
});

// ---- The Designing moment, the ended panel, Running now and auto-resume ----

const FAILED_MESSAGE = "The design failed unexpectedly; details are in the server log.";
const COASTAL_J1: ActiveJob = { job_id: "j1", state: "running", run_id: null, mission_name: "Coastal patrol" };
const COASTAL_J9: ActiveJob = { job_id: "j9", state: "running", run_id: null, mission_name: "Coastal patrol" };
const RIDGE_J2: ActiveJob = { job_id: "j2", state: "running", run_id: null, mission_name: "Ridge survey" };
const callsTo = (calls: FakeCall[], path: string): FakeCall[] => calls.filter((c) => c.path === path);

test("design streams its steps and lands on Design finished", async () => {
  const sse = new ControlledSse();
  const { calls, user } = renderShell(META_DOCKER, streaming(sse));
  await user.click(sheetDesign());

  const heading = await designingHeading();
  await waitFor(() => expect(heading).toHaveFocus());
  await pushEvents(sse, 0, 2);
  expect(screen.getAllByText(/^Step 1 of 6: sizing the aircraft/).length).toBeGreaterThan(0);
  await pushEvents(sse, 3, 6);
  expect(screen.getAllByText(/^Step 2 of 6: picking parts/).length).toBeGreaterThan(0);
  await pushEvents(sse, 7, 20);

  expect(await finishedHeading()).toHaveFocus();
  expect(callsTo(calls, HISTORY_PATH)).toHaveLength(2); // mount, outcome
  expect(callsTo(calls, JOBS_PATH)).toHaveLength(3); // mount, start, outcome
  const box = screen.getByLabelText("Describe the mission");
  expect(box).toBeDisabled();
  expect(box).toHaveAccessibleDescription(ENDED_COMPOSER_REASON);
});

test("a run that fails mid-way lands on Design failed with Back to the mission sheet", async () => {
  const failure = { seq: 6, kind: "error", data: { error: "internal", message: FAILED_MESSAGE, elapsed_s: 3.5 } };
  const { user } = renderShell(META_DOCKER, { ...STARTED,
    [`GET ${EVENTS_J1}`]: { status: 200, sse: sseBody([...RAW_JOB_EVENTS.slice(0, 6), failure]) } });
  await setField(user, ENDURANCE, "9");
  await user.click(sheetDesign());

  expect(await screen.findByRole("heading", { name: "Design failed" })).toBeInTheDocument();
  expect(screen.getByText(FAILED_MESSAGE)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
  const endurance = screen.getByLabelText(ENDURANCE);
  expect(endurance).toBeEnabled();
  expect(endurance).toHaveValue("9.0");
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("composer and sheet stay locked until Back to the mission sheet", async () => {
  const { user } = renderShell(META_DOCKER, STARTED);
  await user.click(sheetDesign());
  await finishedHeading();

  expect(screen.getByLabelText("Describe the mission")).toHaveAccessibleDescription(ENDED_COMPOSER_REASON);
  await user.click(sheetToggle());
  expect(within(sheet()).getByText(ENDED_SHEET_REASON)).toBeInTheDocument();
  expect(screen.getByLabelText(ENDURANCE)).toBeDisabled();
  expect(screen.queryByText("Draft")).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(screen.getByLabelText("Describe the mission")).toBeEnabled();
  expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
  expect(within(sheet()).queryByText(ENDED_SHEET_REASON)).not.toBeInTheDocument();
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("New design while a run streams stops watching and lists it under Running now", async () => {
  const streams = [new ControlledSse(), new ControlledSse()];
  let opened = 0;
  let jobs: ActiveJob[] = [];
  const { calls, user } = renderShell(META_HOST, { ...STARTED,
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    [`GET ${EVENTS_J1}`]: () => ({ response: () => streams[opened++]!.response() }) });
  await user.click(sheetDesign());
  await designingHeading();
  await pushEvents(streams[0]!, 0, 2);
  jobs = [COASTAL_J1];

  await user.click(screen.getByRole("button", { name: "New design" }));

  await waitFor(() => expect(streams[0]!.cancelled).toBe(true));
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  await user.click(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" }));
  expect(await designingHeading()).toBeInTheDocument();
  expect(callsTo(calls, EVENTS_J1)).toHaveLength(2);
  // Watch moves focus to the watched row: the heading does not take it back.
  expect(screen.getByText("Coastal patrol · Running")).toHaveFocus();
});

test("a watched run that ends takes focus to its outcome, even as its rail row goes", async () => {
  const sse = new ControlledSse();
  let jobs: ActiveJob[] = [COASTAL_J9];
  fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j9/events": { response: () => sse.response() } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9"); // touched: no auto-resume, the user chooses Watch
  await act(async () => {
    release();
  });
  await user.click(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" }));
  await designingHeading();
  expect(screen.getByText("Coastal patrol · Running")).toHaveFocus();
  jobs = [];

  await pushEvents(sse, 0, 20);

  const ended = await finishedHeading();
  await waitFor(() => expect(screen.queryByText("Coastal patrol · Running")).not.toBeInTheDocument());
  expect(ended).toHaveFocus();
});

test("watching another job while designing starts it fresh: j1's events never reach j2", async () => {
  const first = new ControlledSse();
  const second = new ControlledSse();
  let jobs: ActiveJob[] = [];
  const { calls, user } = renderShell(META_HOST, { ...streaming(first),
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j2/events": { response: () => second.response() } });
  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(1));
  jobs = [COASTAL_J1, RIDGE_J2];
  await user.click(sheetDesign());
  await designingHeading();
  await pushEvents(first, 0, 2);
  expect(screen.getAllByText(/^Step 1 of 6/).length).toBeGreaterThan(0);

  await user.click(await screen.findByRole("button", { name: "Watch Ridge survey (running)" }));

  await waitFor(() => expect(first.cancelled).toBe(true));
  expect(await screen.findByText(CONNECTING_TEXT)).toBeInTheDocument();
  expect(screen.queryAllByText(/^Step 1 of 6/)).toHaveLength(0);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ridge survey");
  expect(screen.getByText("Ridge survey · Running")).toHaveFocus();
  await pushEvents(first, 3, 10);
  await pushEvents(second, 0, 1);
  expect(screen.queryAllByText(/^Step \d of 6/)).toHaveLength(0);
  await pushEvents(second, 2, 2);
  expect(screen.getAllByText(/^Step 1 of 6/).length).toBeGreaterThan(0);
});

test("a reload during a run reconnects to it", async () => {
  const sse = new ControlledSse();
  const { calls } = renderShell(META_HOST, {
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } },
    "GET /api/jobs/j9/events": { response: () => sse.response() },
  });

  const heading = await designingHeading();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  expect(screen.getByText(RESUMED_SHEET_REASON)).toBeInTheDocument();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "false");
  await waitFor(() => expect(heading).toHaveFocus());
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coastal patrol");

  await pushEvents(sse, 0, 20);

  // The ended moment keeps the run's name, not the draft's.
  expect(await finishedHeading()).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coastal patrol");
});

test("auto-resume prefers the running job over a queued one", async () => {
  const queued: ActiveJob = { ...RIDGE_J2, state: "queued" };
  const { calls } = renderShell(META_HOST, {
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [queued, COASTAL_J9] } },
    "GET /api/jobs/j9/events": { response: () => new ControlledSse().response() },
  });

  await designingHeading();
  expect(calls.some((c) => c.path === "/api/jobs/j2/events")).toBe(false);
  expect(callsTo(calls, "/api/jobs/j9/events")).toHaveLength(1);
});

test("a touched draft is not replaced by auto-resume", async () => {
  const { calls } = fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9");

  await act(async () => {
    release();
  });

  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path.endsWith("/events"))).toBe(false);
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("9.0");
});

test("auto-resume never replaces a design that is starting", async () => {
  const { calls } = fakeFetch({ ...HISTORY, ...streaming(new ControlledSse()),
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } } });
  const releaseJobs = holdRoute(JOBS_PATH);
  const releaseStart = holdRoute("/api/runs");
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await user.click(sheetDesign());

  await act(async () => {
    releaseJobs();
  });
  await act(async () => {
    releaseStart();
  });

  await designingHeading();
  expect(calls.find((c) => c.method === "POST")!.init.signal?.aborted).toBe(false);
  expect(callsTo(calls, EVENTS_J1)).toHaveLength(1);
  expect(calls.some((c) => c.path === "/api/jobs/j9/events")).toBe(false);
});

test("a late event after New design changes nothing", async () => {
  const sse = new ControlledSse();
  const { user } = renderShell(META_HOST, streaming(sse));
  await user.click(sheetDesign());
  await designingHeading();
  await user.click(screen.getByRole("button", { name: "New design" }));
  await waitFor(() => expect(sse.cancelled).toBe(true));

  await pushEvents(sse, 0, 20);

  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: FINISHED })).not.toBeInTheDocument();
  expect(screen.getByText("Draft")).toBeInTheDocument();
  expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
});

test("returning to the tab refreshes running designs and history", async () => {
  const { calls } = renderShell(META_HOST, {});
  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(1));
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(callsTo(calls, JOBS_PATH)).toHaveLength(1);

  visibility.mockReturnValue("visible");
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });

  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(2));
  expect(callsTo(calls, HISTORY_PATH)).toHaveLength(2);
  visibility.mockRestore();
});

test("a failed load of running designs says so in the rail", async () => {
  renderShell(META_HOST, { [`GET ${JOBS_PATH}`]: { status: 200, text: "<html>" } });

  expect(await within(screen.getByRole("navigation")).findByText("Couldn't refresh running designs.")).toBeInTheDocument();
});
