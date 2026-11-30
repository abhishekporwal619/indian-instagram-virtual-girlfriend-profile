import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      // Forward /api verbatim: the backend owns the /api prefix (one origin in
      // development and in production).
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      // Assets (payload thumbnails, disclosure labels, audio) are served by the
      // backend at /assets. Without this proxy the dev server answers them with
      // index.html, every <img> fires onError, and the approval queue renders
      // "file missing" for rows whose file is actually on disk.
      "/assets": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
