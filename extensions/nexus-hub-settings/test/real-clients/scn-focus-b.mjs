// Focus check b: a confirmation card is open in the panel; the person leaves the window, comes back and presses Escape.
// The card must have the keyboard again, Escape must cancel it, and nothing may change.
import path from "node:path";
import { RIG, REPO, sleep, seed, startFake, launchCode, killPids, killRigProcesses, check, screenshot } from "./lib.mjs";
import { resetState, palette, waitFrames, frames, acceptDialog, sendClaude } from "./drive.mjs";
import { instrument, realClick, approvalState } from "./panel.mjs";
import { buildVsix, cleanInstall, mirrorOwnerBaseline, claudeUi } from "./owner-lib.mjs";

export async function focusScenario(out) {
  const log = (k, v) => { out[k] = v; console.log("[focus-b]", k, JSON.stringify(v).slice(0, 700)); };
  const vsix = path.join(RIG, "build", "nexus-current.vsix");
  buildVsix(path.resolve(REPO), vsix);
  await cleanInstall(vsix);
  killRigProcesses(); seed(); resetState(); mirrorOwnerBaseline(); startFake();
  const app = await launchCode();
  try {
    const page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(15000);
    await acceptDialog(page, /Trust folder/);
    const known = (await frames(page)).claude;
    await palette(page, "Claude Code: Open in New Tab", 3000);
    let claude = null;
    for (const end = Date.now() + 60000; !claude && Date.now() < end; await sleep(700)) { claude = (await frames(page)).claude.find((f) => !known.includes(f)) ?? null; }
    if (!claude) { throw new Error("no new claude webview"); }
    await acceptDialog(page, /Trust folder/); await sleep(1500);
    await sendClaude(claude, "message F1"); await sleep(9000);
    await palette(page, "Nexus Hub: Open Settings", 3000);
    const nexus = (await waitFrames(page, "nexus", 1, 20000)).nexus; await instrument(nexus); await sleep(3000);
    await realClick(page, nexus, 'button[data-setting="approvals"][data-value="manual"]'); await sleep(1500);
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    await sleep(9000);
    const state = async () => ({ ...(await nexus.evaluate(() => { const d = document.querySelector(".confirm-dialog"), a = document.activeElement; return { card: !!d, hasFocus: document.hasFocus(), keyboardInCard: !!d && d.contains(a), active: a ? `${a.tagName.toLowerCase()} ${a.getAttribute("data-focus") ?? a.className}` : null }; })), selected: (await approvalState(nexus)).selected, claude: (await claudeUi(claude).catch(() => null))?.mode ?? null });
    const before = await state(); log("beforeClick", before);
    await realClick(page, nexus, 'button[data-setting="approvals"][data-value="full-auto"]'); await sleep(2500);
    const open = await state(); log("cardOpen", open);
    check(out, "focusb.cardOpensWithKeyboard", open.card && open.keyboardInCard && open.hasFocus, open);
    await screenshot(page, "focusb-card-open");
    // Leave: another window of the same (rig) editor process takes the focus.
    await app.evaluate(({ BrowserWindow }) => { globalThis.rigMain = BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0]; const other = new BrowserWindow({ width: 500, height: 300 }); globalThis.rigOther = other; other.loadURL("about:blank"); other.show(); other.focus(); });
    await sleep(4000);
    const away = await state(); log("away", away);
    check(out, "focusb.windowWasLeft", !away.hasFocus, away);
    await app.evaluate(() => { globalThis.rigOther.destroy(); globalThis.rigMain.show(); globalThis.rigMain.focus(); });
    await sleep(3000);
    const back = await state(); log("back", back);
    check(out, "focusb.cardStillOpenWithKeyboardOnReturn", back.card && back.hasFocus && back.keyboardInCard, back);
    await page.keyboard.press("Escape"); await sleep(5000);
    const after = await state(); log("afterEscape", after);
    await screenshot(page, "focusb-after-escape");
    check(out, "focusb.escapeCancels", !after.card, after);
    check(out, "focusb.nothingChanged", after.selected === before.selected && after.claude === before.claude, { before, after });
  } finally { await app.close().catch(() => undefined); killPids(); }
}
