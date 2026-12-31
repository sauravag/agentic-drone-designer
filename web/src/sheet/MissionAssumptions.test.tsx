import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer } from "react";
import { expect, test } from "vitest";

import { initMission, missionReducer, type MissionState } from "../mission/missionState";
import { SCHEMA } from "../test/fixtures";
import { assumptionErrors, buildAssumptionGroups } from "./assumptionModel";
import { MissionAssumptions } from "./MissionAssumptions";

const GROUPS = buildAssumptionGroups(SCHEMA);
const C_RATE = "Li-ion power-cell max discharge (C)";
const C_RATE_DEFAULT = SCHEMA.assumptions.groups.flatMap((g) => g.fields).find((f) => f.key === "liion_power_cell_max_c_rate")!
  .default;

/** The real store behind the section, with its latest state exposed to the test. */
function Harness({ onState }: { onState: (state: MissionState) => void }) {
  const [state, dispatch] = useReducer(missionReducer, SCHEMA, initMission);
  onState(state);
  return <MissionAssumptions groups={GROUPS} state={state} dispatch={dispatch}
    errors={assumptionErrors(GROUPS, state.assumptions)} />;
}

function renderHarness(): { latest: () => MissionState } {
  let current: MissionState | undefined;
  render(<Harness onState={(state) => { current = state; }} />);
  return { latest: () => current! };
}

async function setCRate(text: string): Promise<void> {
  const input = screen.getByLabelText(C_RATE);
  await userEvent.clear(input);
  if (text !== "") await userEvent.type(input, text);
  await userEvent.tab();
}

test("an edit writes the assumption to the store", async () => {
  const { latest } = renderHarness();
  await userEvent.click(screen.getByText(/Design assumptions/));

  await setCRate("3");

  expect(latest().assumptions.liion_power_cell_max_c_rate).toBe(3);
  expect(screen.getByText("Design assumptions · 1 changed")).toBeInTheDocument();
});

test("Reset to defaults writes the schema's assumption defaults", async () => {
  // Arrange: one changed, one blank (invalid).
  const { latest } = renderHarness();
  await userEvent.click(screen.getByText(/Design assumptions/));
  await setCRate("3");
  await setCRate("");
  expect(screen.getByLabelText(C_RATE)).toHaveAccessibleDescription(/Enter a number\./);

  // Act
  await userEvent.click(screen.getByRole("button", { name: "Reset to defaults" }));

  // Assert: every assumption is back at the schema's own default, and the error is gone.
  const schemaDefaults = Object.fromEntries(SCHEMA.assumptions.groups.flatMap((g) => g.fields.map((f) => [f.key, f.default])));
  expect(latest().assumptions).toEqual(schemaDefaults);
  expect(screen.getByLabelText(C_RATE)).toHaveValue(String(C_RATE_DEFAULT));
  expect(screen.queryByText("Enter a number.")).toBeNull();
  expect(screen.getByText("Design assumptions · 16 at default")).toBeInTheDocument();
});

test("a blank assumption is shown as an error and opens the section", async () => {
  renderHarness();
  await userEvent.click(screen.getByText(/Design assumptions/));
  await setCRate("");
  expect(screen.getByLabelText(C_RATE)).toHaveAttribute("aria-invalid", "true");
  expect(document.querySelector("details")!.open).toBe(true);
});

test("shows the errors it is given, so the gate and the section share one source", () => {
  const state = initMission(SCHEMA);
  const errors = new Map([["liion_power_cell_max_c_rate", "From the gate."]]);
  render(<MissionAssumptions groups={GROUPS} state={state} dispatch={() => undefined} errors={errors} />);
  expect(screen.getByText("From the gate.")).toBeInTheDocument();
});
