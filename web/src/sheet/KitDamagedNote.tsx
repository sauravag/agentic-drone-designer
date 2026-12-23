const DAMAGED = "The laser kit settings can't be shown: their description didn't read.";
export const KIT_FORM_DAMAGED = `${DAMAGED} New designs use the default settings.`;
export const KIT_FORM_DAMAGED_RERUN = `${DAMAGED} This re-run keeps the settings of the run it starts from.`;

/** In place of the kit section, when it cannot be shown. */
export function KitNote({ text }: { text: string }): JSX.Element {
  return <p className="assumptions-note sheet-kit-note">{text}</p>;
}

/** In place of the kit section when the server described it in a way this page can't read. */
export function KitDamagedNote({ isRerun = false }: { isRerun?: boolean }): JSX.Element {
  return <KitNote text={isRerun ? KIT_FORM_DAMAGED_RERUN : KIT_FORM_DAMAGED} />;
}
