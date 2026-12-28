// Shared helpers for the real-VS-Code rig. Everything the rig downloads, starts or writes lives in one cache folder
// outside the repository (NEXUS_REAL_CLIENTS_CACHE, default below); only the sources in this folder are checked in.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn, spawnSync, execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { createHash } from "node:crypto";

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const defaultCache = () => path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), ".cache"), "nexus-hub-real-clients");
export const RIG = path.resolve(process.env.NEXUS_REAL_CLIENTS_CACHE || defaultCache());
// Playwright is installed into the cache by setup.mjs, never into the repository.
const require = createRequire(path.join(RIG, "package.json"));
export const HOME = path.join(RIG, "home");
// The Python settings engine resolves the hub as <home>\.nexus-hub and ignores NEXUS_HUB_HOME, so the rig uses that
// exact name inside its own home (never the owner's ~/.nexus-hub).
export const HUB = path.join(HOME, ".nexus-hub");
export const CLAUDE_DIR = path.join(HOME, ".claude");
export const CODEX_DIR = path.join(HOME, ".codex");
export const LOGS = path.join(RIG, "logs");
export const WORKSPACE = path.join(RIG, "workspace");
// NEXUS_REAL_CLIENTS_HOST_EXE names another VS Code based editor (Cursor, Antigravity) installed on the machine: it is then
// started with its own user-data and extensions folders inside the cache, laid out like the portable VS Code's (host-lib.mjs).
export const HOST_EXE = process.env.NEXUS_REAL_CLIENTS_HOST_EXE || "";
export const CODE_EXE = HOST_EXE || path.join(RIG, "vscode", "Code.exe");
export const PORT = Number(process.env.FAKE_PORT || 8799);
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
/** Record one pass or fail with the observation behind it; the runner exits non-zero when any check failed. */
// CPU and memory load, so a timing failure can be read against what the machine was doing (CPU is the share since the last call).
const cpuTotals = () => { let idle = 0, total = 0; for (const c of os.cpus()) { for (const v of Object.values(c.times)) { total += v; } idle += c.times.idle; } return { idle, total }; };
let cpuMark = cpuTotals();
export function loadNow() {
  const now = cpuTotals(), span = now.total - cpuMark.total;
  const cpuPercentSinceLast = span > 0 ? Math.round(100 * (1 - (now.idle - cpuMark.idle) / span)) : null;
  cpuMark = now;
  return { cpuPercentSinceLast, freeMemoryMB: Math.round(os.freemem() / 1048576), totalMemoryMB: Math.round(os.totalmem() / 1048576) };
}
export function check(out, id, ok, detail) {
  (out.checks ??= []).push({ id, ok: !!ok, detail, ...(ok ? {} : { load: loadNow() }) });
  console.log(`[check] ${ok ? "PASS" : "FAIL"} ${id}${detail === undefined ? "" : " " + String(typeof detail === "string" ? detail : JSON.stringify(detail)).slice(0, 300)}`);
}
/**
 * A known vendor limit: recorded in its own list, shown in the summary, and never counted as a pass or a fail.
 * `observed` says whether this run saw the limit.
 */
export function limit(out, id, observed, detail) {
  (out.limits ??= []).push({ id, observed: !!observed, detail });
  console.log(`[limit] ${observed ? "SEEN" : "not seen"} ${id} ${detail}`.slice(0, 400));
}
/** A screenshot of the window, cropped so that neither edge is larger than 1500 px (larger images are rejected by the image pipeline). */
export async function screenshot(page, name) {
  const file = path.join(RIG, "shots", name + ".png");
  const size = await page.evaluate(() => ({ w: window.innerWidth, h: window.innerHeight }));
  await page.screenshot({ path: file, clip: { x: 0, y: 0, width: Math.min(size.w, 1500), height: Math.min(size.h, 1500) } });
  return file;
}
export const pids = [];

