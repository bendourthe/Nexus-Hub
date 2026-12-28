// usage: node go.mjs claude|codex|panel|all   (results: results/<name>.json, shots/*.png)
import fs from "node:fs";
import path from "node:path";
import { CLAUDE_DIR, HUB, seed, startFake, launchCode, killPids, killRigProcesses, sleep, RIG, screenshot } from "./lib.mjs";
import { resetState, codexTurns, codexLeftovers, paletteMisses } from "./drive.mjs";
import { loadNow, check, limit as vendorLimit } from "./lib.mjs";

const which = process.argv[2] || "all";
const scenarios = {
  claude: () => import("./scn-claude.mjs").then((m) => m.claudeScenario),
  codex: () => import("./scn-codex.mjs").then((m) => m.codexScenario),
  panel: () => import("./scn-panel.mjs").then((m) => m.panelScenario),
  "pinned-blanked": () => import("./scn-pinned.mjs").then((m) => m.pinnedScenario()),
  // No VS Code: the real claude.exe behind the compiled relay.
  "pinned-relay": () => import("./scn-pinned-relay.mjs").then((m) => (_page, out) => m.pinnedRelayScenario(out)),
  // The owner's acceptance tests: what the vendor chat UI shows in an already-open chat.
  "owner-clean": () => import("./scn-owner-clean.mjs").then((m) => m.ownerCleanScenario),
  // A person's own pick in the Codex permission dropdown versus the panel's approval mode.
  "owner-pin": () => import("./scn-owner-pin.mjs").then((m) => m.ownerPinScenario),
  // The owner's saved "Full access" pick with open, blank and new sessions, and one confirmation across a reload.
  "owner-saved": () => import("./scn-owner-saved.mjs").then((m) => m.ownerSavedScenario),
  // The owner's saved Codex pick: a new tab from the Nexus button shows the panel's effort and Fast before any message.
  "owner-newtab": () => import("./scn-owner-newtab.mjs").then((m) => m.ownerNewTabScenario),
  // One confirmation across a reload, an editor restart, a second window and a chat after the grant's 15 minutes.
  "owner-kept": () => import("./scn-owner-kept.mjs").then((m) => (_page, out) => m.ownerKeptScenario(out)),
  // Installs the previous release, upgrades over it with windows open, reloads twice. Opens its own windows.
  "owner-upgrade": () => import("./scn-owner-upgrade.mjs").then((m) => (_page, out) => m.ownerUpgradeScenario(out)),
  // Two windows of the same editor: a change in window A's panel must show in window B's chats and panel. Opens its own windows.
  // Experiments for the vendor-impossible items (evidence, not a release check).
  // The confirmation card in a dark and a light theme: screenshots and dot contrast.
  "owner-nomsg": () => import("./scn-owner-nomsg.mjs").then((m) => m.ownerNomsgScenario),
  "owner-clicks": () => import("./scn-owner-clicks.mjs").then((m) => m.ownerClicksScenario),
  "owner-card": () => import("./scn-owner-card.mjs").then((m) => m.ownerCardScenario),
  "owner-exp2": () => import("./scn-owner-exp2.mjs").then((m) => m.ownerExp2Scenario),
  "owner-exp": () => import("./scn-owner-exp.mjs").then((m) => m.ownerExpScenario),
  "owner-multiwindow": () => import("./scn-owner-multiwindow.mjs").then((m) => (_page, out) => m.ownerMultiWindowScenario(out)),
  // Uninstall the extension the way a person does, then: do both tools still work, and what is left behind? Opens its own windows.
  "owner-uninstall": () => import("./scn-uninstall.mjs").then((m) => (_page, out) => m.uninstallScenario(out)),
  // Focus check b: leave the window with a confirmation card open, come back, press Escape. Opens its own window.
  "owner-focus-b": () => import("./scn-focus-b.mjs").then((m) => (_page, out) => m.focusScenario(out)),
};
const headless = new Set(["pinned-relay", "owner-upgrade", "owner-multiwindow", "owner-kept", "owner-uninstall", "owner-focus-b"]);
// The release gate is what the owner checks by eye: what the vendor chat shows in an open chat (clean install and after an
// upgrade), plus the panel's own behavior. `claude`, `codex` and `pinned-blanked` judge by the model request and stay as secondary evidence.
const list = which === "all" ? ["owner-clean", "owner-nomsg", "owner-card", "owner-pin", "owner-saved", "owner-newtab", "owner-kept", "owner-clicks", "owner-upgrade", "owner-multiwindow", "panel", "pinned-relay"] : which === "owner" ? ["owner-clean", "owner-nomsg", "owner-card", "owner-pin", "owner-saved", "owner-newtab", "owner-kept", "owner-clicks", "owner-upgrade", "owner-multiwindow"] : which === "legacy" ? ["claude", "codex", "pinned-blanked"] : [which];
fs.mkdirSync(path.join(RIG, "shots"), { recursive: true }); fs.mkdirSync(path.join(RIG, "results"), { recursive: true });
/** The extension writes the launch settings at first activation, after the vendor extensions already started; warm once. */
async function warm() {
  const file = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
  const has = () => { try { const s = JSON.parse(fs.readFileSync(file, "utf8")); return String(s["claudeCode.claudeProcessWrapper"] || "").includes(".nexus-hub") && String(s["chatgpt.cliExecutable"] || "").includes(".nexus-hub"); } catch { return false; } };
  if (has()) { return; }
  console.log("warm launch: letting the extension install its launchers");
  killRigProcesses(); seed(); startFake();
  const app = await launchCode();
  try { await sleep(30000); } finally { await app.close().catch(() => {}); killPids(); }
  if (!has()) { throw new Error("the Nexus extension did not install its launch settings"); }
}
// The owner scenarios install Nexus themselves (clean, or old release then upgrade), so no shared warm-up runs for them.
if (!list.every((name) => name.startsWith("owner-"))) { await warm(); }
for (const name of list) {
  killRigProcesses(); seed(); resetState(); startFake();
  const tag = "";
  // A Claude settings file that pins the effort through the environment, as the owner's does.
  if (name === "pinned-blanked") {
    fs.writeFileSync(path.join(CLAUDE_DIR, "settings.json"), JSON.stringify({ effortLevel: "high", fastMode: false, env: { CLAUDE_CODE_EFFORT_LEVEL: "high" } }, null, 2));
    fs.writeFileSync(path.join(HUB, "preferences.json"), JSON.stringify({ default_effort: "high" }, null, 2));
  }
  const out = { startedAt: new Date().toISOString(), scenario: name, loadAtStart: loadNow() };
  let activePage = null;
  if (name === "owner-card") { await (await import("./scn-owner-card.mjs")).ownerCardPrepare(out); }
  if (name === "owner-exp2") { await (await import("./scn-owner-exp2.mjs")).ownerExp2Prepare(out); }
  if (name === "owner-exp") { await (await import("./scn-owner-exp.mjs")).ownerExpPrepare(out); }
  if (name === "owner-clean" || name === "owner-pin" || name === "owner-saved" || name === "owner-newtab" || name === "owner-nomsg" || name === "owner-clicks") { await (await import("./scn-owner-clean.mjs")).ownerCleanPrepare(out); }
  const app = headless.has(name) ? { close: async () => undefined } : await launchCode();
  try {
    const page = headless.has(name) ? null : await app.firstWindow();
    // No call may wait for ever: a missing control must fail the scenario with a screenshot, not hang the gate.
    if (page) { page.setDefaultTimeout(20000); await sleep(Number(process.env.NEXUS_REAL_CLIENTS_START_MS || 12000)); }
    activePage = page;
    // The owner scenarios open many chats and, for the upgrade, reload the window twice: they get 75 minutes (the upgrade run took 45 on 2026-12-27).
    const minutes = name.startsWith("owner-") ? 75 : 25;
    const limit = new Promise((_, reject) => { setTimeout(() => reject(new Error(`scenario ${name} exceeded ${minutes} minutes`)), minutes * 60 * 1000).unref(); });
    await Promise.race([(async () => (await scenarios[name]())(page, out))(), limit]);
  } catch (error) { out.error = String(error?.stack || error); out.loadAtFailure = loadNow(); console.error(out.error); try { if (activePage) { await screenshot(activePage, `error-${name}`); } } catch { /* the window is gone */ } }
  finally {
    out.paletteMisses = paletteMisses.splice(0);
    for (const left of codexLeftovers.splice(0)) { vendorLimit(out, `LEFTOVER COMPOSER TEXT before ${JSON.stringify(left.text)}`, true, JSON.stringify(left.draft)); }
    for (const [index, turn] of codexTurns.splice(0).entries()) {
      check(out, `codexTurn.${index + 1}.chipNotStricterThanRun`, turn.ok, turn);
      for (const flash of turn.flashes) { vendorLimit(out, `codexTurn.${index + 1}.chipFlash`, true, `DF-235: the chip read ${flash.chip === null ? "nothing" : `"${flash.chip}"`} for ${flash.ms} ms`); }
    }
    if (name.startsWith("owner-")) { (await import("./owner-lib.mjs")).unmirrorOwnerBaseline(); } fs.writeFileSync(path.join(RIG, "results", `${name}${tag}.json`), JSON.stringify(out, null, 2)); for (const [src, dst] of [["requests.jsonl", `${name}${tag}-requests.jsonl`]]) { try { fs.copyFileSync(path.join(RIG, "logs", src), path.join(RIG, "results", dst)); } catch { /* none written */ } } await app.close().catch(() => {}); killPids(); try { fs.rmSync(path.join(RIG, "results", `${name}${tag}-tap`), { recursive: true, force: true }); fs.cpSync(path.join(RIG, "logs", "tap"), path.join(RIG, "results", `${name}${tag}-tap`), { recursive: true }); } catch { /* no tap */ } }
}

