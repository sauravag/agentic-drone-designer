/** Elapsed time as the server prints it (progress.format_elapsed): whole seconds, rounded down, `m:ss`. */
const SECONDS_PER_MINUTE = 60;

/** Shown for a value that is not a finite number (Python's int() raises on one); the page never shows NaN. */
export const UNKNOWN_ELAPSED_TEXT = "–:––";

/** Minutes are not wrapped into hours: 4500 s reads `75:00`, as on the server. */
export function formatElapsed(seconds: number): string {
  if (!Number.isFinite(seconds)) return UNKNOWN_ELAPSED_TEXT;
  const whole = Math.trunc(seconds); // Python's int() truncates toward zero
  const minutes = Math.floor(whole / SECONDS_PER_MINUTE);
  const secs = whole - minutes * SECONDS_PER_MINUTE; // floored divmod, like Python's
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}
