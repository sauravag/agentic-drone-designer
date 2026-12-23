/** The re-run screen by itself: what each step shows, all of it as text. The flow is tested in app/rerun.test.tsx. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import type { RerunDraft } from "../api/types";
import { MANUAL_DRAFT, RERUN_DRAFT } from "../test/fixtures";
import { initRerun } from "./rerunState";
import { RerunScreen } from "./RerunScreen";
import type { Rerun } from "./useRerun";

const HOSTILE = "<img src=x onerror=alert(1)>";

function show(draft: RerunDraft, over: Partial<Rerun> = {}) {
  const rerun: Rerun = { state: initRerun(draft, null), problems: [], notice: null, isReviewing: false,
    isStarting: false, spoken: "", edit: vi.fn(), onTyping: vi.fn(), review: vi.fn(), start: vi.fn(), ...over };
  const [onEditValues, onCancel] = [vi.fn(), vi.fn()];
  render(<RerunScreen rerun={rerun} draft={draft} missionName={HOSTILE} depthText="Quick" knobErrors={new Map()}
    reviewButton={<button type="button">Review changes</button>} onEditValues={onEditValues} onCancel={onCancel} />);
  return { rerun, onEditValues, onCancel, user: userEvent.setup() };
}

test("the edit step: the heading, where to edit, and what can be done", async () => {
  const { onCancel, user } = show(MANUAL_DRAFT);
  expect(screen.getByRole("heading", { level: 2, name: `Edit and re-run: ${HOSTILE}` })).toHaveFocus();
  expect(screen.getByText(/^Change any value in the mission sheet.*Nothing runs until you press Re-run\.$/))
    .toBeVisible();
  expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(["Review changes", "Cancel"]);
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onCancel).toHaveBeenCalledOnce();
});

test("the review step: the caption in sight, a row per changed input, the depth and three choices", async () => {
  const caption = `${RERUN_DRAFT.review!.caption} ${HOSTILE}`;
  const { onEditValues, rerun, user } = show({ ...RERUN_DRAFT, review: { ...RERUN_DRAFT.review!, caption,
    rows: { columns: ["Input", "This run", "New run"], rows: [["Payload", HOSTILE, "x".repeat(300)]] } } });
  expect(screen.getByText(caption)).toBeVisible();
  expect(screen.getByText(caption)).not.toHaveClass("visually-hidden");
  const table = within(screen.getByRole("table", { name: "What changes" }));
  expect(table.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(["Input", "This run", "New run"]);
  expect(table.getByRole("rowheader", { name: "Payload" })).toBeInTheDocument();
  expect(table.getByRole("cell", { name: HOSTILE })).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByText("How thorough: Quick")).toBeVisible();
  expect(screen.getAllByRole("button").map((button) => button.textContent))
    .toEqual(["Re-run", "Edit the values", "Cancel"]);
  await user.click(screen.getByRole("button", { name: "Re-run" }));
  expect(rerun.start).toHaveBeenCalledOnce();
  await user.click(screen.getByRole("button", { name: "Edit the values" }));
  expect(onEditValues).toHaveBeenCalledOnce();
});

test("a knob's box edits its own value", async () => {
  const { rerun, user } = show({ ...RERUN_DRAFT, review: null });
  const box = within(screen.getByRole("group", { name: "Solver settings" })).getByLabelText("Aspect ratio");
  expect(box).toHaveAccessibleDescription("changed, was 12 4–25");
  await user.clear(box);
  await user.type(box, "15{Enter}");
  expect(rerun.edit).toHaveBeenLastCalledWith({ type: "setKnob", key: "aspect_ratio", value: 15 });
});
