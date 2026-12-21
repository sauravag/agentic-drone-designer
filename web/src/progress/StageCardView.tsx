import { useId } from "react";

import type { CardTone } from "../api/types";
import type { CardView } from "./progressState";

/** Said in words next to the coloured edge, so a failure never rests on colour alone. */
export const TONE_WORDS: Record<CardTone, string | null> = { ok: "Passed", fail: "Did not pass", info: null };

/** One stage's card: every number in it is a display string the server wrote. */
export function StageCardView({ card }: { card: CardView }) {
  const titleId = useId();
  const toneWord = TONE_WORDS[card.tone];
  return (
    <article className={`stage-card stage-card-${card.tone}`} aria-labelledby={titleId}>
      <h3 id={titleId}>{card.title}</h3>
      {toneWord !== null && <p className="stage-card-tone">{toneWord}</p>}
      <p>{card.headline}</p>
      <dl>
        {card.lines.map((line, i) => (
          <div key={i} className="stage-card-line">
            <dt>{line.label}</dt>
            <dd>{line.value}</dd>
          </div>
        ))}
      </dl>
      {card.notes.length > 0 && (
        <ul aria-label="What changed">
          {card.notes.map((note, i) => (
            <li key={i}>{note}</li>
          ))}
        </ul>
      )}
    </article>
  );
}
