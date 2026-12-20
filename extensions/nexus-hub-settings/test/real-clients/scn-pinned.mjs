// Claude Code in VS Code with an effort pinned through CLAUDE_CODE_EFFORT_LEVEL in the settings file's env, and a Nexus
// preference present at launch (the normal case): the relay blanks the pin through the launch settings, so live changes work
// and the chat reports the effort it really uses. The case the relay cannot blank is `scn-pinned-relay.mjs`.
import path from "node:path";
import { sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, waitFrames, frames, sendClaude, clickDialog, sessionStatuses } from "./drive.mjs";
import { instrument, effortState, realClick, panelText } from "./panel.mjs";

const mainTurns = (since) => readRequests().slice(since).filter((r) => r.url.startsWith("/v1/messages") && r.body && Array.isArray(r.body.tools) && r.body.tools.length > 0);
const efforts = (since) => mainTurns(since).map((r) => r.body.output_config?.effort);
const status = () => sessionStatuses().filter((s) => s.provider === "claude" && s.sessions > 0).sort((a, b) => b.updatedAt - a.updatedAt)[0];

export const pinnedScenario = () => async (page, out) => {
  const blanked = true;
  const log = (k, v) => { out[k] = v; console.log("[pinned]", k, JSON.stringify(v).slice(0, 700)); };
  await palette(page, "Nexus Hub: Open Settings");
  const { nexus } = await waitFrames(page, "nexus"); await instrument(nexus); await sleep(3000);
  await palette(page, "Claude Code: Open in New Tab");
  let fr = await waitFrames(page, "claude"); const chat = fr.claude[0];
  await sleep(2500); await clickDialog(page, /Trust folder/); await sleep(1500);
  let n = readRequests().length;
  await sendClaude(chat, "pinned A1"); await sleep(12000);
  log("A1.efforts", efforts(n));
  log("A1.relay", status()?.entries);
  // Panel: Low.
  await realClick(page, nexus, 'button[data-setting="effort"][data-value="low"]'); await sleep(9000);
  log("afterClick.relay", status());
  const attention = await nexus.evaluate(() => [...document.querySelectorAll(".attention-issues li")].map((x) => x.textContent));
  log("afterClick.attention", attention);
  await screenshot(page, blanked ? "pinned-blanked-panel" : "pinned-unblanked-panel");
  n = readRequests().length;
  await sendClaude(chat, "pinned A2"); await sleep(12000);
  log("A2.efforts", efforts(n));
  const entry = Object.values(status()?.entries ?? {})[0];
  if (blanked) {
    check(out, "pinned.blanked.liveChangeReachesRequest", efforts(n).includes("low"), efforts(n));
    check(out, "pinned.blanked.reportedInEffect", entry?.effective === "low" && entry?.acknowledged === true, entry);
  } else {
    check(out, "pinned.unblanked.requestKeepsPin", efforts(n).every((e) => e === "medium"), efforts(n));
    check(out, "pinned.unblanked.notClaimedInEffect", entry?.acknowledged === false && entry?.effective === "medium", entry);
    check(out, "pinned.unblanked.panelSaysWhatFailed", attention.some((line) => /keeps medium/.test(line)), attention);
  }
  // A new chat started after the preference exists is launched with the pin blanked: the cause is gone for it.
  await palette(page, "Claude Code: New Session", 5000); await sleep(4000);
  fr = await frames(page); const chat2 = fr.claude[fr.claude.length - 1];
  n = readRequests().length;
  await sendClaude(chat2, "pinned B1"); await sleep(14000);
  log("B1.efforts", efforts(n));
  check(out, "pinned.newChatFollowsPanel", efforts(n).includes("low"), efforts(n));
  log("panelText", await panelText(nexus, 1500));
};
