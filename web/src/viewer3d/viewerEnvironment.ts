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
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/** The scene colours of the theme the page shows now, from tokens.css through the computed style of <html>. */
export function readViewerColors(): SceneColors {
  const style = getComputedStyle(document.documentElement);
  const read = (token: string): string => style.getPropertyValue(token).trim();
  return {
    background: read(COLOR_TOKENS.background),
    gridFine: read(COLOR_TOKENS.gridFine),
    gridCoarse: read(COLOR_TOKENS.gridCoarse),
    skin: read(COLOR_TOKENS.skin),
    structure: read(COLOR_TOKENS.structure),
    trail: read(COLOR_TOKENS.trail),
    cg: read(COLOR_TOKENS.cg),
    scaleBar: read(COLOR_TOKENS.scaleBar),
  };
}

/** True when the viewer asked for less motion; false where matchMedia does not exist. */
export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(REDUCED_MOTION_QUERY).matches;
}
