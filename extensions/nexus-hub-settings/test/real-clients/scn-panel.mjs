// Panel scenario: how often is the settings panel re-rendered, and how many real clicks on the effort stops are lost?
import fs from "node:fs";
import path from "node:path";
import { RIG, HUB, sleep, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, sendClaude, sendCodex, acceptDialog } from "./drive.mjs";
import { instrument, rigStats, realClick, forbiddenPanelText } from "./panel.mjs";
import { dismissCodexTour } from "./owner-lib.mjs";

const STOPS = ["low", "medium", "high", "xhigh", "max", "ultra"];
const sessionsDir = path.join(HUB, "live-effort", "sessions");
const writes = () => { const out = {}; for (const f of fs.existsSync(sessionsDir) ? fs.readdirSync(sessionsDir) : []) { try { out[f] = fs.statSync(path.join(sessionsDir, f)).mtimeMs; } catch { /* gone */ } } return out; };

export async function panelScenario(page, out) {
  const log = (k, v) => { out[k] = v; console.log("[panel]", k, String(JSON.stringify(v)).slice(0, 900)); };
  await palette(page, "Nexus Hub: Open Settings");
  const { nexus } = await waitFrames(page, "nexus"); await instrument(nexus); await sleep(2500);
  // Open one Claude chat and one Codex chat, as in the owner's window, so both relays are connected.
  await palette(page, "Claude Code: Open in New Tab"); let fr = await waitFrames(page, "claude"); await acceptDialog(page, /Trust folder/); await sleep(1500);
  await sendClaude(fr.claude[0], "panel rig claude"); await sleep(9000);
  await palette(page, "New Codex Agent", 6000); fr = await waitFrames(page, "codex"); await sleep(2000);
  await dismissCodexTour(fr.codex[0]);
  await sendCodex(fr.codex[0], "panel rig codex"); await sleep(9000);
  await palette(page, "Nexus Hub: Open Settings", 3000);
  await realClick(page, nexus, 'button[data-setting="effort"][data-value="medium"]'); await sleep(8000);

  // A. Idle: renders per minute with both relays connected, no clicks.
  const sampler = []; const writeLog = []; let prev = writes(); let run = true;
  const t0 = Date.now();
  const poll = (async () => {
    while (run) {
      const w = writes(); for (const [f, m] of Object.entries(w)) { if (prev[f] !== m) { writeLog.push({ t: Date.now() - t0, f: f.slice(0, 12) }); } } prev = w;
      const s = await nexus.evaluate(() => { const r = [...document.querySelectorAll('button[data-setting="effort"]')]; return { sel: r.find((x) => x.getAttribute("aria-checked") === "true")?.getAttribute("data-value") || null, dis: r.some((x) => x.getAttribute("aria-disabled") === "true") }; }).catch(() => null);
      if (s) { sampler.push({ t: Date.now() - t0, ...s }); }
      await sleep(200);
    }
  })();
  const s0 = await rigStats(nexus); const r0 = s0.renders.length;
  await sleep(60000);
  const s1 = await rigStats(nexus);
  check(out, "panel.idleRendersPerMinute<=2", s1.renders.length - r0 <= 2, s1.renders.length - r0);
  log("idle60s", { renders: s1.renders.length - r0, sessionFileWrites: writeLog.filter((w) => w.t < 60000).length, renderTimes: s1.renders.slice(r0).map((x) => x - Date.now() + (Date.now() - t0)).map((x) => Math.round(x)) });

  // B. 60 real clicks, one every 1.5 s, cycling through the six stops; a click succeeds when the selection reaches the target within 5 s.
  const clicks = []; const rBefore = (await rigStats(nexus)).renders.length;
  for (let i = 0; i < 60; i++) {
    const target = STOPS[i % STOPS.length]; const last = sampler[sampler.length - 1];
    const rec = { i, target, t: Date.now() - t0, selectedBefore: last?.sel, ariaDisabledAtClick: last?.dis };
    rec.hit = await realClick(page, nexus, `button[data-setting="effort"][data-value="${target}"]`);
    clicks.push(rec);
    if (clicks.slice(-3).length === 3 && clicks.slice(-3).every((c) => !c.hit)) { throw new Error("the effort stops cannot be clicked (three lookups in a row found no control)"); }
    await sleep(1500);
  }
  // The last choice must reach the engine's file; allow the host queue time to drain and record how long it took.
  const drainStart = Date.now();
  const savedNow = () => { try { return JSON.parse(fs.readFileSync(path.join(HUB, "preferences.json"), "utf8")).default_effort; } catch { return null; } };
  while (savedNow() !== STOPS[59 % STOPS.length] && Date.now() - drainStart < 30000) { await sleep(500); }
  log("drainMs", Date.now() - drainStart);
  await sleep(2500); run = false; await poll;
  const stats = await rigStats(nexus);
  // A click is honored when the chosen stop is shown within one second; it is applied when the engine's file holds it, or a later click replaced it.
  for (const c of clicks) { c.ok = sampler.some((s) => s.t >= c.t && s.t <= c.t + 1000 && s.sel === c.target); c.alreadySelected = c.selectedBefore === c.target; }
  const finalTarget = STOPS[59 % STOPS.length];
  const saved = (() => { try { return JSON.parse(fs.readFileSync(path.join(HUB, "preferences.json"), "utf8")).default_effort; } catch { return null; } })();
  const finalShown = sampler[sampler.length - 1]?.sel;
  log("final", { finalTarget, saved, finalShown });
  check(out, "panel.slider.finalChoiceSavedAndShown", saved === finalTarget && finalShown === finalTarget, { finalTarget, saved, finalShown });
  await screenshot(page, "panel-after-60-clicks");
  { const bad = await forbiddenPanelText(nexus); check(out, "panel.noStatusEssaysOrManualSteps", bad.length === 0, bad); }
  const effective = clicks.filter((c) => !c.alreadySelected);
  const perStop = Object.fromEntries(STOPS.map((s) => [s, `${clicks.filter((c) => c.target === s && c.ok).length}/${clicks.filter((c) => c.target === s).length}`]));
  check(out, "panel.slider.60of60clicksHonored", clicks.filter((c) => c.ok).length === 60, { honored: clicks.filter((c) => c.ok).length, of: clicks.length });
  check(out, "panel.noControlReplacedUnderPointer", stats.detachedClicks === 0, stats.detachedClicks);
  log("clicks", { total: clicks.length, succeeded: clicks.filter((c) => c.ok).length, failed: clicks.filter((c) => !c.ok).length, failedWhileBusy: clicks.filter((c) => !c.ok && c.ariaDisabledAtClick).length, perStop, detachedBetweenDownAndUp: stats.detachedClicks, rendersDuringClicks: stats.renders.length - rBefore, failedDetail: clicks.filter((c) => !c.ok).slice(0, 12) });
  // Correlation: each render vs the most recent session-file write before it.
  const rel = stats.renders.map((x) => x - t0);
  const lags = rel.map((r) => { const w = writeLog.filter((x) => x.t <= r).pop(); return w ? r - w.t : null; }).filter((x) => x !== null);
  log("renderVsWrite", { renders: rel.length, writes: writeLog.length, medianLagMs: lags.sort((a, b) => a - b)[Math.floor(lags.length / 2)], within1500ms: lags.filter((l) => l <= 1500).length });
}
