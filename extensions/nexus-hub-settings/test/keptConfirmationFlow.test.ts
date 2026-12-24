import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { CONFIRMATIONS_KEY, parseConfirmed, type SecretStore } from "../src/confirmations";
import { BridgeLike, SettingsController } from "../src/controller";
import { GrantAuthority, GrantReader, controlDirectory } from "../src/grants";
import { createLiveControl, type LiveControl } from "../src/liveEffort";
import { APPROVAL_TARGETS_FILE, EFFORTS, EffortProtocol, readApprovalTargets, type LiveState } from "../src/liveEffortProxy";
import type { ActionDoc, ExplainData, ModeChoice, ShowReport } from "../src/types";
import { readVendorMaps } from "../src/viewModel";
import catalog from "../../../scripts/lib/settings_control/catalog.json";
import { approvalsReport, explains, layers, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

// The real controller, the real keep and the real relay together. Stand-ins: the engine, the vendor process and the
// editor's secret storage. No model request exists anywhere in this file.
const PID = process.pid;
const KEY = "claudeCode.initialPermissionMode";
type Mode = "manual" | "auto" | "full-auto";
type Json = Record<string, any>;
const AUTO = { claude: "auto", codex: "on-request|workspace-write|auto_review" };
const FULL_TARGETS = { approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" as const };

class Engine implements BridgeLike {
  sealed: Mode = "manual";
  failShow = false;
  async show(): Promise<ShowReport> {
    if (this.failShow) { throw new Error("engine unavailable"); }
    const approvals = { ...approvalsReport("auto"), value: this.sealed, requested: this.sealed, derived_posture: this.sealed === "manual" ? "ask" : this.sealed, host_tools_match: true, mismatches: [] as string[] };
    approvals.tools = { manual: choices("manual"), auto: choices("auto"), "full-auto": choices("full-auto") } as never;
    return { ...showReport(), approvals: approvals as never };
  }
  async explain(control: string): Promise<ExplainData> { return structuredClone(explains()[control] as ExplainData); }
  async action(spec: ActionSpec): Promise<ActionOutcome> {
    const value = spec.value as Mode;
    const weaker = value !== "manual" && (value === "full-auto" || this.sealed === "manual");
    const doc: ActionDoc = {
      schema_version: 1, action: "set", control: "approvals", value, exit_code: 0, confirmation: { required: weaker, kind: null },
      results: [{ tool: "internal", write: "internal.approval_mode", file: "~/.nexus-hub/approvals.json", key_path: ["mode"], status: spec.dryRun ? "would-write" : "written", detail: "", new: { present: true, value } }],
      editor_writes: [],
    };
    if (!spec.dryRun) { this.sealed = value; }
    return { exitCode: 0, message: "", doc };
  }
  async recordEditorWrite(): Promise<void> {}
  describe(): string { return "nexus-hub settings"; }
}
const choices = (mode: Mode): ModeChoice[] => approvalsReport("auto").tools![mode];

type Listener = (event: { key: string }) => unknown;
const secrets = (): SecretStore & { data: Map<string, string> } => {
  const data = new Map<string, string>(), listeners: Listener[] = [];
  const changed = (key: string): void => { for (const listener of listeners) { listener({ key }); } };
  return {
    data,
    get: async (key) => data.get(key),
    store: async (key, value) => { data.set(key, value); changed(key); },
    delete: async (key) => { data.delete(key); changed(key); },
    onDidChange: (listener) => { listeners.push(listener); return { dispose: () => undefined }; },
  };
};

let hub: string, store: ReturnType<typeof secrets>, engine: Engine, open: LiveControl[];
const control = (): string => controlDirectory(path.join(hub, "live-effort"));
const window_ = (pid = PID): LiveControl => { const made = createLiveControl(hub, pid, store); open.push(made); return made; };
const controllerFor = (live: LiveControl): SettingsController => new SettingsController({
  bridge: engine, ui: { confirm: (async () => true) as never, openExternal: vi.fn() as never },
  inspect: (key) => layers(key, { registered: stub.defaults[key] !== undefined, globalValue: stub.user[key], workspaceValue: stub.workspace[key] }),
  isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  liveControl: () => live, vendorMaps: () => readVendorMaps(catalog),
});
const settle = async (): Promise<void> => { await vi.advanceTimersByTimeAsync(10); };
const stored = () => parseConfirmed(store.data.get(CONFIRMATIONS_KEY));
/** A window in which the person chose `mode` through the controller. */
async function chosen(mode: Mode): Promise<{ live: LiveControl; controller: SettingsController }> {
  const live = window_(), controller = controllerFor(live);
  await controller.handle({ type: "ready" });
  await controller.handle({ type: "set", control: "approvals", value: mode, tool: null });
  await settle();
  return { live, controller };
}

/** A Codex relay of one window, fed by that window's grants and target file exactly as `runProxy` feeds it. */
function codexRelay(threads: Record<string, Json> = { "thread-1": {} }, pid = PID) {
  const native: string[] = [], states: LiveState[] = [];
  const reader = new GrantReader(control(), pid);
  const protocol = new EffortProtocol("codex", (line) => native.push(line), () => undefined, (state) => {
    states.push(state);
    // The status record the relay process writes, which the window reads.
    const directory = path.join(hub, "live-effort", "sessions");
    fs.mkdirSync(directory, { recursive: true });
    fs.writeFileSync(path.join(directory, "4242-0000-abcd.json"), JSON.stringify({ ...state, clientPid: pid }));
  }, Date.now, { tightened: (field, picked) => { if (field === "fast") { reader.forgetFast(picked); } else { reader.forgetApproval(field, picked); } } });
  protocol.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => protocol.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => protocol.fromNative(JSON.stringify(packet) + "\n");
  const sent = (): Json[] => native.map((line) => JSON.parse(line) as Json);
  const sync = (): void => {
    const granted = reader.refresh();
    protocol.setApproval(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)), { claude: granted.claude, codex: granted.codex }, granted.except);
  };
  send({ id: 1, method: "initialize", params: { capabilities: { experimentalApi: true } } });
  receive({ id: 1, result: { userAgent: "codex_vscode/0.179.0" } });
  let id = 2;
  for (const [thread, values] of Object.entries(threads)) {
    send({ id, method: "thread/resume", params: { threadId: thread } });
    receive({ id, result: { thread: { id: thread }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, approvalsReviewer: "user", ...values } });
    id += 1;
  }
  const updates = (): Json[] => sent().filter((packet) => packet.method === "thread/settings/update").map((packet) => packet.params as Json);
  return { protocol, reader, send, receive, sent, sync, updates, states };
}

