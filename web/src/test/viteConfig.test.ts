import { afterEach, expect, test, vi } from "vitest";

// vite.config reads ISR_FORGE_API when it is evaluated, so each test stubs the variable,
// then imports a fresh copy of the module. The shell's own value never leaks in.
const loadConfig = async (apiTarget: string | undefined) => {
  vi.stubEnv("ISR_FORGE_API", apiTarget);
  vi.resetModules();
  return (await import("../../vite.config")).default;
};

afterEach(() => {
  vi.unstubAllEnvs();
});

test("the /api proxy keeps the browser's Host so Origin equals Host at the API", async () => {
  const config = await loadConfig(undefined);
  expect(config.server?.proxy?.["/api"]).toMatchObject({ target: "http://127.0.0.1:8090", changeOrigin: false });
  expect(config.server).toMatchObject({ host: "127.0.0.1", port: 5173, strictPort: true });
});

test("ISR_FORGE_API moves the proxy target and still keeps the browser's Host", async () => {
  const config = await loadConfig("http://127.0.0.1:9999");
  expect(config.server?.proxy?.["/api"]).toMatchObject({ target: "http://127.0.0.1:9999", changeOrigin: false });
});
