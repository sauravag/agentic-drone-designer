import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { expect, test, vi } from "vitest";

import { SCHEMA } from "../test/fixtures";
import { buildSheetModel } from "./sheetModel";
import { AssumptionsSection } from "./AssumptionsSection";
import { buildAssumptionGroups } from "./assumptionModel";
import { MissionSheet } from "./MissionSheet";

type Props = ComponentProps<typeof AssumptionsSection>;

function props(overrides: Partial<Props> = {}): Props {
  const groups = buildAssumptionGroups(SCHEMA);
  const defaults = Object.fromEntries(SCHEMA.assumptions.groups.flatMap((g) => g.fields.map((f) => [f.key, f.default])));
  return { groups, values: { ...defaults }, defaults, errors: new Map(), onChange: vi.fn(), onReset: vi.fn(), ...overrides };
}

test("shows the 16 assumptions in their groups, all at default", () => {
  render(<AssumptionsSection {...props()} />);
  expect(screen.getByText("Design assumptions · 16 at default")).toBeInTheDocument();
  // <details> also has the group role, so count the fieldsets (one per group, each named by its legend).
  const fieldsets = screen.getAllByRole("group", { hidden: true }).filter((e) => e.tagName === "FIELDSET");
  expect(fieldsets).toHaveLength(6);
  expect(screen.getAllByRole("textbox", { hidden: true })).toHaveLength(16);
  expect(screen.getByText(SCHEMA.assumptions.groups[0]!.help)).toBeInTheDocument();
});

test("one change is counted and Reset to defaults calls onReset", async () => {
  const p = props();
  render(<AssumptionsSection {...p} values={{ ...p.values, liion_max_c_rate: 4 }} />);
  expect(screen.getByText("Design assumptions · 1 changed")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Design assumptions · 1 changed"));
  await userEvent.click(screen.getByRole("button", { name: "Reset to defaults" }));
  expect(p.onReset).toHaveBeenCalledOnce();
});

test("an edit commits the number through onChange", async () => {
  const p = props();
  render(<AssumptionsSection {...p} />);
  await userEvent.click(screen.getByText(/Design assumptions/));
  const input = screen.getByLabelText("Li-ion max discharge rate (C)");
  await userEvent.clear(input);
  await userEvent.type(input, "4");
  await userEvent.tab();
  expect(p.onChange).toHaveBeenCalledWith("liion_max_c_rate", 4);
});

test("an error is announced and linked to its input", async () => {
  const p = props({ errors: new Map([["liion_max_c_rate", "Enter a value from 1 to 30."]]) });
  render(<AssumptionsSection {...p} />);
  await userEvent.click(screen.getByText(/Design assumptions/));
  const input = screen.getByLabelText("Li-ion max discharge rate (C)");
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByRole("alert")).toHaveTextContent("Enter a value from 1 to 30.");
  expect(input.getAttribute("aria-describedby")).toContain(screen.getByRole("alert").id);
});

test("says the laser-kit settings are the defaults", () => {
  render(<AssumptionsSection {...props()} />);
  expect(screen.getByText("Laser kit: default settings (editable in a later version)")).toBeInTheDocument();
});

test("input ids are unique on the page and never reuse a sheet field id", () => {
  const model = buildSheetModel(SCHEMA);
  render(
    <MissionSheet model={model} values={{ ...SCHEMA.defaults }}
      origins={Object.fromEntries(Object.keys(SCHEMA.defaults).map((k) => [k, "default" as const]))}
      errors={new Map()} onEdit={vi.fn()} collapsed={false} onToggleCollapsed={vi.fn()}>
      <AssumptionsSection {...props()} />
    </MissionSheet>,
  );
  const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
  expect(new Set(ids).size).toBe(ids.length);
  expect(document.querySelectorAll("[id^='assumption-']").length).toBeGreaterThanOrEqual(16);
});

test("opens itself when an assumption is invalid, so the error is never hidden", () => {
  // Arrange: rendered valid, so collapsed.
  const p = props();
  const { rerender } = render(<AssumptionsSection {...p} />);
  const details = document.querySelector("details")!;
  expect(details.open).toBe(false);

  // Act: an assumption becomes invalid.
  rerender(<AssumptionsSection {...p} errors={new Map([["liion_max_c_rate", "Enter a number."]])} />);

  // Assert
  expect(details.open).toBe(true);
  expect(screen.getByLabelText("Li-ion max discharge rate (C)")).toBeVisible();
});

test("starts open when an assumption is already invalid", () => {
  render(<AssumptionsSection {...props({ errors: new Map([["liion_max_c_rate", "Enter a number."]]) })} />);
  expect(document.querySelector("details")!.open).toBe(true);
});
