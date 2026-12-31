import type { RunSummary, RunTexts, RunVerdict } from "../api/types";
import { TextList } from "./DataTableView";
import { CLOSEST_FIXES, TECHNICAL_DETAIL, WARNINGS_HEADING } from "./resultsCopy";
import "./Overview.css";

export type VerdictTone = "good" | "warn" | "bad" | "neutral";

export const VERDICT_TONES: Record<string, VerdictTone> = {
  works: "good",
  kit_not_ready: "warn",
  flight_test_failed: "warn",
  does_not_close: "bad",
  error: "bad",
  ok: "neutral",
  needs_info: "neutral",
};

export function verdictTone(kind: string): VerdictTone {
  return (Object.hasOwn(VERDICT_TONES, kind) ? VERDICT_TONES[kind] : undefined) ?? "neutral";
}

interface VerdictBlockProps {
  summary: RunSummary | null;
  texts: RunTexts;
}

/** The verdict in words: the label is the tone, so colour never carries it alone. */
export function VerdictBlock({ summary, texts }: VerdictBlockProps) {
  const verdict = summary?.verdict ?? null;
  return (
    <section className="verdict-block" aria-label="Verdict">
      {texts.experimental_banner !== null && <p className="verdict-banner">{texts.experimental_banner}</p>}
      {verdict !== null && <VerdictBody verdict={verdict} />}
      {texts.warnings.length > 0 && (
        <>
          <h3>{WARNINGS_HEADING}</h3>
          <TextList items={texts.warnings} label={WARNINGS_HEADING} />
        </>
      )}
    </section>
  );
}

function VerdictBody({ verdict }: { verdict: RunVerdict }) {
  return (
    <>
      <p className="verdict-line">
        <span className={`verdict-pill tone-${verdictTone(verdict.kind)}`}>{verdict.label}</span>{" "}
        <span className="verdict-sentence">{verdict.sentence}</span>
      </p>
      <TextList items={verdict.bullets} label="Why" />
      {verdict.fixes.length > 0 ? (
        <>
          <h3>{CLOSEST_FIXES}</h3>
          <TextList items={verdict.fixes} label={CLOSEST_FIXES} />
        </>
      ) : verdict.fixes_note !== null && (
        <>
          <h3>{CLOSEST_FIXES}</h3>
          <p>{verdict.fixes_note}</p>
        </>
      )}
      {verdict.technical.length > 0 && (
        <details>
          <summary>{TECHNICAL_DETAIL}</summary>
          <TextList items={verdict.technical} label={TECHNICAL_DETAIL} />
        </details>
      )}
    </>
  );
}
