/**
 * Moves focus to a field by its input id, first opening any `<details>` around it (the assumptions are collapsed by
 * default). Returns false when the field is not on the page, e.g. while the sheet is collapsed.
 */
export function focusFieldById(id: string): boolean {
  const element = document.getElementById(id);
  if (element === null) return false;
  for (let details = element.closest("details"); details !== null; details = details.parentElement?.closest("details") ?? null) {
    details.open = true;
  }
  element.focus();
  return document.activeElement === element;
}
