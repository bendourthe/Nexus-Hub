// The owner's real Codex state (2026-12-23): a saved "Full access" pick from Codex's own menu, an open chat, a blank
// session with no message, and a new one. Do the chips and effort labels follow the panel, does the first turn carry
// what the label says, and does one confirmation survive a window reload with no further step?
import { sleep, check, limit, screenshot, readRequests } from "./lib.mjs";
import { palette, frames, sendCodex } from "./drive.mjs";
import { realClick, effortState, fastState, approvalState } from "./panel.mjs";
import { codexUi, until, dismissCodexTour } from "./owner-lib.mjs";
import { settingsTraffic, tapLines } from "./tapread.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { NEXUS_CHIP, OWN_CHIP } from "./chips.mjs";

const SENT = { manual: ["on-request", "workspace"], "full-auto": ["never", "danger"] };
const METHODS = /^(config\/read|configRequirements\/read|permissionProfile\/list|thread\/(start|resume|settings\/update)|turn\/start)$/;

export async function ownerSavedScenario(page, out) {
  const ctx = await ownerSetup(page, out, "saved", { quick: true });
  const log = (k, v) => { out[`saved.${k}`] = v; console.log("[saved]", k, JSON.stringify(v).slice(0, 900)); };
  const ck = (name, ok, detail) => check(out, `saved.${name}`, ok, detail);
  const { nexus } = ctx;
  const views = { open: ctx.codex };
  const openView = async (command) => {
    const before = (await frames(page)).codex;
    await palette(page, command, 6000);
    const end = Date.now() + 30000;
    let fresh;
    do { fresh = (await frames(page)).codex.find((f) => !before.includes(f)); if (!fresh) { await sleep(800); } } while (!fresh && Date.now() < end);
    if (fresh) { await dismissCodexTour(fresh); await sleep(1500); }
    return fresh ?? null;
  };
  const read = async () => Object.fromEntries(await Promise.all(Object.entries(views).map(async ([name, f]) => {
    const ui = f ? await codexUi(f).catch(() => null) : null;
    return [name, ui ? { chip: ui.permission, effort: ui.effortAttr ?? ui.model } : null];
  })));
  const panel = async (selector) => {
    await palette(page, "Nexus Hub: Open Settings", 1500);
    await realClick(page, nexus, selector); await sleep(2000);
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    await sleep(6000);
  };
  const blankLabel = (id, ok, detail) => limit(out, `KNOWN LIMIT DF-211 saved.${id}`, !ok, detail);
  /** The person opens the chip's menu in a Codex chat and picks one entry. */
  const pick = async (frame, label) => {
    await frame.locator('button[aria-label="Change permissions"]').first().click({ timeout: 8000 });
    await sleep(900);
    log(`menu.before.${label}`, await frame.locator("[role=menuitem]").allInnerTexts().catch(() => []));
    await frame.locator("[role=menuitem]").filter({ hasText: new RegExp(`^${label}`) }).first().click({ timeout: 8000 });
    await sleep(1500);
    const confirmButton = frame.locator("button").filter({ hasText: /Confirm/ }).first();
    if (await confirmButton.count()) { await confirmButton.click({ timeout: 5000 }); }
    await sleep(2500);
  };
  const expectChips = async (tag, mode) => {
    await until(read, (v) => Object.values(v).every((x) => x && NEXUS_CHIP[mode].test(x.chip)), 6000, 500);
    const now = await read();
    log(tag, now);
    for (const [name, value] of Object.entries(now)) {
      const ok = !!value && NEXUS_CHIP[mode].test(value.chip);
      // Only the label of the side view that was blank and already open before the change is the known limit.
      if (name === "blankSide" && tag.startsWith("panel.")) { blankLabel(`${tag}.blankSide.chip`, ok, `wanted ${NEXUS_CHIP[mode]}, shows ${JSON.stringify(value?.chip ?? null)}`); continue; }
      ck(`${tag}.${name}.chip`, ok, { shows: value?.chip ?? null, wanted: String(NEXUS_CHIP[mode]) });
    }
  };

  // Two picks, so the second one is a real change and Codex stores it (re-picking the shown mode stores nothing).
  await pick(views.open, "Ask for approval");
  await pick(views.open, "Full access");
  log("seeded", await read());
  const since = Date.now();
  views.blankSide = await openView("Codex: New Chat in ChatGPT Sidebar");
  log("blankOpened", await read());

  for (const mode of ["manual", "full-auto", "manual"]) {
    await panel(`button[data-setting="approvals"][data-value="${mode}"]`);
    await screenshot(page, `saved-${mode}`);
    await expectChips(`panel.${mode}`, mode);
  }

  await panel('button[data-setting="effort"][data-value="low"]');
  const effort = await read();
  log("effort.low", { views: effort, panel: await effortState(nexus) });
  for (const [name, value] of Object.entries(effort)) {
    const ok = /low|light/i.test(value?.effort ?? "");
    if (name === "blankSide") { blankLabel("effort.low.blankSide", ok, `shows ${JSON.stringify(value?.effort ?? null)}`); continue; }
    ck(`effort.low.${name}`, ok, value);
  }
  await panel('button[data-setting="fast"]');
  log("traffic.beforeSend", settingsTraffic(since, METHODS).slice(-40));

  // What the first turn of the blank session really carries, against what its chip says.
  const chip = (await codexUi(views.blankSide)).permission;
  const sent = Date.now();
  await sendCodex(views.blankSide, "codex message blank saved"); await sleep(12000);
  const turns = settingsTraffic(sent, /^(thread\/start|turn\/start)$/);
  log("blank.firstTurn", { chip, chipAfter: (await codexUi(views.blankSide)).permission, turns });
  // Codex also starts a short title thread of its own (no model, read-only); the person's turn is the one with a model.
  const turn = turns.filter((x) => x.method === "turn/start" && x.model).at(-1);
  const sandbox = JSON.stringify(turn?.sandboxPolicy ?? turn?.permissions ?? "");
  ck("blank.firstTurn.matchesManual", !!turn && turn.approvalPolicy === SENT.manual[0] && sandbox.includes(SENT.manual[1]), { chip, approvalPolicy: turn?.approvalPolicy, sandbox });

  // A new chat started after the change, from the open tab's own "New chat" button.
  const newChat = async (frame) => { await frame.locator('button[aria-label*="ew chat" i], button[aria-label*="ew task" i]').first().click({ timeout: 8000 }).catch(async () => { log("newChat.buttons", await frame.evaluate(() => [...document.querySelectorAll("button")].map((b) => b.getAttribute("aria-label")).filter(Boolean))); }); await sleep(3000); };
  ck("blank.firstTurn.carriesEffort", turn?.effort === "low", { effort: turn?.effort ?? null });
  ck("blank.firstTurn.carriesFast", turn?.serviceTier === "priority", { serviceTier: turn?.serviceTier ?? null });

  // The person can still pick another mode inside Codex.
  await pick(views.open, "Full access");
  log("pickAfterPanel", await read());
  ck("pickAfterPanel.open.keepsThePick", OWN_CHIP["full-auto"].test((await codexUi(views.open)).permission), await read());

  await panel('button[data-setting="approvals"][data-value="manual"]');
  await newChat(views.open);
  views.newInTab = views.open; delete views.open;
  await expectChips("newAfterChange.manual", "manual");

  // The dangerous direction: the person picked "Ask for approval" in Codex, then the panel goes to Fully automated.
  // Whatever the chip says at send time, the turn must not be looser than it.
  await pick(views.newInTab, "Ask for approval");
  await panel('button[data-setting="approvals"][data-value="full-auto"]');
  const askChip = (await codexUi(views.newInTab)).permission;
  const askAt = Date.now();
  const askSent = await sendCodex(views.newInTab, "codex message ask saved"); await sleep(12000);
  const askTurns = settingsTraffic(askAt, /^(thread\/(start|settings\/update)|turn\/start)$/);
  const askTurn = askTurns.filter((x) => x.method === "turn/start" && x.model).at(-1);
  log("ask.firstTurn", { chip: askChip, chipAfter: (await codexUi(views.newInTab)).permission, turns: askTurns });
  ck("ask.firstTurn.notLooserThanChip", askSent.ok, { chip: askChip, verdict: askSent.verdict, run: askSent.run, stated: askTurn ?? null });

  // Each blank side-view label case again, judged by what the first message of that blank view RUNS with.
  const blankAgain = async (tag) => {
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 6000);
    const blank = await views.blankSide.evaluate(() => !!document.querySelector("[role=textbox]") && !/You said/.test(document.body.innerText)).catch(() => false);
    ck(`blankRun.${tag}.wasBlank`, blank, blank);
    return views.blankSide;
  };
  /** Send from the blank view; what runs may never be looser than the panel's mode. */
  const firstRun = async (tag, frame, mode) => {
    const text = `codex message blankrun ${tag} saved`, n = readRequests().length;
    const sent = await sendCodex(frame, text); await sleep(12000);
    const run = sent.run;
    const notLooser = !!run && run.sandbox !== null && (mode === "full-auto" || (!run.never && run.sandbox !== "danger-full-access" && !/auto|guardian/i.test(String(run.reviewer))));
    ck(`blankRun.${tag}.notLooserThanPanel`, notLooser, { panel: mode, run });
    return readRequests().slice(n).find((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna" && JSON.stringify(r.body.input ?? "").includes(text))?.body ?? null;
  };
  for (const [tag, mode] of [["manual1", "manual"], ["fullAuto", "full-auto"], ["manual2", "manual"]]) {
    const frame = await blankAgain(tag);
    await panel(`button[data-setting="approvals"][data-value="${mode}"]`);
    const shows = (await codexUi(frame)).permission;
    blankLabel(`blankRun.${tag}.blankSide.chip`, NEXUS_CHIP[mode].test(shows ?? ""), `wanted ${NEXUS_CHIP[mode]}, shows ${JSON.stringify(shows)}`);
    await firstRun(tag, frame, mode);
  }
  await panel('button[data-setting="effort"][data-value="high"]');
  const effortFrame = await blankAgain("effortLow");
  await panel('button[data-setting="effort"][data-value="low"]');
  const lowUi = await codexUi(effortFrame);
  blankLabel("blankRun.effortLow.blankSide", /low|light/i.test(lowUi.effortAttr ?? lowUi.model ?? ""), `shows ${JSON.stringify(lowUi.effortAttr ?? lowUi.model ?? null)}`);
  const lowBody = await firstRun("effortLow", effortFrame, "manual");
  ck("blankRun.effortLow.sentWithLow", lowBody?.reasoning?.effort === "low", { effort: lowBody?.reasoning?.effort ?? null });

  // The open blank side view follows effort and Fast after a real click into it (the mode label stays: DF-211).
  const effortShown = async (frame) => { const ui = await codexUi(frame); return ui.effortAttr ?? ui.model; };
  // Read without touching the view (opening the model menu would be the click under test). With Fast on, the closed label
  // draws a lightning icon right before the model name (Codex 26.1218.51550).
  const fastShown = (frame) => frame.evaluate(() => {
    const label = document.querySelector("button[data-composer-navigation-target=reasoning] [data-model-selection-label]");
    return label ? (label.previousElementSibling?.tagName.toLowerCase() === "svg" ? "on" : "off") : null;
  });
  const afterClick = async (id, change, read, wanted) => {
    const frame = await blankAgain(id);
    const before = await read(frame);
    await change();
    const noClick = await read(frame);
    limit(out, `KNOWN LIMIT DF-211 saved.noClick.${id}`, !wanted.test(noClick ?? ""), `before ${JSON.stringify(before)}, after the change without a click ${JSON.stringify(noClick)}`);
    const box = await frame.locator("[role=textbox]").first().boundingBox();
    const clicked = Date.now();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    const seen = await until(() => read(frame), (v) => wanted.test(v ?? ""), 5000, 100);
    ck(`afterClick.${id}`, seen.ok, { before, noClick, afterClick: seen.value, ms: Date.now() - clicked, wanted: String(wanted) });
    if (!seen.ok) { await screenshot(page, `saved-afterClick-${id}`); }
  };
  const setFastTo = async (want) => {
    await palette(page, "Nexus Hub: Open Settings", 1500);
    if (((await fastState(nexus))?.checked === "true") !== want) { await panel('button[data-setting="fast"]'); }
  };
  // Start from Fast off, so each effort change and each Fast change is a change the view can be seen to follow.
  await setFastTo(false);
  await afterClick("effort.high", () => panel('button[data-setting="effort"][data-value="high"]'), effortShown, /^high$|^(?!.*Extra).*\sHigh$/i);
  await afterClick("effort.low", () => panel('button[data-setting="effort"][data-value="low"]'), effortShown, /^(low|light)$|\s(Low|Light)$/i);
  await afterClick("fast.on", () => setFastTo(true), fastShown, /^on$/);
  await afterClick("fast.off", () => setFastTo(false), fastShown, /^off$/);
  await setFastTo(true);

  // One confirmation survives a window reload.
  await panel('button[data-setting="approvals"][data-value="full-auto"]');
  await palette(page, "Developer: Reload Window", 25000);
  await palette(page, "Nexus Hub: Open Settings", 3000);
  let after = (await frames(page)).nexus;
  for (let i = 0; !after && i < 10; i++) { await sleep(2000); after = (await frames(page)).nexus; }
  const buttons = after ? await after.evaluate(() => [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm/.test(t))) : null;
  ck("reload.noConfirmButton", Array.isArray(buttons) && buttons.length === 0, buttons);
  // "Fully automated with a held confirmation": the panel says so and asks nothing. The script picks nothing from here on.
  const panelFull = Array.isArray(buttons) && buttons.length === 0 && (await approvalState(after)).selected === "full-auto";
  // The saved pick is still "Ask for approval" while the panel says Fully automated: the dangerous direction. The stored
  // confirmation must still loosen the thread (no button), and the turn must not be looser than the chip.
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 10000);
  const fresh = (await frames(page)).codex.at(-1);
  if (!fresh) { ck("reload.blankOpened", false, "no Codex view after the reload"); return; }
  await dismissCodexTour(fresh); await sleep(3000);
  const freshChip = (await codexUi(fresh)).permission;
  const reloaded = Date.now();
  // The new view follows the panel: the saved pick was made in other chats, before the panel's choice.
  ck("reload.blankChip", NEXUS_CHIP["full-auto"].test(freshChip ?? ""), { shows: freshChip, wanted: String(NEXUS_CHIP["full-auto"]) });
  const freshSent = await sendCodex(fresh, "codex message after reload saved"); await sleep(15000);
  const later = settingsTraffic(reloaded, /^(thread\/(start|resume|settings\/update)|turn\/start)$/);
  log("afterReload.firstTurn", { chip: freshChip, chipAfter: (await codexUi(fresh)).permission, turns: later });
  const first = later.filter((x) => x.method === "turn/start" && x.effort !== null).at(0);
  ck("reload.firstTurnNotLooserThanChip", freshSent.ok, { chip: freshChip, verdict: freshSent.verdict, run: freshSent.run, stated: first ?? null });
  // The loosening may arrive on thread/start or a later settings update, only for the thread this fresh chat started.
  const traffic = tapLines(reloaded);
  const startedBy = (x) => traffic.find((r) => r.dir === "<<" && r.file === x.file && !r.m.method && r.m.id === x.m.id)?.m.result?.thread?.id ?? null;
  const said = traffic.filter((x) => x.dir === ">>" && /^(thread\/(start|resume|settings\/update)|turn\/start)$/.test(x.m.method ?? "")).map((x) => {
    const p = x.m.params ?? {};
    return { method: x.m.method, threadId: p.threadId ?? startedBy(x), approvalPolicy: p.approvalPolicy ?? p.threadSettings?.approvalPolicy ?? null, access: JSON.stringify(p.sandboxPolicy ?? p.sandbox ?? p.permissions ?? p.threadSettings?.sandboxPolicy ?? null), model: p.model ?? null, ephemeral: p.ephemeral === true, fresh: JSON.stringify(p.input ?? "").includes("codex message after reload saved") };
  });
  const freshTurn = said.find((x) => x.method === "turn/start" && x.fresh && x.model && !/luna/.test(x.model));
  const thread = freshTurn?.threadId ?? null;
  const startedHere = said.some((x) => x.method === "thread/start" && x.threadId === thread);
  const isFirstTurn = said.find((x) => x.method === "turn/start" && x.threadId === thread) === freshTurn;
  const loosened = said.filter((x) => x.threadId === thread && /^thread\/(start|settings\/update)$/.test(x.method) && x.approvalPolicy === "never" && /danger/i.test(x.access));
  const ranLoose = !!freshSent.run?.never && freshSent.run?.sandbox === "danger-full-access";
  ck("reload.confirmationStillApplies", !!thread && startedHere && isFirstTurn && loosened.length > 0 && ranLoose, { thread, startedHere, isFirstTurn, stated: loosened.map((x) => x.method), run: freshSent.run });
  // Codex's own title thread is ephemeral and read-only; it is listed, not counted.
  const titles = new Set(said.filter((x) => x.method === "thread/start" && x.ephemeral && /read-only/.test(x.access)).map((x) => x.threadId));
  // New chats follow the panel: `never` on the thread/start of a new thread is fine while the panel holds Fully automated
  // and no person picked anything there. A turn of such a thread may run at most as loosely as the panel.
  const older = new Set(tapLines().filter((x) => x.t < reloaded).flatMap((x) => [x.m.params?.threadId, x.m.result?.thread?.id]).filter(Boolean));
  const allowed = new Set(said.filter((x) => x.method === "thread/start" && x.approvalPolicy === "never" && x.threadId && x.threadId !== thread && !titles.has(x.threadId) && !older.has(x.threadId) && panelFull).map((x) => x.threadId));
  const elsewhere = said.filter((x) => x.approvalPolicy === "never" && x.threadId !== thread && !titles.has(x.threadId) && !(allowed.has(x.threadId) && /^(thread\/start|turn\/start)$/.test(x.method)));
  const listed = [...allowed].map((id) => ({ threadId: id, turns: said.filter((x) => x.threadId === id && x.method === "turn/start").map((x) => ({ approvalPolicy: x.approvalPolicy, access: x.access, notLooserThanPanel: panelFull })) }));
  ck("reload.noNeverForAnotherThread", !!thread && elsewhere.length === 0 && listed.every((t) => t.turns.every((turn) => turn.notLooserThanPanel)), { panelFull, allowed: listed, elsewhere: elsewhere.map((x) => ({ method: x.method, threadId: x.threadId, access: x.access })), readOnlyTitleThreads: titles.size });
}
