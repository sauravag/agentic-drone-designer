/** The mission sheet of a re-run: each part marked against the original run, with the fields it cannot change. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer } from "react";
import { describe, expect, test, vi } from "vitest";

import type { RerunDraft } from "../api/types";
import { initRerun, rerunReducer, type RerunState } from "../rerun/rerunState";
import { DesignButton } from "../run/DesignButton";
import { useDesignGate } from "../run/useDesignGate";
import { MANUAL_DRAFT, RERUN_DRAFT, SCHEMA } from "../test/fixtures";
import { buildAssumptionGroups } from "./assumptionModel";
import { AssumptionsSection } from "./AssumptionsSection";
import { KitSection } from "./KitSection";
import { MissionSheet } from "./MissionSheet";
import sheetCss from "./MissionSheet.css?raw";
import { RUN_WORDS } from "./rowMarks";
import { buildSheetModel } from "./sheetModel";

const MODEL = buildSheetModel(SCHEMA);
const GROUPS = buildAssumptionGroups(SCHEMA);
const KIT_FORM = SCHEMA.fabrication.form!;
const REASON = "Can be changed only in a new design.";
const SPEED = "Cruise speed (m/s)";
const HAND_STALL = "Max stall speed for a hand launch (m/s)";
const C_RATE = "Li-ion power-cell max discharge (C)";
const BED = "Bed width (mm)";

interface HarnessProps {
  draft: RerunDraft;
  onReview: () => void;
  onState: (state: RerunState) => void;
}

/** The sheet over the re-run's own state, with its footer button, as the re-run screen wires it. */
function Harness({ draft, onReview, onState }: HarnessProps) {
  const [state, dispatch] = useReducer(rerunReducer, draft, (d) => initRerun(d, null));
  onState(state);
  const { run, locked } = draft;
  const gate = useDesignGate({ model: MODEL, values: state.values, groups: GROUPS, assumptions: state.assumptions,
    depth: draft.depth.recorded, kitForm: KIT_FORM, kit: state.kit, locked });
  const footer = (
    <DesignButton blocker={gate.blocker} busy={false} onStart={onReview} onBlocked={gate.showFirstProblem} />
  );
  return (
    <MissionSheet model={MODEL} values={state.values} origins={{}} errors={gate.sheetErrors} footer={footer}
      runMarks={{ values: run.requirements, start: draft.sheet.requirements, locked }}
      onEdit={(key, value) => dispatch({ type: "edit", changes: { [key]: value } })}
      collapsed={false} onToggleCollapsed={vi.fn()}>
      <AssumptionsSection groups={GROUPS} values={state.assumptions} defaults={run.design_assumptions}
        start={draft.sheet.design_assumptions}
        errors={gate.assumptionErrors} words={RUN_WORDS} locked={locked}
        onChange={(key, value) => dispatch({ type: "setAssumption", key, value })}
        onReset={() => dispatch({ type: "resetAssumptions" })} />
      <KitSection form={KIT_FORM} kit={state.kit!} base={run.kit!} errors={gate.kitErrors} words={RUN_WORDS}
        onChange={(kit) => dispatch({ type: "setKit", kit })} onReset={() => dispatch({ type: "resetKit" })} />
    </MissionSheet>
  );
}

function renderRerun(draft: RerunDraft = MANUAL_DRAFT) {
  let latest: RerunState | null = null;
  const onReview = vi.fn();
  const user = userEvent.setup();
  render(<Harness draft={draft} onReview={onReview} onState={(state) => { latest = state; }} />);
  for (const details of document.querySelectorAll("details")) details.open = true;
  const enter = async (label: string, text: string): Promise<void> => {
    await user.clear(screen.getByLabelText(label));
    if (text !== "") await user.type(screen.getByLabelText(label), text);
    await user.tab();
  };
  return { user, onReview, enter, state: () => latest! };
}

/** The run with these values of its own, before and after the (empty) edit. */
function draftWith(requirements: object, assumptions: object = {}): RerunDraft {
  const { run } = MANUAL_DRAFT;
  const own = { ...run, requirements: { ...run.requirements, ...requirements },
    design_assumptions: { ...run.design_assumptions, ...assumptions } };
  return { ...MANUAL_DRAFT, run: own, sheet: own };
}

// Not a section of the same name ("Payload").
const rowOf = (label: string): HTMLElement =>
  screen.getByLabelText(label, { selector: "input, select, textarea" }).closest<HTMLElement>(".sheet-row")!;
