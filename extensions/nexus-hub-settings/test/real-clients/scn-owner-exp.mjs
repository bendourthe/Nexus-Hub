// Experiments for the items the first acceptance report called vendor-impossible: each one tries an externally reachable
// trigger and records what the vendor chat shows. Run on a clean install with `node go.mjs owner-exp`; results land in
// results/owner-exp.json and shots/exp-*.png. They are evidence, not release checks.
import fs from "node:fs";
import path from "node:path";
import { RIG, sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, frames, sendClaude, sendCodex, clickDialog } from "./drive.mjs";
import { effortState, approvalState, confirmState, realClick } from "./panel.mjs";
import { settingsTraffic, tapClear } from "./tapread.mjs";
import { NEXUS_CHIP } from "./chips.mjs";
import { claudeUi, codexUi, until, openCodexModelMenu, codexFastMenu } from "./owner-lib.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";

const USER_SETTINGS = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
export async function ownerExpPrepare(out) { await ownerCleanPrepare(out); }

export async function ownerExpScenario(page, out) {
  const ctx = await ownerSetup(page, out, "exp", {});
  const { nexus } = ctx;
  const log = (k, v) => { out[`exp.${k}`] = v; console.log("[exp]", k, JSON.stringify(v).slice(0, 600)); };
  const shot = (name) => screenshot(page, `exp-${name}`);
  const showPanel = () => palette(page, "Nexus Hub: Open Settings", 1500);
  const click = async (sel) => { if (!(await realClick(page, nexus, sel))) { throw new Error(`no control ${sel}`); } };
  const accept = async () => { for (let i = 0; i < 20; i++) { if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); return true; } await sleep(250); } return false; };
  await palette(page, "Codex: Open Codex Sidebar", 5000);
  const sidebar = ctx.preexisting.codex[0] ?? (await frames(page)).codex.find((x) => x !== ctx.codex); ctx.sidebar = sidebar;
  const tail = (frame, n = 400) => frame.evaluate((k) => document.body.innerText.slice(-k).replace(/\s+/g, " "), n);

  // (a) Claude Fast mark in the open chat, no message sent.
  await showPanel(); await click('button[data-setting="fast"]'); await accept();
  const fastOn = await until(() => claudeUi(ctx.claude), (v) => v.fastSign.length > 0, 8000, 250);
  log("a.fastOn", { ok: fastOn.ok, ms: fastOn.ms, fastSign: fastOn.value?.fastSign, tail: await tail(ctx.claude) });
  await shot("a-fast-on");
  const before = readRequests().length; await sendClaude(ctx.claude, "after fast on"); await sleep(9000);
  log("a.chatStillWorks", { requests: readRequests().length - before, tail: await tail(ctx.claude, 300) });
  await showPanel(); await click('button[data-setting="fast"]'); await sleep(1500);
  const fastOff = await until(() => claudeUi(ctx.claude), (v) => v.fastSign.length === 0, 8000, 250);
  log("a.fastOff", { ok: fastOff.ok, ms: fastOff.ms, fastSign: fastOff.value?.fastSign });
  await shot("a-fast-off");

  // (d) Codex Auto: the chip in the open chat.
  await showPanel(); tapClear();
  await click('button[data-setting="approvals"][data-value="auto"]'); await accept();
  const auto = await until(() => codexUi(ctx.codex), (v) => NEXUS_CHIP.auto.test(v.permission ?? ""), 8000, 250);
  log("d.autoChip", { ok: auto.ok, ms: auto.ms, shows: auto.value?.permission });
  log("d.rpc", settingsTraffic(0).slice(-8));
  await shot("d-auto");
  await showPanel(); await click('button[data-setting="approvals"][data-value="manual"]'); await sleep(4000);
  log("d.manualChip", (await codexUi(ctx.codex)).permission);

  // (b) Claude "New Session" in the side-bar webview: effort label, before and after a harmless settings push.
  const newSession = async () => { await palette(page, "Claude Code: New Session", 4500); const end = Date.now() + 15000; let f = null; while (!f && Date.now() < end) { f = (await frames(page)).claude.find((x) => x !== ctx.claude) ?? null; if (!f) { await sleep(500); } } if (!f) { return null; } await sleep(1500); return f; };
  await showPanel(); await click('button[data-setting="effort"][data-value="medium"]'); await sleep(5000);
  const side = await newSession(); log("b.first", side ? (await claudeUi(side)).effort : null);
  await showPanel(); await click('button[data-setting="effort"][data-value="xhigh"]'); await sleep(5000);
  log("b.staleAfterChange", (await newSession().then((f) => f ? claudeUi(f) : null))?.effort);
  const original = fs.readFileSync(USER_SETTINGS, "utf8");
  try {
    const json = JSON.parse(original); json["claudeCode.contextUsageThreshold"] = 77; fs.writeFileSync(USER_SETTINGS, JSON.stringify(json, null, 2)); await sleep(1500);
    delete json["claudeCode.contextUsageThreshold"]; fs.writeFileSync(USER_SETTINGS, JSON.stringify(json, null, 2)); await sleep(2500);
  } finally { fs.writeFileSync(USER_SETTINGS, original); }
  log("b.afterPush", (await newSession().then((f) => f ? claudeUi(f) : null))?.effort);
  await shot("b-new-session");

  // (c) Codex new chat in the side bar: the label before and after the provider's own restart (the panel's Restart button).
  await showPanel(); await click('button[data-setting="effort"][data-value="low"]'); await sleep(5000);
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
  log("c.staleAfterChange", (await codexUi(sidebar)).effortAttr);
  await showPanel();
  await click('button[aria-label="Restart Codex"]'); await sleep(1500);
  await clickDialog(page, /^Restart Codex$/); await sleep(12000);
  await palette(page, "Codex: Open Codex Sidebar", 4000);
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2500);
  log("c.afterRestart", { effort: (await codexUi(sidebar)).effortAttr, permission: (await codexUi(sidebar)).permission });
  await shot("c-after-restart");
  const n = readRequests().length; await sendCodex(ctx.codex, "after restart"); await sleep(13000);
  log("c.openChatWorks", { requests: readRequests().length - n, tail: await tail(ctx.codex, 300) });
  check(out, "exp.completed", true);
}
