/**
 * Explore, and edit and re-run a finished design. The bodies are built here, from the draft and the review, so that a
 * screen cannot send the wrong part: the review gets the draft's `change` back as its `original`, and the re-run gets
 * the review's `change` and `kit`, never the draft's.
 */
import { postJson } from "./client";
import { asRunStart } from "./guards";
import { asExploreResponse } from "./optionGuards";
import { asRerunDraft, asRerunReview } from "./rerunGuards";
import type { DraftBody, EditedSheet, ExploreResponse, RerunBody, RerunDraft, RerunReview, ReviewBody, RunDepth,
  RunStartResponse } from "./types";

function runPath(runId: string, action: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/${action}`;
}

/** Check what would make the design lighter. It can take minutes, and the server finishes and saves it even if aborted. */
export function exploreRun(runId: string, signal?: AbortSignal): Promise<ExploreResponse> {
  return postJson(runPath(runId, "explore"), undefined, asExploreResponse, signal);
}

export function draftRerun(runId: string, body: DraftBody, signal?: AbortSignal): Promise<RerunDraft> {
  return postJson(runPath(runId, "rerun/draft"), body, asRerunDraft, signal);
}

/** The keys of `expected` that `sent` does not hold. A blank is null and counts as held; undefined never reaches JSON. */
function leftOut(expected: readonly string[], sent: Readonly<Record<string, unknown>>): string[] {
  return expected.filter((key) => !Object.hasOwn(sent, key) || sent[key] === undefined);
}

/**
 * The review's request. The server reads a missing value as blank and would answer "enter a number" for a box the user
 * can see filled, so a sheet that leaves one out is a bug here and throws, naming it.
 */
export function reviewBody(draft: RerunDraft, sheet: EditedSheet): ReviewBody {
  const { requirements, design_assumptions, knobs, kit } = sheet;
  const missing = [
    ...leftOut(Object.keys(draft.sheet.requirements), requirements),
    ...leftOut(Object.keys(draft.sheet.design_assumptions), design_assumptions),
    ...leftOut(draft.knobs.map((knob) => knob.key), knobs),
    ...leftOut(Object.keys(draft.sheet.kit?.values ?? {}), kit?.values ?? {}),
  ];
  if (missing.length > 0) throw new Error(`The sheet left out: ${missing.join(", ")}`);
  return { source: draft.source, original: draft.change, requirements, design_assumptions, knobs, kit };
}

/** The sheet's changes as old -> new rows. A refusal (422) lists every problem in `fieldErrors`. */
export async function reviewRerun(draft: RerunDraft, sheet: EditedSheet, signal?: AbortSignal): Promise<RerunReview> {
  return postJson(runPath(draft.run_id, "rerun/review"), reviewBody(draft, sheet), asRerunReview, signal);
}

/** The re-run's request. `depth` is the user's choice for a run that records none; a recorded depth is kept. */
export function rerunBody(draft: RerunDraft, review: RerunReview, depth: RunDepth | null): RerunBody {
  const body: RerunBody = { source: draft.source, change: review.change, kit: review.kit };
  return draft.depth.recorded === null && depth !== null ? { ...body, depth } : body;
}

export function startRerun(draft: RerunDraft, review: RerunReview, depth: RunDepth | null,
  signal?: AbortSignal): Promise<RunStartResponse> {
  return postJson(runPath(draft.run_id, "rerun"), rerunBody(draft, review, depth), asRunStart, signal);
}