const markOf = (label: string): string => rowOf(label).querySelector(".sheet-origin")!.textContent!;
const review = (): HTMLElement => screen.getByRole("button", { name: "Design aircraft" });

describe("the marks", () => {
  test("a changed field says what it was; the rest say as in the run", () => {
    renderRerun(RERUN_DRAFT);
    expect(markOf("Endurance (h)")).toBe("changed, was 2.0 h");
    expect(rowOf("Endurance (h)")).toHaveAttribute("data-origin", "user");
    expect(screen.getByLabelText("Endurance (h)")).toHaveAccessibleDescription("changed, was 2.0 h 0.2–48");
    for (const { key, label } of [...MODEL.byKey.values()].filter((f) => f.key !== "endurance_hours")) {
      expect([key, markOf(label)]).toEqual([key, "as in the run"]);
      expect(rowOf(label)).toHaveAttribute("data-origin", "default");
    }
    expect(screen.getByText("Design assumptions · 16 as in the run")).toBeInTheDocument();
    expect(screen.getByText("Laser kit settings · as in the run")).toBeInTheDocument();
  });

  test("the legend names the two marks", () => {
    renderRerun();
    const legend = screen.getByRole("list", { name: "Compared with the run" });
    expect(within(legend).getAllByRole("listitem").map((item) => item.textContent))
      .toEqual(["changed", "as in the run"]);
    expect(screen.queryByRole("list", { name: "Field origins" })).toBeNull();
  });

  test("setting a field back removes the mark, by typing, by picking or by the switch", async () => {
    const { enter, user } = renderRerun();
    await enter(SPEED, "20");
    expect(markOf(SPEED)).toBe("changed, was 18.0 m/s");
    await enter(SPEED, "18");
    expect(markOf(SPEED)).toBe("as in the run");

    const size = screen.getByLabelText("Size class (US DoD group)");
    await user.selectOptions(size, "Group 2");
    expect(markOf("Size class (US DoD group)")).toBe("changed, was auto");
    await user.selectOptions(size, "auto");
    expect(markOf("Size class (US DoD group)")).toBe("as in the run");

    const runway = screen.getByRole("switch", { name: "Runway available" });
    await user.click(runway);
    expect(markOf("Runway available")).toBe("changed, was yes");
    await user.click(runway);
    expect(markOf("Runway available")).toBe("as in the run");
  });

  test("any other value is marked, however small, and the box shows what is sent", async () => {
    const { enter, state } = renderRerun();
    await enter("Range: radius from base (km)", "15.4");
    expect(markOf("Range: radius from base (km)")).toBe("changed, was 15 km");
    expect(screen.getByLabelText("Range: radius from base (km)")).toHaveValue("15.4");
    expect(state().values.combat_radius_km).toBe(15.4);
    await enter("Range: radius from base (km)", "15");
    expect(markOf("Range: radius from base (km)")).toBe("as in the run");
  });

  test("a long number of the run shows six digits, is sent whole, and can be told from a near one", async () => {
    const { enter, state, user } = renderRerun(draftWith({ cruise_speed_ms: 27.77777777777778 }));
    expect(screen.getByLabelText(SPEED)).toHaveValue("27.7778");
    await user.click(screen.getByLabelText(SPEED));
    await user.tab();
    expect(state().values.cruise_speed_ms).toBe(27.77777777777778);
    expect(markOf(SPEED)).toBe("as in the run");
    await enter(SPEED, "27.77780");
    expect(screen.getByLabelText(SPEED)).toHaveValue("27.7778");
    expect(markOf(SPEED)).toBe("changed, was 27.77778 m/s");
    await enter(SPEED, "27.77777778");
    expect(screen.getByLabelText(SPEED)).toHaveValue("27.77777778"); // as typed
    expect(markOf(SPEED)).toBe("changed, was 27.7778 m/s");
  });

  test("a number too long for its box says the whole of it on hover; one that fits says nothing", async () => {
    const { enter } = renderRerun();
    await enter(SPEED, "27.77777777777778");
    expect(screen.getByLabelText(SPEED)).toHaveAttribute("title", "27.77777777777778");
    expect(screen.getByLabelText("Endurance (h)")).not.toHaveAttribute("title");
    await enter("Tube 1 OD (mm)", "6.123456789");
    expect(screen.getByLabelText("Tube 1 OD (mm)")).toHaveAttribute("title", "6.123456789");
  });

  test("a proposal's long numbers show six digits too, or enough to tell them from the run's", () => {
    const { run } = MANUAL_DRAFT;
    const sheetOf = (cruise: number, reserve: number) => ({ ...run,
      requirements: { ...run.requirements, cruise_speed_ms: cruise },
      design_assumptions: { ...run.design_assumptions, battery_reserve_fraction: reserve } });
    renderRerun({ ...MANUAL_DRAFT, run: sheetOf(18, 0.2), sheet: sheetOf(27.77777777777778, 0.2000001234) });
    expect(screen.getByLabelText(SPEED)).toHaveValue("27.7778");
    expect(markOf(SPEED)).toBe("changed, was 18.0 m/s");
    expect(screen.getByLabelText("Battery reserve (fraction)")).toHaveValue("0.2000001");
    expect(markOf("Battery reserve (fraction)")).toBe("changed, was 0.2");
  });

  test("a hand limit that will run as the run's goes back to it when the person leaves the box", async () => {
    const { enter, state } = renderRerun(draftWith({ hand_launch_max_stall_speed_ms: 10.123 }));
    const box = screen.getByLabelText(HAND_STALL);
    await enter(HAND_STALL, "10.126");
    expect(box).toHaveValue("10.123");
    await enter(HAND_STALL, "9");
    await enter(HAND_STALL, "10.12");
    expect(box).toHaveValue("10.123");
    expect(state().values.hand_launch_max_stall_speed_ms).toBe(10.123);
    expect(markOf(HAND_STALL)).toBe("as in the run");
    // The default means nothing special here: this value runs as it is.
    await enter(HAND_STALL, "8.338");
    expect(box).toHaveValue("8.338");
    expect(markOf(HAND_STALL)).toBe("changed, was 10.123 m/s");
  });

  test("a run's own odd value is shown whole in the mark", async () => {
    const { enter } = renderRerun(draftWith({ combat_radius_km: 15.4 }));
    expect(screen.getByLabelText("Range: radius from base (km)")).toHaveValue("15.4");
    await enter("Range: radius from base (km)", "15");
    expect(markOf("Range: radius from base (km)")).toBe("changed, was 15.4 km");
  });

  test("a hand limit is the run's within the server's tolerance", async () => {
    const { enter } = renderRerun();
    expect(screen.getByLabelText(HAND_STALL)).toHaveValue("8.33");
    expect(MANUAL_DRAFT.run.requirements.hand_launch_max_stall_speed_ms).toBe(8.333333333333334);
    await enter(HAND_STALL, "9");
    expect(markOf(HAND_STALL)).toBe("changed, was 8.33 m/s");
    await enter(HAND_STALL, "8.33");
    expect(markOf(HAND_STALL)).toBe("as in the run");
    await enter(HAND_STALL, "8.34");
    expect(markOf(HAND_STALL)).toBe("changed, was 8.33 m/s");
  });

  test("assumptions and kit settings say what they were, and go back to the run's, not the defaults", async () => {
    const { enter, state, user } = renderRerun(draftWith({}, { liion_power_cell_max_c_rate: 5, battery_reserve_fraction: 0.3 }));
    expect(markOf(C_RATE)).toBe("as in the run");
    await enter(C_RATE, "4");
    await enter("Battery reserve (fraction)", "0.25");
    expect(markOf(C_RATE)).toBe("changed, was 5 C");
    expect(markOf("Battery reserve (fraction)")).toBe("changed, was 0.3");
    expect(screen.getByText("Design assumptions · 2 changed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back to the run's values" }));
    expect(state().assumptions.liion_power_cell_max_c_rate).toBe(5);
    expect(markOf(C_RATE)).toBe("as in the run");

    await enter(BED, "500");
    await enter("Carbon rod diameters (mm)", "3");
    expect(markOf(BED)).toBe("changed, was 600 mm");
    expect(markOf("Carbon rod diameters (mm)")).toBe("changed, was 3, 4, 5, 6, 8 mm");
    await user.click(screen.getByRole("button", { name: "Back to the run's values, laser kit" }));
    expect(state().kit).toBe(MANUAL_DRAFT.run.kit);
  });

  test("hostile text from the run is shown as text", () => {
    const hostile = "<img src=x onerror=alert(1)>";
    const draft = draftWith({ payload_model: hostile });
    renderRerun({ ...draft, sheet: MANUAL_DRAFT.sheet });
    expect(markOf("Payload")).toBe(`changed, was ${hostile}`);
    expect(document.querySelector("img")).toBeNull();
  });
});

