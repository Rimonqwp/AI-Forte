import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/",
  build: {
    outDir: "dist/client",
  },
  optimizeDeps: {
    include: ["react", "react-dom/client"],
  },
  server: {
    // The workbench API runs on this machine (scripts/start_workbench.sh). Catalogue requests can be sent to
    // scripts/dev_content_service.py with PUYADAO_CONTENT_PROXY; account data always stays on puyadao.top.
    proxy: {
      ...(process.env.PUYADAO_CONTENT_PROXY && { '/api/account/content': { target: process.env.PUYADAO_CONTENT_PROXY, changeOrigin: true } }),
      '/api/account': { target: 'https://puyadao.top', changeOrigin: true },
      '/api/workbench': { target: process.env.WORKBENCH_API_PROXY || 'http://127.0.0.1:8010', changeOrigin: true },
    },
    host: "0.0.0.0",
    allowedHosts: ["terminal.local"],
    warmup: {
      clientFiles: ["./src/main.jsx"],
    },
  },
  preview: { proxy: { '/api/account': { target: 'https://puyadao.top', changeOrigin: true } } },
  plugins: [react()],
});
