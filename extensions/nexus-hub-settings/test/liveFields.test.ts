import { afterEach, describe, expect, it, vi } from "vitest";
import { CLAUDE_MODE_RANK, CODEX_POLICY_RANK, CODEX_SANDBOX_RANK, EFFORTS, EffortProtocol, WRAPPER_CONTRACT, looser, type LiveState, type SessionEntry } from "../src/liveEffortProxy";

// Stand-in vendor processes: the relay is driven line by line, no model request exists anywhere in this file.
const INITIALIZED = { userAgent: "codex_vscode/0.179.0 (Windows 11; x86_64)" };
type Json = Record<string, any>;
function session(provider: "claude" | "codex") {
  const native: string[] = [], client: string[] = [], states: LiveState[] = [], tightened: string[] = [];
  const bridge = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state), Date.now, { tightened: (field) => tightened.push(field) });
  bridge.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => bridge.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => bridge.fromNative(JSON.stringify(packet) + "\n");
  const sent = (): Json[] => native.map((line) => JSON.parse(line) as Json);
  const entry = (): SessionEntry => Object.values(states.at(-1)!.entries!)[0]!;
  return { bridge, native, client, states, tightened, send, receive, sent, entry };
}
type Session = ReturnType<typeof session>;

function claude(mode = "default"): Session {
  const s = session("claude");
  s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
  s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: mode, fast_mode_state: "off" } } });
  return s;
}
const claudeAnswer = (s: Session, body: Json = {}, subtype = "success"): void => { const request = s.sent().at(-1)!; s.receive({ type: "control_response", response: { request_id: request.request_id, subtype, ...(subtype === "success" ? { response: body } : { error: body.error }) } }); };

function codex(experimental = true): Session {
  const s = session("codex");
  s.send({ id: 1, method: "initialize", params: { clientInfo: { name: "codex_vscode" }, capabilities: experimental ? { experimentalApi: true } : {} } });
  s.receive({ id: 1, result: INITIALIZED });
  s.send({ id: 2, method: "model/list", params: {} });
  s.receive({ id: 2, result: { data: [{ model: "test", supportedReasoningEfforts: [{ reasoningEffort: "low" }], serviceTiers: [{ id: "priority", name: "Fast" }] }] } });
  s.send({ id: 3, method: "thread/start", params: { model: "test" } });
  s.receive({ id: 3, result: { thread: { id: "thread-1" }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, serviceTier: null } });
  return s;
}
const updates = (s: Session): Json[] => s.sent().filter((packet) => packet.method === "thread/settings/update");
const codexAnswer = (s: Session, packet: Json): void => s.receive({ id: packet.id, result: {} });

afterEach(() => vi.useRealTimers());

describe("strictness", () => {
  it("treats an unknown current value as looser and a known stricter or equal one as not looser", () => {
    expect(looser(CLAUDE_MODE_RANK, "default", "bypassPermissions")).toBe(true);
    expect(looser(CLAUDE_MODE_RANK, "bypassPermissions", "default")).toBe(false);
    expect(looser(CLAUDE_MODE_RANK, "auto", "auto")).toBe(false);
    expect(looser(CLAUDE_MODE_RANK, null, "default")).toBe(true);
    expect(looser(CLAUDE_MODE_RANK, "plan", "default")).toBe(true);
    expect(looser(CLAUDE_MODE_RANK, "default", "plan")).toBe(true);
    expect(looser(CODEX_POLICY_RANK, "never", "on-request")).toBe(false);
    expect(looser(CODEX_POLICY_RANK, "on-request", "never")).toBe(true);
    expect(looser(CODEX_SANDBOX_RANK, "danger-full-access", "workspace-write")).toBe(false);
    expect(looser(CODEX_SANDBOX_RANK, "workspace-write", "danger-full-access")).toBe(true);
  });
});

