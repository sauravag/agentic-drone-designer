import type { GateLine } from "../api/types";
import { NO_GATES_TEXT } from "./resultsCopy";
import "./Overview.css";

export const GATE_STATUS_WORDS: Record<string, string> = { pass: "Passed", fail: "Failed", "not gated": "Not applicable" };

export function gateStatusWord(status: string): string {
  return (Object.hasOwn(GATE_STATUS_WORDS, status) ? GATE_STATUS_WORDS[status] : undefined) ?? status;
}

/** The design checks: the summary line, then each gate with its status in words. Unknown gates keep the server's title. */
export function GatesPanel({ gates, checks, headingLevel = 3 }: { gates: GateLine[]; checks: string; headingLevel?: 3 | 4 }) {
  const Heading = headingLevel === 4 ? "h4" : "h3";
  return (
    <div className="gates-panel">
      <Heading>Design checks</Heading>
      <p>{checks}</p>
      {gates.length === 0 && <p>{NO_GATES_TEXT}</p>}
      <ul className="gate-list">
        {gates.map((gate, i) => (
          <li key={i} className={`gate gate-${gate.status === "fail" ? "fail" : "other"}`}>
            <p className="gate-head">
              <span className="gate-status">{gateStatusWord(gate.status)}</span>{" "}
              <strong>{gate.title}</strong>
            </p>
            <p>{gate.sentence}</p>
            <p className="gate-detail">{gate.detail}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
