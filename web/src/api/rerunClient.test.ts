import { afterEach, describe, expect, test, vi } from "vitest";

import { fakeFetch } from "../test/fakeFetch";
import { MANUAL_DRAFT, RERUN_DRAFT, rawExploreResponse, rawRerunDraft } from "../test/fixtures";
import { asExploreResponse } from "./optionGuards";
import { draftRerun, exploreRun, rerunBody, reviewBody, reviewRerun, startRerun } from "./rerunClient";
import type { EditedSheet, RerunBody, RerunReview } from "./types";

const RUN = `/api/runs/${RERUN_DRAFT.run_id}`;
const REVIEW: RerunReview = RERUN_DRAFT.review!;
/** The proposal's own sheet, as the page holds it before any edit. */
const SHEET: EditedSheet = { ...RERUN_DRAFT.sheet, knobs: { aspect_ratio: 14 } };

afterEach(() => vi.unstubAllGlobals());

describe("exploreRun", () => {
  test("posts without a body and reads the answer; the run id is escaped and the signal passed on", async () => {
    const { calls } = fakeFetch({ "POST /api/runs/a%2Fb/explore": { status: 200, json: rawExploreResponse() } });
    const { signal } = new AbortController();
    await expect(exploreRun("a/b", signal)).resolves.toEqual(asExploreResponse(rawExploreResponse()));
    expect(calls[0]!.init.body).toBeUndefined();
    expect(calls[0]!.init.signal).toBe(signal);
  });

  test("a second explore is refused in the server's words", async () => {
    const message = "Alternatives are already being checked. Try again when that finishes.";
    fakeFetch({ [`POST ${RUN}/explore`]: { status: 409, json: { error: "busy", message, field_errors: [] } } });
    await expect(exploreRun(RERUN_DRAFT.run_id)).rejects.toMatchObject({ status: 409, code: "busy", message });
  });
});

describe("draftRerun", () => {
  test("a proposal sends its change untouched; an edit of the run sends none", async () => {
    const { calls } = fakeFetch({ [`POST ${RUN}/rerun/draft`]: { status: 200, json: rawRerunDraft() } });
    const change = { label: "x", future: null };
    await expect(draftRerun(RERUN_DRAFT.run_id, { source: "chat", change })).resolves.toEqual(RERUN_DRAFT);
    await draftRerun(RERUN_DRAFT.run_id, { source: "manual" });
    expect(calls.map((call) => call.body)).toEqual([{ source: "chat", change }, { source: "manual" }]);
  });
});

describe("the review", () => {
  test("posts the draft's change back as the original, with the whole sheet", async () => {
    const { calls } = fakeFetch({ [`POST ${RUN}/rerun/review`]: { status: 200, json: rawRerunDraft().review } });
    await expect(reviewRerun(RERUN_DRAFT, SHEET)).resolves.toEqual(REVIEW);
    expect(calls[0]!.body).toEqual({ source: "chat", original: rawRerunDraft().change, ...SHEET });
    expect(reviewBody(RERUN_DRAFT, SHEET).original).toBe(RERUN_DRAFT.change);
    expect(reviewBody(MANUAL_DRAFT, { ...MANUAL_DRAFT.sheet, knobs: {} })).toMatchObject({ source: "manual", original: null });
  });

  test("a blank goes as null; a key the sheet left out is a bug, named, and nothing is sent", async () => {
    const { calls } = fakeFetch({});
    const blank = { ...SHEET, requirements: { ...SHEET.requirements, endurance_hours: null } };
    expect(reviewBody(RERUN_DRAFT, blank).requirements.endurance_hours).toBeNull();
    const { endurance_hours, ...requirements } = SHEET.requirements;
    const { battery_reserve_fraction, ...design_assumptions } = SHEET.design_assumptions;
    const { kerf_m, ...values } = SHEET.kit!.values;
    expect([endurance_hours, battery_reserve_fraction, kerf_m]).not.toContain(undefined);
    const short: EditedSheet = { requirements, design_assumptions, knobs: {}, kit: { ...SHEET.kit!, values } };
    await expect(reviewRerun(RERUN_DRAFT, short)).rejects.toThrow(
      "The sheet left out: endurance_hours, battery_reserve_fraction, aspect_ratio, kerf_m");
    expect(calls).toEqual([]);
  });

  test("a refused review keeps every field error", async () => {
    const field_errors = ["Endurance (h): enter a number", "Laser kit: Bed width (mm): enter a number"];
    fakeFetch({ [`POST ${RUN}/rerun/review`]: { status: 422, json: { error: "invalid", message: "No.", field_errors } } });
    await expect(reviewRerun(RERUN_DRAFT, SHEET)).rejects.toMatchObject({ status: 422, fieldErrors: field_errors });
  });
});

describe("the re-run", () => {
  test("runs the review's own change and kit, never the draft's", async () => {
    const { calls } = fakeFetch({ [`POST ${RUN}/rerun`]: { status: 202, json: { job_id: "j9", clarification: null } } });
    await expect(startRerun(RERUN_DRAFT, REVIEW, null)).resolves.toEqual({ job_id: "j9", clarification: null });
    expect(calls[0]!.body).toEqual({ source: "chat", change: rawRerunDraft().review.change, kit: rawRerunDraft().review.kit });
    const body = rerunBody(RERUN_DRAFT, REVIEW, null);
    expect(body.change).toBe(REVIEW.change);
    expect(body.kit).toBe(REVIEW.kit);
  });

  test("a depth is sent only for a run that records none", () => {
    expect(rerunBody(RERUN_DRAFT, REVIEW, "full")).not.toHaveProperty("depth");
    const unrecorded = { ...RERUN_DRAFT, depth: { recorded: null, text: "?", problem: null } };
    expect(rerunBody(unrecorded, REVIEW, "full").depth).toBe("full");
    expect(rerunBody(unrecorded, REVIEW, null)).not.toHaveProperty("depth"); // the server asks for it in words
  });

  test("the compiler refuses a draft's change or the sheet's kit where the reviewed ones belong", () => {
    const good: RerunBody = { source: "chat", change: REVIEW.change, kit: REVIEW.kit };
    // @ts-expect-error: the draft's change was not reviewed
    const draftChange: RerunBody = { ...good, change: RERUN_DRAFT.change! };
    // @ts-expect-error: an option's or a chat proposal's change was not reviewed
    const plainChange: RerunBody = { ...good, change: { label: "x" } };
    // @ts-expect-error: the sheet's kit was not reviewed
    const sheetKit: RerunBody = { ...good, kit: RERUN_DRAFT.sheet.kit };
    // @ts-expect-error: the re-run needs the kit
    const noKit: RerunBody = { source: "chat", change: REVIEW.change };
    // @ts-expect-error: the review's original is the draft's change, not the reviewed one
    const original: ReturnType<typeof reviewBody> = { ...reviewBody(RERUN_DRAFT, SHEET), original: REVIEW.change };
    // @ts-expect-error: a proposal needs its change
    const draft: Parameters<typeof draftRerun>[1] = { source: "chat" };
    expect([draftChange, plainChange, sheetKit, noKit, original, draft]).toHaveLength(6);
  });
});
