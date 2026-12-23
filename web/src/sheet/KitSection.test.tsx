import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ComponentProps } from "react";
import { describe, expect, test, vi } from "vitest";

import type { KitForm } from "../api/types";
import { SCHEMA } from "../test/fixtures";
import { KIT_SECTION_ERROR, kitErrorKey } from "./kitModel";
import { KitSection } from "./KitSection";

type Props = ComponentProps<typeof KitSection>;
const FORM = SCHEMA.fabrication.form!;
const KIT = FORM.defaults;
const BED = "Bed width (mm)";
const TUBE_COUNT = KIT.tubes.length;

function props(overrides: Partial<Props> = {}): Props {
  return { form: FORM, kit: KIT, base: KIT, errors: new Map(), onChange: vi.fn(), onReset: vi.fn(), ...overrides };
}

/** The section over its own state, as the mission store holds it. */
function Harness({ onKit, ...overrides }: Partial<Props> & { onKit?: (kit: KitForm) => void }) {
  const [kit, setKit] = useState<KitForm>(KIT);
  onKit?.(kit);
  return <KitSection {...props(overrides)} kit={kit} onChange={setKit} onReset={() => setKit(KIT)} />;
}

function renderOpen(overrides: Partial<Props> = {}) {
  let latest = KIT;
  const user = userEvent.setup();
  render(<Harness {...overrides} onKit={(kit) => { latest = kit; }} />);
  for (const details of document.querySelectorAll("details")) details.open = true;
  return { user, kit: () => latest };
}

const section = (): HTMLDetailsElement => screen.getByText(/^Laser kit settings/).closest("details")!;
const advanced = (): HTMLDetailsElement => screen.getByText(FORM.advanced_title).closest("details")!;

describe("what it shows", () => {
  test("the section shows the schema's fields, units and help, collapsed, with its count", () => {
    render(<KitSection {...props()} />);
    expect(screen.getByText("Laser kit settings · default")).toBeInTheDocument();
    expect(section().open).toBe(false);
    expect(advanced().open).toBe(false);
    expect(section()).toHaveTextContent(FORM.caption);
    expect(section()).toHaveTextContent(FORM.advanced_caption);
    for (const field of [...FORM.core, ...FORM.advanced]) {
      expect(screen.getByLabelText(field.label)).toHaveValue(String(KIT.values[field.key]));
    }
    expect(screen.getByLabelText(BED)).toHaveAccessibleDescription("> 0 Laser bed width (mm).");
    for (const list of FORM.lists) {
      expect(screen.getByLabelText(list.label)).toHaveValue(KIT[list.key]);
      expect(screen.getByLabelText(list.label)).toHaveAccessibleDescription(list.help);
    }
    for (const table of FORM.tables) expect(section()).toHaveTextContent(table.help);
  });

  test("changes are counted and marked against the base", () => {
    const base = { ...KIT, rods: "3" };
    const kit = { ...base, values: { ...KIT.values, bed_width_m: 500 }, tubes: [] };
    render(<KitSection {...props({ base, kit })} />);
    expect(screen.getByText("Laser kit settings · 2 changed")).toBeInTheDocument();
    const row = screen.getByLabelText(BED).closest<HTMLElement>(".sheet-row")!;
    expect(row).toHaveAttribute("data-origin", "user");
    expect(within(row).getByText("edited")).toBeInTheDocument();
    expect(within(screen.getByRole("group", { name: /Carbon tube stock/, hidden: true })).getByText("edited"))
      .toBeInTheDocument();
    expect(within(screen.getByRole("group", { name: /Sheet stock/, hidden: true })).getByText("default"))
      .toBeInTheDocument();
  });

  test("the words can be a run's", () => {
    const words = { same: "as in the run", changed: "changed", reset: "Back to the run's values" };
    render(<KitSection {...props({ words })} />);
    expect(screen.getByText("Laser kit settings · as in the run")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Back to the run's values/, hidden: true })).toBeInTheDocument();
  });

  test("ids are unique and every input is named", () => {
    render(<KitSection {...props()} />);
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const input of screen.getAllByRole("textbox", { hidden: true })) expect(input).toHaveAccessibleName();
  });
});

