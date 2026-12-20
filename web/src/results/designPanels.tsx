import { type ReactNode, useId } from "react";
import type { DataTable, RunDetail } from "../api/types";
import { StageCardView } from "../progress/StageCardView";
import { DataTableView, TextList } from "./DataTableView";
import { FlightTraceChart } from "./FlightTraceChart";
import { GatesPanel } from "./GatesPanel";
import { LazyAircraftView } from "./LazyAircraftView";
import { flightCard } from "./OverviewPanel";
import {
  AERO_NOT_RUN_TEXT, BOM_CAPTION, COST_DETAIL_SUMMARY, FLIGHT_CAPTION, FLIGHT_NOT_RUN_TEXT, NO_AVIONICS_TEXT,
  NO_CRITIC_GATES_TEXT, NO_CRITIC_ITERATIONS_TEXT, NO_VIEWER_TEXT, PARTS_NOT_PRICED_TEXT, PARTS_NOT_RUN_TEXT,
  partsCostLine, SIZING_NOT_RUN_TEXT, VIEWER_CAPTION, VIEWER_DOWNLOAD_LABEL,
} from "./resultsCopy";
import "./Overview.css";

export interface PanelProps {
  detail: RunDetail;
  missionName: string;
  onOpenFiles: () => void;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className="overview-panel" aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {children}
    </section>
  );
}

function Table({ table, title, rowHeaders = false }: { table: DataTable | undefined; title: string; rowHeaders?: boolean }) {
  return table === undefined ? null : <DataTableView table={table} caption={title} rowHeaders={rowHeaders} />;
}

/** A section that only exists when its table does. */
function TableSection({ table, title, rowHeaders }: { table: DataTable | undefined; title: string; rowHeaders?: boolean }) {
  if (table === undefined) return null;
  return <Section title={title}><Table table={table} title={title} rowHeaders={rowHeaders} /></Section>;
}

export function SizingPanel({ detail }: PanelProps) {
  const { sizing, phases, propulsion } = detail.tables;
  if (sizing === undefined && phases === undefined && propulsion === undefined) {
    return <p>{SIZING_NOT_RUN_TEXT}</p>;
  }
  return (
    <div className="overview">
      <TableSection table={sizing} title="Sizing" rowHeaders />
      <TableSection table={phases} title="Mission phases" />
      <TableSection table={propulsion} title="Propulsion match" />
    </div>
  );
}

function CostSection({ detail }: { detail: RunDetail }) {
  const { tables, texts, summary } = detail;
  const summaryTable = tables.cost_summary;
  const partsCost = summary?.parts_cost ?? null;
  return (
    <Section title="Cost estimate">
      <TextList items={texts.cost_warnings} label="Cost warnings" />
      {summaryTable !== undefined ? <Table table={summaryTable} title="Cost summary" /> : (
        <>
          <p>{PARTS_NOT_PRICED_TEXT}</p>
          {partsCost !== null && <p>{partsCostLine(partsCost)}</p>}
        </>
      )}
      {tables.cost_detail !== undefined && (
        <details>
          <summary>{COST_DETAIL_SUMMARY}</summary>
          <Table table={tables.cost_detail} title="Cost detail" />
        </details>
      )}
      {texts.cost_footnote !== null && <p className="panel-caption">{texts.cost_footnote}</p>}
    </Section>
  );
}

function AvionicsSection({ detail }: { detail: RunDetail }) {
  const { tables, texts } = detail;
  const notes = texts.avionics_notes ?? [];
  const isEmpty = notes.length === 0 && texts.rc_loss === null
    && tables.link_budget === undefined && tables.power_budget === undefined && tables.wiring_pod === undefined;
  return (
    <Section title="Avionics and electrical">
      {isEmpty && <p>{NO_AVIONICS_TEXT}</p>}
      {notes.length > 0 && (
        <>
          <h3>Avionics notes</h3>
          <TextList items={notes} label="Avionics notes" />
        </>
      )}
      {texts.rc_loss !== null && <p>{texts.rc_loss}</p>}
      <TableSection table={tables.link_budget} title="Link budget" />
      <TableSection table={tables.power_budget} title="Power budget" />
      <TableSection table={tables.wiring_pod} title="Wiring and pod" />
    </Section>
  );
}

