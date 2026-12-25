/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";

// API_TARGET: mock (Prism) по умолчанию; позже — http://localhost:5003 (настоящий бэк)
// 127.0.0.1, а не localhost: Node 17+ резолвит localhost в ::1, а Prism слушает только IPv4.
const target = process.env.API_TARGET ?? "http://127.0.0.1:4010";
const isMock = target.includes("4010");

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target,
        changeOrigin: true,
        // Prism проверяет авторизацию по cookie; в mock-режиме подставляем фиктивную сессию
        headers: isMock ? { cookie: "session=mock" } : undefined,
        // WebSocket совместной правки (/api/v1/collab/…).
        ws: true,
      },
    },
  },
  // manifest — для пререндера: стили и чанки страниц обложки и Docs (scripts/prerender.mjs).
  // site.html — лёгкая точка входа обложки и Docs (без Mantine и кода приложения).
  build: {
    chunkSizeWarningLimit: 700,
    manifest: true,
    rollupOptions: {
      input: { main: resolve(__dirname, "index.html"), site: resolve(__dirname, "site.html") },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
