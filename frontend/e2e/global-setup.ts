import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

/** Where the built SPA goes; the tests serve it from here. Gitignored. */
export const DIST = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../.e2e-dist");

// `vite build` directly, not `npm run build`: that runs tsc and the prebuild guide script,
// neither of which the tests need.
export default function globalSetup() {
  const frontend = path.resolve(DIST, "..");
  execFileSync(path.join(frontend, "node_modules/.bin/vite"), ["build", "--outDir", DIST, "--emptyOutDir", "--logLevel", "warn"], {
    cwd: frontend, stdio: "inherit",
  });
}
