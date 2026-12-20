import { countOf } from "../format/text";
import type { LogLine } from "./progressState";

/** The agent's raw lines, folded away: they are for debugging, not for following the run. */
export function TechnicalLog({ lines, dropped }: { lines: LogLine[]; dropped: number }) {
  return (
    <details className="technical-log">
      <summary>{`Technical log (${countOf(lines.length, "line")})`}</summary>
      {dropped > 0 && <p>{`${countOf(dropped, "earlier line")} not shown.`}</p>}
      <ol className="mono">
        {lines.map((line) => (
          <li key={line.seq}>{line.text}</li>
        ))}
      </ol>
    </details>
  );
}
