import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/** Where the FastAPI app listens in development (`python -m src.api.server`). */
export const API_TARGET_DEFAULT = "http://127.0.0.1:8090";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      // changeOrigin stays false: the API's same-origin guard compares Origin with Host,
      // so the proxied request must keep the browser's own Host (127.0.0.1:5173).
      "/api": { target: process.env.ISR_FORGE_API ?? API_TARGET_DEFAULT, changeOrigin: false },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    // Vitest blanks every CSS module by default, `?raw` included. Keep raw imports intact so
    // the token test and the source guards read the real CSS text.
    css: { include: [/[?&]raw\b/] },
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/test/**", "src/main.tsx"],
      thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
    },
  },
});
