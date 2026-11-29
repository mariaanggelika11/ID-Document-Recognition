import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  publicDir: "../frontend/public",
  resolve: {
    alias: { "@": fileURLToPath(new URL("../frontend", import.meta.url)) },
    dedupe: ["react", "react-dom"],
  },
  build: { target: "es2022", sourcemap: false },
});
