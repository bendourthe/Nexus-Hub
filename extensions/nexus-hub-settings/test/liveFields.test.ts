import { afterEach, describe, expect, it, vi } from "vitest";
import { CLAUDE_MODE_RANK, CODEX_POLICY_RANK, CODEX_SANDBOX_RANK, EFFORTS, EffortProtocol, WRAPPER_CONTRACT, looser, startsNewChat, type LiveState, type SessionEntry } from "../src/liveEffortProxy";
import { waitingForConfirmation } from "../src/viewModel";

// Stand-in vendor processes: the relay is driven line by line, no model request exists anywhere in this file.
const INITIALIZED = { userAgent: "codex_vscode/0.179.0 (Windows 11; x86_64)" };
type Json = Record<string, any>;
function session(provider: "claude" | "codex") {
  const native: string[] = [], client: string[] = [], states: LiveState[] = [], tightened: string[] = [], picks: string[] = [];
  const bridge = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state), Date.now, { tightened: (field) => tightened.push(field), picked: (pick) => picks.push(`${pick.kind}|${pick.chat}`) });
  bridge.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => bridge.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => bridge.fromNative(JSON.stringify(packet) + "\n");
  const sent = (): Json[] => native.map((line) => JSON.parse(line) as Json);
  const entry = (): SessionEntry => Object.values(states.at(-1)!.entries!)[0]!;
  return { bridge, native, client, states, tightened, picks, send, receive, sent, entry };
}
type Session = ReturnType<typeof session>;

