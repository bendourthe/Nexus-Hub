import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createRequire } from "node:module";
import { GrantAuthority, controlDirectory } from "../src/grants";
import { RELAY_GENERATION } from "../src/liveEffortProxy";

const probe = createRequire(import.meta.url)("../scripts/hub-probe.js") as { collect(o: { home: string; platform?: string; env?: Record<string, string> }): any; render(r: unknown): string };

// The Phase 2 and Phase 3 verification expectation: the COMPILED relay runs between a client and stand-in vendor
// processes in a scratch hub, a signed grant is written the way the extension host writes it, and the vendor request,
// the vendor read-back and the status record are observed. No model request exists anywhere in this file.
const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const proxy = path.join(extension, "out", "liveEffortProxy.js");
const CLIENT_PID = 777001;

const CLAUDE_STAND_IN = `
const fs = require("fs");
const log = (m) => fs.appendFileSync(process.env.STAND_IN_LOG, JSON.stringify(m) + "\\n");
const out = (p) => process.stdout.write(JSON.stringify(p) + "\\n");
let mode = process.env.STAND_IN_MODE || "default", fast = process.env.STAND_IN_FAST === "1", effort = "medium", rest = "";
process.stdin.on("data", (chunk) => {
  rest += chunk;
  for (let end = rest.indexOf("\\n"); end >= 0; end = rest.indexOf("\\n")) {
    const line = rest.slice(0, end); rest = rest.slice(end + 1);
    let m; try { m = JSON.parse(line); } catch { continue; }
    log(m);
    if (m.type === "user" && /^\\/fast (on|off)$/.test(m.message.content)) {
      fast = m.message.content.endsWith("on");
      out({ type: "assistant", message: { role: "assistant", model: "<synthetic>", content: [{ type: "text", text: fast ? "Fast mode ON" : "Fast mode OFF" }] } });
      out({ type: "result", subtype: "success", num_turns: 0, fast_mode_state: fast ? "on" : "off" });
      continue;
    }
    if (m.type !== "control_request") { continue; }
    const r = m.request, ok = (response) => out({ type: "control_response", response: { subtype: "success", request_id: m.request_id, ...(response ? { response } : {}) } });
    if (r.subtype === "initialize") { ok({ current_permission_mode: mode, ...(process.env.STAND_IN_NO_READBACK === "1" ? {} : { fast_mode_state: fast ? "on" : "off" }) }); }
    else if (r.subtype === "get_settings") { ok({ effective: process.env.STAND_IN_NO_READBACK === "1" ? {} : { fastMode: fast }, applied: { effort, ultracode: false } }); }
    else if (r.subtype === "apply_flag_settings") { if (typeof r.settings.fastMode === "boolean") { fast = r.settings.fastMode; } if (typeof r.settings.effortLevel === "string") { effort = r.settings.effortLevel; } ok(); }
    else if (r.subtype === "set_permission_mode") { mode = r.mode; ok({ mode }); if (process.env.STAND_IN_NO_READBACK !== "1") { out({ type: "system", subtype: "status", status: null, permissionMode: mode }); } }
  }
});
process.stdin.on("end", () => process.exit(0));
`;
const CODEX_STAND_IN = `
const fs = require("fs");
const log = (m) => fs.appendFileSync(process.env.STAND_IN_LOG, JSON.stringify(m) + "\\n");
const out = (p) => process.stdout.write(JSON.stringify(p) + "\\n");
let rest = "", experimental = false;
const settings = { model: "gpt-test", serviceTier: null, approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" }, effort: "medium" };
process.stdin.on("data", (chunk) => {
  rest += chunk;
  for (let end = rest.indexOf("\\n"); end >= 0; end = rest.indexOf("\\n")) {
    const line = rest.slice(0, end); rest = rest.slice(end + 1);
    let m; try { m = JSON.parse(line); } catch { continue; }
    log(m);
    if (m.method === "initialize") { experimental = !!(m.params.capabilities && m.params.capabilities.experimentalApi); out({ id: m.id, result: { userAgent: "codex_vscode/0.179.0", platformFamily: "test", platformOs: "test" } }); }
    else if (m.method === "model/list") { out({ id: m.id, result: { data: [{ model: "gpt-test", serviceTiers: [{ id: "priority", name: "Fast" }], supportedReasoningEfforts: [{ reasoningEffort: "low" }, { reasoningEffort: "medium" }, { reasoningEffort: "high" }] }] } }); }
    else if (m.method === "thread/start") { out({ id: m.id, result: { thread: { id: "thread-1" }, model: "gpt-test", approvalPolicy: settings.approvalPolicy, sandbox: settings.sandboxPolicy, serviceTier: settings.serviceTier } }); }
    else if (m.method === "thread/settings/update") {
      if (!experimental) { out({ id: m.id, error: { code: -32600, message: "thread/settings/update requires experimentalApi capability" } }); continue; }
      for (const key of ["serviceTier", "approvalPolicy", "sandboxPolicy", "effort"]) { if (key in m.params) { settings[key] = m.params[key] === null && key === "serviceTier" ? "default" : m.params[key]; } }
      out({ id: m.id, result: {} });
      if (process.env.STAND_IN_NO_READBACK !== "1") { out({ method: "thread/settings/updated", params: { threadId: m.params.threadId, threadSettings: { ...settings } } }); }
    }
  }
});
process.stdin.on("end", () => process.exit(0));
`;

