/** The Phase 1 API's JSON, mirrored exactly. `guards.ts` checks each response against these shapes at run time. */

export type Origin = "chat" | "user" | "reference" | "default";
/**
 * A JSON list or object in the schema's defaults. The sheet does not render it; it travels back to the server unchanged
 * in the run's requirements, so a field a newer server adds never breaks the page.
 */
export type OpaqueValue = readonly unknown[] | { readonly [key: string]: unknown };
export type FieldValue = string | number | boolean | null | OpaqueValue;
export type RunDepth = "quick" | "full_no_flight" | "full";

export interface NumberFieldSpec {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  /** printf-style, e.g. "%.1f": the only formatting the browser applies. */
  format: string;
}

export interface SchemaSection {
  title: string;
  fields: NumberFieldSpec[];
}

export interface LayoutSection {
  title: string;
  keys: string[];
}

export interface ChoiceOption {
  /** Strings mostly; `group_constraint` also offers numbers (1, 2, 3), which stay numbers. */
  value: string | number;
  label: string;
}

export interface PayloadSpec {
  value: string;
  label: string;
  mass_kg: number | null;
  power_w: number | null;
}

export interface AssumptionFieldSpec {
  key: string;
  label: string;
  default: number;
}

export interface AssumptionGroup {
  title: string;
  help: string;
  fields: AssumptionFieldSpec[];
}

export interface JsonSchemaNumber {
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  description?: string;
}

export interface Schema {
  sections: SchemaSection[];
  layout: LayoutSection[];
  choices: Record<string, ChoiceOption[]>;
  payloads: PayloadSpec[];
  labels: Record<string, string>;
  defaults: Record<string, FieldValue>;
  assumptions: { groups: AssumptionGroup[]; json_schema: { properties: Record<string, JsonSchemaNumber> } };
  fabrication: { defaults: Record<string, unknown> };
  limits: { description_max_chars: number; mission_name_max_chars: number | null };
}

export interface DepthOption {
  id: RunDepth;
  label: string;
  available: boolean;
  hint: string | null;
}

export interface Meta {
  llm: { available: boolean; label: string | null; problem: string | null };
  toolchain: { aero_cad: boolean; sitl: boolean };
  depths: DepthOption[];
}

export interface Reference {
  id: string;
  name: string;
  requirements: Record<string, FieldValue>;
  image_url: string | null;
}

export interface ParseChip {
  field: string;
  label: string;
  text: string;
}

export interface ParseResponse {
  status: "ok" | "clarification";
  fields: Record<string, FieldValue>;
  chips: ParseChip[];
  notes: string[];
  /** One entry per note: the sheet fields that note is about (empty for a general note). */
  note_fields: string[][];
  clarification: string | null;
}

export interface RunRequestBody {
  requirements: Record<string, FieldValue>;
  depth: RunDepth;
  parse_notes: string[];
  source: "form" | "description";
  design_assumptions?: Record<string, number>;
}

export interface RunStartResponse {
  job_id: string | null;
  clarification: string | null;
}

export interface RunListItem {
  run_id: string;
  mission_name: string;
  created_utc: string | null;
  /** Any string: "converged", "error" and statuses this client has never seen render with `status_label`. */
  status: string;
  status_label: string;
  /** Usually a RunDepth, but any string: a newer server's depth must not break the history list. */
  depth: string | null;
  iterations: number | null;
  parent_run_id: string | null;
  change_label: string | null;
}

export interface RunPage {
  items: RunListItem[];
  page: number;
  page_size: number;
  total: number;
  has_more: boolean;
}

export interface ErrorBody {
  error: string;
  message: string;
  field_errors: string[];
}

// ---- job events (GET /api/jobs/{id}/events) ----------------------------------------------------------------------

/** One parsed server-sent-events block: `id` is null when the block has none (a `clock` block). */
export interface SseMessage {
  id: string | null;
  event: string;
  data: string;
}

export interface PlannedStep {
  step_id: string;
  text: string;
}

export type CardTone = "ok" | "fail" | "info";

export interface StageCardLine {
  label: string;
  value: string;
}

export interface StageCard {
  stage: string;
  title: string;
  tone: CardTone;
  headline: string;
  lines: StageCardLine[];
  notes: string[];
}

export type JobEvent =
  | { seq: number; kind: "queued"; data: { position: number } }
  | { seq: number; kind: "started"; data: { steps: PlannedStep[] } }
  | {
      seq: number;
      kind: "step";
      data: { step_id: string; index: number; total: number; text: string; label: string; elapsed_s: number; raw: string };
    }
  | { seq: number; kind: "log"; data: { text: string; elapsed_s: number | null } }
  | { seq: number; kind: "stage"; data: { run_id: string; name: string; card: StageCard | null } }
  | {
      seq: number;
      kind: "done";
      data: { run_id: string | null; status: string; status_label: string; message: string | null; elapsed_s: number | null };
    }
  | { seq: number; kind: "error"; data: { error: string; message: string; elapsed_s: number | null } };

export type TerminalEvent = Extract<JobEvent, { kind: "done" | "error" }>;

/** The server's elapsed clock between steps. It has no id and no seq. */
export interface ClockReading {
  kind: "clock";
  elapsed_s: number;
}

/** A job from GET /api/jobs: one that has not finished. */
export interface ActiveJob {
  job_id: string;
  state: "queued" | "running";
  run_id: string | null;
  mission_name: string;
}

/** What the client needs from GET /api/runs/{id} to say how a run ended. */
export interface RunStatusBody {
  run_id: string;
  status: string;
  /** `summary.verdict.label` when the run produced a design, else null. */
  status_label: string | null;
  message: string | null;
}
