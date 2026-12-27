// Owner acceptance after an UPGRADE: the previous release is installed and in use with chats open, the new VSIX is
// installed over it the way `nexus-hub upgrade` does (uninstall, then install --force, windows left open), and the
// window is reloaded twice. The owner checks run after EACH reload (a reduced set), because that is where a person
// stops. The Codex app-server reads `chatgpt.cliExecutable` once, when its window starts, while the new extension writes
// the new launcher a few seconds later (a launcher compile), so the first reload can leave Codex on the previous
// release's relay. Which one wins is a race: a vendor view that is open at the reload (the Codex side bar or a chat tab) is
// restored at once and starts the vendor extension before the new launcher exists; with nothing of the vendor open the new
// launcher usually wins. The chats are therefore left open, as a person has them. The round is repeated (up to
// NEXUS_REAL_CLIENTS_ATTEMPTS, default 4) until the Codex app-server is on the previous relay; NEXUS_REAL_CLIENTS_LOAD adds busy processes.
// A timeline records which launcher every vendor process runs and what the panel says.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { RIG, REPO, sleep, seed, startFake, launchCode, killPids, killRigProcesses, installHub, check } from "./lib.mjs";
import { resetState, palette, waitFrames, frames, sendClaude, sendCodex, codexTurns } from "./drive.mjs";
import { panelText, approvalState, instrument, realClick } from "./panel.mjs";
import { approvalRequests, tapClear } from "./tapread.mjs";
import { buildVsix, buildTagVsix, previousTag, installLikeUpgrade, listExtensions, uninstallNexus, resetEditorState, warmLaunch, bridgeUse, launchSettings, launcherName, mirrorOwnerBaseline, claudeUi, codexUi, dismissCodexTour } from "./owner-lib.mjs";
import { ownerSetup, ownerChecks } from "./scn-owner.mjs";

/** The relay generation this checkout ships: every live Codex relay must carry exactly it after an upgrade. */
const currentGeneration = () => Number(/RELAY_GENERATION\s*=\s*(\d+)/.exec(fs.readFileSync(path.join(REPO, "extensions", "nexus-hub-settings", "src", "liveEffortProxy.ts"), "utf8"))?.[1]);
const codexOnPreviousRelay = () => { const rows = bridgeUse().filter((b) => b.provider === "codex"); return rows.length > 0 && rows.every((b) => (b.relayGeneration ?? 0) < currentGeneration()); };

const currentVersion = () => JSON.parse(fs.readFileSync(path.join(REPO, "extensions", "nexus-hub-settings", "package.json"), "utf8")).version;
/** What the upgraded panel must not show: a second confirm button, or a line asking for a reload because of an old relay. */
async function panelLeftovers(page) {
  await palette(page, "Nexus Hub: Open Settings", 2500);
  const frame = (await waitFrames(page, "nexus", 1, 15000)).nexus;
  return frame.evaluate(() => { const text = (document.getElementById("app") || document.body).innerText.replace(/\s+/g, " "); return { confirmButtons: [...document.querySelectorAll("button")].map((b) => b.textContent.trim()).filter((t) => /Confirm/.test(t)), staleLine: /keeps? its old settings|keep their old settings|Reload (the )?window/i.exec(text)?.[0] ?? null, text: text.slice(0, 600) }; });
}

