// Helpers for the owner-acceptance scenarios: build a VSIX for any release tag, install it the way `nexus-hub upgrade`
// does, list the processes the rig's editor started, and read what the vendor chat UIs SHOW (their own DOM text).
import fs from "node:fs";
import path from "node:path";
import { spawnSync, execFileSync } from "node:child_process";
import { RIG, HUB, CLAUDE_DIR, REPO, TAP_EXE, rigEnv, sleep, seed, startFake, launchCode, killPids, killRigProcesses, installHub, forgetEditorState } from "./lib.mjs";

const run = (command, options = {}) => spawnSync(command, { shell: true, windowsHide: true, encoding: "utf8", ...options });

/** Build `<dir>/extensions/nexus-hub-settings` into a VSIX at `out`. `npm ci` runs once per source folder. */
export function buildVsix(sourceRoot, out) {
  fs.mkdirSync(path.dirname(out), { recursive: true });
  const ext = path.join(sourceRoot, "extensions", "nexus-hub-settings");
  if (!fs.existsSync(path.join(ext, "node_modules"))) { const r = run("npm ci --silent", { cwd: ext }); if (r.status !== 0) { throw new Error(`npm ci failed in ${ext}: ${r.stderr}`); } }
  let r = run("npm run compile --silent", { cwd: ext }); if (r.status !== 0) { throw new Error(`compile failed in ${ext}: ${r.stdout}${r.stderr}`); }
  r = run(`npx --no-install vsce package --no-dependencies --allow-star-activation -o "${out}"`, { cwd: ext, input: "y\n" }); if (r.status !== 0) { throw new Error(`vsce package failed in ${ext}: ${r.stdout}${r.stderr}`); }
  return out;
}

/** The release tag before the one this checkout's extension version belongs to (override: NEXUS_REAL_CLIENTS_PREVIOUS_TAG). */
export function previousTag() {
  if (process.env.NEXUS_REAL_CLIENTS_PREVIOUS_TAG) { return process.env.NEXUS_REAL_CLIENTS_PREVIOUS_TAG; }
  const tags = execFileSync("git", ["tag", "--merged", "HEAD", "--sort=-v:refname", "-l", "v[0-9]*"], { cwd: REPO, encoding: "utf8", windowsHide: true }).split(/\r?\n/).filter((t) => /^v\d+\.\d+\.\d+$/.test(t));
  return tags[1] ?? tags[0];
}

