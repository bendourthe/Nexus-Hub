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
import { RIG, HUB, CLAUDE_DIR, sleep, readRequests, check, limit, screenshot } from "./lib.mjs";
import { palette, waitFrames, frames, freshFrame, sendClaude, sendCodex, acceptDialog, sessionStatuses } from "./drive.mjs";
import { instrument, spinnerDelay, effortState, fastState, approvalState, confirmState, cardAnatomy, realClick, panelText } from "./panel.mjs";
import { settingsTraffic, approvalRequests, tapClear } from "./tapread.mjs";
import { NEXUS_CHIP, unchanged } from "./chips.mjs";
import { claudeUi, codexUi, until, openCodexModelMenu, codexFastMenu, dismissCodexTour, rigProcesses } from "./owner-lib.mjs";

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
/** Every claude.exe of the rig. A "new chat" that started none of its own reused an old process: what it shows proves nothing. */
const claudePids = () => rigProcesses().filter((p) => /^claude\.exe$/i.test(p.name)).map((p) => p.pid);
function checkNewProcess(ctx, what, before) {
  const started = claudePids().filter((pid) => !before.includes(pid));
  check(ctx.out, `${ctx.prefix}.setup.newClaudeProcess.${what}`, started.length > 0, { started, note: "SETUP problem when none: the new chat check after it would read a reused chat" });
}
async function startNewClaudeChat(ctx, what) {
  // The vendor lists "New Session" in the palette only while its side view is visible; without this step the palette runs "Focus on Claude Code View".
  await palette(ctx.page, "Claude Code: Focus on Claude Code View", 2000);
  const before = claudePids();
  await palette(ctx.page, "Claude Code: New Session", 4500);
  const end = Date.now() + 15000; let found = null;
  while (!found && Date.now() < end) { found = (await frames(ctx.page)).claude.find((x) => x !== ctx.claude) ?? null; if (!found) { await sleep(500); } }
  if (found) { await sleep(1500); ctx.claudeSide = found; }
  checkNewProcess(ctx, what, before);
  return found;
}
/** "Claude Code: Open in New Tab" makes a brand-new webview (a new chat that has never seen a panel change). Read it, then close that tab. */
async function readNewClaudeTab(ctx, what) {
  const before = claudePids();
  await palette(ctx.page, "Claude Code: Open in New Tab", 4000);
  const known = [ctx.claude, ctx.claudeSide];
  const end = Date.now() + 15000; let found = null;
  while (!found && Date.now() < end) { found = (await frames(ctx.page)).claude.find((x) => !known.includes(x)) ?? null; if (!found) { await sleep(500); } }
  if (!found) { return null; }
  await sleep(2000);
  const ui = await claudeUi(found);
  checkNewProcess(ctx, what, before);
  await ctx.page.keyboard.press("Control+w"); await sleep(1500);
  return ui;
}
const claudeAsk = (t) => /Allow this/i.test(t);

