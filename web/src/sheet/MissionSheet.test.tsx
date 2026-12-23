import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLayoutEffect, useState, type ComponentProps } from "react";
import { expect, test, vi } from "vitest";

import type { FieldValue, Origin, Schema } from "../api/types";
import { SCHEMA, withExtraChoiceField } from "../test/fixtures";
import { MissionSheet, ORIGIN_WORDS } from "./MissionSheet";
import { buildSheetModel } from "./sheetModel";
import sheetCss from "./MissionSheet.css?raw";
import { sheetErrors } from "./validate";

type SheetProps = ComponentProps<typeof MissionSheet>;

const allDefault = (schema: Schema): Record<string, Origin> =>
  Object.fromEntries(Object.keys(schema.defaults).map((key) => [key, "default" as const]));

/** Plain props for the sheet over `schema`: its defaults, every origin `default`, no errors. */
function props(schema: Schema, overrides: Partial<SheetProps> = {}): SheetProps {
  return {
    model: buildSheetModel(schema),
    values: { ...schema.defaults },
    origins: allDefault(schema),
    errors: new Map(),
    onEdit: vi.fn(),
    collapsed: false,
    onToggleCollapsed: vi.fn(),
    ...overrides,
  };
}

function renderSheet(overrides: Partial<SheetProps> = {}) {
  const user = userEvent.setup();
  const sheetProps = props(SCHEMA, overrides);
  const view = render(<MissionSheet {...sheetProps} />);
  const rerender = (more: Partial<SheetProps>) => view.rerender(<MissionSheet {...sheetProps} {...more} />);
  return { ...view, rerender, user, onEdit: sheetProps.onEdit as ReturnType<typeof vi.fn> };
}

/** The sheet wired to its own state, so commits come back as values and errors the way the app does it. */
function LiveSheet({ onEdit }: { onEdit: (key: string, value: FieldValue) => void }) {
  const model = buildSheetModel(SCHEMA);
  const [values, setValues] = useState<Record<string, FieldValue>>({ ...SCHEMA.defaults });
  const edit = (key: string, value: FieldValue): void => {
    onEdit(key, value);
    setValues((current) => ({ ...current, [key]: value }));
  };
  return <MissionSheet {...props(SCHEMA, { model, values, errors: sheetErrors(model, values), onEdit: edit })} />;
}

const rowOf = (label: string): HTMLElement => screen.getByLabelText(label).closest("[data-origin]") as HTMLElement;

test("every field has a label and shows its origin and bounds in words", () => {
  renderSheet();
  const row = rowOf("Endurance (h)");
  expect(within(row).getByText("default")).toBeInTheDocument();
  expect(within(row).getByText("0.2–48")).toBeInTheDocument();
  for (const field of buildSheetModel(SCHEMA).byKey.values()) {
    expect(document.getElementById(`field-${field.key}`)).toHaveAccessibleName(field.label);
  }
});

test("the header counts the inputs and the legend names the three origins", () => {
  renderSheet();
  const sheet = screen.getByRole("complementary", { name: "Mission sheet" });
  expect(within(sheet).getByRole("heading", { name: "Mission sheet" })).toBeInTheDocument();
  expect(within(sheet).getByText(`${buildSheetModel(SCHEMA).byKey.size} inputs · bounds shown`)).toBeInTheDocument();
  const legend = within(sheet).getByRole("list", { name: "Field origins" });
  expect(within(legend).getAllByRole("listitem").map((item) => item.textContent))
    .toEqual(["from chat", "edited by you", "reference / default"]);
});

test("one labelled region per section", () => {
  renderSheet();
  for (const section of buildSheetModel(SCHEMA).sections) {
    expect(screen.getByRole("region", { name: section.title })).toBeInTheDocument();
  }
});

test("typing a number and leaving the field commits it once", async () => {
  const { onEdit, user } = renderSheet();
  await user.clear(screen.getByLabelText("Endurance (h)"));
  await user.type(screen.getByLabelText("Endurance (h)"), "3");
  await user.tab();
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("endurance_hours", 3);
});

