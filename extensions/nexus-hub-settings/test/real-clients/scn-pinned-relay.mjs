// The real claude.exe behind the real compiled relay, without VS Code: an effort pinned in the Claude settings file that the
// launch could NOT blank (no Nexus preference existed when the chat started). A later live change must not be reported as in effect.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { REPO, RIG, HUB, CLAUDE_DIR, WORKSPACE, rigEnv, sleep, readRequests, check, pids } from "./lib.mjs";

const relay = path.join(REPO, "extensions", "nexus-hub-settings", "out", "liveEffortProxy.js");
const efforts = (since) => readRequests().slice(since).filter((r) => r.url.startsWith("/v1/messages") && r.body?.tools?.length).map((r) => r.body.output_config?.effort);

export async function pinnedRelayScenario(out) {
  const log = (k, v) => { out[k] = v; console.log("[pinned-relay]", k, JSON.stringify(v).slice(0, 700)); };
  const ext = fs.readdirSync(path.join(RIG, "vscode", "data", "extensions")).find((d) => d.startsWith("anthropic.claude-code-"));
  const claude = path.join(RIG, "vscode", "data", "extensions", ext, "resources", "native-binary", "claude.exe");
  const work = path.join(RIG, "logs", "pinned-relay"); fs.rmSync(work, { recursive: true, force: true }); fs.mkdirSync(path.join(work, "sessions"), { recursive: true });
  const preferences = path.join(work, "preferences.json");
  fs.writeFileSync(path.join(CLAUDE_DIR, "settings.json"), JSON.stringify({ effortLevel: "high", env: { CLAUDE_CODE_EFFORT_LEVEL: "medium" } }));
  fs.writeFileSync(path.join(work, "bridge.json"), JSON.stringify({ provider: "claude", target: claude, preferences, statusDirectory: path.join(work, "sessions") }));
  const args = [relay, path.join(work, "bridge.json"), "--output-format", "stream-json", "--verbose", "--input-format", "stream-json", "--permission-mode", "default"];
  const child = spawn(process.execPath, args, { cwd: WORKSPACE, env: { ...rigEnv(), NEXUS_EFFORT_CLIENT_PID: String(process.pid) }, windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
  pids.push(child.pid);
  const lines = []; let buffer = "";
  child.stdout.on("data", (chunk) => { buffer += chunk; let at; while ((at = buffer.indexOf("\n")) >= 0) { const line = buffer.slice(0, at); buffer = buffer.slice(at + 1); try { lines.push(JSON.parse(line)); } catch { /* not json */ } } });
  child.stderr.on("data", () => undefined);
  const send = (packet) => child.stdin.write(JSON.stringify(packet) + "\n");
  const status = () => { const dir = path.join(work, "sessions"); const file = fs.readdirSync(dir).find((f) => f.endsWith(".json")); return file ? JSON.parse(fs.readFileSync(path.join(dir, file), "utf8")) : null; };
  try {
    send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } }); await sleep(3000);
    let n = readRequests().length;
    send({ type: "user", message: { role: "user", content: "pinned relay A1" } }); await sleep(10000);
    log("A1.efforts", efforts(n));
    // The person now picks Low in the panel: the preference file appears after the chat started.
    fs.writeFileSync(preferences, JSON.stringify({ default_effort: "low" })); await sleep(5000);
    const state = status(); log("status", state);
    n = readRequests().length;
    send({ type: "user", message: { role: "user", content: "pinned relay A2" } }); await sleep(10000);
    log("A2.efforts", efforts(n));
    const entry = Object.values(state?.entries ?? {})[0];
    check(out, "pinned.relay.requestKeepsPin", efforts(n).length > 0 && efforts(n).every((e) => e === "medium"), efforts(n));
    check(out, "pinned.relay.notClaimedInEffect", state?.applied === false && entry?.acknowledged === false && entry?.effective === "medium", entry);
    check(out, "pinned.relay.saysWhatFailed", /keeps medium/.test(state?.error ?? ""), state?.error);
  } finally { try { child.kill(); } catch { /* gone */ } }
}
