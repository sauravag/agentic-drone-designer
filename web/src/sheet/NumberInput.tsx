import { useState, type KeyboardEvent } from "react";

import { formatInputNumber, parseNumberText } from "../format/number";
import type { ControlProps } from "./SheetRow";

export interface NumberInputProps extends ControlProps {
  /** Text is what the person typed that is no number, given to `onUnreadable` and shown as it was. */
  value: number | string | null;
  format: string | null;
  /** The one value `format` may round, else every digit is shown (see `formatInputNumber`). */
  roundedValue?: number | null;
  /** The accessible name, for an input without a <label> (a table cell). */
  label?: string;
  onCommit: (value: number | null) => void;
  /**
   * Takes text that is no number, where an empty box is allowed and the two must not be confused. Without it such text
   * commits null, which is right only where a blank is an error too.
   */
  onUnreadable?: (text: string) => void;
}

function shownText(value: number | string | null, format: string | null, roundedValue: number | null): string {
  if (typeof value === "string") return value;
  return value === null ? "" : formatInputNumber(value, format, roundedValue);
}

/**
 * A decimal text box that keeps what the person types locally and commits on blur or Enter.
 * Junk commits `null`, or goes to `onUnreadable` (the sheet then shows the error); Escape puts the shown value back.
 */
export function NumberInput(props: NumberInputProps) {
  const { id, value, format, roundedValue = null, invalid, describedBy, label, onCommit, onUnreadable } = props;
  const shown = shownText(value, format, roundedValue);
  const [draft, setDraft] = useState<string>(shown);

  // True from the person's first keystroke until they commit, leave or press Escape.
  const [isTyping, setTyping] = useState(false);

  // Re-seed from outside changes during render, not in an effect, so the box never shows a stale draft that a blur
  // could commit. Two drafts are kept: one the person is still typing (an outside write such as a parse must not wipe
  // it; leaving commits it, Escape shows the store's value), and junk that a null commit left, so they see what to fix.
  const [seen, setSeen] = useState<{ value: number | string | null; format: string | null }>({ value, format });
  if (!Object.is(seen.value, value) || seen.format !== format) {
    setSeen({ value, format });
    if (!isTyping) {
      setDraft((current) => (value === null && parseNumberText(current) === null ? current : shown));
    }
  }

  const commit = (): void => {
    setTyping(false);
    // The box still shows the stored value as formatted: nothing was typed, so commit nothing. Parsing the shown
    // text would round the default hand limit (8.333… shown as "8.33") and post it as a hand edit.
    if (draft === shown) return;
    const parsed = parseNumberText(draft);
    const text = draft.trim();
    if (parsed === null && text !== "" && onUnreadable !== undefined) {
      if (text === value) setDraft(text);
      else onUnreadable(text);
      return;
    }
    if (!Object.is(parsed, value)) onCommit(parsed);
    // Nothing changed ("2.0000" for 2): show the stored value as the store formats it. Junk stays for the error.
    else if (parsed !== null) setDraft(shown);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    if (event.key === "Enter") commit();
    if (event.key === "Escape") {
      setTyping(false);
      setDraft(shown);
    }
  };

  return (
    <input
      id={id}
      type="text"
      inputMode="decimal"
      className="sheet-number mono"
      value={draft}
      aria-label={label}
      aria-invalid={invalid}
      aria-describedby={describedBy || undefined}
      onChange={(event) => {
        setTyping(true);
        setDraft(event.target.value);
      }}
      onBlur={commit}
      onKeyDown={onKeyDown}
    />
  );
}
