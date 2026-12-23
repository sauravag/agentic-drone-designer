import { act, screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { expect, test } from "vitest";

import type { ActiveJob, KitForm, RunRequestBody, Schema } from "../api/types";
import type { FakeCall, FakeRoutes } from "../test/fakeFetch";
import { META_HOST, REFERENCES, SCHEMA } from "../test/fixtures";
import {
  finishedHeading, holdRoute, JOBS_PATH, renderShell, setField, sheet, sheetDesign, sheetToggle, STARTED, topBar,
  useShellTestSetup,
} from "../test/shellHarness";

const DAMAGED = "The laser kit settings can't be shown: their description didn't read. "
  + "New designs use the default settings.";
const KIT = SCHEMA.fabrication.form!.defaults;
const BED = "Bed width (mm)";
const LAYERS = "Most cloth layers a centreline overwrap may have";
/** A server that refuses every start with these field errors. */
const refusing = (field_errors: string[]): FakeRoutes => ({ "POST /api/runs": { status: 422,
  json: { error: "invalid", message: "The mission sheet has invalid values.", field_errors } } });

useShellTestSetup();

const withoutForm = (is_form_damaged: boolean): Schema =>
  ({ ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null, is_form_damaged } });

function runBody(calls: FakeCall[]): RunRequestBody {
  return calls.find((call) => call.method === "POST" && call.path === "/api/runs")!.body as RunRequestBody;
}

const kitSummary = (): HTMLElement => within(sheet()).getByText(/^Laser kit settings/);
const openKit = (user: UserEvent): Promise<void> => user.click(kitSummary());

test("a changed bed width is sent with the run; an untouched kit is not sent", async () => {
  const untouched = renderShell(META_HOST, STARTED);
  await untouched.user.click(sheetDesign());
  await finishedHeading();
  expect(runBody(untouched.calls)).not.toHaveProperty("kit");
  await untouched.user.click(screen.getByRole("button", { name: "New design" }));
  untouched.calls.length = 0;

  await openKit(untouched.user);
  await setField(untouched.user, BED, "500");
  expect(kitSummary()).toHaveTextContent("Laser kit settings · 1 changed");
  await untouched.user.click(sheetDesign());
  const expected: KitForm = { ...KIT, values: { ...KIT.values, bed_width_m: 500 } };
  expect(runBody(untouched.calls).kit).toEqual(expected);
});

test("a value put back by hand is not sent", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await setField(user, BED, "500");
  await setField(user, BED, "600");
  await user.click(sheetDesign());
  expect(runBody(calls)).not.toHaveProperty("kit");
});

test("a blank or fractional whole-number field blocks Design and Design takes you to it", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await user.click(screen.getByText("Structural allowables (advanced)"));
  await setField(user, LAYERS, "12.5");
  expect(sheetDesign()).toHaveAccessibleDescription("Fix 1 field on the sheet first.");
  expect(screen.getByLabelText(LAYERS)).toHaveAccessibleDescription(/Enter a whole number\./);
  await user.click(kitSummary()); // closed again by hand
  expect(screen.getByLabelText(LAYERS)).not.toBeVisible();

  await user.click(sheetDesign());
  expect(screen.getByLabelText(LAYERS)).toHaveFocus();
  expect(screen.getByLabelText(LAYERS)).toBeVisible();

  await user.clear(screen.getByLabelText(LAYERS));
  await user.tab();
  expect(screen.getByLabelText(LAYERS)).toHaveAccessibleDescription(/Enter a number\./);
  await user.click(sheetToggle()); // and from a collapsed sheet
  await user.click(within(topBar()).getByRole("button", { name: "Design aircraft" }));
  await waitFor(() => expect(screen.getByLabelText(LAYERS)).toHaveFocus());
  expect(calls.some((call) => call.method === "POST")).toBe(false);
});

