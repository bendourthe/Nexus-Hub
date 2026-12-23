import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, expect, it } from "vitest";
import { EFFORTS, EffortProtocol, settingsEffortPin, type LiveState } from "../src/liveEffortProxy";

// Defects a real Claude Code 2.1.353 and Codex 26.1215.41732 showed in the real-VS-Code rig (test/real-clients).
type Json = Record<string, any>;
function session(provider: "claude" | "codex") {
  const native: string[] = [], client: string[] = [], states: LiveState[] = [];
  const bridge = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state));
  bridge.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => bridge.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => bridge.fromNative(JSON.stringify(packet) + "\n");
  const sent = (): Json[] => native.map((line) => JSON.parse(line) as Json);
  const toClient = (): Json[] => client.map((line) => JSON.parse(line) as Json);
  return { bridge, native, client, states, send, receive, sent, toClient };
}
type Session = ReturnType<typeof session>;
function claude(fast = "off"): Session {
  const s = session("claude");
  s.send({ type: "control_request", request_id: "init", request: { subtype: "initialize" } });
  s.receive({ type: "control_response", response: { request_id: "init", subtype: "success", response: { current_permission_mode: "default", fast_mode_state: fast } } });
  s.receive({ type: "system", subtype: "init", session_id: "11111111-2222-3333-4444-555555555555" });
  return s;
}
const answer = (s: Session, body: Json = {}): void => { const request = s.sent().at(-1)!; s.receive({ type: "control_response", response: { request_id: request.request_id, subtype: "success", response: body } }); };

describe("the Claude Code effort label", () => {
  it("redraws once after an effort change was read back, with a line for the client only", () => {
    const s = claude(); s.bridge.setEffort("high");
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "apply_flag_settings", settings: { effortLevel: "high" } } });
    answer(s);
    expect(s.sent().at(-1)).toMatchObject({ request: { subtype: "get_settings" } });
    const before = s.native.length;
    answer(s, { applied: { effort: "high", ultracode: false } });
    expect(s.native).toHaveLength(before);
    const lines = s.toClient().filter((packet) => packet.subtype === "session_metadata");
    expect(lines).toHaveLength(1);
    expect(lines[0]).toMatchObject({ type: "system", subtype: "session_metadata", metadata: { effort_level: "high" }, session_id: "11111111-2222-3333-4444-555555555555" });
  });

  it("does not claim a level the read-back did not confirm", () => {
    const s = claude(); s.bridge.setEffort("high"); answer(s); answer(s, { applied: { effort: "low", ultracode: false } });
    expect(s.toClient().filter((packet) => packet.subtype === "session_metadata")).toHaveLength(0);
  });
});

