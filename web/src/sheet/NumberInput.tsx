import { useState, type KeyboardEvent } from "react";

import { parseNumberText } from "../format/number";
import type { ControlProps } from "./SheetRow";

/** About how many digits a row's box shows; the kit's cells are narrower. */
const BOX_CHARS = 14;
export const CELL_CHARS = 6;

export interface NumberInputProps extends ControlProps {
  /** Text is what the person typed that is no number, given to `onUnreadable` and shown as it was. */
  value: number | string | null;
  /** How a number `value` reads. */
  text: string;
  /** The number that will run when the person leaves the box with this one; left out, it is that number itself. */
  settle?: (typed: number) => number;
  /** How many characters the box shows: a longer number is cut off, so its title says the whole of it. */
  boxChars?: number;
  /** The accessible name, for an input without a <label> (a table cell). */
  label?: string;
  onCommit: (value: number | null) => void;
  /**
   * Takes text that is no number, where an empty box is allowed and the two must not be confused. Without it such text
   * commits null, which is right only where a blank is an error too.
   */
  onUnreadable?: (text: string) => void;
}

/**
 * A decimal text box that keeps what the person types locally and commits on blur or Enter.
 * Junk commits `null`, or goes to `onUnreadable` (the sheet then shows the error); Escape puts the shown value back.
 */
export function NumberInput(props: NumberInputProps) {
  const { id, value, text: numberText, settle, invalid, describedBy, label, onCommit, onUnreadable,
    boxChars = BOX_CHARS } = props;
  const shown = typeof value === "number" ? numberText : value ?? "";
  const [draft, setDraft] = useState<string>(shown);

  // True from the person's first keystroke until they commit, leave or press Escape.
  const [isTyping, setTyping] = useState(false);

  // Re-seed from outside changes during render, not in an effect, so the box never shows a stale draft that a blur
  // could commit. Two drafts are kept: one the person is still typing (an outside write such as a parse must not wipe
  // it; leaving commits it, Escape shows the store's value), and junk that a null commit left, so they see what to fix.
  const [seen, setSeen] = useState<{ value: number | string | null; shown: string }>({ value, shown });
  if (!Object.is(seen.value, value) || seen.shown !== shown) {
    setSeen({ value, shown });
    if (!isTyping) {
      setDraft((current) => (value === null && parseNumberText(current) === null ? current : shown));
    }
  }

  const commit = (): void => {
    setTyping(false);
    // The box still shows the stored value as formatted: nothing was typed, so commit nothing. Parsing the shown
    // text would round the stored value (27.777… shown as "27.7778") and post it as a hand edit.
    if (draft === shown) return;
    const typed = parseNumberText(draft);
    const parsed = typed === null || settle === undefined ? typed : settle(typed);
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
      title={draft.length > boxChars ? draft : undefined}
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