let scratch: string, hub: string, log: string, control: string;
const children: ChildProcessWithoutNullStreams[] = [];
let authority: GrantAuthority | undefined;
const writeJson = (name: string, value: unknown): void => { const file = path.join(hub, name); fs.writeFileSync(file + ".tmp", JSON.stringify(value)); fs.renameSync(file + ".tmp", file); };
const logged = (): Record<string, any>[] => fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean).map((line) => JSON.parse(line) as Record<string, any>) : [];
function status(): Record<string, any> | undefined {
  const directory = path.join(hub, "live-effort", "sessions");
  for (const name of fs.existsSync(directory) ? fs.readdirSync(directory) : []) { if (name.endsWith(".json")) { try { return JSON.parse(fs.readFileSync(path.join(directory, name), "utf8")) as Record<string, any>; } catch { /* Being replaced. */ } } }
  return undefined;
}
const entry = (): Record<string, any> | undefined => { const entries = status()?.entries as Record<string, any> | undefined; return entries ? Object.values(entries)[0] : undefined; };
async function until<T>(read: () => T | undefined, what: string, ms = 15000): Promise<T> {
  const end = Date.now() + ms;
  for (;;) { const value = read(); if (value !== undefined) { return value; } if (Date.now() > end) { throw new Error("Timed out waiting for " + what + "\n" + JSON.stringify(status()) + "\n" + JSON.stringify(logged())); } await new Promise((resolve) => setTimeout(resolve, 25)); }
}
const quiet = (ms = 1500): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

function start(provider: "claude" | "codex", env: Record<string, string> = {}, more: string[] = []) {
  // Node runs the file named `app-server` in its working directory for the Codex stand-in.
  const script = path.join(scratch, provider === "claude" ? "claude-stand-in.js" : "app-server");
  fs.writeFileSync(script, provider === "claude" ? CLAUDE_STAND_IN : CODEX_STAND_IN);
  const config = path.join(hub, `bridge-${provider}.json`);
  fs.writeFileSync(config, JSON.stringify({ provider, target: process.execPath, preferences: path.join(hub, "preferences.json"), statusDirectory: path.join(hub, "live-effort", "sessions") }));
  const args = provider === "claude" ? [config, process.execPath, script, "--input-format", "stream-json", ...more] : [config, "app-server"];
  const child = spawn(process.execPath, [proxy, ...args], { cwd: scratch, windowsHide: true, stdio: ["pipe", "pipe", "pipe"], env: { ...process.env, STAND_IN_LOG: log, NEXUS_EFFORT_CLIENT_PID: String(CLIENT_PID), ...env } });
  children.push(child);
  let stdout = "";
  child.stdout.setEncoding("utf8").on("data", (chunk: string) => { stdout += chunk; });
  child.stderr.resume();
  return { child, stdout: () => stdout, send: (packet: unknown) => child.stdin.write(JSON.stringify(packet) + "\n") };
}

