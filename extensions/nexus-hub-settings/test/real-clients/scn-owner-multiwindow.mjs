// Owner acceptance, two windows of the same editor: a change made in window A's Nexus panel must show at once in
// window B's open Claude Code chat, window B's open Codex chat and window B's own Nexus panel (5 second rule, the
// vendor's own DOM text, no message sent). Window A is the control: it must show the same change.
//
//   1. Effort: medium -> xhigh -> low.
//   2. Fast: on (card accepted), then off.
//   3. Approval mode: fully automated (card accepted), then manual.
//   4. Guardrail: one switch off, then on.
//
// Both windows open the same editor build with the same user-data folder and extensions folder; window B is a second
// editor window on another folder. Each has its own extension host, so its own relays, its own grant key and its own panel.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { RIG, HOME, CLAUDE_DIR, CODEX_DIR, CODE_EXE, WORKSPACE, rigEnv, sleep, check, screenshot, launchCode, killPids, pids } from "./lib.mjs";
import { palette } from "./drive.mjs";
import { effortState, fastState, approvalState, realClick } from "./panel.mjs";
import { claudeUi, codexUi, until, openCodexModelMenu, codexFastMenu } from "./owner-lib.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";
import { ownerSetup, WITHIN_MS, EXPECT_EFFORT, EXPECT_APPROVAL } from "./scn-owner.mjs";
import { frames } from "./drive.mjs";

const EXTRA_MS = 15000;
const WORKSPACE_B = path.join(RIG, "workspace-b");

/** Window B opens another folder: trust it for both vendors before the editor starts. */
export function seedSecondFolder() {
  fs.mkdirSync(WORKSPACE_B, { recursive: true });
  const claudeJson = path.join(CLAUDE_DIR, ".claude.json");
  const state = JSON.parse(fs.readFileSync(claudeJson, "utf8"));
  // Claude Code may key a folder with either slash and either drive letter case: trust every spelling before it starts.
  const spellings = [WORKSPACE_B, WORKSPACE_B.replace(/\\/g, "/")].flatMap((p) => [p[0].toUpperCase() + p.slice(1), p[0].toLowerCase() + p.slice(1)]);
  state.projects = { ...state.projects, ...Object.fromEntries(spellings.map((p) => [p, { hasTrustDialogAccepted: true }])) };
  fs.writeFileSync(claudeJson, JSON.stringify(state));
  const toml = path.join(CODEX_DIR, "config.toml");
  fs.appendFileSync(toml, `\n[projects.'${WORKSPACE_B.replace(/\\/g, "/")}']\ntrust_level = "trusted"\n[projects.'${WORKSPACE_B}']\ntrust_level = "trusted"\n`);
}

