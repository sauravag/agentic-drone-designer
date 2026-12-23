import { useEffect, useRef, useState } from "react";

/**
 * What one status region says when several things can speak: the text that changed last. A text that empties (its next
 * request started) empties the region, and the older texts are not said again.
 */
export function useLatestText(texts: readonly string[]): string {
  const [said, setSaid] = useState("");
  const before = useRef<readonly string[]>([]);
  useEffect(() => {
    const changed = texts.filter((text, i) => text !== (before.current[i] ?? ""));
    before.current = texts;
    if (changed.length > 0) setSaid(changed.find((text) => text !== "") ?? "");
  });
  return said;
}
