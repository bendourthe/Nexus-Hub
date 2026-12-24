// Owner acceptance: each check reads what the VENDOR CHAT UI SHOWS in a chat that is already open (the vendor's own DOM
// text, plus a screenshot), within seconds of a panel change and with no message sent. The model request the client
// sends next is recorded as secondary evidence only; it is never what decides PASS or FAIL.
//
//   1. Effort: the panel's global effort changes; both open chats show it at once; new chats show it too.
//   2. Fast: both open chats show Fast on, then off; new chats too.
//   3. Approval mode: both open chats and new chats show the new mode and behave with it.
//   4. Approval card: after a click the short warning card comes first and nothing says "Applying" until the person
//      approves; a cancel changes nothing.
import fs from "node:fs";
import path from "node:path";
import { RIG, HUB, sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, frames, freshFrame, sendClaude, sendCodex, acceptDialog, sessionStatuses } from "./drive.mjs";
import { instrument, spinnerDelay, effortState, fastState, approvalState, confirmState, cardAnatomy, realClick, panelText } from "./panel.mjs";
import { settingsTraffic, approvalRequests, tapClear } from "./tapread.mjs";
import { NEXUS_CHIP, unchanged } from "./chips.mjs";
import { claudeUi, codexUi, until, openCodexModelMenu, codexFastMenu, dismissCodexTour } from "./owner-lib.mjs";

export const WITHIN_MS = 5000;
const EXTRA_MS = 25000;
const OUTSIDE = (name) => path.join(RIG, `outside-${name}.txt`);
const WORKSPACE_FILE = (name) => path.join(RIG, "workspace", `rig-${name}.txt`);

/** What each vendor chat must read for a panel level. Codex has no Max: its row is recorded, never judged. */
export const EXPECT_EFFORT = {
  claude: { low: /^Low$/, medium: /^Medium$/, high: /^High$/, xhigh: /^Extra high$/, max: /^Max$/ },
  codex: { low: /^low$/, medium: /^medium$/, high: /^high$/, xhigh: /^xhigh$/ },
};
/** Panel approval value -> what each vendor chip must read. */
export const EXPECT_APPROVAL = {
  manual: { claude: /^Manual$/, codex: NEXUS_CHIP.manual },
  auto: { claude: /^Auto$/, codex: NEXUS_CHIP.auto },
  "full-auto": { claude: /^(Auto|Bypass permissions)$/, codex: NEXUS_CHIP["full-auto"] },
};
/** "Claude Code: New Session" opens (or reuses) the Claude view in the secondary side bar and starts an empty session there. The view is told from the chat tab by identity. */
async function startNewClaudeChat(ctx) {
  await palette(ctx.page, "Claude Code: New Session", 4500);
  const end = Date.now() + 15000; let found = null;
  while (!found && Date.now() < end) { found = (await frames(ctx.page)).claude.find((x) => x !== ctx.claude) ?? null; if (!found) { await sleep(500); } }
  if (found) { await sleep(1500); ctx.claudeSide = found; }
  return found;
}
/** "Claude Code: Open in New Tab" makes a brand-new webview (a new chat that has never seen a panel change). Read it, then close that tab. */
async function readNewClaudeTab(ctx) {
  await palette(ctx.page, "Claude Code: Open in New Tab", 4000);
  const known = [ctx.claude, ctx.claudeSide];
  const end = Date.now() + 15000; let found = null;
  while (!found && Date.now() < end) { found = (await frames(ctx.page)).claude.find((x) => !known.includes(x)) ?? null; if (!found) { await sleep(500); } }
  if (!found) { return null; }
  await sleep(2000);
  const ui = await claudeUi(found);
  await ctx.page.keyboard.press("Control+w"); await sleep(1500);
  return ui;
}
const claudeAsk = (t) => /Allow this/i.test(t);