// Summary: every check of every scenario that ran, and a non-zero exit when one failed or a scenario crashed.
const summary = [];
const limits = [];
for (const name of list) {
  try {
    const result = JSON.parse(fs.readFileSync(path.join(RIG, "results", `${name}.json`), "utf8"));
    for (const item of result.checks ?? []) { summary.push({ scenario: name, ...item }); }
    for (const item of result.limits ?? []) { limits.push({ scenario: name, ...item }); }
    if (result.error) { summary.push({ scenario: name, id: "scenario.completed", ok: false, detail: result.error.split("\n")[0] }); }
  } catch (error) { summary.push({ scenario: name, id: "scenario.result", ok: false, detail: String(error) }); }
}
fs.writeFileSync(path.join(RIG, "results", "summary.json"), JSON.stringify(summary, null, 2));
const failed = summary.filter((item) => !item.ok);
fs.writeFileSync(path.join(RIG, "results", "limits.json"), JSON.stringify(limits, null, 2));
console.log(`\n${summary.length - failed.length} of ${summary.length} checks passed`);
console.log(`${limits.filter((item) => item.id.startsWith("KNOWN LIMIT DF-211")).length} KNOWN LIMIT DF-211 lines (not counted)`);
console.log(`LEFTOVER COMPOSER TEXT ${limits.filter((item) => item.id.startsWith("LEFTOVER COMPOSER TEXT")).length}`);
const slow = list.flatMap((name) => { try { return JSON.parse(fs.readFileSync(path.join(RIG, "results", `${name}.json`), "utf8")).slowCommands ?? []; } catch { return []; } });
console.log(`${slow.length} SLOW FIRST COMMAND lines${slow.map((item) => ` | SLOW FIRST COMMAND ${item.ms} ${item.id}`).join("")}`);
const misses = list.flatMap((name) => { try { return (JSON.parse(fs.readFileSync(path.join(RIG, "results", `${name}.json`), "utf8")).paletteMisses ?? []).map((item) => ({ name, ...item })); } catch { return []; } });
console.log(`PALETTE NOT OPENED ${misses.length}${misses.map((item) => ` | ${item.name} ${JSON.stringify(item.command)} recovered by ${item.recoveredBy ?? "nothing"}`).join("")}`);
for (const item of limits) { console.log(`LIMIT (${item.observed ? "seen" : "not seen"}) ${item.scenario}: ${item.id} ${item.detail}`.slice(0, 400)); }
for (const item of failed) { console.log(`FAIL ${item.scenario}: ${item.id} ${typeof item.detail === "string" ? item.detail : JSON.stringify(item.detail)}`.slice(0, 400)); }
process.exit(failed.length ? 1 : 0);
