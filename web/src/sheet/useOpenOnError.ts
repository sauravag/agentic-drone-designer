import { useEffect, useRef, type RefObject } from "react";

/**
 * For a collapsible section: opens it when it goes from no errors to some (or mounts with some), so an error that blocks
 * Design is never hidden. The `<details>` stays uncontrolled, so the person can still close it, and a further error while
 * some remain does not reopen it; Design's onBlocked does that.
 */
export function useOpenOnError(hasErrors: boolean): RefObject<HTMLDetailsElement> {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (hasErrors && detailsRef.current !== null) detailsRef.current.open = true;
  }, [hasErrors]);
  return detailsRef;
}
