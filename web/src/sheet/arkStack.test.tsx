/** The ARK stack carries a Jetson of its own, so the switch for a separate one does nothing while it is chosen. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";

import type { FieldValue, Origin } from "../api/types";
import { MANUAL_DRAFT, SCHEMA } from "../test/fixtures";
import { ARK_NOTE, effectiveOrigins } from "./arkStack";
import { MissionSheet } from "./MissionSheet";
import type { RunMarks } from "./rowMarks";
import { buildSheetModel } from "./sheetModel";

const JETSON = "Jetson companion computer";
const CONTROLLER = "Flight controller";
const ARK = "ARK Jetson PAB (Orin NX 16 GB)";
const MODEL = buildSheetModel(SCHEMA);

function renderSheet(values: Record<string, FieldValue>, runMarks?: RunMarks) {
  const onEdit = vi.fn();
  function Sheet() {
    const [current, setCurrent] = useState(values);
    const edit = (key: string, value: FieldValue): void => {
      onEdit(key, value);
      setCurrent((before) => ({ ...before, [key]: value }));
    };
    const origins: Record<string, Origin> = {};
    return <MissionSheet model={MODEL} values={current} origins={origins} errors={new Map()} runMarks={runMarks}
      onEdit={edit} collapsed={false} onToggleCollapsed={vi.fn()} />;
  }
  render(<Sheet />);
  return { onEdit, user: userEvent.setup() };
}

const jetson = (): HTMLElement => screen.getByRole("switch", { name: JETSON });
const jetsonRow = () => within(jetson().closest<HTMLElement>(".sheet-row")!);
const marksOf = (own: Record<string, FieldValue>): RunMarks => ({ values: own, start: own, locked: {} });

test.each([["normal", undefined], ["re-run", marksOf(MANUAL_DRAFT.run.requirements)]])(
  "the %s sheet says so beside the switch, only while the ARK stack is chosen", async (_name, runMarks) => {
    const { onEdit, user } = renderSheet({ ...MANUAL_DRAFT.run.requirements }, runMarks);
    expect(screen.queryByText(ARK_NOTE)).toBeNull();
    expect(jetson()).not.toHaveAttribute("aria-disabled");
    await user.click(jetson());
    expect(jetson()).toBeChecked();

    await user.selectOptions(screen.getByLabelText(CONTROLLER), ARK);
    expect(jetsonRow().getByText(ARK_NOTE)).toBeVisible();
    expect(jetson()).toHaveAccessibleDescription(new RegExp(ARK_NOTE));
    expect(jetson()).toHaveAttribute("aria-disabled", "true");
    expect(jetson()).not.toBeChecked();
    onEdit.mockClear();
    await user.click(jetson());
    jetson().focus();
    await user.keyboard(" ");
    expect(jetson()).toHaveFocus();
    expect(jetson()).not.toBeChecked();
    expect(onEdit).not.toHaveBeenCalled();

    // Back on the Cube, the person's own choice is still there.
    await user.selectOptions(screen.getByLabelText(CONTROLLER), "Cube Orange+");
    expect(jetson()).toBeChecked();
    expect(screen.queryByText(ARK_NOTE)).toBeNull();
  });

test("on an ARK run the switch is as in the run, whatever is pressed", async () => {
  const own = { ...MANUAL_DRAFT.run.requirements, flight_controller: "ark_jetson_pab" };
  const { user } = renderSheet(own, marksOf(own));
  await user.click(jetson());
  expect(jetsonRow().getByText("as in the run")).toBeInTheDocument();
});

test("choosing the ARK stack on a run with a separate Jetson marks the Jetson as dropped", async () => {
  const own = { ...MANUAL_DRAFT.run.requirements, companion_computer: true };
  const { user } = renderSheet(own, marksOf(own));
  await user.selectOptions(screen.getByLabelText(CONTROLLER), ARK);
  expect(jetsonRow().getByText("changed, was yes")).toBeInTheDocument();
  expect(jetson()).not.toBeChecked();
});

test("the origin beside the switch is the shown value's, not that of a choice the ARK stack overrules", () => {
  const values = { ...MANUAL_DRAFT.run.requirements, flight_controller: "ark_jetson_pab", companion_computer: true };
  const origins: Record<string, Origin> = { flight_controller: "user", companion_computer: "user" };
  render(<MissionSheet model={MODEL} values={values} origins={origins} errors={new Map()} onEdit={vi.fn()}
    collapsed={false} onToggleCollapsed={vi.fn()} />);
  expect(jetson()).not.toBeChecked();
  expect(jetsonRow().getByText("default")).toBeInTheDocument();
  expect(jetsonRow().queryByText("edited")).toBeNull();
});

test("only an overruled choice loses its origin", () => {
  const origins: Record<string, Origin> = { flight_controller: "chat", companion_computer: "user" };
  const ark = { flight_controller: "ark_jetson_pab", companion_computer: false };
  expect(effectiveOrigins(origins, ark)).toBe(origins); // turned off by hand, and shown off
  expect(effectiveOrigins(origins, { flight_controller: "cube_orange_plus", companion_computer: true })).toBe(origins);
  expect(effectiveOrigins(origins, { ...ark, companion_computer: true }))
    .toEqual({ flight_controller: "chat", companion_computer: "default" });
});
