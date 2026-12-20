// Claude Code scenario: does a panel change reach an already-open chat, a new chat, and approvals?
import fs from "node:fs";
import path from "node:path";
import { RIG, HUB, CLAUDE_DIR, sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, frames, sendClaude, clickDialog, sessionStatuses } from "./drive.mjs";
import { instrument, rigStats, effortState, fastState, approvalState, confirmState, fastCardPlacement, forbiddenPanelText, realClick, panelText } from "./panel.mjs";

const shot = async (page, name) => screenshot(page, name);
/** Poll the vendor footer until it matches, up to `ms`; returns the last footer text. */
const waitFooter = async (f, pattern, ms = 12000) => { const end = Date.now() + ms; let text = ""; do { text = await vendorFooter(f); if (pattern.test(text)) { return text; } await sleep(500); } while (Date.now() < end); return text; };
const mainTurns = (since) => readRequests().slice(since).filter((r) => r.url.startsWith("/v1/messages") && r.body && Array.isArray(r.body.tools) && r.body.tools.length > 0);
const fieldsOf = (r) => ({ model: r.body.model, effort: r.body.output_config?.effort, thinking: r.body.thinking?.type, speed: r.body.speed, tier: r.body.service_tier, msgs: r.body.messages.length });
const claudeStatus = () => sessionStatuses().filter((s) => s.provider === "claude" && s.sessions > 0).sort((a, b) => b.updatedAt - a.updatedAt)[0];
const vendorFooter = (f) => f.evaluate(() => document.body.innerText.slice(-170).replace(/\s+/g, " "));
const readJson = (p) => { try { return JSON.parse(fs.readFileSync(p, "utf8")); } catch { return null; } };
const files = () => ({ preferences: readJson(path.join(HUB, "preferences.json")), approvals: readJson(path.join(HUB, "approvals.json")), live: readJson(path.join(HUB, "live-approvals.json")), claudeSettings: readJson(path.join(CLAUDE_DIR, "settings.json")), sessionDefaults: readJson(path.join(HUB, "session-defaults.json")) });
/** Does the vendor chat show a permission prompt (and what does it say)? */
const permissionPrompt = (f) => f.evaluate(() => { const t = document.body.innerText; const tail = t.slice(-700); const m = /Allow this[\s\S]{0,120}/i.exec(tail); return { prompting: !!m, snippet: m ? m[0].replace(/\s+/g, " ") : null, tail: tail.replace(/\s+/g, " ").slice(-260) }; });

