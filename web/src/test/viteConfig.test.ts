import { expect, test } from "vitest";
import config from "../../vite.config";

test("the /api proxy keeps the browser's Host so Origin equals Host at the API", () => {
  expect(config.server?.proxy?.["/api"]).toMatchObject({ target: "http://127.0.0.1:8090", changeOrigin: false });
  expect(config.server).toMatchObject({ host: "127.0.0.1", port: 5173, strictPort: true });
});