test("leaving a number field unchanged commits nothing", async () => {
  const { onEdit, user } = renderSheet();
  await user.click(screen.getByLabelText("Endurance (h)"));
  await user.tab();
  await user.type(screen.getByLabelText("Cruise speed (m/s)"), "{Enter}");
  expect(onEdit).not.toHaveBeenCalled();
});

test("passing through a field whose value has more digits than it shows commits nothing", async () => {
  const label = SCHEMA.labels.hand_launch_max_stall_speed_ms!;
  expect(SCHEMA.defaults.hand_launch_max_stall_speed_ms).toBe(8.333333333333334);
  const { onEdit, user } = renderSheet();
  await user.click(screen.getByLabelText(label));
  await user.tab();
  await user.click(screen.getByLabelText(label));
  await user.keyboard("{Enter}");
  expect(onEdit).not.toHaveBeenCalled();
});

test("junk text commits null and shows the error", async () => {
  const { onEdit, user, rerender } = renderSheet();
  const input = screen.getByLabelText("Endurance (h)");
  await user.clear(input);
  await user.type(input, "12abc{Enter}");
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("endurance_hours", null);
  rerender({ values: { ...SCHEMA.defaults, endurance_hours: null }, errors: new Map([["endurance_hours", "Enter a number."]]) });
  // One announcement path: the error is the input's description, never also an alert.
  expect(input).toHaveAccessibleDescription(/Enter a number\./);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(input.getAttribute("aria-describedby")?.split(" ")).toEqual(["field-endurance_hours-bounds", "field-endurance_hours-error"]);
  // The junk stays in the box so the person can see what to fix.
  expect(input).toHaveValue("12abc");
});

test("Escape restores the shown value without committing", async () => {
  const { onEdit, user } = renderSheet();
  const input = screen.getByLabelText("Endurance (h)");
  await user.type(input, "9");
  expect(input).toHaveValue("2.09");
  await user.keyboard("{Escape}");
  expect(input).toHaveValue("2.0");
  await user.tab();
  expect(onEdit).not.toHaveBeenCalled();
});

test("a no-op commit shows the stored value again, formatted", async () => {
  const { onEdit, user } = renderSheet();
  const input = screen.getByLabelText("Endurance (h)");
  await user.clear(input);
  await user.type(input, "2.0000");
  await user.tab();
  expect(onEdit).not.toHaveBeenCalled();
  expect(input).toHaveValue("2.0");
});

test("a long label wraps instead of being cut off", () => {
  const labelRule = /\.sheet-row-text label\s*{([^}]*)}/.exec(sheetCss)?.[1] ?? "";
  expect(labelRule).not.toMatch(/text-overflow|nowrap/);
});

test("collapsed to its narrow strip, the sheet keeps only the toggle in view", () => {
  const titleRule = /\.sheet\[data-collapsed="true"\] \.sheet-header h2\s*{([^}]*)}/.exec(sheetCss)?.[1] ?? "";
  // Hidden visually only: the heading still names the strip for screen readers.
  expect(titleRule).toMatch(/clip: rect\(0 0 0 0\)/);
  expect(titleRule).not.toMatch(/display:\s*none/);
});

test("a number field shows a new value that arrives from outside", () => {
  const { rerender } = renderSheet();
  rerender({ values: { ...SCHEMA.defaults, endurance_hours: 6.25 } });
  expect(screen.getByLabelText("Endurance (h)")).toHaveValue("6.25"); // what is sent, not "6.3"
});

/** Reads the boxes in a layout effect: after the DOM update, before any passive effect has run. */
function SheetReadingBoxes({ values, seen }: { values: Record<string, FieldValue>; seen: string[] }) {
  useLayoutEffect(() => {
    for (const id of ["field-mission_name", "field-endurance_hours"]) {
      seen.push((document.getElementById(id) as HTMLInputElement).value);
    }
  });
  return <MissionSheet {...props(SCHEMA, { values })} />;
}

test("a value from outside reaches the boxes in the same render, so a quick blur can't commit the old text", () => {
  const seen: string[] = [];
  const { rerender } = render(<SheetReadingBoxes values={{ ...SCHEMA.defaults }} seen={seen} />);
  seen.length = 0;

  rerender(<SheetReadingBoxes values={{ ...SCHEMA.defaults, mission_name: "Coast watch", endurance_hours: 6 }}
    seen={seen} />);

  expect(seen.slice(0, 2)).toEqual(["Coast watch", "6.0"]);
});