beforeEach(() => {
  scratch = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "nexus-live-relay-")));
  hub = path.join(scratch, ".nexus-hub"); log = path.join(scratch, "vendor-received.jsonl");
  fs.mkdirSync(path.join(hub, "live-effort", "sessions"), { recursive: true });
  control = controlDirectory(path.join(hub, "live-effort"));
  authority = new GrantAuthority(control, CLIENT_PID); authority.start();
});
afterEach(async () => {
  authority?.stop(); authority = undefined;
  for (const child of children.splice(0)) { child.stdin.end(); if (child.exitCode === null) { await new Promise((resolve) => { child.once("close", resolve); setTimeout(() => { child.kill(); resolve(undefined); }, 3000); }); } }
  fs.rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
});

describe("Claude Code through the compiled relay", () => {
  it.each([
    ["a new chat", {}, [], ["/fast on"]],
    ["a reopened chat", {}, ["--resume", "0f8fad5b-d9cb-469f-a165-70867728950e"], []],
    ["a background settings read", { CLAUDE_CODE_CONFIG_PROBE: "1" }, [], []],
  ])("starts %s with Fast on and sends /fast on only in a new chat", async (_name, env, more, expected) => {
    writeJson("session-defaults.json", { fastMode: true, fastRevision: "r1", codexTabs: true });
    authority!.issue("fast", "all", "on");
    const session = start("claude", { STAND_IN_FAST: "1", ...env }, more);
    session.send({ type: "control_request", request_id: "init-1", request: { subtype: "initialize" } });
    await until(() => entry()?.fast?.effective === "on" && entry()?.fast?.acknowledged ? true : undefined, "Fast in effect");
    await quiet();
    expect(logged().filter((m) => m.type === "user").map((m) => m.message.content)).toEqual(expected);
  }, 30000);
  it("holds a looser Fast and approval back until a signed grant, applies both after it, and reports in effect only after the read-back", async () => {
    writeJson("session-defaults.json", { fastMode: true, fastRevision: "r1", codexTabs: true });
    writeJson("live-approvals.json", { revision: "a1", claude: "bypassPermissions" });
    const session = start("claude");
    session.send({ type: "control_request", request_id: "init-1", request: { subtype: "initialize" } });
    await until(() => entry()?.fast?.note === "waiting for confirmation" && entry()?.approval?.note === "waiting for confirmation" ? true : undefined, "both rows waiting for a confirmation");
    await quiet();
    // No grant: the vendor was never asked for a looser value.
    expect(logged().filter((m) => m.request?.subtype === "apply_flag_settings" || m.request?.subtype === "set_permission_mode")).toEqual([]);

    // A person confirmed in the host window; the host signs the grants.
    authority!.issue("fast", "all", "on"); authority!.issue("approval", "claude", "bypassPermissions");
    await until(() => entry()?.fast?.effective === "on" && entry()?.approval?.effective === "bypassPermissions" ? true : undefined, "both values read back");
    // Fast is asked the way the vendor's own toggle asks: the /fast slash command, not a flag request.
    expect(logged().find((m) => m.type === "user")).toMatchObject({ message: { content: "/fast on" } });
    expect(logged().find((m) => m.request?.subtype === "set_permission_mode")).toMatchObject({ request: { mode: "bypassPermissions" } });
    expect(entry()).toMatchObject({ fast: { requested: "on", acknowledged: true, effective: "on" }, approval: { requested: "bypassPermissions", acknowledged: true, effective: "bypassPermissions" } });
    // The vendor's own lines reach the client, and the relay's own requests never do.
    await until(() => session.stdout().includes('"permissionMode":"bypassPermissions"') ? true : undefined, "the vendor's status line to reach the client");
    expect(session.stdout()).not.toContain("nexus-effort-");

    // A stricter mode needs no grant and applies at once; Fast off likewise.
    writeJson("live-approvals.json", { revision: "a2", claude: "default" });
    writeJson("session-defaults.json", { fastMode: false, fastRevision: "r2", codexTabs: true });
    await until(() => entry()?.approval?.effective === "default" && entry()?.fast?.effective === "off" ? true : undefined, "the stricter values read back");
    expect(logged().filter((m) => m.request?.subtype === "set_permission_mode").map((m) => m.request.mode)).toEqual(["bypassPermissions", "default"]);

    // The earlier grant was forgotten when the relay applied the stricter value: the same looser value needs a new one.
    writeJson("live-approvals.json", { revision: "a3", claude: "bypassPermissions" });
    await until(() => entry()?.approval?.note === "waiting for confirmation" ? true : undefined, "the forgotten grant to need a new confirmation");
    expect(logged().filter((m) => m.request?.subtype === "set_permission_mode")).toHaveLength(2);
  }, 60000);

  it("keeps in effect empty when the vendor sends no read-back", async () => {
    writeJson("session-defaults.json", { fastMode: false, fastRevision: "r1", codexTabs: true });
    writeJson("live-approvals.json", { revision: "a1", claude: "acceptEdits" });
    authority!.issue("approval", "claude", "acceptEdits");
    const session = start("claude", { STAND_IN_NO_READBACK: "1" });
    session.send({ type: "control_request", request_id: "init-1", request: { subtype: "initialize" } });
    await until(() => entry()?.approval?.acknowledged === true && entry()?.fast?.acknowledged === true ? true : undefined, "both acknowledged");
    expect(entry()?.approval?.effective).toBeNull();
    expect(entry()?.fast?.effective).toBeNull();
    // Every status record names the relay generation that wrote it, so a window can tell a relay left over from an earlier release.
    expect(status()?.relay).toBe(RELAY_GENERATION);
  }, 60000);

  it("never applies a grant signed for another window", async () => {
    writeJson("live-approvals.json", { revision: "a1", claude: "bypassPermissions" });
    const other = new GrantAuthority(control, CLIENT_PID + 1); other.start(); other.issue("approval", "claude", "bypassPermissions");
    const session = start("claude");
    session.send({ type: "control_request", request_id: "init-1", request: { subtype: "initialize" } });
    await until(() => entry()?.approval?.note === "waiting for confirmation" ? true : undefined, "the waiting row");
    await quiet();
    expect(logged().filter((m) => m.request?.subtype === "set_permission_mode")).toEqual([]);
    other.stop();
  }, 60000);
});

