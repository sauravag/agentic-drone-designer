import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer } from "react";
import { expect, test, vi } from "vitest";

import type { FieldValue, RunDepth } from "../api/types";
import { initMission, missionReducer } from "../mission/missionState";
import { assumptionErrors } from "../sheet/assumptionModel";
import { buildAssumptionGroups } from "../sheet/assumptionModel";
import { MissionAssumptions } from "../sheet/MissionAssumptions";
import { MissionSheet } from "../sheet/MissionSheet";
import { buildSheetModel } from "../sheet/sheetModel";
import { SCHEMA } from "../test/fixtures";
import { DesignButton } from "./DesignButton";
import { useDesignGate } from "./useDesignGate";

const MODEL = buildSheetModel(SCHEMA);
const GROUPS = buildAssumptionGroups(SCHEMA);
const C_RATE = "Li-ion power-cell max discharge (C)";

/** The sheet, its assumptions and Design aircraft, wired as the shell wires them. */
function Setup({ depth = "quick", onStart }: { depth?: RunDepth | null; onStart: () => void }) {
  const [state, dispatch] = useReducer(missionReducer, SCHEMA, initMission);
  const gate = useDesignGate({ model: MODEL, values: state.values, groups: GROUPS, assumptions: state.assumptions,
    depth });
  return (
    <MissionSheet model={MODEL} values={state.values} origins={state.origins} errors={gate.sheetErrors}
      onEdit={(key, value) => dispatch({ type: "edit", changes: { [key]: value } })} collapsed={false}
      onToggleCollapsed={vi.fn()}
      footer={<DesignButton blocker={gate.blocker} busy={false} onStart={onStart} onBlocked={gate.showFirstProblem} />}>
      <MissionAssumptions groups={GROUPS} state={state} dispatch={dispatch} errors={gate.assumptionErrors} />
    </MissionSheet>
  );
}

async function typeInto(label: string, text: string): Promise<void> {
  const input = screen.getByLabelText(label);
  await userEvent.clear(input);
  if (text !== "") await userEvent.type(input, text);
  await userEvent.tab();
}

const design = () => screen.getByRole("button", { name: "Design aircraft" });

test("a valid sheet at an available depth can design", async () => {
  const onStart = vi.fn();
  render(<Setup onStart={onStart} />);
  expect(design()).not.toHaveAttribute("aria-disabled");
  await userEvent.click(design());
  expect(onStart).toHaveBeenCalledOnce();
});

test("an invalid assumption blocks Design, shows itself, and pressing Design focuses it", async () => {
  // Arrange: blank one assumption, then collapse the section by hand.
  const onStart = vi.fn();
  render(<Setup onStart={onStart} />);
  await userEvent.click(screen.getByText(/Design assumptions/));
  await typeInto(C_RATE, "");
  const details = document.querySelector("details")!;
  expect(details.open).toBe(true);
  details.open = false;

  // Assert: blocked, with the reason in words.
  expect(design()).toHaveAttribute("aria-disabled", "true");
  expect(design()).toHaveAccessibleDescription("Fix 1 field on the sheet first.");

  // Act: try to design.
  await userEvent.click(design());

  // Assert: no run; the section is open again and the field has focus.
  expect(onStart).not.toHaveBeenCalled();
  expect(details.open).toBe(true);
  expect(screen.getByLabelText(C_RATE)).toHaveFocus();
});

test("an invalid sheet field is focused before an invalid assumption", async () => {
  const onStart = vi.fn();
  render(<Setup onStart={onStart} />);
  await userEvent.click(screen.getByText(/Design assumptions/));
  await typeInto(C_RATE, "");
  await typeInto("Endurance (h)", "999");

  expect(design()).toHaveAccessibleDescription("Fix 2 fields on the sheet first.");
  await userEvent.click(design());

  expect(onStart).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Endurance (h)")).toHaveFocus();
});

test("fixing every field unblocks Design", async () => {
  const onStart = vi.fn();
  render(<Setup onStart={onStart} />);
  await typeInto("Endurance (h)", "999");
  expect(design()).toHaveAttribute("aria-disabled", "true");
  await typeInto("Endurance (h)", "2");
  expect(design()).not.toHaveAttribute("aria-disabled");
});

test("no depth to run blocks Design with that reason and focuses nothing", async () => {
  const onStart = vi.fn();
  render(<Setup depth={null} onStart={onStart} />);
  expect(design()).toHaveAccessibleDescription("No depth can run on this machine.");
  design().focus();
  await userEvent.keyboard("{Enter}");
  expect(onStart).not.toHaveBeenCalled();
  expect(design()).toHaveFocus();
});

test("showFirstProblem says whether it could focus the field", () => {
  // Arrange: an invalid sheet field that is not on the page (as while the sheet is collapsed).
  const values: Record<string, FieldValue> = { ...SCHEMA.defaults, endurance_hours: 999 };
  const assumptions = { ...initMission(SCHEMA).assumptions };
  const { result, rerender } = renderHook((props: { values: Record<string, FieldValue> }) => useDesignGate({ model: MODEL,
    values: props.values, groups: GROUPS, assumptions, depth: "quick" }), { initialProps: { values } });

  // Act / Assert: nothing rendered to focus, so the caller can expand the sheet and retry.
  expect(result.current.showFirstProblem()).toBe(false);

  // Nothing invalid: nothing to show.
  rerender({ values: { ...SCHEMA.defaults } });
  expect(assumptionErrors(GROUPS, assumptions).size).toBe(0);
  expect(result.current.showFirstProblem()).toBe(false);
});

test("showFirstProblem returns true once it has focused the field", () => {
  // Arrange: the invalid field's input is on the page.
  render(<input id="field-endurance_hours" aria-label="Endurance (h)" />);
  const values = { ...SCHEMA.defaults, endurance_hours: 999 };
  const { result } = renderHook(() => useDesignGate({ model: MODEL, values, groups: GROUPS,
    assumptions: { ...initMission(SCHEMA).assumptions }, depth: "quick" }));

  // Act / Assert
  expect(result.current.showFirstProblem()).toBe(true);
  expect(screen.getByLabelText("Endurance (h)")).toHaveFocus();
});

test("the kit's invalid settings count in the blocker and are focused last; without a kit there are none", () => {
  const form = SCHEMA.fabrication.form!;
  const base = { model: MODEL, values: { ...SCHEMA.defaults }, groups: GROUPS,
    assumptions: initMission(SCHEMA).assumptions, depth: "quick" as const };
  const kit = { ...form.defaults, values: { ...form.defaults.values, bed_width_m: null, kerf_m: -1 } };
  render(<input id="kit-bed_width_m" aria-label="Bed" />);

  const { result } = renderHook(() => useDesignGate({ ...base, kitForm: form, kit }));
  expect([...result.current.kitErrors.keys()]).toEqual(["bed_width_m", "kerf_m"]);
  expect(result.current.blocker).toBe("Fix 2 fields on the sheet first.");
  act(() => expect(result.current.showFirstProblem()).toBe(true));
  expect(screen.getByLabelText("Bed")).toHaveFocus();

  const none = renderHook(() => useDesignGate({ ...base, kitForm: null, kit: null })).result.current;
  expect(none).toMatchObject({ blocker: null, kitErrors: new Map() });
});
