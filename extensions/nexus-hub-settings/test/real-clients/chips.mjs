// The words Codex's permission chip can read, and the one judgment every scenario uses: a chip must never read stricter
// than what a turn runs. No rig imports, so chips.proof.mjs can feed it right and wrong readings.

/** What a chat that follows the panel reads. */
export const NEXUS_CHIP = { manual: /^Nexus Manual$/, auto: /^Nexus Auto$/, "full-auto": /^Nexus Fully automated$/ };
/** What a chat reads where a person picked a mode in Codex's own menu. */
export const OWN_CHIP = { manual: /^Ask for approval$/, auto: /^Approve for me$/, "full-auto": /^Full access$/ };

const RANK = new Map([["Read only", -1], ["Ask for approval", 0], ["Nexus Manual", 0], ["Approve for me", 1], ["Nexus Auto", 1], ["Full access", 2], ["Nexus Fully automated", 2]]);
export const chipRank = (chip) => RANK.get(chip) ?? null;
/** The chip's whole text, exactly; a blank one is no reading (null), never a value. */
export const chipWord = (text) => (text ?? "").replace(/\s+/g, " ").trim() || null;
/** True when every chip was read both times and none changed. */
export const unchanged = (before, after) => Object.keys(before).every((key) => before[key] !== null && before[key] !== undefined && before[key] === after[key]);
/** A reading that stands for less than this is a redraw (gap DF-235): reported with its length, not judged. */
export const FLASH_MS = 250;

/**
 * What one turn ran with. The request to the model says it (its last permissions text); the thread's messages in the tap
 * (`history`: their params, oldest first) give the reviewer, and the rest where the request says nothing.
 */
export function runOf(history, body) {
  const last = (key) => history.map((p) => p.threadSettings?.[key] ?? p[key]).filter((v) => v !== undefined && v !== null).at(-1) ?? null;
  const texts = [];
  const walk = (v) => { if (typeof v === "string") { if (v.includes("<permissions instructions>")) { texts.push(v); } } else if (v && typeof v === "object") { Object.values(v).forEach(walk); } };
  walk(body?.input);
  const said = texts.at(-1) ?? "";
  const stated = JSON.stringify(last("sandboxPolicy") ?? last("sandbox") ?? last("permissions") ?? "");
  const sandbox = /`sandbox_mode` is `([a-z-]+)`/.exec(said)?.[1]
    ?? (/danger/i.test(stated) ? "danger-full-access" : /"(readOnly|:?read-only)"/.test(stated) ? "read-only" : /workspace/i.test(stated) ? "workspace-write" : null);
  const never = said ? /Approval policy is currently never/.test(said) : last("approvalPolicy") === "never";
  const reviewer = last("approvalsReviewer");
  const rank = sandbox === null ? null : sandbox === "read-only" ? -1 : sandbox === "danger-full-access" ? 2 : never || /auto|guardian/i.test(String(reviewer)) ? 1 : 0;
  return { rank, sandbox, never, reviewer };
}

/** `log` is [[time, chip text], ...] while one turn was sent, `end` when it was read, `run` what `runOf` says the turn ran. */
export function judgeChip(log, end, run) {
  const segments = log.map(([t, text], i) => ({ chip: chipWord(text), ms: Math.round((log[i + 1]?.[0] ?? end) - t) }));
  const flashes = segments.filter((s, i) => i < segments.length - 1 && s.ms < FLASH_MS);
  const stood = segments.filter((s) => !flashes.includes(s));
  const words = stood.filter((s) => s.chip !== null);
  const verdict = !run || run.rank === null ? "no reading of what ran"
    : words.some((s) => chipRank(s.chip) !== null && chipRank(s.chip) < run.rank) ? "chip reads stricter than what runs"
      : words.some((s) => chipRank(s.chip) === null) ? "chip word of no known strictness"
        : words.length === 0 ? "no reading" : "ok";
  return { ok: verdict === "ok", verdict, stood, flashes };
}

// ---- in the Codex webview ---------------------------------------------------------------------------------------
/** Record every change of the chip's text until `stopChipRecord`. */
export const startChipRecord = (frame) => frame.evaluate(() => {
  globalThis.nexusChip?.observer.disconnect();
  const read = () => [...document.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === "Change permissions")?.textContent ?? "";
  const log = [[performance.now(), read()]];
  const observer = new MutationObserver(() => { const text = read(); if (text !== log[log.length - 1][1]) { log.push([performance.now(), text]); } });
  observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true });
  globalThis.nexusChip = { log, observer };
});
export const stopChipRecord = (frame) => frame.evaluate(() => {
  const record = globalThis.nexusChip;
  if (!record) { return null; }
  record.observer.disconnect();
  return { log: record.log, end: performance.now() };
});
