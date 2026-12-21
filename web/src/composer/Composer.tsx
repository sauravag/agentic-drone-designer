/**
 * The description box under the thread. Enter sends, Shift+Enter adds a line, Preview shows the chips a parse would
 * fill without touching the sheet. With no LLM the box is disabled and says why (spec decision 6).
 */
import { useId } from "react";
import type { FormEvent } from "react";

import type { Meta, ParseResponse } from "../api/types";
import { clipToChars } from "../format/text";
import { enterToSend } from "./enterToSend";
import { LLM_DOCS_POINTER } from "./llmCopy";
import { capCountText, capReachedText, isAtCap } from "./textCap";
import type { ParsePreview, PreviewFailure } from "./useMissionChat";
import "./Composer.css";

const NO_LLM_DEFAULT = "No LLM is configured.";
/** Said once when the description reaches the cap. */
export function descriptionCapText(maxChars: number): string {
  return capReachedText("Descriptions", maxChars);
}

const PLACEHOLDER = "Describe the mission, e.g. carry 1 kg for 2 hours, 15 km out, runway take-off…";

export interface ComposerProps {
  /** What the box holds; the shell keeps it in the mission draft, so it outlives the results screen. */
  text: string;
  onTextChange: (text: string) => void;
  maxChars: number;
  llm: Meta["llm"];
  busy: boolean;
  /** Shown only while its text matches the box's trimmed text, so the "Send to fill" hint is never stale. */
  preview: ParsePreview | null;
  /** Shown only while its text matches the box's trimmed text, as the preview is. */
  previewError: PreviewFailure | null;
  onPreview: (text: string) => void;
  onSend: (text: string) => Promise<boolean>;
  /** Why the composer is off for now (a design is running), shown in place of the LLM note; null when it is on. */
  lockedReason?: string | null;
}

export function Composer(props: ComposerProps) {
  const { text, onTextChange, maxChars, llm, busy, preview, previewError, onPreview, onSend, lockedReason = null } = props;
  const boxId = useId();
  const noteId = useId();
  const countId = useId();
  const trimmed = text.trim();
  const isDisabled = !llm.available || lockedReason !== null;
  const note = lockedReason ?? (llm.available ? null : `${llm.problem ?? NO_LLM_DEFAULT} ${LLM_DOCS_POINTER}`);
  const canSubmit = !isDisabled && !busy && trimmed.length > 0;
  const currentPreview = preview !== null && preview.text === trimmed ? preview.response : null;
  const currentError = previewError !== null && previewError.text === trimmed ? previewError.message : null;
  // The one status region: a failed preview first, then reaching the cap. Each is said once, when it appears.
  const spoken = currentError ?? (isAtCap(text, maxChars) ? descriptionCapText(maxChars) : "");

  async function submit(): Promise<void> {
    if (!canSubmit) return;
    if (await onSend(trimmed)) onTextChange("");
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submit();
  }

  return (
    <form className="composer" onSubmit={handleSubmit}>
      <label className="visually-hidden" htmlFor={boxId}>
        Describe the mission
      </label>
      <textarea
        id={boxId}
        className="composer-box"
        rows={3}
        value={text}
        placeholder={PLACEHOLDER}
        disabled={isDisabled}
        aria-describedby={note === null ? countId : `${countId} ${noteId}`}
        // The cap is enforced here in code points; a `maxLength` attribute would count UTF-16 units instead.
        onChange={(event) => onTextChange(clipToChars(event.target.value, maxChars))}
        onKeyDown={(event) => enterToSend(event, () => void submit())}
      />
      <div className="composer-bar">
        <span id={countId} className="composer-count mono">{capCountText(text, maxChars)}</span>
        <button type="button" className="composer-preview" disabled={!canSubmit} onClick={() => onPreview(trimmed)}>
          Preview
        </button>
        <button type="submit" className="composer-send" disabled={!canSubmit}>
          Send
        </button>
      </div>
      {note !== null && <p id={noteId} className="composer-note">{note}</p>}
      {currentPreview !== null && <PreviewRow preview={currentPreview} />}
      {/* Always mounted, so what it says is announced as it appears. */}
      <p className={currentError === null ? "composer-status" : "composer-status composer-error"} role="status">
        {spoken}
      </p>
    </form>
  );
}

function PreviewRow({ preview }: { preview: ParseResponse }) {
  return (
    <div className="composer-previewrow">
      <span className="composer-previewlabel">Preview:</span>
      <ul className="composer-chips">
        {preview.chips.map((chip) => (
          <li key={chip.field} className="composer-chip">{`${chip.label}: ${chip.text}`}</li>
        ))}
      </ul>
      <span className="composer-hint">Send to fill the sheet.</span>
    </div>
  );
}
