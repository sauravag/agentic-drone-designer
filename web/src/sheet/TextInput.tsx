import { useState, type ChangeEvent, type KeyboardEvent } from "react";

import type { ControlProps } from "./SheetRow";

export interface TextInputProps extends ControlProps {
  value: string;
  maxLength: number | null;
  /** The accessible name, for an input without a <label> (a table cell). */
  label?: string;
  /** Wraps a long value over several lines, so all of it can be read in a narrow column. It stays one line of text. */
  wraps?: boolean;
  onCommit: (value: string) => void;
}

const LINE_BREAKS = /\s*[\r\n]+\s*/g;

/** Keeps the typed text locally and commits it on blur or Enter when it changed; Escape puts the value back. */
export function TextInput(props: TextInputProps) {
  const { id, invalid, describedBy, value, maxLength, label, wraps = false, onCommit } = props;
  const [draft, setDraft] = useState<string>(value);
  // True from the person's first keystroke until they commit, leave or press Escape.
  const [isTyping, setTyping] = useState(false);
  // Re-seed during render, not in an effect: the box never shows a stale draft that a blur could commit. A draft the
  // person is still typing survives an outside write (a parse); leaving commits it, Escape shows the store's value.
  const [seenValue, setSeenValue] = useState<string>(value);
  if (seenValue !== value) {
    setSeenValue(value);
    if (!isTyping) setDraft(value);
  }
  const commit = (): void => {
    setTyping(false);
    if (draft !== value) onCommit(draft);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>): void => {
    if (event.key === "Enter") {
      if (wraps) event.preventDefault(); // no line break
      commit();
    }
    if (event.key === "Escape") {
      setTyping(false);
      setDraft(value);
    }
  };
  const onChange = (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>): void => {
    setTyping(true);
    setDraft(wraps ? event.target.value.replace(LINE_BREAKS, " ") : event.target.value);
  };
  const shared = {
    id, className: "sheet-text", value: draft, maxLength: maxLength ?? undefined, "aria-label": label,
    "aria-invalid": invalid, "aria-describedby": describedBy || undefined, onChange, onBlur: commit, onKeyDown,
  };
  return wraps ? <textarea rows={2} {...shared} /> : <input type="text" {...shared} />;
}
