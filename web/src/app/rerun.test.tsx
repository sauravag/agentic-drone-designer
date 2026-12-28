/** Edit and re-run through the real Shell: from a results screen, over the edit and the review, to the new run. */
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";

import type { ReviewBody, RerunBody } from "../api/types";
import type { FakeRoutes } from "../test/fakeFetch";
import { ControlledSse } from "../test/fakeStream";
import { META_HOST, rawManualDraft, rawRerunDraft, SCHEMA } from "../test/fixtures";
import {
  BAY_ROUTES, CAPTION, DRAFT, EDIT_HEADING, heading, main, mainButton, markOf, openEdit, openResults, postsTo,
  refusal, RERUN, rerunRoutes, REVIEW, reviewAnswer, said, sheetReview,
} from "../test/rerunHarness";
import {
  designingHeading, ENDURANCE, finishedHeading, holdRoute, jobOnceTaken, pushEvents, setField, sheet,
  sheetToggle, useShellTestSetup,
} from "../test/shellHarness";

useShellTestSetup();

const REVIEW_HEADING = "Review the change";
const REVIEW_REASON = "Read-only while you review. Edit the values to change them.";
const RERUN_REASON = "This view follows a re-run; the sheet holds your current draft.";
const DESCRIBE = "Describe the mission";
const BED = "Bed width (mm)";
const coastRow = (): HTMLElement => screen.getByRole("button", { name: /Coast watch/ });
const bayRow = (): HTMLElement => screen.getByRole("button", { name: /Bay patrol/ });
// Tabbing through the whole sheet takes about 2 s alone, and over the default 5 s on a busy machine.
const KEYBOARD_TEST_LIMIT_MS = 20_000;
const cellTexts = (): string[] => [...main().getByRole("table").querySelectorAll("tbody tr")]
  .map((row) => [...row.children].map((cell) => cell.textContent).join(" | "));