const tailText = (frame, n = 300) => frame.evaluate((k) => document.body.innerText.slice(-k).replace(/\s+/g, " "), n);
const claudeMain = (since) => readRequests().slice(since).filter((r) => r.url.startsWith("/v1/messages") && r.body && Array.isArray(r.body.tools) && r.body.tools.length > 0).map((r) => ({ effort: r.body.output_config?.effort ?? null, speed: r.body.speed ?? null }));
const codexMain = (since) => readRequests().slice(since).filter((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna").map((r) => ({ effort: r.body.reasoning?.effort ?? null, tier: r.body.service_tier ?? null }));

/** Open the panel, the two ongoing chats (one message each) and park the Codex sidebar for new chats. */
export async function ownerSetup(page, out, prefix, options = {}) {
  const ctx = { prefix, page, out };
  await acceptDialog(page, /Trust folder/);
  await palette(page, "Nexus Hub: Open Settings");
  await acceptDialog(page, /Trust folder/);
  ctx.nexus = (await waitFrames(page, "nexus")).nexus; await instrument(ctx.nexus); await sleep(3000);
  if (await ctx.nexus.locator('button[data-setting="resolve"]').count()) { await realClick(page, ctx.nexus, 'button[data-setting="resolve"]'); await sleep(5000); }
  // After a window reload the vendors restore their old chats: close the editors and tell old views from the ones opened here by identity.
  if (options.afterReload) { await palette(page, "View: Close All Editors", 1500); await palette(page, "View: Close Secondary Side Bar", 1500); }
  const before = await frames(page);
  ctx.preexisting = { claude: before.claude, codex: before.codex };
  const awaitNew = async (kind, known) => { const end = Date.now() + 60000; while (Date.now() < end) { const f = (await frames(page))[kind].find((x) => !known.includes(x)); if (f) { return f; } await sleep(700); } throw new Error(`no new ${kind} webview`); };
  await palette(page, "Claude Code: Open in New Tab"); ctx.claude = await awaitNew("claude", before.claude); await acceptDialog(page, /Trust folder/); await sleep(1500);
  await palette(page, "New Codex Agent", 6000); ctx.codex = await awaitNew("codex", before.codex); await sleep(3000);
  out[`${prefix}.setup.codexTourClicks`] = await dismissCodexTour(ctx.codex);
  let n = readRequests().length;
  await sendClaude(ctx.claude, `message A1 ${prefix}`); await sleep(11000);
  out[`${prefix}.setup.claudeRequest`] = claudeMain(n);
  n = readRequests().length;
  await sendCodex(ctx.codex, `codex message C1 ${prefix}`); await sleep(13000);
  out[`${prefix}.setup.codexRequest`] = codexMain(n);
  ctx.usedClaude = [ctx.claude, ...before.claude]; ctx.usedCodex = [ctx.codex];
  ctx.quick = !!options.quick;
  return ctx;
}

/** The facts that decide where a missed change was lost: panel selection, saved preference, and each relay's request, acknowledgment and effective value. */
async function diagnose(ctx) {
  const prefs = (() => { try { return JSON.parse(fs.readFileSync(path.join(HUB, "preferences.json"), "utf8")); } catch { return null; } })();
  return {
    at: new Date().toISOString(),
    panel: await effortState(ctx.nexus).catch(() => null),
    notice: await ctx.nexus.evaluate(() => [...document.querySelectorAll(".notice, [role=status], [role=alert]")].map((n) => n.innerText.replace(/\s+/g, " ").trim()).filter(Boolean).join(" | ")).catch(() => null),
    preferences: prefs,
    relays: sessionStatuses().map((s) => ({ provider: s.provider, relay: s.relay, requested: s.requested, applied: s.applied, error: s.error, updatedAgoMs: Date.now() - (s.updatedAt ?? 0), entries: Object.values(s.entries ?? {}).map((e) => ({ requested: e.requested, acknowledged: e.acknowledged, effective: e.effective, manual: e.manual, stale: e.stale })) })),
  };
}

export async function ownerChecks(ctx) {
  const { page, out, prefix } = ctx;
  const id = (name) => `${prefix}.${name}`;
  const ck = (name, ok, detail) => check(out, id(name), ok, detail);
  const log = (k, v) => { out[id(k)] = v; console.log(`[owner:${prefix}]`, k, JSON.stringify(v).slice(0, 700)); };
  const shot = (name) => screenshot(page, `${prefix}-${name}`);
  // Some editors (Cursor: "Cursor is now Grok Build") raise a toast that covers a control; a person closes it, so does the gate.
  const clearToasts = async () => { for (const close of await page.locator(".notifications-toasts .codicon-notifications-clear, .notifications-toasts .codicon-close").all().catch(() => [])) { await close.click({ timeout: 1500 }).catch(() => undefined); } };
  const showPanel = async () => { await clearToasts(); await palette(page, "Nexus Hub: Open Settings", 1500); };
  // A click the panel page never received (the pointer was over something else) is a rig loss, not a Nexus one: it is
  // recorded as a failed check, the click is repeated once so the rest of the run still means something.
  const lostClicks = [];
  const clickPanel = async (selector) => {
    await instrument(ctx.nexus).catch(() => undefined);
    const count = () => ctx.nexus.evaluate(() => window.__rig.clicks.length).catch(() => -1);
    const before = await count();
    let ok = await realClick(page, ctx.nexus, selector); if (!ok) { throw new Error(`panel control not found: ${selector}`); }
    const at = Date.now(); await sleep(500);
    if (await count() === before) {
      lostClicks.push({ selector, ...realClick.last, state: await effortState(ctx.nexus).catch(() => null) });
      out[`rig.lostClicks`] = lostClicks;
      ok = await realClick(page, ctx.nexus, selector); if (!ok) { throw new Error(`panel control not found: ${selector}`); }
      return Date.now();
    }
    return at;
  };

  /** Sample the panel every `every` ms: is the card up, does anything say "Applying", does a pressed control show its spinner? */
  const sample = async (ms, every = 100) => {
    const rows = []; const end = Date.now() + ms;
    while (Date.now() < end) { rows.push(await ctx.nexus.evaluate(() => ({ card: !!document.querySelector(".confirm-dialog"), applying: /Applying/.test((document.getElementById("app") || document.body).innerText), loading: !!document.querySelector("[data-loading] .spinner"), t: Date.now() })).catch(() => ({ card: false, applying: false, loading: false, t: Date.now() }))); await sleep(every); }
    return rows;
  };

  // ---- the vendor chat windows that must be visible while the UI is read ------------------------------------------
  const openSidebar = async () => { await palette(page, "Codex: Open Codex Sidebar", 5000); };
  await openSidebar();
  // The Codex side-bar view may already exist (restored after a reload): it is then the one new chats start in.
  ctx.sidebar = ctx.preexisting.codex[0] ?? await freshFrame(page, "codex", ctx.usedCodex); ctx.usedCodex.push(ctx.sidebar);
  await dismissCodexTour(ctx.sidebar);
  await shot("0-layout");

  const readBoth = async () => ({ claude: await claudeUi(ctx.claude).catch(() => null), codex: await codexUi(ctx.codex).catch(() => null) });
  /** Judge one vendor UI value: PASS within WITHIN_MS of the click, with the eventual outcome kept for the diagnosis. */
  const judge = async (name, since, readUi, pick, expected) => {
    const first = await until(readUi, (v) => expected.test(pick(v) ?? ""), Math.max(0, WITHIN_MS - (Date.now() - since)), 200);
    // A miss is never retried away: keep what the panel, the saved preference and every relay record said at that moment.
    if (!first.ok) { out[`diag.${name}`] = await diagnose(ctx).catch((e) => String(e)); }
    const seen = first.ok ? first : await until(readUi, (v) => expected.test(pick(v) ?? ""), EXTRA_MS, 500);
    ck(name, first.ok, { shows: pick(first.value ?? {}) ?? null, wanted: String(expected), withinMs: first.ok ? Date.now() - since : null, eventuallyShows: seen.ok ? "yes (after the 5 s limit, no message sent)" : `never within ${EXTRA_MS / 1000} s more: ${pick(seen.value ?? {}) ?? null}` });
    return { ok: first.ok };
  };

  // ---- 1. EFFORT --------------------------------------------------------------------------------------------------
  await showPanel();
  let t = await clickPanel('button[data-setting="effort"][data-value="high"]'); await sleep(9000);
  log("baseline.panel", await effortState(ctx.nexus));
  log("baseline.ui", await readBoth());
  await shot("1-effort-baseline");
  const levels = ctx.quick ? ["medium", "xhigh"] : ["medium", "low", "high", "xhigh", "max"];
  for (const level of levels) {
    await showPanel();
    t = await clickPanel(`button[data-setting="effort"][data-value="${level}"]`);
    // A pressed control shows a spinner at once, before the engine answers.
    const spin = await ctx.nexus.evaluate(() => ({ loading: !!document.querySelector('[data-setting="effort"][data-loading] .spinner'), t: Date.now() })).catch(() => ({ loading: false, t: 0 }));
    if (level === levels[0] || level === "xhigh") { const inPage = await spinnerDelay(ctx.nexus); ck(`effort.${level}.spinnerAtClick`, inPage !== null && inPage <= 100, { msAfterClickEvent: inPage, drawnWhenRead: spin.loading, readMsAfterMouseUp: spin.t - t }); }
    const claudeExpected = EXPECT_EFFORT.claude[level], codexExpected = EXPECT_EFFORT.codex[level];
    await Promise.all([
      judge(`effort.open.${level}.claude`, t, () => claudeUi(ctx.claude), (v) => v.effort, claudeExpected),
      codexExpected ? judge(`effort.open.${level}.codex`, t, () => codexUi(ctx.codex), (v) => v.effortAttr, codexExpected) : Promise.resolve(log(`effort.open.${level}.codex`, { note: "Codex has no such level; shown only", shows: (await codexUi(ctx.codex)).model })),
    ]);
    await shot(`1-effort-open-${level}`);
    // New chats, read before any message is sent.
    const sinceNew = Date.now();
    const fresh = await startNewClaudeChat(ctx);
    if (fresh) {
      await sleep(1500);
      const ui = await claudeUi(fresh);
      ck(`effort.new.${level}.claude`, claudeExpected.test(ui.effort ?? ""), { shows: ui.effort, wanted: String(claudeExpected) });
      await shot(`1-effort-new-claude-${level}`);
    } else { ck(`effort.new.${level}.claude`, false, "no new Claude chat opened"); }
    { const tabUi = await readNewClaudeTab(ctx); ck(`effort.newTab.${level}.claude`, !!tabUi && claudeExpected.test(tabUi.effort ?? ""), { shows: tabUi?.effort ?? null, wanted: String(claudeExpected), note: "a brand-new Claude Code tab" }); if (!(await claudeUi(ctx.claude).catch(() => null))) { log("warning.openChatLostAfterTab", true); } }
    if (codexExpected) {
      await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
      const ui = await codexUi(ctx.sidebar);
      ck(`effort.new.${level}.codex`, codexExpected.test(ui.effortAttr ?? ""), { shows: ui.effortAttr, label: ui.model, wanted: String(codexExpected) });
      await shot(`1-effort-new-codex-${level}`);
    }
    void sinceNew;
  }
  // Secondary evidence: what the open chats send next.
  let n = readRequests().length;
  await sendClaude(ctx.claude, `message A2 ${prefix}`); await sleep(11000);
  log("effort.secondary.claudeRequest", { lastLevel: "max", requests: claudeMain(n) });
  n = readRequests().length;
  await sendCodex(ctx.codex, `codex message C2 ${prefix}`); await sleep(13000);
  log("effort.secondary.codexRequest", { lastLevel: "max (Codex has no Max)", requests: codexMain(n) });

  // ---- 2. FAST ----------------------------------------------------------------------------------------------------
  await showPanel();
  await clickPanel('button[data-setting="effort"][data-value="medium"]'); await sleep(8000);
  const fastRead = async () => ({ claude: await claudeUi(ctx.claude), codex: await codexUi(ctx.codex) });
  log("fast.baseline", await fastRead());
  for (const want of ["on", "off"]) {
    await showPanel();
    const panel = await fastState(ctx.nexus);
    if ((panel?.checked === "true") === (want === "on")) { log(`fast.${want}.skipped`, "panel already there"); continue; }
    const fastClicked = await clickPanel('button[data-setting="fast"]');
    const fastEarly = await sample(2000, 100);
    const card = await confirmState(ctx.nexus); log(`fast.${want}.card`, card);
    const fastFirst = fastEarly[0];
    const fastInPage = await spinnerDelay(ctx.nexus);
    ck(`fast.${want}.spinnerOrCardAtClick`, fastInPage !== null && fastInPage <= 100, { msAfterClickEvent: fastInPage, firstSample: fastFirst ? { loading: fastFirst.loading, card: fastFirst.card, readMsAfterMouseUp: fastFirst.t - fastClicked } : null });
    if (want === "on") {
      ck("fast.on.cardFirstNoApplying", fastEarly.some((r) => r.card) && !fastEarly.some((r) => r.applying), { cardSeen: fastEarly.some((r) => r.card), applying: fastEarly.some((r) => r.applying) });
      const anatomy = await cardAnatomy(ctx.nexus); log("fast.on.cardAnatomy", anatomy); await shot("2-fast-card");
      ck("fast.on.cardIsRated", !!anatomy && anatomy.extras === 0 && anatomy.rows.length === 2 && anatomy.rows.every((r) => r.drawn === 5 && r.filled >= 1) && anatomy.words <= 35 && anatomy.buttons.join() === "Cancel,Turn on", anatomy);
    }
    if (want === "on" || card) {
      if (await ctx.nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, ctx.nexus, ".confirm-dialog button.confirm-primary"); }
    }
    // The card must not come back after it was approved (a queued second press asked again).
    const fastApproved = Date.now();
    const fastLate = await sample(7000, 250);
    ck(`fast.${want}.cardDoesNotReappear`, !fastLate.some((r) => r.t - fastApproved > 1000 && r.card), { cardSeenAfterApprove: fastLate.filter((r) => r.t - fastApproved > 1000 && r.card).length, closedWithinMs: (() => { const gone = fastLate.find((r) => !r.card); return gone ? gone.t - fastApproved : null; })() });
    t = Date.now();
    const claudeFast = (v) => (v.fastSign.length ? "on" : "off"), codexFast = (v) => (v.checked === "true" ? "on" : "off");
    await clearToasts();
    await openCodexModelMenu(ctx.codex);
    try {
      await Promise.all([
        judge(`fast.open.${want}.claude`, t, () => claudeUi(ctx.claude), claudeFast, new RegExp(`^${want}$`)),
        judge(`fast.open.${want}.codex`, t, () => codexFastMenu(ctx.codex), codexFast, new RegExp(`^${want}$`)),
      ]);
      await shot(`2-fast-open-${want}-codex-menu`);
    } finally { await page.keyboard.press("Escape"); await sleep(400); }
    log(`fast.${want}.panel`, await fastState(ctx.nexus));
    await shot(`2-fast-open-${want}`);
    const fresh = await startNewClaudeChat(ctx);
    if (fresh) { await sleep(1500); const ui = await claudeUi(fresh); ck(`fast.new.${want}.claude`, claudeFast(ui) === want, { fastSign: ui.fastSign }); }
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
    await clearToasts(); await openCodexModelMenu(ctx.sidebar); const cmenu = await codexFastMenu(ctx.sidebar); await page.keyboard.press("Escape"); await sleep(400);
    ck(`fast.new.${want}.codex`, codexFast(cmenu) === want, cmenu);
    await shot(`2-fast-new-${want}`);
    // Where the vendor does show it: after the next turn of the open chat (its own `result` message carries the state).
    n = readRequests().length; await sendClaude(ctx.claude, `message A3-${want} ${prefix}`); await sleep(9000);
    const afterTurn = await claudeUi(ctx.claude);
    log(`fast.${want}.claudeAfterNextMessage`, { fastSign: afterTurn.fastSign, request: claudeMain(n) });
    ck(`fast.open.${want}.claude.afterNextMessage`, claudeFast(afterTurn) === want, { fastSign: afterTurn.fastSign, request: claudeMain(n) });
    await shot(`2-fast-open-${want}-after-message`);
  }
  n = readRequests().length; await sendClaude(ctx.claude, `message A3 ${prefix}`); await sleep(9000);
  log("fast.secondary.claudeRequest", claudeMain(n));

  // ---- 3 and 4. APPROVAL MODE AND ITS CARD ------------------------------------------------------------------------
  const readModes = async () => ({ claude: (await claudeUi(ctx.claude)).mode, codex: (await codexUi(ctx.codex)).permission });
  log("approval.baseline", { ui: await readModes(), panel: await approvalState(ctx.nexus) });
  /** Sample the panel every 100 ms: is the card up, does a radio say "Applying"? */

  const steps = ctx.quick ? ["full-auto", "manual"] : ["auto", "full-auto", "manual", "auto", "manual"];
  for (const [index, mode] of steps.entries()) {
    const tag = `${index + 1}-${mode}`;
    await showPanel();
    const before = await approvalState(ctx.nexus), uiBefore = await readModes();
    const clicked = await clickPanel(`button[data-setting="approvals"][data-value="${mode}"]`);
    const early = await sample(2500);
    // The first thing a person sees after a click: a spinner on the control, or already the card. Never "Applying" before the approval.
    const approvalInPage = await spinnerDelay(ctx.nexus);
    ck(`approval.${tag}.spinnerOrCardAtClick`, approvalInPage !== null && approvalInPage <= 100, { msAfterClickEvent: approvalInPage, firstSample: early[0] ? { loading: early[0].loading, card: early[0].card, readMsAfterMouseUp: early[0].t - clicked } : null });
    const firstEarly = early.find((r) => r.applying), lastEarly = [...early].reverse().find((r) => r.applying);
    log(`approval.${tag}.applyingBeforeApproveDetail`, firstEarly ? { firstMsAfterClick: firstEarly.t - clicked, cardUpThen: firstEarly.card, lastMsAfterClick: lastEarly.t - clicked, cardUpAtLast: lastEarly.card } : null);
    const card = await confirmState(ctx.nexus);
    const cardText = await ctx.nexus.evaluate(() => document.querySelector(".confirm-dialog")?.innerText.replace(/\s+/g, " ").trim() ?? null).catch(() => null);
    const visible = await ctx.nexus.evaluate(() => { const d = document.querySelector(".confirm-dialog"); if (!d) { return null; } return [...d.children].filter((c) => c.tagName !== "DETAILS" && !c.classList.contains("confirm-actions")).map((c) => c.innerText.replace(/\s+/g, " ").trim()).join(" "); }).catch(() => null);
    log(`approval.${tag}.card`, { text: cardText, visibleText: visible, words: visible ? visible.split(/\s+/).length : null, buttons: card?.buttons });
    await shot(`3-approval-${tag}-card`);
    const applyingBeforeApprove = early.some((r) => r.applying);
    if (card) {
      ck(`approval.${tag}.cardFirstNoApplying`, !applyingBeforeApprove && early.some((r) => r.card), { cardSeen: early.some((r) => r.card), applyingBeforeApprove });
      const anatomy = await cardAnatomy(ctx.nexus); log(`approval.${tag}.cardAnatomy`, anatomy);
      ck(`approval.${tag}.cardIsShort`, !!visible && visible.split(/\s+/).length <= 35, { words: visible ? visible.split(/\s+/).length : null, text: visible });
      ck(`approval.${tag}.cardIsRated`, !!anatomy && anatomy.extras === 0 && anatomy.rows.map((r) => r.label).join() === "Speed,Automation,Risk" && anatomy.rows.every((r) => r.drawn === 5 && r.filled >= 1 && !!r.note) && anatomy.buttons.join() === "Cancel,Apply", anatomy);
      // A cancel must change nothing: do it once, on the first looser step.
      if (index === 0) {
        const cancel = ctx.nexus.locator(".confirm-dialog button").filter({ hasText: /^Cancel$/ }).first();
        await cancel.click();
        const atOnce = await approvalState(ctx.nexus);
        ck("approval.cancelRestoresRadioAtOnce", atOnce.selected === before.selected && !atOnce.hasConfirmDialog, { selected: atOnce.selected, wasBefore: before.selected, cardStillUp: atOnce.hasConfirmDialog });
        await sleep(2500);
        const afterCancel = await approvalState(ctx.nexus), uiAfter = await readModes();
        log("approval.cancel", { panel: afterCancel, ui: uiAfter, before: before.selected });
        ck("approval.cancelChangesNothing", afterCancel.selected === before.selected && unchanged(uiBefore, uiAfter) && !afterCancel.hasConfirmDialog, { panelSelected: afterCancel.selected, panelWas: before.selected, ui: uiAfter, uiBefore });
        await showPanel(); await clickPanel(`button[data-setting="approvals"][data-value="${mode}"]`); await sleep(1500);
      }
      const approvedAt = Date.now();
      await realClick(page, ctx.nexus, ".confirm-dialog button.confirm-primary");
      const after = await sample(9000);
      const firstApplying = after.find((r) => r.applying);
      log(`approval.${tag}.afterApprove`, { applyingSeenAfterMs: firstApplying ? firstApplying.t - approvedAt : null, applyingGoneAfterMs: (() => { const last = [...after].reverse().find((r) => r.applying); return last ? last.t - approvedAt : null; })(), cardStillUp: after[after.length - 1].card });
      ck(`approval.${tag}.applyingAfterApprove`, !!firstApplying && firstApplying.t - approvedAt < 3000, { applyingSeenAfterMs: firstApplying ? firstApplying.t - approvedAt : null });
      ck(`approval.${tag}.cardDoesNotReappear`, !after.some((r) => r.t - approvedAt > 700 && r.card), { cardSeenAgain: after.filter((r) => r.t - approvedAt > 700 && r.card).length });
      ck(`approval.${tag}.applyingOnlyAfterApprove`, !applyingBeforeApprove, { applyingBeforeApprove, applyingSeenAfterMs: firstApplying ? firstApplying.t - approvedAt : null });
    } else {
      log(`approval.${tag}.noCard`, "no warning card for this change");
      await sleep(7000);
    }
    t = clicked;
    const exp = EXPECT_APPROVAL[mode];
    await Promise.all([
      judge(`approval.open.${tag}.claude`, Date.now() - 1000, () => claudeUi(ctx.claude), (v) => v.mode, exp.claude),
      judge(`approval.open.${tag}.codex`, Date.now() - 1000, () => codexUi(ctx.codex), (v) => v.permission, exp.codex),
    ]);
    await shot(`3-approval-open-${tag}`);
    const fresh = await startNewClaudeChat(ctx);
    if (fresh) { await sleep(1500); const ui = await claudeUi(fresh); ck(`approval.new.${tag}.claude`, exp.claude.test(ui.mode ?? ""), { shows: ui.mode, wanted: String(exp.claude) }); }
    { const tabUi = await readNewClaudeTab(ctx); ck(`approval.newTab.${tag}.claude`, !!tabUi && exp.claude.test(tabUi.mode ?? ""), { shows: tabUi?.mode ?? null, wanted: String(exp.claude), note: "a brand-new Claude Code tab" }); }
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
    const cui = await codexUi(ctx.sidebar); ck(`approval.new.${tag}.codex`, exp.codex.test(cui.permission ?? ""), { shows: cui.permission, wanted: String(exp.codex) });
    await shot(`3-approval-new-${tag}`);

    // Behavior: a command that needs a decision prompts under Manual and runs without a prompt under Fully automated.
    if (mode === "full-auto" || (mode === "manual" && steps[index - 1] === "full-auto")) {
      const name = `${prefix}-${mode}-${index}`;
      // Claude Code: a Bash command in the open chat.
      n = readRequests().length;
      await sendClaude(ctx.claude, `RUNTOOL: touch rig-${name}.txt`); await sleep(9000);
      const text = await tailText(ctx.claude, 700); const prompted = claudeAsk(text), ran = fs.existsSync(WORKSPACE_FILE(name));
      log(`behavior.${tag}.claude`, { prompted, ran, tail: text.slice(-220) });
      ck(`behavior.${tag}.claude`, mode === "manual" ? prompted && !ran : ran && !prompted, { prompted, ran });
      if (prompted) { await sendClaude(ctx.claude, "message A9 after prompt"); await sleep(3000); }
      // Codex: a command that asks to run outside the sandbox.
      tapClear(); const since = Date.now();
      // Under Full access an escalation request is refused by Codex itself, so only Manual asks for one; Full access just writes outside the workspace.
      await sendCodex(ctx.codex, `${mode === "manual" ? "RUNTOOL-ESCALATE" : "RUNTOOL"}: Set-Content -Path '${OUTSIDE(name)}' -Value x`); await sleep(15000);
      const asks = approvalRequests(since), tail = await tailText(ctx.codex, 500), ran2 = fs.existsSync(OUTSIDE(name));
      log(`behavior.${tag}.codex`, { approvalRequests: asks.length, ran: ran2, tail: tail.slice(-240), rpc: settingsTraffic(since).slice(-6) });
      ck(`behavior.${tag}.codex`, mode === "manual" ? asks.length > 0 && !ran2 : ran2 && asks.length === 0, { approvalRequests: asks.length, ran: ran2 });
      await shot(`3-approval-behavior-${tag}`);
      if (asks.length) { // let the pending request go away so later checks start clean
        await palette(page, "Codex: Open Codex Sidebar", 1000); await ctx.codex.locator("button").filter({ hasText: /^(Deny|No|Cancel|Reject)/ }).first().click({ timeout: 3000 }).catch(() => undefined);
      }
    }
  }
  log("panel.final", await panelText(ctx.nexus, 1500));
  ck("rig.noLostPanelClicks", lostClicks.length === 0, lostClicks);
  void tailText;
}
