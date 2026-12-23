/**
 * Test data. `schema.json`, `references.json` and `rerun_draft.json` are written from the real API by
 * `python -m scripts.dump_web_fixtures` (tests/test_web_fixtures.py fails when they go stale), and
 * `explore_response.json` is the route's own answer (tests/test_web_rerun_fixture.py). Everything else here is hand-made.
 */
import { asReferences, asSchema } from "../../api/guards";
import { toStreamItem } from "../../api/jobEventGuards";
import { asRerunDraft } from "../../api/rerunGuards";
import { asRunDetail } from "../../api/runDetailGuards";
import type {
  FieldValue, JobEvent, Meta, ParseResponse, Reference, RerunDraft, RunDetail, RunPage, Schema,
} from "../../api/types";
import { asSceneData } from "../../viewer3d/sceneGuards";
import type { SceneData } from "../../viewer3d/sceneTypes";
import exploreResponseJson from "./explore_response.json";
import jobEventsJson from "./job_events.json";
import referencesJson from "./references.json";
import rerunDraftJson from "./rerun_draft.json";
import smallEditsJson from "./small_edits.json";
import runDetailJson from "./run_detail.json";
import sceneJson from "./scene.json";
import schemaJson from "./schema.json";

export const SCHEMA: Schema = asSchema(schemaJson);
export const REFERENCES: Reference[] = asReferences(referencesJson);

const DOCKER_HINT = "Needs the Docker image: docker compose up ui";
const QUICK_LABEL = "Quick check (seconds)";
const FULL_NO_FLIGHT_LABEL = "Full design (minutes)";
const FULL_LABEL = "Full design with simulated flight (minutes)";

/** A host install: no LLM key, no OpenVSP or SITL, so only the quick check can run. */
export const META_HOST: Meta = {
  llm: { available: false, label: null, problem: "No LLM key is set." },
  toolchain: { aero_cad: false, sitl: false },
  depths: [
    { id: "quick", label: QUICK_LABEL, available: true, hint: null },
    { id: "full_no_flight", label: FULL_NO_FLIGHT_LABEL, available: false, hint: DOCKER_HINT },
    { id: "full", label: FULL_LABEL, available: false, hint: DOCKER_HINT },
  ],
};

/** The Docker image with an LLM configured: every depth can run. */
export const META_DOCKER: Meta = {
  llm: { available: true, label: "OpenRouter · test-model", problem: null },
  toolchain: { aero_cad: true, sitl: true },
  depths: [
    { id: "quick", label: QUICK_LABEL, available: true, hint: null },
    { id: "full_no_flight", label: FULL_NO_FLIGHT_LABEL, available: true, hint: null },
    { id: "full", label: FULL_LABEL, available: true, hint: null },
  ],
};

/** src/ui/run_folder.py FAILED_RUN_MESSAGE: what GET /api/runs gives a failed row (and its run JSON). */
export const FAILED_ROW_MESSAGE = "This run stopped with an internal error; details are in the server log.";

/** History with a known status, the Phase 1 "error" status and one this client has never seen. */
export const RUN_PAGE: RunPage = {
  items: [
    {
      run_id: "20261218T090000Z-coast",
      mission_name: "Coast watch",
      created_utc: "2026-12-18T09:00:00Z",
      status: "converged",
      status_label: "Works",
      depth: "full",
      iterations: 3,
      parent_run_id: null,
      change_label: null,
      change_text: null,
      message: null,
    },
    {
      run_id: "20261218T080000Z-ridge",
      mission_name: "Ridge survey",
      created_utc: "2026-12-18T08:00:00Z",
      status: "error",
      status_label: "Error",
      depth: "quick",
      iterations: null,
      parent_run_id: null,
      change_label: null,
      change_text: "from description",
      message: FAILED_ROW_MESSAGE,
    },
    {
      run_id: "20261218T070000Z-odd",
      mission_name: "Odd one",
      created_utc: null,
      status: "mystery",
      status_label: "Mystery",
      depth: null,
      iterations: null,
      parent_run_id: "20261218T080000Z-ridge",
      change_label: "Longer endurance",
      change_text: "Longer endurance (from run 20261218T080000Z-ridge, edited)",
      message: null,
    },
  ],
  page: 1,
  page_size: 50,
  total: 3,
  has_more: false,
};

/** Page 2 of the history: one older run, so a "Show more" fetch has something to append. */
export const RUN_PAGE_2: RunPage = {
  items: [
    {
      run_id: "20261217T090000Z-older",
      mission_name: "Older mission",
      created_utc: "2026-12-17T09:00:00Z",
      status: "converged",
      status_label: "Works",
      depth: "full",
      iterations: 2,
      parent_run_id: null,
      change_label: null,
      change_text: null,
      message: null,
    },
  ],
  page: 2,
  page_size: 50,
  total: 4,
  has_more: false,
};

const EXTRA_CHOICE_KEY = "a_future_choice";

/**
 * The schema plus a choice field the client has never heard of (as a newer server might send), to prove the sheet
 * renders whatever the schema holds. With `placeIn`, the field goes into that layout section after its first key;
 * without it the field is unplaced.
 */
