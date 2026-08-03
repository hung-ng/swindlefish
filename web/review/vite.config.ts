import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The app is fully static: no proxy, no backend.
  build: { target: "es2022" },
});