export function rigEnv() {
  // Allow-list, not a copy: the calling agent session's variables (CLAUDECODE, VSCODE_IPC_HOOK, the pilot API keys)
  // must never reach the rig. CLAUDECODE alone makes the Nexus engine refuse every Fast and approval change.
  const keep = /^(PATH|PATHEXT|SystemRoot|SystemDrive|windir|COMSPEC|OS|PROCESSOR_.*|NUMBER_OF_PROCESSORS|ProgramFiles.*|CommonProgramFiles.*|ProgramData|ALLUSERSPROFILE|PUBLIC|USERNAME|USERDOMAIN|COMPUTERNAME|DriverData|LANG|TERM)$/i;
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => keep.test(k)));
  // Hard isolation: nothing below may resolve to the owner's profile.
  Object.assign(env, {
    USERPROFILE: HOME, HOME, HOMEDRIVE: "C:", HOMEPATH: HOME.slice(2),
    APPDATA: path.join(HOME, "AppData", "Roaming"), LOCALAPPDATA: path.join(HOME, "AppData", "Local"),
    TEMP: path.join(HOME, "AppData", "Local", "Temp"), TMP: path.join(HOME, "AppData", "Local", "Temp"),
    CLAUDE_CONFIG_DIR: CLAUDE_DIR, CODEX_HOME: CODEX_DIR,
    ANTHROPIC_BASE_URL: `http://127.0.0.1:${PORT}`, ANTHROPIC_API_KEY: "dummy", ANTHROPIC_AUTH_TOKEN: "",
    FAKE_OPENAI_KEY: "dummy", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: "1", DISABLE_AUTOUPDATER: "1",
    CLAUDE_CODE_ENTRYPOINT: "claude-vscode",
    // The rig has no Anthropic account: these two documented variables make Claude Code treat Fast mode as available (docs: "Use fast mode behind proxies and LLM gateways").
    CLAUDE_CODE_SKIP_FAST_MODE_ORG_CHECK: "1", CLAUDE_CODE_SKIP_FAST_MODE_NETWORK_ERRORS: "1",
  });
  for (const k of ["ANTHROPIC_MODEL", "OPENAI_API_KEY", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_OAUTH_TOKEN", "ELECTRON_RUN_AS_NODE"]) { delete env[k]; }
  return env;
}

/** The checkout the rig's hub files and VSIX come from: the one this folder is in (override with RIG_REPO). */
export const REPO = process.env.RIG_REPO || path.resolve(HERE, "..", "..", "..", "..");
/** Copy only what the extension needs into the rig's own hub: the engine scripts and a VERSION file. */
export function installHub(repo = REPO) {
  fs.rmSync(path.join(HOME, "hub"), { recursive: true, force: true });
  fs.mkdirSync(HUB, { recursive: true });
  fs.rmSync(path.join(HUB, "scripts"), { recursive: true, force: true });
  fs.cpSync(path.join(repo, "scripts"), path.join(HUB, "scripts"), { recursive: true, filter: (src) => !/__pycache__|\.pyc$/.test(src) });
  let version = process.env.RIG_HUB_VERSION || "0.0.0";
  try { version = JSON.parse(fs.readFileSync(path.join(repo, ".claude-plugin", "plugin.json"), "utf8")).version || version; } catch { /* keep the default */ }
  fs.writeFileSync(path.join(HUB, "VERSION"), version);
}

export const TAP_DIR = path.join(RIG, "tap");
export const TAP_SOURCE = path.join(HERE, "tap", "tap.cs");
export const TAP_EXE = path.join(TAP_DIR, "tap.exe");
const CSC = path.join(process.env.SystemRoot || "C:\\Windows", "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe");
/**
 * Build the stdio tap and make it the user's own Codex executable BEFORE the Nexus extension first activates, so the
 * relay treats it as the custom target and every JSON-RPC line the real app-server sees and returns is logged.
 * One-time: a marker file records it; deleting tap/installed.marker redoes it.
 */
export function ensureTap() {
  fs.mkdirSync(TAP_DIR, { recursive: true });
  const marker = path.join(TAP_DIR, "installed.marker");
  const sourceHash = createHash("sha256").update(fs.readFileSync(TAP_SOURCE)).digest("hex").slice(0, 16);
  /** The tap runs the Codex binary of whichever vendor build is installed now (the version gate swaps builds). */
  const writeConfig = () => {
    const vendors = path.join(RIG, "vscode", "data", "extensions");
    const dir = fs.readdirSync(vendors).find((d) => d.startsWith("openai.chatgpt-"));
    fs.writeFileSync(path.join(TAP_DIR, "tap.cfg"), `${path.join(vendors, dir, "bin", "windows-x86_64", "codex.exe")}\n${path.join(LOGS, "tap")}\n`);
  };
  if (fs.existsSync(marker)) {
    writeConfig();
    // The tap source changed since it was compiled: compile it again in place; the editor settings already name it.
    if (!fs.readFileSync(marker, "utf8").includes(sourceHash)) {
      killRigProcesses();
      execFileSync(CSC, ["/nologo", "/target:exe", "/optimize+", `/out:${TAP_EXE}`, TAP_SOURCE], { windowsHide: true });
      fs.writeFileSync(marker, `${new Date().toISOString()} ${sourceHash}`);
    }
    return;
  }
  const vendors = path.join(RIG, "vscode", "data", "extensions");
  const dir = fs.readdirSync(vendors).find((d) => d.startsWith("openai.chatgpt-"));
  const codex = path.join(vendors, dir, "bin", "windows-x86_64", "codex.exe");
  execFileSync(CSC, ["/nologo", "/target:exe", "/optimize+", `/out:${TAP_EXE}`, TAP_SOURCE], { windowsHide: true });
  fs.writeFileSync(path.join(TAP_DIR, "tap.cfg"), `${codex}\n${path.join(LOGS, "tap")}\n`);
  const userDir = path.join(RIG, "vscode", "data", "user-data", "User");
  fs.mkdirSync(userDir, { recursive: true });
  const file = path.join(userDir, "settings.json");
  let s = {}; try { s = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* none */ }
  delete s["claudeCode.claudeProcessWrapper"]; s["chatgpt.cliExecutable"] = TAP_EXE;
  fs.writeFileSync(file, JSON.stringify(s, null, 2));
  // The extension recorded "no custom executable" in its global state at first activation: forget it.
  forgetEditorState(userDir);
  fs.rmSync(path.join(userDir, "globalStorage", "nexus-hub.nexus-hub-settings"), { recursive: true, force: true });
  fs.rmSync(path.join(HUB, "live-effort"), { recursive: true, force: true });
  fs.writeFileSync(marker, `${new Date().toISOString()} ${sourceHash}`);
}

/**
 * Forget what the Nexus extension remembered in the editor's global state (for example the value a launch setting had before
 * Nexus changed it). The portable VS Code keeps nothing else there, so its whole state file goes. An installed editor (Cursor,
 * Antigravity) keeps its sign-in and its first-run answers in the same file: only the rows that belong to Nexus are deleted.
 */
export function forgetEditorState(userDir) {
  const dir = path.join(userDir, "globalStorage");
  if (!process.env.NEXUS_REAL_CLIENTS_HOST_EXE) { for (const f of ["state.vscdb", "state.vscdb.backup", "state.vscdb-journal"]) { fs.rmSync(path.join(dir, f), { force: true }); } return; }
  const file = path.join(dir, "state.vscdb");
  if (!fs.existsSync(file)) { return; }
  const { DatabaseSync } = require("node:sqlite");
  const db = new DatabaseSync(file);
  try { db.exec("DELETE FROM ItemTable WHERE key LIKE '%nexus-hub.nexus-hub-settings%'"); } finally { db.close(); }
}

/** The Python 3 the settings engine runs with. The rig's home is empty, so the engine cannot find one in the usual install folders: it is named in the rig's VS Code settings instead. */
export function findPython() {
  if (process.env.NEXUS_REAL_CLIENTS_PYTHON) { return process.env.NEXUS_REAL_CLIENTS_PYTHON; }
  const found = spawnSync("python", ["-c", "import sys; print(sys.executable)"], { windowsHide: true, encoding: "utf8" });
  const exe = (found.stdout || "").trim().split(/\r?\n/).pop();
  if (found.status !== 0 || !exe || !fs.existsSync(exe)) { throw new Error("No Python 3 found on PATH. Install one or set NEXUS_REAL_CLIENTS_PYTHON to its python.exe."); }
  return exe;
}

/** Idempotent seed of the rig's own config: VS Code settings, Claude onboarding state, Codex provider. */
export function seed() {
  if (!fs.existsSync(path.join(HUB, "scripts", "nexus_hub_cli.py"))) { installHub(); }
  ensureTap();
  for (const d of [HOME, HUB, CLAUDE_DIR, CODEX_DIR, LOGS, WORKSPACE, path.join(RIG, "vscode", "data", "user-data", "User")]) { fs.mkdirSync(d, { recursive: true }); }
  const settingsFile = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
  let existing = {}; try { existing = JSON.parse(fs.readFileSync(settingsFile, "utf8")); } catch { /* first run */ }
  for (const key of ["claudeCode.claudeProcessWrapper", "chatgpt.cliExecutable"]) { if (typeof existing[key] === "string" && !existing[key].startsWith(HUB) && existing[key] !== TAP_EXE) { delete existing[key]; } }
  fs.writeFileSync(settingsFile, JSON.stringify({ ...existing,
    "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": false, "extensions.autoCheckUpdates": false,
    "workbench.startupEditor": "none", "security.workspace.trust.enabled": false, "workbench.tips.enabled": false,
    "window.restoreWindows": "none", "claudeCode.disableLoginPrompt": true, "chatgpt.openOnStartup": false,
    "nexusHubSettings.pythonPath": findPython(),
    "window.commandCenter": false, "window.dialogStyle": "custom", "workbench.secondarySideBar.defaultVisibility": "hidden",
  }, null, 2));
  fs.writeFileSync(path.join(CLAUDE_DIR, ".claude.json"), JSON.stringify({ hasCompletedOnboarding: true, customApiKeyResponses: { approved: ["dummy"], rejected: [] }, theme: "dark", projects: { [WORKSPACE]: { hasTrustDialogAccepted: true } } }));
  const ws = WORKSPACE.replace(/\\/g, "/");
  fs.writeFileSync(path.join(CODEX_DIR, "config.toml"), [
    'model = "fake-model"', 'model_provider = "fake"', 'approval_policy = "on-request"', 'sandbox_mode = "workspace-write"', 'model_reasoning_effort = "high"',
    "", "[model_providers.fake]", 'name = "fake"', `base_url = "http://127.0.0.1:${PORT}/v1"`, 'env_key = "FAKE_OPENAI_KEY"', 'wire_api = "responses"', "",
    `[projects.'${ws}']`, 'trust_level = "trusted"', `[projects.'${WORKSPACE}']`, 'trust_level = "trusted"', "",
    "[windows]", 'sandbox = "unelevated"', "",
  ].join("\n"));
}

export function startFake() {
  const child = spawn(process.execPath, [path.join(HERE, "fake-model-server.mjs")], { windowsHide: true, stdio: ["ignore", fs.openSync(path.join(LOGS, "fake-server.out"), "a"), fs.openSync(path.join(LOGS, "fake-server.out"), "a")], env: { ...process.env, FAKE_PORT: String(PORT), FAKE_LOG_DIR: LOGS } });
  pids.push(child.pid); fs.appendFileSync(path.join(RIG, "pids.txt"), `${child.pid} fake-server\n`);
  return child;
}

export async function launchCode(extraArgs = []) {
  // An editor whose own main process refuses Playwright's --inspect launch can be started directly and attached over CDP (host-lib.mjs).
  if (HOST_EXE && process.env.NEXUS_REAL_CLIENTS_HOST_CDP) { return (await import("./host-lib.mjs")).launchHost(extraArgs); }
  const { _electron } = require("playwright");
  // nexus: console-window-ok Code.exe is a GUI application the rig drives; it opens no console.
  const app = await _electron.launch({
    executablePath: CODE_EXE, env: rigEnv(), cwd: WORKSPACE,
    args: [...(HOST_EXE ? [`--user-data-dir=${path.join(RIG, "vscode", "data", "user-data")}`, `--extensions-dir=${path.join(RIG, "vscode", "data", "extensions")}`] : []), "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "--disable-telemetry", "--disable-updates", "--disable-gpu", "--new-window", ...extraArgs, WORKSPACE],
  });
  const pid = app.process().pid; pids.push(pid); fs.appendFileSync(path.join(RIG, "pids.txt"), `${pid} Code.exe\n`);
  return app;
}

export function readRequests(file = path.join(LOGS, "requests.jsonl")) {
  if (!fs.existsSync(file)) { return []; }
  return fs.readFileSync(file, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

export function killPids() {
  for (const pid of pids) { try { execFileSync("taskkill", ["/PID", String(pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" }); } catch { /* gone */ } }
  killRigProcesses();
}
/** Kill every process whose executable or command line lives in this rig folder (never the owner's Code.exe). */
export function killRigProcesses() {
  const script = `Get-CimInstance Win32_Process | Where-Object { ($_.ExecutablePath -like '${RIG}\\*' -or $_.CommandLine -like '*${RIG}\\*') -and $_.ProcessId -ne ${process.pid} } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }`;
  try { execFileSync("powershell", ["-NoProfile", "-NonInteractive", "-Command", script], { windowsHide: true, stdio: "ignore", timeout: 60000 }); } catch { /* none left */ }
}
