import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/**
 * A DOM environment only where it is asked for.
 *
 * Two projects rather than one config: this keeps the existing pure-logic tests
 * in the fast Node environment and gives jsdom only to component tests, so adding
 * rendered coverage does not slow the suite that already exists.
 *
 * Plan 020 specified `environmentMatchGlobs`, which Vitest removed in v3 — this
 * repo is on v4. `projects` is its replacement and expresses the same split.
 */
export default defineConfig({
  plugins: [react()],
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: "node",
          environment: "node",
          include: ["src/**/*.test.ts", "candidate/*.test.ts"],
        },
      },
      {
        extends: true,
        test: {
          name: "dom",
          environment: "jsdom",
          include: ["src/**/*.test.tsx"],
          // Testing Library's automatic per-test cleanup is keyed on `globals`;
          // without it each `render` leaks into the next test's DOM.
          globals: true,
          setupFiles: ["./src/testSetup.ts"],
        },
      },
    ],
  },
});