test("the server's Laser kit errors are listed in the thread and shown at their fields", async () => {
  const details = ["Laser kit: Bed width (mm): Input should be greater than 0",
    "Laser kit: Tube row 2: ID (mm) must be a number"];
  const { user } = renderShell(META_HOST, refusing(details));
  expect(kitSummary().closest("details")!.open).toBe(false);

  await user.click(sheetDesign());

  const thread = screen.getByRole("log", { name: "Conversation" });
  for (const detail of details) expect(await within(thread).findByText(detail)).toBeInTheDocument();
  expect(kitSummary().closest("details")!.open).toBe(true);
  expect(screen.getByLabelText(BED)).toHaveAccessibleDescription(/Input should be greater than 0/);
  expect(screen.getByLabelText("Tube 2 ID (mm)")).toHaveAccessibleDescription("Tube 2 ID (mm) must be a number");
  // Only the sheet's own checks block Design: the server is asked again.
  expect(sheetDesign()).not.toHaveAttribute("aria-disabled");
  await setField(user, BED, "500");
  expect(screen.getByLabelText(BED)).not.toHaveAccessibleDescription(/Input should be/);
  expect(screen.getByLabelText("Tube 2 ID (mm)")).toHaveAttribute("aria-invalid", "true");
});

const LAST_TUBE = KIT.tubes.length;

test("a new tube row whose numbers can't be read blocks Design, which goes to its first cell", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await user.click(screen.getByRole("button", { name: "Add row to Carbon tube stock" }));
  await user.keyboard("6,5{Tab}4,5{Tab}");

  expect(kitSummary()).toHaveTextContent("Laser kit settings · 1 changed");
  const cell = screen.getByLabelText(`Tube ${LAST_TUBE + 1} OD (mm)`);
  expect(cell).toHaveValue("6,5");
  expect(cell).toHaveAttribute("aria-invalid", "true");
  expect(cell).toHaveAccessibleDescription(`Tube ${LAST_TUBE + 1} OD (mm): Enter a number.`);
  expect(sheetDesign()).toHaveAccessibleDescription("Fix 2 fields on the sheet first.");

  await user.click(kitSummary()); // closed by hand
  await user.click(sheetDesign());
  expect(cell).toHaveFocus();
  expect(cell).toBeVisible();
  await user.click(sheetToggle()); // and from a collapsed sheet, which keeps the text
  await user.click(within(topBar()).getByRole("button", { name: "Design aircraft" }));
  await waitFor(() => expect(screen.getByLabelText(`Tube ${LAST_TUBE + 1} OD (mm)`)).toHaveFocus());
  expect(screen.getByLabelText(`Tube ${LAST_TUBE + 1} OD (mm)`)).toHaveValue("6,5");
  expect(calls.some((call) => call.method === "POST")).toBe(false);

  await setField(user, `Tube ${LAST_TUBE + 1} OD (mm)`, "6.5");
  await setField(user, `Tube ${LAST_TUBE + 1} ID (mm)`, "4.5");
  await user.click(sheetDesign());
  expect(runBody(calls).kit!.tubes.at(-1)).toEqual({ "OD (mm)": 6.5, "ID (mm)": 4.5 });
});

test("an existing tube is never lost to numbers that can't be read", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await setField(user, "Tube 1 OD (mm)", "6,5");
  await setField(user, "Tube 1 ID (mm)", "4,5");
  await user.click(sheetDesign());
  expect(screen.getByLabelText("Tube 1 OD (mm)")).toHaveFocus();
  expect(calls.some((call) => call.method === "POST")).toBe(false);
});

test.each(["6,5", "1e2", "−5", "5 mm"])("%s in a kit setting is asked for again, not dropped", async (text) => {
  const { user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await setField(user, BED, text);
  expect(screen.getByLabelText(BED)).toHaveValue(text);
  expect(screen.getByLabelText(BED)).toHaveAccessibleDescription(/Enter a number\./);
  expect(sheetDesign()).toHaveAttribute("aria-disabled", "true");
});

test("a minus sign in a kit setting is out of its bounds", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await setField(user, BED, "-5");
  expect(screen.getByLabelText(BED)).toHaveAccessibleDescription(/Enter a value above 0\./);
});

test("a mission field and an assumption that can't be read block Design too", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  const assumption = SCHEMA.assumptions.groups[0]!.fields[0]!.label;
  await user.click(screen.getByText(/^Design assumptions/));
  await setField(user, "Endurance (h)", "2,5");
  await setField(user, assumption, "1e2");
  for (const label of ["Endurance (h)", assumption]) {
    expect(screen.getByLabelText(label)).toHaveAccessibleDescription(/Enter a number\./);
  }
  expect(sheetDesign()).toHaveAccessibleDescription("Fix 2 fields on the sheet first.");
});