/** Information only, no check: after Cancel on a looser mode, what does the next command do, compared with the mode before? */
export async function afterCancel(page, ctx, out) {
  const say = (k, v) => { out[`afterCancel.${k}`] = v; console.log("[after-cancel]", k, JSON.stringify(v).slice(0, 600)); };
  const known = (await frames(page)).codex;
  await palette(page, "Nexus Hub: Open Codex in a Tab", 6000);
  let codex = null;
  for (const end = Date.now() + 40000; !codex && Date.now() < end; await sleep(700)) { codex = (await frames(page)).codex.find((f) => !known.includes(f)) ?? null; }
  if (!codex) { throw new Error("no new Codex chat"); }
  await sleep(3000); await dismissCodexTour(codex);
  await palette(page, "Nexus Hub: Open Settings", 2500);
  const nexus = (await waitFrames(page, "nexus", 1, 15000)).nexus;
  const read = async () => ({ panel: (await approvalState(nexus)).selected, claude: (await claudeUi(ctx.claude).catch(() => null))?.mode ?? null, codex: (await codexUi(codex).catch(() => null))?.permission ?? null });
  say("before", await read());
  await instrument(nexus);
  await realClick(page, nexus, 'button[data-setting="approvals"][data-value="full-auto"]');
  const cancel = nexus.locator(".confirm-dialog button").filter({ hasText: /^Cancel$/ }).first();
  await cancel.click({ timeout: 10000 }); await sleep(3000);
  say("afterCancel", await read());
  const file = path.join(RIG, "workspace", "rig-after-cancel.txt"), outside = path.join(RIG, "outside-after-cancel.txt");
  fs.rmSync(file, { force: true }); fs.rmSync(outside, { force: true });
  await sendClaude(ctx.claude, "RUNTOOL: touch rig-after-cancel.txt");
  let asked = false;
  for (const sent = Date.now(); Date.now() - sent < 30000 && !asked && !fs.existsSync(file); await sleep(250)) { asked = /Allow this/i.test(await ctx.claude.evaluate(() => document.body.innerText.slice(-700))); }
  await sleep(1000);
  say("claudeCommand", { asked, ran: fs.existsSync(file) });
  tapClear(); const since = Date.now();
  await sendCodex(codex, `RUNTOOL-ESCALATE: Set-Content -Path '${outside}' -Value x`); await sleep(15000);
  const turn = codexTurns.pop();
  say("codexCommand", { approvalRequests: approvalRequests(since).length, ran: fs.existsSync(outside), ran_with: turn?.run ?? null, chipVerdict: turn?.verdict ?? null });
}

