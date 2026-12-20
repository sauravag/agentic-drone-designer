import { Shell } from "./Shell";
import { useBootstrap } from "./useBootstrap";

/** Loads meta, schema and references, then shows the shell; a failed load says why and offers Try again. */
export function App(): JSX.Element {
  const boot = useBootstrap();
  if (boot.state === "loading") {
    return (
      <main className="app-state">
        <p role="status" aria-busy="true">Loading ISR-Forge…</p>
      </main>
    );
  }
  if (boot.state === "error") {
    return (
      <main className="app-state">
        <p role="alert">{boot.message}</p>
        <button type="button" className="app-retry" onClick={boot.retry}>Try again</button>
      </main>
    );
  }
  return <Shell meta={boot.meta} schema={boot.schema} references={boot.references} />;
}
