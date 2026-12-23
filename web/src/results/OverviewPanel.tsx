import { type ReactNode, useId } from "react";
import type { RunDetail, StageCard } from "../api/types";
import { DataTableView, TextList } from "./DataTableView";
import { CostByGroupChart } from "./CostByGroupChart";
import { FlightTraceChart } from "./FlightTraceChart";
import { GatesPanel } from "./GatesPanel";
import { KpiStrip } from "./KpiStrip";
import { LazyAircraftView } from "./LazyAircraftView";
import { MassBudgetChart } from "./MassBudgetChart";
import {
  FLIGHT_CAPTION, FLIGHT_NOT_RUN_TEXT, KNOWN_TABLE_KEYS, MORE_RESULTS, NO_COST_TEXT, NO_MASS_TEXT, NO_VIEWER_TEXT,
  SIZING_NOT_RUN_TEXT,
} from "./resultsCopy";
import { StagesList } from "./StagesList";
import { VerdictBlock } from "./VerdictBlock";
import "./Overview.css";

const FLIGHT_STAGE = "flight";

interface OverviewPanelProps {
  detail: RunDetail;
  missionName: string;
  onOpenFiles: () => void;
  /** The run's options, right after the verdict they answer. */
  optionsPanel?: ReactNode;
}

/** The last flight card (the final attempt), or null. */
export function flightCard(stages: StageCard[]): StageCard | null {
  return stages.filter((card) => card.stage === FLIGHT_STAGE).at(-1) ?? null;
}

function FlightPanel({ detail }: { detail: RunDetail }) {
  const trace = detail.charts.flight_trace;
  const fcs = detail.tables.fcs;
  const hasTrace = trace !== null && trace.length > 0;
  const card = flightCard(detail.stages);
  const headingId = useId();
  return (
    <section className="overview-panel" aria-labelledby={headingId}>
      <h3 id={headingId}>Simulated flight test</h3>
      {!hasTrace && fcs === undefined && card === null ? <p>{FLIGHT_NOT_RUN_TEXT}</p> : (
        <>
          {card !== null && <p>{card.headline}</p>}
          {hasTrace && (
            <div className="chart-pair">
              <FlightTraceChart samples={trace} series="roll_deg" title="Roll" />
              <FlightTraceChart samples={trace} series="pitch_deg" title="Pitch" />
            </div>
          )}
          {fcs !== undefined && <DataTableView table={fcs} caption="Flight control settings" rowHeaders />}
          <p className="panel-caption">{FLIGHT_CAPTION}</p>
        </>
      )}
    </section>
  );
}

function MorePanels({ detail }: { detail: RunDetail }) {
  const extra = Object.entries(detail.tables).filter(([key]) => !KNOWN_TABLE_KEYS.has(key));
  if (extra.length === 0) return null;
  return (
    <section className="overview-panel">
      <h3>{MORE_RESULTS}</h3>
      {extra.map(([key, table]) => <DataTableView key={key} table={table} caption={key.replaceAll("_", " ")} />)}
    </section>
  );
}

/** The results Overview. Leaving it unmounts the 3D view, which aborts its fetch and disposes its engine. */
export function OverviewPanel({ detail, missionName, onOpenFiles, optionsPanel }: OverviewPanelProps) {
  const { summary, texts, charts } = detail;
  const massId = useId();
  const costId = useId();
  const askedId = useId();
  const mass = charts.mass_budget;
  const cost = charts.cost_by_group;
  if (summary === null) {
    return (
      <div className="overview">
        <VerdictBlock summary={null} texts={texts} />
        {optionsPanel}
        <p>{SIZING_NOT_RUN_TEXT}</p>
        <StagesList stages={detail.stages} />
        <MorePanels detail={detail} />
      </div>
    );
  }
  return (
    <div className="overview">
      <VerdictBlock summary={summary} texts={texts} />
      {optionsPanel}
      <KpiStrip tiles={summary.kpis} />
      <div className="overview-row">
        <section className="overview-panel" aria-label="3D view">
          {detail.scene_url !== null
            ? <LazyAircraftView sceneUrl={detail.scene_url} missionName={missionName} size="compact" onOpenFiles={onOpenFiles} />
            : <p>{NO_VIEWER_TEXT}</p>}
        </section>
        <GatesPanel gates={summary.gates} checks={summary.checks} />
      </div>
      <FlightPanel detail={detail} />
      <section className="overview-panel" aria-labelledby={massId}>
        <h3 id={massId}>Mass budget</h3>
        {mass !== null && mass.length > 0
          ? <MassBudgetChart items={mass} title="Mass budget" />
          : <p>{NO_MASS_TEXT}</p>}
      </section>
      <section className="overview-panel" aria-labelledby={costId}>
        <h3 id={costId}>Cost by group</h3>
        {cost !== null && cost.length > 0 ? (
          <>
            <CostByGroupChart groups={cost} title="Cost by group" />
            {texts.cost_footnote !== null && <p className="panel-caption">{texts.cost_footnote}</p>}
          </>
        ) : <p>{NO_COST_TEXT}</p>}
      </section>
      <section className="overview-panel" aria-labelledby={askedId}>
        <h3 id={askedId}>What you asked for and what you got</h3>
        {summary.asked_got !== null && <DataTableView table={summary.asked_got} caption="Asked and got" />}
        {texts.payload_summary !== null && <p>{texts.payload_summary}</p>}
        {texts.avionics_summary !== null && <p>{texts.avionics_summary}</p>}
        {summary.assumptions_used !== null && <p>{summary.assumptions_used}</p>}
      </section>
      {texts.assumptions.length > 0 && (
        <details>
          <summary>Assumptions made while reading the request</summary>
          <TextList items={texts.assumptions} label="Assumptions made while reading the request" />
        </details>
      )}
      <StagesList stages={detail.stages} />
      <MorePanels detail={detail} />
    </div>
  );
}
