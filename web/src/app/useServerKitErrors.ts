import { useCallback, useState } from "react";

import type { KitForm, KitFormSchema } from "../api/types";
import { followKit, splitKitErrors, type ServerKitError } from "./serverKitErrors";

const NONE: readonly ServerKitError[] = [];

/** The kit errors of the last refused start, kept in step with the kit: an edit drops those of the part it changed. */
export function useServerKitErrors(kit: KitForm | null) {
  const [held, setHeld] = useState<{ errors: readonly ServerKitError[]; kit: KitForm | null }>({ errors: NONE, kit });
  let { errors } = held;
  // Followed during render, not in an effect, so an error never shows on a part that has just changed.
  if (held.kit !== kit) {
    errors = held.kit === null || kit === null ? NONE : followKit(errors, held.kit, kit);
    setHeld({ errors, kit });
  }

  /** `sent` is the kit the server refused; edits made since are followed on the next render. Returns how many. */
  const show = useCallback((details: readonly string[], form: KitFormSchema, sent: KitForm): number => {
    const found = splitKitErrors(details, form, sent);
    setHeld({ errors: found, kit: sent });
    return found.length;
  }, []);
  const clear = useCallback((): void => setHeld((current) => ({ ...current, errors: NONE })), []);
  return { errors, show, clear };
}
