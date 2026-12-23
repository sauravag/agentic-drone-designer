/**
 * The sheet's marks against the server's review: for each small edit, a mark shows exactly when the review has a row
 * for it, with the row's numbers. The rows are the server's own (tests/test_web_small_edits.py).
 */
import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import type { KitForm } from "../api/types";
import { MANUAL_DRAFT, SCHEMA, SMALL_EDITS, type SmallEdit } from "../test/fixtures";
import { assumptionInputId, buildAssumptionGroups } from "./assumptionModel";
import { AssumptionsSection } from "./AssumptionsSection";
import { changedKitCount, kitErrorKey, kitInputId } from "./kitModel";
import { KitSection } from "./KitSection";
import { MissionSheet } from "./MissionSheet";
import { RUN_WORDS } from "./rowMarks";
import { buildSheetModel, fieldInputId } from "./sheetModel";

const { run } = MANUAL_DRAFT;
const FORM = SCHEMA.fabrication.form!;

/** The run's kit with the edit in it, and the id of the edited control. */
function editedKit({ key, value }: SmallEdit): { kit: KitForm; id: string } {
  if (Object.hasOwn(run.kit.values, key)) {
    return { kit: { ...run.kit, values: { ...run.kit.values, [key]: Number(value) } }, id: kitInputId(key) };
  }
  if (!key.includes(".")) return { kit: { ...run.kit, [key]: value }, id: kitInputId(key) };
  const [table, row, column] = key.split(".") as ["sheets" | "tubes", string, string];
  const columns = FORM.tables.find((spec) => spec.key === table)!.columns;
  const rows = run.kit[table].map((cells, i) => (i === Number(row) ? { ...cells, [column]: value } : cells));
  return { kit: { ...run.kit, [table]: rows },
    id: kitInputId(kitErrorKey(table, Number(row), columns.findIndex(({ name }) => name === column))) };
}

/** Draws the sheet with the edit; returns the id of the edited control. */
function renderEdited(edit: SmallEdit): string {
  const { part, key, value } = edit;
  const none = new Map<string, string>();
  if (part === "requirements") {
    render(<MissionSheet model={buildSheetModel(SCHEMA)} values={{ ...run.requirements, [key]: value }} origins={{}}
      errors={none} runMarks={{ values: run.requirements, start: run.requirements, locked: {} }} onEdit={vi.fn()} collapsed={false}
      onToggleCollapsed={vi.fn()} />);
    return fieldInputId(key);
  }
  if (part === "design_assumptions") {
    render(<AssumptionsSection groups={buildAssumptionGroups(SCHEMA)} words={RUN_WORDS} errors={none}
      values={{ ...run.design_assumptions, [key]: Number(value) }} defaults={run.design_assumptions}
      onChange={vi.fn()} onReset={vi.fn()} />);
    return assumptionInputId(key);
  }
  const { kit, id } = editedKit(edit);
  render(<KitSection form={FORM} kit={kit} base={run.kit} words={RUN_WORDS} errors={none} onChange={vi.fn()}
    onReset={vi.fn()} />);
  expect(changedKitCount(kit, run.kit)).toBe(edit.row === null ? 0 : 1);
  return id;
}

test.each(SMALL_EDITS.map((edit) => [edit.key, edit.value, edit] as const))("%s: %s", (_key, _value, edit) => {
  const box = document.getElementById.bind(document);
  const id = renderEdited(edit);
  const input = box(id) as HTMLInputElement;
  const marked = input.closest(".sheet-row, .kit-stock")!;
  const mark = marked.querySelector(".sheet-origin")!.textContent!;
  if (edit.row === null) {
    expect(mark).toBe("as in the run");
    expect(screen.queryByText(/^changed, was/)).toBeNull();
    return;
  }
  expect(mark).toMatch(/^changed/);
  if (typeof edit.value !== "number" || edit.key.includes(".")) return; // a list or a table: its row counts entries
  const [, was, now] = edit.row;
  expect(input.value).toBe(String(edit.value));
  expect(Number(input.value)).toBe(Number(now));
  expect(parseFloat(mark.replace("changed, was ", ""))).toBe(Number(was));
});
