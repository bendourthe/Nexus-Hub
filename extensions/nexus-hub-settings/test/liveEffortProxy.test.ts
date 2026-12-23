import { afterEach, describe, expect, it, vi } from "vitest";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { EFFORTS, EffortProtocol, claudeLaunchArgs, mappedEffort, readEffortPreference, requestEffortApply, type LiveState } from "../src/liveEffortProxy";

it("adds configured Claude startup speed while preserving unrelated settings and unset native speed", () => {
  for (const fastMode of [true, false]) {
    const args = claudeLaunchArgs(["--settings", JSON.stringify({keep: "value", fastMode: !fastMode})], undefined, fastMode);
    expect(JSON.parse(args[1]!)).toMatchObject({keep: "value", fastMode});
  }
  expect(JSON.parse(claudeLaunchArgs(["--settings", '{"fastMode":true}'])[1]!).fastMode).toBe(true);
  expect(JSON.parse(claudeLaunchArgs(["--settings", '{"env":{"CLAUDE_CODE_EFFORT_LEVEL":"high"}}'], undefined, true, false)[1]!).env.CLAUDE_CODE_EFFORT_LEVEL).toBe("high");
});

// The documented Codex initialize response carries the server version in its user agent.
const INITIALIZED = { userAgent: "codex_vscode/0.173.0 (Windows 11; x86_64)", platformFamily: "windows", platformOs: "windows" };
function session(provider: "claude" | "codex") {
  const native: string[] = [], client: string[] = [], states: LiveState[] = [];
  const bridge = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state));
  bridge.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => bridge.fromClient(JSON.stringify(packet));
  const receive = (packet: unknown) => bridge.fromNative(JSON.stringify(packet));
  return { bridge, native, client, states, send, receive };
}