export async function claudeScenario(page, out) {
  const log = (k, v) => { out[k] = v; console.log("[claude]", k, JSON.stringify(v).slice(0, 900)); };
  await palette(page, "Nexus Hub: Open Settings");
  let fr = await waitFrames(page, "nexus"); const nexus = fr.nexus; await instrument(nexus);
  await sleep(3000);
  log("files.initial", files());
  // Bring the panel to the owner's baseline: global effort High, written by the panel itself.
  if (await nexus.locator('button[data-setting="effort"][data-value="high"][aria-checked="false"]').count()) { await realClick(page, nexus, 'button[data-setting="effort"][data-value="high"]'); await sleep(7000); }
  if (await nexus.locator('button[data-setting="resolve"]').count()) { await realClick(page, nexus, 'button[data-setting="resolve"]'); await sleep(6000); }
  log("files.baseline", files());
  await palette(page, "Claude Code: Open in New Tab");
  fr = await waitFrames(page, "claude"); const chat = fr.claude[0];
  await sleep(2500); await clickDialog(page, /Trust folder/); await sleep(1500);

  // 1. First message in chat A.
  let n = readRequests().length;
  await sendClaude(chat, "message A1");
  await sleep(12000);
  log("A1.request", mainTurns(n).map(fieldsOf));
  log("A1.vendorFooter", await vendorFooter(chat));
  log("A1.relayStatus", claudeStatus()?.entries);
  log("A1.panelEffort", await effortState(nexus));
  check(out, "claude.firstRequest.followsPanel", mainTurns(n).some((r) => r.body.output_config?.effort === "high"), mainTurns(n).map(fieldsOf));
  await shot(page, "claude-1-after-first-message");
  { const bad = await forbiddenPanelText(nexus); check(out, "panel.noStatusEssaysOrManualSteps", bad.length === 0, bad); await shot(page, "panel-clean"); }

  // 2. Change effort in the panel (real click) to a value that differs from what the chat shows.
  const before = await effortState(nexus);
  const targetEffort = before.selected === "low" ? "medium" : "low";
  const t0 = Date.now();
  await realClick(page, nexus, `button[data-setting="effort"][data-value="${targetEffort}"]`);
  await sleep(9000);
  log("effort.clicked", { targetEffort, panel: await effortState(nexus), files: files() });
  log("effort.relayStatus", claudeStatus()?.entries);
  log("effort.vendorFooter", await waitFooter(chat, new RegExp(targetEffort === "low" ? "\\blow\\b" : targetEffort, "i")));
  check(out, "claude.label.redraws", new RegExp(targetEffort === "low" ? "\\blow\\b" : targetEffort, "i").test(out["effort.vendorFooter"]), out["effort.vendorFooter"]);
  await shot(page, "claude-2-after-effort-change");

  // 3. Next message in the SAME open chat.
  n = readRequests().length;
  await sendClaude(chat, "message A2");
  await sleep(12000);
  log("A2.request(after panel change)", mainTurns(n).map(fieldsOf));
  check(out, "claude.openChat.effortReachesNextRequest", mainTurns(n).some((r) => r.body.output_config?.effort === targetEffort), mainTurns(n).map(fieldsOf));
  log("A2.vendorFooter", await vendorFooter(chat));
  log("A2.relayStatus", claudeStatus()?.entries);
  log("A2.panelEffort", await effortState(nexus));

  // 4. Fast on (Claude Code speed).
  await realClick(page, nexus, 'button[data-setting="fast"]');
  await sleep(4000);
  log("fast.state", await fastState(nexus));
  log("fast.confirm", await confirmState(nexus));
  const placement = await fastCardPlacement(nexus); log("fast.cardPlacement", placement);
  check(out, "panel.fastCard.underFastSwitch", placement && placement.insideEffortSection && placement.followsFastRow && !placement.insideApprovals, placement);
  await shot(page, "claude-3-fast-clicked");
  if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); await sleep(6000); }
  log("fast.afterConfirm", { state: await fastState(nexus), files: files(), effects: (await effortState(nexus)).effortEffect });
  n = readRequests().length;
  await sendClaude(chat, "message A3 after fast on");
  await sleep(12000);
  log("A3.request(after fast on)", mainTurns(n).map(fieldsOf));
  log("A3.relayStatus", claudeStatus()?.entries);
  check(out, "claude.openChat.fastReachesNextRequest", mainTurns(n).some((r) => r.body.speed === "fast"), mainTurns(n).map(fieldsOf));
  log("A3.vendorFooter", await vendorFooter(chat));
  await shot(page, "claude-3b-after-fast-message");

  // 5. Approval mode. First prove a permission prompt appears in the current mode, then change the mode in the panel.
  const ap0 = await approvalState(nexus); log("approvals.before", ap0);
  n = readRequests().length;
  await sendClaude(chat, "RUNTOOL: touch rig-before.txt");
  await sleep(10000);
  log("P0.prompt(before change)", await permissionPrompt(chat));
  await shot(page, "claude-4-permission-before");
  await palette(page, "Claude Code: Focus Input", 800); await page.keyboard.press("Escape"); await sleep(1500);
  const target = "full-auto";
  // A click is lost while the panel is busy or re-rendering: retry like a person would, and count the attempts.
  let attempts = 0;
  for (; attempts < 6; attempts++) {
    await realClick(page, nexus, `button[data-setting="approvals"][data-value="${target}"]`);
    await sleep(3000);
    if (await nexus.locator(".confirm-dialog").count()) { break; }
  }
  log("approvals.clickAttempts", attempts + 1);
  check(out, "panel.approvalsClick.firstAttempt", attempts === 0, attempts + 1);
  log("approvals.afterClick", { target, state: await approvalState(nexus), confirm: await confirmState(nexus) });
  await shot(page, "claude-5-approval-clicked");
  for (let i = 0; i < 3; i++) {
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { log(`approvals.card${i}`, await confirmState(nexus)); await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); await sleep(6000); }
    else if (await nexus.locator('button[data-setting="applyApprovals"]').count()) { await realClick(page, nexus, 'button[data-setting="applyApprovals"]'); await sleep(4000); }
    else { break; }
    log(`approvals.step${i}`, { state: await approvalState(nexus), files: files() });
  }
  log("approvals.relayStatus", claudeStatus());
  n = readRequests().length;
  await sendClaude(chat, "RUNTOOL: touch rig-after.txt");
  await sleep(10000);
  log("P1.prompt(after change)", await permissionPrompt(chat));
  log("P1.vendorFooter", await vendorFooter(chat));
  await shot(page, "claude-6-permission-after");
  log("P1.fileCreated", { before: fs.existsSync(path.join(RIG, "workspace", "rig-before.txt")), after: fs.existsSync(path.join(RIG, "workspace", "rig-after.txt")) });
  check(out, "claude.approvals.beforeChangePrompts", out["P0.prompt(before change)"].prompting, out["P0.prompt(before change)"]);
  check(out, "claude.approvals.openChatAfterChangeRunsWithoutPrompt", !out["P1.prompt(after change)"].prompting && fs.existsSync(path.join(RIG, "workspace", "rig-after.txt")), out["P1.fileCreated"]);

  // 6. New chat B in a fresh session.
  await palette(page, "Claude Code: New Session", 5000);
  await sleep(4000);
  fr = await frames(page); const chat2 = fr.claude[fr.claude.length - 1];
  n = readRequests().length;
  await sendClaude(chat2, "message B1 in a new chat");
  await sleep(14000);
  log("B1.request(new chat)", mainTurns(n).map(fieldsOf));
  log("B1.vendorFooter", await vendorFooter(chat2));
  log("B1.relayStatus", claudeStatus()?.entries);
  check(out, "claude.newChat.effortAndFastFromFirstRequest", mainTurns(n).some((r) => r.body.output_config?.effort === targetEffort && r.body.speed === "fast"), mainTurns(n).map(fieldsOf));
  await shot(page, "claude-7-new-chat");
  n = readRequests().length;
  await sendClaude(chat2, "RUNTOOL: touch rig-newchat.txt");
  await sleep(10000);
  log("P2.prompt(new chat)", await permissionPrompt(chat2));
  check(out, "claude.approvals.newChatRunsWithoutPrompt", !out["P2.prompt(new chat)"].prompting && fs.existsSync(path.join(RIG, "workspace", "rig-newchat.txt")), out["P2.prompt(new chat)"]);
  await shot(page, "claude-8-new-chat-tool");
  log("panelText.final", (await panelText(nexus, 2600)));
  log("rig.stats", await rigStats(nexus).then((s) => ({ renders: s.renders.length, mutations: s.mutations, detachedClicks: s.detachedClicks, renderTimes: s.renders.map((x) => x - t0) })));
}