/** The editor's own second window: a second launch with the same user-data folder hands over to the running editor. */
export async function openSecondWindow(app) {
  const known = app.windows().length;
  // nexus: console-window-ok Code.exe is a GUI application the rig drives; it opens no console.
  const child = spawn(CODE_EXE, ["--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "--disable-telemetry", "--disable-updates", "--disable-gpu", "--new-window", WORKSPACE_B], { env: rigEnv(), cwd: WORKSPACE_B, windowsHide: true, stdio: "ignore", detached: false });
  pids.push(child.pid);
  const end = Date.now() + 60000;
  while (Date.now() < end && app.windows().length <= known) { await sleep(500); }
  if (app.windows().length <= known) { throw new Error("the second editor window did not open"); }
  const page = app.windows().at(-1);
  page.setDefaultTimeout(20000);
  await sleep(12000);
  return page;
}

export async function ownerMultiWindowScenario(out) {
  await ownerCleanPrepare(out);
  seedSecondFolder();
  const log = (k, v) => { out[k] = v; console.log("[multiwindow]", k, JSON.stringify(v).slice(0, 600)); };
  let app = null;
  try {
    app = await launchCode();
    const pageA = await app.firstWindow(); pageA.setDefaultTimeout(20000); await sleep(12000);
    await pageA.bringToFront();
    const A = await ownerSetup(pageA, out, "A", {});
    const pageB = await openSecondWindow(app);
    await pageB.bringToFront();
    const B = await ownerSetup(pageB, out, "B", {});
    log("windows", { a: pageA.url().slice(0, 60), b: pageB.url().slice(0, 60), count: app.windows().length });

    const ck = (name, ok, detail) => check(out, `mw.${name}`, ok, detail);
    const shots = async (name) => { for (const [tag, page] of [["A", pageA], ["B", pageB]]) { await page.bringToFront().catch(() => undefined); await screenshot(page, `mw-${name}-${tag}`).catch(() => undefined); } };
    /** Judge one value read from one window's UI: PASS within WITHIN_MS of `since`; a failure keeps looking, to record whether it ever arrives. */
    const judge = async (name, since, readUi, pick, expected) => {
      const first = await until(readUi, (v) => expected.test(String(pick(v) ?? "")), Math.max(0, WITHIN_MS - (Date.now() - since)), 200);
      const seen = first.ok ? first : await until(readUi, (v) => expected.test(String(pick(v) ?? "")), EXTRA_MS, 500);
      ck(name, first.ok, { shows: pick(first.value ?? {}) ?? null, wanted: String(expected), withinMs: first.ok ? Date.now() - since : null, eventuallyShows: seen.ok ? "yes (after the 5 s limit)" : `never within ${EXTRA_MS / 1000} s more: ${pick(seen.value ?? {}) ?? null}` });
    };
    const showPanel = async (page) => { await page.bringToFront(); await palette(page, "Nexus Hub: Open Settings", 1500); };
    const clickIn = async (page, frame, selector) => { await page.bringToFront(); await frame.locator(selector).first().scrollIntoViewIfNeeded().catch(() => undefined); const ok = await realClick(page, frame, selector); if (!ok) { throw new Error(`panel control not found: ${selector}`); } return Date.now(); };
    /** The card is up first (before the engine answers), but it can take a moment behind earlier work: wait for it, then press Apply like a person. */
    const acceptCard = async (page, frame) => {
      const end = Date.now() + 12000;
      while (Date.now() < end) { if (await frame.locator(".confirm-dialog button.confirm-primary").count()) { await clickIn(page, frame, ".confirm-dialog button.confirm-primary"); return true; } await sleep(300); }
      return false;
    };
    /** The editor's own modal (a guardrail turned off): press its confirm button. */
    const acceptModal = async (page, label) => {
      const end = Date.now() + 12000;
      while (Date.now() < end) {
        const button = page.locator(".monaco-dialog-box").getByText(label, { exact: true }).first();
        if (await button.count()) { await button.click({ timeout: 3000 }).catch(() => undefined); return true; }
        await sleep(300);
      }
      return false;
    };
    const readPanel = (frame, read) => () => read(frame);
    const effortOf = async (frame) => (await effortState(frame)).selected;
    const toggle = (frame, id) => frame.evaluate((setting) => document.querySelector(`button[data-setting="${setting}"]`)?.getAttribute("aria-checked") ?? null, id);

    // ---- 1. effort ----------------------------------------------------------------------------------------------
    for (const level of ["medium", "xhigh", "low"]) {
      await showPanel(pageA);
      const t = await clickIn(pageA, A.nexus, `button[data-setting="effort"][data-value="${level}"]`);
      const c = EXPECT_EFFORT.claude[level], x = EXPECT_EFFORT.codex[level];
      await Promise.all([
        judge(`effort.${level}.A.claude`, t, () => claudeUi(A.claude), (v) => v.effort, c),
        judge(`effort.${level}.A.codex`, t, () => codexUi(A.codex), (v) => v.effortAttr, x),
        judge(`effort.${level}.B.claude`, t, () => claudeUi(B.claude), (v) => v.effort, c),
        judge(`effort.${level}.B.codex`, t, () => codexUi(B.codex), (v) => v.effortAttr, x),
        judge(`effort.${level}.B.panel`, t, async () => ({ selected: await effortOf(B.nexus) }), (v) => v.selected, new RegExp(`^${level}$`)),
      ]);
      await shots(`1-effort-${level}`);
    }

    // ---- 2. Fast (the card is accepted in window A) --------------------------------------------------------------
    await showPanel(pageA);
    await clickIn(pageA, A.nexus, 'button[data-setting="effort"][data-value="medium"]'); await sleep(6000);
    const claudeFast = (v) => (v.fastSign.length ? "on" : "off"), codexFast = (v) => (v.checked === "true" ? "on" : "off");
    for (const want of ["on", "off"]) {
      await showPanel(pageA);
      await clickIn(pageA, A.nexus, 'button[data-setting="fast"]');
      ck(`fast.${want}.card.accepted`, want === "off" ? true : await acceptCard(pageA, A.nexus), want === "on" ? "the card was up and Apply was pressed" : "no card for off");
      const t = Date.now();
      // Both Codex model menus are open at the same time, so window A (the control) is read in the same five seconds as window B.
      await openCodexModelMenu(A.codex); await openCodexModelMenu(B.codex);
      try {
        await Promise.all([
          judge(`fast.${want}.A.claude`, t, () => claudeUi(A.claude), claudeFast, new RegExp(`^${want}$`)),
          judge(`fast.${want}.A.codex`, t, () => codexFastMenu(A.codex), codexFast, new RegExp(`^${want}$`)),
          judge(`fast.${want}.B.claude`, t, () => claudeUi(B.claude), claudeFast, new RegExp(`^${want}$`)),
          judge(`fast.${want}.B.codex`, t, () => codexFastMenu(B.codex), codexFast, new RegExp(`^${want}$`)),
          judge(`fast.${want}.B.panel`, t, async () => ({ on: (await fastState(B.nexus))?.checked === "true" ? "on" : "off" }), (v) => v.on, new RegExp(`^${want}$`)),
        ]);
        await shots(`2-fast-${want}`);
      } finally { await pageA.keyboard.press("Escape"); await pageB.keyboard.press("Escape"); await sleep(400); }
    }

    // ---- 3. approval mode ----------------------------------------------------------------------------------------
    for (const [step, mode] of ["manual", "full-auto", "manual"].entries()) {
      const tag = `${step + 1}-${mode}`;
      await showPanel(pageA);
      await clickIn(pageA, A.nexus, `button[data-setting="approvals"][data-value="${mode}"]`);
      ck(`approval.${tag}.card.accepted`, await acceptCard(pageA, A.nexus), "the card was up and Apply was pressed");
      const t = Date.now();
      const exp = EXPECT_APPROVAL[mode];
      await Promise.all([
        judge(`approval.${tag}.A.claude`, t, () => claudeUi(A.claude), (v) => v.mode, exp.claude),
        judge(`approval.${tag}.A.codex`, t, () => codexUi(A.codex), (v) => v.permission, exp.codex),
        judge(`approval.${tag}.B.claude`, t, () => claudeUi(B.claude), (v) => v.mode, exp.claude),
        judge(`approval.${tag}.B.codex`, t, () => codexUi(B.codex), (v) => v.permission, exp.codex),
        judge(`approval.${tag}.B.panel`, t, async () => ({ selected: (await approvalState(B.nexus)).selected }), (v) => v.selected, new RegExp(`^${mode}$`)),
      ]);
      await shots(`3-approval-${tag}`);
    }

    // ---- 4. one guardrail switch ---------------------------------------------------------------------------------
    const GUARD = "git_safety";
    for (const want of ["false", "true"]) {
      await showPanel(pageA);
      let t = await clickIn(pageA, A.nexus, `button[data-setting="${GUARD}"]`);
      // Switching a guardrail off lowers a barrier: the editor asks first, and the person accepts.
      if (want === "false") { ck("guardrail.modal.accepted", await acceptModal(pageA, "Apply change"), "the editor's confirmation was up and Apply change was pressed"); t = Date.now(); }
      await judge(`guardrail.${want}.A.panel`, t, async () => ({ on: await toggle(A.nexus, GUARD) }), (v) => v.on, new RegExp(`^${want}$`));
      await judge(`guardrail.${want}.B.panel`, t, async () => ({ on: await toggle(B.nexus, GUARD) }), (v) => v.on, new RegExp(`^${want}$`));
      await shots(`4-guardrail-${want}`);
    }
    void frames; void readPanel; void HOME; void WORKSPACE; void codexUi;
  } finally { if (app) { await app.close().catch(() => undefined); } killPids(); }
}