describe("live effort protocol boundary", () => {
  afterEach(() => vi.useRealTimers());
  it("keeps file-based settings and secrets out of the command line", () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-settings-args-"));
    try {
      const file = path.join(directory, "original.json"); const settings = { env: { ANTHROPIC_API_KEY: "private-sentinel", CLAUDE_CODE_EFFORT_LEVEL: "high" }, permissions: { defaultMode: "plan" } };
      fs.writeFileSync(file, JSON.stringify(settings)); let merged = "";
      const updated = claudeLaunchArgs(["--settings", file], (content) => { merged = content; return path.join(directory, "private-merged.json"); });
      expect(updated).toEqual(["--settings", path.join(directory, "private-merged.json")]);
      expect(updated.join(" ")).not.toContain("private-sentinel");
      expect(JSON.parse(merged)).toEqual({ ...settings, env: { ...settings.env, CLAUDE_CODE_EFFORT_LEVEL: "" } });
      expect(JSON.parse(fs.readFileSync(file, "utf8"))).toEqual(settings);
    } finally { fs.rmSync(directory, { recursive: true }); }
  });
  it.each(["refusal", "timeout"])("applies the latest Claude choice after a stale %s", (failure) => {
    vi.useFakeTimers(); const s = session("claude"); s.bridge.setEffort("high");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    const old = JSON.parse(s.native.at(-1)!); s.bridge.setEffort("low");
    if (failure === "timeout") { vi.advanceTimersByTime(5000); }
    else { s.receive({ type: "control_response", response: { request_id: old.request_id, subtype: "error" } }); }
    expect(JSON.parse(s.native.at(-1)!).request.settings.effortLevel).toBe("low");
  });
  it("releases initialization when effort management is cleared", () => {
    const s = session("claude"); s.bridge.setEffort("high");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    s.bridge.setEffort(null); expect(s.client).toHaveLength(1);
  });
  it("preserves utility threads, ignores unknown notifications, and cancels closed-session timeouts", () => {
    vi.useFakeTimers(); const s = session("codex"); s.bridge.setEffort("ultra");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    const utility = { id: 2, method: "thread/start", params: { ephemeral: true, config: { model_reasoning_effort: "low" } } };
    s.send(utility); expect(s.native.at(-1)).toBe(JSON.stringify(utility));
    s.receive({ method: "thread/settings/updated", params: { threadId: "utility", threadSettings: { effort: "low" } } });
    s.receive({ id: 2, result: { thread: { id: "utility" }, model: "test" } });
    const turn = { id: 3, method: "turn/start", params: { threadId: "utility", effort: "low" } }; s.send(turn); expect(s.native.at(-1)).toBe(JSON.stringify(turn));
    s.send({ id: 4, method: "thread/resume", params: { threadId: "foreground" } }); s.receive({ id: 4, result: { thread: { id: "foreground" }, model: "test" } });
    const update = JSON.parse(s.native.at(-1)!);
    s.receive({ method: "thread/closed", params: { threadId: "foreground" } });
    const count = s.states.length; vi.advanceTimersByTime(6000); expect(s.states).toHaveLength(count);
    s.receive({ id: update.id, result: {} }); expect(s.client.at(-1)).not.toContain(update.id);
    expect(s.states.at(-1)).toMatchObject({ sessions: 0 });
  });
  it("reconciles newly advertised capabilities without inventing unsupported effort", () => {
    const s = session("codex"); s.bridge.setModels("late", new Map([["plain", []]])); s.bridge.setEffort("ultra");
    const unchanged = { id: 7, method: "turn/start", params: { model: "plain", effort: null } }; s.send(unchanged); expect(s.native.at(-1)).toBe(JSON.stringify(unchanged));
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/resume", params: { threadId: "late" } }); s.receive({ id: 2, result: { thread: { id: "late" }, model: "late", reasoningEffort: "xhigh" } });
    s.send({ id: 3, method: "model/list", params: {} }); s.receive({ id: 3, result: { data: [{ model: "late", supportedReasoningEfforts: EFFORTS.map((reasoningEffort) => ({ reasoningEffort })) }] } });
    expect(JSON.parse(s.native.at(-1)!)).toMatchObject({ method: "thread/settings/update", params: { effort: "ultra" } });
  });
  it("reconciles model capabilities that arrive during an older mapping update", () => {
    const s = session("codex"); s.bridge.setModels("late", new Map()); s.bridge.setEffort("ultra");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/resume", params: { threadId: "late" } }); s.receive({ id: 2, result: { thread: { id: "late" }, model: "late", reasoningEffort: "low" } });
    const old = JSON.parse(s.native.at(-1)!); expect(old.params.effort).toBe("xhigh");
    s.send({ id: 3, method: "model/list", params: {} }); s.receive({ id: 3, result: { data: [{ model: "late", supportedReasoningEfforts: EFFORTS.map((reasoningEffort) => ({ reasoningEffort })) }] } });
    s.receive({ method: "thread/settings/updated", params: { threadId: "late", threadSettings: { effort: "xhigh" } } }); s.receive({ id: old.id, result: {} });
    expect(JSON.parse(s.native.at(-1)!)).toMatchObject({ method: "thread/settings/update", params: { effort: "ultra" } });
  });
  it("keeps acknowledgment when a new preference maps to the already applied native level", () => {
    const s = session("codex"); s.bridge.setModels("legacy", new Map([["legacy", ["low", "medium", "high", "xhigh"]]])); s.bridge.setEffort("xhigh");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/resume", params: { threadId: "existing" } }); s.receive({ id: 2, result: { thread: { id: "existing" }, model: "legacy", reasoningEffort: "xhigh" } });
    const count = s.native.length; s.bridge.setEffort("max"); expect(s.native).toHaveLength(count);
    expect(s.states.at(-1)).toMatchObject({ requested: "max", mapped: "xhigh", applied: true, sessions: 1 });
  });
  it("neutralizes the Claude effort environment pin without changing permission or hook settings", () => {
    const settings = { permissions: { defaultMode: "plan", deny: ["Bash(rm *)"] }, hooks: { Stop: [] }, env: { KEEP: "yes", CLAUDE_CODE_EFFORT_LEVEL: "high" } };
    const args = ["--print", "--settings", JSON.stringify(settings), "--input-format", "stream-json"];
    const updated = claudeLaunchArgs(args);
    expect(JSON.parse(updated[2]!)).toEqual({ ...settings, env: { KEEP: "yes", CLAUDE_CODE_EFFORT_LEVEL: "" } });
    expect(updated.filter((_, index) => index !== 2)).toEqual(args.filter((_, index) => index !== 2));
    expect(claudeLaunchArgs(["--settings", "malformed"]) ).toEqual(["--settings", "malformed"]);
  });
  it.each(EFFORTS)("maps %s using native capabilities", (value) => {
    expect(mappedEffort("codex", value, EFFORTS)).toBe(value);
    expect(mappedEffort("claude", value)).toBe(value === "ultra" ? "xhigh" : value);
    expect(["low", "medium", "high", "xhigh"]).toContain(mappedEffort("codex", value));
  });
  it("passes malformed input and unrelated requests through byte for byte", () => {
    const s = session("codex"); s.bridge.setEffort("ultra");
    for (const line of ["not json", "null", "[]", '{ "id": 3, "method":"thread/settings/update","params":{"threadId":"t","approvalPolicy":"on-request","sandboxPolicy":{"type":"readOnly"}}}']) {
      s.bridge.fromClient(line); expect(s.native.at(-1)).toBe(line);
    }
  });
  it("leaves traffic untouched when there is no valid shared preference", () => {
    const s = session("codex"); const line = '{"id":2,"method":"turn/start","params":{"threadId":"t","effort":"low"}}';
    s.bridge.fromClient(line); expect(s.native).toEqual([line]);
  });
  it("keeps session effort and input intact while new sessions use the Nexus default", () => {
    const s = session("codex"); s.bridge.setEffort("ultra");
    const params = { threadId: "existing", model: "test", effort: "low", approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" }, input: [{ type: "text", text: "keep this exactly" }], collaborationMode: { mode: "plan", settings: { model: "test", reasoning_effort: "low", developer_instructions: "keep" } } };
    // The thread's first turn carries the vendor's own default effort, not a choice: the shared effort replaces it and nothing else changes.
    s.send({ id: 2, method: "turn/start", params });
    expect(JSON.parse(s.native.at(-1)!)).toEqual({ id: 2, method: "turn/start", params: { ...params, effort: "ultra", collaborationMode: { mode: "plan", settings: { model: "test", reasoning_effort: "ultra", developer_instructions: "keep" } } } });
    s.send({ id: 3, method: "thread/start", params: { model: "test", config: { model_reasoning_effort: "low", approval_policy: "on-request", sandbox_mode: "read-only" } } });
    expect(JSON.parse(s.native.at(-1)!).params.config).toEqual({ model_reasoning_effort: "ultra", approval_policy: "on-request", sandbox_mode: "read-only" });
    const mode = { mode: "plan", settings: { model: "test", reasoning_effort: "low", developer_instructions: "keep" } };
    s.send({ id: 4, method: "thread/settings/update", params: { threadId: "existing", collaborationMode: mode, approvalPolicy: "on-request" } });
    expect(JSON.parse(s.native.at(-1)!).params).toEqual({ threadId: "existing", collaborationMode: mode, approvalPolicy: "on-request" });
  });
  it("updates a loaded Codex thread and forwards its real settings notification", () => {
    const s = session("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/resume", params: { threadId: "existing" } }); s.receive({ id: 2, result: { thread: { id: "existing" }, model: "test" } });
    const update = JSON.parse(s.native.at(-1)!);
    expect(update).toMatchObject({ method: "thread/settings/update", params: { threadId: "existing", effort: "high" } });
    s.receive({ id: update.id, result: {} });
    expect(s.client.some((line) => line.includes(update.id))).toBe(false);
    expect(s.states.at(-1)?.applied).toBe(false);
    const notification = { method: "thread/settings/updated", params: { threadId: "existing", threadSettings: { model: "test", effort: "high", approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" } } } };
    s.receive(notification); expect(s.client.at(-1)).toBe(JSON.stringify(notification)); expect(s.states.at(-1)).toMatchObject({ requested: "high", applied: true, sessions: 1 });
    s.bridge.setEffort("medium"); expect(JSON.parse(s.native.at(-1)!).params.effort).toBe("medium");
  });
  it("applies Claude flags before releasing initialization, then verifies native readback", () => {
    const s = session("claude"); s.bridge.setEffort("ultra");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    const initialized = { type: "control_response", response: { request_id: "init", subtype: "success", response: {} } };
    s.receive(initialized); expect(s.client).toEqual([]);
    const apply = JSON.parse(s.native.at(-1)!);
    expect(apply.request).toEqual({ subtype: "apply_flag_settings", settings: { effortLevel: "xhigh", ultracode: true } });
    s.receive({ type: "control_response", response: { request_id: apply.request_id, subtype: "success", response: {} } });
    const read = JSON.parse(s.native.at(-1)!); expect(read.request.subtype).toBe("get_settings");
    s.receive({ type: "control_response", response: { request_id: read.request_id, subtype: "success", response: { applied: { effort: "xhigh", ultracode: true } } } });
    // A chat with no message yet has no session id (the vendor sends `init` with the first message): the label redraw still goes out, without one.
    expect(s.client[0]).toBe(JSON.stringify(initialized)); expect(s.client).toHaveLength(2);
    expect(JSON.parse(s.client[1]!)).toMatchObject({ type: "system", subtype: "session_metadata", metadata: { effort_level: "xhigh" } }); expect(JSON.parse(s.client[1]!).session_id).toBeUndefined(); expect(s.states.at(-1)).toMatchObject({ applied: true, requested: "ultra" });
    const beforeRefresh = s.native.length;
    s.send({type: "control_request", request_id: "refresh", request: {subtype: "initialize"}});
    const refreshed = {type: "control_response", response: {request_id: "refresh", subtype: "success", response: {fast_mode_state: "on"}}};
    s.receive(refreshed);
    expect(s.native).toHaveLength(beforeRefresh + 1);
    expect(s.client.at(-1)).toBe(JSON.stringify(refreshed));
    s.bridge.setEffort("low"); expect(JSON.parse(s.native.at(-1)!).request.settings).toEqual({ effortLevel: "low", ultracode: false });
  });
  it("reports a native refusal and releases initialization without pretending the change applied", () => {
    const s = session("claude"); s.bridge.setEffort("high");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    const apply = JSON.parse(s.native.at(-1)!);
    s.receive({ type: "control_response", response: { request_id: apply.request_id, subtype: "error", error: "unsupported" } });
    expect(s.states.at(-1)).toMatchObject({ applied: false, error: expect.stringContaining("refused") }); expect(s.client).toHaveLength(1);
  });
  it("preserves manual Claude effort without changing other live flags", () => {
    const s = session("claude"); s.bridge.setEffort("max");
    s.send({ type: "control_request", request_id: "user", request: { subtype: "apply_flag_settings", settings: { effortLevel: "low", outputStyle: "concise" } } });
    expect(JSON.parse(s.native.at(-1)!).request.settings).toEqual({ effortLevel: "low", outputStyle: "concise" });
  });
});

it("preserves a session override until the default changes or Apply all creates a new revision", () => {
  const s = session("codex"); s.bridge.setEffort("low", "first");
  s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
  s.send({ id: 2, method: "thread/start", params: { model: "test" } });
  s.receive({ id: 2, result: { thread: { id: "one" }, model: "test", reasoningEffort: "low" } });
  s.send({ id: 3, method: "thread/settings/update", params: { threadId: "one", effort: "medium" } });
  const count = s.native.length;
  s.bridge.setEffort("low", "first"); expect(s.native).toHaveLength(count);
  s.send({ id: 4, method: "turn/start", params: { threadId: "one", effort: "medium" } });
  expect(JSON.parse(s.native.at(-1)!).params.effort).toBe("medium");
  s.send({ id: 5, method: "thread/start", params: { model: "test", config: { model_reasoning_effort: "medium" } } });
  expect(JSON.parse(s.native.at(-1)!).params.config.model_reasoning_effort).toBe("low");
  s.bridge.setEffort("low", "reapply");
  expect(JSON.parse(s.native.at(-1)!)).toMatchObject({ method: "thread/settings/update", params: { threadId: "one", effort: "low" } });
});
it("publishes a distinct reapply event without changing the saved default", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-apply-")), file = path.join(dir, "preferences.json");
  try {
    fs.writeFileSync(file, JSON.stringify({ default_effort: "low" }));
    const before = readEffortPreference(file)!; requestEffortApply(file);
    const after = readEffortPreference(file)!;
    expect(after.value).toBe("low"); expect(after.revision).not.toBe(before.revision);
    expect(readEffortPreference(file)).toEqual(after);
    fs.writeFileSync(file, JSON.stringify({ default_effort: "high" }));
    expect(readEffortPreference(file)).toEqual({ value: "high", revision: "high:" });
  } finally { fs.rmSync(dir, { recursive: true }); }
});

it("reapplies the same default after an older in-flight acknowledgment", () => {
  const s = session("codex"); s.bridge.setEffort("low", "initial");
  s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
  s.send({ id: 2, method: "thread/resume", params: { threadId: "one" } });
  s.receive({ id: 2, result: { thread: { id: "one" }, model: "test" } });
  const old = JSON.parse(s.native.at(-1)!);
  s.bridge.setEffort("low", "apply-all"); s.receive({ id: old.id, result: {} });
  const next = JSON.parse(s.native.at(-1)!);
  expect(next.method).toBe("thread/settings/update"); expect(next.id).not.toBe(old.id);
  expect(next.params).toEqual({ threadId: "one", effort: "low" });
});

describe("effective value per session", () => {
  afterEach(() => vi.useRealTimers());
  let clock = 1000;
  function live(provider: "claude" | "codex") {
    clock = 1000;
    const native: string[] = [], client: string[] = [], states: LiveState[] = [];
    const bridge = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state), () => clock);
    bridge.setModels("test", new Map([["test", [...EFFORTS]]]));
    const send = (packet: unknown) => bridge.fromClient(JSON.stringify(packet));
    const receive = (packet: unknown) => bridge.fromNative(JSON.stringify(packet));
    return { bridge, native, client, states, send, receive, last: () => JSON.parse(native.at(-1)!), entries: () => states.at(-1)!.entries! };
  }
  /** A Claude Code session whose Nexus apply and read-back were acknowledged at `effort`. */
  function acknowledgedClaude(wanted: "high" | "low" = "high") {
    const s = live("claude"); s.bridge.setEffort(wanted);
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "system", subtype: "init", session_id: "sess-0123" });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    const apply = s.last(); s.receive({ type: "control_response", response: { request_id: apply.request_id, subtype: "success", response: {} } });
    const read = s.last(); s.receive({ type: "control_response", response: { request_id: read.request_id, subtype: "success", response: { applied: { effort: wanted, ultracode: false } } } });
    return s;
  }

  it("records requested, acknowledged and effective for a Claude Code session keyed by its session id", () => {
    const s = acknowledgedClaude();
    expect(s.entries()).toEqual({ "sess-0123": { requested: "high", acknowledged: true, effective: "high", manual: false, stale: false, at: 1000 } });
  });
  it("marks a pick made inside the session as manual and keeps the mark until the Nexus preference changes", () => {
    const s = acknowledgedClaude(); clock = 2000;
    s.send({ type: "control_request", request_id: "host-1", request: { subtype: "apply_flag_settings", settings: { effortLevel: "low" } } });
    expect(s.entries()["sess-0123"]).toMatchObject({ effective: "low", manual: true, acknowledged: true, at: 2000 });
    // The host's request still reaches the native process unchanged.
    expect(JSON.parse(s.native.at(-1)!).request_id).toBe("host-1");
    const count = s.native.length; s.bridge.setEffort("high", "high:again");
    expect(JSON.parse(s.native.at(-1)!).request.settings.effortLevel).toBe("high");
    expect(s.native.length).toBeGreaterThan(count);
    expect(s.entries()["sess-0123"]!.manual).toBe(false);
  });
  it("does not re-apply the Nexus value over a manual pick when the host initializes again", () => {
    const s = acknowledgedClaude();
    s.send({ type: "control_request", request_id: "host-1", request: { subtype: "apply_flag_settings", settings: { effortLevel: "low" } } });
    const count = s.native.length;
    s.send({ type: "control_request", request_id: "refresh", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "refresh", subtype: "success", response: {} } });
    expect(s.native.slice(count).filter((line) => line.includes("apply_flag_settings"))).toHaveLength(0);
  });
  it("reads the session after a turn result and records the value in effect without raising an error", () => {
    const s = acknowledgedClaude(); clock = 5000;
    s.receive({ type: "result", subtype: "success" });
    const read = s.last(); expect(read.request.subtype).toBe("get_settings");
    s.receive({ type: "control_response", response: { request_id: read.request_id, subtype: "success", response: { applied: { effort: "max" } } } });
    expect(s.entries()["sess-0123"]).toMatchObject({ effective: "max", manual: true, stale: false });
    expect(s.states.at(-1)!.error).toBeUndefined();
    // The read-only check is consumed: the client never sees it.
    expect(s.client.join("")).not.toContain(read.request_id);
  });
  it("marks a timed-out read as stale and keeps the last value", () => {
    vi.useFakeTimers(); const s = acknowledgedClaude();
    s.receive({ type: "result", subtype: "success" });
    vi.advanceTimersByTime(5000);
    expect(s.entries()["sess-0123"]).toMatchObject({ effective: "high", stale: true });
    expect(s.states.at(-1)!.error).toBeUndefined();
  });
  it("serializes a read behind a running apply through the busy flag", () => {
    const s = live("claude"); s.bridge.setEffort("high");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    const count = s.native.length;
    s.receive({ type: "result", subtype: "success" });
    expect(s.native).toHaveLength(count);
  });
  it("reads an idle session at most once a minute", () => {
    const s = acknowledgedClaude(); clock = 3500; const count = s.native.length;
    s.bridge.poll(); expect(s.native).toHaveLength(count);
    clock = 70000; s.bridge.poll(); expect(s.native).toHaveLength(count + 1);
    const read = s.last(); s.receive({ type: "control_response", response: { request_id: read.request_id, subtype: "success", response: { applied: { effort: "high" } } } });
    clock = 80000; s.bridge.poll(); expect(s.native).toHaveLength(count + 1);
    clock = 131000; s.bridge.poll(); expect(s.native).toHaveLength(count + 2);
  });
  it("sends nothing of its own when no shared effort is set", () => {
    const s = live("claude");
    s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
    s.receive({ type: "control_response", response: { request_id: "init", subtype: "success" } });
    s.receive({ type: "result", subtype: "success" }); clock = 999999; s.bridge.poll();
    expect(s.native).toHaveLength(1);
  });
  it("ignores an unknown message shape", () => {
    const s = acknowledgedClaude(); const before = JSON.stringify(s.entries());
    s.receive({ type: "something-new", payload: { effort: "low" } });
    s.send({ type: "control_request", request_id: "x", request: { subtype: "apply_flag_settings", settings: { outputStyle: "concise" } } });
    expect(JSON.stringify(s.entries())).toBe(before);
  });

  it("never labels an acknowledgment as in effect: a Codex thread has no effective value until it reports one", () => {
    const s = live("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/start", params: {} }); s.receive({ id: 2, result: { thread: { id: "t" }, model: "test" } });
    s.receive({ id: s.last().id, result: {} });
    expect(s.entries().t).toMatchObject({ acknowledged: true, effective: null });
  });
  it("records the effort a Codex client sends on turn/start as the documented effective value and the notification as the undocumented one", () => {
    const s = live("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/start", params: {} }); s.receive({ id: 2, result: { thread: { id: "thread-a" }, model: "test" } });
    const update = s.last(); s.receive({ id: update.id, result: {} });
    expect(s.entries()["thread-a"]).toMatchObject({ requested: "high", acknowledged: true, effective: null, manual: false });
    clock = 2500;
    s.send({ id: 5, method: "turn/start", params: { threadId: "thread-a", effort: "low" } });
    // The first turn carries the vendor's default: the shared effort is used and it is not the user's choice.
    expect(s.entries()["thread-a"]).toMatchObject({ effective: "high", manual: false, at: 2500 });
    clock = 3000;
    s.send({ id: 3, method: "turn/start", params: { threadId: "thread-a", effort: "medium" } });
    expect(s.entries()["thread-a"]).toMatchObject({ effective: "medium", manual: true, at: 3000 });
    clock = 4000;
    s.receive({ method: "thread/settings/updated", params: { threadId: "thread-a", threadSettings: { model: "test", effort: "medium" } } });
    expect(s.entries()["thread-a"]).toMatchObject({ effective: "medium", at: 4000 });
  });
  it("records a turn that sets its effort only through the collaboration mode as in effect and as the user's choice", () => {
    const s = live("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/start", params: {} }); s.receive({ id: 2, result: { thread: { id: "thread-m" }, model: "test" } });
    s.receive({ id: s.last().id, result: {} });
    clock = 4000;
    s.send({ id: 4, method: "turn/start", params: { threadId: "thread-m", collaborationMode: { mode: "default", settings: { model: "test", reasoning_effort: "xhigh" } } } });
    expect(s.entries()["thread-m"]).toMatchObject({ effective: "high", manual: false });
    clock = 5000;
    s.send({ id: 3, method: "turn/start", params: { threadId: "thread-m", collaborationMode: { mode: "default", settings: { model: "test", reasoning_effort: "low" } } } });
    expect(s.entries()["thread-m"]).toMatchObject({ effective: "low", manual: true, at: 5000 });
  });
  it("marks a Codex thread stale when its apply times out and drops a closed thread", () => {
    vi.useFakeTimers(); const s = live("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    s.send({ id: 2, method: "thread/start", params: {} }); s.receive({ id: 2, result: { thread: { id: "t1" }, model: "test" } });
    vi.advanceTimersByTime(5000);
    expect(s.entries().t1).toMatchObject({ stale: true, acknowledged: false });
    s.receive({ method: "thread/closed", params: { threadId: "t1" } });
    expect(s.states.at(-1)!.entries).toBeUndefined();
  });
  it("caps the entries at 64, says so, and keeps the status record under the file size limit", () => {
    const s = live("codex"); s.bridge.setEffort("high");
    s.send({ id: 1, method: "initialize", params: {} }); s.receive({ id: 1, result: INITIALIZED });
    for (let n = 0; n < 70; n += 1) { clock = 1000 + n; const id = 100 + n; s.send({ id, method: "thread/resume", params: { threadId: `${n}-${"x".repeat(60)}` } }); s.receive({ id, result: { thread: { id: `${n}-${"x".repeat(60)}` }, model: "test" } }); }
    const state = s.states.at(-1)!;
    expect(Object.keys(state.entries!)).toHaveLength(64);
    expect(state.truncated).toBe(true);
    expect(Object.keys(state.entries!).every((key) => /^[A-Za-z0-9-]{1,40}$/.test(key))).toBe(true);
    expect(JSON.stringify({ ...state, pid: 1, childPid: 2, clientPid: 3, startedAt: 1, updatedAt: 2 }).length).toBeLessThan(16384);
  });
  it("keeps the older top-level fields for an older reader", () => {
    const s = acknowledgedClaude();
    expect(s.states.at(-1)).toMatchObject({ provider: "claude", requested: "high", applied: true, mapped: "high", sessions: 1 });
  });
});
