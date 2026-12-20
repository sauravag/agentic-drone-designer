import type { RunDetail, StageCard } from "../api/types";
import { DataTableView, TextList } from "./DataTableView";
import { CostByGroupChart } from "./CostByGroupChart";
import { FlightTraceChart } from "./FlightTraceChart";
import { GatesPanel } from "./GatesPanel";
import { KpiStrip } from "./KpiStrip";
import { LazyAircraftView } from "./LazyAircraftView";
import { MassBudgetChart } from "./MassBudgetChart";
import {
  FLIGHT_CAPTION, FLIGHT_NOT_RUN_TEXT, KNOWN_TABLE_KEYS, MORE_RESULTS, NO_VIEWER_TEXT, SIZING_NOT_RUN_TEXT,
} from "./resultsCopy";
import { StagesList } from "./StagesList";
import { VerdictBlock } from "./VerdictBlock";
import "./Overview.css";

const FLIGHT_STAGE = "flight";

interface OverviewPanelProps {
  detail: RunDetail;
  missionName: string;
  onOpenFiles: () => void;
}

/** The last flight card (the final attempt), or null. */
function flightCard(stages: StageCard[]): StageCard | null {
  return stages.filter((card) => card.stage === FLIGHT_STAGE).at(-1) ?? null;
}

function FlightPanel({ detail }: { detail: RunDetail }) {
  const trace = detail.charts.flight_trace;
  const fcs = detail.tables.fcs;
  const hasTrace = trace !== null && trace.length > 0;
  const card = flightCard(detail.stages);
  return (
    <section className="overview-panel" aria-labelledby="flight-heading">
      <h3 id="flight-heading">Simulated flight test</h3>
      {!hasTrace && fcs === undefined ? <p>{FLIGHT_NOT_RUN_TEXT}</p> : (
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
export function OverviewPanel({ detail, missionName, onOpenFiles }: OverviewPanelProps) {
  const { summary, texts, charts } = detail;
  if (summary === null) return <p>{SIZING_NOT_RUN_TEXT}</p>;
  const mass = charts.mass_budget;
  const cost = charts.cost_by_group;
  return (
    <div className="overview">
      <VerdictBlock summary={summary} texts={texts} />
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
      {mass !== null && mass.length > 0 && (
        <section className="overview-panel" aria-labelledby="mass-heading">
          <h3 id="mass-heading">Mass budget</h3>
          <MassBudgetChart items={mass} title="Mass budget" />
        </section>
      )}
      {cost !== null && cost.length > 0 && (
        <section className="overview-panel" aria-labelledby="cost-heading">
          <h3 id="cost-heading">Cost by group</h3>
          <CostByGroupChart groups={cost} title="Cost by group" />
          {texts.cost_footnote !== null && <p className="panel-caption">{texts.cost_footnote}</p>}
        </section>
      )}
      <section className="overview-panel" aria-labelledby="asked-heading">
        <h3 id="asked-heading">What you asked for and what you got</h3>
        {summary.asked_got !== null && <DataTableView table={summary.asked_got} caption="Asked and got" />}
        <p>{summary.checks}</p>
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
