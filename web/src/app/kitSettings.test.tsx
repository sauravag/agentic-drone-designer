import { act, screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { expect, test } from "vitest";

import type { ActiveJob, KitForm, RunRequestBody, Schema } from "../api/types";
import type { FakeCall } from "../test/fakeFetch";
import { META_HOST, REFERENCES, SCHEMA } from "../test/fixtures";
import {
  finishedHeading, holdRoute, JOBS_PATH, renderShell, setField, sheet, sheetDesign, sheetToggle, STARTED, topBar,
  useShellTestSetup,
} from "../test/shellHarness";

const DAMAGED = "The laser kit settings can't be shown: their description didn't read. New designs use the default settings.";
const KIT = SCHEMA.fabrication.form!.defaults;
const BED = "Bed width (mm)";
const LAYERS = "Most cloth layers a centreline overwrap may have";
const BODY_422 = { error: "invalid", message: "The mission sheet has invalid values." };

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
  expect(runBody(untouched.calls).kit).toEqual({ ...KIT, values: { ...KIT.values, bed_width_m: 500 } } satisfies KitForm);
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
  const details = ["Laser kit: Bed width (mm): Input should be greater than 0", "Laser kit: Tube row 2: ID (mm) must be a number"];
  const { user } = renderShell(META_HOST, { "POST /api/runs": { status: 422, json: { ...BODY_422, field_errors: details } } });
  expect(kitSummary().closest("details")!.open).toBe(false);

  await user.click(sheetDesign());

  const thread = screen.getByRole("log", { name: "Conversation" });
  for (const detail of details) expect(await within(thread).findByText(detail)).toBeInTheDocument();
  expect(kitSummary().closest("details")!.open).toBe(true);
  expect(screen.getByLabelText(BED)).toHaveAccessibleDescription(/Input should be greater than 0/);
  expect(screen.getByLabelText("Tube 2 ID (mm)")).toHaveAccessibleDescription("Tube 2: ID (mm) must be a number");
  // Only the sheet's own checks block Design: the server is asked again.
  expect(sheetDesign()).not.toHaveAttribute("aria-disabled");
  await setField(user, BED, "500");
  expect(screen.getByLabelText(BED)).not.toHaveAccessibleDescription(/Input should be/);
  expect(screen.getByLabelText("Tube 2 ID (mm)")).toHaveAttribute("aria-invalid", "true");
});

test("a kit error from the server opens a collapsed sheet at the section", async () => {
  const { user } = renderShell(META_HOST, { "POST /api/runs": { status: 422, json: { ...BODY_422,
    field_errors: ["Laser kit: Rod: rod diameters must be positive"] } } });
  await user.click(sheetToggle());
  await user.click(within(topBar()).getByRole("button", { name: "Design aircraft" }));
  await waitFor(() => expect(sheetToggle()).toHaveAttribute("aria-expanded", "true"));
  expect(screen.getByLabelText("Carbon rod diameters (mm)")).toBeVisible();
  expect(screen.getByLabelText("Carbon rod diameters (mm)")).toHaveAccessibleDescription(/rod diameters must be positive/);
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