// ---- Fast in a new Claude Code chat -------------------------------------------------------------------------------
const fastLines = (frame, pattern) => frame.evaluate((source) => document.body.innerText.split("\n").map((x) => x.trim()).filter((x) => new RegExp(source, "i").test(x)), pattern.source).catch(() => []);
// The page is read only for printed result lines: a bare "/fast" on a new chat's page can be an older chat's title in the list.
const FAST_PRINTED = /Fast mode (ON|OFF)/;
/** The /fast commands of the test chat holding `marker` (before that message, or in the whole chat), and the result lines, from the rig's own transcript. */
function fastRecord(marker, whole = false) {
  const root = path.join(RIG, "home", ".claude", "projects");
  const files = (fs.existsSync(root) ? fs.readdirSync(root) : []).flatMap((d) => fs.readdirSync(path.join(root, d)).filter((f) => f.endsWith(".jsonl")).map((f) => path.join(root, d, f))).sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);
  const text = (r) => typeof r.message?.content === "string" ? r.message.content : JSON.stringify(r.message?.content ?? "");
  for (const file of files) {
    const rows = fs.readFileSync(file, "utf8").split("\n").flatMap((line) => { try { return [JSON.parse(line)]; } catch { return []; } });
    const at = rows.findIndex((r) => r.type === "user" && text(r).includes(marker));
    if (at < 0) { continue; }
    const seen = whole ? rows : rows.slice(0, at);
    return {
      found: true,
      commands: seen.filter((r) => r.type === "user" && text(r).includes("<command-name>/fast</command-name>")).map((r) => /<command-args>([^<]*)/.exec(text(r))?.[1] ?? ""),
      printed: seen.filter((r) => r.type === "system" && r.subtype === "local_command").map((r) => String(r.content).replace(/<\/?local-command-stdout>/g, "")).filter((x) => FAST_PRINTED.test(x)),
    };
  }
  return { found: false, commands: [], printed: [] };
}
/** Collect the `fast_mode_state` of every result the chat view receives: the relay repeats `/fast on` only when the first one still said "off". */
const watchFastState = (frame) => frame.evaluate(() => {
  if (window.__fastStates) { return; }
  window.__fastStates = [];
  window.addEventListener("message", (e) => { if (e.origin !== window.origin) { return; } const s = JSON.stringify(e.data) ?? ""; const state = /"type":"result"/.test(s) && !s.includes('"stream_event"') ? /"fast_mode_state":"(on|off)"/.exec(s) : null; if (state) { window.__fastStates.push(state[1]); } }, true);
}).catch(() => undefined);
const fastStates = (frame) => frame.evaluate(() => window.__fastStates ?? null).catch(() => null);
/** One `/fast on` and its line; a second one only when the first changed the model and its result still said "off". Never `/fast off`. */
const commandsAllowed = (r, states) => r.found && r.commands.every((c) => c === "on") && r.printed.length === r.commands.length
  && (r.commands.length === 1 || (r.commands.length === 2 && /model set to/.test(r.printed[0]) && states?.[0] === "off"));
