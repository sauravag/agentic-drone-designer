/** What the 3D view reads from the page: its `--viewer-*` colour tokens and the reduced-motion preference. */
import type { SceneColors } from "./sceneEngine";

const COLOR_TOKENS: Readonly<Record<keyof SceneColors, string>> = {
  background: "--viewer-bg",
  gridFine: "--viewer-grid-fine",
  gridCoarse: "--viewer-grid-coarse",
  skin: "--viewer-skin",
  structure: "--viewer-structure",
  trail: "--viewer-trail",
  cg: "--viewer-cg",
  scaleBar: "--viewer-scale-bar",
};
/** Used for a token the page does not define (tokens.css not loaded): tokens.css's default (dark) values. */
export const DEFAULT_VIEWER_COLORS: Readonly<SceneColors> = Object.freeze({
  background: "#14181d",
  gridFine: "#4b5563",
  gridCoarse: "#2b323b",
  skin: "#6b7f94",
  structure: "#9aa0a8",
  trail: "#fbbf24",
  cg: "#eeeeee",
  scaleBar: "#f97316",
});
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/**
 * The scene colours of the theme the page shows now, from tokens.css through the computed style of <html>. A token
 * the page lacks takes its default colour, with a warning in development so the gap is found.
 */
export function readViewerColors(): SceneColors {
  const style = getComputedStyle(document.documentElement);
  const missing: string[] = [];
  const read = (key: keyof SceneColors): string => {
    const value = style.getPropertyValue(COLOR_TOKENS[key]).trim();
    if (value !== "") return value;
    missing.push(COLOR_TOKENS[key]);
    return DEFAULT_VIEWER_COLORS[key];
  };
  const colors: SceneColors = {
    background: read("background"),
    gridFine: read("gridFine"),
    gridCoarse: read("gridCoarse"),
    skin: read("skin"),
    structure: read("structure"),
    trail: read("trail"),
    cg: read("cg"),
    scaleBar: read("scaleBar"),
  };
  if (missing.length > 0 && import.meta.env.DEV) {
    console.warn(`3D view: the page defines no ${missing.join(", ")}; using default colours.`);
  }
  return colors;
}

/** True when the viewer asked for less motion; false where matchMedia does not exist. */
export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(REDUCED_MOTION_QUERY).matches;
}
