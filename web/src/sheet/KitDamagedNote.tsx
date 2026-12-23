export const KIT_FORM_DAMAGED =
  "The laser kit settings can't be shown: their description didn't read. New designs use the default settings.";

/** In place of the kit section when the server described it in a way this page can't read. */
export function KitDamagedNote(): JSX.Element {
  return <p className="assumptions-note sheet-kit-note">{KIT_FORM_DAMAGED}</p>;
}