describe("editing", () => {
  test("a number and a list are committed; the rest of the kit keeps its identity", async () => {
    const { user, kit } = renderOpen();
    await user.clear(screen.getByLabelText(BED));
    await user.type(screen.getByLabelText(BED), "500{Enter}");
    await user.clear(screen.getByLabelText("Carbon rod diameters (mm)"));
    await user.type(screen.getByLabelText("Carbon rod diameters (mm)"), "3, 5");
    await user.tab();
    expect(kit()).toEqual({ ...KIT, values: { ...KIT.values, bed_width_m: 500 }, rods: "3, 5" });
    expect(kit().tubes).toBe(KIT.tubes);
    expect(screen.getByText("Laser kit settings · 2 changed")).toBeInTheDocument();
  });

  test("cells are named by row and column and commit text or a number", async () => {
    const { user, kit } = renderOpen();
    const table = screen.getByRole("table", { name: "Sheet stock" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(
      ["Row", "Name", "Thickness (mm)", "Density (kg/m3)", "Families", "Remove"]);
    await user.clear(screen.getByLabelText("Sheet 2 Thickness (mm)"));
    await user.type(screen.getByLabelText("Sheet 2 Thickness (mm)"), "2");
    await user.clear(screen.getByLabelText("Sheet 1 Name"));
    await user.type(screen.getByLabelText("Sheet 1 Name"), "Lite ply{Enter}");
    expect(kit().sheets.map((r) => [r.Name, r["Thickness (mm)"]])).toEqual([["Lite ply", 3], ["Birch ply 1.5 mm", 2]]);
    expect(kit().sheets[0]!.Families).toBe(KIT.sheets[0]!.Families);
  });

  test("a pasted line break becomes a space: a cell is one line", async () => {
    const { user, kit } = renderOpen();
    await user.clear(screen.getByLabelText("Sheet 2 Families"));
    await user.click(screen.getByLabelText("Sheet 2 Families"));
    await user.paste("rib,\nformer");
    await user.tab();
    expect(kit().sheets[1]!.Families).toBe("rib, former");
  });

  test("rows are added and removed by keyboard and focus follows", async () => {
    const { user, kit } = renderOpen();
    const add = screen.getByRole("button", { name: "Add row to Carbon tube stock" });
    add.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByLabelText(`Tube ${TUBE_COUNT + 1} OD (mm)`)).toHaveFocus();
    await user.keyboard("50{Tab}46{Tab}");
    expect(kit().tubes.at(-1)).toEqual({ "OD (mm)": 50, "ID (mm)": 46 });

    // Removing the last row leaves nothing after it, so focus goes to Add row.
    expect(screen.getByRole("button", { name: `Remove Tube ${TUBE_COUNT + 1}` })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(kit().tubes).toEqual(KIT.tubes);
    expect(add).toHaveFocus();

    // Removing the first leaves the next row's Remove, which now is the first.
    screen.getByRole("button", { name: "Remove Tube 1" }).focus();
    await user.keyboard(" ");
    expect(kit().tubes).toEqual(KIT.tubes.slice(1));
    expect(screen.getByRole("button", { name: "Remove Tube 1" })).toHaveFocus();
  });

  test("junk typed in a removed row never shows in the row that takes its place", async () => {
    const { user } = renderOpen();
    for (const row of [1, 2]) {
      await user.clear(screen.getByLabelText(`Tube ${row} OD (mm)`));
      await user.type(screen.getByLabelText(`Tube ${row} OD (mm)`), row === 1 ? "junk" : "other");
      await user.tab();
    }
    await user.click(screen.getByRole("button", { name: "Remove Tube 1" }));
    expect(screen.getByLabelText("Tube 1 OD (mm)")).toHaveValue("other");
  });

  test("Reset puts every part back, removed rows and junk included", async () => {
    const { user, kit } = renderOpen();
    await user.clear(screen.getByLabelText(BED));
    await user.type(screen.getByLabelText(BED), "wide");
    await user.click(screen.getByRole("button", { name: "Remove Tube 2" }));
    await user.click(screen.getByRole("button", { name: /^Reset to defaults/ }));
    expect(kit()).toEqual(KIT);
    expect(screen.getByLabelText(BED)).toHaveValue("600");
    expect(screen.getByLabelText("Tube 2 OD (mm)")).toHaveValue("8");
    expect(screen.getByLabelText(`Tube ${TUBE_COUNT} OD (mm)`)).toHaveValue("40");
    expect(screen.getByText("Laser kit settings · default")).toBeInTheDocument();
  });
});

describe("what a number cell can't read", () => {
  test("is kept as typed, apart from an empty cell, and a number replaces it", async () => {
    const { user, kit } = renderOpen();
    const cell = screen.getByLabelText("Tube 1 OD (mm)");
    const type = async (text: string): Promise<void> => {
      await user.clear(cell);
      await user.type(cell, `${text}{Enter}`);
    };
    for (const text of ["6,5", "1e1", "−6"]) {
      await type(text);
      expect(kit().tubes[0]!["OD (mm)"]).toBe(text);
      expect(cell).toHaveValue(text);
    }
    await type("-6"); // a number; its sign is the server's to refuse
    expect(kit().tubes[0]!["OD (mm)"]).toBe(-6);
    await type("junk");
    await user.clear(cell);
    await user.tab();
    expect(kit().tubes[0]!["OD (mm)"]).toBeNull();
    await type("junk");
    await type("6");
    expect(kit()).toEqual(KIT);
  });

  test("Escape puts the kept text back, and Reset the default", async () => {
    const { user } = renderOpen();
    const cell = screen.getByLabelText("Tube 1 OD (mm)");
    await user.clear(cell);
    await user.type(cell, "6,5{Enter}");
    await user.type(cell, "x{Escape}");
    expect(cell).toHaveValue("6,5");
    await user.click(screen.getByRole("button", { name: /^Reset to defaults/ }));
    expect(cell).toHaveValue("6");
  });
});

describe("limits", () => {
  test("cells and lists take no more text than the server does", () => {
    render(<KitSection {...props()} />);
    expect(screen.getByLabelText("Sheet 1 Name")).toHaveAttribute("maxlength", "200");
    expect(screen.getByLabelText("Sheet 1 Families")).toHaveAttribute("maxlength", "200");
    expect(screen.getByLabelText("Carbon rod diameters (mm)")).toHaveAttribute("maxlength", "500");
  });

  test("a full table can't take another row, and says why", async () => {
    const onChange = vi.fn();
    const row = KIT.tubes[0]!;
    const kit = { ...KIT, tubes: Array.from({ length: 99 }, () => ({ ...row })) };
    const { rerender } = render(<KitSection {...props({ kit, onChange })} />);
    const add = screen.getByRole("button", { name: "Add row to Carbon tube stock", hidden: true });
    expect(add).not.toHaveAttribute("aria-disabled");
    rerender(<KitSection {...props({ kit: { ...kit, tubes: [...kit.tubes, row] }, onChange })} />);
    expect(add).toHaveAttribute("aria-disabled", "true");
    expect(add).toHaveAccessibleDescription("A table takes at most 100 rows.");
    await userEvent.click(add);
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe("errors", () => {
  test("a core error opens the section only; an advanced one opens both", () => {
    const { rerender } = render(<KitSection {...props()} />);
    rerender(<KitSection {...props({ errors: new Map([["bed_width_m", "Enter a number."]]) })} />);
    expect([section().open, advanced().open]).toEqual([true, false]);
    expect(screen.getByLabelText(BED)).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText(BED)).toHaveAccessibleDescription(/Enter a number\./);
    const both = new Map([["bed_width_m", "Enter a number."], ["safety_factor", "Too low."]]);
    rerender(<KitSection {...props({ errors: both })} />);
    expect(advanced().open).toBe(true);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  test("a row's error marks the cell it names, or the whole row when it names none", () => {
    render(<KitSection {...props({ errors: new Map([
      [kitErrorKey("tubes", 1, 0), "must be a number"], [kitErrorKey("tubes", 0, 1), "Enter a number."],
      [kitErrorKey("tubes", 2), "inner diameter must be below outer diameter"]]) })} />);
    const invalid = (label: string) => screen.getByLabelText(label).getAttribute("aria-invalid");
    expect(invalid("Tube 2 OD (mm)")).toBe("true");
    expect(invalid("Tube 2 ID (mm)")).toBe("false");
    expect(screen.getByLabelText("Tube 2 OD (mm)")).toHaveAccessibleDescription("Tube 2 OD (mm) must be a number");
    expect(screen.getByLabelText("Tube 1 ID (mm)")).toHaveAccessibleDescription("Tube 1 ID (mm): Enter a number.");
    expect(screen.getByLabelText("Tube 3 ID (mm)")).toHaveAccessibleDescription(
      "Tube 3: inner diameter must be below outer diameter");
    expect(screen.getByLabelText("Tube 2 ID (mm)")).not.toHaveAccessibleDescription();
    expect([invalid("Tube 3 OD (mm)"), invalid("Tube 3 ID (mm)"), invalid("Tube 1 OD (mm)")])
      .toEqual(["true", "true", "false"]);
  });

  test("a table's, a list's and the whole section's error are shown where they belong", () => {
    render(<KitSection {...props({ kit: { ...KIT, tubes: [] }, errors: new Map([
      ["tubes", "Tube stock needs at least one entry"], ["rods", "use numbers in mm separated by commas"],
      [KIT_SECTION_ERROR, "margin leaves no usable bed"]]) })} />);
    expect(screen.getByRole("table", { name: "Carbon tube stock" })).toHaveAccessibleDescription(
      /Tube stock needs at least one entry/);
    expect(screen.getByLabelText("Carbon rod diameters (mm)")).toHaveAccessibleDescription(/use numbers in mm/);
    expect(section()).toHaveTextContent("margin leaves no usable bed");
  });
});