test("a parse that lands while the person is typing keeps their draft until they leave or press Escape", async () => {
  const { onEdit, rerender, user } = renderSheet();
  const endurance = screen.getByLabelText("Endurance (h)");
  const name = screen.getByLabelText("Mission name");
  await user.clear(endurance);
  await user.type(endurance, "7");

  rerender({ values: { ...SCHEMA.defaults, endurance_hours: 6, mission_name: "From the parse" } });

  expect(endurance).toHaveValue("7");
  expect(name).toHaveValue("From the parse"); // not being edited: it follows the store at once
  await user.tab();
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("endurance_hours", 7);
});

test("Escape after an outside write shows the store's new value, and the same holds for text", async () => {
  const { onEdit, rerender, user } = renderSheet();
  const endurance = screen.getByLabelText("Endurance (h)");
  await user.clear(endurance);
  await user.type(endurance, "7");
  rerender({ values: { ...SCHEMA.defaults, endurance_hours: 6 } });
  await user.keyboard("{Escape}");
  expect(endurance).toHaveValue("6.0");

  const name = screen.getByLabelText("Mission name");
  await user.clear(name);
  await user.type(name, "Mine");
  rerender({ values: { ...SCHEMA.defaults, endurance_hours: 6, mission_name: "From the parse" } });
  expect(name).toHaveValue("Mine");
  await user.keyboard("{Escape}");
  expect(name).toHaveValue("From the parse");
  await user.tab();
  expect(onEdit).not.toHaveBeenCalled();
});

test("keeps a numeric choice value as a number", async () => {
  const { onEdit, user } = renderSheet();
  await user.selectOptions(screen.getByLabelText("Size class (US DoD group)"), "Group 2");
  expect(onEdit).toHaveBeenCalledWith("group_constraint", 2);
});

test("a numeric choice picked on the live sheet stays a number and shows no error", async () => {
  const user = userEvent.setup();
  const onEdit = vi.fn();
  render(<LiveSheet onEdit={onEdit} />);
  const select = screen.getByLabelText("Size class (US DoD group)") as HTMLSelectElement;
  await user.selectOptions(select, "Group 2");
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("group_constraint", 2);
  expect(select.selectedOptions[0]?.textContent).toBe("Group 2");
  expect(select).toHaveAttribute("aria-invalid", "false");
  expect(screen.queryByText("Pick one of the options.")).not.toBeInTheDocument();
});

test("flags a value that is not among the options", () => {
  renderSheet({
    values: { ...SCHEMA.defaults, airframe_layout: "flying_wing" },
    errors: new Map([["airframe_layout", "Pick one of the options."]]),
  });
  const select = screen.getByLabelText("Airframe layout") as HTMLSelectElement;
  expect(select.selectedOptions[0]?.textContent).toBe("flying_wing (not in the list)");
  expect(select.selectedOptions[0]).toBeDisabled();
  expect(select).toHaveAttribute("aria-invalid", "true");
  expect(within(rowOf("Airframe layout")).getByText("Pick one of the options.")).toBeInTheDocument();
});

test("an extra choice field from the schema renders as a select under More", () => {
  render(<MissionSheet {...props(withExtraChoiceField(SCHEMA))} />);
  const more = screen.getByRole("region", { name: "More" });
  expect(within(more).getByRole("combobox", { name: "A future choice" })).toBeInTheDocument();
});

test("a switch commits the new yes/no value", async () => {
  const { onEdit, user } = renderSheet();
  const runway = screen.getByRole("switch", { name: "Runway available" });
  expect(runway).toBeChecked();
  await user.click(runway);
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("runway_available", false);
});

test("a text field commits on Enter or leaving, only when changed", async () => {
  const { onEdit, user } = renderSheet();
  const name = screen.getByLabelText("Mission name");
  expect(name).toHaveAttribute("maxLength", "200");
  await user.click(name);
  await user.tab();
  expect(onEdit).not.toHaveBeenCalled();
  await user.clear(name);
  await user.type(name, "Coast watch{Enter}");
  expect(onEdit).toHaveBeenCalledExactlyOnceWith("mission_name", "Coast watch");
});

