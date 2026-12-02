import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

const config = {
  base: "/",
  build: {
    outDir: "dist/client",
  },
  optimizeDeps: {
    include: ["react", "react-dom/client"],
  },
  server: {
    host: "0.0.0.0",
    allowedHosts: ["terminal.local"],
    warmup: {
      clientFiles: ["./src/main.jsx"],
    },
  },
  preview: { proxy: { '/api/account': { target: 'https://puyadao.top', changeOrigin: true } } },
  plugins: [react()],
};

export default defineConfig(({ mode, isPreview }) => {
  const env = loadEnv(mode, process.cwd(), ['VITE_FIREBASE_API_KEY', 'PUYADAO_SCORE_METRICS_PROXY']);
  if (!isPreview && !env.VITE_FIREBASE_API_KEY?.trim()) {
    throw new Error("Set VITE_FIREBASE_API_KEY in classroom/.env or in the build environment.");
  }
  const metrics = env.PUYADAO_SCORE_METRICS_PROXY?.trim();
  const content = process.env.PUYADAO_CONTENT_PROXY;
  return {
    ...config,
    server: {
      ...config.server,
      proxy: {
        // A full local catalogue takes priority over the local metrics overlay.
        ...(content && { '/api/account/content': { target: content, changeOrigin: true } }),
        ...(metrics && { '^/api/account/content/(?:catalog(?=[?]|$)|songs(?=[/?]|$))': { target: metrics, changeOrigin: true } }),
        '/api/account': { target: 'https://puyadao.top', changeOrigin: true },
        '/api/workbench': { target: process.env.WORKBENCH_API_PROXY || 'http://127.0.0.1:8010', changeOrigin: true },
      },
    },
  };
});
