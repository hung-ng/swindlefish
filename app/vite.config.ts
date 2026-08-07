import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/**
 * Cross-origin isolation, which is what `SharedArrayBuffer` — and so the
 * multi-threaded Stockfish build — is gated on.
 *
 * Set here for `vite dev` and `vite preview` only; a static host has to send the
 * same two headers itself for the threaded build to be reachable in production.
 * Nothing breaks without them: `threadsAvailable()` checks at runtime and falls
 * back to the single-threaded build.
 *
 * The cost is real and worth knowing before enabling it on a host: an isolated
 * page cannot embed cross-origin resources that do not opt in via CORP/CORS.
 * This app fetches the Lichess and chess.com APIs, which send permissive CORS,
 * so it is unaffected — but adding, say, a third-party image or analytics script
 * later would need that resource to opt in too.
 */
const crossOriginIsolation = {
  name: "cross-origin-isolation",
  configureServer(server: { middlewares: { use: (fn: unknown) => void } }) {
    server.middlewares.use((_req: unknown, res: { setHeader: (k: string, v: string) => void }, next: () => void) => {
      res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
      res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
      next();
    });
  },
  configurePreviewServer(server: { middlewares: { use: (fn: unknown) => void } }) {
    server.middlewares.use((_req: unknown, res: { setHeader: (k: string, v: string) => void }, next: () => void) => {
      res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
      res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
      next();
    });
  },
};

export default defineConfig({
  plugins: [react(), crossOriginIsolation],
  // The app is fully static: no proxy, no backend.
  build: { target: "es2022" },
});
