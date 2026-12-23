/**
 * Where focus goes around an explore. The pressed control keeps it while the search runs. When the alternatives are in,
 * Overview shows them and their heading takes focus, unless the user has moved on to something else meanwhile.
 */
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";

import type { ExploreControl } from "./ExploreButton";
import type { Explore } from "./useExplore";

/** The two controls that start an explore: the options panel's button and the follow-up chip. */
export type ExploreStart = "panel" | "chip";

interface ExploreFocus {
  controlFor: (start: ExploreStart) => ExploreControl;
  alternativesRef: RefObject<HTMLHeadingElement>;
}

function hasNoFocus(): boolean {
  return document.activeElement === null || document.activeElement === document.body;
}

export function useExploreFocus(explore: Explore, onShowOverview: () => void,
  fallbackRef: RefObject<HTMLElement>): ExploreFocus {
  const alternativesRef = useRef<HTMLHeadingElement>(null);
  const pressedButton = useRef<HTMLElement | null>(null);
  const [start, setStart] = useState<ExploreStart | null>(null);
  // "explored": the answer is on the page, so a chip it replaced has let go of focus. "moving": Overview is showing.
  const [step, setStep] = useState<"explored" | "moving" | null>(null);
  const hasAlternatives = explore.options !== null && explore.options.alternatives !== null;

  useEffect(() => {
    if (step === null) return;
    if (step === "moving") {
      alternativesRef.current?.focus();
      setStep(null);
      return;
    }
    const isFree = hasNoFocus() || document.activeElement === pressedButton.current;
    if (isFree) onShowOverview(); // where the alternatives are, or the reason that none can be shown
    // Without a heading to go to, only a focus that was lost is caught.
    if (!hasAlternatives && hasNoFocus()) fallbackRef.current?.focus();
    setStep(isFree && hasAlternatives ? "moving" : null);
  }, [step, hasAlternatives, onShowOverview, fallbackRef]);

  const { exploring, error, explore: send } = explore;
  const press = useCallback((from: ExploreStart, button: HTMLElement): void => {
    if (exploring) return;
    pressedButton.current = button;
    setStart(from);
    send(() => { setStep("explored"); });
  }, [exploring, send]);

  return {
    controlFor: (from) => ({ exploring, error: start === from ? error : null,
      onPress: (button) => { press(from, button); } }),
    alternativesRef,
  };
}
