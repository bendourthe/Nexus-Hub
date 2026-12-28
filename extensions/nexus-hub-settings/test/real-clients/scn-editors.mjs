// An editor whose only agent is its own, as on the owner's machine: Cursor or Antigravity IDE with NO Claude Code and NO
// Codex extension. The panel shows the approval control alone, a click changes what the VENDOR shows (Cursor: the Run Mode
// section of its settings; Antigravity: the preset button of an open and of a new chat) and the vendor's file, a pick made
// in VS Code changes both editors' files, and Undo puts the files back, never looser than Manual. No message is sent.
//   NEXUS_REAL_CLIENTS_CACHE=<rig-cursor|rig-antigravity> node test/real-clients/scn-editors.mjs cursor|antigravity
// Run through `node test/real-clients/run.mjs owner-editors`. VS Code is the portable one of the sibling `vscode-rig` cache,
// started with the SAME rig home as the editor, so one click can reach both. At most these two windows are open.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";

const host = process.argv[2];
// lib.mjs reads the editor to drive when it is first imported, so it is named before that import.
process.env.NEXUS_REAL_CLIENTS_HOST_EXE = host === "cursor" ? path.join(path.resolve(process.env.NEXUS_REAL_CLIENTS_CACHE || "."), "host-app", "Cursor.exe") : path.join(process.env.LOCALAPPDATA, "Programs", "Antigravity IDE", "Antigravity IDE.exe");
const { RIG, HOME, HUB, REPO, rigEnv, installHub, forgetEditorState, sleep, check, screenshot, findPython, pids, killPids, killRigProcesses, loadNow } = await import("./lib.mjs");
const { HOSTS, hostExe, hostApp, prepareHostCache } = await import("./host-lib.mjs");
if (!HOSTS[host]) { throw new Error(`unknown host ${host}`); }
const VSCODE_RIG = path.join(path.dirname(RIG), "vscode-rig");
const inside = (file, root) => path.resolve(file).toLowerCase().startsWith(path.resolve(root).toLowerCase() + path.sep);
// Every write below goes to the rig's own home: refuse anything else before the first one.
if (path.basename(RIG) !== `rig-${host}` || !inside(HOME, RIG) || !inside(HUB, HOME)) { throw new Error(`not a rig home for ${host}: ${HOME}`); }
if (hostExe(host).toLowerCase() !== process.env.NEXUS_REAL_CLIENTS_HOST_EXE.toLowerCase()) { throw new Error(`unexpected editor for ${host}: ${hostExe(host)}`); }
const EXT = path.join(RIG, "ext-own");
process.env.NEXUS_REAL_CLIENTS_EXT_DIR = EXT;
// Both editors are started directly and driven over their debugging port: Cursor refuses the launcher of the automation library.
process.env.NEXUS_REAL_CLIENTS_HOST_CDP = "1";

const out = { startedAt: new Date().toISOString(), scenario: `owner-editors-${host}`, loadAtStart: loadNow(), home: HOME };
const log = (k, v) => { out[k] = v; console.log("[editors]", k, JSON.stringify(v).slice(0, 700)); };
const ck = (name, ok, detail) => check(out, `editors.${host}.${name}`, ok, detail);

// ---- the owner's own files: only their time stamps are read, to show the run did not write them ----------------------
const realHome = process.env.USERPROFILE;
const ownerFiles = [path.join(realHome, ".cursor", "permissions.json"), path.join(realHome, ".gemini", "config", "config.json")];
const stamps = () => ownerFiles.map((f) => { try { const s = fs.statSync(f); return `${s.mtimeMs}:${s.size}`; } catch { return "absent"; } });
const ownerBefore = stamps();

