import type { ParseChip } from "../api/types";

export interface UnderstoodCardProps {
  chips: ParseChip[];
  notes: string[];
}

/** What a parse understood: one cell per chip (label over text), then its notes. All plain text. */
export function UnderstoodCard({ chips, notes }: UnderstoodCardProps) {
  return (
    <section className="understood">
      <h3 className="understood-heading">Understood · filled in on the sheet</h3>
      <div className="understood-cells">
        {chips.map((chip, index) => (
          <div className="understood-cell" key={`${chip.field}-${index}`}>
            <small>{chip.label}</small>
            <span>{chip.text}</span>
          </div>
        ))}
      </div>
      {notes.length > 0 && (
        <div className="understood-notes">
          <h4>Notes from reading the description</h4>
          <ul>
            {notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
