// Codex scenario: does a panel change reach an already-open Codex chat, a new one, and approvals?
import fs from "node:fs";
import path from "node:path";
import { RIG, HUB, CODEX_DIR, sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, frames, freshFrame, sendCodex as rawSend, sessionStatuses } from "./drive.mjs";
import { instrument, rigStats, effortState, fastState, approvalState, confirmState, fastCardPlacement, forbiddenPanelText, realClick as rawClick, panelText } from "./panel.mjs";
import { settingsTraffic, approvalRequests, tapClear } from "./tapread.mjs";

const shot = async (page, name) => screenshot(page, name);
const mainTurns = (since) => readRequests().slice(since).filter((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna").map((r) => {
  let meta = {}; try { meta = JSON.parse(r.body.client_metadata?.["x-codex-turn-metadata"] || "{}"); } catch { /* none */ }
  return { model: r.body.model, effort: r.body.reasoning?.effort, tier: r.body.service_tier ?? null, sandbox_mode: meta.sandbox_mode, meta_effort: meta.reasoning_effort, thread: String(meta.thread_id || "").slice(-6) };
});
const codexStatus = () => sessionStatuses().filter((s) => s.provider === "codex" && s.sessions > 0).sort((a, b) => b.updatedAt - a.updatedAt)[0];
const tail = (f, n = 200) => f.evaluate((k) => document.body.innerText.slice(-k).replace(/\s+/g, " "), n);
const readText = (p) => { try { return fs.readFileSync(p, "utf8"); } catch { return null; } };
const files = () => ({ preferences: readText(path.join(HUB, "preferences.json")), approvals: readText(path.join(HUB, "approvals.json")), codexConfig: (readText(path.join(CODEX_DIR, "config.toml")) || "").split("\n").filter((l) => /^(model_reasoning_effort|service_tier|approval_policy|sandbox_mode|model_provider|\[features\]|fast)/.test(l)) });
const OUTSIDE = (n) => path.join(RIG, `outside-${n}.txt`);

