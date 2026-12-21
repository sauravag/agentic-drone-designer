/** The 3D view's text alternative: the server's description, CG line, chips and notes, as text nodes in one paragraph. */
import { Fragment } from "react";
import type { SceneData } from "./sceneTypes";

/** The scene's own sentences, in order: description, CG, chips, then notes. */
export function sceneLines(data: SceneData): string[] {
  return [data.description, data.cg_text, ...data.chips.map((chip) => `${chip.label} ${chip.value}`), ...data.notes];
}

export function SceneDescription({ id, lines }: { id?: string; lines: readonly string[] }) {
  return (
    <p id={id} className="viewer-description">
      {lines.map((line, index) => (
        <Fragment key={index}>{index > 0 && " "}<span className="viewer-line">{line}</span></Fragment>
      ))}
    </p>
  );
}
