// Evidence scenario for a lost panel click: the panel's effort stops are clicked for real, one after another, and each click is
// followed from the page side (what was hit, whether the button was still attached, every render that arrived in the hold)
// and from the engine side (saved preference), so a miss shows where it was lost: in the page, in the host, or in the engine.
import fs from "node:fs";
import path from "node:path";
import { HUB, sleep, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, clickDialog, acceptDialog } from "./drive.mjs";
import { instrument, effortState, realClick, panelText } from "./panel.mjs";
import { ownerSetup } from "./scn-owner.mjs";

export async function ownerClicksScenario(page, out) {
  // With chats: the same state as owner-clean (a Claude Code chat and a Codex chat, each with a message, relays running).
  let nexus;
  if (process.env.NEXUS_CLICKS_WITH_CHATS === "1") { const ctx = await ownerSetup(page, out, "clicks", { quick: true }); nexus = ctx.nexus; }
  else {
    await acceptDialog(page, /Trust folder/);
    await palette(page, "Nexus Hub: Open Settings");
    await acceptDialog(page, /Trust folder/);
    nexus = (await waitFrames(page, "nexus")).nexus; await instrument(nexus); await sleep(3000);
  }
  await nexus.evaluate(() => {
    window.__rig.log = [];
    const note = (type, e) => { const b = e.target && e.target.closest ? e.target.closest("button") : null; window.__rig.log.push({ t: Math.round(performance.now()), type, value: b && b.getAttribute("data-value"), connected: !!(e.target && e.target.isConnected), disabled: !!(b && (b.disabled || b.getAttribute("aria-disabled") === "true")), checked: b && b.getAttribute("aria-checked") }); };
    for (const type of ["mousedown", "mouseup", "click"]) { window.addEventListener(type, (e) => note(type, e), true); }
    window.addEventListener("message", (e) => { if (e.data && e.data.type) { window.__rig.log.push({ t: Math.round(performance.now()), type: "msg:" + e.data.type }); } }, true);
  });
  const levels = ["medium", "low", "high", "xhigh", "max", "xhigh", "high", "low", "medium", "max"];
  const prefFile = path.join(HUB, "preferences.json");
  const pref = () => { try { return JSON.parse(fs.readFileSync(prefFile, "utf8")).default_effort ?? null; } catch { return null; } };
  const rounds = Number(process.env.NEXUS_CLICK_ROUNDS || 4);
  let missed = 0, total = 0;
  for (let round = 0; round < rounds; round++) {
    for (const level of levels) {
      total++;
      await palette(page, "Nexus Hub: Open Settings", 1200);
      await instrument(nexus).catch(() => undefined);
      const before = await effortState(nexus).catch(() => null);
      await nexus.evaluate(() => { window.__rig.log.length = 0; });
      const t0 = Date.now();
      const clicked = await realClick(page, nexus, `button[data-setting="effort"][data-value="${level}"]`);
      let shown = null;
      for (let i = 0; i < 40 && shown !== level; i++) { await sleep(150); shown = (await effortState(nexus).catch(() => null))?.selected ?? null; }
      await sleep(1500);
      let writtenAfter = null;
      for (let i = 0; i < 100 && pref() !== level; i++) { await sleep(150); }
      if (pref() === level) { writtenAfter = Date.now() - t0; }
      const ok = clicked && shown === level && pref() === level;
      if (!ok) {
        missed++;
        out[`miss.${total}.${level}`] = { clicked, before: before?.selected, shown, preference: pref(), msToShown: Date.now() - t0, pageLog: await nexus.evaluate(() => window.__rig.log.slice(-40)).catch(() => null), text: (await panelText(nexus, 400).catch(() => "")).replace(/\s+/g, " ") };
        // Follow the miss for 20 s: does the engine ever write it, does the panel revert, and what does the panel say (notice text).
        const follow = [];
        for (let i = 0; i < 20; i++) { await sleep(1000); follow.push({ s: i + 1, selected: (await effortState(nexus).catch(() => null))?.selected ?? null, preference: pref(), notice: await nexus.evaluate(() => [...document.querySelectorAll(".notice, [role=status], [role=alert]")].map((n) => n.innerText.replace(/\s+/g, " ").trim()).filter(Boolean).join(" | ")).catch(() => null) }); }
        out[`miss.${total}.${level}`].follow = follow.filter((row, i) => i === 0 || JSON.stringify({ ...row, s: 0 }) !== JSON.stringify({ ...follow[i - 1], s: 0 }));
        await screenshot(page, `clicks-miss-${total}`);
      }
      out[`wrote.${total}`] = writtenAfter; check(out, `clicks.${total}.${level}`, ok, { shown, preference: pref(), ms: Date.now() - t0, writtenAfterMs: writtenAfter });
    }
  }
  out.summary = { total, missed };
}
