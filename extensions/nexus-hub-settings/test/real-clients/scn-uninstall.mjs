// Uninstall: set effort, Fast and an approval mode in the panel, uninstall the extension from the Extensions view, restart,
// then check that Claude Code and Codex still start and answer, and list what is left, one line per item. The two launch
// settings that keep pointing at the wrapper are documented in the README; every other leftover is a FINDING, not a failure.
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";
import { RIG, REPO, HOME, HUB, CLAUDE_DIR, CODEX_DIR, sleep, seed, startFake, launchCode, killPids, killRigProcesses, installHub, check, screenshot, readRequests } from "./lib.mjs";
import { resetState, palette, waitFrames, frames, acceptDialog, sendClaude, sendCodex } from "./drive.mjs";
import { instrument, realClick, effortState, fastState, approvalState } from "./panel.mjs";
import { buildVsix, cleanInstall, uninstallNexus, resetEditorState, mirrorOwnerBaseline, listExtensions, dismissCodexTour, openCodexModelMenu, codexFastMenu } from "./owner-lib.mjs";

const userSettings = () => path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
const extensions = () => path.join(RIG, "vscode", "data", "extensions");
const readText = (file) => { try { return fs.readFileSync(file, "utf8"); } catch { return null; } };
const json = (file) => { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return {}; } };
function walk(root, skip = () => false, rel = "") {
  let entries = []; try { entries = fs.readdirSync(path.join(root, rel), { withFileTypes: true }); } catch { return []; }
  return entries.flatMap((e) => { const r = path.join(rel, e.name); return skip(r) ? [] : e.isDirectory() ? walk(root, skip, r) : [r]; });
}
const sha = (file) => { try { return createHash("sha256").update(fs.readFileSync(file)).digest("hex").slice(0, 16); } catch { return "unreadable"; } };
/** Everything a person's machine would keep: settings keys, vendor configuration, vendor files and the hub folder, all in the rig. */
function inventory() {
  const items = new Map();
  for (const [k, v] of Object.entries(json(userSettings()))) { items.set(`editor setting ${k}`, JSON.stringify(v)); }
  for (const [k, v] of Object.entries(json(path.join(CLAUDE_DIR, "settings.json")))) { items.set(`claude settings.json key ${k}`, JSON.stringify(v)); }
  let table = "";
  for (const line of (readText(path.join(CODEX_DIR, "config.toml")) ?? "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean)) {
    if (line.startsWith("[")) { table = line; continue; }
    const at = line.indexOf("="); items.set(`codex config.toml ${table} ${line.slice(0, at).trim()}`, line.slice(at + 1).trim());
  }
  for (const dir of fs.readdirSync(extensions()).filter((d) => /^(anthropic\.claude-code-|openai\.chatgpt-)/.test(d))) {
    for (const f of walk(path.join(extensions(), dir), (r) => /\.(exe|dll|node|wasm)$/i.test(r))) { items.set(`vendor file ${dir}\\${f}`, sha(path.join(extensions(), dir, f))); }
  }
  for (const f of walk(HUB, (r) => r === "scripts" || r === "VERSION" || /__pycache__/.test(r))) { items.set(`hub file .nexus-hub\\${f}`, sha(path.join(HUB, f))); }
  for (const dir of fs.readdirSync(extensions()).filter((d) => d.startsWith("nexus-hub."))) { items.set(`extension folder ${dir}`, "present"); }
  return items;
}
function difference(before, after) {
  const lines = [];
  for (const [k, v] of after) { if (!before.has(k)) { lines.push({ change: "added", item: k, value: v }); } else if (before.get(k) !== v) { lines.push({ change: "changed", item: k, value: v, was: before.get(k) }); } }
  for (const [k, v] of before) { if (!after.has(k)) { lines.push({ change: "removed", item: k, was: v }); } }
  return lines;
}

async function chats(page, out, tag) {
  await palette(page, "View: Close All Editors", 2000);
  const before = await frames(page);
  const awaitNew = async (kind) => { for (const end = Date.now() + 60000; Date.now() < end; await sleep(700)) { const f = (await frames(page))[kind].find((x) => !before[kind].includes(x)); if (f) { return f; } } return null; };
  const answered = async (frame) => { for (const end = Date.now() + 30000; frame && Date.now() < end; await sleep(500)) { if (/FAKE reply/.test(await frame.evaluate(() => document.body.innerText).catch(() => ""))) { return true; } } return false; };
  const result = {};
  await palette(page, "Claude Code: Open in New Tab", 3000);
  const claude = await awaitNew("claude"); await acceptDialog(page, /Trust folder/); await sleep(2000);
  if (claude) { await sendClaude(claude, `message U1 ${tag}`).catch((e) => { result.claudeError = String(e).slice(0, 200); }); }
  result.claude = { opened: !!claude, answered: await answered(claude) };
  await palette(page, "New Codex Agent", 6000);
  const codex = await awaitNew("codex"); await sleep(3000);
  if (codex) { await dismissCodexTour(codex); await sendCodex(codex, `codex message U1 ${tag}`).catch((e) => { result.codexError = String(e).slice(0, 200); }); }
  result.codex = { opened: !!codex, answered: await answered(codex) };
  await screenshot(page, `uninstall-${tag}`);
  return result;
}

/** The model requests that carry `text`: Codex's service tier, or Claude Code's speed. */
const codexTiers = (text) => readRequests().filter((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna" && JSON.stringify(r.body.input ?? "").includes(text)).map((r) => r.body.service_tier ?? null);
const claudeSpeeds = (text) => readRequests().filter((r) => r.url.startsWith("/v1/messages") && r.body && Array.isArray(r.body.tools) && r.body.tools.length > 0 && JSON.stringify(r.body.messages?.filter((m) => m.role === "user").at(-1)?.content ?? "").includes(text)).map((r) => r.body.speed ?? null);
const fastInConfig = () => /^\s*service_tier\s*=\s*"(fast|priority)"/m.test(readText(path.join(CODEX_DIR, "config.toml")) ?? "");

/** With the extension gone: does each tool's own control turn Fast off again? */
async function wayOut(page, out, log) {
  const open = async (kind, command) => {
    const before = (await frames(page))[kind];
    await palette(page, command, 4000);
    for (const end = Date.now() + 60000; Date.now() < end; await sleep(700)) { const f = (await frames(page))[kind].find((x) => !before.includes(x)); if (f) { await sleep(2000); return f; } }
    return null;
  };
  await palette(page, "View: Close All Editors", 2000);
  const codex = await open("codex", "New Codex Agent");
  if (!codex) { check(out, "uninstall.wayOut.codex.standardInMenu", false, "no Codex chat"); } else {
    await dismissCodexTour(codex);
    await sendCodex(codex, "codex message W0 wayout"); await sleep(12000);
    await openCodexModelMenu(codex);
    const menu = await codexFastMenu(codex);
    log("wayOut.codex.menu", { ...menu, items: await codex.locator("[role^=menuitem]").allInnerTexts().catch(() => []) });
    if (menu.checked === "true") { await codex.locator('[role=menuitemcheckbox][aria-label="Fast"]').first().click({ timeout: 5000 }).catch((e) => log("wayOut.codex.clickError", String(e).slice(0, 200))); await sleep(2000); }
    await screenshot(page, "uninstall-wayout-codex");
    await page.keyboard.press("Escape"); await sleep(2000);
    await sendCodex(codex, "codex message W1 wayout"); await sleep(12000);
    const before = codexTiers("codex message W0 wayout"), after = codexTiers("codex message W1 wayout");
    check(out, "uninstall.wayOut.codex.standardInMenu", menu.checked === "true" && after.length > 0 && after.every((t) => t !== "priority" && t !== "fast"), { menuWasChecked: menu.checked, tierBefore: before, tierAfter: after });
    check(out, "uninstall.wayOut.codex.configCleared", !fastInConfig(), { serviceTierFastStillInConfig: fastInConfig() });
  }
  await palette(page, "View: Close All Editors", 2000);
  const claude = await open("claude", "Claude Code: Open in New Tab");
  if (!claude) { check(out, "uninstall.wayOut.claude.fastOff", false, "no Claude chat"); return; }
  await acceptDialog(page, /Trust folder/);
  await sendClaude(claude, "message W0 wayout"); await sleep(9000);
  await sendClaude(claude, "/fast off"); await sleep(6000);
  await sendClaude(claude, "message W1 wayout"); await sleep(9000);
  const before = claudeSpeeds("message W0 wayout"), after = claudeSpeeds("message W1 wayout");
  check(out, "uninstall.wayOut.claude.fastOff", after.length > 0 && after.every((s) => s === null), { speedBefore: before, speedAfter: after, settingsFastMode: json(path.join(CLAUDE_DIR, "settings.json")).fastMode ?? null });
}

export async function uninstallScenario(out) {
  const log = (k, v) => { out[k] = v; console.log("[uninstall]", k, JSON.stringify(v).slice(0, 900)); };
  const vsix = path.join(RIG, "build", "nexus-current.vsix");
  buildVsix(path.resolve(REPO), vsix);
  let app = null;
  const open = async () => { app = await launchCode(); const page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(15000); return page; };
  const close = async () => { if (app) { await app.close().catch(() => undefined); app = null; } killPids(); };
  try {
    // The state before Nexus: the same steps a clean install starts from, read before the extension is installed.
    killRigProcesses(); uninstallNexus(); await sleep(1500); resetEditorState(); installHub(REPO);
    seed(); resetState(); mirrorOwnerBaseline();
    const before = inventory();
    await cleanInstall(vsix);
    killRigProcesses(); seed(); resetState(); mirrorOwnerBaseline(); startFake();
    let page = await open();
    await acceptDialog(page, /Trust folder/);
    await palette(page, "Nexus Hub: Open Settings", 3000);
    const nexus = (await waitFrames(page, "nexus", 1, 20000)).nexus; await instrument(nexus); await sleep(3000);
    const press = async (selector) => { await realClick(page, nexus, selector); await sleep(1500); const yes = nexus.locator(".confirm-dialog button.confirm-primary"); if (await yes.count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); } await sleep(9000); };
    await press('button[data-setting="effort"][data-value="high"]');
    await press('button[data-setting="fast"]');
    await press('button[data-setting="approvals"][data-value="full-auto"]');
    const set = { effort: await effortState(nexus), fast: await fastState(nexus), approvals: (await approvalState(nexus)).selected };
    log("panelSet", set);
    check(out, "uninstall.panelChoicesSet", set.fast?.checked === "true" && set.approvals === "full-auto", set);
    log("inUse.chats", await chats(page, out, "installed"));
    const inUse = difference(before, inventory());
    log("inUse.changes", inUse.map((l) => `${l.change} ${l.item}`));
    // Uninstall from the Extensions view.
    await palette(page, "Extensions: Focus on Extensions View", 3000);
    await page.keyboard.press("Control+a"); await page.keyboard.type("@installed nexus"); await sleep(4000);
    await page.locator(".extensions-viewlet .monaco-list-row").filter({ hasText: /Nexus/i }).first().click(); await sleep(4000);
    const button = page.locator(".extension-editor .monaco-action-bar a.action-label").filter({ hasText: /^Uninstall$/ }).first();
    await button.click({ timeout: 15000 }); await sleep(8000);
    await screenshot(page, "uninstall-clicked");
    await palette(page, "Developer: Reload Window", 2000); await sleep(30000);
    await close(); await sleep(3000);
    // The vscode:uninstall hook runs when the editor starts again after the folder is gone: two restarts.
    for (const n of [1, 2]) { page = await open(); await sleep(20000); await close(); await sleep(3000); console.log("[uninstall] restart", n, "done"); }
    log("extensionsAfter", listExtensions());
    check(out, "uninstall.extensionRemoved", !listExtensions().some((e) => e.startsWith("nexus-hub.")), listExtensions());
    // No seed() here: it rewrites Claude's trust record and Codex's config, so Claude Code refused to start and Codex looked changed.
    startFake();
    page = await open();
    const after = await chats(page, out, "removed");
    log("after.chats", after);
    check(out, "uninstall.claudeStartsAndAnswers", after.claude.opened && after.claude.answered, after.claude);
    check(out, "uninstall.codexStartsAndAnswers", after.codex.opened && after.codex.answered, after.codex);
    await close();
    const left = difference(before, inventory());
    const tiers = codexTiers("codex message U1 removed");
    log("after.requests", { codexServiceTier: tiers, claudeSpeed: claudeSpeeds("message U1 removed") });
    if (tiers.includes("priority")) { left.push({ change: "behavior", item: "Codex service_tier=priority after uninstall", value: "requests still ask for the priority tier" }); }
    const documented = /^editor setting (claudeCode\.claudeProcessWrapper|chatgpt\.cliExecutable)$/;
    out.left = left.map((l) => ({ ...l, documented: documented.test(l.item) }));
    for (const l of out.left) { console.log(`${l.documented ? "DOCUMENTED" : "FINDING"} LEFT ${l.change} ${l.item}${l.value === undefined ? "" : ` = ${String(l.value).slice(0, 160)}`}${l.was === undefined ? "" : ` (was ${String(l.was).slice(0, 80)})`}`); }
    log("leftCounts", { documented: out.left.filter((l) => l.documented).length, findings: out.left.filter((l) => !l.documented).length });
    log("uninstallRestoreLog", (readText(path.join(HUB, "native-ui", "uninstall-restore.log")) ?? "no log").slice(-1500));
    log("home", HOME.startsWith(RIG));
    // Last, so the leftover list above shows the machine as the uninstall left it.
    startFake();
    page = await open();
    await wayOut(page, out, log);
  } finally { await close(); }
}