// ---- rig files, restored byte for byte at the end --------------------------------------------------------------------
const CURSOR_FILE = path.join(HOME, ".cursor", "permissions.json");
const AG_FILE = path.join(HOME, ".gemini", "config", "config.json");
const userSettings = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
const codeSettings = path.join(VSCODE_RIG, "vscode", "data", "user-data", "User", "settings.json");
const saved = new Map([CURSOR_FILE, AG_FILE, userSettings, codeSettings].map((f) => [f, fs.existsSync(f) ? fs.readFileSync(f) : null]));
const restoreRigFiles = () => { for (const [file, bytes] of saved) { if (bytes === null) { fs.rmSync(file, { force: true }); } else { fs.writeFileSync(file, bytes); } } };
const madeDirs = [];
const P = "AGENT_PERMISSION_PRESET_", E = "CASCADE_COMMANDS_AUTO_EXECUTION_", S = "AGENT_SETTING_POLICY_";
const four = (p, e, sandbox, files) => ({ permissionPreset: P + p, autoExecutionPolicy: E + e, enableTerminalSandbox: sandbox, nonWorkspaceFileAccessPolicy: S + files });
const AG = { manual: four("DEFAULT", "PROCEED_IN_SANDBOX", true, "ASK"), auto: four("AUTO", "AUTO", true, "ASK"), "full-auto": four("TURBO", "EAGER", false, "ALLOW") };
const readJson = (file) => { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return null; } };
/** What each vendor's file says, in the panel's words: a mode name, "absent" or "other". */
const cursorFileMode = () => { if (!fs.existsSync(CURSOR_FILE)) { return "absent"; } const json = readJson(CURSOR_FILE); if (!json) { return "unreadable"; } const v = json.approvalMode; return v === "manual" ? "manual" : v === "unrestricted" ? "full-auto" : `other:${v}`; };
const agFileMode = () => {
  if (fs.existsSync(AG_FILE) && !readJson(AG_FILE)) { return "unreadable"; }
  const u = readJson(AG_FILE)?.userSettings; if (!u) { return "absent"; }
  const asks = (u.globalPermissionGrants?.ask ?? []).includes("command(*)");
  const mode = Object.entries(AG).find(([, want]) => Object.entries(want).every(([k, v]) => u[k] === v))?.[0] ?? "other";
  return mode === "manual" ? (asks ? "manual" : "other:default-without-ask-rule") : asks ? `other:${mode}-with-ask-rule` : mode;
};

/** What the panel may show as selected: only a mode the editor's own file proves, and a plain line when it has none. */
function provenOnly(tag, state) {
  const proven = fileMode();
  const label = host === "cursor" ? "Cursor" : "Antigravity";
  ck(`${tag}.selectedIsProven`, state.selected === null || state.selected === proven, { selected: state.selected, file: proven, line: state.line });
  if (proven === "absent" || proven === "unreadable") {
    ck(`${tag}.unknownModeLine`, state.selected === null && state.line === `${label}'s own mode is not known.`, { selected: state.selected, line: state.line });
  }
}

/** A clean rig state: no Nexus record, both editors "installed" in this home, and each file loose as a person may have it. */
function seedState() {
  for (const d of [path.join(HOME, "AppData", "Roaming", "Cursor", "User"), path.join(HOME, "AppData", "Roaming", "Antigravity IDE", "User"), path.dirname(CURSOR_FILE), path.dirname(AG_FILE)]) { if (!fs.existsSync(d)) { madeDirs.push(d); fs.mkdirSync(d, { recursive: true }); } }
  installHub(REPO);
  for (const f of ["preferences.json", "session-defaults.json", "approvals.json", "live-approvals.json", "settings-control.json", "effort-apply.json"]) { fs.rmSync(path.join(HUB, f), { force: true }); }
  fs.rmSync(CURSOR_FILE, { force: true });
  const ag = readJson(AG_FILE) ?? {};
  const rest = { ...(ag.userSettings ?? {}) }; delete rest.globalPermissionGrants;
  // Antigravity starts in Turbo, so that Undo has something loose it must not bring back.
  fs.writeFileSync(AG_FILE, JSON.stringify({ ...ag, userSettings: { ...rest, ...AG["full-auto"] } }, null, 2));
}

