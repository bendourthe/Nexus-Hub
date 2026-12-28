// Other VS Code based editors for the owner gate: Cursor and Antigravity, installed on the machine and started ISOLATED.
// Each host gets its own cache folder (NEXUS_REAL_CLIENTS_CACHE) laid out like the portable VS Code one, so every
// helper of the gate works unchanged: <cache>/vscode/data/user-data, <cache>/vscode/data/extensions and a
// <cache>/vscode/bin/code.cmd shim that runs the host's own CLI with those two folders. The host's own profile,
// extensions and running windows are never used or touched.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { HERE, RIG, HOME, rigEnv } from "./lib.mjs";

const programs = path.join(process.env.LOCALAPPDATA || "", "Programs");
/** Installed editors the gate can drive. `app` is the folder that holds the executable and resources\app\out\cli.js. */
export const HOSTS = {
  cursor: { label: "Cursor", app: path.join(programs, "cursor"), exe: "Cursor.exe", copyFuse: true },
  // The "Antigravity" folder holds an Antigravity IDE.exe whose V8 snapshot does not match it (it exits at start); the "Antigravity IDE" folder runs.
  antigravity: { label: "Antigravity IDE", app: path.join(programs, "Antigravity IDE"), exe: "Antigravity IDE.exe" },
};
/**
 * Cursor's own main process exits at once when it is started with a debugger switch ("--remote-debugging-port is not
 * supported in this build"): the electron fuse EnableNodeCliInspectArguments is off in its Cursor.exe, and Playwright
 * cannot attach without it. The gate therefore runs a COPY of the installed application folder inside the cache, with that
 * one fuse byte set to on. The installed Cursor is only read, never changed. Antigravity needs no copy.
 */
