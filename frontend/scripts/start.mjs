import { cpSync, existsSync } from "node:fs";
import { spawn } from "node:child_process";
import { parseArgs } from "node:util";

const { values } = parseArgs({
  options: { hostname: { type: "string" }, port: { type: "string" } },
});
// The standalone bundle lives in .next/standalone and does not copy private env
// files. Load local configuration here; Docker supplies runtime variables directly.
if (existsSync(".env.local")) process.loadEnvFile(".env.local");
if (!existsSync(".next/standalone/server.js")) {
  process.stderr.write("Production build is missing. Run npm run build first.\n");
  process.exit(1);
}
// Standalone output needs these browser assets beside its server entrypoint.
cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });
if (existsSync("public")) cpSync("public", ".next/standalone/public", { recursive: true });
const child = spawn(process.execPath, [".next/standalone/server.js"], {
  stdio: "inherit",
  env: {
    ...process.env,
    HOSTNAME: values.hostname || "127.0.0.1",
    PORT: values.port || process.env.PORT || "3000",
  },
});
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => child.kill(signal));
child.on("error", () => {
  process.stderr.write("Could not start the standalone frontend server.\n");
  process.exit(1);
});
child.on("exit", (code) => process.exit(code ?? 0));