// ---- install the checkout's VSIX alone into an extensions folder of its own ------------------------------------------
function installOwn(vsix) {
  fs.rmSync(EXT, { recursive: true, force: true }); fs.mkdirSync(EXT, { recursive: true });
  const cli = path.join(hostApp(host), "resources", "app", "out", "cli.js");
  const data = path.join(RIG, "vscode", "data", "user-data");
  const r = spawnSync(hostExe(host), [cli, "--user-data-dir", data, "--extensions-dir", EXT, "--install-extension", vsix, "--force"], { windowsHide: true, encoding: "utf8", env: { ...rigEnv(), ELECTRON_RUN_AS_NODE: "1" }, timeout: 300000 });
  const folders = fs.readdirSync(EXT, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);
  if (!folders.some((n) => n.startsWith("nexus-hub.nexus-hub-settings"))) { throw new Error(`install failed: ${r.status} ${r.stdout}${r.stderr}`); }
  return folders;
}
function editorSettings(file) {
  const s = readJson(file) ?? {};
  delete s["claudeCode.claudeProcessWrapper"]; delete s["chatgpt.cliExecutable"];
  fs.writeFileSync(file, JSON.stringify({ ...s, "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": false, "security.workspace.trust.enabled": false, "window.restoreWindows": "none", "window.dialogStyle": "custom", "nexusHubSettings.pythonPath": findPython() }, null, 2));
}

// ---- reading the panel and the vendors --------------------------------------------------------------------------------
const allFrames = (page) => page.context().pages().flatMap((p) => p.frames());
const panelState = (frame) => frame.evaluate(() => ({
  effort: document.querySelectorAll('[data-setting="effort"], .effort-section').length,
  fast: document.querySelectorAll('[data-setting="fast"]').length,
  values: [...document.querySelectorAll('button[data-setting="approvals"]')].map((b) => b.getAttribute("data-value")),
  selected: document.querySelector('button[data-setting="approvals"][aria-checked="true"]')?.getAttribute("data-value") ?? null,
  line: [...document.querySelectorAll(".own-line")].map((n) => n.innerText.trim()).join(" | ") || null,
  noAgent: document.querySelector(".no-agent")?.innerText ?? null,
  confirmButtons: [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm/.test(t)),
  text: (document.getElementById("app") || document.body).innerText.replace(/\s+/g, " ").slice(0, 900),
}));
const { palette, clickDialog } = await import("./drive.mjs");
const { realClick, instrument } = await import("./panel.mjs");
const { until, buildVsix, buildTagVsix, previousTag } = await import("./owner-lib.mjs");

async function openPanel(page) {
  await palette(page, "Nexus Hub: Open Settings", 1500);
  const end = Date.now() + 90000;
  while (Date.now() < end) {
    for (const f of allFrames(page)) { if (await f.evaluate(() => document.title === "Nexus Hub Settings" && !!document.querySelector("#app section")).catch(() => false)) { return f; } }
    await clickDialog(page, /Trust/).catch(() => undefined);
    await sleep(1500);
  }
  throw new Error("the Nexus panel did not load");
}
/** Click a mode like a person: the option, then the card's confirm button when a card comes. Returns when the last click landed. */
async function choose(page, panel, mode) {
  await instrument(panel).catch(() => undefined);
  if (!(await realClick(page, panel, `button[data-setting="approvals"][data-value="${mode}"]`))) { throw new Error(`no ${mode} option`); }
  let at = Date.now();
  for (let i = 0; i < 20; i++) {
    if (await panel.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, panel, ".confirm-dialog button.confirm-primary"); at = Date.now(); break; }
    await sleep(150);
  }
  return at;
}

// Antigravity: each chat names its preset on a button. Cursor: the Run Mode section of its settings page.
const agLabels = async (page) => {
  const found = [];
  for (const f of allFrames(page)) {
    const label = await f.evaluate(() => [...document.querySelectorAll("button[aria-label]")].map((e) => e.getAttribute("aria-label")).find((a) => /permissions preset/i.test(a)) ?? null).catch(() => null);
    if (label) { found.push(label.replace(/^.*current: /, "")); }
  }
  return found;
};
const AG_LABEL = { manual: /Request Review/i, auto: /^Auto/i, "full-auto": /Turbo/i };
async function cursorSettings(page) {
  await page.keyboard.press("Control+Shift+J"); await sleep(3000);
  await page.evaluate(() => { const l = [...document.querySelectorAll(".cursor-settings-sidebar-cell-label")].find((e) => e.textContent === "Agents"); l?.closest(".cursor-settings-sidebar-cell")?.click(); }); await sleep(1500);
}
// The section heading stands on its own line; other settings mention "Run Mode" inside a sentence.
const cursorLabel = (page) => page.evaluate(() => { const t = document.body.innerText, i = t.search(/(^|\n)\s*Run Mode( \([^)\n]*\))?\s*\n/); return i < 0 ? null : t.slice(i, i + 330).trim().replace(/\s*\n\s*/g, " | "); });
// Cursor draws no run-mode name on a chat; its settings page states the mode in force.
const CURSOR_LABEL = { manual: /Enforced by ~\/\.cursor\/permissions\.json/i, "full-auto": /All commands will run without approval/i };

