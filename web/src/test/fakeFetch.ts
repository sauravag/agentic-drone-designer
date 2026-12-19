import { vi } from "vitest";

/** One canned answer: `json` is sent as a JSON body, `text` as a raw body (an HTML error page, say). */
export interface FakeRoute {
  status: number;
  json?: unknown;
  text?: string;
}

export interface FakeCall {
  method: string;
  path: string;
  /** The request body parsed as JSON (undefined for GET or a non-JSON body). */
  body: unknown;
  init: RequestInit;
}

export type FakeRoutes = Record<string, FakeRoute | ((body: unknown) => FakeRoute)>;

/**
 * Stubs the global `fetch` with routes keyed "METHOD /path" (e.g. "GET /api/meta"). An unrouted request rejects with
 * TypeError("unrouted"), which is how a real fetch reports a network failure. Undo with `vi.unstubAllGlobals()`.
 */
export function fakeFetch(routes: FakeRoutes): { calls: FakeCall[] } {
  const calls: FakeCall[] = [];
  const stub = vi.fn((input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const method = (init.method ?? "GET").toUpperCase();
    const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const body = parseBody(init.body);
    calls.push({ method, path, body, init });
    const route = routes[`${method} ${path}`];
    if (route === undefined) {
      return Promise.reject(new TypeError("unrouted"));
    }
    return Promise.resolve(toResponse(typeof route === "function" ? route(body) : route));
  });
  vi.stubGlobal("fetch", stub);
  return { calls };
}

function parseBody(body: RequestInit["body"]): unknown {
  if (typeof body !== "string") {
    return undefined;
  }
  try {
    return JSON.parse(body) as unknown;
  } catch {
    return undefined;
  }
}

function toResponse(route: FakeRoute): Response {
  if (route.json !== undefined) {
    return new Response(JSON.stringify(route.json), {
      status: route.status,
      headers: { "Content-Type": "application/json" },
    });
  }
  return new Response(route.text ?? null, { status: route.status, headers: { "Content-Type": "text/html" } });
}
