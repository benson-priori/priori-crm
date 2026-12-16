import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The app and the API share one origin everywhere (ADR-0023), so the browser
// only ever talks to this server and it passes /api on.
const proxy = {
  "/api": { target: process.env.API_PROXY_TARGET ?? "http://localhost:8000" },
};

/** The headers of every page in vercel.json, so `preview` runs under the real policy. */
function productionHeaders(): Record<string, string> {
  const config = JSON.parse(
    readFileSync(new URL("./vercel.json", import.meta.url), "utf8")
  ) as {
    headers: { source: string; headers: { key: string; value: string }[] }[];
  };
  const all = config.headers.find((rule) => rule.source === "/(.*)");
  return Object.fromEntries(
    (all?.headers ?? []).map(({ key, value }) => [key, value])
  );
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    // An inlined font or image would be a data: URL, which the policy blocks.
    assetsInlineLimit: 0,
  },
  server: { port: 5174, strictPort: true, proxy },
  preview: {
    port: 4174,
    strictPort: true,
    proxy,
    headers: productionHeaders(),
  },
});
