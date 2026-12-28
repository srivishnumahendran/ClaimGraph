import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Relative asset URLs: the server injects <base href> for the configured path.
export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { assetsInlineLimit: 0 },
  server: { proxy: { "/api": { target: "http://127.0.0.1:8080/claimgraph", changeOrigin: true } } },
});
