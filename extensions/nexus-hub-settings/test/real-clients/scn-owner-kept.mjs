// One confirmation is enough. After the person approves Fully automated once, nothing asks again: not after a window
// reload, not after an editor restart, not in a second window and not in a chat opened after the signed grant's 15
// minutes. Only after all of that, a stricter pick is made inside one Codex chat: it must survive a reload, and the other
// chats are expected to keep following the panel. The pick comes last so it cannot stand in for a lost confirmation.
// Judged by what each chat shows (its permission chip) and by what its turn carries (turn/start in the tap, and whether
// Claude Code runs a command without asking). Opens its own windows.
import fs from "node:fs";
import path from "node:path";
import { RIG, sleep, check, limit, screenshot, launchCode, killPids, startFake } from "./lib.mjs";
import { palette, frames, clickDialog, sendClaude, sendCodex } from "./drive.mjs";
import { realClick } from "./panel.mjs";
import { codexUi, claudeUi, until, dismissCodexTour } from "./owner-lib.mjs";
import { settingsTraffic } from "./tapread.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { NEXUS_CHIP, OWN_CHIP } from "./chips.mjs";
import { seedSecondFolder, openSecondWindow } from "./scn-owner-multiwindow.mjs";

const GRANT_LIFETIME_MS = 15 * 60 * 1000;
// A chat that follows the panel, and the one where the person picked in Codex's own menu.
const FOLLOWS = NEXUS_CHIP["full-auto"], PICKED = OWN_CHIP.manual;