describe("Codex through the compiled relay", () => {
  const open = (session: ReturnType<typeof start>, experimental: boolean) => {
    session.send({ id: 1, method: "initialize", params: { clientInfo: { name: "codex_vscode", version: "1" }, capabilities: experimental ? { experimentalApi: true } : {} } });
    session.send({ id: 2, method: "model/list", params: {} });
    session.send({ id: 3, method: "thread/start", params: { model: "gpt-test" } });
  };

  it("holds Fast on and a looser approval back, applies them after a grant, and reads them back from thread/settings/updated", async () => {
    writeJson("session-defaults.json", { fastMode: true, fastRevision: "r1", codexTabs: true });
    writeJson("live-approvals.json", { revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } });
    const session = start("codex"); open(session, true);
    await until(() => entry()?.fast?.note === "waiting for confirmation" && entry()?.approval?.note === "waiting for confirmation" ? true : undefined, "both rows waiting");
    await quiet();
    expect(logged().filter((m) => m.method === "thread/settings/update")).toEqual([]);

    authority!.issue("fast", "all", "on"); authority!.issue("approval", "codex", "never|danger-full-access");
    await until(() => entry()?.fast?.effective === "on" && entry()?.approval?.effective === "never|danger-full-access" ? true : undefined, "both values read back");
    // The two grants may be read in one pass or in two: the requests together carry exactly these fields.
    const params = Object.assign({}, ...logged().filter((m) => m.method === "thread/settings/update").map((m) => m.params));
    expect(params).toEqual({ threadId: "thread-1", serviceTier: "priority", approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    expect(entry()).toMatchObject({ fast: { acknowledged: true }, approval: { acknowledged: true } });
    expect(session.stdout()).not.toContain("nexus-effort-");
    // And back to Manual: stricter, so no grant is needed, and the read-back follows.
    writeJson("live-approvals.json", { revision: "a2", codex: { approvalPolicy: "on-request", sandbox: "workspace-write" } });
    await until(() => entry()?.approval?.effective === "on-request|workspace-write" ? true : undefined, "the stricter values read back");
    const back = logged().filter((m) => m.method === "thread/settings/update").at(-1)!;
    expect(back.params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
  }, 60000);

  it("overlays the approval fields on the client's own thread/start and turn/start only under a grant, filling an omission only into a new chat", async () => {
    writeJson("live-approvals.json", { revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } });
    const session = start("codex"); open(session, false); // no experimental API: only the overlay of the client's own requests can apply
    await until(() => entry()?.approval?.note ? true : undefined, "the row");
    // No grant: the client's own picker values reach the vendor untouched.
    session.send({ id: 10, method: "turn/start", params: { threadId: "thread-1", input: [], approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } } });
    await until(() => logged().find((m) => m.id === 10) ? true : undefined, "the first turn");
    expect(logged().find((m) => m.id === 10)!.params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    // The host signs after the person confirmed: the next new thread carries the Nexus value. An open chat's turn that omits
    // the fields is left as it is: it is loosened only by a settings update, which this client cannot take.
    authority!.issue("approval", "codex", "never|danger-full-access");
    await quiet(1500); // the relay reads a new record at most 500 ms later
    session.send({ id: 11, method: "turn/start", params: { threadId: "thread-2", input: [] } });
    await until(() => logged().find((m) => m.id === 11) ? true : undefined, "the overlaid turn");
    expect(logged().find((m) => m.id === 11)!.params).toEqual({ threadId: "thread-2", input: [] });
    session.send({ id: 12, method: "thread/start", params: { model: "gpt-test" } });
    await until(() => logged().find((m) => m.id === 12) ? true : undefined, "the new thread");
    expect(logged().find((m) => m.id === 12)!.params).toMatchObject({ model: "gpt-test", approvalPolicy: "never", sandbox: "danger-full-access" });
    // No experimental request was needed or sent.
    expect(logged().filter((m) => m.method === "thread/settings/update")).toEqual([]);
  }, 60000);

  it("sends nothing and says why when the client did not enable the experimental API", async () => {
    writeJson("session-defaults.json", { fastMode: false, fastRevision: "r1", codexTabs: true });
    const session = start("codex"); open(session, false);
    await until(() => entry()?.fast?.note === "the Codex client did not enable the experimental API" ? true : undefined, "the explanation");
    expect(logged().filter((m) => m.method === "thread/settings/update")).toEqual([]);
  }, 60000);

  it("reports a stricter value at once and leaves in effect empty without a read-back", async () => {
    writeJson("live-approvals.json", { revision: "a1", codex: { approvalPolicy: "on-request", sandbox: "read-only" } });
    const session = start("codex", { STAND_IN_NO_READBACK: "1" }); open(session, true);
    await until(() => entry()?.approval?.acknowledged === true ? true : undefined, "the acknowledgment");
    expect(logged().find((m) => m.method === "thread/settings/update")!.params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" } });
    expect(entry()?.approval?.effective).toBeNull();
  }, 60000);
});

function openCodexSession(session: ReturnType<typeof start>): void {
  session.send({ id: 1, method: "initialize", params: { clientInfo: { name: "codex_vscode", version: "1" }, capabilities: { experimentalApi: true } } });
  session.send({ id: 2, method: "model/list", params: {} });
  session.send({ id: 3, method: "thread/start", params: { model: "gpt-test" } });
}

describe("effort per session, observed with the hub probe", () => {
  it.each(["claude", "codex"] as const)("shows %s effort as requested, acknowledged and in effect from the vendor's read-back, as hub-probe reads it", async (provider) => {
    writeJson("preferences.json", { default_effort: "high" });
    fs.writeFileSync(path.join(hub, "models.json"), "{}");
    const session = start(provider);
    if (provider === "claude") { session.send({ type: "control_request", request_id: "init-1", request: { subtype: "initialize" } }); }
    else { openCodexSession(session); }
    await until(() => entry()?.effective === "high" && entry()?.acknowledged === true ? true : undefined, "effort read back");
    const collected = probe.collect({ home: scratch, platform: "win32", env: {} });
    const row = collected.relay.rows.find((item: any) => item.provider === provider);
    expect(row.entries[0]).toMatchObject({ requested: "high", acknowledged: "true", effective: "high" });
    // Set NEXUS_OBSERVATION_FILE to keep what the probe printed, for the evidence file.
    if (process.env.NEXUS_OBSERVATION_FILE) { fs.appendFileSync(process.env.NEXUS_OBSERVATION_FILE, `== ${provider}\n${JSON.stringify(entry())}\n${probe.render(collected).split("\n").filter((line) => /Relay status|requested|fast|approval/.test(line)).join("\n")}\n`); }
    // A change in the panel is requested again; in effect follows only the new read-back.
    writeJson("preferences.json", { default_effort: "low" });
    await until(() => entry()?.effective === "low" && status()?.requested === "low" ? true : undefined, "the switched effort read back");
  }, 60000);
});