describe("Claude Code Fast through the relay", () => {
  it("sends Fast off without a grant, reads it back, and only then reports it in effect", () => {
    const s = claude(); s.bridge.setFast(false, false, "r1");
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "apply_flag_settings", settings: { fastMode: false } } });
    expect(s.entry().fast).toMatchObject({ requested: "off", acknowledged: false, effective: null });
    claudeAnswer(s);
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "get_settings" } });
    expect(s.entry().fast!.effective).toBeNull();
    claudeAnswer(s, { effective: { fastMode: false }, applied: {} });
    expect(s.entry().fast).toEqual({ requested: "off", acknowledged: true, effective: "off", note: null });
    expect(s.tightened).toEqual(["fast"]);
  });

  it("sends nothing for Fast on without a grant and says it is waiting for confirmation", () => {
    const s = claude(); const before = s.native.length;
    s.bridge.setFast(true, false, "r1");
    expect(s.native).toHaveLength(before);
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: false, note: "waiting for confirmation" });
  });

  it("sends Fast on once a grant arrives, and keeps in effect empty when the vendor gives no read-back", () => {
    const s = claude(); s.bridge.setFast(true, false, "r1"); s.bridge.setFast(true, true, "r1");
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "apply_flag_settings", settings: { fastMode: true } } });
    claudeAnswer(s); claudeAnswer(s, { applied: {} });
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: true, effective: null, note: "acknowledged; the vendor gave no read-back" });
    expect(s.sent().filter((p) => p.request?.subtype === "apply_flag_settings")).toHaveLength(1);
  });

  it("reports the vendor's refusal and does not retry it", () => {
    const s = claude(); s.bridge.setFast(false, false, "r1");
    claudeAnswer(s, { error: "fast mode is not available" }, "error");
    expect(s.entry().fast).toMatchObject({ acknowledged: false, effective: null, note: "not changed: fast mode is not available" });
    s.bridge.setFast(false, false, "r1");
    expect(s.sent().filter((p) => p.request?.subtype === "apply_flag_settings")).toHaveLength(1);
  });

  it("leaves a session alone when the user chose a speed inside the chat", () => {
    const s = claude(); s.bridge.setFast(false, false, "r1"); claudeAnswer(s); claudeAnswer(s, { effective: { fastMode: false } });
    s.send({ type: "control_request", request_id: "chat-1", request: { subtype: "apply_flag_settings", settings: { fastMode: true } } });
    expect(s.native.at(-1)).toBe(JSON.stringify({ type: "control_request", request_id: "chat-1", request: { subtype: "apply_flag_settings", settings: { fastMode: true } } }) + "\n");
    expect(s.entry().fast).toMatchObject({ note: "set in the chat" });
    const count = s.native.length;
    s.bridge.setFast(false, false, "r1"); // same revision: the user's own pick stays
    expect(s.native).toHaveLength(count);
  });

  it("never rewrites a client request", () => {
    const s = claude(); s.bridge.setFast(false, false, "r1");
    const line = JSON.stringify({ type: "user", message: { role: "user", content: "hello" } }) + "\r\n";
    s.bridge.fromClient(line);
    expect(s.native.at(-1)).toBe(line);
  });

  it("changes nothing on a protocol it does not know", () => {
    const s = session("claude");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "result", response: { request_id: "init" } });
    s.bridge.setFast(false, false, "r1");
    expect(s.native).toHaveLength(1);
  });
});