function claude(mode = "default", fast = "off", newChat = false): Session {
  const s = session("claude"); s.bridge.setNewChat(newChat);
  s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
  s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: mode, fast_mode_state: fast } } });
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
  // Fast is asked the way the vendor's own toggle asks: the `/fast on` or `/fast off` slash command as a user message.
  const slash = (s: Session): string[] => s.sent().filter((p) => p.type === "user").map((p) => p.message.content as string);
  const flags = (s: Session): Json[] => s.sent().filter((p) => p.request?.subtype === "apply_flag_settings" && "fastMode" in p.request.settings);
  /** The process answers a slash command with a quiet assistant line and a result that carries `fast_mode_state`. */
  const slashAnswer = (s: Session, said: string, state: string): void => {
    s.receive({ type: "assistant", message: { role: "assistant", model: "<synthetic>", content: [{ type: "text", text: said }] } });
    s.receive({ type: "result", subtype: "success", num_turns: 0, fast_mode_state: state });
  };
  const asked = (s: Session): Session => { s.bridge.setFast(false, false, "r1"); return s; };
  const fastClaude = (): Session => claude("default", "on");
  it("sends Fast off as /fast off (no flag request, nothing written to the client), reads it back, and only then reports it in effect", () => {
    const s = asked(fastClaude());
    expect(slash(s)).toEqual(["/fast off"]); expect(flags(s)).toHaveLength(0);
    expect(s.entry().fast).toMatchObject({ requested: "off", acknowledged: false, effective: null });
    slashAnswer(s, "Fast mode OFF", "off");
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "get_settings" } });
    expect(s.entry().fast!.effective).toBeNull();
    claudeAnswer(s, { effective: { fastMode: false }, applied: {} });
    expect(s.entry().fast).toEqual({ requested: "off", acknowledged: true, effective: "off", note: null });
    expect(s.tightened).toEqual(["fast"]);
    // The vendor's own lines reach the chat untouched; the relay adds none of its own.
    expect(s.client.map((l) => JSON.parse(l).type).filter((t) => t === "result")).toHaveLength(1);
    expect(s.client.join("")).not.toContain("task-notification");
  });
  it("sends nothing when the vendor's read-back already says Fast is what the panel wants", () => {
    const s = claude(); s.bridge.setModels("test", new Map([["test", [...EFFORTS]]])); s.bridge.setEffort("medium", "r0");
    claudeAnswer(s); claudeAnswer(s, { applied: { effort: "medium", ultracode: false }, effective: { fastMode: false } });
    asked(s);
    expect(slash(s)).toEqual([]); expect(s.entry().fast).toMatchObject({ requested: "off", acknowledged: true, effective: "off" });
  });
  it("waits while a turn runs, and sends /fast when that turn's result arrives", () => {
    const s = fastClaude(); s.send({ type: "user", message: { role: "user", content: "hello" } });
    const before = slash(s).length;
    asked(s);
    expect(slash(s)).toHaveLength(before);
    s.receive({ type: "result", subtype: "success", num_turns: 1, fast_mode_state: "on" });
    expect(slash(s).at(-1)).toBe("/fast off");
  });
  it("sends nothing for Fast on without a grant and says it is waiting for confirmation", () => {
    const s = claude(); const before = s.native.length;
    s.bridge.setFast(true, false, "r1");
    expect(s.native).toHaveLength(before);
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: false, note: "waiting for confirmation" });
  });
  it("sends /fast on once a grant arrives, and keeps in effect empty when the vendor gives no read-back", () => {
    const s = claude(); s.bridge.setFast(true, false, "r1"); s.bridge.setFast(true, true, "r1");
    expect(slash(s)).toEqual(["/fast on"]);
    slashAnswer(s, "Fast mode ON", "on"); claudeAnswer(s, { applied: {} });
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: true, effective: null, note: "acknowledged; the vendor gave no read-back" });
    expect(slash(s)).toHaveLength(1);
  });
  it("says what the vendor said when the read-back disagrees, and does not retry", () => {
    const s = claude(); s.bridge.setFast(true, true, "r1");
    slashAnswer(s, "Fast mode requires usage credits", "off"); claudeAnswer(s, { effective: { fastMode: false }, applied: {} });
    expect(s.entry().fast).toMatchObject({ acknowledged: false, effective: "off", note: "not changed: Fast mode requires usage credits" });
    s.bridge.setFast(true, true, "r1");
    expect(slash(s)).toHaveLength(1);
  });
  it("repeats /fast once when its result still says off while the read-back says on (seen on 2.1.354), and never a second time", () => {
    const s = claude(); s.bridge.setFast(true, true, "r1");
    slashAnswer(s, "Fast mode ON - model set to Opus 5.5", "off"); claudeAnswer(s, { effective: { fastMode: true }, applied: {} });
    expect(slash(s)).toEqual(["/fast on", "/fast on"]);
    slashAnswer(s, "Fast mode ON", "off"); claudeAnswer(s, { effective: { fastMode: true }, applied: {} });
    expect(slash(s)).toHaveLength(2);
    expect(s.entry().fast).toMatchObject({ acknowledged: true, effective: "on", note: null });
  });
  // The vendor's view draws the Fast sign of a new chat from settings it read once per window (seen on 2.1.358), so a
  // chat that starts with Fast shows no sign until a result line says so. `/fast on` ends with such a line.
  describe("the Fast sign of a new chat that already starts with Fast", () => {
    const newChat = (fast = "on"): Session => claude("default", fast, true);
    it("sends /fast on once, reads it back, and never sends it again for the same choice", () => {
      const s = newChat(); s.bridge.setFast(true, true, "r1");
      expect(slash(s)).toEqual(["/fast on"]);
      slashAnswer(s, "Fast mode ON", "on"); claudeAnswer(s, { effective: { fastMode: true }, applied: {} });
      expect(s.entry().fast).toEqual({ requested: "on", acknowledged: true, effective: "on", note: null });
      s.bridge.setFast(true, false, "r1"); s.bridge.setFast(true, true, "r1"); s.bridge.setFast(true, true, "r2");
      expect(slash(s)).toHaveLength(1);
    });
    it("sends it when the choice and its confirmation were known before the chat was ready", () => {
      const s = session("claude"); s.bridge.setNewChat(true); s.bridge.setFast(true, true, "r1");
      s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
      expect(slash(s)).toEqual([]);
      s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: "default", fast_mode_state: "on" } } });
      expect(slash(s)).toEqual(["/fast on"]);
    });
    it("sends nothing without a held confirmation, also when one arrives later", () => {
      const s = newChat(); s.bridge.setFast(true, false, "r1");
      expect(slash(s)).toEqual([]);
      s.bridge.setFast(true, true, "r1");
      expect(slash(s)).toEqual([]);
    });
    it("sends nothing in a chat that is not new", () => {
      const s = fastClaude(); s.bridge.setFast(true, true, "r1");
      expect(slash(s)).toEqual([]); expect(s.entry().fast).toMatchObject({ acknowledged: true, effective: "on" });
    });
    it("sends nothing once the person wrote a message: its own result brings the sign", () => {
      const s = newChat(); s.send({ type: "user", message: { role: "user", content: "hello" } });
      s.bridge.setFast(true, true, "r1");
      s.receive({ type: "result", subtype: "success", num_turns: 1, fast_mode_state: "on" });
      expect(slash(s)).toEqual(["hello"]);
    });
    it("sends nothing for Fast off, and nothing when the panel follows no speed", () => {
      const off = newChat("off"); off.bridge.setFast(false, false, "r1"); expect(slash(off)).toEqual([]);
      const none = newChat(); none.bridge.setFast(null, false, ""); expect(slash(none)).toEqual([]);
    });
    it("sends nothing for Fast on after a person picked a speed in the chat", () => {
      const s = newChat(); s.bridge.setFast(true, false, "r1");
      s.send({ type: "control_request", request_id: "chat-1", request: { subtype: "apply_flag_settings", settings: { fastMode: false } } });
      s.bridge.setFast(true, true, "r1");
      expect(slash(s)).toEqual([]);
    });
    it("asks for a stricter approval mode before it asks for the sign", () => {
      const s = session("claude"); s.bridge.setNewChat(true);
      s.bridge.setFast(true, true, "r1"); s.bridge.setApproval({ revision: "a1", claude: "default" }, {});
      s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
      s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: "bypassPermissions", fast_mode_state: "on" } } });
      expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "set_permission_mode", mode: "default" } });
      expect(slash(s)).toEqual([]);
      claudeAnswer(s, { mode: "default" });
      expect(slash(s)).toEqual(["/fast on"]);
    });
    it("keeps the person's turn open when they wrote while /fast ran, so nothing is sent into it", () => {
      const s = newChat(); s.bridge.setFast(true, true, "r1");
      s.send({ type: "user", message: { role: "user", content: "hello" } });
      slashAnswer(s, "Fast mode ON", "on"); claudeAnswer(s, { effective: { fastMode: true }, applied: {} });
      s.bridge.setFast(false, false, "r2");
      expect(slash(s)).toEqual(["/fast on", "hello"]);
      s.receive({ type: "result", subtype: "success", num_turns: 1, fast_mode_state: "on" });
      expect(slash(s)).toEqual(["/fast on", "hello", "/fast off"]);
    });
    it.each([
      ["a pick in the chat", (s: Session) => s.send({ type: "control_request", request_id: "chat-1", request: { subtype: "apply_flag_settings", settings: { fastMode: false } } })],
      ["a panel choice of Fast off", (s: Session) => s.bridge.setFast(false, false, "r2")],
      ["the end of the confirmation", (s: Session) => s.bridge.setFast(true, false, "r1")],
      ["a message of the person", (s: Session) => s.send({ type: "user", message: { role: "user", content: "hello" } })],
    ])("does not repeat /fast on after %s", (_name, act) => {
      const s = newChat(); s.bridge.setFast(true, true, "r1");
      slashAnswer(s, "Fast mode ON", "off");
      const read = s.sent().at(-1)!; act(s);
      s.receive({ type: "control_response", response: { request_id: read.request_id, subtype: "success", response: { effective: { fastMode: true }, applied: {} } } });
      expect(slash(s).filter((text) => text === "/fast on")).toHaveLength(1);
    });
    it("counts only a started, visible, new chat as new", () => {
      const args = ["--input-format", "stream-json"], id = "0f8fad5b-d9cb-469f-a165-70867728950e";
      expect(startsNewChat(args, {})).toBe(true);
      for (const old of [["--resume", id], ["--resume=" + id], ["-r", id], ["--resume", "not-an-id"], ["--continue"], ["-c"], ["--no-session-persistence"]]) { expect(startsNewChat([...args, ...old], {})).toBe(false); }
      for (const name of ["CLAUDE_CODE_CONFIG_PROBE", "CLAUDE_CODE_HOST_STARTED_TO_SIGN_IN", "CLAUDE_CODE_HOST_STARTED_AHEAD"]) { expect(startsNewChat(args, { [name]: "1" })).toBe(false); }
    });
  });
  it("reports a vendor that never answers /fast instead of claiming success", () => {
    vi.useFakeTimers();
    const s = asked(fastClaude());
    vi.advanceTimersByTime(9500);
    expect(s.entry().fast).toMatchObject({ acknowledged: false, effective: null, note: "not changed: the vendor did not answer" });
  });

  it("leaves a session alone when the user chose a speed inside the chat", () => {
    const s = claude(); s.bridge.setFast(false, false, "r1"); s.receive({ type: "result", subtype: "success", num_turns: 0, fast_mode_state: "off" }); claudeAnswer(s, { effective: { fastMode: false } });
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

  // The target is watched and polled, so the relay can read it several times before the grant for it is there.
  it.each(["claude", "codex"] as const)("keeps a looser %s target that is read before its grant, and applies it once when the grant arrives", (provider) => {
    const s = provider === "claude" ? claude("default") : codex();
    const target = provider === "claude" ? claudeTarget("bypassPermissions", "a1") : { revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } };
    const granted = provider === "claude" ? { claude: "bypassPermissions" } : { codex: "never|danger-full-access" };
    const asked = (): number => provider === "claude" ? modes(s).length : updates(s).length;
    s.bridge.setApproval(target, {});
    s.bridge.setApproval(target, {});
    expect(asked()).toBe(0);
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
    s.bridge.setApproval(target, granted);
    s.bridge.setApproval(target, granted);
    expect(asked()).toBe(1);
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

  it("leaves a mode the user picked in the chat alone (review finding)", () => {
    const s = claude("default");
    s.bridge.setApproval(claudeTarget("bypassPermissions", "a1"), { claude: "bypassPermissions" });
    claudeAnswer(s, { mode: "bypassPermissions" });
    s.send({ type: "control_request", request_id: "chat-2", request: { subtype: "set_permission_mode", mode: "default" } });
    s.receive({ type: "control_response", response: { request_id: "chat-2", subtype: "success", response: { mode: "default" } } });
    expect(s.entry().approval).toMatchObject({ note: "set in the chat" });
    // A pick inside one chat leaves that chat out; it does not end the held grant.
    expect(s.tightened).not.toContain("claude");
    // A plain-file revision alone cannot bring the value back: no grant came with it.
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

describe("Codex approval overlay on the client's own requests", () => {
  const NEXUS_LOOSE = { revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } };
  const NEXUS_STRICT = { revision: "a1", codex: { approvalPolicy: "on-request", sandbox: "workspace-write" } };
  const last = (s: Session): Json => JSON.parse(s.native.at(-1)!) as Json;
  const turn = (s: Session, params: Json): Json => { s.send({ id: 40, method: "turn/start", params: { threadId: "thread-1", input: [{ type: "text", text: "hi" }], ...params } }); return last(s); };

  it("tightens a looser client policy and sandbox with no grant, and keeps every other field", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    const sent = turn(s, { approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" }, effort: "low", cwd: "/work" });
    expect(sent.params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" }, effort: "low", cwd: "/work", threadId: "thread-1" });
  });

  it("never loosens what the client's own picker chose without a grant, byte for byte", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_LOOSE, {});
    const line = JSON.stringify({ id: 41, method: "turn/start", params: { threadId: "thread-1", input: [], approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" } } }) + "\r\n";
    s.bridge.fromClient(line);
    expect(s.native.at(-1)).toBe(line);
  });

  it("never replaces a value the client states with a looser one, even while a grant covers that pair", () => {
    // The client sends what its chip shows: a turn must not run with more access than the chip says.
    const s = codex(); s.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    for (const [method, params] of [["turn/start", { approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" } }], ["thread/start", { approvalPolicy: "on-request", sandbox: "workspace-write" }]] as const) {
      const line = JSON.stringify({ id: 42, method, params: { threadId: "thread-1", input: [], ...params } }) + "\n";
      s.bridge.fromClient(line);
      expect(s.native.at(-1)).toBe(line);
    }
  });

  it("adds the Nexus value where a new chat omits the fields (Custom config.toml) only under a grant, and loosens no open chat", () => {
    const start = (s: Session): Json => { s.send({ id: 41, method: "thread/start", params: { model: "test" } }); return last(s).params; };
    const s = codex(); s.bridge.setApproval(NEXUS_LOOSE, {});
    expect(start(s)).not.toHaveProperty("approvalPolicy");
    const granted = codex(); granted.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    expect(start(granted)).toMatchObject({ approvalPolicy: "never", sandbox: "danger-full-access" });
    // thread-1 is on record as on-request: a turn that states nothing is not loosened, grant or not.
    expect(turn(granted, {}).params).not.toHaveProperty("approvalPolicy");
    expect(turn(granted, {}).params).not.toHaveProperty("sandboxPolicy");
  });

  it("keeps a granular policy and an external sandbox, whose strictness is unknown, even under a grant", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    const kept = turn(s, { approvalPolicy: { granular: { sandbox_approval: true, rules: true, mcp_elicitations: true } }, sandboxPolicy: { type: "externalSandbox" } });
    expect(kept.params).toMatchObject({ approvalPolicy: { granular: expect.anything() }, sandboxPolicy: { type: "externalSandbox" } });
    const granted = codex(); granted.bridge.setApproval(NEXUS_STRICT, { codex: "on-request|workspace-write" });
    expect(turn(granted, { approvalPolicy: { granular: { sandbox_approval: true, rules: true, mcp_elicitations: true } }, sandboxPolicy: { type: "externalSandbox" } }).params).toMatchObject({ approvalPolicy: { granular: expect.anything() }, sandboxPolicy: { type: "externalSandbox" } });
  });

  it("classifies each field on its own: a stricter policy is replaced while a stricter sandbox stays", () => {
    const s = codex(); s.bridge.setApproval({ revision: "a1", codex: { approvalPolicy: "on-request", sandbox: "danger-full-access" } }, {});
    expect(turn(s, { approvalPolicy: "never", sandboxPolicy: { type: "readOnly" } }).params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" } });
  });

  it("sets the policy and the sandbox mode name on thread/start and thread/resume, and skips utility threads and profiles", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    s.send({ id: 50, method: "thread/start", params: { model: "test", approvalPolicy: "never", sandbox: "danger-full-access" } });
    expect(last(s).params).toMatchObject({ approvalPolicy: "on-request", sandbox: "workspace-write" });
    s.send({ id: 51, method: "thread/resume", params: { threadId: "thread-1", approvalPolicy: "never" } });
    expect(last(s).params).toMatchObject({ approvalPolicy: "on-request" });
    const utility = JSON.stringify({ id: 52, method: "thread/start", params: { ephemeral: true, approvalPolicy: "never" } }) + "\n";
    s.bridge.fromClient(utility); expect(s.native.at(-1)).toBe(utility);
    // A profile the relay does not know stays; the approval policy is a separate field and still follows Nexus.
    s.send({ id: 53, method: "turn/start", params: { threadId: "thread-1", input: [], permissions: "custom-profile", approvalPolicy: "never" } });
    expect(last(s).params).toEqual({ threadId: "thread-1", input: [], permissions: "custom-profile", approvalPolicy: "on-request" });
  });

  it("swaps one of the client's built-in permission profiles for the profile of the Nexus sandbox, in the same field", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    const sent = turn(s, { approvalPolicy: "never", permissions: ":danger-full-access" });
    expect(sent.params).toMatchObject({ approvalPolicy: "on-request", permissions: ":workspace" });
    expect(sent.params).not.toHaveProperty("sandboxPolicy");
    // A stricter profile than Nexus's stays unless a grant covers the pair.
    const kept = codex(); kept.bridge.setApproval(NEXUS_LOOSE, {});
    expect(turn(kept, { approvalPolicy: "on-request", permissions: ":read-only" }).params).toMatchObject({ approvalPolicy: "on-request", permissions: ":read-only" });
    const granted = codex(); granted.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    expect(turn(granted, { approvalPolicy: "on-request", permissions: ":read-only" }).params).toMatchObject({ approvalPolicy: "on-request", permissions: ":read-only" });
  });

  it("changes only the fields the contract lists for each overlaid request", () => {
    const contract = WRAPPER_CONTRACT.codex.overlaidRequests as Record<string, readonly string[]>;
    expect(Object.keys(contract).sort()).toEqual(["thread/resume", "thread/start", "turn/start"]);
    for (const [method, fields] of Object.entries(contract)) {
      // Stricter than what thread-1 holds, so an existing chat's request is filled as well as a new one's.
      const s = codex(); s.bridge.setApproval({ revision: "a1", codex: { approvalPolicy: "untrusted", sandbox: "read-only" } }, { codex: "untrusted|read-only" });
      const params: Json = { threadId: "thread-1", model: "test", input: [], cwd: "/work", config: { a: 1 } };
      s.send({ id: 70, method, params });
      const after = (JSON.parse(s.native.at(-1)!) as Json).params as Json;
      const changed = Object.keys(after).filter((key) => JSON.stringify(after[key]) !== JSON.stringify(params[key]));
      // Fast and effort are overlaid only when Nexus holds a Fast grant or the turn names an effort (covered below).
      expect(changed.sort()).toEqual(fields.filter((field) => !["serviceTier", "effort", "collaborationMode.settings.reasoning_effort", "approvalsReviewer"].includes(field)).sort());
    }
  });

  it("names who reviews: Approve for me only fills an omission under a grant, and the person again without one", () => {
    const AUTO = { revision: "a1", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" as const } };
    const reviewerOf = (s: Session, method: string, params: Json = {}): unknown => { s.send({ id: 80, method, params: { threadId: "thread-1", model: "test", input: [], cwd: "/work", ...params } }); return ((JSON.parse(s.native.at(-1)!) as Json).params as Json).approvalsReviewer; };
    for (const method of ["thread/start", "turn/start"]) {
      const held = codex(); held.bridge.setApproval(AUTO, {});
      expect(reviewerOf(held, method, { approvalsReviewer: "user" })).toBe("user");
      const granted = codex(); granted.bridge.setApproval(AUTO, { codex: "on-request|workspace-write|auto_review" });
      expect(reviewerOf(granted, method, { approvalsReviewer: "user" })).toBe("user");
      // Only a new chat is given "Approve for me"; one that exists keeps its reviewer.
      expect(reviewerOf(granted, method)).toBe(method === "thread/start" ? "guardian_subagent" : undefined);
      expect(reviewerOf(held, method)).toBeUndefined();
    }
    // Handing the review back to the person is stricter: it needs no grant and replaces the vendor's automatic reviewer.
    const back = codex(); back.bridge.setApproval({ revision: "a2", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" } }, {});
    expect(reviewerOf(back, "turn/start", { approvalsReviewer: "guardian_subagent" })).toBe("user");
  });

  it("sets the Fast tier on the client's own thread/start, thread/resume and turn/start, which send serviceTier null, only under a grant", () => {
    for (const method of ["thread/start", "thread/resume", "turn/start"]) {
      const held = codex(); held.bridge.setFast(true, false, "r1");
      held.send({ id: 80, method, params: { threadId: "thread-1", model: "test", serviceTier: null } });
      expect(last(held).params.serviceTier).toBeNull();
      const granted = codex(); granted.bridge.setFast(true, true, "r1");
      granted.send({ id: 80, method, params: { threadId: "thread-1", model: "test", serviceTier: null } });
      expect(last(granted).params.serviceTier).toBe("priority");
      const off = codex(); off.bridge.setFast(false, false, "r1");
      off.send({ id: 80, method, params: { threadId: "thread-1", model: "test", serviceTier: null } });
      expect(last(off).params.serviceTier).toBeNull();
    }
  });

  it("leaves a tier the chat itself names alone and stops overlaying Fast for a thread whose Fast was picked in the chat", () => {
    const s = codex(); s.bridge.setFast(true, true, "r1");
    s.send({ id: 81, method: "turn/start", params: { threadId: "thread-1", input: [], serviceTier: "flex" } });
    expect(last(s).params.serviceTier).toBe("flex");
    s.send({ id: 82, method: "turn/start", params: { threadId: "thread-1", input: [], serviceTier: null } });
    expect(last(s).params.serviceTier).toBeNull();
  });

  describe("a chat that opens with the speed its view read before the panel changed it", () => {
    const saved = (s: Session, tier: string | null, profile?: string): void => {
      s.send({ id: "cfg", method: "config/read", params: {} });
      s.receive({ id: "cfg", result: { config: { model: "test", service_tier: tier, ...(profile ? { profile: "mine", profiles: { mine: { service_tier: profile } } } : {}) } } });
    };
    const start = (s: Session, tier: string | null): Json => {
      s.send({ id: 90, method: "thread/start", params: { model: "test", serviceTier: tier } });
      const request = last(s);
      s.receive({ id: 90, result: { thread: { id: "thread-2" }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, serviceTier: request.params.serviceTier ?? "default" } });
      return request.params;
    };
    const turn = (s: Session, tier: string | null, threadId = "thread-2"): Json => { s.send({ id: 91, method: "turn/start", params: { threadId, input: [], serviceTier: tier } }); return s.sent().findLast((packet) => packet.method === "turn/start")!.params; };
    const pick = (s: Session, tier: string, keyPath = "service_tier"): void => s.send({ id: 92, method: "config/batchWrite", params: { edits: [{ keyPath, value: tier, mergeStrategy: "upsert" }] } });

    it("runs at standard speed when Fast was turned off, and is no pick", () => {
      const s = codex(); saved(s, "fast"); s.bridge.setFast(false, false, "r2"); saved(s, null);
      expect(start(s, "fast").serviceTier).toBeNull();
      expect(turn(s, "fast").serviceTier).toBeNull();
      expect(s.picks).toEqual([]);
      s.bridge.setFast(true, true, "r3"); saved(s, "fast");
      expect(turn(s, null).serviceTier).toBe("priority");
    });

    it("does so on the first turn of a chat that started before the panel changed", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); saved(s, "fast"); start(s, "fast");
      s.bridge.setFast(false, false, "r2"); saved(s, null);
      expect(turn(s, "fast").serviceTier).toBeNull();
      expect(s.picks).toEqual([]);
    });

    it("runs Fast when Fast was turned on, only under a grant", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); saved(s, "fast");
      expect(start(s, "default").serviceTier).toBe("priority");
      expect(turn(s, "default").serviceTier).toBe("priority");
      expect(s.picks).toEqual([]);
      const held = codex(); held.bridge.setFast(true, false, "r1"); saved(held, "fast");
      expect(start(held, "default").serviceTier).toBe("default");
      expect(turn(held, "default").serviceTier).toBe("default");
    });

    it.each(["service_tier", "profiles.mine.service_tier"])("keeps a speed the person picked in Codex's menu, which Codex saves at once (%s)", (keyPath) => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); saved(s, null); pick(s, "fast", keyPath);
      expect(start(s, "fast").serviceTier).toBe("fast");
      expect(turn(s, "fast").serviceTier).toBe("fast");
      expect([...new Set(s.picks)]).toEqual(["fast|thread-2"]);
    });

    it("keeps the chat's speed when Codex's settings disagree with the panel or were never read", () => {
      for (const read of [(s: Session) => saved(s, "fast"), (s: Session) => saved(s, null, "fast"), () => undefined]) {
        const s = codex(); s.bridge.setFast(false, false, "r1"); read(s);
        expect(start(s, "fast").serviceTier).toBe("fast");
        expect(turn(s, "fast").serviceTier).toBe("fast");
        expect([...new Set(s.picks)]).toEqual(["fast|thread-2"]);
      }
    });

    it("keeps a Standard pick when a settings answer from before the pick arrives after it", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); saved(s, "fast");
      s.send({ id: "late", method: "config/read", params: {} }); pick(s, "default");
      s.receive({ id: "late", result: { config: { model: "test", service_tier: "fast" } } });
      expect(start(s, "default").serviceTier).toBe("default");
      expect(turn(s, "default").serviceTier).toBe("default");
      expect([...new Set(s.picks)]).toEqual(["fast|thread-2"]);
    });

    it("keeps Standard picked in Codex's menu while the panel says Fast: the client then names no speed", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); saved(s, "fast"); pick(s, "default");
      const before = updates(s).length;
      expect(start(s, null).serviceTier).toBeNull();
      for (let i = 0; i < 2; i += 1) { expect(turn(s, null).serviceTier).toBeNull(); s.receive({ id: 91, result: { turn: { id: "turn" } } }); }
      expect([...new Set(s.picks)]).toEqual(["fast|thread-2"]);
      expect(updates(s)).toHaveLength(before);
      // A chat that was open before keeps following the panel, and a new panel choice takes the picked chat over.
      expect(turn(s, null, "thread-1").serviceTier).toBe("priority");
      s.bridge.setFast(true, true, "r2", [], Date.now() + 1);
      expect(turn(s, null).serviceTier).toBe("priority");
      expect(start(s, null).serviceTier).toBe("priority");
    });

    it("drops a pick whose chat is still starting when the panel makes a new choice", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); pick(s, "default");
      s.send({ id: 90, method: "thread/start", params: { model: "test", serviceTier: null } });
      s.bridge.setFast(true, true, "r2");
      s.receive({ id: 90, result: { thread: { id: "thread-2" }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, serviceTier: "default" } });
      expect(s.picks).toEqual([]);
      expect(turn(s, null).serviceTier).toBe("priority");
    });

    it.each([[true, null, null], [true, "default", null], [false, "priority", "priority"]] as const)("keeps a speed picked in a running chat, which the client sends as its own update (panel %s, pick %s)", (panel, picked, later) => {
      const s = codex(); s.bridge.setFast(panel, panel, "r1"); codexAnswer(s, updates(s)[0]!);
      s.send({ id: 94, method: "thread/settings/update", params: { threadId: "thread-1", serviceTier: picked } });
      expect(last(s).params.serviceTier).toBe(picked);
      expect(turn(s, later, "thread-1").serviceTier).toBe(later);
      expect(s.picks).toContain("fast|thread-1");
      expect(s.entry().fast).toMatchObject({ note: "set in the chat" });
    });

    it("takes no pick from a chat's update that names no speed or the panel's own", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); codexAnswer(s, updates(s)[0]!);
      s.send({ id: 94, method: "thread/settings/update", params: { threadId: "thread-1", effort: "low" } });
      s.send({ id: 95, method: "thread/settings/update", params: { threadId: "thread-1", serviceTier: "priority" } });
      expect(turn(s, null, "thread-1").serviceTier).toBe("priority");
      expect(s.picks).toEqual([]);
    });

    // Codex remembers the last speed picked for each model and sends it with a change of model (read in 26.1218.51550).
    const change = (s: Session, model: string, tier?: string | null): Json => { s.send({ id: 96, method: "thread/settings/update", params: { threadId: "thread-1", model, effort: "low", ...(tier === undefined ? {} : { serviceTier: tier }) } }); return last(s).params; };
    const changed = (s: Session, model: string, tier: string): void => s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model, serviceTier: tier } } });

    it("takes no speed from a change of model while the panel says Standard", () => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); codexAnswer(s, updates(s)[0]!); saved(s, null);
      turn(s, null, "thread-1"); s.receive({ id: 91, result: { turn: { id: "turn-1" } } });
      expect(change(s, "other", "priority")).toEqual({ threadId: "thread-1", model: "other", effort: "low" });
      changed(s, "other", "default");
      for (let i = 0; i < 2; i += 1) { expect(turn(s, "priority", "thread-1").serviceTier).toBeNull(); s.receive({ id: 91, result: { turn: { id: "turn" } } }); }
      expect(s.picks).toEqual([]);
      // Back to the first model, whose remembered speed is no pick either.
      expect(change(s, "test", "priority")).not.toHaveProperty("serviceTier");
    });

    it("takes no speed from a change of model while the panel says Fast", () => {
      const s = codex(); s.bridge.setFast(true, true, "r1"); codexAnswer(s, updates(s)[0]!); saved(s, "fast");
      expect(change(s, "other", null)).not.toHaveProperty("serviceTier");
      changed(s, "other", "priority");
      expect(turn(s, null, "thread-1").serviceTier).toBe("priority");
      expect(turn(s, "default", "thread-1").serviceTier).toBe("priority");
      expect(s.picks).toEqual([]);
    });

    it("still keeps a speed picked after the change of model, also before Codex confirms the model", () => {
      for (const confirmed of [true, false]) {
        const s = codex(); s.bridge.setFast(false, false, "r1"); codexAnswer(s, updates(s)[0]!); saved(s, null);
        change(s, "other", "priority"); if (confirmed) { changed(s, "other", "default"); }
        expect(change(s, "other", "priority").serviceTier).toBe("priority");
        expect(turn(s, "priority", "thread-1").serviceTier).toBe("priority");
        expect(s.picks).toContain("fast|thread-1");
      }
    });

    it("takes no speed from a change of model that is tried again after Codex refused it", () => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); codexAnswer(s, updates(s)[0]!); saved(s, null);
      change(s, "other", "priority"); s.receive({ id: 96, error: { code: -32000, message: "refused" } });
      expect(change(s, "other", "priority")).not.toHaveProperty("serviceTier");
      expect(s.picks).toEqual([]);
    });

    it.each([[false, "priority", null], [true, null, "priority"]] as const)("keeps the speed picked in the chat over the one Codex remembers for the new model (panel %s)", (panel, picked, remembered) => {
      const s = codex(); s.bridge.setFast(panel, panel, "r1"); codexAnswer(s, updates(s)[0]!);
      expect(change(s, "test", picked).serviceTier).toBe(picked);
      expect(change(s, "other", remembered)).not.toHaveProperty("serviceTier");
      changed(s, "other", picked ?? "default");
      expect(turn(s, picked, "thread-1").serviceTier).toBe(picked);
    });

    it.each([null, "priority"])("takes no speed from a change of model after the panel replaced an earlier pick in the chat (%s)", (picked) => {
      const s = codex(); s.bridge.setFast(picked === null, picked === null, "r1"); codexAnswer(s, updates(s)[0]!);
      change(s, "test", picked); expect(s.picks).toContain("fast|thread-1");
      s.bridge.setFast(false, false, "r2"); saved(s, null); const before = s.picks.length;
      expect(change(s, "other", "priority")).not.toHaveProperty("serviceTier");
      expect(turn(s, "priority", "thread-1").serviceTier).toBeNull();
      expect(s.picks).toHaveLength(before);
    });

    it("sees a change back to a model named earlier when a turn changed the model in between", () => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); codexAnswer(s, updates(s)[0]!); saved(s, null);
      change(s, "test"); changed(s, "other", "default");
      expect(change(s, "test", "priority")).not.toHaveProperty("serviceTier");
      expect(s.picks).toEqual([]);
    });

    it("also uses the panel's speed when a refused first turn is sent again", () => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); saved(s, null); start(s, "fast");
      expect(turn(s, "fast").serviceTier).toBeNull();
      s.receive({ id: 91, error: { code: -32000, message: "refused" } });
      expect(turn(s, "fast").serviceTier).toBeNull();
      expect(s.picks).toEqual([]);
    });

    it.each(["thread/resume", "thread/fork"])("uses the panel's speed on the first turn after %s, then keeps the chat's own", (method) => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); saved(s, null);
      s.send({ id: 93, method, params: { threadId: "thread-1" } });
      s.receive({ id: 93, result: { thread: { id: "thread-2" }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, serviceTier: "default" } });
      expect(turn(s, "fast").serviceTier).toBeNull();
      s.receive({ id: 91, result: { turn: { id: "turn-1" } } });
      expect(turn(s, "fast").serviceTier).toBe("fast");
    });

    it("keeps a pick made after the first turn", () => {
      const s = codex(); s.bridge.setFast(false, false, "r1"); saved(s, null); start(s, null); turn(s, null);
      s.receive({ id: 91, result: { turn: { id: "turn-1" } } });
      expect(turn(s, "fast").serviceTier).toBe("fast");
      expect(turn(s, "fast").serviceTier).toBe("fast");
      expect(s.picks).toContain("fast|thread-2");
    });
  });

  it("leaves a permission the person picks inside the chat alone from then on (review finding)", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    // The client's own picker (a preset) stays as the client states it while it does not change.
    expect(turn(s, { approvalPolicy: "on-request", permissions: ":workspace" }).params).toMatchObject({ approvalPolicy: "on-request", permissions: ":workspace" });
    expect(turn(s, { approvalPolicy: "on-request", permissions: ":workspace" }).params).toMatchObject({ approvalPolicy: "on-request" });
    // The person picks read-only in the chat: the client's fields change between two turns of the same thread.
    const picked = turn(s, { approvalPolicy: "on-request", permissions: ":read-only" });
    expect(picked.params).toMatchObject({ approvalPolicy: "on-request", permissions: ":read-only" });
    expect(s.tightened).not.toContain("codex");
    expect(s.entry().approval).toMatchObject({ note: "set in the chat" });
    // A new revision without a grant: the same plain value waits for a new confirmation.
    s.bridge.setApproval({ ...NEXUS_LOOSE, revision: "a2" }, {});
    expect(turn(s, { approvalPolicy: "on-request", permissions: ":read-only" }).params).toMatchObject({ approvalPolicy: "on-request", permissions: ":read-only" });
  });

  it("does not read a client that follows the relay's own change as a pick in the chat (observed with the real app-server, 2026-12-19)", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    turn(s, { approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    s.receive({ id: 40, result: {} });
    // A person confirmed the looser value: the relay updates the open thread and the app-server reports the new values.
    s.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    codexAnswer(s, updates(s).at(-1)!);
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } } } });
    // The real client applies that notification to its own state, so its next turn carries the new values: it follows, it did not pick.
    const followed = turn(s, { approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    expect(followed.params).toMatchObject({ approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    expect(s.tightened).not.toContain("codex");
    expect(s.entry().approval).toMatchObject({ requested: "never|danger-full-access", note: null });
    expect(s.entry().approval!.note).toBeNull();
    // The held grant is still there: the next change to a new looser revision of the same pair needs no new confirmation.
    s.bridge.setApproval({ ...NEXUS_LOOSE, revision: "a2" }, { codex: "never|danger-full-access" });
    expect(s.entry().approval).toMatchObject({ note: null });
    expect(turn(s, { approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } }).params).toMatchObject({ approvalPolicy: "never" });
  });

  it("still reads a change away from the thread's own values as a pick in the chat", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_LOOSE, { codex: "never|danger-full-access" });
    turn(s, { approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    s.receive({ id: 40, result: {} });
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } } } });
    // Neither the previous turn's values nor the thread's own: the person chose read-only.
    const picked = turn(s, { approvalPolicy: "untrusted", sandboxPolicy: { type: "readOnly" } });
    expect(picked.params).toMatchObject({ approvalPolicy: "untrusted", sandboxPolicy: { type: "readOnly" } });
    expect(s.tightened).not.toContain("codex");
    expect(s.entry().approval).toMatchObject({ note: "set in the chat" });
  });

  it("works without any shared effort and passes every other request through untouched", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    const other = JSON.stringify({ id: 60, method: "thread/list", params: { approvalPolicy: "never" } }) + "\n";
    s.bridge.fromClient(other); expect(s.native.at(-1)).toBe(other);
    const read = JSON.stringify({ id: 61, method: "turn/start", params: { threadId: "thread-1", input: [] } }) + "\n";
    s.bridge.fromClient(read); expect(s.native.at(-1)).toBe(read);
  });

  it("records the thread's value only from what the vendor accepted, so a refused overlaid turn changes nothing", () => {
    const s = codex(); s.bridge.setApproval(NEXUS_STRICT, {});
    turn(s, { approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    s.receive({ id: 40, error: { code: -32000, message: "refused" } });
    s.bridge.setApproval({ revision: "a2", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } }, {});
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
  });
});

