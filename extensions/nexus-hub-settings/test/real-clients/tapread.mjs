// Read the stdio tap logs (Codex app-server JSON-RPC, as the real server saw it after the relay).
import fs from "node:fs";
import path from "node:path";
import { LOGS } from "./lib.mjs";

const KEYS = ["threadId", "effort", "serviceTier", "approvalPolicy", "sandbox", "sandboxPolicy", "permissions", "model"];
const pick = (o, keys) => Object.fromEntries(keys.filter((k) => o && o[k] !== undefined).map((k) => [k, o[k]]));

export function tapLines(since = origin) {
  const dir = path.join(LOGS, "tap"); const out = [];
  for (const f of fs.existsSync(dir) ? fs.readdirSync(dir).filter((x) => x.endsWith(".log")) : []) {
    for (const line of fs.readFileSync(path.join(dir, f), "utf8").split("\n")) {
      const [t, d, ...rest] = line.split("\t"); const raw = rest.join("\t");
      if (!raw || !raw.startsWith("{")) { continue; }
      try { out.push({ t: Date.parse(t), dir: d === "to-codex" ? ">>" : "<<", file: f, m: JSON.parse(raw) }); } catch { /* partial */ }
    }
  }
  return out.filter((x) => x.t >= since).sort((a, b) => a.t - b.t);
}
// The live tap processes hold their logs open, so "clear" only moves the origin; resetState removes old logs between runs.
let origin = 0;
export const tapClear = () => { origin = Date.now(); };

/** Settings-bearing requests/notifications since a timestamp. */
export function settingsTraffic(since = 0, methods = /^(thread\/(start|resume|settings\/update|settings\/updated)|turn\/start)$/) {
  return tapLines().filter((x) => x.t >= since && x.m.method && methods.test(x.m.method)).map((x) => {
    const p = x.m.params || {}; const ts = p.threadSettings;
    return { at: new Date(x.t).toISOString().slice(11, 23), dir: x.dir, method: x.m.method, ...pick(p, KEYS), ...(p.config ? { cfgEffort: p.config.model_reasoning_effort } : {}), ...(ts ? { settings: pick(ts, KEYS) } : {}) };
  });
}
/** Approval requests the server sent to the client (a shell command waiting for a person). */
export function approvalRequests(since = 0) {
  return tapLines().filter((x) => x.t >= since && x.dir === "<<" && x.m.method && /requestApproval|approval/i.test(x.m.method)).map((x) => ({ at: new Date(x.t).toISOString().slice(11, 23), method: x.m.method, params: JSON.stringify(x.m.params).slice(0, 300) }));
}