export function withExtraChoiceField(schema: Schema, placeIn?: string): Schema {
  return {
    ...schema,
    choices: {
      ...schema.choices,
      [EXTRA_CHOICE_KEY]: [
        { value: "unstated", label: "Not stated" },
        { value: "eo", label: "EO camera" },
      ],
    },
    labels: { ...schema.labels, [EXTRA_CHOICE_KEY]: "A future choice" },
    defaults: { ...schema.defaults, [EXTRA_CHOICE_KEY]: "unstated" },
    layout: schema.layout.map((section) =>
      section.title === placeIn
        ? { ...section, keys: [...section.keys.slice(0, 1), EXTRA_CHOICE_KEY, ...section.keys.slice(1)] }
        : section,
    ),
  };
}

/** A parse answer: "ok" with nothing filled unless overridden; `note_fields` defaults to one [] per note. */
export function parseResponse(overrides: Partial<ParseResponse>): ParseResponse {
  const notes = overrides.notes ?? [];
  return {
    status: "ok",
    fields: {},
    chips: [],
    notes,
    note_fields: notes.map(() => []),
    clarification: null,
    ...overrides,
  };
}

/** The raw events of a whole fixture run (seq 0..20), exactly as the server's JSON has them. */
export const RAW_JOB_EVENTS: readonly { seq: number; kind: string; data: unknown }[] = jobEventsJson;

/** The same events after the guard, as the app sees them. */
export const JOB_EVENTS: JobEvent[] = RAW_JOB_EVENTS.map((raw) => {
  const read = toStreamItem({ id: String(raw.seq), event: raw.kind, data: JSON.stringify(raw.data) });
  if (read === null || read.kind === "clock") throw new Error(`fixture event ${raw.seq} did not read`);
  return read;
});

/** An SSE body formatted as `format_sse` does: `id`, `event`, `data` lines and a blank line per event, then `tail`. */
export function sseBody(events: readonly { seq: number; kind: string; data: unknown }[], tail = ""): string {
  const blocks = events.map((e) => `id: ${e.seq}\nevent: ${e.kind}\ndata: ${JSON.stringify(e.data)}\n\n`);
  return blocks.join("") + tail;
}

/** The run JSON of the fixture run (the `done` run of the job events), exactly as the server's JSON has it. */
export const RAW_RUN_DETAIL: Record<string, unknown> = runDetailJson;

/** The same run after the guard, as the app sees it. */
export const RUN_DETAIL: RunDetail = asRunDetail(RAW_RUN_DETAIL);

/** A fresh copy of the raw run JSON for a test to damage. Loosely typed on purpose: tests plant wrong values. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function rawRunDetail(): Record<string, any> {
  return structuredClone(RAW_RUN_DETAIL);
}

/** A fresh copy of an explore's raw answer: one alternative that closes and one that does not, both holding markup. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function rawExploreResponse(): Record<string, any> {
  return structuredClone(exploreResponseJson);
}

/**
 * A fresh copy of the raw draft the server gives for a chat proposal on the "Coast watch" run (endurance 2 -> 3, aspect
 * ratio 12 -> 14, a label holding markup), with its review.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function rawRerunDraft(): Record<string, any> {
  return structuredClone(rerunDraftJson);
}

/** The draft of an edit of the same run by hand (tests/test_web_rerun_fixture.py checks it is what the server sends). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function rawManualDraft(): Record<string, any> {
  const raw = rawRerunDraft();
  return { ...raw, source: "manual", change: null, sheet: structuredClone(raw.run), knobs: [], review: null };
}

/** The same drafts after the guard, as the app sees them. */
export const RERUN_DRAFT: RerunDraft = asRerunDraft(rawRerunDraft());
export const MANUAL_DRAFT: RerunDraft = asRerunDraft(rawManualDraft());

/** Some values of a run's sheet changed, and the review's answer. */
export interface SmallEdit {
  /** A key of `SMALL_EDITS.runs`. */
  run: string;
  part: "requirements" | "design_assumptions" | "kit" | "knobs";
  /** By field, assumption, knob, kit setting or list; a kit cell's key is "table.row.column". */
  values: Record<string, FieldValue>;
  /** The review's rows; none where it says nothing changed. */
  rows: string[][];
  /** The field errors, when the review refuses the sheet. */
  refused: string[] | null;
}

export interface SmallEdits {
  /** Each run's inputs, over those of `MANUAL_DRAFT`'s run. */
  runs: Record<string, Record<string, FieldValue>>;
  edits: SmallEdit[];
}

/** tests/test_web_small_edits.py keeps the answers the server's. */
export const SMALL_EDITS = smallEditsJson as unknown as SmallEdits;

/**
 * The scene JSON of a planted model (tests/test_web_scene_fixture.py keeps its keys the server's): a one-triangle skin,
 * a one-triangle component whose name is markup (it must reach the page as text) and a 20-sample replay with pose,
 * its times written as literals so the replay ends exactly at 1.9 s (L12).
 */
export const RAW_SCENE: Record<string, unknown> = sceneJson;

/** The same scene after the guard, as the 3D view sees it. */
export const SCENE: SceneData = asSceneData(RAW_SCENE);

/** A fresh copy of the raw scene JSON for a test to damage. Loosely typed on purpose: tests plant wrong values. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function rawScene(): Record<string, any> {
  return structuredClone(RAW_SCENE);
}
