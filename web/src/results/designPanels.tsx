import { type ReactNode, useId } from "react";
import type { DataTable, RunDetail } from "../api/types";
import { StageCardView } from "../progress/StageCardView";
import { DownloadButton } from "./DownloadButton";
import type { Downloads } from "./useDownloads";
import { DataTableView, TextList } from "./DataTableView";
import { FlightTraceChart } from "./FlightTraceChart";
import { GatesPanel } from "./GatesPanel";
import { LazyAircraftView } from "./LazyAircraftView";
import { flightCard } from "./OverviewPanel";
import {
  AERO_NOT_RUN_TEXT, BOM_CAPTION, CHARACTERISATION_TEXT, COST_DETAIL_SUMMARY, FLIGHT_CAPTION, FLIGHT_NOT_RUN_TEXT,
  NO_AERO_TEXT, NO_AVIONICS_TEXT, NO_CAD_TEXT, NO_FCS_TEXT, NO_PHASES_TEXT, NO_PROPULSION_TEXT, NO_TRACES_TEXT,
  NO_CRITIC_GATES_TEXT, NO_CRITIC_ITERATIONS_TEXT, NO_VIEWER_TEXT, PARTS_NOT_PRICED_TEXT, PARTS_NOT_RUN_TEXT,
  partsCostLine, SIZING_NOT_RUN_TEXT, VIEWER_CAPTION, VIEWER_DOWNLOAD_LABEL,
} from "./resultsCopy";
import "./Overview.css";

const VIEWER_FILE_NAME = "viewer.html";

export interface PanelProps {
  detail: RunDetail;
  missionName: string;
  onOpenFiles: () => void;
  /** The results screen's one set of downloads (shared with its header; spoken by its status region). */
  downloads: Downloads;
  /** The run's options, which Overview shows after the verdict. */
  optionsPanel?: ReactNode;
}

function Section({ title, children, level = 3 }: { title: string; children: ReactNode; level?: 3 | 4 }) {
  const id = useId();
  const Heading = level === 4 ? "h4" : "h3";
  return (
    <section className="overview-panel" aria-labelledby={id}>
      <Heading id={id}>{title}</Heading>
      {children}
    </section>
  );
}

/** The table's region name always differs from its section heading ("<title> table"). */
function Table({ table, title, rowHeaders = false }: { table: DataTable | undefined; title: string; rowHeaders?: boolean }) {
  return table === undefined ? null : <DataTableView table={table} caption={`${title} table`} rowHeaders={rowHeaders} />;
}

interface TableSectionProps {
  table: DataTable | undefined;
  title: string;
  /** Said in a line when the table is absent. */
  missing: string;
  rowHeaders?: boolean;
  level?: 3 | 4;
}

/** A section for a table the stage should have written: its absence is said, never silent. */
function TableSection({ table, title, missing, rowHeaders, level }: TableSectionProps) {
  return (
    <Section title={title} level={level}>
      {table === undefined ? <p>{missing}</p> : <Table table={table} title={title} rowHeaders={rowHeaders} />}
    </Section>
  );
}