/** Export the extension, the engine scripts and the plugin manifest of a tag into the cache and build its VSIX. */
export function buildTagVsix(tag) {
  const root = path.join(RIG, "build", tag);
  const vsix = path.join(RIG, "build", `nexus-${tag}.vsix`);
  if (fs.existsSync(vsix)) { return { root, vsix }; }
  fs.rmSync(root, { recursive: true, force: true }); fs.mkdirSync(root, { recursive: true });
  const archive = path.join(RIG, "build", `${tag}.tar`);
  execFileSync("git", ["archive", "-o", archive, tag, "extensions/nexus-hub-settings", "scripts", ".claude-plugin/plugin.json"], { cwd: REPO, windowsHide: true });
  execFileSync(path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe"), ["-xf", archive, "-C", root], { windowsHide: true });
  buildVsix(root, vsix);
  return { root, vsix };
}

const codeCli = () => path.join(RIG, "vscode", "bin", "code.cmd");
const cli = (args) => run(`"${codeCli()}" ${args}`, { env: rigEnv(), timeout: 240000 });
export const listExtensions = () => cli("--list-extensions --show-versions").stdout.split(/\r?\n/).map((l) => l.trim()).filter((l) => /@/.test(l));
/** What `scripts/installer.ps1` does for the editor: uninstall the extension, then install the VSIX with --force. Windows that are open keep running. */
export function installLikeUpgrade(vsix) {
  const uninstall = cli("--uninstall-extension nexus-hub.nexus-hub-settings");
  const install = cli(`--install-extension "${vsix}" --force`);
  return { uninstall: { status: uninstall.status, text: (uninstall.stdout + uninstall.stderr).trim().slice(-200) }, install: { status: install.status, text: (install.stdout + install.stderr).trim().slice(-200) }, installed: listExtensions() };
}
export function uninstallNexus() { return cli("--uninstall-extension nexus-hub.nexus-hub-settings").status; }

/** Processes whose executable or command line lives in the cache folder: the editor's children the relay sits between. */
export function rigProcesses() {
  const script = `Get-CimInstance Win32_Process | Where-Object { ($_.ExecutablePath -like '${RIG}\\*' -or $_.CommandLine -like '*${RIG}\\*') } | ForEach-Object { [pscustomobject]@{ pid=$_.ProcessId; ppid=$_.ParentProcessId; name=$_.Name; created=$_.CreationDate.ToString('HH:mm:ss'); cmd=$_.CommandLine } } | ConvertTo-Json -Compress`;
  let raw = "";
  try { raw = execFileSync("powershell", ["-NoProfile", "-NonInteractive", "-Command", script], { windowsHide: true, encoding: "utf8", timeout: 60000 }).trim(); } catch { return []; }
  if (!raw) { return []; }
  const parsed = JSON.parse(raw);
  return Array.isArray(parsed) ? parsed : [parsed];
}
/** Which launcher folder each live bridge process runs from, and what its relay generation is (from the bridge's own configuration). */
export function bridgeUse() {
  return rigProcesses().filter((p) => p.name === "bridge.exe" && p.cmd).map((p) => {
    const dir = /live-effort\\((?:codex|claude)-[0-9a-f]+)\\bridge\.exe/i.exec(p.cmd)?.[1] ?? null;
    let script = null; try { script = JSON.parse(fs.readFileSync(path.join(HUB, "live-effort", dir ?? "-", "bridge.json"), "utf8")).script; } catch { /* folder gone */ }
    let generation = null; try { generation = Number(/RELAY_GENERATION\s*=\s*(\d+)/.exec(fs.readFileSync(script, "utf8"))?.[1]); } catch { /* script gone */ }
    return { pid: p.pid, ppid: p.ppid, created: p.created, launcher: dir, runtime: script ? path.basename(path.dirname(script)) : null, relayGeneration: Number.isFinite(generation) ? generation : null, provider: dir ? dir.split("-")[0] : null };
  });
}
export const launchSettings = () => {
  try { const s = JSON.parse(fs.readFileSync(path.join(RIG, "vscode", "data", "user-data", "User", "settings.json"), "utf8")); return { claude: s["claudeCode.claudeProcessWrapper"] ?? null, codex: s["chatgpt.cliExecutable"] ?? null }; } catch { return { claude: null, codex: null }; }
};
export const launcherName = (value) => (typeof value === "string" ? /live-effort\\([^\\]+)\\/.exec(value)?.[1] ?? path.basename(value) : value);

/** Poll `read` until `predicate(value)` holds or `ms` pass. Returns how long it took (from the first call) and the last value. */
export async function until(read, predicate, ms, step = 250) {
  const start = Date.now(); let value;
  do { value = await read().catch(() => null); if (value && predicate(value)) { return { ok: true, ms: Date.now() - start, value }; } await sleep(step); } while (Date.now() - start < ms);
  return { ok: false, ms: Date.now() - start, value };
}

// ---- What the vendor chat UIs show -------------------------------------------------------------------------------
/** Claude Code composer: model pill effort word, permission-mode button, a Fast sign if drawn. Reads the vendor's own DOM text. */
export const claudeUi = (frame) => frame.evaluate(() => {
  const text = (s) => document.querySelector(s)?.textContent?.replace(/\s+/g, " ").trim() ?? null;
  const mode = document.querySelector('[class*=footerButtonPrimary]');
  // The vendor draws a bolt (data-fast-mode="on") in the model pill and titles the pill "Fast mode enabled".
  const fast = [...document.querySelectorAll('[data-fast-mode="on"],[title*="Fast mode enabled"],[aria-label*="Fast mode enabled"],[class*=sparkLegend]')].map((e) => e.getAttribute("title") || e.getAttribute("aria-label") || e.getAttribute("data-fast-mode") || String(e.className).slice(0, 40));
  return { effort: text('[class*=modelPillEffort]'), model: text('[class*=modelPillLabel]'), mode: mode?.textContent?.replace(/\s+/g, " ").trim() ?? null, modeTitle: mode?.getAttribute("title") ?? null, fastSign: fast, composer: document.body.innerText.slice(-120).replace(/\s+/g, " ") };
});
/** Codex composer: the model+effort button, the permissions chip, and any speed/Fast indicator. */
export const codexUi = (frame) => frame.evaluate(() => {
  const clean = (e) => (e?.innerText ?? "").replace(/\s+/g, " ").trim();
  const buttons = [...document.querySelectorAll("button")];
  const perm = buttons.find((b) => b.getAttribute("aria-label") === "Change permissions");
  const model = buttons.find((b) => b.getAttribute("aria-haspopup") === "menu" && !b.getAttribute("aria-label") && /\d/.test(clean(b)) && /(Light|Low|Medium|High|Extra|Max|Ultra|Minimal)/i.test(clean(b)));
  const speed = buttons.filter((b) => /(^|\s)(Fast|Standard|Speed)(\s|$)/i.test(clean(b) + " " + (b.getAttribute("aria-label") ?? ""))).map((b) => clean(b) || b.getAttribute("aria-label"));
  const bolt = [...document.querySelectorAll('[aria-label*="Fast" i],[title*="Fast" i],[data-testid*="fast" i]')].map((e) => e.getAttribute("aria-label") || e.getAttribute("title") || e.getAttribute("data-testid"));
  // The chip drops its text label when its group is narrow (icon only), but the label stays in the DOM: read textContent.
  const chipText = (perm?.textContent ?? "").replace(/\s+/g, " ").trim();
  const chipWord = /(Ask for approval|Approve for me|Full access|Read only|Auto|Custom)/.exec(chipText)?.[1] ?? chipText;
  return { model: clean(model), effortAttr: model?.getAttribute("data-selected-reasoning-effort") ?? null, permission: chipWord, permissionVisible: clean(perm), speed, bolt, composer: document.body.innerText.slice(-140).replace(/\s+/g, " ") };
});

/** A signed-in Codex (the tap answers `account/read` as one) opens with a short tour. Click through it until the composer is there. */
export async function dismissCodexTour(frame) {
  for (let i = 0; i < 8; i++) {
    if (await frame.locator("[role=textbox]").count().catch(() => 0)) { return i; }
    const next = frame.locator("button").filter({ hasText: /^(Next|Continue|Get started|Done|Skip|Finish|Start)$/ }).first();
    if (await next.count().catch(() => 0)) { await next.click({ timeout: 3000 }).catch(() => undefined); }
    await sleep(1200);
  }
  return -1;
}

/**
 * Give the rig the owner's starting point (read from the owner's own files on 2026-12-20): Claude Code pinned to medium
 * through its settings and environment with bypass permissions allowed, Codex on gpt-6.3-astra with approval policy
 * `never` and full access, and the editor settings that start new Claude chats in bypass mode. Without this the
 * "Manual no longer shows Full access" check starts from a Codex that was never on Full access. Call after `seed()`
 * and before the editor starts (Codex reads its configuration when its app-server starts).
 */
export function mirrorOwnerBaseline() {
  const claudeFile = path.join(CLAUDE_DIR, "settings.json");
  fs.mkdirSync(CLAUDE_DIR, { recursive: true });
  fs.writeFileSync(claudeFile, JSON.stringify({
    model: "opus", effortLevel: "medium", fastMode: false, env: { CLAUDE_CODE_EFFORT_LEVEL: "medium" },
    permissions: { defaultMode: "bypassPermissions" }, skipDangerousModePermissionPrompt: true,
    modelSettings: { "claude-opus-5-5": { effortLevel: "medium" }, "claude-sonnet-5-5": { effortLevel: "medium" } },
  }, null, 2));
  const codexFile = path.join(path.dirname(CLAUDE_DIR), ".codex", "config.toml");
  const toml = fs.readFileSync(codexFile, "utf8")
    .replace(/^model = .*$/m, 'model = "gpt-6.3-astra"').replace(/^approval_policy = .*$/m, 'approval_policy = "never"')
    .replace(/^sandbox_mode = .*$/m, 'sandbox_mode = "danger-full-access"').replace(/^model_reasoning_effort = .*$/m, 'model_reasoning_effort = "medium"');
  fs.writeFileSync(codexFile, toml);
  const userFile = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
  const user = JSON.parse(fs.readFileSync(userFile, "utf8"));
  fs.writeFileSync(userFile, JSON.stringify({ ...user, "claudeCode.allowDangerouslySkipPermissions": true, "claudeCode.initialPermissionMode": "bypassPermissions" }, null, 2));
}

// ---- Install state -----------------------------------------------------------------------------------------------
/** Forget everything Nexus wrote: the launch settings, its editor storage and the hub's relay files. The vendor tap stays the user's Codex executable. */
export function resetEditorState() {
  const user = path.join(RIG, "vscode", "data", "user-data", "User");
  const file = path.join(user, "settings.json");
  let s = {}; try { s = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* none yet */ }
  delete s["claudeCode.claudeProcessWrapper"]; s["chatgpt.cliExecutable"] = TAP_EXE;
  fs.mkdirSync(user, { recursive: true }); fs.writeFileSync(file, JSON.stringify(s, null, 2));
  forgetEditorState(user);
  fs.rmSync(path.join(user, "globalStorage", "nexus-hub.nexus-hub-settings"), { recursive: true, force: true });
  for (const d of ["live-effort", "native-ui"]) { fs.rmSync(path.join(HUB, d), { recursive: true, force: true }); }
  for (const f of ["preferences.json", "session-defaults.json", "approvals.json", "live-approvals.json", "settings-control.json", "effort-apply.json"]) { fs.rmSync(path.join(HUB, f), { force: true }); }
  fs.rmSync(path.join(CLAUDE_DIR, "settings.json"), { force: true });
}
/** Start the editor once so the extension writes its launch settings (the vendors have already started by then), then close it. */
export async function warmLaunch() {
  killRigProcesses(); seed(); startFake();
  // A clean install has no Nexus launchers yet: drop the ones an earlier run left, so the wait below measures this launch.
  try {
    const file = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json"); const user = JSON.parse(fs.readFileSync(file, "utf8"));
    delete user["claudeCode.claudeProcessWrapper"]; if (String(user["chatgpt.cliExecutable"] ?? "").includes(".nexus-hub")) { user["chatgpt.cliExecutable"] = TAP_EXE; }
    fs.writeFileSync(file, JSON.stringify(user, null, 2));
  } catch { /* no settings file yet */ }
  const app = await launchCode();
  try {
    // Cursor and Antigravity ask for workspace trust whatever the setting says; Nexus installs its launchers only in a trusted window.
    if (process.env.NEXUS_REAL_CLIENTS_HOST_EXE) { const page = await app.firstWindow(); await sleep(25000); const { clickDialog } = await import("./drive.mjs"); await clickDialog(page, /Trust/).catch(() => undefined); }
    // Not a fixed wait: an editor starts in 4 to 150 seconds, depending on the load of the machine. Wait until both launch settings name Nexus
    // (cap: NEXUS_REAL_CLIENTS_WARM_MS, 180 s for the portable and the installed editors alike), then a few seconds more. A setup wait only: no check limit uses it.
    const cap = Number(process.env.NEXUS_REAL_CLIENTS_WARM_MS || 180000), began = Date.now();
    const ready = () => { const l = launchSettings(); return String(l.claude).includes(".nexus-hub") && String(l.codex).includes(".nexus-hub"); };
    while (Date.now() - began < cap && !ready()) { await sleep(2000); }
    console.log(`[warm] launch settings ${ready() ? "written" : "NOT written"} after ${Math.round((Date.now() - began) / 1000)} s`);
    await sleep(3000);
  } finally { await app.close().catch(() => undefined); killPids(); }
  const l = launchSettings();
  if (!String(l.claude).includes(".nexus-hub") || !String(l.codex).includes(".nexus-hub")) { throw new Error(`the Nexus extension did not write its launch settings: ${JSON.stringify(l)}`); }
}
/** The state a new user has after installing `vsix`: nothing of Nexus before, the hub's engine scripts from `hubRepo`. */
export async function cleanInstall(vsix, hubRepo = REPO) {
  killRigProcesses(); uninstallNexus(); await sleep(1500);
  resetEditorState(); installHub(hubRepo);
  const install = cli(`--install-extension "${vsix}" --force`);
  const installed = listExtensions();
  if (!installed.some((e) => e.startsWith("nexus-hub.nexus-hub-settings@"))) { throw new Error(`install did not register the extension: ${install.stdout}${install.stderr} ${installed}`); }
  await warmLaunch();
  return installed;
}

/** Codex: open the model menu, read the Fast checkbox the vendor draws there, and leave the menu open for the caller to poll. */
export async function openCodexModelMenu(frame) {
  await frame.locator("button[aria-haspopup=menu][data-composer-navigation-target=reasoning]").first().click({ timeout: 5000 });
  await sleep(600);
}
export const codexFastMenu = (frame) => frame.evaluate(() => { const box = document.querySelector('[role=menuitemcheckbox][aria-label="Fast"]'); const mark = document.querySelector("[data-fast-mode-enabled]"); return { present: !!box, checked: box?.getAttribute("aria-checked") ?? null, bolt: mark?.getAttribute("data-fast-mode-enabled") ?? null }; });

/** The Claude Code webview that is not in `used`: after "New Session" its text lists recent sessions, so it is told apart by identity, not by text. */
export async function newClaudeFrame(page, used, timeout = 15000) {
  const { frames } = await import("./drive.mjs");
  const end = Date.now() + timeout;
  while (Date.now() < end) { const fr = (await frames(page)).claude.find((f) => !used.includes(f)); if (fr) { return fr; } await sleep(500); }
  return null;
}

/** Remove the two editor settings `mirrorOwnerBaseline` added, so the other scenarios of the gate start as before. */
export function unmirrorOwnerBaseline() {
  const userFile = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
  try {
    const user = JSON.parse(fs.readFileSync(userFile, "utf8"));
    delete user["claudeCode.allowDangerouslySkipPermissions"]; delete user["claudeCode.initialPermissionMode"];
    fs.writeFileSync(userFile, JSON.stringify(user, null, 2));
  } catch { /* nothing to remove */ }
}
