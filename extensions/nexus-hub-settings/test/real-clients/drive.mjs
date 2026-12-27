// Driving helpers: webview frames, command palette, chat sending, relay status reads.
import fs from "node:fs";
import path from "node:path";
import { RIG, HUB, LOGS, sleep, readRequests } from "./lib.mjs";
import { judgeChip, runOf, startChipRecord, stopChipRecord } from "./chips.mjs";
import { tapLines } from "./tapread.mjs";

export function resetState() {
  const ud = path.join(RIG, "vscode", "data", "user-data");
  for (const p of [path.join(ud, "User", "workspaceStorage"), path.join(ud, "Backups"), path.join(ud, "Session Storage")]) { fs.rmSync(p, { recursive: true, force: true }); }
  fs.rmSync(path.join(RIG, "home", ".claude", "projects"), { recursive: true, force: true });
  fs.rmSync(path.join(RIG, "home", ".codex", "sessions"), { recursive: true, force: true });
  fs.rmSync(path.join(LOGS, "requests.jsonl"), { force: true });
  // A process of an earlier run (the tap, an editor still closing) can hold the folder for a moment: retry, never fail the run on logs.
  fs.rmSync(path.join(LOGS, "tap"), { recursive: true, force: true, maxRetries: 10, retryDelay: 500 });
  for (const f of fs.readdirSync(RIG).filter((x) => /^outside-.*\.txt$/.test(x))) { fs.rmSync(path.join(RIG, f), { force: true }); }
  for (const f of fs.existsSync(path.join(RIG, "workspace")) ? fs.readdirSync(path.join(RIG, "workspace")).filter((x) => /^rig-.*\.txt$/.test(x)) : []) { fs.rmSync(path.join(RIG, "workspace", f), { force: true }); }
  // Engine and relay state: a clean baseline so each run starts from the same files.
  for (const f of ["preferences.json", "session-defaults.json", "approvals.json", "live-approvals.json", "settings-control.json", "usage-alerts.json", "effort-apply.json"]) { fs.rmSync(path.join(HUB, f), { force: true }); }
  fs.rmSync(path.join(HUB, "live-effort", "sessions"), { recursive: true, force: true });
  fs.rmSync(path.join(RIG, "home", ".claude", "settings.json"), { force: true });
}

export async function palette(page, text, wait = 3000) {
  await page.keyboard.press("F1"); await sleep(600); await page.keyboard.type(text); await sleep(1000); await page.keyboard.press("Enter"); await sleep(wait);
}

/** The content frame of each webview, classified. */
export async function frames(page) {
  const out = { nexus: null, codex: [], claude: [] };
  for (const f of page.frames()) {
    if (!/vscode-webview:/.test(f.url())) { continue; }
    const info = await f.evaluate(() => ({ title: document.title, has: (s) => !!document.querySelector(s), box: !!document.querySelector('[role=textbox]'), text: (document.body?.innerText || "").slice(0, 400) })).catch(() => null);
    if (!info) { continue; }
    if (info.title === "Nexus Hub Settings") { out.nexus = f; }
    else if (info.title === "ChatGPT" || /Ask Codex/.test(info.text)) { out.codex.push(f); }
    else if (await f.locator('[role=textbox][aria-label="Message input"]').count().catch(() => 0)) { out.claude.push(f); }
  }
  return out;
}

/** Poll until at least `count` frames of `kind` exist; returns the classified set. */
export async function waitFrames(page, kind, count = 1, timeout = 60000) {
  const end = Date.now() + timeout; let fr;
  do { fr = await frames(page); if ((kind === "nexus" ? (fr.nexus ? 1 : 0) : fr[kind].length) >= count) { return fr; } await sleep(1000); } while (Date.now() < end);
  throw new Error(`no ${kind} webview within ${timeout} ms`);
}

/** Click the first button of an in-DOM dialog whose text matches, if one is showing. */
export async function clickDialog(page, pattern) {
  const dlg = page.locator(".monaco-dialog-box"); if (!(await dlg.count())) { return null; }
  const text = await dlg.first().innerText();
  const btn = dlg.first().locator(".dialog-buttons a, .dialog-buttons button").filter({ hasText: pattern }).first();
  if (await btn.count()) { await btn.click(); }
  return text;
}

/**
 * Setup only: click `pattern` in a modal dialog whenever it shows up within `waitMs`, and return the texts clicked. A slow editor draws
 * the vendor's trust dialog late, after the point where a fixed wait ended; a dialog that never comes costs at most `waitMs` and is no
 * error. Never use it inside a measured interval: it can only add setup time.
 */