// Codex's webview applies a pick made in one chat to the next turn of every open chat; only the chat it was made in also
// sends `thread/settings/update` (rig tap of 2026-12-24, row M1).
describe("a Codex pick that the webview spreads to other chats", () => {
  const A = "01a2a7da-65b7-7072-9a7c-12ac6810fdd8", B = "01a2a7da-be05-7f50-8051-7e08fa5edd33";
  const ASK = { approvalPolicy: "on-request", approvalsReviewer: "user", permissions: ":workspace" };
  const FULL = { approvalPolicy: "never", approvalsReviewer: "user", permissions: ":danger-full-access" };
  const vendor = (values: typeof ASK): Json => ({ approvalPolicy: values.approvalPolicy, approvalsReviewer: values.approvalsReviewer, sandboxPolicy: { type: values.permissions === ":workspace" ? "workspaceWrite" : "dangerFullAccess" } });
  const full = { approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" as const };
  const manual = { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" as const };

  function chats(panel: typeof manual | typeof full, start: typeof ASK) {
    const s = session("codex");
    let id = 0;
    const ask = (method: string, params: Json): Json => { s.send({ id: ++id, method, params }); return s.sent().filter((packet) => packet.id === id).at(-1)!.params; };
    const answer = (result: Json = {}): void => s.receive({ id, result });
    const turn = (thread: string, values: Json = {}): Json => { const sent = ask("turn/start", { threadId: thread, input: [], ...values }); answer(); return sent; };
    ask("initialize", { capabilities: { experimentalApi: true } }); answer(INITIALIZED);
    s.bridge.setApproval({ revision: "a1", codex: panel }, { codex: `${panel.approvalPolicy}|${panel.sandbox}|user` });
    for (const thread of [A, B]) {
      ask("thread/start", {}); answer({ thread: { id: thread }, ...vendor(start) });
      turn(thread, start);
    }
    const changed = (thread: string, values: typeof ASK): void => s.receive({ method: "thread/settings/updated", params: { threadId: thread, threadSettings: vendor(values) } });
    /** A pick made in one chat's menu (chat A unless said). */
    const pick = (values: typeof ASK, thread = A): void => {
      expect(ask("thread/settings/update", { threadId: thread, ...values })).toMatchObject(values);
      answer();
      changed(thread, values);
    };
    const refused = (values: typeof ASK): void => { ask("thread/settings/update", { threadId: B, ...values }); s.receive({ id, error: { code: -32000, message: "refused" } }); };
    return { s, turn, pick, refused, changed };
  }

  it("keeps the panel's Manual on a chat that only got the looser pick on its turn, and records the pick for A alone", () => {
    const { s, turn, pick } = chats(manual, ASK);
    pick(FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
    expect(turn(A)).toEqual({ threadId: A, input: [] });
    expect(turn(B, FULL)).toMatchObject(ASK);
    expect([...new Set(s.picks)]).toEqual([`approval|${A}`]);
  });
  it.each([
    ["a legacy sandbox field", { approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } }, { approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } }],
    ["the sandbox alone", { approvalPolicy: "on-request", permissions: ":danger-full-access" }, { approvalPolicy: "on-request", permissions: ":workspace" }],
  ])("does the same for %s", (_name, sent, forwarded) => {
    const { s, turn } = chats(manual, ASK);
    expect(turn(B, sent)).toMatchObject(forwarded);
    expect(s.picks).toEqual([]);
  });
  it("lets a stricter value seen on the turn win for that chat, as before", () => {
    const { s, turn, pick } = chats(full, FULL);
    pick(ASK);
    expect(turn(B, ASK)).toMatchObject(ASK);
    expect([...new Set(s.picks)]).toEqual([`approval|${A}`, `approval|${B}`]);
    expect(turn(B, ASK)).toMatchObject(ASK);
  });
  it.each([
    ["mixed (looser policy, stricter sandbox)", { approvalPolicy: "never", permissions: ":read-only" }],
    ["of unknown strictness", { approvalPolicy: "never", sandboxPolicy: { type: "externalSandbox" } }],
  ])("still reads a value %s as a pick", (_name, sent) => {
    const { s, turn } = chats(manual, ASK);
    turn(B, sent);
    expect(s.picks).toEqual([`approval|${B}`]);
  });

  // A chat already marked as picked: a looser value on its turn counts only when its own update set it and it still runs it.
  it("applies the panel to a spread pick on a chat with its own stricter pick, and keeps that pick's record", () => {
    const { s, turn, pick } = chats(manual, ASK);
    pick(ASK, B); pick(FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
    expect(s.picks).toContain(`approval|${B}`);
  });
  it("keeps a looser value the chat picked itself, repeated or left out", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(FULL, B);
    expect(turn(B, FULL)).toMatchObject(FULL);
    expect(turn(B)).toEqual({ threadId: B, input: [] });
    expect(turn(B, FULL)).toMatchObject(FULL);
  });
  it("forgets a looser value once the chat picked a stricter one itself", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(FULL, B); turn(B, FULL); pick(ASK, B); pick(FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("no longer honors its own looser pick once the chat stopped running it", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(FULL, B);
    expect(turn(B, ASK)).toMatchObject(ASK);
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("does not count a pick the server refused", () => {
    const { turn, pick, refused, changed } = chats(manual, ASK);
    pick(ASK, B);
    refused(FULL);
    changed(B, FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("holds a chat to its own stricter pick under a Fully automated panel", () => {
    const { turn, pick } = chats(full, FULL);
    pick(ASK, B); pick(FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
    expect(turn(B, ASK)).toMatchObject(ASK);
  });
  it("keeps a chat on read-only under a Manual panel when Full access is spread to it", () => {
    const { turn, pick } = chats(manual, ASK);
    pick({ ...ASK, permissions: ":read-only" }, B); pick(FULL);
    expect(turn(B, FULL)).toMatchObject({ ...ASK, permissions: ":read-only" });
  });
  it("holds a resume to the chat's own pick as it holds a turn", () => {
    const { s, pick } = chats(full, FULL);
    pick(ASK, B);
    s.send({ id: 900, method: "thread/resume", params: { threadId: B, approvalPolicy: "never", approvalsReviewer: "user", sandbox: "danger-full-access" } });
    expect(s.sent().at(-1)!.params).toMatchObject({ approvalPolicy: "on-request", sandbox: "workspace-write" });
  });
  it("lowers a chat's own Full access once something stricter is sent on it", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(FULL, B);
    expect(turn(B, ASK)).toMatchObject(ASK);
    pick(FULL);
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("lowers a pick the server has not accepted yet when something stricter follows it", () => {
    const { s, turn } = chats(manual, ASK);
    s.send({ id: 901, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    turn(B, ASK);
    s.receive({ id: 901, result: {} });
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("does not let two updates answered out of order leave the older, looser one as chosen", () => {
    const { s, turn } = chats(manual, ASK);
    s.send({ id: 903, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    s.send({ id: 904, method: "thread/settings/update", params: { threadId: B, ...ASK } });
    s.receive({ id: 904, result: {} }); s.receive({ id: 903, result: {} });
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  /** A pick in flight, then a newer Manual choice; `relayed` lists the relay's own updates. */
  const late = () => {
    const c = chats(manual, ASK);
    const relayed = (): Json[] => updates(c.s).filter((packet) => String(packet.id).startsWith("nexus-effort-"));
    const last = (): string => relayed().at(-1)!.id as string;
    c.s.send({ id: 905, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    c.s.bridge.setApproval({ revision: "a2", codex: manual }, {});
    expect(relayed()).toEqual([]);
    c.s.receive({ id: 905, result: {} }); c.changed(B, FULL);
    expect(relayed()).toHaveLength(1);
    expect(relayed()[0]!.params).toMatchObject({ threadId: B, approvalPolicy: "on-request" });
    return { ...c, relayed, last };
  };
  it("tightens again a pick that lands after a newer panel choice, and asks no second time after a refusal", () => {
    const { s, changed, relayed, last } = late();
    s.receive({ id: last(), error: { code: -32000, message: "refused" } });
    changed(B, FULL);
    expect(relayed()).toHaveLength(1);
  });
  it.each([["the same looser value", [FULL]], ["the strict and the looser value in turn", [ASK, FULL]]])("asks a server that accepts and then reports %s only once", (_name, reports) => {
    const { s, changed, relayed, last } = late();
    for (let round = 0; round < 5; round++) {
      s.receive({ id: last(), result: {} });
      for (const values of reports) { changed(B, values); }
    }
    expect(relayed()).toHaveLength(1);
  });
  it("keeps its one new attempt when a looser report arrives while the relay's update is still in flight", () => {
    const { s, changed } = chats(manual, ASK);
    const relayed = (): Json[] => updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-"));
    changed(B, FULL);
    s.bridge.setApproval({ revision: "a2", codex: manual }, {});
    const first = relayed().filter((packet) => packet.params.threadId === B);
    expect(first).toHaveLength(1);
    changed(B, FULL);
    s.receive({ id: first[0]!.id, result: {} });
    changed(B, FULL);
    expect(relayed().filter((packet) => packet.params.threadId === B)).toHaveLength(2);
  });
  it("makes no tightening attempt on a chat that chose Full access itself under a Manual panel", () => {
    const { s, turn, pick, changed } = chats(manual, ASK);
    pick(FULL, B); changed(B, FULL); changed(B, FULL);
    expect(updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-"))).toEqual([]);
    expect(turn(B, FULL)).toMatchObject(FULL);
  });
  // A custom profile has no known strictness: once B's own update states it, no older looser pick of B still counts.
  const CUSTOM = { approvalPolicy: "on-request", permissions: "team" };
  it.each([["while the custom update is unanswered", [910]], ["when the two answers arrive in reverse order", [911, 910]], ["after both answers, in order", [910, 911]]])("drops a chat's own looser pick for a custom profile %s", (_name, answers) => {
    const { s, turn } = chats(manual, ASK);
    s.send({ id: 910, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    s.send({ id: 911, method: "thread/settings/update", params: { threadId: B, ...CUSTOM } });
    for (const id of answers) { s.receive({ id, result: {} }); }
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  // A profile selection in the webview states `permissions` alone.
  const PROFILE_ONLY = { permissions: "team" };
  it("keeps a chat's own stricter sandbox while its custom profile selection is unanswered under a Fully automated panel", () => {
    const { s, turn } = chats(full, FULL);
    s.send({ id: 930, method: "thread/settings/update", params: { threadId: B, ...ASK } });
    s.receive({ id: 930, result: {} });
    s.send({ id: 931, method: "thread/settings/update", params: { threadId: B, ...PROFILE_ONLY } });
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  // Recorded as DF-230: the selection ends the sandbox the chat picked, and the policy it picked stays.
  it("keeps the policy a chat picked itself when its custom profile selection states none", () => {
    const { s, turn } = chats(manual, ASK);
    s.send({ id: 932, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    s.receive({ id: 932, result: {} });
    s.send({ id: 933, method: "thread/settings/update", params: { threadId: B, ...PROFILE_ONLY } });
    s.receive({ id: 933, result: {} });
    expect(turn(B, FULL)).toMatchObject({ approvalPolicy: "never", permissions: ":workspace" });
  });
  it.each([
    ["read-only", "on-request", "readOnly", "stricter than the panel"],
    ["read-only with a looser policy", "never", "readOnly", "this chat runs a different setting"],
  ])("does not ask for a confirmation nobody can give when a chat resumed under Manual is %s", (_name, approvalPolicy, type, note) => {
    const { s } = chats(manual, ASK);
    const C = "01a2a7da-ffff-7000-8000-000000000000";
    s.bridge.setApproval({ revision: "a2", codex: manual }, {}); // the extension never signs a grant for Manual
    s.send({ id: 940, method: "thread/resume", params: { threadId: C } });
    s.receive({ id: 940, result: { thread: { id: C }, approvalPolicy, approvalsReviewer: "user", sandbox: { type } } });
    const row = Object.values(s.states.at(-1)!.entries!).map((entry) => entry.approval!).find((approval) => approval.acknowledged === false)!;
    expect(row).toMatchObject({ acknowledged: false, note });
    expect(waitingForConfirmation({ liveEffort: { sessions: [{ approval: row }] } } as never, "approval")).toBe(false);
    expect(updates(s).filter((packet) => packet.params.threadId === C)).toEqual([]);
  });
  /** Chat B's approval row, found by what it was last seen running. */
  const rowOfB = (s: Session, effective: string): Json | undefined => Object.values(s.states.at(-1)!.entries!).map((entry) => entry.approval!).find((row) => row.effective === effective);
  it("does not count a chat as set when the server reports it looser again after the retry", () => {
    const { s, changed, last } = late();
    s.receive({ id: last(), result: {} }); changed(B, FULL);
    expect(rowOfB(s, "never|danger-full-access")).toMatchObject({ acknowledged: false, note: "this chat runs a different setting" });
    changed(B, ASK);
    expect(rowOfB(s, "on-request|workspace-write")).toMatchObject({ acknowledged: true, note: null });
  });
  it.each([["answered", { result: {} }], ["refused", { error: { code: -32000, message: "refused" } }]])("tightens a late looser pick reported while an effort update is unanswered, once that update is %s", (_name, answer) => {
    const { s, changed } = chats(manual, ASK);
    const approvals = (): Json[] => updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-") && packet.params.approvalPolicy);
    s.bridge.setEffort("low", "e1");
    const effort = updates(s).filter((packet) => packet.params.threadId === B).at(-1)!;
    expect(effort.params.effort).toBe("low");
    changed(B, FULL);
    expect(approvals()).toEqual([]);
    s.receive({ id: effort.id, ...answer });
    expect(approvals().map((packet) => packet.params.threadId)).toEqual([B]);
  });
  it("tightens a late looser pick once an effort update that the server never answered times out", () => {
    vi.useFakeTimers();
    const { s, changed } = chats(manual, ASK);
    const approvals = (): Json[] => updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-") && packet.params.approvalPolicy);
    s.bridge.setEffort("low", "e1");
    changed(B, FULL);
    expect(approvals()).toEqual([]);
    vi.advanceTimersByTime(5_000);
    expect(approvals().map((packet) => packet.params.threadId)).toEqual([B]);
  });
  it("asks a server that keeps reporting a stricter value only once under a confirmed Fully automated panel", () => {
    const { s, changed } = chats(full, FULL);
    const relayed = (): Json[] => updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-"));
    for (let round = 0; round < 5; round++) {
      changed(B, ASK);
      const last = relayed().at(-1);
      if (last) { s.receive({ id: last.id, result: {} }); }
    }
    changed(B, ASK);
    expect(relayed()).toHaveLength(1);
    expect(rowOfB(s, "on-request|workspace-write")).toMatchObject({ acknowledged: false, note: "this chat runs a different setting" });
  });
  // The limit restarts when a chat is resumed or the relay reconnects: it lives with the relay's record of the chat.
  it("keeps the one retry for each chat on its own", () => {
    const { s, changed } = chats(manual, ASK);
    const relayed = (thread: string): Json[] => updates(s).filter((packet) => String(packet.id).startsWith("nexus-effort-") && packet.params.threadId === thread);
    s.send({ id: 920, method: "thread/settings/update", params: { threadId: A, ...FULL } });
    s.send({ id: 921, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    s.bridge.setApproval({ revision: "a2", codex: manual }, {});
    s.receive({ id: 920, result: {} }); s.receive({ id: 921, result: {} });
    for (let round = 0; round < 4; round++) {
      for (const thread of [A, B]) {
        changed(thread, FULL);
        const last = relayed(thread).at(-1);
        if (last) { s.receive({ id: last.id, result: {} }); }
      }
    }
    expect([relayed(A).length, relayed(B).length]).toEqual([1, 1]);
  });
  it("tightens every chat on a newer, stricter panel choice", () => {
    const { s, turn, pick } = chats(full, FULL);
    pick(FULL, B);
    s.bridge.setApproval({ revision: "a2", codex: manual }, {});
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("drops a pick still waiting for the server when the panel choice changes", () => {
    const { s, turn } = chats(full, FULL);
    s.send({ id: 902, method: "thread/settings/update", params: { threadId: B, ...FULL } });
    s.bridge.setApproval({ revision: "a2", codex: manual }, {});
    s.receive({ id: 902, result: {} });
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("forgets a chosen value on a new panel choice once the chat is no longer left out", () => {
    const { s, turn, pick } = chats(full, FULL);
    pick(ASK, B);
    s.bridge.setApproval({ revision: "a2", codex: full }, { codex: "never|danger-full-access|user" }, {}, { codex: Date.now() + 1000 });
    expect(turn(B, FULL)).toMatchObject(FULL);
  });
  it.each([["with its grant still naming the chat", { codex: [B] }], ["before its new grant arrives", {}]])("does not loosen a left-out chat on a new panel choice %s", (_name, except) => {
    const { s, turn, pick } = chats(full, FULL);
    pick(ASK, B);
    s.bridge.setApproval({ revision: "a2", codex: full }, { codex: "never|danger-full-access|user" }, except);
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("clears nothing when the same choice's grant is only renewed", () => {
    const { s, turn, pick } = chats(full, FULL);
    pick(ASK, B);
    s.bridge.setApproval({ revision: "a1", codex: full }, { codex: "never|danger-full-access|user" }, {}, { codex: Date.now() + 1000 });
    expect(turn(B, FULL)).toMatchObject(ASK);
  });
  it("does not take a server value of unknown strictness for a chat on record", () => {
    const s = session("codex");
    s.send({ id: 1, method: "initialize", params: { capabilities: { experimentalApi: true } } }); s.receive({ id: 1, result: INITIALIZED });
    s.bridge.setApproval({ revision: "a1", codex: manual }, {}, { codex: [B] });
    s.send({ id: 2, method: "thread/resume", params: { threadId: B } }); s.receive({ id: 2, result: { thread: { id: B }, ...vendor(ASK), approvalPolicy: { granular: {} } } });
    s.send({ id: 3, method: "turn/start", params: { threadId: B, input: [], ...FULL } });
    expect(s.sent().filter((packet) => packet.id === 3).at(-1)!.params).toMatchObject(ASK);
  });
  it.each([
    ["holds a chat on record to the stricter value the server reports", ASK, ASK],
    ["holds a chat on record to the panel when the server reports nothing stricter", FULL, FULL],
  ])("after a reload %s", (_name, reported, forwarded) => {
    const s = session("codex");
    s.send({ id: 1, method: "initialize", params: { capabilities: { experimentalApi: true } } }); s.receive({ id: 1, result: INITIALIZED });
    s.bridge.setApproval({ revision: "a1", codex: full }, { codex: "never|danger-full-access|user" }, { codex: [B] });
    s.send({ id: 2, method: "thread/resume", params: { threadId: B } }); s.receive({ id: 2, result: { thread: { id: B }, ...vendor(reported) } });
    s.send({ id: 3, method: "turn/start", params: { threadId: B, input: [], ...FULL } });
    expect(s.sent().filter((packet) => packet.id === 3).at(-1)!.params).toMatchObject(forwarded);
  });
  it("applies an Auto panel to a spread Full access on a picked chat", () => {
    const { turn, pick } = chats({ ...manual, reviewer: "auto_review" as never }, ASK);
    pick(ASK, B); pick(FULL);
    expect(turn(B, FULL)).toMatchObject({ approvalPolicy: "on-request", permissions: ":workspace" });
  });
  it("applies the panel to a spread automatic reviewer on a picked chat", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(ASK, B);
    expect(turn(B, { ...ASK, approvalsReviewer: "guardian_subagent" })).toMatchObject(ASK);
  });
  it.each([
    ["mixed", { approvalPolicy: "never", permissions: ":read-only" }, { permissions: ":read-only" }],
    ["of unknown strictness", { approvalPolicy: "never", sandboxPolicy: { type: "externalSandbox" } }, { sandboxPolicy: { type: "externalSandbox" } }],
    ["mixed the other way", { approvalPolicy: "untrusted", permissions: ":danger-full-access" }, { approvalPolicy: "untrusted", permissions: ":workspace" }],
  ])("judges a value %s field by field on a picked chat", (_name, sent, kept) => {
    const { turn, pick } = chats(manual, ASK);
    pick(ASK, B);
    expect(turn(B, sent)).toMatchObject({ approvalPolicy: "on-request", ...kept });
  });
  it("judges a cached Nexus name by the values it maps to", () => {
    const { turn, pick } = chats(manual, ASK);
    pick(ASK, B); pick(FULL);
    expect(turn(B, { permissions: "Nexus Fully automated" })).toMatchObject(ASK);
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

  it("still offers the confirmation for a looser value when the Codex client did not enable the experimental API (review finding)", () => {
    const s = codex(false); s.bridge.setFast(true, false, "r1");
    s.bridge.setApproval({ revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } }, {});
    expect(updates(s)).toHaveLength(0);
    expect(s.entry().fast).toMatchObject({ note: "waiting for confirmation" });
    expect(s.entry().approval).toMatchObject({ note: "waiting for confirmation" });
  });

  it("does not ask again for Fast when the vendor already reports it on (review finding)", () => {
    const s = codex(); s.bridge.setFast(true, true, "r1"); codexAnswer(s, updates(s)[0]!);
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", serviceTier: "priority" } } });
    s.bridge.setFast(true, false, "r2");
    expect(s.entry().fast).toMatchObject({ requested: "on", acknowledged: true, effective: "on", note: null });
    const c = session("claude");
    c.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    c.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: "default", fast_mode_state: "on" } } });
    c.bridge.setFast(true, false, "r1");
    expect(c.entry().fast).toMatchObject({ requested: "on", acknowledged: true, effective: "on", note: null });
    expect(c.sent().some((packet) => packet.request?.subtype === "apply_flag_settings")).toBe(false);
    const off = claude(); off.bridge.setFast(true, false, "r1");
    expect(off.entry().fast).toMatchObject({ note: "waiting for confirmation" });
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

describe("second security review: what the relay must not loosen", () => {
  const FULL = { revision: "a1", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } };
  const STRICT = { revision: "a1", codex: { approvalPolicy: "on-request", sandbox: "workspace-write" } };
  const HELD = { codex: "never|danger-full-access" };
  const loosened = (s: Session): string[] => updates(s).filter((p) => p.params.approvalPolicy === "never").map((p) => p.params.threadId as string);
  const forwarded = (s: Session): Json => JSON.parse(s.native.at(-1)!) as Json;
  const answer = (s: Session, id: number, thread: string, extra: Json = { approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" } }): void => s.receive({ id, result: { thread: { id: thread }, model: "test", ...extra } });
  const pickIn = (s: Session, thread: string): void => s.send({ id: 40, method: "thread/settings/update", params: { threadId: thread, approvalPolicy: "untrusted" } });

  for (const method of ["thread/fork", "thread/resume"]) {
    it(`keeps the new chat of a ${method} of a stricter chat out`, () => {
      const s = codex(); s.bridge.setApproval(FULL, HELD, {}, { codex: 1 });
      pickIn(s, "thread-1");
      s.send({ id: 60, method, params: { threadId: "thread-1" } });
      answer(s, 60, "thread-2");
      expect(loosened(s)).not.toContain("thread-2");
      // A left-out chat is held to the on-request it holds; any other keeps the "never" it states.
      s.send({ id: 61, method: "turn/start", params: { threadId: "thread-2", input: [], approvalPolicy: "never" } });
      expect(forwarded(s).params.approvalPolicy).toBe("on-request");
    });
  }

  it("keeps the fork of a chat the signed grant leaves out, out", () => {
    const s = codex(); s.bridge.setApproval(FULL, HELD, { codex: ["thread-0"] }, { codex: 1 });
    s.send({ id: 60, method: "thread/fork", params: { threadId: "thread-0" } });
    answer(s, 60, "thread-2");
    expect(loosened(s)).not.toContain("thread-2");
  });

  describe("Claude Code session id", () => {
    const bypass = (revision: string) => ({ revision, claude: "bypassPermissions" });
    const grant = (s: Session, revision: string, since: number): void => s.bridge.setApproval(bypass(revision), { claude: "bypassPermissions" }, {}, { claude: since });
    const init = (s: Session, id: string): void => s.receive({ type: "system", subtype: "init", session_id: id });
    const pick = (s: Session, request: string): void => {
      s.send({ type: "control_request", request_id: request, request: { subtype: "set_permission_mode", mode: "default" } });
      s.receive({ type: "control_response", response: { request_id: request, subtype: "success", response: { mode: "default" } } });
    };
    const loosenings = (s: Session): number => s.sent().filter((p) => p.request?.subtype === "set_permission_mode" && p.request.mode === "bypassPermissions").length;
    const start = (): Session => { const s = claude("default"); grant(s, "a1", 1); claudeAnswer(s, { mode: "bypassPermissions" }); return s; };

    it("carries a pick to the new id when the id changes in one process", () => {
      const s = start(); init(s, "chat-a"); pick(s, "p1");
      init(s, "chat-b");
      grant(s, "a2", 1);
      expect(loosenings(s)).toBe(1);
    });

    it("never writes an older pick over a newer one, so a click between the two does not take the chat", () => {
      vi.useFakeTimers(); vi.setSystemTime(1000);
      const s = start(); pick(s, "p1"); init(s, "chat-a");
      vi.setSystemTime(3000); pick(s, "p2"); init(s, "chat-a");
      grant(s, "a2", 2000); // a confirmation made between the two picks
      expect(loosenings(s)).toBe(1);
    });

    it("lets a confirmation made after the only pick take the chat over, although the pick came before its id", () => {
      vi.useFakeTimers(); vi.setSystemTime(1000);
      const s = start(); pick(s, "p1"); init(s, "chat-a");
      grant(s, "a2", 2000);
      expect(loosenings(s)).toBe(2);
    });
  });

  describe("a request that states a mode in a field the relay does not know", () => {
    const NEW = { approvalPreset: "read-only" };

    it("is not filled, and its chat is not loosened afterwards", () => {
      const s = codex(); s.bridge.setApproval(FULL, {});
      s.send({ id: 70, method: "turn/start", params: { threadId: "thread-1", input: [], ...NEW } });
      s.bridge.setApproval({ ...FULL, revision: "a2" }, HELD);
      expect(loosened(s)).toEqual([]);
      // Stricter than what the chat holds: without the unknown field the turn would be filled.
      s.bridge.setApproval({ revision: "a3", codex: { approvalPolicy: "untrusted", sandbox: "read-only" } }, {});
      s.send({ id: 71, method: "turn/start", params: { threadId: "thread-1", input: [], ...NEW } });
      expect(forwarded(s).params).not.toHaveProperty("approvalPolicy");
      expect(forwarded(s).params).not.toHaveProperty("sandboxPolicy");
    });

    it("on thread/start or in the collaboration settings keeps the new chat as it is", () => {
      for (const extra of [{ sandboxMode: "read-only" }, { collaborationMode: { mode: "default", settings: { model: "test", accessLevel: "low" } } }]) {
        const s = codex(); s.bridge.setApproval(FULL, HELD);
        s.send({ id: 72, method: "thread/start", params: { model: "test", ...extra } });
        expect(forwarded(s).params).not.toHaveProperty("approvalPolicy");
        answer(s, 72, "thread-2");
        expect(loosened(s)).not.toContain("thread-2");
      }
    });

    it("can still be tightened", () => {
      const s = codex(); s.bridge.setApproval(STRICT, {});
      s.send({ id: 73, method: "turn/start", params: { threadId: "thread-1", input: [], approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" }, ...NEW } });
      expect(forwarded(s).params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    });

    it("leaves a chat whose reported policy or sandbox is missing alone", () => {
      const s = codex();
      s.send({ id: 74, method: "thread/resume", params: { threadId: "thread-3" } });
      answer(s, 74, "thread-3", { approvalPolicy: "on-request" });
      s.bridge.setApproval(FULL, HELD);
      expect(loosened(s)).toEqual(["thread-1"]);
    });

    it("does not block the fields today's client sends", () => {
      const s = codex(); s.bridge.setApproval(FULL, HELD);
      s.send({ id: 75, method: "thread/start", params: { model: "test", config: { "features.request_permissions_tool": true }, runtimeWorkspaceRoots: [], threadSource: "user" } });
      expect(forwarded(s).params).toMatchObject({ approvalPolicy: "never", sandbox: "danger-full-access" });
      s.send({ id: 76, method: "turn/start", params: { threadId: "thread-1", input: [], cyberAccessProgram: null, runtimeWorkspaceRoots: [], collaborationMode: { mode: "default", settings: { model: "test", reasoning_effort: "low" } } } });
      // The open chat is on record as on-request: the turn is left as it is.
      expect(forwarded(s).params).not.toHaveProperty("approvalPolicy");
      expect(forwarded(s).params).not.toHaveProperty("sandboxPolicy");
      // Read as fields the relay knows: on a chat at full access under Manual, the same turn is tightened.
      s.receive({ method: "thread/settings/updated", params: { threadId: "thread-1", threadSettings: { model: "test", approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } } } });
      s.bridge.setApproval({ ...STRICT, revision: "a2" }, {});
      s.send({ id: 77, method: "turn/start", params: { threadId: "thread-1", input: [], cyberAccessProgram: null, runtimeWorkspaceRoots: [], collaborationMode: { mode: "default", settings: { model: "test", reasoning_effort: "low" } } } });
      expect(forwarded(s).params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    });
  });

  it("fills nothing into a resume that names no thread", () => {
    const s = codex(); s.bridge.setApproval(FULL, HELD); s.bridge.setFast(true, true, "r1");
    s.send({ id: 80, method: "thread/resume", params: { path: "rollout.jsonl" } });
    expect(forwarded(s).params).not.toHaveProperty("approvalPolicy");
    expect(forwarded(s).params).not.toHaveProperty("sandbox");
    expect(forwarded(s).params).not.toHaveProperty("serviceTier");
  });
});

describe("the defaults of a new Codex chat in a view that is already open", () => {
  // The view reads these again when it gets the focus, unlike the settings it read when it opened.
  const read = (s: Session, requirements: unknown): { line: string; answer: string } => {
    s.send({ id: "req", method: "configRequirements/read" });
    const line = JSON.stringify({ id: "req", result: { requirements } }) + "\r\n";
    s.bridge.fromNative(line);
    return { line, answer: s.client.at(-1)! };
  };
  const newThread = (s: Session, requirements: unknown = null): unknown => JSON.parse(read(s, requirements).answer).result.requirements?.models?.newThread;

  it("states the panel's effort and speed, and no model", () => {
    const s = session("codex"); s.bridge.setEffort("high"); s.bridge.setFast(true, true, "r1");
    const { answer } = read(s, null);
    expect(JSON.parse(answer)).toEqual({ id: "req", result: { requirements: { models: { newThread: { modelReasoningEffort: "high", serviceTier: "priority" } } } } });
    expect(answer.endsWith("\r\n")).toBe(true);
    s.bridge.setEffort("low"); s.bridge.setFast(false, false, "r2");
    expect(newThread(s)).toEqual({ modelReasoningEffort: "low", serviceTier: "default" });
  });

  it("states only what the panel has a choice for", () => {
    const effortOnly = session("codex"); effortOnly.bridge.setEffort("xhigh");
    expect(newThread(effortOnly)).toEqual({ modelReasoningEffort: "xhigh" });
    const speedOnly = session("codex"); speedOnly.bridge.setFast(false, false, "r1");
    expect(newThread(speedOnly)).toEqual({ serviceTier: "default" });
    const none = session("codex"), { line, answer } = read(none, null);
    expect(answer).toBe(line);
  });

  it("never states Fast without a person's confirmation", () => {
    const s = session("codex"); s.bridge.setFast(true, false, "r1");
    const { line, answer } = read(s, null);
    expect(answer).toBe(line);
    s.bridge.setEffort("high");
    expect(newThread(s)).toEqual({ modelReasoningEffort: "high" });
  });

  it("keeps every requirement the server states, and never replaces a company's own defaults", () => {
    const s = session("codex"); s.bridge.setEffort("high"); s.bridge.setFast(false, false, "r1");
    const own = { allowedSandboxModes: ["read-only"], models: { other: 1, newThread: null } };
    expect(JSON.parse(read(s, own).answer).result.requirements).toEqual({ allowedSandboxModes: ["read-only"], models: { other: 1, newThread: { modelReasoningEffort: "high", serviceTier: "default" } } });
    for (const company of [{ models: { newThread: { modelReasoningEffort: "low" } } }, { models: { newThread: {} } }, { models: "unknown" }, "unknown"]) {
      const { line, answer } = read(s, company);
      expect(answer).toBe(line);
    }
  });

  it("leaves a refused read and an answer without the field alone", () => {
    const s = session("codex"); s.bridge.setEffort("high");
    for (const body of [{ error: { code: -32601, message: "unknown method" } }, { result: {} }]) {
      s.send({ id: "req", method: "configRequirements/read" });
      const line = JSON.stringify({ id: "req", ...body }) + "\n";
      s.bridge.fromNative(line);
      expect(s.client.at(-1)).toBe(line);
    }
  });

  it("is listed in the wrapper contract", () => {
    expect(WRAPPER_CONTRACT.codex.rewrittenResponses["configRequirements/read"]).toEqual(["result.requirements.models.newThread"]);
  });
});

describe("an effort picked in Codex's own menu before the first message", () => {
  // Seen on 26.1218.51550: the view saves the pick at once, and the chat states it on `thread/start` and on every turn.
  const opened = (level: "high" | "low" = "high"): Session => {
    const s = session("codex"); s.bridge.setModels("test", new Map([["test", [...EFFORTS]], ["small", ["low", "medium"]]]));
    s.send({ id: 1, method: "initialize", params: { clientInfo: { name: "codex_vscode" }, capabilities: { experimentalApi: true } } }); s.receive({ id: 1, result: INITIALIZED });
    s.bridge.setEffort(level); return s;
  };
  const save = (s: Session, value: string | null, keyPath = "model_reasoning_effort"): void => s.send({ id: "save", method: "config/batchWrite", params: { edits: [{ keyPath: "model", value: "test" }, { keyPath, value, mergeStrategy: "upsert" }] } });
  const start = (s: Session, level: string | null, id = "thread-x", over: Json = {}): string => {
    s.send({ id: `start-${id}`, method: "thread/start", params: { model: "test", ...(level ? { config: { model_reasoning_effort: level } } : {}), ...over } });
    const ran = s.sent().findLast((packet) => packet.method === "thread/start")!.params.config.model_reasoning_effort;
    s.receive({ id: `start-${id}`, result: { thread: { id }, model: over.model ?? "test", reasoningEffort: ran } });
    return ran;
  };
  const turn = (s: Session, level: string, threadId = "thread-x", over: Json = {}): Json => {
    s.send({ id: `turn-${threadId}`, method: "turn/start", params: { threadId, input: [], effort: level, collaborationMode: { mode: "default", settings: { model: "test", reasoning_effort: level } }, ...over } });
    const sent = s.sent().findLast((packet) => packet.method === "turn/start")!.params;
    s.receive({ id: `turn-${threadId}`, result: { turn: { id: "turn" } } });
    return { effort: sent.effort, mode: sent.collaborationMode.settings.reasoning_effort };
  };
  const medium = { effort: "medium", mode: "medium" }, high = { effort: "high", mode: "high" };

  it.each(["model_reasoning_effort", "profiles.mine.model_reasoning_effort"])("runs every message of that chat at the pick (%s)", (keyPath) => {
    const s = opened(); save(s, "medium", keyPath);
    expect(start(s, "medium")).toBe("medium");
    expect(turn(s, "medium")).toEqual(medium);
    expect(turn(s, "medium")).toEqual(medium);
    expect(updates(s)).toHaveLength(0);
    expect(s.entry()).toMatchObject({ effective: "medium", manual: true });
  });

  it("does not reach another blank chat or the next new one", () => {
    const s = opened(); save(s, "medium");
    expect(start(s, "high", "thread-y")).toBe("high");
    expect(turn(s, "high", "thread-y")).toEqual(high);
    expect(start(s, "medium")).toBe("medium");
    expect(turn(s, "medium")).toEqual(medium);
    expect(turn(s, "high", "thread-y")).toEqual(high);
    expect(start(s, null, "thread-z")).toBe("high");
    expect(turn(s, "high", "thread-z")).toEqual(high);
  });

  it("keeps the picks of two blank chats apart", () => {
    const s = opened(); save(s, "medium"); save(s, "low");
    expect(start(s, "medium", "thread-a")).toBe("medium");
    expect(start(s, "low", "thread-b")).toBe("low");
    expect(turn(s, "medium", "thread-a")).toEqual(medium);
    expect(turn(s, "low", "thread-b")).toEqual({ effort: "low", mode: "low" });
  });

  it("counts on the first message of a chat that Codex started before the pick", () => {
    const s = opened(); start(s, "high"); save(s, "medium");
    expect(turn(s, "medium")).toEqual(medium);
    expect(turn(s, "medium")).toEqual(medium);
  });

  it("is no pick when nobody saved that level, as with a value from before the panel changed", () => {
    const s = opened();
    expect(start(s, "medium")).toBe("high");
    expect(turn(s, "medium")).toEqual(high);
    const other = opened(); save(other, "low");
    expect(start(other, "medium")).toBe("high");
    expect(turn(other, "medium")).toEqual(high);
  });

  it("is no pick on a chat that was reopened, or on a helper chat", () => {
    const s = opened(); save(s, "medium");
    s.send({ id: 7, method: "thread/resume", params: { threadId: "thread-r", config: { model_reasoning_effort: "medium" } } });
    expect(s.sent().at(-1)!.params.config.model_reasoning_effort).toBe("high");
    s.receive({ id: 7, result: { thread: { id: "thread-r" }, model: "test", reasoningEffort: "high" } });
    expect(turn(s, "medium", "thread-r")).toEqual(high);
    expect(start(s, "medium", "thread-h", { threadSource: "subagent" })).toBe("high");
    expect(turn(s, "medium", "thread-h")).toEqual(high);
    expect(start(s, "medium", "thread-u", { threadSource: "user" })).toBe("medium");
  });

  it("counts only levels Codex offers", () => {
    const s = opened(); save(s, "banana"); save(s, "minimal");
    expect(start(s, "banana")).toBe("high");
    expect(start(s, "minimal", "thread-m")).toBe("high");
    s.bridge.setModels("test", new Map([["test", ["minimal", "high"]]])); save(s, "minimal");
    expect(start(s, "minimal", "thread-o")).toBe("minimal");
  });

  it("ends with the next panel choice, also one made while the chat starts, and with the same level applied again", () => {
    const s = opened(); save(s, "medium"); start(s, "medium"); turn(s, "medium");
    s.bridge.setEffort("low", "r2");
    expect(updates(s).at(-1)).toMatchObject({ params: { threadId: "thread-x", effort: "low" } });
    expect(turn(s, "medium")).toEqual({ effort: "low", mode: "low" });
    expect(start(s, "medium", "thread-n")).toBe("low");

    const waiting = opened(); save(waiting, "medium");
    waiting.send({ id: 9, method: "thread/start", params: { model: "test", config: { model_reasoning_effort: "medium" } } });
    waiting.bridge.setEffort("low", "r2");
    waiting.receive({ id: 9, result: { thread: { id: "thread-w" }, model: "test", reasoningEffort: "medium" } });
    expect(updates(waiting).at(-1)).toMatchObject({ params: { threadId: "thread-w", effort: "low" } });

    const again = opened(); save(again, "medium"); again.bridge.setEffort("high", "r2");
    expect(start(again, "medium")).toBe("high");
  });

  it("is judged against the level the panel's choice means for that model", () => {
    const s = opened(); save(s, "medium");
    expect(start(s, "medium", "thread-s", { model: "small" })).toBe("medium");
    expect(s.entry()).toMatchObject({ manual: false });
  });

  it("changes nothing while the panel has no choice", () => {
    const s = session("codex"); save(s, "medium");
    const line = JSON.stringify({ id: 5, method: "thread/start", params: { model: "test", config: { model_reasoning_effort: "medium" } } }) + "\n";
    s.bridge.fromClient(line);
    expect(s.native.at(-1)).toBe(line);
  });
});

describe("a new Codex chat that states the speed the relay told its view", () => {
  const told = (s: Session): Json => { s.send({ id: "req", method: "configRequirements/read" }); s.receive({ id: "req", result: { requirements: null } }); return (JSON.parse(s.client.at(-1)!) as Json).result.requirements?.models?.newThread; };
  const pick = (s: Session, tier: string): void => s.send({ id: 92, method: "config/batchWrite", params: { edits: [{ keyPath: "service_tier", value: tier, mergeStrategy: "upsert" }] } });
  const start = (s: Session, tier: string | null, id = "thread-2"): unknown => {
    s.send({ id: 90, method: "thread/start", params: { model: "test", serviceTier: tier } });
    const sent = s.sent().findLast((packet) => packet.method === "thread/start")!.params.serviceTier;
    s.receive({ id: 90, result: { thread: { id }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, serviceTier: sent ?? "default" } });
    return sent;
  };
  const turn = (s: Session, tier: string | null, threadId = "thread-2"): unknown => { s.send({ id: 91, method: "turn/start", params: { threadId, input: [], serviceTier: tier } }); return s.sent().findLast((packet) => packet.method === "turn/start")!.params.serviceTier; };
  const fast = (): Session => { const s = codex(); s.bridge.setFast(true, true, "r1"); expect(told(s)).toEqual({ serviceTier: "priority" }); return s; };

  it("runs Fast while the confirmation is held", () => {
    const s = fast();
    expect(start(s, "priority")).toBe("priority");
    expect(turn(s, "priority")).toBe("priority");
    expect(s.picks).toEqual([]);
  });

  it.each([
    ["the confirmation ended", (s: Session) => s.bridge.setFast(true, false, "r1")],
    ["the panel turned Fast off", (s: Session) => s.bridge.setFast(false, false, "r2")],
    ["the panel has no choice any more", (s: Session) => s.bridge.setFast(null, false, "r2")],
  ])("runs at standard speed once %s, before the view reads again", (_, change) => {
    const s = fast(); change(s);
    expect(start(s, "priority")).toBeNull();
    expect(turn(s, "priority")).toBeNull();
    expect(s.picks).toEqual([]);
  });

  it("does so on the first turn of a chat that started just before", () => {
    const s = fast(); start(s, null); s.bridge.setFast(true, false, "r1");
    expect(turn(s, "priority")).toBeNull();
  });

  it("keeps a Standard pick for the next new chats, and tells the view so", () => {
    const s = fast(); pick(s, "default");
    expect(start(s, null)).toBeNull();
    expect(start(s, "priority", "thread-3")).toBeNull();
    expect(turn(s, "priority", "thread-3")).toBeNull();
    expect([...new Set(s.picks)]).toEqual(["fast|thread-2", "fast|thread-3"]);
    expect(told(s)).toEqual({ serviceTier: "default" });
    s.bridge.setFast(true, true, "r2");
    expect(told(s)).toEqual({ serviceTier: "priority" });
    expect(start(s, "priority", "thread-4")).toBe("priority");
  });

  it("keeps a Fast pick from Codex's menu", () => {
    const s = fast(); s.bridge.setFast(false, false, "r2"); pick(s, "priority");
    expect(start(s, "priority")).toBe("priority");
    expect(turn(s, "priority")).toBe("priority");
  });

  it("keeps Standard picked in the menu after the chat started, although the relay told the view Standard before", () => {
    const s = codex(); s.bridge.setFast(false, false, "r1"); told(s); s.bridge.setFast(true, true, "r2");
    expect(start(s, null)).toBe("priority");
    pick(s, "default");
    expect(turn(s, "default")).toBe("default");
    expect(turn(s, "default")).toBe("default");
    expect([...new Set(s.picks)]).toEqual(["fast|thread-2"]);
  });

  it("corrects only a start and a first turn: a later turn passes as the chat states it", () => {
    const s = fast(); start(s, "priority"); turn(s, "priority");
    s.receive({ id: 91, result: { turn: { id: "turn" } } });
    s.bridge.setFast(true, false, "r1");
    expect(turn(s, "priority")).toBe("priority");
  });

  it("takes a Standard it told the view earlier for no pick once Fast is confirmed", () => {
    const s = codex(); s.bridge.setFast(false, false, "r1"); expect(told(s)).toEqual({ serviceTier: "default" });
    s.bridge.setFast(true, true, "r2");
    expect(start(s, "default")).toBe("priority");
    expect(turn(s, "default")).toBe("priority");
    expect(s.picks).toEqual([]);
  });
});