test("the footer counts what changed in the kit and the assumptions too", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  const footer = (): HTMLElement => sheet().querySelector<HTMLElement>(".sheet-set-count")!;
  expect(footer()).toHaveTextContent("all at default");
  await openKit(user);
  await setField(user, BED, "500");
  expect(footer()).toHaveTextContent("1 field set");
  await user.click(screen.getByText(/^Design assumptions/));
  await setField(user, SCHEMA.assumptions.groups[0]!.fields[0]!.label, "210");
  await setField(user, "Endurance (h)", "3");
  expect(footer()).toHaveTextContent("3 fields set");
  await user.click(screen.getByRole("button", { name: "Reset to defaults, laser kit" }));
  await user.click(screen.getByRole("button", { name: "Reset to defaults" }));
  expect(footer()).toHaveTextContent("1 field set");
});

test("editing the one field the server refused leaves its other errors in place", async () => {
  const details = ["Laser kit: Tube row 1: OD (mm): bad", "Laser kit: Tube row 1: ID (mm): worse",
    "Laser kit: Tube row 3: OD (mm): third"];
  const { user } = renderShell(META_HOST, refusing(details));
  await user.click(sheetDesign());
  await screen.findByText("Tube 1 OD (mm) bad");
  await setField(user, "Tube 1 OD (mm)", "7");
  await setField(user, "Tube 5 OD (mm)", "15");
  expect(screen.getByLabelText("Tube 1 OD (mm)")).toHaveAttribute("aria-invalid", "false");
  expect(screen.getByLabelText("Tube 1 ID (mm)")).toHaveAccessibleDescription("Tube 1 ID (mm) worse");
  expect(screen.getByLabelText("Tube 3 OD (mm)")).toHaveAccessibleDescription("Tube 3 OD (mm) third");
});

test("a kit error from the server opens a collapsed sheet at the section", async () => {
  const { user } = renderShell(META_HOST, refusing(["Laser kit: Rod: rod diameters must be positive"]));
  await user.click(sheetToggle());
  await user.click(within(topBar()).getByRole("button", { name: "Design aircraft" }));
  await waitFor(() => expect(sheetToggle()).toHaveAttribute("aria-expanded", "true"));
  const rods = screen.getByLabelText("Carbon rod diameters (mm)");
  expect(rods).toBeVisible();
  expect(rods).toHaveAccessibleDescription(/rod diameters must be positive/);
});

test("New design resets the kit; a reference keeps it", async () => {
  const { user } = renderShell(META_HOST, STARTED);
  await openKit(user);
  await setField(user, BED, "500");
  await user.click(screen.getByRole("button", { name: REFERENCES[1]!.name }));
  expect(screen.getByLabelText(BED)).toHaveValue("500");
  await user.click(screen.getByRole("button", { name: "New design" }));
  expect(screen.getByLabelText(BED)).toHaveValue("600");
  expect(kitSummary()).toHaveTextContent("Laser kit settings · default");
});

test("a kit-only edit counts as touched: auto-resume leaves the draft alone", async () => {
  const release = { current: (): void => undefined };
  const running: ActiveJob = { job_id: "j9", state: "running", run_id: null, mission_name: "Coastal patrol" };
  const { calls, user } = renderShell(META_HOST, { [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [running] } } },
    SCHEMA, () => { release.current = holdRoute(JOBS_PATH); });
  await openKit(user);
  await setField(user, BED, "500");

  await act(async () => release.current());

  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path.endsWith("/events"))).toBe(false);
});

test("a schema without the kit form shows no kit section and says nothing", () => {
  renderShell(META_HOST, STARTED, withoutForm(false));
  expect(within(sheet()).queryByText(/laser kit/i)).not.toBeInTheDocument();
});

test("a damaged kit form costs only the kit settings: the sheet says so and Design still works", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED, withoutForm(true));
  expect(sheet()).toHaveTextContent(DAMAGED);
  expect(within(sheet()).queryByText(/^Laser kit settings/)).not.toBeInTheDocument();
  await user.click(sheetDesign());
  expect(runBody(calls)).toMatchObject({ requirements: SCHEMA.defaults });
  expect(runBody(calls)).not.toHaveProperty("kit");
});
