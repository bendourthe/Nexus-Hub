// The owner's real Codex state (2026-12-23): a saved "Full access" pick from Codex's own menu, an open chat, a blank
// session with no message, and a new one. Do the chips and effort labels follow the panel, does the first turn carry
// what the label says, and does one confirmation survive a window reload with no further step?
import { sleep, check, screenshot } from "./lib.mjs";
import { palette, frames, sendCodex } from "./drive.mjs";
import { realClick, effortState } from "./panel.mjs";
import { codexUi, until, dismissCodexTour } from "./owner-lib.mjs";
import { settingsTraffic } from "./tapread.mjs";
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
    for (const [name, value] of Object.entries(now)) { ck(`${tag}.${name}.chip`, !!value && NEXUS_CHIP[mode].test(value.chip), { shows: value?.chip ?? null, wanted: String(NEXUS_CHIP[mode]) }); }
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
  for (const [name, value] of Object.entries(effort)) { ck(`effort.low.${name}`, /low|light/i.test(value?.effort ?? ""), value); }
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

  // One confirmation survives a window reload.
  await panel('button[data-setting="approvals"][data-value="full-auto"]');
  await palette(page, "Developer: Reload Window", 25000);
  await palette(page, "Nexus Hub: Open Settings", 3000);
  let after = (await frames(page)).nexus;
  for (let i = 0; !after && i < 10; i++) { await sleep(2000); after = (await frames(page)).nexus; }
  const buttons = after ? await after.evaluate(() => [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm/.test(t))) : null;
  ck("reload.noConfirmButton", Array.isArray(buttons) && buttons.length === 0, buttons);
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
  ck("reload.confirmationStillApplies", later.some((x) => x.method === "thread/settings/update" && x.approvalPolicy === "never"), later.filter((x) => x.method === "thread/settings/update"));
}
