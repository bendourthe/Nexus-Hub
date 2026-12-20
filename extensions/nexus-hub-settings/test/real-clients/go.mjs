// usage: node go.mjs claude|codex|panel|all   (results: results/<name>.json, shots/*.png)
import fs from "node:fs";
import path from "node:path";
import { CLAUDE_DIR, HUB, seed, startFake, launchCode, killPids, killRigProcesses, sleep, RIG, screenshot } from "./lib.mjs";
import { resetState } from "./drive.mjs";

const which = process.argv[2] || "all";
const scenarios = {
  claude: () => import("./scn-claude.mjs").then((m) => m.claudeScenario),
  codex: () => import("./scn-codex.mjs").then((m) => m.codexScenario),
  panel: () => import("./scn-panel.mjs").then((m) => m.panelScenario),
  "pinned-blanked": () => import("./scn-pinned.mjs").then((m) => m.pinnedScenario()),
  // No VS Code: the real claude.exe behind the compiled relay.
  "pinned-relay": () => import("./scn-pinned-relay.mjs").then((m) => (_page, out) => m.pinnedRelayScenario(out)),
};
const headless = new Set(["pinned-relay"]);
const list = which === "all" ? ["claude", "codex", "panel", "pinned-blanked", "pinned-relay"] : [which];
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
await warm();
for (const name of list) {
  killRigProcesses(); seed(); resetState(); startFake();
  const tag = "";
  // A Claude settings file that pins the effort through the environment, as the owner's does.
  if (name === "pinned-blanked") {
    fs.writeFileSync(path.join(CLAUDE_DIR, "settings.json"), JSON.stringify({ effortLevel: "high", fastMode: false, env: { CLAUDE_CODE_EFFORT_LEVEL: "high" } }, null, 2));
    fs.writeFileSync(path.join(HUB, "preferences.json"), JSON.stringify({ default_effort: "high" }, null, 2));
  }
  const out = { startedAt: new Date().toISOString(), scenario: name };
  let activePage = null;
  const app = headless.has(name) ? { close: async () => undefined } : await launchCode();
  try {
    const page = headless.has(name) ? null : await app.firstWindow();
    // No call may wait for ever: a missing control must fail the scenario with a screenshot, not hang the gate.
    if (page) { page.setDefaultTimeout(20000); await sleep(12000); }
    activePage = page;
    const limit = new Promise((_, reject) => { setTimeout(() => reject(new Error(`scenario ${name} exceeded 25 minutes`)), 25 * 60 * 1000).unref(); });
    await Promise.race([(async () => (await scenarios[name]())(page, out))(), limit]);
  } catch (error) { out.error = String(error?.stack || error); console.error(out.error); try { if (activePage) { await screenshot(activePage, `error-${name}`); } } catch { /* the window is gone */ } }
  finally { fs.writeFileSync(path.join(RIG, "results", `${name}${tag}.json`), JSON.stringify(out, null, 2)); for (const [src, dst] of [["requests.jsonl", `${name}${tag}-requests.jsonl`]]) { try { fs.copyFileSync(path.join(RIG, "logs", src), path.join(RIG, "results", dst)); } catch { /* none written */ } } await app.close().catch(() => {}); killPids(); try { fs.rmSync(path.join(RIG, "results", `${name}${tag}-tap`), { recursive: true, force: true }); fs.cpSync(path.join(RIG, "logs", "tap"), path.join(RIG, "results", `${name}${tag}-tap`), { recursive: true }); } catch { /* no tap */ } }
}

// Summary: every check of every scenario that ran, and a non-zero exit when one failed or a scenario crashed.
const summary = [];
for (const name of list) {
  try {
    const result = JSON.parse(fs.readFileSync(path.join(RIG, "results", `${name}.json`), "utf8"));
    for (const item of result.checks ?? []) { summary.push({ scenario: name, ...item }); }
    if (result.error) { summary.push({ scenario: name, id: "scenario.completed", ok: false, detail: result.error.split("\n")[0] }); }
  } catch (error) { summary.push({ scenario: name, id: "scenario.result", ok: false, detail: String(error) }); }
}
fs.writeFileSync(path.join(RIG, "results", "summary.json"), JSON.stringify(summary, null, 2));
const failed = summary.filter((item) => !item.ok);
console.log(`\n${summary.length - failed.length} of ${summary.length} checks passed`);
for (const item of failed) { console.log(`FAIL ${item.scenario}: ${item.id} ${typeof item.detail === "string" ? item.detail : JSON.stringify(item.detail)}`.slice(0, 400)); }
process.exit(failed.length ? 1 : 0);
