/** One button that cycles the theme: System → Light → Dark → System. Its text names the current choice. */
import { useTheme, type ThemeChoice } from "./theme";
import "./ThemeToggle.css";

const NEXT: Record<ThemeChoice, ThemeChoice> = { system: "light", light: "dark", dark: "system" };
const WORDS: Record<ThemeChoice, string> = { system: "System", light: "Light", dark: "Dark" };

export function ThemeToggle(): JSX.Element {
  const { choice, setChoice } = useTheme();
  return (
    <button
      type="button"
      className="theme-toggle"
      title={`Switch to ${WORDS[NEXT[choice]]}`}
      onClick={() => setChoice(NEXT[choice])}
    >
      {`Theme: ${WORDS[choice]}`}
    </button>
  );
}
