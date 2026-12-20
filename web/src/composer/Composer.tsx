/**
 * The description box under the thread. Enter sends, Shift+Enter adds a line, Preview shows the chips a parse would
 * fill without touching the sheet. With no LLM the box is disabled and says why (spec decision 6).
 */
import { useId, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";

import type { Meta, ParseResponse } from "../api/types";
import { charCount, clipToChars } from "../format/text";
import type { ParsePreview } from "./useMissionChat";
import "./Composer.css";

export const LLM_DOCS_POINTER = "See “Choosing the LLM” in the README.";
const NO_LLM_DEFAULT = "No LLM is configured.";
const PLACEHOLDER = "Describe the mission, e.g. carry 1 kg for 2 hours, 15 km out, runway take-off…";

export interface ComposerProps {
  maxChars: number;
  llm: Meta["llm"];
  busy: boolean;
  /** Shown only while its text matches the box's trimmed text, so the "Send to fill" hint is never stale. */
  preview: ParsePreview | null;
  previewError: string | null;
  onPreview: (text: string) => void;
  onSend: (text: string) => Promise<boolean>;
  /** Why the composer is off for now (a design is running), shown in place of the LLM note; null when it is on. */
  lockedReason?: string | null;
}

export function Composer(props: ComposerProps) {
  const { maxChars, llm, busy, preview, previewError, onPreview, onSend, lockedReason = null } = props;
  const [text, setText] = useState("");
  const boxId = useId();
  const noteId = useId();
  const trimmed = text.trim();
  const isDisabled = !llm.available || lockedReason !== null;
  const note = lockedReason ?? (llm.available ? null : `${llm.problem ?? NO_LLM_DEFAULT} ${LLM_DOCS_POINTER}`);
  const canSubmit = !isDisabled && !busy && trimmed.length > 0;
  const currentPreview = preview !== null && preview.text === trimmed ? preview.response : null;

  async function submit(): Promise<void> {
    if (!canSubmit) return;
    if (await onSend(trimmed)) setText("");
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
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
        aria-describedby={note === null ? undefined : noteId}
        // The cap is enforced here in code points; a `maxLength` attribute would count UTF-16 units instead.
        onChange={(event) => setText(clipToChars(event.target.value, maxChars))}
        onKeyDown={handleKeyDown}
      />
      <div className="composer-bar">
        <span className="composer-count mono">{`${charCount(text)} / ${maxChars}`}</span>
        <button type="button" className="composer-preview" disabled={!canSubmit} onClick={() => onPreview(trimmed)}>
          Preview
        </button>
        <button type="submit" className="composer-send" disabled={!canSubmit}>
          Send
        </button>
      </div>
      {note !== null && <p id={noteId} className="composer-note">{note}</p>}
      {currentPreview !== null && <PreviewRow preview={currentPreview} />}
      {previewError !== null && (
        <p className="composer-error" role="status">
          {previewError}
        </p>
      )}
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