describe("Claude Code approval mode through the relay", () => {
  const claudeTarget = (mode: string, revision: string) => ({ revision, claude: mode });
  // Only the relay's own requests: a request the client sent itself is forwarded and is not counted here.
  const modes = (s: Session): string[] => s.sent().filter((p) => p.request?.subtype === "set_permission_mode" && String(p.request_id).startsWith("nexus-effort-")).map((p) => p.request.mode);

  it("sends a stricter mode without a grant, and holds a looser one back until a grant names that exact mode", () => {
    const s = claude("bypassPermissions");
    s.bridge.setApproval(claudeTarget("default", "a1"), {});
    expect(modes(s)).toEqual(["default"]);
    claudeAnswer(s, { mode: "default" });
    s.receive({ type: "system", subtype: "status", status: null, permissionMode: "default" });
    expect(s.entry().approval).toEqual({ requested: "default", acknowledged: true, effective: "default", note: null });
    s.bridge.setApproval(claudeTarget("auto", "a2"), {});
    expect(modes(s)).toEqual(["default"]);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
    s.bridge.setApproval(claudeTarget("auto", "a2"), { claude: "bypassPermissions" }); // a grant for another value is not a grant for this one
    expect(modes(s)).toEqual(["default"]);
    s.bridge.setApproval(claudeTarget("auto", "a2"), { claude: "auto" });
    expect(modes(s)).toEqual(["default", "auto"]);
  });

  it("treats any change from an unknown current mode as looser", () => {
    const s = session("claude");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: {} } });
    s.bridge.setApproval(claudeTarget("default", "a1"), {});
    expect(modes(s)).toEqual([]);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
    s.receive({ type: "system", subtype: "init", session_id: "s-1", permissionMode: "auto" });
    expect(modes(s)).toEqual(["default"]);
  });

  it("judges the next plain value against the vendor's echo when no status message follows (review finding)", () => {
    const s = claude("bypassPermissions");
    s.bridge.setApproval(claudeTarget("default", "a1"), {}); claudeAnswer(s, { mode: "default" });
    s.bridge.setApproval(claudeTarget("auto", "a2"), {});
    expect(modes(s)).toEqual(["default"]);
  });

  it("does not take a refused pick inside the chat as the current mode (review finding)", () => {
    const s = claude("default");
    s.send({ type: "control_request", request_id: "chat-1", request: { subtype: "set_permission_mode", mode: "bypassPermissions" } });
    s.receive({ type: "control_response", response: { request_id: "chat-1", subtype: "error", error: "refused" } });
    s.bridge.setApproval(claudeTarget("auto", "a1"), {});
    expect(modes(s)).toEqual([]);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
  });

  it("leaves a mode the user picked in the chat alone, and drops the held grant for it (review finding)", () => {
    const s = claude("default");
    s.bridge.setApproval(claudeTarget("bypassPermissions", "a1"), { claude: "bypassPermissions" });
    claudeAnswer(s, { mode: "bypassPermissions" });
    s.send({ type: "control_request", request_id: "chat-2", request: { subtype: "set_permission_mode", mode: "default" } });
    s.receive({ type: "control_response", response: { request_id: "chat-2", subtype: "success", response: { mode: "default" } } });
    expect(s.entry().approval).toMatchObject({ note: "set in the chat" });
    expect(s.tightened).toContain("claude");
    // A plain-file revision cannot bring the value back: the relay no longer holds the grant.
    s.bridge.setApproval(claudeTarget("bypassPermissions", "a2"), {});
    expect(modes(s)).toEqual(["bypassPermissions"]);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
  });

  it("reports the vendor's refusal and does not retry", () => {
    const s = claude("default");
    s.bridge.setApproval(claudeTarget("acceptEdits", "a1"), { claude: "acceptEdits" });
    claudeAnswer(s, { error: "mode not allowed" }, "error");
    expect(s.entry().approval).toMatchObject({ acknowledged: false, note: "not changed: mode not allowed" });
    s.bridge.setApproval(claudeTarget("acceptEdits", "a1"), { claude: "acceptEdits" });
    expect(modes(s)).toEqual(["acceptEdits"]);
  });
});