/** The start model of new chats, in the rig's own Claude settings; returns the value it replaced. */
function setStartModel(model) {
  const file = path.join(CLAUDE_DIR, "settings.json"), settings = JSON.parse(fs.readFileSync(file, "utf8")), was = settings.model;
  fs.writeFileSync(file, JSON.stringify({ ...settings, model }, null, 2));
  return was;
}
/** Open a new chat (editor tab or the side view's New Session) and watch its Fast sign from the moment the command ran, before any message. */
async function openTimedChat(ctx, kind, what) {
  const known = (await frames(ctx.page)).claude;
  if (kind === "side") { await palette(ctx.page, "Claude Code: Focus on Claude Code View", 2000); }
  const before = claudePids();
  await palette(ctx.page, kind === "side" ? "Claude Code: New Session" : "Claude Code: Open in New Tab", 100);
  const t0 = Date.now(); let frame = null, signMs = null, signAt5 = false;
  while (Date.now() - t0 < 5000) {
    frame = (await frames(ctx.page)).claude.find((x) => (kind === "side" ? x !== ctx.claude : !known.includes(x))) ?? frame;
    if (frame) { await watchFastState(frame); signAt5 = ((await claudeUi(frame).catch(() => null))?.fastSign.length ?? 0) > 0; if (signAt5 && signMs === null) { signMs = Date.now() - t0; } }
    await sleep(frame ? 250 : 50);
  }
  await sleep(3000);
  if (frame && kind === "side") { ctx.claudeSide = frame; }
  checkNewProcess(ctx, what, before);
  return { frame, signMs, signAt5 };
}
/** Two messages, each with the speed of its model request. */
async function twoSpeeds(frame, text) {
  const speeds = [];
  for (const i of [1, 2]) { const n = readRequests().length; await sendClaude(frame, `${text} m${i}`); await sleep(9000); speeds.push(claudeMain(n).map((r) => r.speed)); }
  return speeds;
}
const FAST_MODEL = "claude-opus-5-5";
/** A new chat, tab and side view: with Fast on the sign shows before any message with exactly one line; with Fast off there is neither. */
async function fastNewChats(ctx, want, ck, log) {
  // With Fast on, two more tabs: one starts on the model Fast needs (no switch, so exactly one command), one on another model.
  const cases = [["side", "new", null], ["tab", "newTab", null], ...want === "on" ? [["tab", "newTabFastModel", FAST_MODEL], ["tab", "newTabOtherModel", "claude-opus-5-6"]] : []];
  for (const [kind, name, startModel] of cases) {
    const id = `fast.${name}.${want}`;
    const was = startModel ? setStartModel(startModel) : null;
    if (startModel) { await sleep(3000); }
    const { frame, signMs, signAt5 } = await openTimedChat(ctx, kind, `fast.${name}.${want}`);
    if (!frame) { ck(`${id}.claude`, false, "no new Claude view"); if (startModel) { setStartModel(was); } continue; }
    if (want === "on") {
      ck(`${id}.claude`, signAt5 && signMs !== null && signMs <= 5000, { signShownAfterMs: signMs, shownAt5s: signAt5, note: "before any message" });
    } else {
      ck(`${id}.claude`, signMs === null && (await claudeUi(frame)).fastSign.length === 0, { signShownAfterMs: signMs });
      const lines = await fastLines(frame, FAST_PRINTED);
      ck(`${id}.claude.noLine`, lines.length === 0, lines);
    }
    const sentFrom = readRequests().length;
    const speeds = await twoSpeeds(frame, `message ${ctx.prefix} ${id}`);
    ck(`${id}.claude.speed`, speeds.every((m) => m.length > 0 && m.every((x) => (want === "on" ? x === "fast" : x === null))), { speeds });
    const record = fastRecord(`message ${ctx.prefix} ${id} m1`, true);
    if (want === "on") {
      const states = await fastStates(frame);
      ck(`${id}.claude.commands`, commandsAllowed(record, states), { ...record, resultStates: states, onPage: await fastLines(frame, FAST_PRINTED) });
      // Which case this was: a chat that had to switch the model, or one that already started on the Fast model.
      const model = readRequests().slice(sentFrom).find((r) => r.url.startsWith("/v1/messages") && r.body?.tools?.length)?.body.model ?? null;
      const switched = /model set to/.test(record.printed[0] ?? "");
      const facts = { startModel: startModel ?? "the settings alias `opus`", requestModel: model, switched, commands: record.commands.length };
      // Judged only for the chat that starts on the Fast model: whether another start model has to switch is the vendor's business.
      if (startModel === FAST_MODEL) { ck(`${id}.claude.startModel`, model === startModel && record.commands.length === 1 && !switched, facts); } else { log(`${id}.startedOn`, facts); }
      (ctx.fastPrinted ??= {})[id] = record.printed;
      if (startModel) { setStartModel(was); }
    } else {
      const lines = await fastLines(frame, FAST_PRINTED);
      ck(`${id}.claude.noLineAfterMessages`, lines.length === 0, lines);
      ck(`${id}.claude.noCommand`, record.found && record.commands.length === 0 && record.printed.length === 0, record);
    }
    if (kind === "tab") { await ctx.page.keyboard.press("Control+w"); await sleep(1500); }
  }
}
/** A chat written while Fast was off, closed, to be reopened once Fast is on. Nothing else may be closed in between. */
async function closeOldChat(ctx) {
  const known = (await frames(ctx.page)).claude;
  await palette(ctx.page, "Claude Code: Open in New Tab", 4000);
  const frame = (await frames(ctx.page)).claude.find((x) => !known.includes(x));
  if (!frame) { return null; }
  const text = `old chat ${ctx.prefix}`;
  await sendClaude(frame, text); await sleep(9000);
  await ctx.page.keyboard.press("Control+w"); await sleep(2000);
  return text;
}
async function reopenOldChat(ctx, text, ck, log) {
  if (!text) { ck("fast.reopened.setup", false, "no old chat was written"); return; }
  const known = (await frames(ctx.page)).claude;
  await palette(ctx.page, "Claude Code: Reopen Closed Session", 6000);
  let frame = null;
  for (const f of (await frames(ctx.page)).claude.filter((x) => !known.includes(x))) { if (await f.evaluate((t) => document.body.innerText.includes(t), text).catch(() => false)) { frame = f; } }
  ck("fast.reopened.setup", !!frame, "the old chat is back");
  if (!frame) { return; }
  await sleep(5000);
  const lines = await fastLines(frame, FAST_PRINTED), record = fastRecord(text, true);
  ck("fast.reopened.noLineAdded", lines.length === 0 && record.found && record.commands.length === 0, { onPage: lines, ...record });
  log("fast.reopened.sign", { fastSign: (await claudeUi(frame)).fastSign });
  await ctx.page.keyboard.press("Control+w"); await sleep(1500);
}
/** The panel is on Manual when Fast is turned on: a new chat must still say Manual and ask before its first command. */
async function manualWithFast(ctx, ck) {
  for (const [kind, name] of [["side", "new"], ["tab", "newTab"]]) {
    const id = `fast.manual.${name}`;
    const { frame } = await openTimedChat(ctx, kind, id);
    if (!frame) { ck(`${id}.claude.mode`, false, "no new Claude view"); continue; }
    const mode = (await claudeUi(frame)).mode;
    ck(`${id}.claude.mode`, /^Manual$/.test(mode ?? ""), { shows: mode });
    const file = `${ctx.prefix}-fastmanual-${kind}`;
    await sendClaude(frame, `RUNTOOL: touch rig-${file}.txt`); await sleep(10000);
    const asked = claudeAsk(await tailText(frame, 700)), ran = fs.existsSync(WORKSPACE_FILE(file));
    ck(`${id}.claude.asks`, asked && !ran, { asked, ran });
    if (kind === "tab") { await ctx.page.keyboard.press("Control+w"); await sleep(1500); }
  }
}
/** One "/fast on" typed by the person in a fresh chat with Fast off (same default model as the new chats), then "/fast off". */
async function manualBaseline(ctx, ck, log) {
  const known = (await frames(ctx.page)).claude;
  await palette(ctx.page, "Claude Code: Open in New Tab", 4000);
  const frame = (await frames(ctx.page)).claude.find((x) => !known.includes(x));
  if (!frame) { ck("fast.manualBaseline.setup", false, "no new Claude view"); return; }
  await watchFastState(frame);
  await sendClaude(frame, "/fast on"); await sleep(6000);
  await sendClaude(frame, `baseline ${ctx.prefix}`); await sleep(9000);
  const record = fastRecord(`baseline ${ctx.prefix}`);
  const states = await fastStates(frame);
  await sendClaude(frame, "/fast off"); await sleep(4000);
  await ctx.page.keyboard.press("Control+w"); await sleep(1500);
  // Information: what one manual command prints, next to each new chat's lines, and the states the view received for it.
  log("fast.manualBaseline", { ...record, resultStates: states, newChats: ctx.fastPrinted ?? {} });
  ck("fast.manualBaseline.setup", record.found && record.commands[0] === "on" && record.printed.length > 0, record);
}
/** Information only: a message in the first second of a new chat with Fast on, then how soon Fast off reaches the next message. */
async function firstSecondMessage(ctx, turnFastOff, spinning, log) {
  const known = (await frames(ctx.page)).claude;
  const n = readRequests().length;
  await palette(ctx.page, "Claude Code: Open in New Tab", 0);
  let frame = null; const t0 = Date.now();
  while (!frame && Date.now() - t0 < 15000) { frame = (await frames(ctx.page)).claude.find((x) => !known.includes(x)) ?? null; if (!frame) { await sleep(50); } }
  if (!frame) { log("fast.firstSecond", "no new Claude view"); return; }
  const seenAt = Date.now();
  await frame.evaluate(() => { window.__first = []; window.addEventListener("message", (e) => { if (e.origin !== window.origin) { return; } const s = JSON.stringify(e.data) ?? ""; const kind = /"type":"(result|assistant)"/.exec(s); if (kind && !s.includes('"stream_event"')) { window.__first.push({ t: Date.now(), kind: kind[1], text: (/"text":"([^"]{0,60})/.exec(s) ?? /"result":"([^"]{0,60})/.exec(s))?.[1] ?? null }); } }, true); }).catch(() => undefined);
  await sendClaude(frame, `first second ${ctx.prefix}`);
  const sentAfterMs = Date.now() - seenAt;
  await sleep(12000);
  const requests = readRequests().slice(n).filter((r) => r.url.startsWith("/v1/messages") && r.body).map((r) => ({ speed: r.body.speed ?? null, tools: (r.body.tools ?? []).length > 0, lastUserText: JSON.stringify(r.body.messages?.filter((m) => m.role === "user").at(-1)?.content ?? null).slice(-120) }));
  log("fast.firstSecond", { sentAfterViewSeenMs: sentAfterMs, requestsInOrder: requests, fromProcess: await frame.evaluate(() => window.__first).catch(() => null), fastLines: await fastLines(frame, FAST_PRINTED) });
  const clicked = await turnFastOff(); const tries = [];
  while (Date.now() - clicked < 40000) {
    const spinner = await spinning();
    const m = readRequests().length, sent = Date.now();
    await sendClaude(frame, `after off ${ctx.prefix} ${tries.length + 1}`);
    let got = [];
    while (!got.length && Date.now() - sent < 10000) { await sleep(200); got = claudeMain(m); }
    tries.push({ sentAfterOffClickMs: sent - clicked, panelSpinnerAtSend: spinner, speeds: got.map((r) => r.speed) });
    if (got.length && got.every((r) => r.speed === null)) { break; }
    await sleep(1500);
  }
  log("fast.firstSecond.afterOff", { tries, ranFast: tries.filter((t) => t.speeds.includes("fast")).map((t) => ({ clickToMessageMs: t.sentAfterOffClickMs, panelSpinnerAtSend: t.panelSpinnerAtSend })), firstStandardAfterClickMs: tries.find((t) => t.speeds.length && t.speeds.every((x) => x === null))?.sentAfterOffClickMs ?? null });
  await ctx.page.keyboard.press("Control+w"); await sleep(1500);
}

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
  // A Codex side bar that was open before the panel change and has no message re-reads effort and Fast when it gets
  // the focus: log what it shows before any click, then click into it (ctx.openBlankSideBar, set by owner-upgrade).
  const focusSideBar = async (name) => {
    const ui = await codexUi(ctx.sidebar);
    log(`${name}.sideBarBeforeClick`, { effort: ui.effortAttr, label: ui.model, speed: ui.speed, bolt: ui.bolt });
    await ctx.sidebar.locator("[role=textbox]").first().click({ timeout: 5000 });
  };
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
    const fresh = await startNewClaudeChat(ctx, `effort.new.${level}`);
    if (fresh) {
      await sleep(1500);
      const ui = await claudeUi(fresh);
      ck(`effort.new.${level}.claude`, claudeExpected.test(ui.effort ?? ""), { shows: ui.effort, wanted: String(claudeExpected) });
      await shot(`1-effort-new-claude-${level}`);
    } else { ck(`effort.new.${level}.claude`, false, "no new Claude chat opened"); }
    { const tabUi = await readNewClaudeTab(ctx, `effort.newTab.${level}`); ck(`effort.newTab.${level}.claude`, !!tabUi && claudeExpected.test(tabUi.effort ?? ""), { shows: tabUi?.effort ?? null, wanted: String(claudeExpected), note: "a brand-new Claude Code tab" }); if (!(await claudeUi(ctx.claude).catch(() => null))) { log("warning.openChatLostAfterTab", true); } }
    if (codexExpected) {
      await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
      if (ctx.openBlankSideBar) { await focusSideBar(`effort.new.${level}`); }
      const ui = ctx.openBlankSideBar ? (await until(() => codexUi(ctx.sidebar), (v) => codexExpected.test(v.effortAttr ?? ""), 6000, 250)).value : await codexUi(ctx.sidebar);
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
    const oldChat = want === "on" ? await closeOldChat(ctx) : null;
    await showPanel();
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
    if (want === "on") { await reopenOldChat(ctx, oldChat, ck, log); }
    await fastNewChats(ctx, want, ck, log);
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
    await clearToasts();
    let focusedAt = 0;
    if (ctx.openBlankSideBar) { await focusSideBar(`fast.new.${want}`); focusedAt = Date.now(); }
    await openCodexModelMenu(ctx.sidebar); const cmenu = ctx.openBlankSideBar ? (await until(() => codexFastMenu(ctx.sidebar), (v) => codexFast(v) === want, Math.max(0, 6000 - (Date.now() - focusedAt)), 250)).value : await codexFastMenu(ctx.sidebar); await page.keyboard.press("Escape"); await sleep(400);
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
    const fresh = await startNewClaudeChat(ctx, `approval.new.${tag}`);
    if (fresh) { await sleep(1500); const ui = await claudeUi(fresh); ck(`approval.new.${tag}.claude`, exp.claude.test(ui.mode ?? ""), { shows: ui.mode, wanted: String(exp.claude) }); }
    { const tabUi = await readNewClaudeTab(ctx, `approval.newTab.${tag}`); ck(`approval.newTab.${tag}.claude`, !!tabUi && exp.claude.test(tabUi.mode ?? ""), { shows: tabUi?.mode ?? null, wanted: String(exp.claude), note: "a brand-new Claude Code tab" }); }
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
    const cui = await codexUi(ctx.sidebar);
    if (ctx.openBlankSideBar) { limit(out, `KNOWN LIMIT DF-211 ${id(`approval.new.${tag}.codex`)}`, !exp.codex.test(cui.permission ?? ""), `expected ${exp.codex}, actual ${JSON.stringify(cui.permission)}`); }
    else { ck(`approval.new.${tag}.codex`, exp.codex.test(cui.permission ?? ""), { shows: cui.permission, wanted: String(exp.codex) }); }
    await shot(`3-approval-new-${tag}`);

    // Behavior: a command that needs a decision prompts under Manual and runs without a prompt under Fully automated.
    if (mode === "full-auto" || (mode === "manual" && steps[index - 1] === "full-auto")) {
      const name = `${prefix}-${mode}-${index}`;
      // Claude Code: a Bash command in the open chat.
      n = readRequests().length;
      await sendClaude(ctx.claude, `RUNTOOL: touch rig-${name}.txt`);
      // Fully automated: poll up to 30 s for the file or a prompt (a prompt at any time fails), watching for at least 9 s.
      let asked = false, fileMs = null;
      if (mode === "full-auto") {
        const sent = Date.now();
        while (Date.now() - sent < 9000 || (!asked && fileMs === null && Date.now() - sent < 30000)) {
          asked ||= claudeAsk(await tailText(ctx.claude, 700));
          if (fileMs === null && fs.existsSync(WORKSPACE_FILE(name))) { fileMs = Date.now() - sent; }
          await sleep(250);
        }
        log(`behavior.${tag}.claude.timing`, { sendToFileMs: fileMs });
        if (fileMs !== null && fileMs > 9000) { (out.slowCommands ??= []).push({ id: id(`behavior.${tag}.claude`), ms: fileMs }); console.log(`SLOW FIRST COMMAND ${fileMs} ${id(`behavior.${tag}.claude`)}`); }
      } else { await sleep(9000); }
      const text = await tailText(ctx.claude, 700); const prompted = asked || claudeAsk(text), ran = mode === "full-auto" ? fileMs !== null : fs.existsSync(WORKSPACE_FILE(name));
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
  // ---- Fast after a stricter mode, then the first-second message (the panel stands on Manual here) ----------------------
  const setFast = async (want) => {
    await showPanel();
    if (((await fastState(ctx.nexus))?.checked === "true") === (want === "on")) { return Date.now(); }
    const at = await clickPanel('button[data-setting="fast"]'); await sleep(1500);
    if (await ctx.nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, ctx.nexus, ".confirm-dialog button.confirm-primary"); }
    return at;
  };
  await setFast("on"); await sleep(8000);
  ck("fast.manual.setup", (await approvalState(ctx.nexus)).selected === "manual" && (await fastState(ctx.nexus))?.checked === "true", { approvals: (await approvalState(ctx.nexus)).selected, fast: await fastState(ctx.nexus) });
  await manualWithFast(ctx, ck);
  await firstSecondMessage(ctx, () => setFast("off"), () => ctx.nexus.evaluate(() => !!document.querySelector("[data-loading] .spinner")).catch(() => null), log);
  await setFast("off");
  log("panel.final", await panelText(ctx.nexus, 1500));
  ck("rig.noLostPanelClicks", lostClicks.length === 0, lostClicks);
  await manualBaseline(ctx, ck, log);
  void tailText;
}