beforeEach(() => {
  vi.useFakeTimers();
  stub.reset();
  stub.defaults[KEY] = "default";
  stub.defaults["claudeCode.allowDangerouslySkipPermissions"] = false;
  hub = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-flow-")); store = secrets(); engine = new Engine(); open = [];
});
afterEach(() => { for (const item of open) { item.dispose(); } vi.useRealTimers(); fs.rmSync(hub, { recursive: true, force: true }); });

describe("a grant for a person who reviews never authorizes the automatic reviewer", () => {
  it("issues and stores no approval grant for Manual, even from a click", async () => {
    engine.sealed = "auto";
    await chosen("manual");
    expect(stored()).toEqual([]);
    expect(new GrantReader(control(), PID).refresh()).toMatchObject({ claude: undefined, codex: undefined });
  });

  it("drops a stored Manual confirmation of an earlier build", () => {
    expect(parseConfirmed(JSON.stringify([{ kind: "approval", provider: "codex", value: "on-request|workspace-write", choice: "manual", at: 1 }]))).toEqual([]);
  });

  it("signs the reviewer with the values, and the relay compares it", async () => {
    await chosen("auto");
    expect(new GrantReader(control(), PID).refresh()).toMatchObject(AUTO);
  });

  it.each(["on-request|workspace-write", "on-request|workspace-write|user"])("does not let the grant %s hand review to the automatic reviewer", (value) => {
    const relay = codexRelay();
    relay.protocol.setApproval({ revision: "a", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" } }, { codex: value });
    relay.send({ id: 30, method: "turn/start", params: { threadId: "thread-1" } });
    expect(relay.updates()).toEqual([]);
    expect(relay.sent().at(-1)!.params).not.toHaveProperty("approvalsReviewer");
    expect(relay.sent().at(-1)!.params).not.toHaveProperty("approvalPolicy");
  });

  it("lets a grant that names the automatic reviewer do it", () => {
    const relay = codexRelay();
    relay.protocol.setApproval({ revision: "a", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" } }, { codex: AUTO.codex });
    expect(relay.updates()).toEqual([expect.objectContaining({ approvalsReviewer: "guardian_subagent" })]);
  });
});

describe("a stored confirmation waits for the engine", () => {
  it("is not signed at start until this window has read the same choice", async () => {
    const first = await chosen("full-auto"); first.live.dispose();
    const live = window_(); await settle();
    await vi.advanceTimersByTimeAsync(20 * 60_000);
    expect(new GrantReader(control(), PID).refresh().codex).toBeUndefined();
    engine.failShow = true;
    const controller = controllerFor(live);
    await controller.handle({ type: "ready" }); await settle();
    expect(new GrantReader(control(), PID).refresh().codex).toBeUndefined();
    engine.failShow = false;
    await controller.handle({ type: "refresh" }); await settle();
    expect(new GrantReader(control(), PID).refresh().codex).toBe("never|danger-full-access|user");
  });

  it("publishes the current targets when it drops a stale one, so loosened chats tighten", async () => {
    const first = await chosen("full-auto"); first.live.dispose();
    engine.sealed = "manual"; // changed outside the panel while no window was open
    await vi.advanceTimersByTimeAsync(1000);
    const live = window_();
    await controllerFor(live).handle({ type: "ready" }); await settle();
    expect(stored()).toEqual([]);
    expect(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE))!.codex).toEqual({ approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" });
    const relay = codexRelay({ "thread-1": { approvalPolicy: "never", sandbox: { type: "dangerFullAccess" } } });
    relay.sync();
    expect(relay.updates()).toEqual([expect.objectContaining({ approvalPolicy: "on-request" })]);
  });
});

describe("a stricter pick in one chat survives a window reload", () => {
  /** Returns the window that is open after the reload. */
  async function pickedThenReloaded(): Promise<LiveControl> {
    const first = await chosen("full-auto");
    const relay = codexRelay({ "thread-1": {}, "thread-2": {} });
    relay.sync();
    await vi.advanceTimersByTimeAsync(1000);
    relay.send({ id: 40, method: "thread/settings/update", params: { threadId: "thread-1", approvalPolicy: "untrusted" } });
    await vi.advanceTimersByTimeAsync(1000); // the window reads the status record and keeps the exclusion
    first.live.dispose();
    const live = window_();
    await controllerFor(live).handle({ type: "ready" }); await settle();
    return live;
  }

  it("leaves that chat as it is and still loosens the others without a second confirmation", async () => {
    await pickedThenReloaded();
    const relay = codexRelay({ "thread-1": {}, "thread-2": {} });
    relay.sync();
    expect(relay.updates().map((params) => params.threadId)).toEqual(["thread-2"]);
    relay.send({ id: 50, method: "turn/start", params: { threadId: "thread-1" } });
    expect(relay.sent().at(-1)!.params).toEqual({ threadId: "thread-1" });
    relay.send({ id: 51, method: "turn/start", params: { threadId: "thread-2" } });
    expect(relay.sent().at(-1)!.params).toMatchObject({ approvalPolicy: "never" });
  });

  it("still holds after a second reload and through another window's copy without the exclusion", async () => {
    // Another window signed the same confirmation before the pick.
    const first = await chosen("full-auto");
    const other = new GrantAuthority(control(), process.ppid); other.start();
    const item = stored().find((row) => row.provider === "codex")!;
    other.issue("approval", "codex", item.value, "both", undefined, item.at);
    const relay = codexRelay({ "thread-1": {} });
    relay.sync();
    await vi.advanceTimersByTimeAsync(1000);
    relay.send({ id: 40, method: "thread/settings/update", params: { threadId: "thread-1", approvalPolicy: "untrusted" } });
    await vi.advanceTimersByTimeAsync(1000);
    first.live.dispose();
    for (let reload = 0; reload < 2; reload++) {
      const live = window_();
      await vi.advanceTimersByTimeAsync(1000); // the mirror runs
      await controllerFor(live).handle({ type: "ready" }); await vi.advanceTimersByTimeAsync(1000);
      const next = codexRelay({ "thread-1": {} });
      next.sync();
      expect(next.updates()).toEqual([]);
      live.dispose();
    }
    other.stop();
  });

  it("applies to that chat again after the person confirms a mode again", async () => {
    const live = await pickedThenReloaded();
    await vi.advanceTimersByTimeAsync(1000);
    live.issue([{ kind: "approval", provider: "codex", value: "never|danger-full-access|user" }], "full-auto"); await settle();
    const relay = codexRelay({ "thread-1": {} });
    relay.sync();
    expect(relay.updates()).toHaveLength(1);
  });

  it("keeps a resumed Claude Code chat out, and only that one", async () => {
    const first = await chosen("full-auto");
    const relayFor = (resumed: string) => {
      const native: string[] = [];
      const reader = new GrantReader(control(), PID);
      const protocol = new EffortProtocol("claude", (line) => native.push(line), () => undefined, (state) => {
        const directory = path.join(hub, "live-effort", "sessions");
        fs.mkdirSync(directory, { recursive: true });
        fs.writeFileSync(path.join(directory, "4243-0000-abcd.json"), JSON.stringify({ ...state, clientPid: PID }));
      });
      protocol.setResumed(resumed);
      protocol.fromClient(JSON.stringify({ type: "control_request", request_id: "i", request: { subtype: "initialize" } }) + "\n");
      protocol.fromNative(JSON.stringify({ type: "control_response", response: { request_id: "i", subtype: "success", response: { current_permission_mode: "default" } } }) + "\n");
      const sync = (): void => { const granted = reader.refresh(); protocol.setApproval(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)), { claude: granted.claude }, granted.except); };
      const modes = () => native.map((line) => JSON.parse(line) as Json).filter((packet) => packet.request?.subtype === "set_permission_mode");
      return { protocol, sync, modes };
    };
    const relay = relayFor("chat-one");
    relay.sync();
    await vi.advanceTimersByTimeAsync(1000);
    relay.protocol.fromClient(JSON.stringify({ type: "control_request", request_id: "p", request: { subtype: "set_permission_mode", mode: "default" } }) + "\n");
    relay.protocol.fromNative(JSON.stringify({ type: "control_response", response: { request_id: "p", subtype: "success", response: {} } }) + "\n");
    await vi.advanceTimersByTimeAsync(1000);
    first.live.dispose();
    await controllerFor(window_()).handle({ type: "ready" }); await settle();
    const same = relayFor("chat-one"); same.sync();
    expect(same.modes()).toEqual([]);
    const another = relayFor("chat-two"); another.sync();
    expect(another.modes()).toHaveLength(1);
  });
});

describe("items dated in the future", () => {
  it("are ignored in storage and refused in the grant check", () => {
    const at = Date.now() + 61_000;
    expect(parseConfirmed(JSON.stringify([{ kind: "fast", provider: "all", value: "on", choice: "on", at }]))).toEqual([]);
    expect(parseConfirmed(JSON.stringify([{ kind: "fast", provider: "all", value: "on", choice: "on", at: at - 2000 }]))).toHaveLength(1);
    const host = new GrantAuthority(control(), PID); host.start();
    host.issue("fast", "all", "on", "both", undefined, at);
    expect(new GrantReader(control(), PID).refresh().fast).toBe(false);
    host.stop();
  });
});

describe("a Codex value of unknown strictness", () => {
  const granted = { codex: "never|danger-full-access|user" };
  it("is not replaced by a looser one on a request, even under a grant; omissions are filled", () => {
    const relay = codexRelay();
    relay.protocol.setApproval({ revision: "a", codex: FULL_TARGETS }, granted);
    const params = { threadId: "other", approvalPolicy: { granular: { rules: true } }, sandboxPolicy: { type: "externalSandbox" } };
    relay.send({ id: 30, method: "turn/start", params });
    expect(relay.sent().at(-1)!.params).toEqual(params);
    relay.send({ id: 31, method: "turn/start", params: { threadId: "new" } });
    expect(relay.sent().at(-1)!.params).toMatchObject({ approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
  });

  it.each([{ approvalPolicy: { granular: {} } }, { sandbox: { type: "externalSandbox" } }])("is not loosened in an open chat that reports %j", (values) => {
    const relay = codexRelay({ "thread-1": values });
    relay.protocol.setApproval({ revision: "a", codex: FULL_TARGETS }, granted);
    expect(relay.updates()).toEqual([]);
  });
});

describe("Fast reset to not set", () => {
  it("ends the confirmation", async () => {
    const live = window_(), controller = controllerFor(live);
    live.issue([{ kind: "fast", provider: "all", value: "on" }], "on"); await settle();
    await controller.handle({ type: "ready" }); await settle(); // the report holds no Fast value
    expect(stored()).toEqual([]);
    expect(new GrantReader(control(), PID).refresh().fast).toBe(false);
  });
});