describe("Codex Fast through the relay", () => {
  it("sends serviceTier null for Fast off and takes the read-back from thread/settings/updated", () => {
    const s = codex(); s.bridge.setFast(false, false, "r1");
    const [update] = updates(s);
    expect(update).toMatchObject({ method: "thread/settings/update", params: { threadId: "thread-1", serviceTier: null } });
    expect(Object.keys(update!.params).sort()).toEqual(["serviceTier", "threadId"]);
    codexAnswer(s, update!);
    expect(s.entry().fast).toMatchObject({ requested: "off", acknowledged: true, effective: null });
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", serviceTier: "default", approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } } } });
    expect(s.entry().fast).toEqual({ requested: "off", acknowledged: true, effective: "off", note: null });
  });

  it("needs a grant for Fast on, sends the tier id the model catalog names, and reads it back", () => {
    const s = codex(); s.bridge.setFast(true, false, "r1");
    expect(updates(s)).toHaveLength(0);
    expect(s.entry().fast).toMatchObject({ note: "waiting for confirmation" });
    s.bridge.setFast(true, true, "r1");
    expect(updates(s)[0]).toMatchObject({ params: { threadId: "thread-1", serviceTier: "priority" } });
    codexAnswer(s, updates(s)[0]!);
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", serviceTier: "priority" } } });
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: true, effective: "on" });
  });

  it("sends nothing and says why when the Codex client did not enable the experimental API", () => {
    const s = codex(false); s.bridge.setFast(false, false, "r1");
    expect(updates(s)).toHaveLength(0);
    expect(s.entry().fast).toMatchObject({ note: "the Codex client did not enable the experimental API", acknowledged: false });
  });

  it("leaves a thread alone when its client sends its own speed", () => {
    const s = codex(); s.bridge.setFast(true, true, "r1"); codexAnswer(s, updates(s)[0]!);
    s.send({ id: 9, method: "turn/start", params: { threadId: "thread-1", input: [], serviceTier: "default" } });
    expect(s.native.at(-1)).toContain('"serviceTier":"default"');
    expect(s.entry().fast).toMatchObject({ note: "set in the chat" });
  });

  it("judges a later plain-file value against the vendor's answer, not against a stale mode (review finding)", () => {
    const s = codex(); const target = (policy: string, sandbox: string, revision: string) => ({ revision, codex: { approvalPolicy: policy, sandbox } });
    // The client's own turn sets never + full access and the vendor accepts it.
    s.send({ id: 10, method: "turn/start", params: { threadId: "thread-1", input: [], approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } } });
    s.receive({ id: 10, result: { turn: { id: "turn-1" } } });
    s.bridge.setApproval(target("on-request", "workspace-write", "a1"), {});
    expect(updates(s)[0]).toMatchObject({ params: { approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } } });
    codexAnswer(s, updates(s)[0]!);
    // No read-back arrives, yet the vendor accepted the stricter update: a looser plain value now needs a grant.
    s.bridge.setApproval(target("never", "danger-full-access", "a2"), {});
    expect(updates(s)).toHaveLength(1);
    expect(s.entry().approval).toMatchObject({ requested: "never|danger-full-access", note: "waiting for confirmation" });
  });

  it("does not take a refused client turn as the thread's value", () => {
    const s = codex();
    s.send({ id: 10, method: "turn/start", params: { threadId: "thread-1", input: [], approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } } });
    s.receive({ id: 10, error: { code: -32000, message: "refused" } });
    // The thread is still on-request / workspace-write, so on-request / read-only is stricter and a looser plain value waits.
    s.bridge.setApproval({ revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } }, {});
    expect(updates(s)).toHaveLength(0);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
  });

  it("holds every injected request to the fields the contract lists", () => {
    const s = codex(); s.bridge.setFast(true, true, "r1");
    for (const packet of updates(s)) { for (const key of Object.keys(packet.params)) { expect(["threadId", ...WRAPPER_CONTRACT.codex.settingsUpdateFields]).toContain(key); } }
    const c = claude(); c.bridge.setFast(true, true, "r1");
    for (const packet of c.sent().filter((p) => p.request?.subtype === "apply_flag_settings")) { for (const key of Object.keys(packet.request.settings)) { expect(WRAPPER_CONTRACT.claude.flagSettings as readonly string[]).toContain(key); } }
  });
});
