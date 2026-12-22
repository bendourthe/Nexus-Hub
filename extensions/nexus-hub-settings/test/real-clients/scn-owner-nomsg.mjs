// Evidence scenario: a Claude Code chat that is open but has no message yet (a restored chat, a fresh tab) must follow
// a panel effort change too. The relay only learns the session id from the first `system/init`, which the vendor sends
// with the first message, so a chat with no message is the case that decides what the relay may rely on.
import { RIG, sleep, check, screenshot, readRequests } from "./lib.mjs";
import { palette, waitFrames, frames, clickDialog, sendClaude } from "./drive.mjs";
import { instrument, realClick, fastState } from "./panel.mjs";
import { claudeUi, until } from "./owner-lib.mjs";
import { sessionStatuses } from "./drive.mjs";

export async function ownerNomsgScenario(page, out) {
  const log = (k, v) => { out[k] = v; console.log("[nomsg]", k, JSON.stringify(v).slice(0, 500)); };
  await clickDialog(page, /Trust folder/);
  await palette(page, "Nexus Hub: Open Settings");
  await clickDialog(page, /Trust folder/);
  const nexus = (await waitFrames(page, "nexus")).nexus; await instrument(nexus); await sleep(3000);
  const open = async (known) => { await palette(page, "Claude Code: Open in New Tab", 4000); const end = Date.now() + 40000; while (Date.now() < end) { const f = (await frames(page)).claude.find((x) => !known.includes(x)); if (f) { await sleep(2500); await clickDialog(page, /Trust folder/); return f; } await sleep(600); } throw new Error("no new claude webview"); };
  const empty = await open([]);
  const used = await open([empty]);
  await sendClaude(used, "nomsg control message"); await sleep(10000);
  const click = async (level) => { await palette(page, "Nexus Hub: Open Settings", 1500); await instrument(nexus).catch(() => undefined); await realClick(page, nexus, `button[data-setting="effort"][data-value="${level}"]`); return Date.now(); };
  for (const [level, expect] of [["high", /^High$/], ["low", /^Low$/], ["xhigh", /^Extra high$/], ["medium", /^Medium$/]]) {
    const t = await click(level);
    const eRes = await until(() => claudeUi(empty), (v) => expect.test(v.effort ?? ""), 8000, 250);
    const uRes = await until(() => claudeUi(used), (v) => expect.test(v.effort ?? ""), 8000, 250);
    check(out, `nomsg.${level}.emptyChat`, eRes.ok, { shows: eRes.value?.effort ?? null, ms: eRes.ok ? Date.now() - t : null });
    check(out, `nomsg.${level}.chatWithMessage`, uRes.ok, { shows: uRes.value?.effort ?? null, ms: uRes.ok ? Date.now() - t : null });
    await screenshot(page, `nomsg-${level}`);
  }
  log("statuses", sessionStatuses());
  // Fast: the vendor's own `/fast on` and `/fast off`, asked by the relay. Both chats show the mark; the chat still takes a message.
  const speeds = (since) => readRequests().slice(since).filter((r) => r.url.startsWith("/v1/messages") && r.body?.tools?.length).map((r) => r.body.speed ?? null);
  const tailText = (frame) => frame.evaluate(() => document.body.innerText.slice(-400).replace(/\s+/g, " "));
  for (const want of ["on", "off"]) {
    await palette(page, "Nexus Hub: Open Settings", 1500); await instrument(nexus).catch(() => undefined);
    await realClick(page, nexus, 'button[data-setting="fast"]');
    for (let i = 0; i < 20 && !(await nexus.locator(".confirm-dialog button.confirm-primary").count()); i++) { await sleep(250); }
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    const t = Date.now();
    const sign = (v) => (v.fastSign.length ? "on" : "off");
    const e = await until(() => claudeUi(empty), (v) => sign(v) === want, 8000, 250);
    const u = await until(() => claudeUi(used), (v) => sign(v) === want, 8000, 250);
    check(out, `nomsg.fast.${want}.emptyChat`, e.ok, { shows: e.value ? sign(e.value) : null, ms: e.ok ? Date.now() - t : null });
    check(out, `nomsg.fast.${want}.chatWithMessage`, u.ok, { shows: u.value ? sign(u.value) : null, ms: u.ok ? Date.now() - t : null });
    log(`fast.${want}.panel`, await fastState(nexus)); log(`fast.${want}.transcriptTail`, await tailText(used));
    await screenshot(page, `nomsg-fast-${want}`);
    const n = readRequests().length;
    await sendClaude(used, `after fast ${want}`); await sleep(9000);
    const sent = speeds(n);
    check(out, `nomsg.fast.${want}.chatStillAnswers`, sent.length > 0, { speeds: sent });
    check(out, `nomsg.fast.${want}.requestSpeed`, sent.length > 0 && sent.every((x) => (want === "on" ? x === "fast" : x === null || x === "standard")), { speeds: sent });
  }
}