describe("an effort pinned in the chat's environment", () => {
  it("is reported as the value in effect, never as acknowledged, and no request is sent that the vendor would ignore", () => {
    const s = claude(); s.bridge.setClaudePin("medium"); s.bridge.setEffort("low");
    expect(s.sent().filter((packet) => packet.request?.subtype === "apply_flag_settings")).toHaveLength(0);
    const state = s.states.at(-1)!;
    expect(state.applied).toBe(false);
    expect(state.error).toContain("keeps medium");
    expect(Object.values(state.entries!)[0]).toMatchObject({ requested: "low", acknowledged: false, effective: "medium" });
  });

  it("keeps saying what failed on every later status, and says nothing when the pin equals the shared value", () => {
    const s = claude(); s.bridge.setClaudePin("medium"); s.bridge.setEffort("low");
    s.bridge.setFast(false, false, "r1");
    answer(s, {});
    expect(s.states.at(-1)!.error).toContain("keeps medium");
    const same = claude(); same.bridge.setClaudePin("medium"); same.bridge.setEffort("medium");
    expect(same.states.at(-1)!.error).toBeUndefined();
    expect(same.states.at(-1)!.applied).toBe(true);
    expect(Object.values(same.states.at(-1)!.entries!)[0]).toMatchObject({ acknowledged: true, effective: "medium" });
  });

  it("still applies Fast, which a pin does not affect", () => {
    const s = claude("on"); s.bridge.setClaudePin("medium"); s.bridge.setEffort("low"); s.bridge.setFast(false, false, "r1");
    // Fast is on in the vendor: the panel's Off goes out as the vendor's own /fast command, whatever the pin.
    expect(s.sent().some((p) => p.type === "user" && p.message.content === "/fast off")).toBe(true);
  });

  it("reads a pin from the project and user settings files, the highest layer first, and ignores an unreadable one", () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "pin-"));
    const cwd = path.join(home, "work"); fs.mkdirSync(path.join(cwd, ".claude"), { recursive: true }); fs.mkdirSync(path.join(home, ".claude"));
    try {
      expect(settingsEffortPin({}, cwd, home)).toBeNull();
      fs.writeFileSync(path.join(home, ".claude", "settings.json"), JSON.stringify({ env: { CLAUDE_CODE_EFFORT_LEVEL: "high" } }));
      expect(settingsEffortPin({}, cwd, home)).toBe("high");
      fs.writeFileSync(path.join(cwd, ".claude", "settings.json"), JSON.stringify({ env: { CLAUDE_CODE_EFFORT_LEVEL: "low" } }));
      expect(settingsEffortPin({}, cwd, home)).toBe("low");
      fs.writeFileSync(path.join(cwd, ".claude", "settings.local.json"), "{ not json");
      expect(settingsEffortPin({}, cwd, home)).toBe("low");
      fs.writeFileSync(path.join(home, ".claude", "settings.json"), JSON.stringify({ env: { CLAUDE_CODE_EFFORT_LEVEL: "" } }));
      fs.rmSync(path.join(cwd, ".claude", "settings.json"));
      expect(settingsEffortPin({}, cwd, home)).toBeNull();
    } finally { fs.rmSync(home, { recursive: true, force: true }); }
  });
});

describe("the first Codex turn of a thread", () => {
  function codex(): Session {
    const s = session("codex");
    s.send({ id: 1, method: "initialize", params: { capabilities: { experimentalApi: true } } }); s.receive({ id: 1, result: { userAgent: "codex_vscode/0.179.0" } });
    s.send({ id: 2, method: "thread/start", params: { model: "test" } }); s.receive({ id: 2, result: { thread: { id: "t" }, model: "test" } });
    return s;
  }
  const lastTurn = (s: Session): Json => s.sent().filter((packet) => packet.method === "turn/start").at(-1)!;
  const entry = (s: Session) => Object.values(s.states.at(-1)!.entries!)[0]!;

  it("carries the shared effort and the vendor's own default is not recorded as the user's choice", () => {
    const s = codex(); s.bridge.setEffort("medium");
    s.send({ id: 3, method: "turn/start", params: { threadId: "t", effort: "low", input: [] } });
    expect(lastTurn(s).params.effort).toBe("medium");
    expect(entry(s)).toMatchObject({ manual: false, effective: "medium" });
  });

  it("treats a repeat of the client's previous value as no change, and a different one as the user's choice", () => {
    const s = codex(); s.bridge.setEffort("medium");
    s.send({ id: 3, method: "turn/start", params: { threadId: "t", effort: "low", input: [] } });
    s.send({ id: 4, method: "turn/start", params: { threadId: "t", effort: "low", input: [] } });
    expect(lastTurn(s).params.effort).toBe("medium");
    expect(entry(s).manual).toBe(false);
    s.send({ id: 5, method: "turn/start", params: { threadId: "t", effort: "high", input: [] } });
    expect(lastTurn(s).params.effort).toBe("high");
    expect(entry(s)).toMatchObject({ manual: true, effective: "high" });
    s.bridge.setEffort("xhigh");
    expect(entry(s).manual).toBe(false);
  });
});
