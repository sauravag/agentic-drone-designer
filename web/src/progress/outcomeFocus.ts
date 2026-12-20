import { useEffect, useRef, useState } from "react";

/**
 * The outcome is said once, either way. Focus is decided once, on mount, and never pulled out of the rail or the
 * sheet later.
 * - The panel takes focus: the heading itself is read, so the status region stays empty.
 * - It does not: the panel's own status region speaks it. The Designing view (and its region) unmounts on the same
 *   commit, so the region exists empty first and the change is what a screen reader speaks.
 */
export function useOutcomeFocusOrAnnouncement(shouldTakeFocus: boolean, heading: string) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const shouldTakeFocusRef = useRef(shouldTakeFocus);
  const isFocusDecided = useRef(false);
  const [spoken, setSpoken] = useState("");
  useEffect(() => {
    if (!isFocusDecided.current && shouldTakeFocusRef.current) headingRef.current?.focus();
    isFocusDecided.current = true;
    const isHeadingFocused = headingRef.current !== null && document.activeElement === headingRef.current;
    setSpoken(isHeadingFocused ? "" : `${heading}.`);
  }, [heading]);
  return { headingRef, spoken };
}
