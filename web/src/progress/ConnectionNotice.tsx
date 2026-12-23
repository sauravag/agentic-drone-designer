import type { ConnectionState } from "./jobStream";

/**
 * No live role of its own: the view's one status region speaks for connection changes.
 * A reconnect that has begun again (connecting, attempt > 1) keeps the line up rather than blanking it.
 */
export function ConnectionNotice({ state, onReconnect }: { state: ConnectionState; onReconnect: () => void }) {
  if (state.kind === "gone") return <p className="connection-notice">{state.message}</p>;
  if (state.kind === "gave_up") {
    return (
      <div className="connection-notice">
        <p>{state.message}</p>
        <button type="button" className="button" onClick={onReconnect}>
          Reconnect
        </button>
      </div>
    );
  }
  const isReconnecting = state.kind === "retrying" || (state.kind === "connecting" && state.attempt > 1);
  if (!isReconnecting) return null;
  return <p className="connection-notice">{`Lost the connection to the server. Reconnecting (attempt ${state.attempt})…`}</p>;
}
