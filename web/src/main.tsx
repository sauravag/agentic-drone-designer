import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "@fontsource-variable/space-grotesk";
import "./styles/tokens.css";
import "./styles/base.css";

import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./app/App";
import { applyInitialTheme } from "./theme/theme";

// Before the first render, so the page never flashes the wrong theme.
applyInitialTheme();

const rootElement = document.getElementById("root");
if (rootElement === null) throw new Error("index.html has no #root element");

ReactDOM.createRoot(rootElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