const FUSE_SENTINEL = Buffer.from("dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX", "ascii");
const INSPECT_FUSE_INDEX = 3;
export const hostApp = (host) => (HOSTS[host].copyFuse ? path.join(RIG, "host-app") : HOSTS[host].app);
export const hostExe = (host) => path.join(hostApp(host), HOSTS[host].exe);
/** Copy the application folder and turn the inspect fuse on in the copy. Returns what it did. */
export function prepareHostCopy(host) {
  const h = HOSTS[host];
  if (!h.copyFuse) { return null; }
  const target = hostApp(host), marker = path.join(target, ".nexus-fuse-copy");
  if (!fs.existsSync(marker)) {
    fs.mkdirSync(target, { recursive: true });
    // robocopy exit codes below 8 are success; the uninstaller is not needed.
    const r = spawnSync("robocopy", [h.app, target, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:1", "/W:1", "/XF", "unins000.*"], { windowsHide: true, encoding: "utf8" });
    if ((r.status ?? 16) >= 8) { throw new Error(`could not copy ${h.label}: ${r.stdout}${r.stderr}`); }
    const file = path.join(target, h.exe), bytes = fs.readFileSync(file), at = bytes.indexOf(FUSE_SENTINEL);
    if (at < 0) { throw new Error(`no electron fuse block in ${file}`); }
    const index = at + FUSE_SENTINEL.length + 2 + INSPECT_FUSE_INDEX;
    const before = String.fromCharCode(bytes[index]);
    bytes[index] = "1".charCodeAt(0);
    fs.writeFileSync(file, bytes);
    fs.writeFileSync(marker, `inspect fuse ${before} -> 1 in the copy of ${h.app}\n`);
  }
  return fs.readFileSync(marker, "utf8").trim();
}

/** Pinned vendor extensions, downloaded unpatched from the marketplace (never copied from another rig, whose files Nexus may have patched). */
export async function downloadVendorVsix(versionsFile = path.join(HERE, "versions.json")) {
  const versions = JSON.parse(fs.readFileSync(versionsFile, "utf8"));
  const out = [];
  for (const key of ["claude", "codex"]) {
    const { id, version, target } = versions[key];
    const [publisher, name] = id.split(".");
    const file = path.join(RIG, "dl", `${id}-${version}.vsix`);
    if (!(fs.existsSync(file) && fs.statSync(file).size > 1_000_000)) {
      const url = `https://marketplace.visualstudio.com/_apis/public/gallery/publishers/${publisher}/vsextensions/${name}/${version}/vspackage?targetPlatform=${target}`;
      const response = await fetch(url, { redirect: "follow" });
      if (!response.ok) { throw new Error(`${url} answered ${response.status}`); }
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, Buffer.from(await response.arrayBuffer()));
    }
    out.push({ id, version, file });
  }
  return out;
}

/** Create the cache layout for one host and the CLI shim the gate's helpers call as bin/code.cmd. */
export function prepareHostCache(host) {
  const h = HOSTS[host];
  if (!fs.existsSync(path.join(h.app, h.exe))) { throw new Error(`${h.label} is not installed at ${path.join(h.app, h.exe)}`); }
  prepareHostCopy(host);
  const cli = path.join(hostApp(host), "resources", "app", "out", "cli.js");
  if (!fs.existsSync(cli)) { throw new Error(`${h.label} has no ${cli}`); }
  const data = path.join(RIG, "vscode", "data");
  for (const d of [path.join(data, "user-data", "User"), path.join(data, "extensions"), path.join(RIG, "vscode", "bin"), HOME, path.join(RIG, "logs"), path.join(RIG, "results"), path.join(RIG, "shots"), path.join(RIG, "workspace")]) { fs.mkdirSync(d, { recursive: true }); }
  const shim = path.join(RIG, "vscode", "bin", "code.cmd");
  fs.writeFileSync(shim, [
    "@echo off", "setlocal", "set ELECTRON_RUN_AS_NODE=1", "set VSCODE_DEV=",
    `"${hostExe(host)}" "${cli}" --user-data-dir "${path.join(data, "user-data")}" --extensions-dir "${path.join(data, "extensions")}" %*`, "exit /b %ERRORLEVEL%", "",
  ].join("\r\n"));
  // Playwright and the Python wheel the engine needs live in the cache, like the portable VS Code's.
  if (!fs.existsSync(path.join(RIG, "node_modules", "playwright"))) {
    const versions = JSON.parse(fs.readFileSync(path.join(HERE, "versions.json"), "utf8"));
    fs.writeFileSync(path.join(RIG, "package.json"), JSON.stringify({ name: "nexus-real-clients-cache", private: true }));
    const r = spawnSync(`npm install --no-audit --no-fund --silent playwright@${versions.playwright}`, { cwd: RIG, shell: true, windowsHide: true, encoding: "utf8" });
    if (r.status !== 0) { throw new Error(`npm install playwright failed: ${r.stderr}`); }
  }
  return shim;
}

/** Install the two vendor extensions through the host's own CLI, into the isolated extensions folder. */
export function installVendors(vsixes) {
  const shim = path.join(RIG, "vscode", "bin", "code.cmd");
  for (const { id, file } of vsixes) {
    const r = spawnSync(`"${shim}" --install-extension "${file}" --force`, { shell: true, windowsHide: true, encoding: "utf8", env: rigEnv(), timeout: 300000 });
    if (r.status !== 0) { throw new Error(`could not install ${id} into the isolated host: ${r.stdout}${r.stderr}`); }
  }
}

/**
 * Start the host directly with a remote-debugging port and attach Playwright over CDP. The returned object has the three
 * members of Playwright's ElectronApplication the gate uses: firstWindow(), close() and process().
 */
export async function launchHost(extraArgs = []) {
  const { createRequire } = await import("node:module");
  const { chromium } = createRequire(path.join(RIG, "package.json"))("playwright");
  const { spawn } = await import("node:child_process");
  const { WORKSPACE, HOST_EXE, pids, sleep } = await import("./lib.mjs");
  const port = Number(process.env.NEXUS_REAL_CLIENTS_CDP_PORT || (HOST_EXE.includes("Cursor") ? 9340 : 9341));
  const data = path.join(RIG, "vscode", "data");
  // A scenario may name its own extensions folder (an editor with no other agent).
  const extensions = process.env.NEXUS_REAL_CLIENTS_EXT_DIR || path.join(data, "extensions");
  // nexus: console-window-ok the host is a GUI application the rig drives; it opens no console.
  const child = spawn(HOST_EXE, [`--remote-debugging-port=${port}`, `--user-data-dir=${path.join(data, "user-data")}`, `--extensions-dir=${extensions}`, "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "--disable-telemetry", "--disable-updates", "--disable-gpu", "--new-window", ...extraArgs, WORKSPACE], { env: rigEnv(), cwd: WORKSPACE, windowsHide: false, stdio: "ignore" }); // nexus: console-window-ok the host is a GUI application the rig drives; it opens no console.
  pids.push(child.pid); fs.appendFileSync(path.join(RIG, "pids.txt"), `${child.pid} ${path.basename(HOST_EXE)}\n`);
  let browser = null; const end = Date.now() + 90000;
  while (!browser && Date.now() < end) { try { browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`); } catch { await sleep(1000); } }
  if (!browser) { throw new Error(`${path.basename(HOST_EXE)} did not open its debugging port ${port} within 90 s`); }
  return {
    process: () => child,
    async firstWindow() {
      const stop = Date.now() + 90000;
      while (Date.now() < stop) { const page = browser.contexts().flatMap((c) => c.pages()).find((p) => /workbench|vscode|file:/.test(p.url()) || p.url() !== "about:blank"); if (page) { return page; } await sleep(500); }
      throw new Error("no editor window appeared");
    },
    async close() { try { await browser.close(); } catch { /* gone */ } try { child.kill(); } catch { /* gone */ } },
  };
}