test("hostile text renders literally", () => {
  const hostile = "<img src=x onerror=alert(1)>";
  const schema: Schema = { ...SCHEMA, labels: { ...SCHEMA.labels, endurance_hours: `<b>${hostile}</b>` },
    sections: SCHEMA.sections.map((section) => ({ ...section,
      fields: section.fields.map((f) => (f.key === "endurance_hours" ? { ...f, label: `<b>${hostile}</b>` } : f)) })) };
  const errors = new Map([["endurance_hours", `<script>alert(2)</script>${hostile}`]]);
  const { container } = render(
    <MissionSheet {...props(schema, { values: { ...schema.defaults, mission_name: hostile }, errors })} />,
  );
  expect(screen.getByLabelText("Mission name")).toHaveValue(hostile);
  expect(screen.getByText(`<b>${hostile}</b>`).tagName).toBe("LABEL");
  expect(screen.getByText(`<script>alert(2)</script>${hostile}`).tagName).toBe("P");
  expect(container.querySelector("img, b, script")).toBeNull();
});

test("the collapse button reports and toggles its state", async () => {
  const onToggleCollapsed = vi.fn();
  const { user, container } = renderSheet({ onToggleCollapsed });
  const button = screen.getByRole("button", { name: "Fields" });
  expect(button).toHaveAttribute("aria-expanded", "true");
  expect(container.querySelector(`#${button.getAttribute("aria-controls")}`)).not.toBeNull();
  await user.click(button);
  expect(onToggleCollapsed).toHaveBeenCalledOnce();
});

test("collapsed, only the header and the collapse button render", () => {
  render(
    <MissionSheet {...props(SCHEMA, { collapsed: true })} footer={<p>footer here</p>}>
      <p>assumptions here</p>
    </MissionSheet>,
  );
  expect(screen.getByRole("heading", { name: "Mission sheet" })).toBeInTheDocument();
  const toggle = screen.getByRole("button", { name: "Fields" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  // The body is not on the page, so the toggle names no element it controls.
  expect(toggle).not.toHaveAttribute("aria-controls");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Field origins" })).not.toBeInTheDocument();
  expect(screen.queryByText("assumptions here")).not.toBeInTheDocument();
  expect(screen.queryByText("footer here")).not.toBeInTheDocument();
});

test("children and footer render when expanded", () => {
  render(
    <MissionSheet {...props(SCHEMA)} footer={<p>footer here</p>}>
      <p>assumptions here</p>
    </MissionSheet>,
  );
  expect(screen.getByText("assumptions here")).toBeInTheDocument();
  expect(screen.getByText("footer here")).toBeInTheDocument();
});

test("origins show in words, not colour alone", () => {
  renderSheet({ origins: { ...allDefault(SCHEMA), endurance_hours: "chat", cruise_speed_ms: "user" } });
  const row = rowOf("Endurance (h)");
  expect(row).toHaveAttribute("data-origin", "chat");
  expect(within(row).getByText("from chat")).toBeInTheDocument();
  expect(within(rowOf("Cruise speed (m/s)")).getByText(ORIGIN_WORDS.user)).toBeInTheDocument();
});

test("ORIGIN_WORDS spells out every origin", () => {
  expect(ORIGIN_WORDS).toEqual({ chat: "from chat", user: "edited", reference: "reference", default: "default" });
});

test("the fieldset that holds the sheet's controls is named by the sheet title", () => {
  render(<MissionSheet {...props(SCHEMA, { readOnlyReason: "Read-only." })} />);

  const group = screen.getByRole("group", { name: "Mission sheet" });
  expect(group).toBeDisabled();
  expect(group).toHaveClass("sheet-fieldset");
});

test("the fieldset is a plain block, not display: contents, so older browsers keep it in the a11y tree", () => {
  const rule = /\.sheet-fieldset\s*{([^}]*)}/.exec(sheetCss)?.[1] ?? "";

  expect(rule).not.toMatch(/display:\s*contents/);
  for (const reset of [/margin:\s*0/, /padding:\s*0/, /border:\s*0/, /min-width:\s*0/]) expect(rule).toMatch(reset);
});