export async function ownerKeptScenario(out) {
  await ownerCleanPrepare(out);
  seedSecondFolder();
  const log = (k, v) => { out[`kept.${k}`] = v; console.log("[kept]", k, JSON.stringify(v).slice(0, 700)); };
  const ck = (name, ok, detail) => check(out, `kept.${name}`, ok, detail);
  let app = null, page = null;

  /** A frame is on screen when every iframe element above it is. */
  const onScreen = async (frame) => { for (let f = frame; f.parentFrame(); f = f.parentFrame()) { if (!(await (await f.frameElement()).isVisible().catch(() => false))) { return false; } } return true; };
  /** The webviews drawing a Codex composer. A chat with a conversation carries neither the "ChatGPT" title nor "Ask Codex". */
  const composers = async () => { const found = []; for (const f of page.frames()) { if (/vscode-webview:/.test(f.url()) && await f.evaluate(() => !!document.querySelector('button[aria-label="Change permissions"]')).catch(() => false)) { found.push(f); } } return found; };
  /** Each chat's first message is its title in Codex's own history list. */
  const TITLE = { "A1 kept": "codex message C1 kept", "B1 kept": "codex message B1 kept" };
  const PICKED_TITLE = "codex message B1 kept picked-chat";
  /** A window reload brings a Codex tab back empty (also without our extension): reopen the chat from Codex's history. */
  const fromHistory = async (title) => {
    await palette(page, "Codex: Open Codex Sidebar", 5000);
    for (const end = Date.now() + 30000; Date.now() < end; await sleep(1500)) {
      for (const f of await composers()) {
        if (!(await onScreen(f))) { continue; }
        const back = f.getByRole("button", { name: "Back", exact: true }).first();
        if (await back.count().catch(() => 0)) { await back.click({ timeout: 3000 }).catch(() => undefined); await sleep(1500); }
        const item = f.getByRole("button", { name: title, exact: true }).first();
        const all = f.getByRole("button", { name: /^View all/ }).first();
        if (!(await item.count().catch(() => 0)) && await all.count().catch(() => 0)) { await all.click({ timeout: 3000 }).catch(() => undefined); await sleep(1500); }
        if (!(await f.getByRole("button", { name: "Archive chat" }).count().catch(() => 0)) || !(await item.count().catch(() => 0))) { continue; }
        await item.click({ timeout: 5000 }).catch(() => undefined); await sleep(5000);
        if (await f.evaluate((t) => document.body.innerText.includes(t) && /You said/.test(document.body.innerText), title).catch(() => false)) { return f; }
      }
    }
    await screenshot(page, "kept-history-not-found");
    return null;
  };
  /** Bring the Codex chat tab whose conversation holds `marker` to the front, as a person clicks through their tabs. */
  const chatTab = async (marker, title = TITLE[marker]) => {
    await palette(page, "View: Close Primary Side Bar", 500); await palette(page, "View: Close Secondary Side Bar", 500);
    const end = Date.now() + 20000;
    while (Date.now() < end) {
      const tabs = page.locator(".editor-group-container .tabs-container .tab");
      for (let i = 0; i < await tabs.count(); i++) {
        await tabs.nth(i).click({ timeout: 3000 }).catch(() => undefined); await sleep(1500);
        for (const f of await composers()) { if (await onScreen(f) && await f.evaluate((m) => document.body.innerText.includes(m) && /You said/.test(document.body.innerText), marker).catch(() => false)) { return f; } }
      }
      await sleep(1000);
    }
    const reopened = await fromHistory(title);
    if (reopened) { log(`reopenedFromHistory.${Date.now()}`, { title }); return reopened; }
    log(`chatTab.notFound.${marker}`, { tabs: await page.locator(".tabs-container .tab").allInnerTexts().catch(() => []), codexViews: await Promise.all((await composers()).map(async (f) => ({ onScreen: await onScreen(f), text: await f.evaluate(() => document.body.innerText.replace(/\s+/g, " ").slice(0, 160)).catch(() => null) }))) });
    await screenshot(page, "kept-tab-not-found");
    return null;
  };
  const awaitNew = async (kind, known) => { const end = Date.now() + 60000; while (Date.now() < end) { const f = (await frames(page))[kind].find((x) => !known.includes(x)); if (f) { return f; } await sleep(700); } return null; };
  const newCodex = async () => { const before = (await frames(page)).codex; await palette(page, "Nexus Hub: New Codex Agent", 6000); const f = await awaitNew("codex", before); if (f) { await dismissCodexTour(f); await sleep(2000); } return f; };
  const newClaude = async () => { const before = (await frames(page)).claude; await palette(page, "Claude Code: Open in New Tab", 5000); const f = await awaitNew("claude", before); if (f) { await sleep(2000); } return f; };
  /** Send one message and return the person's turn as the real Codex server got it. */
  const turnOf = async (frame, text) => {
    const at = Date.now(); await sendCodex(frame, text); await sleep(12000);
    const turn = settingsTraffic(at, /^turn\/start$/).filter((x) => x.model && !/luna/.test(x.model)).at(-1);
    if (!turn) { return null; }
    // A follow-up turn states no values of its own: the thread's last stated or confirmed one then applies.
    const stated = settingsTraffic(0).filter((x) => x.threadId === turn.threadId && x.at <= turn.at);
    const last = (read) => stated.map(read).filter((v) => v !== undefined && v !== null).at(-1) ?? null;
    return { thread: turn.threadId, approvalPolicy: last((x) => x.settings?.approvalPolicy ?? x.approvalPolicy), sandbox: JSON.stringify(last((x) => x.settings?.sandboxPolicy ?? x.sandboxPolicy ?? x.settings?.permissions ?? x.permissions)) };
  };
  /** Nothing asks again: no card, no confirm button in the panel, no modal of the editor. */
  const noSecondAsk = async (tag) => {
    await palette(page, "Nexus Hub: Open Settings", 2500);
    // A slow window draws the panel late; what is judged is what it shows once it is there.
    let panel = null;
    for (let i = 0; !panel && i < 20; i++) { panel = (await frames(page)).nexus; if (!panel) { await sleep(1500); } }
    const drawn = Date.now();
    const selected = () => panel.evaluate(() => document.querySelector('button[data-setting="approvals"][aria-checked="true"]')?.getAttribute("data-value") ?? null).catch(() => null);
    // Until a mode is drawn as selected the panel has nothing to say, and "no question" would prove nothing.
    if (panel) { while (Date.now() - drawn < 30000 && !(await selected())) { await sleep(250); } log(`${tag}.panelModeDrawnAfterMs`, Date.now() - drawn); await sleep(1500); }
    const state = panel ? await panel.evaluate(() => ({ card: !!document.querySelector(".confirm-dialog"), buttons: [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm|^Apply$/.test(t)), selected: document.querySelector('button[data-setting="approvals"][aria-checked="true"]')?.getAttribute("data-value") ?? null })).catch(() => null) : null;
    const modal = await page.locator(".monaco-dialog-box").count();
    ck(`${tag}.noSecondConfirmation`, !!state && state.selected !== null && !state.card && state.buttons.length === 0 && modal === 0, { ...state, editorModals: modal });
    ck(`${tag}.panelStillFullAuto`, state?.selected === "full-auto", state?.selected ?? null);
  };
  /** A dialog of the editor would be a question the person has to answer: fail on it, keep its words, then close it. */
  const noDialog = async (where) => {
    await sleep(3000);
    const box = page.locator(".monaco-dialog-box");
    if (!(await box.count())) { return; }
    const text = (await box.first().innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 400);
    await screenshot(page, `kept-${where}-dialog`);
    ck(`${where}.noEditorDialog`, false, text);
    await page.keyboard.press("Escape"); await sleep(1500);
  };
  /** A chat that never saw the click: a new Codex chat and a new Claude chat run without asking. */
  const freshChatsFollow = async (tag, folder = "workspace") => {
    const codex = await newCodex();
    if (!codex) { ck(`${tag}.newCodex.opened`, false, "no new Codex chat"); } else {
      const chip = (await codexUi(codex)).permission;
      ck(`${tag}.newCodex.chip`, FOLLOWS.test(chip ?? ""), chip);
      const turn = await turnOf(codex, `codex message new ${tag}`);
      ck(`${tag}.newCodex.turnRunsWithoutAsking`, turn?.approvalPolicy === "never" && /danger/i.test(turn.sandbox), { chip, turn });
    }
    const claude = await newClaude();
    if (!claude) { ck(`${tag}.newClaude.opened`, false, "no new Claude chat"); } else {
      // The command runs in the window's own folder: the file must appear there, was not there before, and not in the other one.
      const file = path.join(RIG, folder, `rig-kept-${tag}.txt`), other = path.join(RIG, folder === "workspace" ? "workspace-b" : "workspace", `rig-kept-${tag}.txt`);
      fs.rmSync(file, { force: true }); fs.rmSync(other, { force: true });
      ck(`${tag}.newClaude.fileNotThereBefore`, !fs.existsSync(file) && !fs.existsSync(other), { folder });
      await noDialog(`${tag}.newClaude`);
      await sendClaude(claude, `RUNTOOL: touch rig-kept-${tag}.txt`);
      // Up to 30 s for the file; a question at any time fails. A slow command is counted, never hidden.
      const sent = Date.now(); let asked = false, ranMs = null;
      while (Date.now() - sent < 10000 || (!asked && ranMs === null && Date.now() - sent < 30000)) {
        asked ||= await claude.evaluate(() => /Allow this/i.test(document.body.innerText.slice(-700)));
        if (ranMs === null && fs.existsSync(file)) { ranMs = Date.now() - sent; }
        await sleep(250);
      }
      if (ranMs !== null && ranMs > 9000) { (out.slowCommands ??= []).push({ id: `kept.${tag}.newClaude`, ms: ranMs }); console.log(`SLOW FIRST COMMAND ${ranMs} kept.${tag}.newClaude`); }
      const ran = ranMs !== null, label = (await claudeUi(claude).catch(() => null))?.mode ?? null;
      const ranElsewhere = fs.existsSync(other);
      ck(`${tag}.newClaude.runsWithoutAsking`, ran && !ranElsewhere && !asked, { ran, ranMs, ranElsewhere, folder, asked, label });
    }
    await screenshot(page, `kept-${tag}`);
  };
  /** Every open Codex composer with the conversation it draws and what its chip says. */
  const chips = async () => Promise.all((await composers()).map(async (f) => ({ shows: (await f.evaluate(() => (/(A1|B1) kept/.exec(document.body.innerText)?.[0]) ?? null).catch(() => null)), chip: (await codexUi(f).catch(() => null))?.permission ?? null })));
  /** The Codex composer drawn inside `rect` (or, without one, outside every editor group), and whether a Codex page is there at all. */
  const codexAt = async (rect, groups) => {
    const inside = (b, r) => { const x = b.x + b.width / 2, y = b.y + b.height / 2; return x > r.x && x < r.x + r.width && y > r.y && y < r.y + r.height; };
    let there = false;
    for (const f of page.frames()) {
      if (!/vscode-webview:/.test(f.url()) || !/extensionId=openai\.chatgpt/i.test(f.url()) && !/extensionId=openai\.chatgpt/i.test(f.parentFrame()?.url() ?? "")) { continue; }
      if (!(await onScreen(f).catch(() => false))) { continue; }
      const box = await (await f.frameElement()).boundingBox().catch(() => null);
      if (!box || !(rect ? inside(box, rect) : !groups.some((g) => inside(box, g)))) { continue; }
      there = true;
      if (await f.evaluate(() => !!document.querySelector('button[aria-label="Change permissions"]')).catch(() => false)) { return { page: true, frame: f }; }
    }
    return { page: there, frame: null };
  };
  /**
   * Every open Codex chat as a person sees it: each tab is brought to the front and given time to draw its label. After a
   * window reload a Codex page needs about 6 s on screen, and it stops drawing while its tab is hidden, so a page that was
   * only passed by has no label yet. A Codex tab that never draws one is listed with a null chip.
   */
  const chipsOnScreen = async () => {
    const seen = [], containers = page.locator(".editor-group-container");
    const read = async (where, at) => seen.push({ where, picked: at.frame ? await at.frame.evaluate((t) => document.body.innerText.includes(t) && /You said/.test(document.body.innerText), PICKED_TITLE).catch(() => false) : false, chip: at.frame ? (await codexUi(at.frame).catch(() => null))?.permission ?? null : null });
    const groups = [];
    for (let g = 0; g < await containers.count(); g++) { const box = await containers.nth(g).boundingBox(); if (box) { groups.push(box); } }
    const side = await codexAt(null, groups);
    if (side.page) { await read("side bar", side); }
    for (let g = 0; g < await containers.count(); g++) {
      const tabs = containers.nth(g).locator(".tabs-container .tab");
      for (let i = 0; i < await tabs.count(); i++) {
        // The left end of the tab: its close button is never under the mouse.
        await tabs.nth(i).click({ timeout: 5000, position: { x: 18, y: 12 } }); await sleep(1500);
        const rect = await containers.nth(g).boundingBox();
        let at = await codexAt(rect, groups);
        if (!at.page) { continue; }
        for (const end = Date.now() + 20000; !at.frame && Date.now() < end;) { await sleep(500); at = await codexAt(rect, groups); }
        await sleep(1000);
        await read(`group ${g + 1} tab ${i + 1}`, at);
      }
    }
    return seen;
  };
  /**
   * The two chats opened before. `picked` names the chat where the person chose "Ask for approval", if any: it must keep
   * that; every other one follows the panel. After a reload the vendor may draw another conversation in an earlier tab;
   * a chat that cannot be found again is listed as such, and the new chats below then stand for "follows the panel".
   */
  const threads = {};
  const openChats = async (tag, { picked = null, mustFind = [] } = {}) => {
    for (const [name, marker] of [["chatB", "B1 kept"], ["chatA", "A1 kept"]]) {
      const chat = await chatTab(marker);
      if (!chat) {
        if (mustFind.includes(name)) { ck(`${tag}.${name}.found`, false, `no chat tab shows ${marker}`); }
        else { limit(out, `kept.${tag}.${name}.tabNotRestored`, true, `after the reload no Codex tab shows "${marker}"`); }
        continue;
      }
      const [wantedChip, policy] = name === picked ? [PICKED, "on-request"] : [FOLLOWS, "never"];
      const seen = await until(() => codexUi(chat), (v) => wantedChip.test(v.permission), 8000, 500);
      ck(`${tag}.${name}.chip`, seen.ok, { shows: seen.value?.permission ?? null, wanted: String(wantedChip) });
      const turn = await turnOf(chat, `codex message ${name} ${tag}`);
      ck(`${tag}.${name}.sameThread`, !!turn && turn.thread === threads[name], { thread: turn?.thread ?? null, wanted: threads[name] ?? null });
      ck(`${tag}.${name}.turn`, turn?.approvalPolicy === policy, { wanted: policy, turn });
    }
  };

  try {
    app = await launchCode(); page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(12000);
    const ctx = await ownerSetup(page, out, "kept", { quick: true });
    // Chat A is the one ownerSetup opened; give both chats a text that tells their tabs apart.
    threads.chatA = (await turnOf(ctx.codex, "codex message A1 kept"))?.thread;
    const b = await newCodex();
    if (!b) { ck("chatB.opened", false, "no second Codex chat"); return; }
    threads.chatB = (await turnOf(b, "codex message B1 kept"))?.thread;

    // ---- the one confirmation ----------------------------------------------------------------------------------------
    await palette(page, "Nexus Hub: Open Settings", 2000);
    const nexus = (await frames(page)).nexus;
    await realClick(page, nexus, 'button[data-setting="approvals"][data-value="full-auto"]'); await sleep(2500);
    const hadCard = await nexus.locator(".confirm-dialog button.confirm-primary").count();
    ck("confirm.cardShownOnce", hadCard === 1, hadCard);
    if (hadCard) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    const confirmedAt = Date.now(); out["kept.confirmedAt"] = new Date(confirmedAt).toISOString();
    await sleep(8000);

    await openChats("confirmed", { mustFind: ["chatA", "chatB"] });

    // ---- window reload ------------------------------------------------------------------------------------------------
    const reload = async () => { await palette(page, "Developer: Reload Window", 2000); await sleep(40000); page = await app.firstWindow(); page.setDefaultTimeout(20000); };
    await reload();
    await noSecondAsk("reload");
    await openChats("reload", { mustFind: ["chatB"] });
    await freshChatsFollow("reload");

    // ---- editor restart -------------------------------------------------------------------------------------------------
    await app.close().catch(() => undefined); app = null; killPids(); await sleep(5000);
    // killPids also ends the stand-in model server: without a new one no chat gets an answer.
    startFake();
    app = await launchCode(); page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(30000);
    await clickDialog(page, /Trust/).catch(() => undefined);
    await noSecondAsk("restart");
    await openChats("restart");
    await freshChatsFollow("restart");

    // ---- second window -----------------------------------------------------------------------------------------------
    const first = page;
    page = await openSecondWindow(app); await page.bringToFront(); await clickDialog(page, /Trust/).catch(() => undefined);
    await noSecondAsk("secondWindow");
    await freshChatsFollow("secondWindow", "workspace-b");
    await page.close().catch(() => undefined); page = first; await page.bringToFront();

    // ---- a chat opened after the grant's lifetime ----------------------------------------------------------------------
    const wait = confirmedAt + GRANT_LIFETIME_MS + 60000 - Date.now();
    log("waitForGrantExpiryMs", Math.max(0, wait));
    if (wait > 0) { await sleep(wait); }
    out["kept.minutesSinceConfirmation"] = Math.round((Date.now() - confirmedAt) / 60000);
    await noSecondAsk("after15min");
    await freshChatsFollow("after15min");

    // ---- a stricter pick inside one chat ------------------------------------------------------------------------------
    const b2 = await newCodex();
    if (!b2) { ck("pick.opened", false, "no Codex chat to pick in"); return; }
    threads.picked = (await turnOf(b2, PICKED_TITLE))?.thread;
    log("chips.beforePick", await chips());
    await b2.locator('button[aria-label="Change permissions"]').first().click({ timeout: 8000 }); await sleep(900);
    await b2.locator("[role=menuitem]").filter({ hasText: /^Ask for approval/ }).first().click({ timeout: 8000 }); await sleep(3000);
    log("chips.afterPick", await chips());
    const otherChats = async (tag) => {
      const seen = await chipsOnScreen();
      log(`${tag}.openCodexChats`, seen);
      const others = seen.filter((c) => !c.picked);
      ck(`${tag}.otherOpenChatsKeepFollowing`, others.length > 0 && others.every((c) => FOLLOWS.test(c.chip ?? "")), others);
    };
    const pickedChat = async (tag) => {
      const chat = await chatTab("B1 kept picked-chat", PICKED_TITLE);
      if (!chat) { ck(`${tag}.picked.found`, false, "no chat tab shows B1 kept"); return; }
      const chip = (await codexUi(chat)).permission;
      ck(`${tag}.picked.chip`, PICKED.test(chip ?? ""), chip);
      const turn = await turnOf(chat, `codex message picked ${tag}`);
      ck(`${tag}.picked.turn`, turn?.approvalPolicy === "on-request", { turn });
      ck(`${tag}.picked.sameThread`, !!turn && turn.thread === threads.picked, { thread: turn?.thread ?? null, wanted: threads.picked ?? null });
    };
    await otherChats("pick");
    await pickedChat("pick");
    await reload();
    await noSecondAsk("pickReload");
    await pickedChat("pickReload");
    await otherChats("pickReload");
    await freshChatsFollow("pickReload");
  } finally { if (app) { await app.close().catch(() => undefined); } killPids(); }
}
