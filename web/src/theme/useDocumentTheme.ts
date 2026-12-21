/**
 * The theme the page is showing, read from `data-theme` on <html> and followed as it changes. For code that must
 * repaint something CSS cannot reach (the 3D view's canvas). Absent or unknown reads as dark: tokens.css's default.
 */
import { useEffect, useState } from "react";
import type { Theme } from "./theme";

function documentTheme(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

export function useDocumentTheme(): Theme {
  const [theme, setTheme] = useState<Theme>(documentTheme);

  useEffect(() => {
    const observer = new MutationObserver(() => setTheme(documentTheme()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    setTheme(documentTheme()); // it may have changed between render and this effect
    return () => observer.disconnect();
  }, []);

  return theme;
}
