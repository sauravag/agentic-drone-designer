import type { ReactNode } from "react";

import type { FieldValue, Origin } from "../api/types";
import { effectiveOrigins, effectiveValues, overruledReason } from "./arkStack";
import { ownValue } from "./assumptionModel";
import "./MissionSheet.css";
import { AS_IN_RUN, CHANGED, type RunMarks } from "./rowMarks";
import { ORIGIN_WORDS, SheetField } from "./SheetField";
import type { SheetModel, SheetSectionModel } from "./sheetModel";

export { ORIGIN_WORDS };

export interface MissionSheetProps {
  model: SheetModel;
  values: Record<string, FieldValue>;
  origins: Record<string, Origin>;
  errors: ReadonlyMap<string, string>;
  onEdit: (key: string, value: FieldValue) => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  /** The assumptions (Task 8). */
  children?: ReactNode;
  /** Depth and Design aircraft (Task 11). */
  footer?: ReactNode;
  /** Why the sheet can't be edited for now (a design is running); null while it can. */
  readOnlyReason?: string | null;
  /** In a re-run: the rows are marked against these values instead of showing `origins`. */
  runMarks?: RunMarks;
}

/** One sheet per page, so fixed ids are unique. */
const BODY_ID = "mission-sheet-body";
const TITLE_ID = "mission-sheet-title";
const SECTION_ID_PREFIX = "mission-sheet-section-";

type LegendItems = ReadonlyArray<{ origin: Origin; text: string }>;

/** The legend's words; the per-row badges use ORIGIN_WORDS. */
const LEGEND: LegendItems = [
  { origin: "chat", text: "from chat" },
  { origin: "user", text: "edited by you" },
  { origin: "default", text: "reference / default" },
];

/** The legend of a re-run, in the rows' colours. */
const RUN_LEGEND: LegendItems = [{ origin: "user", text: CHANGED }, { origin: "default", text: AS_IN_RUN }];

function Legend({ label, items }: { label: string; items: LegendItems }) {
  return (
    <ul className="sheet-legend" aria-label={label}>
      {items.map(({ origin, text }) => (
        <li key={origin} data-origin={origin}>
          <span className="sheet-swatch" aria-hidden="true" />
          {text}
        </li>
      ))}
    </ul>
  );
}

interface SectionProps extends Pick<MissionSheetProps, "values" | "origins" | "errors" | "onEdit" | "runMarks"> {
  section: SheetSectionModel;
  headingId: string;
}

function Section({ section, headingId, values, origins, errors, onEdit, runMarks }: SectionProps) {
  const shown = effectiveValues(values);
  const shownOrigins = effectiveOrigins(origins, values);
  return (
    <section className="sheet-section" aria-labelledby={headingId}>
      <h3 id={headingId}>{section.title}</h3>
      {section.fields.map((field) => (
        <SheetField key={field.key} field={field} value={shown[field.key] ?? null}
          overruled={overruledReason(field.key, values)}
          origin={shownOrigins[field.key] ?? "default"} error={errors.get(field.key) ?? null}
          run={runMarks === undefined ? null : { value: runMarks.values[field.key] ?? null,
            start: runMarks.start[field.key] ?? null,
            lockedReason: ownValue(runMarks.locked, field.key) ?? null }}
          onCommit={(value) => onEdit(field.key, value)} />
      ))}
    </section>
  );
}

/** The mission sheet, rendered from the schema: one section per layout entry, each field with origin and bounds. */
export function MissionSheet(props: MissionSheetProps) {
  const { model, collapsed, onToggleCollapsed, children, footer, readOnlyReason = null, runMarks } = props;
  const inputCount = model.sections.reduce((count, section) => count + section.fields.length, 0);

  return (
    <aside className="sheet" aria-label="Mission sheet" data-collapsed={collapsed}>
      <header className="sheet-header">
        <h2 id={TITLE_ID}>Mission sheet</h2>
        {!collapsed && <span className="sheet-count">{`${inputCount} inputs · bounds shown`}</span>}
        {/* The body is unmounted while collapsed, so aria-controls names it only while it is on the page. */}
        <button type="button" className="sheet-toggle" aria-expanded={!collapsed}
          aria-controls={collapsed ? undefined : BODY_ID} onClick={onToggleCollapsed}>
          <span aria-hidden="true">{collapsed ? "⇤" : "⇥"}</span>
          <span className="visually-hidden">Fields</span>
        </button>
      </header>
      {!collapsed && (
        <div id={BODY_ID} className="sheet-body">
          {readOnlyReason !== null && <p className="sheet-readonly">{readOnlyReason}</p>}
          {/* A disabled fieldset turns off every control inside it, the assumptions and the footer included. */}
          <fieldset className="sheet-fieldset" aria-labelledby={TITLE_ID} disabled={readOnlyReason !== null}>
            {runMarks === undefined ? <Legend label="Field origins" items={LEGEND} />
              : <Legend label="Compared with the run" items={RUN_LEGEND} />}
            {model.sections.map((section, index) => (
              <Section key={section.title} section={section} headingId={`${SECTION_ID_PREFIX}${index}`}
                values={props.values} origins={props.origins} errors={props.errors} onEdit={props.onEdit}
                runMarks={runMarks} />
            ))}
            {children}
            {footer !== undefined && <div className="sheet-footer">{footer}</div>}
          </fieldset>
        </div>
      )}
    </aside>
  );
}