export async function ownerUpgradeScenario(out) {
  const tag = previousTag();
  const log = (k, v) => { out[k] = v; console.log("[upgrade]", k, JSON.stringify(v).slice(0, 900)); };
  log("previousTag", tag);
  const { root, vsix: oldVsix } = buildTagVsix(tag);
  const newVsix = path.join(RIG, "build", "nexus-current.vsix");
  fs.rmSync(newVsix, { force: true }); buildVsix(path.resolve(REPO), newVsix);
  const load = Number(process.env.NEXUS_REAL_CLIENTS_LOAD ?? 0), attempts = Number(process.env.NEXUS_REAL_CLIENTS_ATTEMPTS ?? 4);
  const timeline = []; out.timeline = timeline; out.attempts = [];
  let app = null, page = null;
  const snap = async (label) => {
    const settings = launchSettings();
    let panel = null;
    try { await palette(page, "Nexus Hub: Open Settings", 2500); const frame = (await waitFrames(page, "nexus", 1, 15000)).nexus; panel = (await panelText(frame, 2400)).replace(/\s+/g, " "); } catch { /* the panel did not open */ }
    const row = { label, at: new Date().toISOString().slice(11, 19), settings: { claude: launcherName(settings.claude), codex: launcherName(settings.codex) }, extensions: listExtensions().filter((e) => /nexus/.test(e)), bridges: bridgeUse(), panelText: panel };
    timeline.push(row); console.log("[timeline]", JSON.stringify({ ...row, panelText: panel ? panel.slice(0, 500) : null }).slice(0, 1800)); return row;
  };
  /** The old release installed and used, then the upgrade installed over it with the window open, then one reload. */
  const oldThenUpgradeThenReload = async (attempt) => {
    killRigProcesses(); uninstallNexus(); await sleep(1500); resetEditorState(); installHub(root);
    installLikeUpgrade(oldVsix);
    resetState(); await warmLaunch();
    killRigProcesses(); seed(); resetState(); mirrorOwnerBaseline(); startFake();
    app = await launchCode(); page = await app.firstWindow(); page.setDefaultTimeout(20000); await sleep(15000);
    await snap(`attempt ${attempt}: old release running`);
    await ownerSetup(page, out, `pre${attempt}`, {});
    await palette(page, "Codex: Open Codex Sidebar", 4000);
    await snap(`attempt ${attempt}: old release, chats open`);
    const up = installLikeUpgrade(newVsix); log(`upgrade.install.${attempt}`, up);
    installHub(REPO);
    check(out, `upgrade.${attempt}.newVersionRegistered`, up.installed.some((e) => e.endsWith(`nexus-hub-settings@${currentVersion()}`)), up.installed);
    await snap(`attempt ${attempt}: new VSIX installed, window not reloaded yet`);
    // The first reload, with the chats and the Codex side bar left open (the vendor restores them at once, which starts its extension early).
    const burners = Array.from({ length: load }, () => spawn(process.execPath, ["-e", "const end=Date.now()+45000;while(Date.now()<end){}"], { windowsHide: true, stdio: "ignore" }));
    await palette(page, "Developer: Reload Window", 2000);
    await sleep(45000);
    for (const b of burners) { try { b.kill(); } catch { /* finished */ } }
    page = await app.firstWindow(); page.setDefaultTimeout(20000);
  };

  try {
    let stale = false;
    for (let attempt = 1; attempt <= attempts && !stale; attempt++) {
      if (app) { await app.close().catch(() => undefined); killPids(); }
      await oldThenUpgradeThenReload(attempt);
      stale = codexOnPreviousRelay();
      out.attempts.push({ attempt, codexOnPreviousRelayAfterReload1: stale, bridges: bridgeUse().filter((b) => b.provider === "codex") });
      console.log("[upgrade] attempt", attempt, "codex on previous relay after reload 1:", stale);
    }
    log("staleStateReproduced", stale);
    await snap("after reload 1");
    check(out, "upgrade.reload1.codexRunsCurrentRelay", !stale, bridgeUse().filter((b) => b.provider === "codex"));
    log("reload1.claudeBridges", bridgeUse().filter((b) => b.provider === "claude"));
    {
      const ctx = await ownerSetup(page, out, "r1", { afterReload: true, quick: true });
      await snap("after reload 1, chats opened");
      // One reload is all a person does: no second confirm button and no line about an old relay.
      const left = await panelLeftovers(page);
      check(out, "upgrade.reload1.noConfirmButton", left.confirmButtons.length === 0, left.confirmButtons);
      check(out, "upgrade.reload1.noStaleRelayLine", left.staleLine === null, left);
      await ownerChecks({ ...ctx, openBlankSideBar: true });
    }
    // The second reload, again with the chats open.
    await palette(page, "Developer: Reload Window", 2000);
    await sleep(45000);
    page = await app.firstWindow(); page.setDefaultTimeout(20000);
    await snap("after reload 2");
    const codexNow = bridgeUse().filter((b) => b.provider === "codex");
    check(out, "upgrade.reload2.codexRunsCurrentRelay", codexNow.length > 0 && codexNow.every((b) => b.relayGeneration === currentGeneration()), { wanted: currentGeneration(), relays: codexNow });
    const ctx2 = await ownerSetup(page, out, "r2", { afterReload: true, quick: true });
    await snap("after reload 2, chats opened");
    await ownerChecks({ ...ctx2, openBlankSideBar: true });
    await afterCancel(page, ctx2, out).catch((error) => { out.afterCancelError = String(error?.stack || error); console.log("[after-cancel] information step did not finish:", String(error).slice(0, 300)); });
  } finally { if (app) { await app.close().catch(() => undefined); } killPids(); }
}
