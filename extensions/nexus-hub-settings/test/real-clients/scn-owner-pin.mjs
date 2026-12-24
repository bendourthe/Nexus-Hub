// A person who once picked a mode in the Codex chat's own permission dropdown: does the panel's approval mode still
// reach that chat's chip? The vendor keeps that pick ("agent-mode-by-host-id") per host, above the thread's own state.
// Runs after a clean install (same preparation as the clean scenario).
import { sleep, check, screenshot } from "./lib.mjs";
import { palette } from "./drive.mjs";
import { confirmState, realClick, approvalState } from "./panel.mjs";
import { codexUi, until, dismissCodexTour } from "./owner-lib.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { NEXUS_CHIP, OWN_CHIP } from "./chips.mjs";

export async function ownerPinScenario(page, out) {
  const ctx = await ownerSetup(page, out, "pin", { quick: true });
  const log = (k, v) => { out[`pin.${k}`] = v; console.log("[pin]", k, JSON.stringify(v).slice(0, 600)); };
  const ck = (name, ok, detail) => check(out, `pin.${name}`, ok, detail);
  const { nexus } = ctx;
  const chip = async (frame) => (await codexUi(frame)).permission;
  const setPanel = async (value) => {
    await palette(page, "Nexus Hub: Open Settings", 1500);
    await realClick(page, nexus, `button[data-setting="approvals"][data-value="${value}"]`); await sleep(2500);
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    await sleep(6000);
    log(`panel.${value}`, await approvalState(nexus));
  };
  /** The person opens the chip's menu in the Codex chat and picks one entry. */
  const pick = async (frame, label) => {
    await frame.locator('button[aria-label="Change permissions"]').first().click({ timeout: 8000 });
    await sleep(900);
    await frame.locator('[role=menuitem]').filter({ hasText: new RegExp(`^${label}`) }).first().click({ timeout: 8000 });
    await sleep(1500);
    // Choosing Full access opens the vendor's own warning dialog; a person confirms it.
    const confirmButton = frame.locator('button').filter({ hasText: /Confirm/ }).first();
    if (await confirmButton.count()) { await confirmButton.click({ timeout: 5000 }); }
    await sleep(2500);
  };
  const settle = async (name, wanted) => {
    const first = await until(() => codexUi(ctx.codex), (v) => wanted.test(v.permission), 5000, 250);
    const more = first.ok ? first : await until(() => codexUi(ctx.codex), (v) => wanted.test(v.permission), 25000, 500);
    ck(name, first.ok, { shows: first.value?.permission ?? null, wanted: String(wanted), eventually: more.ok ? "yes (after 5 s)" : `no: ${more.value?.permission ?? null}` });
  };

  log("baseline", { claude: undefined, codexChip: await chip(ctx.codex) });
  // 1. Nexus alone: Fully automated, then Manual (no pick by a person).
  await setPanel("full-auto"); await settle("noPick.fullAuto.showsNexusFullyAutomated", NEXUS_CHIP["full-auto"]);
  await setPanel("manual"); await settle("noPick.manual.showsNexusManual", NEXUS_CHIP.manual);
  await screenshot(page, "pin-1-no-pick-manual");
  // 2. The person picks "Full access" in the Codex dropdown, then Nexus switches to Manual.
  await pick(ctx.codex, "Full access");
  await settle("personPickedFullAccess.showsFullAccess", OWN_CHIP["full-auto"]);
  await setPanel("manual");
  await settle("personPickedFullAccess.thenPanelManual.showsNexusManual", NEXUS_CHIP.manual);
  await screenshot(page, "pin-2-picked-full-then-manual");
  // A new chat in a second view of the same host.
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
  const side = (await (await import("./drive.mjs")).frames(page)).codex.find((f) => f !== ctx.codex);
  if (side) { await dismissCodexTour(side); await sleep(1500); }
  log("newChatChipAfterPickThenManual", side ? await chip(side) : null);
  ck("personPickedFullAccess.thenPanelManual.newChatShowsNexusManual", !!side && NEXUS_CHIP.manual.test((await chip(side)) ?? ""), { shows: side ? await chip(side) : null });
  // 3. The person picks "Ask for approval", then Nexus switches to Fully automated.
  await pick(ctx.codex, "Ask for approval");
  await settle("personPickedAsk.showsAskForApproval", OWN_CHIP.manual);
  await setPanel("full-auto");
  await settle("personPickedAsk.thenPanelFullAuto.showsNexusFullyAutomated", NEXUS_CHIP["full-auto"]);
  await screenshot(page, "pin-3-picked-ask-then-full-auto");
  await setPanel("manual");
}