describe("the whole way", () => {
  test("edit, review and re-run, by keyboard only", async () => {
    const sse = new ControlledSse();
    const { calls, user } = await openResults(rerunRoutes(sse));
    const edit = screen.getByRole("button", { name: "Edit and re-run" });
    edit.focus();
    await user.keyboard("{Enter}");
    await waitFor(async () => expect(await heading(EDIT_HEADING)).toHaveFocus());
    expect(postsTo(calls, DRAFT)[0]?.body).toEqual({ source: "manual" });

    // The collapsed sheet has opened, and Tab reaches the field.
    expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
    for (let i = 0; i < 60 && document.activeElement !== screen.getByLabelText(ENDURANCE); i += 1) await user.tab();
    expect(screen.getByLabelText(ENDURANCE)).toHaveFocus();
    await user.keyboard("{Control>}a{/Control}{Backspace}3{Enter}");
    expect(markOf(ENDURANCE)).toBe("changed, was 2.0 h");
    for (let i = 0; i < 400 && document.activeElement !== sheetReview(); i += 1) await user.tab();
    expect(sheetReview()).toHaveFocus();
    await user.keyboard("{Enter}");

    await waitFor(async () => expect(await heading(REVIEW_HEADING)).toHaveFocus());
    const asked = postsTo(calls, REVIEW)[0]?.body as ReviewBody;
    expect(asked).toMatchObject({ source: "manual", original: null });
    expect(asked.requirements).toEqual({ ...rawManualDraft().run.requirements, endurance_hours: 3 });
    expect(cellTexts()).toEqual(["Endurance (h) | 2 | 3"]);
    expect(main().getByText(CAPTION)).toBeVisible();
    expect(postsTo(calls, RERUN)).toHaveLength(0);

    for (let i = 0; i < 10 && document.activeElement !== mainButton("Re-run"); i += 1) await user.tab();
    await user.keyboard("{Enter}");
    const designing = await designingHeading();
    await waitFor(() => expect(designing).toHaveFocus());
    const { change, kit } = reviewAnswer();
    expect(postsTo(calls, RERUN).map((call) => call.body)).toEqual([{ source: "manual", change, kit }]);

    await pushEvents(sse, 0, 20);
    expect(await finishedHeading()).toHaveFocus();
  }, KEYBOARD_TEST_LIMIT_MS);

  test("while the re-run is designed, the page says that the sheet holds the draft", async () => {
    const { user } = await openEdit(rerunRoutes(new ControlledSse()));
    await setField(user, ENDURANCE, "3");
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Re-run"));
    await designingHeading();
    expect(main().getByText(RERUN_REASON)).toBeVisible(); // the sheet is collapsed
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coast watch");
    await user.click(sheetToggle());
    expect(within(sheet()).getByText(RERUN_REASON)).toBeVisible();
    expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.0");
    expect(within(sheet()).getByRole("list", { name: "Field origins" })).toBeInTheDocument();
    expect(screen.getByLabelText(DESCRIBE)).toHaveAccessibleDescription(
      expect.stringContaining("A design is running; ask about it once it finishes. New design starts over."));
  });

  test.each([["an option card", /^Select/, "option"], ["a review chip", /^Review: /, "option"],
    ["a chat proposal", /^Review this change/, "chat"],
  ])("%s opens on its review", async (_name, name, source) => {
    const { calls, user } = await openResults(rerunRoutes(new ControlledSse()));
    await user.click(screen.getByRole("button", { name }));
    await waitFor(async () => expect(await heading(REVIEW_HEADING)).toHaveFocus());
    expect(postsTo(calls, DRAFT)[0]?.body).toMatchObject({ source });
    expect(cellTexts()).toEqual(["Endurance (h) | 2 | 3", "Aspect ratio | 12 | 14"]);
    expect(main().getByRole("rowheader", { name: "Aspect ratio" })).toBeInTheDocument();
    expect(markOf(ENDURANCE)).toBe("changed, was 2.0 h");

    await user.click(mainButton("Re-run"));
    await designingHeading();
    const { change, kit } = rawRerunDraft().review;
    expect(postsTo(calls, RERUN).map((call) => call.body)).toEqual([{ source, change, kit }]);
    expect(postsTo(calls, REVIEW)).toHaveLength(0);
  });
});

