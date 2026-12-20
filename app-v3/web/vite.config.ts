import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8100" } },
  build: {
    target: "es2022", chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: (id) => (/node_modules[\\/](three|@react-three)/.test(id) ? "three" : undefined) } },
  },
});