export function ComponentsPanel({ detail }: PanelProps) {
  const { bom } = detail.tables;
  return (
    <div className="overview">
      <Section title="Parts">
        {bom === undefined ? <p>{PARTS_NOT_RUN_TEXT}</p> : (
          <>
            <Table table={bom} title="Parts list" />
            <p className="panel-caption">{BOM_CAPTION}</p>
          </>
        )}
      </Section>
      <CostSection detail={detail} />
      <AvionicsSection detail={detail} />
    </div>
  );
}

/** Server text shown as sent: gust figures are characterisation, not limits, and the server says so. */
function GustSection({ table, notes, text, title }: {
  table: DataTable | undefined; notes?: string[] | null; text?: string | null; title: string;
}) {
  const lines = notes ?? [];
  if (table === undefined && lines.length === 0 && (text ?? null) === null) return null;
  return (
    <Section title={title}>
      <Table table={table} title={title} />
      <TextList items={lines} label={title} />
      {(text ?? null) !== null && <p>{text}</p>}
    </Section>
  );
}

export function AeroCadPanel({ detail }: PanelProps) {
  const { aero, cad, structure } = detail.tables;
  const { kit_summary: kit, structure_estimates: estimates } = detail.texts;
  const hasCad = cad !== undefined || kit !== null;
  return (
    <div className="overview">
      {aero === undefined && !hasCad && <p>{AERO_NOT_RUN_TEXT}</p>}
      <TableSection table={aero} title="Aerodynamics (VSPAERO)" />
      {hasCad && (
        <Section title="CAD, mass properties and packaging">
          <Table table={cad} title="CAD, mass properties and packaging" rowHeaders />
          {kit !== null && <p>{kit}</p>}
        </Section>
      )}
      <GustSection table={structure} notes={estimates} title="Gust loads and flutter" />
    </div>
  );
}

export function ViewerPanel({ detail, missionName, onOpenFiles }: PanelProps) {
  if (detail.scene_url === null) return <p>{NO_VIEWER_TEXT}</p>;
  return (
    <div className="overview">
      <LazyAircraftView sceneUrl={detail.scene_url} missionName={missionName} size="tall" onOpenFiles={onOpenFiles} />
      {detail.viewer_download_url !== null && (
        <div>
          {/* Task 15 wires the click to the in-page download. */}
          <button type="button">{VIEWER_DOWNLOAD_LABEL}</button>
          <p className="panel-caption">{VIEWER_CAPTION}</p>
        </div>
      )}
    </div>
  );
}

export function FlightTestPanel({ detail }: PanelProps) {
  const trace = detail.charts.flight_trace;
  const { fcs, gust_flight: gust } = detail.tables;
  const hasTrace = trace !== null && trace.length > 0;
  const card = flightCard(detail.stages);
  const gustText = detail.texts.gust_characterisation;
  if (!hasTrace && fcs === undefined && card === null && gust === undefined && gustText === null) {
    return <p>{FLIGHT_NOT_RUN_TEXT}</p>;
  }
  return (
    <div className="overview">
      <Section title="Flight control">
        <Table table={fcs} title="Flight control settings" rowHeaders />
        <p className="panel-caption">{FLIGHT_CAPTION}</p>
      </Section>
      {hasTrace && (
        <Section title="Flight traces">
          <div className="chart-pair">
            <FlightTraceChart samples={trace} series="roll_deg" title="Roll" />
            <FlightTraceChart samples={trace} series="pitch_deg" title="Pitch" />
          </div>
        </Section>
      )}
      {card !== null && <StageCardView card={{ ...card, seq: detail.stages.indexOf(card) }} />}
      <GustSection table={gust} text={gustText} title="Gust and crosswind cases (AUTO leg)" />
    </div>
  );
}

export function CriticPanel({ detail }: PanelProps) {
  const { gates: gateTable, critic_iterations: iterations } = detail.tables;
  const gates = detail.summary?.gates ?? [];
  const note = detail.texts.critic_note;
  return (
    <div className="overview">
      <Section title="Final critic gates">
        {gates.length > 0 && detail.summary !== null && <GatesPanel gates={gates} checks={detail.summary.checks} />}
        <Table table={gateTable} title="Critic gates table" />
        {gates.length === 0 && gateTable === undefined && <p>{NO_CRITIC_GATES_TEXT}</p>}
      </Section>
      <Section title="Critic iterations">
        {iterations === undefined ? <p>{NO_CRITIC_ITERATIONS_TEXT}</p> : <Table table={iterations} title="Critic iterations table" />}
        {note !== null && <p className="panel-caption">{note}</p>}
      </Section>
    </div>
  );
}