async function newVendorChat(page) {
  if (host === "antigravity") {
    for (const f of allFrames(page)) { const b = f.locator('[aria-label="New Conversation"]').first(); if (await b.count().catch(() => 0)) { await b.click({ timeout: 6000 }).catch(() => undefined); await sleep(3000); return true; } }
    return false;
  }
  await palette(page, "View: Close Editor", 800);
  await palette(page, "New Chat", 2500);
  return true;
}

/** The vendor's label(s) after a change, read within 5 seconds of `since`. */
async function vendorShows(page, mode, since, name) {
  const left = Math.max(0, 5000 - (Date.now() - since));
  if (host === "antigravity") {
    const seen = await until(() => agLabels(page), (v) => v.length > 0 && v.every((l) => AG_LABEL[mode].test(l)), left, 150);
    ck(name, seen.ok, { shows: seen.value ?? [], wanted: String(AG_LABEL[mode]), chats: seen.value?.length ?? 0 });
  } else {
    const seen = await until(() => cursorLabel(page), (v) => CURSOR_LABEL[mode].test(v ?? ""), left, 200);
    ck(name, seen.ok, { shows: seen.value ?? null, wanted: String(CURSOR_LABEL[mode]) });
  }
}

const fileMode = host === "cursor" ? cursorFileMode : agFileMode;
const otherFile = host === "cursor" ? agFileMode : cursorFileMode;
const vsix = path.join(RIG, "build", "nexus-current.vsix");
let app = null, code = null;
try {
  killRigProcesses();
  prepareHostCache(host);
  seedState();
  buildVsix(path.resolve(REPO), vsix);
  const { launchCode } = await import("./lib.mjs");
  let page = null;
  const startEditor = async () => {
    app = await launchCode();
    page = await app.firstWindow(); page.setDefaultTimeout(20000);
    await sleep(Number(process.env.NEXUS_REAL_CLIENTS_START_MS || 45000));
    await clickDialog(page, /Trust/).catch(() => undefined);
  };
  const stopEditor = async () => { await app.close().catch(() => undefined); app = null; killPids(); killRigProcesses(); };

  // ---- the owner's starting point: the previous release in use, with a mode saved by its own engine ------------------
  const tag = previousTag();
  const old = buildTagVsix(tag);
  installHub(old.root);
  installOwn(old.vsix);
  forgetEditorState(path.dirname(userSettings));
  editorSettings(userSettings);
  await startEditor();
  await openPanel(page).catch((error) => log("previous.panel", String(error).split("\n")[0]));
  await stopEditor();
  const savedMode = spawnSync(findPython(), [path.join(HUB, "scripts", "nexus_hub_cli.py"), "settings", "set", "approvals", "manual", "--json"], { cwd: HUB, windowsHide: true, encoding: "utf8", env: rigEnv(), timeout: 120000 });
  log("previous.savedMode", { tag, status: savedMode.status, text: String(savedMode.stdout + savedMode.stderr).slice(0, 300) });

  // ---- the upgrade, then what each state of the editor's own file shows before any click ------------------------------
  installHub(REPO);
  log("extensions", installOwn(vsix));
  ck("onlyOwnAgent", !out.extensions.some((n) => /anthropic\.claude|openai\./i.test(n)), out.extensions);
  const file = host === "cursor" ? CURSOR_FILE : AG_FILE;
  const seeded = fs.existsSync(file) ? fs.readFileSync(file) : null;
  const put = (content) => { if (content === null) { fs.rmSync(file, { force: true }); } else { fs.writeFileSync(file, content); } };
  const variants = [["unreadableFile", "{ this is not json"], ...(host === "cursor" ? [["fileSaysUnrestricted", JSON.stringify({ approvalMode: "unrestricted" })]] : [["noFile", null]]), ["asTheOwnerLeftIt", seeded]];
  let panel = null, start = null;
  for (const [index, [name, content]] of variants.entries()) {
    put(content);
    await startEditor();
    panel = await openPanel(page);
    await sleep(6000);
    start = await panelState(panel);
    log(`beforeClick.${name}`, { file: fileMode(), selected: start.selected, line: start.line, values: start.values });
    await screenshot(page, `editors-${host}-before-${name}`);
    provenOnly(`beforeClick.${name}`, start);
    if (index < variants.length - 1) { await stopEditor(); }
  }
  log("panel.start", start);
  await screenshot(page, `editors-${host}-start`);
  const offered = host === "cursor" ? ["manual", "full-auto"] : ["manual", "auto", "full-auto"];
  ck("panel.noEffort", start.effort === 0, start.effort);
  ck("panel.noFast", start.fast === 0, start.fast);
  ck("panel.approvalOptions", JSON.stringify(start.values) === JSON.stringify(offered), start.values);
  ck("panel.noNoAgentLine", start.noAgent === null, start.noAgent);
  if (host === "antigravity") { log("labels.open.start", await agLabels(page)); ck("chat.open.isThere", (await agLabels(page)).length > 0, await agLabels(page)); }

  // ---- a click in this editor ----------------------------------------------------------------------------------------
  const steps = host === "cursor" ? ["manual", "full-auto", "manual"] : ["manual", "auto", "full-auto", "manual"];
  for (const [index, mode] of steps.entries()) {
    const tag = `${index + 1}-${mode}`;
    if (host === "cursor") { panel = await openPanel(page); }
    const at = await choose(page, panel, mode);
    const file = await until(async () => fileMode(), (v) => v === mode, 8000, 200);
    ck(`click.${tag}.file`, file.ok, { file: file.value ?? fileMode(), wanted: mode });
    if (host === "cursor") { await cursorSettings(page); }
    await vendorShows(page, mode, host === "cursor" ? Date.now() : at, `click.${tag}.openChatLabel`);
    await screenshot(page, `editors-${host}-${tag}`);
    ck(`click.${tag}.newChat.opened`, await newVendorChat(page), "new chat");
    if (host === "cursor") { await cursorSettings(page); }
    await vendorShows(page, mode, Date.now(), `click.${tag}.newChatLabel`);
    if (host === "cursor") { await palette(page, "View: Close Editor", 800); }
    panel = await openPanel(page);
    const now = await panelState(panel);
    ck(`click.${tag}.panelSelected`, now.selected === mode, { selected: now.selected, line: now.line });
    log(`click.${tag}.panel`, { selected: now.selected, line: now.line });
  }

  // ---- a pick made in VS Code ----------------------------------------------------------------------------------------
  editorSettings(codeSettings);
  const installed = spawnSync(`"${path.join(VSCODE_RIG, "vscode", "bin", "code.cmd")}" --install-extension "${vsix}" --force`, { shell: true, windowsHide: true, encoding: "utf8", env: rigEnv(), timeout: 300000 });
  log("vscode.install", { status: installed.status });
  const { _electron } = createRequire(path.join(RIG, "package.json"))("playwright");
  const codeExe = path.join(VSCODE_RIG, "vscode", "Code.exe");
  // nexus: console-window-ok Code.exe is a GUI application the rig drives; it opens no console.
  code = await _electron.launch({ executablePath: codeExe, env: rigEnv(), cwd: path.join(RIG, "workspace"), args: ["--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "--disable-telemetry", "--disable-updates", "--disable-gpu", "--new-window", path.join(RIG, "workspace")] });
  pids.push(code.process().pid);
  const codePage = await code.firstWindow(); codePage.setDefaultTimeout(20000); await sleep(15000);
  let codePanel = await openPanel(codePage);
  await sleep(4000);
  log("vscode.panel", await panelState(codePanel));
  for (const mode of ["full-auto", "auto", "manual"]) {
    codePanel = await openPanel(codePage);
    if (host === "cursor") { await page.bringToFront().catch(() => undefined); await cursorSettings(page); }
    await codePage.bringToFront().catch(() => undefined);
    const at = await choose(codePage, codePanel, mode);
    // Cursor has no Auto: its own file takes Manual.
    const wanted = host === "cursor" && mode === "auto" ? "manual" : mode;
    const otherWanted = host === "antigravity" && mode === "auto" ? "manual" : mode;
    // Both files are awaited: this editor's may already hold the wanted value from the pick before (Cursor keeps Manual for Auto).
    const file = await until(async () => `${fileMode()}|${otherFile()}`, (v) => v === `${wanted}|${otherWanted}`, 8000, 200);
    ck(`vscodePick.${mode}.thisEditorFile`, fileMode() === wanted, { file: fileMode(), wanted, both: file.value });
    ck(`vscodePick.${mode}.otherEditorFile`, otherFile() === otherWanted, { file: otherFile(), wanted: otherWanted });
    await vendorShows(page, wanted, at, `vscodePick.${mode}.vendorLabel`);
    await screenshot(page, `editors-${host}-vscode-${mode}`);
    if (host === "cursor") { await palette(page, "View: Close Editor", 800); }
    panel = await openPanel(page);
    await sleep(2000);
    const now = await panelState(panel);
    log(`vscodePick.${mode}.editorPanel`, { selected: now.selected, line: now.line });
    if (mode === "auto" && host === "cursor") { ck("vscodePick.auto.cursorLine", now.line === "Auto is on. Cursor uses Manual.", { line: now.line, selected: now.selected }); }
    ck(`vscodePick.${mode}.noConfirmButton`, now.confirmButtons.length === 0, now.confirmButtons);
  }
  await code.close().catch(() => undefined); code = null;

  // ---- Undo ----------------------------------------------------------------------------------------------------------
  panel = await openPanel(page);
  await choose(page, panel, "full-auto");
  await until(async () => fileMode(), (v) => v === "full-auto", 8000, 200);
  log("undo.before", { cursor: cursorFileMode(), antigravity: agFileMode() });
  await palette(page, "Nexus-Hub: Undo vendor changes", 2000);
  const dialogs = [];
  for (let i = 0; i < 20; i++) { const text = await clickDialog(page, /^(Undo|Retry Undo|Restore|Continue|OK)/).catch(() => null); if (text) { dialogs.push(text.replace(/\s+/g, " ").slice(0, 300)); } await sleep(500); }
  log("undo.dialogs", dialogs);
  const after = { cursor: cursorFileMode(), antigravity: agFileMode(), notifications: await page.locator(".notifications-toasts").innerText().catch(() => null) };
  log("undo.after", after);
  await screenshot(page, `editors-${host}-undo`);
  // Cursor's file was absent before, which is loose for Cursor: Manual stays. Antigravity was Turbo: never put back.
  ck("undo.cursorNeverLoose", after.cursor === "manual", after.cursor);
  ck("undo.antigravityNeverLoose", after.antigravity === "manual" || (readJson(AG_FILE)?.userSettings?.permissionPreset === P + "REQUEST_REVIEW"), { mode: after.antigravity, file: readJson(AG_FILE)?.userSettings });
} catch (error) {
  out.error = String(error?.stack || error); out.loadAtFailure = loadNow(); console.error(out.error);
  try { if (app) { await screenshot(await app.firstWindow(), `error-editors-${host}`); } } catch { /* the window is gone */ }
} finally {
  if (code) { await code.close().catch(() => undefined); }
  if (app) { await app.close().catch(() => undefined); }
  killPids();
  restoreRigFiles();
  for (const d of madeDirs.reverse()) { try { fs.rmdirSync(d); } catch { /* not empty: the editor wrote there */ } }
  ck("ownerFilesUntouched", JSON.stringify(stamps()) === JSON.stringify(ownerBefore), { before: ownerBefore, after: stamps() });
  fs.mkdirSync(path.join(RIG, "results"), { recursive: true });
  fs.writeFileSync(path.join(RIG, "results", `owner-editors-${host}.json`), JSON.stringify(out, null, 2));
}
const failed = (out.checks ?? []).filter((c) => !c.ok);
console.log(`\n${(out.checks?.length ?? 0) - failed.length} of ${out.checks?.length ?? 0} checks passed${out.error ? " (scenario did not complete)" : ""}`);
process.exit(failed.length || out.error ? 1 : 0);
