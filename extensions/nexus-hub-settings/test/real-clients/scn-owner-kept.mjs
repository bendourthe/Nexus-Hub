// One confirmation is enough. After the person approves Fully automated once, nothing asks again: not after a window
// reload, not after an editor restart, not in a second window and not in a chat opened after the signed grant's 15
// minutes. A stricter pick made inside one Codex chat survives the reload while the other chats keep following the panel.
// Judged by what each chat shows (its permission chip) and by what its turn carries (turn/start in the tap, and whether
// Claude Code runs a command without asking). Opens its own windows.
import fs from "node:fs";
import path from "node:path";
import { RIG, sleep, check, screenshot, launchCode, killPids } from "./lib.mjs";
import { palette, frames, clickDialog, sendClaude, sendCodex } from "./drive.mjs";
import { realClick } from "./panel.mjs";
import { codexUi, claudeUi, until, dismissCodexTour } from "./owner-lib.mjs";
import { settingsTraffic } from "./tapread.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { seedSecondFolder, openSecondWindow } from "./scn-owner-multiwindow.mjs";

const GRANT_LIFETIME_MS = 15 * 60 * 1000;
const FULL = /^Full access$/, ASK = /^Ask for approval$/;

export async function ownerKeptScenario(out) {
  await ownerCleanPrepare(out);
  seedSecondFolder();
  const log = (k, v) => { out[`kept.${k}`] = v; console.log("[kept]", k, JSON.stringify(v).slice(0, 700)); };
  const ck = (name, ok, detail) => check(out, `kept.${name}`, ok, detail);
  let app = null, page = null;

  /** A frame is on screen when every iframe element above it is. */
  const onScreen = async (frame) => { for (let f = frame; f.parentFrame(); f = f.parentFrame()) { if (!(await (await f.frameElement()).isVisible().catch(() => false))) { return false; } } return true; };
  /** Bring the Codex chat tab whose conversation holds `marker` to the front, as a person clicks through their tabs. */
  const chatTab = async (marker) => {
    await palette(page, "View: Close Primary Side Bar", 500); await palette(page, "View: Close Secondary Side Bar", 500);
    const end = Date.now() + 60000;
    while (Date.now() < end) {
      const tabs = page.locator(".editor-group-container .tabs-container .tab");
      for (let i = 0; i < await tabs.count(); i++) {
        await tabs.nth(i).click({ timeout: 3000 }).catch(() => undefined); await sleep(1500);
        for (const f of (await frames(page)).codex) { if (await onScreen(f) && await f.evaluate((m) => document.body.innerText.includes(m), marker).catch(() => false)) { return f; } }
      }
      await sleep(1000);
    }
    return null;
  };
  const awaitNew = async (kind, known) => { const end = Date.now() + 60000; while (Date.now() < end) { const f = (await frames(page))[kind].find((x) => !known.includes(x)); if (f) { return f; } await sleep(700); } return null; };
  const newCodex = async () => { const before = (await frames(page)).codex; await palette(page, "New Codex Agent", 6000); const f = await awaitNew("codex", before); if (f) { await dismissCodexTour(f); await sleep(2000); } return f; };
  const newClaude = async () => { const before = (await frames(page)).claude; await palette(page, "Claude Code: Open in New Tab", 5000); const f = await awaitNew("claude", before); if (f) { await sleep(2000); } return f; };
  /** Send one message and return the person's turn as the real Codex server got it. */
  const turnOf = async (frame, text) => {
    const at = Date.now(); await sendCodex(frame, text); await sleep(12000);
    const turn = settingsTraffic(at, /^turn\/start$/).filter((x) => x.model && !/luna/.test(x.model)).at(-1);
    return turn ? { approvalPolicy: turn.approvalPolicy ?? null, sandbox: JSON.stringify(turn.sandboxPolicy ?? turn.permissions ?? null) } : null;
  };
  /** Nothing asks again: no card, no confirm button in the panel, no modal of the editor. */
  const noSecondAsk = async (tag) => {
    await palette(page, "Nexus Hub: Open Settings", 2500);
    const panel = (await frames(page)).nexus;
    const state = panel ? await panel.evaluate(() => ({ card: !!document.querySelector(".confirm-dialog"), buttons: [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm|^Apply$/.test(t)), selected: document.querySelector('button[data-setting="approvals"][aria-checked="true"]')?.getAttribute("data-value") ?? null })).catch(() => null) : null;
    const modal = await page.locator(".monaco-dialog-box").count();
    ck(`${tag}.noSecondConfirmation`, !!state && !state.card && state.buttons.length === 0 && modal === 0, { ...state, editorModals: modal });
    ck(`${tag}.panelStillFullAuto`, state?.selected === "full-auto", state?.selected ?? null);
  };
  /** A chat that never saw the click: a new Codex chat and a new Claude chat run without asking. */
  const freshChatsFollow = async (tag) => {
    const codex = await newCodex();
    if (!codex) { ck(`${tag}.newCodex.opened`, false, "no new Codex chat"); } else {
      const chip = (await codexUi(codex)).permission;
      ck(`${tag}.newCodex.chip`, FULL.test(chip), chip);
      const turn = await turnOf(codex, `codex message new ${tag}`);
      ck(`${tag}.newCodex.turnRunsWithoutAsking`, turn?.approvalPolicy === "never" && /danger/i.test(turn.sandbox), { chip, turn });
    }
    const claude = await newClaude();
    if (!claude) { ck(`${tag}.newClaude.opened`, false, "no new Claude chat"); } else {
      const file = path.join(RIG, "workspace", `rig-kept-${tag}.txt`); fs.rmSync(file, { force: true });
      await sendClaude(claude, `RUNTOOL: touch rig-kept-${tag}.txt`); await sleep(10000);
      const asked = await claude.evaluate(() => /Allow this/i.test(document.body.innerText.slice(-700))), ran = fs.existsSync(file), label = (await claudeUi(claude).catch(() => null))?.mode ?? null;
      ck(`${tag}.newClaude.runsWithoutAsking`, ran && !asked, { ran, asked, label });
    }
    await screenshot(page, `kept-${tag}`);
  };
  /** Chat B keeps the person's stricter pick; chat A keeps following the panel. */
  const openChats = async (tag) => {
    for (const [name, marker, chipWanted, policy] of [["picked", "B1 kept", ASK, "on-request"], ["other", "A1 kept", FULL, "never"]]) {
      const chat = await chatTab(marker);
      if (!chat) { ck(`${tag}.${name}.found`, false, `no chat tab shows ${marker}`); continue; }
      const seen = await until(() => codexUi(chat), (v) => chipWanted.test(v.permission), 8000, 500);
      ck(`${tag}.${name}.chip`, seen.ok, { shows: seen.value?.permission ?? null, wanted: String(chipWanted) });
      const turn = await turnOf(chat, `codex message ${name} ${tag}`);
      ck(`${tag}.${name}.turn`, turn?.approvalPolicy === policy, { wanted: policy, turn });
    }
  };

  try {
    app = await launchCode(); page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(12000);
    const ctx = await ownerSetup(page, out, "kept", { quick: true });
    // Chat A is the one ownerSetup opened; give both chats a text that tells their tabs apart.
    await turnOf(ctx.codex, "codex message A1 kept");
    const b = await newCodex();
    await turnOf(b, "codex message B1 kept");

    // ---- the one confirmation ----------------------------------------------------------------------------------------
    await palette(page, "Nexus Hub: Open Settings", 2000);
    const nexus = (await frames(page)).nexus;
    await realClick(page, nexus, 'button[data-setting="approvals"][data-value="full-auto"]'); await sleep(2500);
    const hadCard = await nexus.locator(".confirm-dialog button.confirm-primary").count();
    ck("confirm.cardShownOnce", hadCard === 1, hadCard);
    if (hadCard) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    const confirmedAt = Date.now(); out["kept.confirmedAt"] = new Date(confirmedAt).toISOString();
    await sleep(8000);

    // ---- a stricter pick inside chat B -------------------------------------------------------------------------------
    const picked = await chatTab("B1 kept");
    await picked.locator('button[aria-label="Change permissions"]').first().click({ timeout: 8000 }); await sleep(900);
    await picked.locator("[role=menuitem]").filter({ hasText: /^Ask for approval/ }).first().click({ timeout: 8000 }); await sleep(3000);
    log("picked.chipBeforeReload", (await codexUi(picked)).permission);
    await openChats("beforeReload");

    // ---- window reload ------------------------------------------------------------------------------------------------
    await palette(page, "Developer: Reload Window", 2000); await sleep(40000);
    page = await app.firstWindow(); page.setDefaultTimeout(20000);
    await noSecondAsk("reload");
    await openChats("reload");
    await freshChatsFollow("reload");

    // ---- editor restart -------------------------------------------------------------------------------------------------
    await app.close().catch(() => undefined); app = null; killPids(); await sleep(5000);
    app = await launchCode(); page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(30000);
    await clickDialog(page, /Trust/).catch(() => undefined);
    await noSecondAsk("restart");
    await openChats("restart");
    await freshChatsFollow("restart");

    // ---- second window -----------------------------------------------------------------------------------------------
    const first = page;
    page = await openSecondWindow(app); await page.bringToFront(); await clickDialog(page, /Trust/).catch(() => undefined);
    await noSecondAsk("secondWindow");
    await freshChatsFollow("secondWindow");
    await page.close().catch(() => undefined); page = first; await page.bringToFront();

    // ---- a chat opened after the grant's lifetime ----------------------------------------------------------------------
    const wait = confirmedAt + GRANT_LIFETIME_MS + 60000 - Date.now();
    log("waitForGrantExpiryMs", Math.max(0, wait));
    if (wait > 0) { await sleep(wait); }
    out["kept.minutesSinceConfirmation"] = Math.round((Date.now() - confirmedAt) / 60000);
    await noSecondAsk("after15min");
    await freshChatsFollow("after15min");
  } finally { if (app) { await app.close().catch(() => undefined); } killPids(); }
}
