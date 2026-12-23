import type { ControlProps } from "./SheetRow";

/** About how many characters a line of the box holds, for a browser that cannot size it to its text. */
const CHARS_PER_LINE = 18;

export interface LockedControlProps extends ControlProps {
  /** The value in words. */
  text: string;
}

/**
 * A value that cannot be changed here, whatever kind of field it is: its text in a box that is off but not `disabled`,
 * so Tab reaches it, it can be selected and copied, and its reason is read as its description.
 */
export function LockedControl({ id, invalid, describedBy, text }: LockedControlProps) {
  return (
    <textarea id={id} className="sheet-text sheet-locked" readOnly aria-disabled="true" value={text}
      rows={Math.max(1, Math.ceil(text.length / CHARS_PER_LINE))} aria-invalid={invalid}
      aria-describedby={describedBy || undefined} />
  );
}
