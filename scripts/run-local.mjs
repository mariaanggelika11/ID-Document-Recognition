import { accessSync, constants, existsSync } from "node:fs";
import { createServer } from "node:net";
import { dirname, join } from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const url = "http://127.0.0.1:3000";
const python = join(root, ".venv/bin/python");
const children = [];
const cancellation = new AbortController();
let stopping = false;

function openBrowser() {
  if (process.env.CLEARLINE_NO_OPEN === "1") return;
  const command = process.platform === "darwin" ? "open" : "xdg-open";
  const browser = spawn(command, [url], { stdio: "ignore" });
  browser.on("error", () => console.log(`Buka browser: ${url}`));
}

function portAvailable(port) {
  return new Promise((resolve) => {
    const server = createServer();
    server.once("error", () => resolve(false));
    server.listen({ port, host: "127.0.0.1", exclusive: true }, () =>
      server.close(() => resolve(true)),
    );
  });
}

async function healthy() {
  try {
    const get = async (endpoint) => {
      const response = await fetch(endpoint, {
        signal: AbortSignal.any([cancellation.signal, AbortSignal.timeout(1500)]),
      });
      return response.ok ? response.json() : null;
    };
    const [backend, frontend] = await Promise.all([
      get("http://127.0.0.1:8000/api/health"),
      get(`${url}/api/capabilities`),
    ]);
    return (
      backend?.status === "ok" &&
      frontend?.registry_count === 51 &&
      frontend?.engine === "paddleocr"
    );
  } catch {
    return false;
  }
}

async function warmModels() {
  if (stopping) return false;
  console.log("Menyiapkan model OCR sebelum analisis pertama…");
  // Match Uvicorn's environment precedence without exposing the service key in
  // argv or logs. Readiness loads models only; it never receives a photograph.
  const code = `
import json
import os
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from dotenv import load_dotenv

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None

load_dotenv("backend/.env")
key = os.environ.get("OCR_API_KEY", "")
if not key:
    raise SystemExit(1)
request = Request("http://127.0.0.1:8000/api/ready", headers={"X-API-Key": key})
with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=12) as response:
    ready = response.status == 200 and json.load(response).get("ready") is True
raise SystemExit(0 if ready else 1)
`;
  return new Promise((resolve) => {
    const child = spawn(python, ["-c", code], {
      cwd: root,
      stdio: "ignore",
      detached: process.platform !== "win32",
      env: process.env,
    });
    children.push(child);
    let settled = false;
    const finish = (ready) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(ready);
    };
    const timer = setTimeout(() => {
      signalGroup(child, "SIGKILL");
      finish(false);
    }, 13000);
    child.once("error", () => finish(false));
    child.once("close", (code) => {
      const index = children.indexOf(child);
      if (index !== -1) children.splice(index, 1);
      finish(code === 0);
    });
  });
}

async function prepareBrowser(existing = false) {
  const ready = await warmModels();
  if (stopping) return;
  if (!ready) console.log("Model OCR belum siap. Analisis pertama akan mencoba memuatnya kembali.");
  const status = ready ? "Clearline siap" : "Clearline berjalan";
  console.log(
    existing
      ? `${status}: ${url}`
      : `\n${status}: ${url}\nBiarkan terminal ini terbuka. Tekan Ctrl+C untuk berhenti.\n`,
  );
  openBrowser();
}

function signalGroup(child, signal) {
  if (!child.pid || child.exitCode !== null || child.signalCode !== null) return;
  try {
    process.kill(process.platform === "win32" ? child.pid : -child.pid, signal);
  } catch (error) {
    if (error.code !== "ESRCH") console.error("Satu proses tidak dapat dihentikan otomatis.");
  }
}

async function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  cancellation.abort();
  console.log("\nMenutup Clearline…");
  children.forEach((child) => signalGroup(child, "SIGTERM"));
  const closed = children.map((child) =>
    child.exitCode !== null || child.signalCode !== null
      ? Promise.resolve()
      : new Promise((resolve) => child.once("close", resolve)),
  );
  let timeout;
  await Promise.race([
    Promise.all(closed),
    new Promise((resolve) => {
      timeout = setTimeout(resolve, 5000);
    }),
  ]);
  clearTimeout(timeout);
  children.forEach((child) => signalGroup(child, "SIGKILL"));
  process.exit(code);
}

function launch(name, executable, args, cwd) {
  const child = spawn(executable, args, {
    cwd,
    stdio: "inherit",
    detached: process.platform !== "win32",
    env: process.env,
  });
  children.push(child);
  child.on("error", () => {
    console.error(`${name} gagal dijalankan. Periksa instalasi pada README.`);
    void stop(1);
  });
  child.on("exit", () => {
    if (!stopping) {
      console.error(`${name} berhenti. Lihat pesan error di terminal ini.`);
      void stop(1);
    }
  });
}

for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(signal, () => void stop());

try {
  accessSync(python, constants.X_OK);
  for (const file of [
    "backend/.env",
    "frontend/.env.local",
    "frontend/.next/standalone/server.js",
  ]) {
    if (!existsSync(join(root, file)))
      throw new Error(`File ${file} belum tersedia. Ikuti setup awal pada README.`);
  }
  const ports = await Promise.all([portAvailable(3000), portAvailable(8000)]);
  if (ports.some((available) => !available)) {
    if (await healthy()) {
      console.log(`Clearline sudah berjalan: ${url}`);
      await prepareBrowser(true);
      process.exit(0);
    }
    throw new Error(
      "Port 3000 atau 8000 sedang digunakan. Hentikan server lama dengan Ctrl+C, lalu coba kembali.",
    );
  }
  console.log("Menjalankan Clearline. Tunggu browser terbuka otomatis…");
  launch(
    "Backend OCR",
    python,
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--app-dir",
      "backend",
      "--env-file",
      "backend/.env",
      "--host",
      "127.0.0.1",
      "--port",
      "8000",
      "--no-access-log",
    ],
    root,
  );
  launch("Frontend", process.execPath, ["scripts/start.mjs"], join(root, "frontend"));
  const deadline = Date.now() + 60000;
  let applicationReady = false;
  while (!stopping && Date.now() < deadline) {
    if (await healthy()) {
      applicationReady = true;
      await prepareBrowser();
      break;
    }
    await delay(400, undefined, { signal: cancellation.signal });
  }
  if (!stopping && !applicationReady)
    throw new Error("Aplikasi belum siap setelah 60 detik. Periksa pesan error di terminal ini.");
} catch (error) {
  if (!stopping) {
    console.error(
      error.code === "ENOENT"
        ? "Environment Python belum tersedia. Ikuti setup awal pada README."
        : error.message,
    );
    await stop(1);
  }
}
