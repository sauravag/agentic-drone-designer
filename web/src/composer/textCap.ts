/**
 * The cap cue both text boxes share (the mission composer and the design chat): the count that describes the box,
 * and the sentence their one status region says once when the text reaches the cap.
 */
import { charCount } from "../format/text";

/** "12 / 2000": what the box is described by. */
export function capCountText(text: string, maxChars: number): string {
  return `${charCount(text)} / ${maxChars}`;
}

/** True once the text has as many characters as the box takes. */
export function isAtCap(text: string, maxChars: number): boolean {
  return charCount(text) >= maxChars;
}

/** Said once when the box reaches the cap, e.g. "Questions stop at 2000 characters." */
export function capReachedText(what: string, maxChars: number): string {
  return `${what} stop at ${maxChars} characters.`;
}