export function SizingPanel({ detail }: PanelProps) {
  const { sizing, phases, propulsion } = detail.tables;
  if (sizing === undefined && phases === undefined && propulsion === undefined) {
    return <p>{SIZING_NOT_RUN_TEXT}</p>;
  }
  return (
    <div className="overview">
      <Section title="Sizing">
        {sizing === undefined ? <p>{SIZING_NOT_RUN_TEXT}</p> : <Table table={sizing} title="Sizing" rowHeaders />}
      </Section>
      <TableSection table={phases} title="Mission phases" missing={NO_PHASES_TEXT} />
      <TableSection table={propulsion} title="Propulsion match" missing={NO_PROPULSION_TEXT} />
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

function AvionicsTable({ table, title }: { table: DataTable | undefined; title: string }) {
  if (table === undefined) return null;
  return <Section title={title} level={4}><Table table={table} title={title} /></Section>;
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
          <h4>Avionics notes</h4>
          <TextList items={notes} label="Avionics notes list" />
        </>
      )}
      {texts.rc_loss !== null && <p>{texts.rc_loss}</p>}
      <AvionicsTable table={tables.link_budget} title="Link budget" />
      <AvionicsTable table={tables.power_budget} title="Power budget" />
      <AvionicsTable table={tables.wiring_pod} title="Wiring and pod" />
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

/** Gust figures are characterisation, not limits: the client says so beside the server's own text, shown as sent. */
function GustSection({ table, notes, text, title }: {
  table: DataTable | undefined; notes?: string[] | null; text?: string | null; title: string;
}) {
  const lines = notes ?? [];
  const serverText = text ?? null;
  if (table === undefined && lines.length === 0 && serverText === null) return null;
  return (
    <Section title={title}>
      <p className="panel-caption">{CHARACTERISATION_TEXT}</p>
      <Table table={table} title={title} />
      <TextList items={lines} label={`${title} notes`} />
      {serverText !== null && <p>{serverText}</p>}
    </Section>
  );
}

export function AeroCadPanel({ detail }: PanelProps) {
  const { aero, cad, structure } = detail.tables;
  const { kit_summary: kit, structure_estimates: estimates } = detail.texts;
  const hasCad = cad !== undefined || kit !== null;
  const cadTitle = "CAD, mass properties and packaging";
  return (
    <div className="overview">
      {aero === undefined && !hasCad && <p>{AERO_NOT_RUN_TEXT}</p>}
      {(aero !== undefined || hasCad) && (
        <>
          <TableSection table={aero} title="Aerodynamics (VSPAERO)" missing={NO_AERO_TEXT} />
          <Section title={cadTitle}>
            {!hasCad && <p>{NO_CAD_TEXT}</p>}
            <Table table={cad} title={cadTitle} rowHeaders />
            {kit !== null && <p>{kit}</p>}
          </Section>
        </>
      )}
      <GustSection table={structure} notes={estimates} title="Gust loads and flutter" />
    </div>
  );
}

export function ViewerPanel({ detail, missionName, onOpenFiles, downloads }: PanelProps) {
  const downloadUrl = detail.viewer_download_url;
  return (
    <div className="overview">
      {detail.scene_url === null
        ? <p>{NO_VIEWER_TEXT}</p>
        : <LazyAircraftView sceneUrl={detail.scene_url} missionName={missionName} size="tall" onOpenFiles={onOpenFiles} />}
      {downloadUrl !== null && (
        <div>
          <DownloadButton label={VIEWER_DOWNLOAD_LABEL} state={downloads.stateOf(downloadUrl)}
            onClick={() => { downloads.start(downloadUrl, VIEWER_FILE_NAME); }} />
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
      {fcs === undefined ? <p>{NO_FCS_TEXT}</p> : (
        <Section title="Flight control">
          <Table table={fcs} title="Flight control settings" rowHeaders />
          <p className="panel-caption">{FLIGHT_CAPTION}</p>
        </Section>
      )}
      <Section title="Flight traces">
        {hasTrace ? (
          <div className="chart-pair">
            <FlightTraceChart samples={trace} series="roll_deg" title="Roll" />
            <FlightTraceChart samples={trace} series="pitch_deg" title="Pitch" />
          </div>
        ) : <p>{NO_TRACES_TEXT}</p>}
      </Section>
      {card !== null && <StageCardView card={{ ...card, seq: detail.stages.indexOf(card) }} />}
      <GustSection table={gust} text={gustText} title="Gust and crosswind cases (AUTO leg)" />
    </div>
  );
}

/** A table with no rows says nothing a reader can use: treat it as absent so its note shows instead. */
function withRows(table: DataTable | undefined): DataTable | undefined {
  return table !== undefined && table.rows.length > 0 ? table : undefined;
}

export function CriticPanel({ detail }: PanelProps) {
  const gateTable = withRows(detail.tables.gates);
  const iterations = withRows(detail.tables.critic_iterations);
  const gates = detail.summary?.gates ?? [];
  const note = detail.texts.critic_note;
  return (
    <div className="overview">
      <Section title="Final critic gates">
        {/* The summary's gates and the gates table are the same lines: show the richer one, the table only without it. */}
        {gates.length > 0 && detail.summary !== null
          ? <GatesPanel gates={gates} checks={detail.summary.checks} hasHeading={false} />
          : <Table table={gateTable} title="Critic gates" />}
        {gates.length === 0 && gateTable === undefined && <p>{NO_CRITIC_GATES_TEXT}</p>}
      </Section>
      <Section title="Critic iterations">
        {iterations === undefined ? <p>{NO_CRITIC_ITERATIONS_TEXT}</p> : <Table table={iterations} title="Critic iterations" />}
        {note !== null && <p className="panel-caption">{note}</p>}
      </Section>
    </div>
  );
}
