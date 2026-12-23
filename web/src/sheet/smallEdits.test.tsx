/**
 * The sheet's marks against the server's review: after an edit, the rows marked as changed are exactly the review's,
 * with its numbers. The answers are the server's own (tests/test_web_small_edits.py).
 */
import { render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import type { FieldValue, KitForm } from "../api/types";
import { isKnobChanged, knobErrors, initRerun, rerunReducer } from "../rerun/rerunState";
import { MANUAL_DRAFT, RERUN_DRAFT, SCHEMA, SMALL_EDITS, type SmallEdit } from "../test/fixtures";
import { ARK_NOTE } from "./arkStack";
import { assumptionInputId, buildAssumptionGroups } from "./assumptionModel";
import { AssumptionsSection } from "./AssumptionsSection";
import { changedKitCount, kitErrorKey, kitInputId } from "./kitModel";
import { KitSection } from "./KitSection";
import { MissionSheet } from "./MissionSheet";
import { RUN_WORDS } from "./rowMarks";
import { buildSheetModel, fieldInputId } from "./sheetModel";

const MODEL = buildSheetModel(SCHEMA);
const FORM = SCHEMA.fabrication.form!;
const { run } = MANUAL_DRAFT;
const RUN_KIT = run.kit!;
const NO_ERRORS = new Map<string, string>();
const JETSON = "Jetson companion computer";

/** The run's kit with one value changed, and the id of the edited control. */
function editedKit(key: string, value: FieldValue): { kit: KitForm; id: string } {
  if (Object.hasOwn(RUN_KIT.values, key)) {
    return { kit: { ...RUN_KIT, values: { ...RUN_KIT.values, [key]: value as number | null } }, id: kitInputId(key) };
  }
  if (!key.includes(".")) return { kit: { ...RUN_KIT, [key]: value }, id: kitInputId(key) };
  const [table, row, column] = key.split(".") as ["sheets" | "tubes", string, string];
  const columns = FORM.tables.find((spec) => spec.key === table)!.columns;
  const rows = RUN_KIT[table].map((cells, i) =>
    (i === Number(row) ? { ...cells, [column]: value as string | number } : cells));
  return { kit: { ...RUN_KIT, [table]: rows },
    id: kitInputId(kitErrorKey(table, Number(row), columns.findIndex(({ name }) => name === column))) };
}

function renderRequirements(edit: SmallEdit): void {
  const own = { ...run.requirements, ...SMALL_EDITS.runs[edit.run] };
  render(<MissionSheet model={MODEL} values={{ ...own, ...edit.values }} origins={{}} errors={NO_ERRORS}
    runMarks={{ values: own, start: own, locked: {} }} onEdit={vi.fn()} collapsed={false}
    onToggleCollapsed={vi.fn()} />);
}

/** The labels of the rows marked as changed. */
function markedLabels(): string[] {
  return [...document.querySelectorAll<HTMLElement>(".sheet-row, .kit-stock")]
    .filter((row) => row.querySelector(".sheet-origin")!.textContent!.startsWith("changed"))
    .map((row) => row.querySelector("label, legend span")!.textContent!);
}

const markOf = (input: HTMLElement): string =>
  input.closest(".sheet-row, .kit-stock")!.querySelector(".sheet-origin")!.textContent!;

/** A single number's box and mark hold the review's numbers. */
function expectNumbers(edit: SmallEdit, id: string): void {
  const [value] = Object.values(edit.values);
  if (typeof value !== "number" || edit.rows.length !== 1 || id.startsWith("kit-tubes")) return;
  const input = document.getElementById(id) as HTMLInputElement;
  if (input.tagName !== "INPUT") return; // a numbered choice
  const [, was, now] = edit.rows[0]!;
  expect(input.value).toBe(String(value));
  expect(Number(input.value)).toBe(Number(now));
  expect(parseFloat(markOf(input).replace("changed, was ", ""))).toBe(Number(was));
}

const cases = (part: SmallEdit["part"]) => SMALL_EDITS.edits.filter((edit) => edit.part === part)
  .map((edit) => [`${edit.run} run, ${JSON.stringify(edit.values)}`, edit] as const);

test.each(cases("requirements"))("%s", (_name, edit) => {
  renderRequirements(edit);
  const keys = Object.keys(edit.values);
  const expected = edit.refused === null ? edit.rows.map(([label]) => label!)
    : keys.map((key) => MODEL.byKey.get(key)!.label); // refused, but not what the run has
  expect(markedLabels().sort()).toEqual([...expected].sort());
  expectNumbers(edit, fieldInputId(keys[0]!));
  // No row reads "changed, was yes" beside a switch that is on.
  for (const box of screen.getAllByRole<HTMLInputElement>("switch")) {
    expect(markOf(box)).not.toBe(`changed, was ${box.checked ? "yes" : "no"}`);
  }
});

test.each(cases("design_assumptions"))("%s", (_name, edit) => {
  render(<AssumptionsSection groups={buildAssumptionGroups(SCHEMA)} words={RUN_WORDS} errors={NO_ERRORS}
    values={{ ...run.design_assumptions, ...(edit.values as Record<string, number | null>) }}
    defaults={run.design_assumptions} onChange={vi.fn()} onReset={vi.fn()} />);
  expect(markedLabels()).toHaveLength(edit.refused === null ? edit.rows.length : 1);
  expectNumbers(edit, assumptionInputId(Object.keys(edit.values)[0]!));
});

test.each(cases("kit"))("%s", (_name, edit) => {
  const [[key, value]] = Object.entries(edit.values) as [[string, FieldValue]];
  const { kit, id } = editedKit(key, value);
  render(<KitSection form={FORM} kit={kit} base={RUN_KIT} words={RUN_WORDS} errors={NO_ERRORS} onChange={vi.fn()}
    onReset={vi.fn()} />);
  const count = edit.refused === null ? edit.rows.length : 1;
  expect(changedKitCount(kit, RUN_KIT)).toBe(count);
  expect(markedLabels()).toHaveLength(count);
  expectNumbers(edit, id);
});

test.each(cases("knobs"))("%s", (_name, edit) => {
  const [[key, value]] = Object.entries(edit.values) as [[string, number | null]];
  const knob = { ...RERUN_DRAFT.knobs[0]!, run_value: 14, value: 14 };
  expect(knob.key).toBe(key);
  const state = rerunReducer(initRerun({ ...MANUAL_DRAFT, knobs: [knob] }, null), { type: "setKnob", key, value });
  expect(isKnobChanged(knob, state.knobs[key]!)).toBe(edit.rows.length === 1 || edit.refused !== null);
  expect(knobErrors(state).size).toBe(edit.refused === null ? 0 : 1);
});

test("every kind of run and part is covered, with rows, without and refused", () => {
  const { runs, edits } = SMALL_EDITS;
  for (const name of Object.keys(runs)) expect(edits.some((edit) => edit.run === name)).toBe(true);
  expect(within(document.body).queryByText(ARK_NOTE)).toBeNull();
  for (const part of ["requirements", "design_assumptions", "kit", "knobs"] as const) {
    const of = edits.filter((edit) => edit.part === part);
    expect([of.some((e) => e.rows.length > 0), of.some((e) => e.rows.length === 0 && e.refused === null),
      of.some((e) => e.refused !== null)]).toEqual([true, true, true]);
  }
  expect(edits.some(({ rows }) => rows.some(([label]) => label === JETSON))).toBe(true);
});