export async function acceptDialog(page, pattern, waitMs = 20000, settleMs = 1500) {
  const clicked = [], end = Date.now() + waitMs;
  let last = 0;
  while (Date.now() < end) {
    const text = await clickDialog(page, pattern).catch(() => null);
    if (text) { clicked.push(text); last = Date.now(); await sleep(500); continue; }
    if (clicked.length && Date.now() - last >= settleMs) { break; }
    await sleep(250);
  }
  return clicked;
}

/** After opening a new chat: the vendor webview of `kind` whose text does not contain any of the earlier messages. */
export async function freshFrame(page, kind, used, timeout = 40000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const fr = await frames(page);
    for (const f of fr[kind]) {
      if (used.includes(f)) { continue; }
      const text = await f.evaluate(() => document.body.innerText).catch(() => "");
      // A Codex sidebar lists earlier chats by their first message, so only Claude frames are judged by their text.
      if (kind === "codex" || !/(codex|message) (message )?[A-D]\d|RUNTOOL/.test(text)) { return f; }
    }
    await sleep(1000);
  }
  await page.screenshot({ path: path.join(RIG, "shots", `no-fresh-${kind}.png`) });
  throw new Error(`no fresh ${kind} webview within ${timeout} ms (shots/no-fresh-${kind}.png)`);
}

export async function sendClaude(frame, text) {
  const box = frame.locator('[role=textbox][aria-label="Message input"]').first();
  await box.click(); await frame.page().keyboard.type(text); await frame.page().keyboard.press("Enter");
}
/** Every Codex turn any scenario sent, judged; go.mjs turns them into checks and limit rows. */
export const codexTurns = [];
/** Text found in a Codex composer before the script typed into it. */
export const codexLeftovers = [];

/** Send, wait for the model request of this turn, and judge the chip that stood meanwhile against what the turn ran. */
export async function sendCodex(frame, text) {
  const box = frame.locator('[role=textbox]').first();
  await box.click();
  // Codex can put already-sent text back into a later composer. It is recorded, then the box is emptied.
  const draft = (await box.innerText().catch(() => "")).trim();
  if (draft) { codexLeftovers.push({ text, draft }); await frame.page().keyboard.press("Control+a"); await frame.page().keyboard.press("Delete"); }
  const known = readRequests().length, at = Date.now();
  await startChipRecord(frame).catch(() => undefined);
  await frame.page().keyboard.type(text); await frame.page().keyboard.press("Enter");
  const escaped = JSON.stringify(text).slice(1, -1);
  let body = null;
  // The title thread of a new chat carries the same text on its own small model.
  for (const end = Date.now() + 20000; !body && Date.now() < end; await sleep(250)) {
    body = readRequests().slice(known).find((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna" && JSON.stringify(r.body.input ?? "").includes(escaped))?.body ?? null;
  }
  await sleep(500);
  const record = await stopChipRecord(frame).catch(() => null);
  const lines = tapLines(0).filter((x) => x.m.method && x.m.params);
  const sent = lines.filter((x) => x.t >= at && x.dir === ">>" && x.m.method === "turn/start" && JSON.stringify(x.m.params).includes(escaped)).at(-1);
  const history = sent ? lines.filter((x) => x.t <= sent.t && x.m.params.threadId === sent.m.params.threadId).map((x) => x.m.params) : [];
  const run = body ? runOf(history, body) : null;
  const judged = { text, run, ...judgeChip(record?.log ?? [], record?.end ?? 0, run) };
  codexTurns.push(judged);
  return judged;
}

export function sessionStatuses() {
  const dir = path.join(HUB, "live-effort", "sessions"); const out = [];
  for (const f of fs.existsSync(dir) ? fs.readdirSync(dir) : []) { try { out.push({ file: f, mtime: fs.statSync(path.join(dir, f)).mtimeMs, ...JSON.parse(fs.readFileSync(path.join(dir, f), "utf8")) }); } catch { /* partial */ } }
  return out;
}

/** The fields of an Anthropic request that carry effort, thinking, speed and permission state. */
export function anthropicFields(body) {
  if (!body) { return null; }
  const pick = {};
  for (const k of ["model", "thinking", "output_config", "speed", "service_tier", "metadata", "max_tokens", "temperature", "context_management"]) { if (body[k] !== undefined) { pick[k] = body[k]; } }
  return pick;
}
export function codexFields(body) {
  if (!body) { return null; }
  const pick = {};
  for (const k of ["model", "reasoning", "service_tier", "tool_choice", "include", "text"]) { if (body[k] !== undefined) { pick[k] = body[k]; } }
  return pick;
}