export async function codexScenario(page, out) {
  const log = (k, v) => { out[k] = v; console.log("[codex]", k, String(JSON.stringify(v)).slice(0, 900)); };
  tapClear();
  await palette(page, "Nexus Hub: Open Settings");
  let fr = await waitFrames(page, "nexus"); const nexus = fr.nexus; await instrument(nexus); await sleep(3000);
  // The Nexus panel and the Codex sidebar share the primary side bar: bring each into view before it is used.
  let sidebarChat = null;
  const realClick = async (pg, f, sel) => { await palette(pg, "Nexus Hub: Open Settings", 1800); return rawClick(pg, f, sel); };
  const sendCodex = async (f, text) => { if (f === sidebarChat) { await palette(page, "Codex: Open Codex Sidebar", 2500); } return rawSend(f, text); };
  // Baseline: the panel itself writes Medium (so preferences.json exists and the relay has a request to apply).
  await realClick(page, nexus, 'button[data-setting="effort"][data-value="medium"]'); await sleep(8000);
  if (await nexus.locator('button[data-setting="resolve"]').count()) { await realClick(page, nexus, 'button[data-setting="resolve"]'); await sleep(6000); }
  log("files.baseline", files());
  await palette(page, "New Codex Agent", 6000);
  fr = await waitFrames(page, "codex"); const chat = fr.codex[0];
  await sleep(3000);
  let n = readRequests().length, t = Date.now();

  // 1. First message.
  await sendCodex(chat, "codex message C1");
  await sleep(14000);
  log("C1.request", mainTurns(n));
  log("C1.rpc", settingsTraffic(t));
  log("C1.vendorFooter", await tail(chat, 120));
  log("C1.relayStatus", codexStatus()?.entries);
  check(out, "codex.firstTurn.effortFollowsPanel", mainTurns(n).some((r) => r.effort === "medium"), mainTurns(n));
  check(out, "codex.firstTurn.notRecordedAsUserChoice", Object.values(codexStatus()?.entries ?? {}).every((e) => e.manual === false), codexStatus()?.entries);
  await shot(page, "codex-1-first");
  { const bad = await forbiddenPanelText(nexus); check(out, "panel.noStatusEssaysOrManualSteps", bad.length === 0, bad); }

  // 2. Panel effort High -> Low (real click), then the next message in the SAME open chat.
  const targetEffort = "high";
  t = Date.now();
  await realClick(page, nexus, `button[data-setting="effort"][data-value="${targetEffort}"]`);
  await sleep(9000);
  log("effort.clicked", { targetEffort, panel: await effortState(nexus), files: files() });
  log("effort.rpcAfterClick", settingsTraffic(t));
  log("effort.relayStatus", codexStatus()?.entries);
  await shot(page, "codex-2-after-effort-change");
  n = readRequests().length; t = Date.now();
  await sendCodex(chat, "codex message C2");
  await sleep(14000);
  log("C2.request(after panel change)", mainTurns(n));
  check(out, "codex.openChat.effortReachesNextRequest", mainTurns(n).some((r) => r.effort === "high"), mainTurns(n));
  log("C2.rpc", settingsTraffic(t));
  log("C2.vendorFooter", await tail(chat, 120));
  log("C2.relayStatus", codexStatus()?.entries);

  // 2b. A second panel change (High -> Extra high) and one more message in the same chat.
  t = Date.now();
  await realClick(page, nexus, 'button[data-setting="effort"][data-value="xhigh"]'); await sleep(9000);
  log("effort2.rpc", settingsTraffic(t));
  n = readRequests().length; t = Date.now();
  await sendCodex(chat, "codex message C2b");
  await sleep(14000);
  log("C2b.request(after second change)", mainTurns(n));
  log("C2b.rpc", settingsTraffic(t));
  log("C2b.relayStatus", codexStatus()?.entries);

  // 3. A brand-new Codex chat.
  // (A second concurrent chat: the sidebar view, because a second "New Codex Agent" tab does not open here.)
  await palette(page, "Codex: Open Codex Sidebar", 6000);
  const chat2 = await freshFrame(page, "codex", [chat]); sidebarChat = chat2; await sleep(3000);
  n = readRequests().length; t = Date.now();
  await sendCodex(chat2, "codex message D1 in a new chat");
  await sleep(14000);
  log("D1.request(new chat)", mainTurns(n));
  check(out, "codex.newChat.firstTurnEffortFollowsPanel", mainTurns(n).some((r) => r.effort === "xhigh"), mainTurns(n));
  log("D1.rpc", settingsTraffic(t));
  log("D1.vendorFooter", await tail(chat2, 120));
  await shot(page, "codex-3-new-chat");

  // 4. Fast on, then a message in the open chat and in the new chat.
  t = Date.now();
  await realClick(page, nexus, 'button[data-setting="fast"]'); await sleep(3500);
  log("fast.confirm", await confirmState(nexus));
  { const placement = await fastCardPlacement(nexus); log("fast.cardPlacement", placement); check(out, "panel.fastCard.underFastSwitch", placement && placement.insideEffortSection && placement.followsFastRow && !placement.insideApprovals, placement); await shot(page, "codex-fast-card"); }
  if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); await sleep(7000); }
  log("fast.after", { state: await fastState(nexus), effects: (await effortState(nexus)).effortEffect.filter((x) => /Fast|Codex/.test(x)) });
  log("fast.rpcAfterClick", settingsTraffic(t));
  if (await nexus.locator('[data-setting="confirmFast"]').count()) { await realClick(page, nexus, '[data-setting="confirmFast"]'); await sleep(5000); log("fast.afterConfirmOpen", { rpc: settingsTraffic(t) }); }
  n = readRequests().length; t = Date.now();
  await sendCodex(chat, "codex message C3 after fast on");
  await sleep(14000);
  log("C3.request(open chat, after fast on)", mainTurns(n));
  check(out, "codex.openChat.fastReachesNextRequest", mainTurns(n).some((r) => r.tier === "priority"), mainTurns(n));
  log("C3.rpc", settingsTraffic(t));
  n = readRequests().length; t = Date.now();
  await sendCodex(chat2, "codex message D2 after fast on");
  await sleep(14000);
  log("D2.request(second chat, after fast on)", mainTurns(n));
  check(out, "codex.secondChat.fastReachesNextRequest", mainTurns(n).some((r) => r.tier === "priority"), mainTurns(n));
  log("D2.rpc", settingsTraffic(t));
  await shot(page, "codex-4-after-fast");

  // 5. Approval mode. Show the approval prompt under the current mode, then change the mode and repeat.
  const ap0 = await approvalState(nexus); log("approvals.before", ap0);
  t = Date.now();
  await sendCodex(chat, `RUNTOOL: Set-Content -Path '${OUTSIDE("before")}' -Value x`);
  await sleep(16000);
  log("P0.vendorTail(before change)", await tail(chat, 420));
  log("P0.approvalRequests", approvalRequests(t));
  log("P0.rpc", settingsTraffic(t));
  await shot(page, "codex-5-permission-before");
  t = Date.now();
  await realClick(page, nexus, 'button[data-setting="approvals"][data-value="full-auto"]'); await sleep(4000);
  log("approvals.afterClick", { state: await approvalState(nexus), confirm: await confirmState(nexus) });
  for (let i = 0; i < 3; i++) {
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { log(`approvals.card${i}`, await confirmState(nexus)); await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); await sleep(7000); }
    else if (await nexus.locator('button[data-setting="applyApprovals"]').count()) { await realClick(page, nexus, 'button[data-setting="applyApprovals"]'); await sleep(5000); }
    else { break; }
    log(`approvals.step${i}`, { state: await approvalState(nexus), files: files() });
  }
  log("approvals.rpcAfterChange", settingsTraffic(t));
  log("approvals.relayStatus", codexStatus());
  // Same open chat (the first prompt may still be waiting: answer it by sending a new message).
  t = Date.now(); n = readRequests().length;
  await sendCodex(chat2, `RUNTOOL: Set-Content -Path '${OUTSIDE("after-open")}' -Value x`);
  await sleep(16000);
  log("P1.vendorTail(open chat, after change)", await tail(chat2, 420));
  log("P1.approvalRequests", approvalRequests(t));
  log("P1.rpc", settingsTraffic(t));
  await shot(page, "codex-6-permission-after-open");
  // Brand-new chat after the change.
  // A new thread in the sidebar view (the command starts a fresh thread there).
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 5000); await sleep(3000);
  const chat3 = chat2; t = Date.now();
  await sendCodex(chat3, `RUNTOOL: Set-Content -Path '${OUTSIDE("fresh")}' -Value x`); await sleep(16000);
  log("P2.vendorTail(new chat, after change)", chat3 ? await tail(chat3, 420) : null);
  log("P2.approvalRequests", approvalRequests(t));
  log("P2.rpc", settingsTraffic(t));
  log("P2.fileCreated", { before: fs.existsSync(OUTSIDE("before")), afterOpen: fs.existsSync(OUTSIDE("after-open")), afterNew: fs.existsSync(OUTSIDE("fresh")) });
  check(out, "codex.approvals.beforeChangeBlocksOutsideWrite", !fs.existsSync(OUTSIDE("before")), out["P2.fileCreated"]);
  check(out, "codex.approvals.openChatAfterChangeAllowsOutsideWrite", fs.existsSync(OUTSIDE("after-open")), out["P2.fileCreated"]);
  check(out, "codex.approvals.newChatAfterChangeAllowsOutsideWrite", fs.existsSync(OUTSIDE("fresh")), out["P2.fileCreated"]);
  await shot(page, "codex-7-permission-after-new");
  log("panelText.final", await panelText(nexus, 2600));
}