describe("blank and unreadable numbers", () => {
  test("are kept as typed, marked, and counted", async () => {
    const { enter, onReview, state, user } = renderRerun();
    await enter(SPEED, "18,5");
    expect(screen.getByLabelText(SPEED)).toHaveValue("18,5");
    expect(state().values.cruise_speed_ms).toBeNull();
    expect(markOf(SPEED)).toBe("changed, was 18.0 m/s");
    expect(screen.getByLabelText(SPEED)).toHaveAccessibleDescription(/Enter a number\./);
    await enter(C_RATE, "");
    await enter("Tube 1 OD (mm)", "6,5");
    expect(review()).toHaveAccessibleDescription("Fix 3 fields on the sheet first.");
    await user.click(review());
    expect(onReview).not.toHaveBeenCalled();
    expect(screen.getByLabelText(SPEED)).toHaveFocus();
  });
});

describe("a locked field", () => {
  const LOCKED = ["Mission name", "Sensor type (Custom payload)",
    "EPP panel density (kg/m³)", "EPP block density (kg/m³)"];

  test("is off and described by its reason", async () => {
    const { state, user } = renderRerun();
    const before = state();
    for (const label of LOCKED) {
      const input = screen.getByLabelText(label);
      expect(input).toHaveAttribute("aria-disabled", "true");
      expect(input).toHaveAttribute("readonly");
      expect(input).toHaveAccessibleDescription(new RegExp(`${REASON.replace(".", "\\.")}$`));
      expect(within(rowOf(label)).getByText(REASON)).toBeVisible();
      await user.type(input, "7{Enter}");
      await user.tab();
    }
    expect(state()).toBe(before);
    expect(screen.getAllByText(REASON)).toHaveLength(LOCKED.length);
    expect(screen.getByLabelText(SPEED)).not.toHaveAttribute("aria-disabled");
  });

  test("shows the run's value in the sheet's words, and Tab reaches it", async () => {
    const { user } = renderRerun();
    expect(screen.getByLabelText("Mission name")).toHaveValue("Coast watch");
    expect(screen.getByLabelText("Sensor type (Custom payload)"))
      .toHaveValue("Not stated: inside the pod, looking down (default)");
    expect(screen.getByLabelText("EPP panel density (kg/m³)")).toHaveValue("45");
    screen.getByRole("button", { name: "Fields" }).focus();
    await user.tab();
    expect(screen.getByLabelText("Mission name")).toHaveFocus();
  });

  test("never blocks the review, even with a value today's sheet would refuse", async () => {
    const { onReview, user } = renderRerun(draftWith({ mission_name: "", payload_sensor_type: "retired_type" },
      { epp_panel_density_kg_m3: -1 }));
    expect(screen.getByLabelText("Sensor type (Custom payload)")).toHaveValue("retired_type");
    for (const label of LOCKED) expect(screen.getByLabelText(label)).not.toHaveAttribute("aria-invalid", "true");
    expect(review()).not.toHaveAttribute("aria-disabled");
    await user.click(review());
    expect(onReview).toHaveBeenCalledOnce();
  });
});

test("without marks the sheet shows origins as before", () => {
  render(
    <MissionSheet model={MODEL} values={{ ...SCHEMA.defaults, endurance_hours: 3 }}
      origins={{ endurance_hours: "user" }} errors={new Map()} onEdit={vi.fn()} collapsed={false}
      onToggleCollapsed={vi.fn()} />,
  );
  expect(markOf("Endurance (h)")).toBe("edited");
  expect(screen.getByLabelText("Endurance (h)")).toHaveAccessibleDescription("0.2–48");
  expect(markOf(SPEED)).toBe("default");
  expect(screen.getByRole("list", { name: "Field origins" })).toBeInTheDocument();
  expect(document.querySelector("[readonly], [aria-disabled]")).toBeNull();
});

test("a long mark wraps in its own rows only, so the normal sheet's layout stays", () => {
  expect(sheetCss).toMatch(/\.sheet-row\[data-was\] \.sheet-row-meta\s*{[^}]*flex-wrap: wrap/);
  expect(/\.sheet-row-meta\s*{([^}]*)}/.exec(sheetCss)?.[1]).not.toMatch(/wrap/);
});