describe("editing", () => {
  test("Edit the values returns to the first changed field, and the old review cannot be run", async () => {
    const { calls, user } = await openResults(rerunRoutes(null, {
      [`POST ${REVIEW}`]: { status: 200, json: reviewAnswer(4) } }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Edit the values"));
    await waitFor(() => expect(screen.getByLabelText(ENDURANCE)).toHaveFocus());
    expect(main().getByRole("heading", { level: 2 })).toHaveTextContent(EDIT_HEADING);
    expect(main().queryByRole("button", { name: "Re-run" })).toBeNull();
    expect(main().queryByRole("table")).toBeNull();

    await setField(user, ENDURANCE, "4");
    await setField(user, "Aspect ratio", "16");
    expect(main().getByText("changed, was 12")).toBeInTheDocument();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    const asked = postsTo(calls, REVIEW)[0]!.body as ReviewBody;
    expect(asked.original).toEqual(rawRerunDraft().change); // the proposal as drafted, not the review's change
    expect(asked.requirements.endurance_hours).toBe(4);
    expect(asked.knobs).toEqual({ aspect_ratio: 16 });
    await user.click(mainButton("Re-run"));
    await waitFor(() => expect(postsTo(calls, RERUN)).toHaveLength(1));
    expect((postsTo(calls, RERUN)[0]!.body as RerunBody).change).toEqual(reviewAnswer(4).change);
  });

  test.each([
    ["an assumption", "design_assumptions", { liion_power_cell_max_c_rate: 3 }, "Li-ion power-cell max discharge (C)"],
    ["a kit setting", "kit", { values: { ...rawManualDraft().run.kit.values, bed_width_m: 500 } }, BED],
  ])("Edit the values finds %s in its closed section", async (_name, part, values, label) => {
    const draft = rawRerunDraft();
    draft.sheet.requirements = draft.run.requirements;
    draft.sheet[part as string] = { ...draft.sheet[part as string], ...values };
    const { user } = await openResults(rerunRoutes(null, { [`POST ${DRAFT}`]: { status: 200, json: draft } }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Edit the values"));
    await waitFor(() => expect(screen.getByLabelText(label)).toHaveFocus());
    expect(screen.getByLabelText(label)).toBeVisible();
  });

  test("Edit the values finds the solver setting when nothing on the sheet changed", async () => {
    const draft = rawRerunDraft();
    draft.sheet.requirements = draft.run.requirements; // only the aspect ratio moves
    const { user } = await openResults(rerunRoutes(null, { [`POST ${DRAFT}`]: { status: 200, json: draft } }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Edit the values"));
    await waitFor(() => expect(screen.getByLabelText("Aspect ratio")).toHaveFocus());
  });

  test("Edit the values takes the heading when nothing differs from the run", async () => {
    const raw = rawRerunDraft();
    const draft = { ...raw, knobs: [], sheet: raw.run };
    const { user } = await openResults(rerunRoutes(null, { [`POST ${DRAFT}`]: { status: 200, json: draft } }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Edit the values"));
    await waitFor(async () => expect(await heading(EDIT_HEADING)).toHaveFocus());
  });

  test("the sheet is read-only during the review and says why", async () => {
    const { user } = await openEdit();
    expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
    expect(within(sheet()).queryByText(REVIEW_REASON)).toBeNull();
    await user.click(sheetReview());
    await heading(REVIEW_HEADING);
    expect(screen.getByLabelText(ENDURANCE)).toBeDisabled();
    expect(within(sheet()).getByText(REVIEW_REASON)).toBeVisible();
    expect(within(sheet()).queryByRole("button", { name: "Review changes" })).toBeNull();
  });

  test("picking a payload brings its datasheet mass, as on the mission sheet; a locked field stays", async () => {
    const { calls, user } = await openEdit();
    const other = SCHEMA.payloads.find((spec) => spec.mass_kg !== null && spec.value !== "NextVision Raptor")!;
    await user.selectOptions(screen.getByLabelText("Payload", { selector: "select" }), other.label);
    await user.type(screen.getByLabelText("Mission name"), "x{Enter}");
    await user.click(sheetReview());
    await heading(REVIEW_HEADING);
    expect((postsTo(calls, REVIEW)[0]!.body as ReviewBody).requirements).toMatchObject({
      payload_model: other.value, payload_mass_kg: other.mass_kg, mission_name: "Coast watch" });
  });

  test("an edit while the review is being read stops it, says so, and its late answer is not shown", async () => {
    const { calls, user } = await openEdit();
    const release = holdRoute(REVIEW);
    await setField(user, ENDURANCE, "3");
    await user.click(mainButton("Review changes"));
    expect(said()).toBe("Reviewing the changes…");
    await setField(user, ENDURANCE, "5");
    expect(said()).toMatch(/The sheet changed.*Review the changes again\./);
    await act(async () => { release(); });
    await waitFor(() => expect(postsTo(calls, REVIEW)).toHaveLength(1));
    expect(postsTo(calls, REVIEW)[0]!.init.signal?.aborted).toBe(true);
    expect(screen.queryByRole("heading", { name: REVIEW_HEADING })).toBeNull();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    expect((postsTo(calls, REVIEW)[1]!.body as ReviewBody).requirements.endurance_hours).toBe(5);
  });
});

describe("typing while a review is on its way", () => {
  test.each([["a sheet field", ENDURANCE], ["a knob", "Aspect ratio"], ["a kit cell", "Tube 1 OD (mm)"]])(
    "stops the review even before %s is left, so no box shows what the review does not have", async (_name, label) => {
      const { calls, user } = await openResults();
      await user.click(screen.getByRole("button", { name: /^Select/ }));
      await heading(REVIEW_HEADING);
      await user.click(mainButton("Edit the values"));
      const release = holdRoute(REVIEW);
      await user.click(mainButton("Review changes"));
      await user.type(screen.getByLabelText(label), "5"); // still in the box
      expect(said()).toMatch(/^The sheet changed/);
      await act(async () => { release(); });
      await waitFor(() => expect(postsTo(calls, REVIEW)).toHaveLength(1));
      expect(postsTo(calls, REVIEW)[0]!.init.signal?.aborted).toBe(true);
      expect(screen.queryByRole("heading", { name: REVIEW_HEADING })).toBeNull();
      expect(screen.getByLabelText(label)).toHaveFocus();
    });
});

test("a button that changes the sheet stops the review on its way too", async () => {
  const { calls, user } = await openEdit();
  await user.click(within(sheet()).getByText(/^Design assumptions/));
  await setField(user, "Li-ion power-cell max discharge (C)", "4");
  const release = holdRoute(REVIEW);
  await user.click(mainButton("Review changes"));
  await user.click(screen.getByRole("button", { name: "Back to the run's values" }));
  expect(said()).toMatch(/^The sheet changed/);
  await act(async () => { release(); });
  await waitFor(() => expect(postsTo(calls, REVIEW)).toHaveLength(1));
  expect(postsTo(calls, REVIEW)[0]!.init.signal?.aborted).toBe(true);
});

test("a refusal without details keeps the problems and marks that still stand", async () => {
  const problem = "Endurance (h): too long";
  const answers = [refusal(422, "The mission sheet has invalid values.", [problem]), refusal(409, "Busy.")];
  const { user } = await openEdit(rerunRoutes(null, { [`POST ${REVIEW}`]: () => answers.shift()! }));
  await user.click(mainButton("Review changes"));
  await waitFor(() => expect(main().getByText(problem)).toBeVisible());
  await user.click(mainButton("Review changes"));
  await waitFor(() => expect(said()).toBe("Busy."));
  expect(within(main().getByRole("list", { name: "Fix these first" })).getByText(problem)).toBeVisible();
  expect(screen.getByLabelText(ENDURANCE)).toHaveAttribute("aria-invalid", "true");
});

test("why a review went is a notice, a refusal an error", async () => {
  const { user } = await openEdit(rerunRoutes(null, { [`POST ${REVIEW}`]: refusal(409, "Busy.") }));
  const release = holdRoute(REVIEW);
  await user.click(mainButton("Review changes"));
  await setField(user, ENDURANCE, "5");
  const shown = (text: RegExp) => main().getAllByText(text).find((el) => !el.classList.contains("visually-hidden"))!;
  expect(shown(/^The sheet changed/)).not.toHaveClass("rerun-refusal");
  await act(async () => { release(); });
  await user.click(mainButton("Review changes"));
  await waitFor(() => expect(shown(/^Busy\.$/)).toHaveClass("rerun-refusal"));
});

describe("problems", () => {
  const ERRORS = ["Endurance (h): Input should be less than or equal to 48", "Payload mass (kg): too heavy",
    "Battery reserve (fraction): too small", "Aspect ratio: 30 is outside the allowed range 4-25",
    "Laser kit: Bed width (mm): Input should be greater than 0", "This rule names no field."];
  const MESSAGE = "The mission sheet has invalid values.";
  const problems = (): string[] => {
    const list = main().queryByRole("list", { name: "Fix these first" });
    return list === null ? [] : within(list).getAllByRole("listitem").map((item) => item.textContent ?? "");
  };
  async function refused(routes: FakeRoutes = {}) {
    const view = await openResults(rerunRoutes(null, { [`POST ${REVIEW}`]: refusal(422, MESSAGE, ERRORS), ...routes }));
    await view.user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await view.user.click(mainButton("Edit the values"));
    return view;
  }

  test("refused reviews list every problem, mark the sheet fields and are said once", async () => {
    const { user } = await refused();
    await user.click(sheetReview());
    await waitFor(() => expect(problems()).toEqual(ERRORS));
    expect(sheetReview()).toHaveFocus();
    expect(said()).toBe(`${MESSAGE} ${ERRORS.join("; ")}`);
    expect(screen.getAllByRole("status")).toHaveLength(1);
    for (const label of [ENDURANCE, "Payload mass (kg)", "Battery reserve (fraction)", "Aspect ratio", BED]) {
      expect(screen.getByLabelText(label)).toHaveAttribute("aria-invalid", "true");
      expect(screen.getByLabelText(label)).toBeVisible(); // its section has opened
    }
    expect(screen.getByLabelText(ENDURANCE)).toHaveAccessibleDescription(/less than or equal to 48/);
  });

  test("a problem goes when its own part changes; the others stay", async () => {
    const { user } = await refused();
    await user.click(mainButton("Review changes"));
    await waitFor(() => expect(problems()).toHaveLength(ERRORS.length));
    expect(mainButton("Review changes")).toHaveFocus();
    await setField(user, "Payload mass (kg)", "0.5");
    expect(problems()).toEqual([ERRORS[0], ERRORS[2], ERRORS[3], ERRORS[4]]); // nor the one about the whole sheet
    expect(screen.getByLabelText("Payload mass (kg)")).not.toHaveAttribute("aria-invalid", "true");
    await setField(user, BED, "500");
    await setField(user, "Aspect ratio", "15");
    expect(problems()).toEqual([ERRORS[0], ERRORS[2]]);
    expect(said()).toBe("");
  });

  test("a refusal opens a collapsed sheet, where its marks are", async () => {
    const { user } = await openEdit(rerunRoutes(null, { [`POST ${REVIEW}`]: refusal(422, MESSAGE, ERRORS) }));
    await user.click(sheetToggle());
    await user.click(mainButton("Review changes"));
    await waitFor(() => expect(screen.getByLabelText(ENDURANCE)).toHaveAttribute("aria-invalid", "true"));
    expect(mainButton("Review changes")).toHaveFocus();
  });

  test("a refusal in one sentence is shown and said, with nothing to list", async () => {
    const same = "Nothing changed: No edits.";
    const { user } = await openEdit(rerunRoutes(null, { [`POST ${REVIEW}`]: refusal(422, same) }));
    await user.click(mainButton("Review changes"));
    await waitFor(() => expect(said()).toBe(same));
    expect(main().getAllByText(same).some((el) => !el.classList.contains("visually-hidden"))).toBe(true);
    expect(problems()).toEqual([]);
    expect(mainButton("Review changes")).toHaveFocus();
  });

  test("a proposal that cannot run as it stands opens on the edit step with its problems", async () => {
    const draft = { ...rawRerunDraft(), review: null, problems: ERRORS.slice(0, 2) };
    const { user } = await openResults(rerunRoutes(null, { [`POST ${DRAFT}`]: { status: 200, json: draft } }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await waitFor(async () => expect(await heading(EDIT_HEADING)).toHaveFocus());
    expect(problems()).toEqual(ERRORS.slice(0, 2));
    expect(screen.getByLabelText(ENDURANCE)).toHaveAttribute("aria-invalid", "true");
  });

  test("the sheet's own errors block the review and lead to the field, also from a collapsed sheet", async () => {
    const { calls, user } = await openEdit();
    await setField(user, ENDURANCE, "99");
    expect(mainButton("Review changes")).toHaveAccessibleDescription("Fix 1 field on the sheet first.");
    expect(sheetReview()).toHaveAccessibleDescription("Fix 1 field on the sheet first.");
    await user.click(sheetToggle());
    await user.click(mainButton("Review changes"));
    await waitFor(() => expect(screen.getByLabelText(ENDURANCE)).toHaveFocus());
    expect(postsTo(calls, REVIEW)).toHaveLength(0);
  });

  test("a bad knob blocks the review and takes the focus", async () => {
    const { calls, user } = await refused();
    await setField(user, "Aspect ratio", "99");
    expect(sheetReview()).toHaveAccessibleDescription("Fix 1 field under Solver settings first.");
    await user.click(sheetReview());
    expect(screen.getByLabelText("Aspect ratio")).toHaveFocus();
    expect(postsTo(calls, REVIEW)).toHaveLength(0);
  });
});

describe("the depth", () => {
  const withDepth = (recorded: string | null, text: string, problem: string | null = null, draft = rawManualDraft()) =>
    ({ [`POST ${DRAFT}`]: { status: 200, json: { ...draft, depth: { recorded, text, problem } } } });
  const HINT = "Needs the Docker image: docker compose up ui";

  test("Re-run is off with the depth's reason, but the change can be edited and reviewed", async () => {
    const { calls, user } = await openEdit(rerunRoutes(null, withDepth("full", "Full", HINT)), META_HOST);
    expect(within(sheet()).getByText("How thorough: Full")).toBeVisible();
    expect(within(sheet()).queryByRole("radio")).toBeNull();
    await user.click(sheetReview());
    await heading(REVIEW_HEADING);
    expect(main().getByText("How thorough: Full")).toBeVisible();
    const rerun = mainButton("Re-run");
    expect(rerun).toHaveAttribute("aria-disabled", "true");
    expect(rerun).toHaveAccessibleDescription(HINT);
    await user.click(rerun);
    expect(postsTo(calls, RERUN)).toHaveLength(0);
  });

  test("an unknown depth shows the picker and sends the choice", async () => {
    const caption = "This run does not record how thorough it was.";
    const { calls, user } = await openEdit(rerunRoutes(null, withDepth(null, caption)));
    expect(within(sheet()).getByText(caption)).toBeVisible();
    await user.click(within(sheet()).getByRole("radio", { name: "Quick check (seconds)" }));
    await user.click(sheetReview());
    await heading(REVIEW_HEADING);
    expect(main().getByText("How thorough: Quick check (seconds)")).toBeVisible();
    await user.click(mainButton("Re-run"));
    await waitFor(() => expect(postsTo(calls, RERUN)[0]?.body).toMatchObject({ depth: "quick" }));
  });
});

describe("starting", () => {
  const BUSY = "Too many designs are waiting; try again once one finishes.";

  test("a busy queue keeps the review and says Re-run not started", async () => {
    const { user } = await openResults(rerunRoutes(null, { [`POST ${RERUN}`]: refusal(409, BUSY) }));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    await user.click(mainButton("Re-run"));
    await waitFor(() => expect(said()).toBe(`Re-run not started: ${BUSY}`));
    expect(mainButton("Re-run")).toHaveFocus();
    expect(screen.getByRole("heading", { name: REVIEW_HEADING })).toBeInTheDocument();
    expect(cellTexts()).toHaveLength(2);
  });

  test("a double press starts one re-run, and the values cannot be edited meanwhile", async () => {
    const { calls, user } = await openResults(rerunRoutes(new ControlledSse()));
    await user.click(screen.getByRole("button", { name: /^Select/ }));
    await heading(REVIEW_HEADING);
    const release = holdRoute(RERUN);
    await user.dblClick(mainButton("Re-run"));
    expect(said()).toBe("Starting the re-run…");
    await user.click(mainButton("Edit the values"));
    expect(screen.getByRole("heading", { name: REVIEW_HEADING })).toBeInTheDocument();
    await act(async () => { release(); });
    await designingHeading();
    expect(postsTo(calls, RERUN)).toHaveLength(1);
  });
});

describe("leaving", () => {
  test("Cancel returns to the results heading; the mission draft and typed text are untouched", async () => {
    const view = await openResults();
    const { user } = view;
    await user.click(screen.getByRole("button", { name: "Back to the mission sheet" }));
    await setField(user, ENDURANCE, "9");
    await user.type(screen.getByLabelText(DESCRIBE), "half a thought");
    await user.click(coastRow());
    await finishedHeading();
    await user.click(await screen.findByRole("button", { name: "Edit and re-run" }));
    await heading(EDIT_HEADING);
    await setField(user, ENDURANCE, "3");
    await user.click(mainButton("Cancel"));

    await waitFor(async () => expect(await finishedHeading()).toHaveFocus());
    expect(sheetToggle()).toHaveAttribute("aria-expanded", "false");
    // The edits are gone: opening it again starts from the run.
    await user.click(await screen.findByRole("button", { name: "Edit and re-run" }));
    await heading(EDIT_HEADING);
    expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.0");
    await user.click(mainButton("Cancel"));
    await finishedHeading();
    await user.click(screen.getByRole("button", { name: "Back to the mission sheet" }));
    expect(screen.getByLabelText(ENDURANCE)).toHaveValue("9.0");
    expect(screen.getByLabelText(DESCRIBE)).toHaveValue("half a thought");
  });

  test.each([["opening another run", () => bayRow()],
    ["New design", () => screen.getByRole("button", { name: "New design" })]])(
    "%s leaves the re-run and cancels its requests", async (_name, control) => {
      const { calls, user } = await openEdit(rerunRoutes(new ControlledSse(), BAY_ROUTES));
      const releaseReview = holdRoute(REVIEW);
      await user.click(mainButton("Review changes"));
      await user.click(control());
      await waitFor(() => expect(screen.queryByRole("heading", { name: EDIT_HEADING })).toBeNull());
      await act(async () => { releaseReview(); });
      await waitFor(() => expect(postsTo(calls, REVIEW)).toHaveLength(1));
      expect(postsTo(calls, REVIEW)[0]!.init.signal?.aborted).toBe(true);
      expect(screen.queryByRole("heading", { name: REVIEW_HEADING })).toBeNull();
    });

  test("opening another run shows that run, and its own values when it is edited", async () => {
    const { user } = await openEdit(rerunRoutes(null, BAY_ROUTES));
    await setField(user, ENDURANCE, "3");
    await user.click(bayRow());
    await finishedHeading();
    expect(bayRow()).toHaveAttribute("aria-current", "true");
    expect(coastRow()).not.toHaveAttribute("aria-current");
    await user.click(await screen.findByRole("button", { name: "Edit and re-run" }));
    await heading("Edit and re-run: Bay patrol");
    expect(screen.getByLabelText(ENDURANCE)).toHaveValue("2.5");
  });

  test("an unsent question in the run's chat is still there after Cancel, and only in that run", async () => {
    const { user } = await openResults(rerunRoutes(null, BAY_ROUTES));
    const question = () => screen.findByRole("textbox", { name: "Ask about this design" });
    await user.type(await question(), "Could it fly");
    await user.click(screen.getByRole("button", { name: "Edit and re-run" }));
    await heading(EDIT_HEADING);
    await user.click(mainButton("Cancel"));
    expect(await question()).toHaveValue("Could it fly");
    await user.click(bayRow());
    await waitFor(() => expect(bayRow()).toHaveAttribute("aria-current", "true"));
    await waitFor(async () => expect(await question()).toHaveValue(""));
  });

  test.each([["Cancel", () => mainButton("Cancel")],
    ["New design", () => screen.getByRole("button", { name: "New design" })]])(
    "leaving by %s while the re-run starts lists the job, and never shows it by itself", async (_name, control) => {
      const { routes, watch } = jobOnceTaken(RERUN);
      const { user } = await openResults({ ...rerunRoutes(new ControlledSse()), ...routes });
      await user.click(screen.getByRole("button", { name: /^Select/ }));
      await heading(REVIEW_HEADING);
      const release = holdRoute(RERUN);
      await user.click(mainButton("Re-run"));
      await user.click(control());
      await waitFor(() => expect(screen.queryByRole("heading", { name: REVIEW_HEADING })).toBeNull());
      expect(watch()).toBeNull();
      await act(async () => { release(); }); // only now has the server taken it
      await waitFor(() => expect(watch()).toBeInTheDocument());
      expect(screen.queryByRole("heading", { name: "Designing" })).toBeNull();
    });
});

describe("the screen", () => {
  test("the re-run screen has one status region and no describe box", async () => {
    const { user } = await openEdit();
    const check = (): void => {
      expect(screen.getAllByRole("status")).toHaveLength(1);
      expect(screen.queryByLabelText(DESCRIBE)).toBeNull();
      expect(main().getAllByRole("heading", { level: 2 })).toHaveLength(1);
      expect(coastRow()).toHaveAttribute("aria-current", "true");
    };
    check();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    check();
  });

  test("a run without kit settings says so while it is edited; the caption says it in the review", async () => {
    const note = "This run does not record its kit settings, so the defaults are shown.";
    const { user } = await openEdit(rerunRoutes(null, {
      [`POST ${DRAFT}`]: { status: 200, json: { ...rawManualDraft(), kit_note: note } } }));
    expect(main().getByText(note)).toBeVisible();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    expect(main().queryByText(note)).toBeNull();
  });

  test.each([
    ["kit settings", "kit_note", /^Laser kit settings/, "Laser kit settings · default, not recorded", BED],
    ["assumptions", "assumptions_note", /^Design assumptions/,
      `Design assumptions · ${Object.keys(rawManualDraft().run.design_assumptions).length} at default, not recorded`,
      "Jetson power (W)"],
  ])("a run without recorded %s is never called 'as in the run'", async (_name, key, summary, title, label) => {
    const note = "This run does not record them, so the defaults are shown.";
    const { user } = await openEdit(rerunRoutes(null, {
      [`POST ${DRAFT}`]: { status: 200, json: { ...rawManualDraft(), [key]: note } } }));
    expect(main().getByText(note)).toBeVisible();
    expect(within(sheet()).getByText(summary)).toHaveTextContent(title);
    const section = within(sheet()).getByText(summary).closest("details")!;
    for (const details of [section, ...section.querySelectorAll("details")]) details.open = true;
    expect(markOf(label)).toBe("default, not recorded");
    expect(section).not.toHaveTextContent(/in the run|the run's/);
    await user.clear(within(section).getByLabelText(label));
    await user.type(within(section).getByLabelText(label), "33{Tab}");
    expect(markOf(label)).toMatch(/^changed, default was [\d.]+ (mm|W)$/);
    expect(within(section).getByRole("button", { name: /^Back to the defaults/ })).toBeVisible();
  });

  test("a kit the form cannot hold is kept as it is: said in words, never edited, sent back as nothing", async () => {
    const note = "This run's laser kit settings don't fit the form.";
    const raw = rawManualDraft();
    const draft = { ...raw, kit_note: note, run: { ...raw.run, kit: null }, sheet: { ...raw.sheet, kit: null } };
    const { calls, user } = await openEdit(rerunRoutes(null, { [`POST ${DRAFT}`]: { status: 200, json: draft },
      [`POST ${REVIEW}`]: { status: 200, json: { ...reviewAnswer(), kit: null } } }));
    expect(within(sheet()).getByText(note)).toBeVisible();
    expect(within(sheet()).queryByText(/^Laser kit settings ·/)).toBeNull();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    expect((postsTo(calls, REVIEW)[0]!.body as ReviewBody).kit).toBeNull();
    await user.click(mainButton("Re-run"));
    await waitFor(() => expect(postsTo(calls, RERUN)).toHaveLength(1));
    expect((postsTo(calls, RERUN)[0]!.body as ReviewBody).kit).toBeNull();
  });

  test("a kit form that cannot be read leaves the run's kit as it is, and says so", async () => {
    const schema = { ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null, is_form_damaged: true } };
    const { calls, user } = await openEdit(rerunRoutes(), META_HOST, schema);
    expect(within(sheet()).getByText(/^The laser kit settings can't be shown.*This re-run keeps/)).toBeVisible();
    await user.click(mainButton("Review changes"));
    await heading(REVIEW_HEADING);
    expect((postsTo(calls, REVIEW)[0]!.body as ReviewBody).kit).toEqual(rawManualDraft().run.kit);
  });

  test("the knob boxes show only when the draft has knobs", async () => {
    await openEdit();
    expect(main().queryByRole("group", { name: "Solver settings" })).toBeNull();
  });
});
