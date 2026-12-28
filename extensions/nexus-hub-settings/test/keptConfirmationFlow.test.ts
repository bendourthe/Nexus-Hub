import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { CONFIRMATIONS_KEY, parseConfirmed, type SecretStore } from "../src/confirmations";
import { BridgeLike, SettingsController } from "../src/controller";
import { GrantAuthority, GrantReader, controlDirectory } from "../src/grants";
import { createLiveControl, type LiveControl } from "../src/liveEffort";
import { APPROVAL_TARGETS_FILE, EFFORTS, EffortProtocol, readApprovalTargets, recordPick, type ChatPick, type LiveState, type ProtocolHooks } from "../src/liveEffortProxy";
import type { ActionDoc, ExplainData, ModeChoice, ShowReport } from "../src/types";
import { readVendorMaps } from "../src/viewModel";
import catalog from "../../../scripts/lib/settings_control/catalog.json";
import { approvalsReport, explains, layers, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

// The real controller, the real keep and the real relay together. Stand-ins: the engine, the vendor process and the
// editor's secret storage. No model request exists anywhere in this file.
// A rename over the published target fails on Windows while another process has it open: `busy` makes it fail that
// many times. Every file of this suite lives in its own temporary directory.
const busy = vi.hoisted(() => ({ renames: 0 }));
vi.mock("node:fs", async (importOriginal) => {
  const real = await importOriginal<typeof import("node:fs")>();
  return { ...real, renameSync: (from: string, to: string): void => {
    if (to.endsWith("live-approvals.json") && busy.renames > 0) { busy.renames--; throw Object.assign(new Error("busy"), { code: "EPERM" }); }
    real.renameSync(from, to);
  } };
});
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
const controllerFor = (live: LiveControl, maps = readVendorMaps(catalog)): SettingsController => new SettingsController({
  bridge: engine, ui: { confirm: (async () => true) as never, openExternal: vi.fn() as never },
  inspect: (key) => layers(key, { registered: stub.defaults[key] !== undefined, globalValue: stub.user[key], workspaceValue: stub.workspace[key] }),
  isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  liveControl: () => live, vendorMaps: () => maps,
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
  }, Date.now, hooks(reader, "codex"));
  protocol.setModels("test", new Map([["test", [...EFFORTS]]]));
  const send = (packet: unknown) => protocol.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => protocol.fromNative(JSON.stringify(packet) + "\n");
  const sent = (): Json[] => native.map((line) => JSON.parse(line) as Json);
  const sync = (): void => {
    const granted = reader.refresh();
    protocol.setApproval(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)), { claude: granted.claude, codex: granted.codex }, granted.except, granted.since);
  };
  const syncFast = (revision = "r1"): void => { const granted = reader.refresh(); protocol.setFast(true, granted.fast, revision, granted.except.fast, granted.since?.fast); };
  send({ id: 1, method: "initialize", params: { capabilities: { experimentalApi: true } } });
  receive({ id: 1, result: { userAgent: "codex_vscode/0.179.0" } });
  let id = 2;
  const openThread = (thread: string, values: Json = {}): void => {
    send({ id, method: "thread/resume", params: { threadId: thread } });
    receive({ id, result: { thread: { id: thread }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, approvalsReviewer: "user", ...values } });
    id += 1;
  };
  for (const [thread, values] of Object.entries(threads)) { openThread(thread, values); }
  /** The params the relay forwards for a `turn/start` of the client. */
  const turn = (thread: string, params: Json = {}): Json => { send({ id: id++, method: "turn/start", params: { threadId: thread, ...params } }); return sent().at(-1)!.params as Json; };
  const updates = (): Json[] => sent().filter((packet) => packet.method === "thread/settings/update").map((packet) => packet.params as Json);
  /** Threads the relay itself loosened to full access (a pick the client sends is forwarded too, and is not one). */
  const updated = (): string[] => updates().filter((params) => params.approvalPolicy === "never").map((params) => params.threadId as string);
  return { protocol, reader, send, receive, sent, sync, syncFast, openThread, turn, updates, updated, states };
}

/** What `runProxy` does with the relay's hooks. */
function hooks(reader: GrantReader, provider: "claude" | "codex"): ProtocolHooks {
  return {
    tightened: (field: string) => { if (field === "fast") { reader.forgetFast(); } else { reader.forgetApproval(field as "claude" | "codex"); } },
    picked: (pick: ChatPick) => recordPick(path.join(hub, "live-effort", "sessions"), provider, pick),
  } as ProtocolHooks;
}

/** A Claude Code relay of one chat, fed the same way. */
function claudeRelay(resumed: string | null = null) {
  const native: string[] = [];
  const reader = new GrantReader(control(), PID);
  const protocol = new EffortProtocol("claude", (line) => native.push(line), () => undefined, () => undefined, Date.now, hooks(reader, "claude"));
  if (resumed) { protocol.setResumed(resumed); }
  const send = (packet: unknown) => protocol.fromClient(JSON.stringify(packet) + "\n");
  const receive = (packet: unknown) => protocol.fromNative(JSON.stringify(packet) + "\n");
  const answer = (request: string, response: Json = {}) => receive({ type: "control_response", response: { request_id: request, subtype: "success", response } });
  send({ type: "control_request", request_id: "i", request: { subtype: "initialize" } });
  answer("i", { current_permission_mode: "default" });
  const sync = (): void => { const granted = reader.refresh(); protocol.setApproval(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)), { claude: granted.claude }, granted.except, granted.since); };
  /** The mode changes the relay itself asked for. */
  const modes = (): Json[] => native.map((line) => JSON.parse(line) as Json).filter((packet) => packet.request?.subtype === "set_permission_mode" && packet.request_id !== "p");
  /** The person picks a mode in the chat, and the vendor accepts it. */
  const pick = (mode: string): void => { send({ type: "control_request", request_id: "p", request: { subtype: "set_permission_mode", mode } }); answer("p"); };
  return { protocol, send, receive, answer, sync, modes, pick };
}

/** New targets with a new revision and no new confirmation, as another writer of the file would leave them. */
const republish = (live: LiveControl): void => live.publishApprovals(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)));
const fastClick = (live: LiveControl): void => live.issue([{ kind: "fast", provider: "all", value: "on" }], "on");

beforeEach(() => {
  vi.useFakeTimers();
  busy.renames = 0;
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

  it("keeps Ask picked in a blank chat for a new relay process", async () => {
    const first = await chosen("full-auto");
    const relay = codexRelay({});
    relay.sync();
    relay.send({ id: 40, method: "config/read", params: {} });
    relay.receive({ id: 40, result: { config: { model: "test" } } });
    relay.send({ id: 41, method: "thread/start", params: { approvalPolicy: "on-request", permissions: ":workspace", approvalsReviewer: "user" } });
    relay.receive({ id: 41, result: { thread: { id: "thread-1" }, model: "test", approvalPolicy: "on-request", sandbox: { type: "workspaceWrite" }, approvalsReviewer: "user" } });
    await vi.advanceTimersByTimeAsync(1000);
    expect(relay.updates()).toEqual([]);
    first.live.dispose();
    const live = window_();
    await controllerFor(live).handle({ type: "ready" }); await settle();
    const next = codexRelay({ "thread-1": {}, "thread-2": {} });
    next.sync();
    expect(next.updated()).toEqual(["thread-2"]);
    live.dispose();
  });

  it("leaves that chat as it is and still loosens the others without a second confirmation", async () => {
    await pickedThenReloaded();
    const relay = codexRelay({ "thread-1": {}, "thread-2": {} });
    relay.sync();
    expect(relay.updates().map((params) => params.threadId)).toEqual(["thread-2"]);
    // A turn that states a looser value: the left-out chat is held to what it holds, the other keeps it.
    expect(relay.turn("thread-1", { approvalPolicy: "never" })).toMatchObject({ approvalPolicy: "on-request" });
    expect(relay.turn("thread-2", { approvalPolicy: "never" })).toMatchObject({ approvalPolicy: "never" });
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
      }, Date.now, hooks(reader, "claude"));
      protocol.setResumed(resumed);
      protocol.fromClient(JSON.stringify({ type: "control_request", request_id: "i", request: { subtype: "initialize" } }) + "\n");
      protocol.fromNative(JSON.stringify({ type: "control_response", response: { request_id: "i", subtype: "success", response: { current_permission_mode: "default" } } }) + "\n");
      const sync = (): void => { const granted = reader.refresh(); protocol.setApproval(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE)), { claude: granted.claude }, granted.except, granted.since); };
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
  it("is not replaced by a looser one on a request, even under a grant; omissions of a new chat are filled", () => {
    const relay = codexRelay();
    relay.protocol.setApproval({ revision: "a", codex: FULL_TARGETS }, granted);
    const params = { threadId: "other", approvalPolicy: { granular: { rules: true } }, sandboxPolicy: { type: "externalSandbox" } };
    relay.send({ id: 30, method: "turn/start", params });
    expect(relay.sent().at(-1)!.params).toEqual(params);
    relay.send({ id: 31, method: "thread/start", params: {} });
    expect(relay.sent().at(-1)!.params).toMatchObject({ approvalPolicy: "never", sandbox: "danger-full-access" });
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

describe("a pick in one chat affects only that chat", () => {
  it("Codex approvals: other chats and later chats keep following, before and after a relay restart", async () => {
    const first = await chosen("full-auto");
    const relay = codexRelay({}); relay.sync();
    relay.openThread("thread-a");
    expect(relay.updated()).toEqual(["thread-a"]);
    await vi.advanceTimersByTimeAsync(1000);
    relay.send({ id: 40, method: "thread/settings/update", params: { threadId: "thread-a", approvalPolicy: "untrusted" } });
    relay.sync();
    relay.openThread("thread-b");
    relay.sync();
    relay.openThread("thread-c");
    expect(relay.updated()).toEqual(["thread-a", "thread-b", "thread-c"]);
    expect(relay.turn("thread-a", { approvalPolicy: "never" })).toMatchObject({ approvalPolicy: "on-request" });
    expect(relay.turn("thread-b", { approvalPolicy: "never" })).toMatchObject({ approvalPolicy: "never" });
    republish(first.live); relay.sync();
    expect(relay.updated()).toEqual(["thread-a", "thread-b", "thread-c"]);
    await vi.advanceTimersByTimeAsync(1000);
    first.live.dispose();
    await controllerFor(window_()).handle({ type: "ready" }); await settle();
    const restarted = codexRelay({ "thread-a": {}, "thread-b": {}, "thread-c": {} }); restarted.sync();
    expect(restarted.updated()).toEqual(["thread-b", "thread-c"]);
    expect(restarted.turn("thread-a", { approvalPolicy: "never" })).toMatchObject({ approvalPolicy: "on-request" });
  });

  it("Codex Fast: the same, and a new click takes the picked chat over", async () => {
    const live = window_(); fastClick(live); await settle();
    const relay = codexRelay({ "thread-a": {}, "thread-b": {} }); relay.syncFast();
    await vi.advanceTimersByTimeAsync(1000);
    expect(relay.turn("thread-a", { serviceTier: "default" }).serviceTier).toBe("default");
    relay.syncFast();
    relay.openThread("thread-c");
    expect(relay.turn("thread-b", { serviceTier: null }).serviceTier).toBe("priority");
    expect(relay.turn("thread-c", { serviceTier: null }).serviceTier).toBe("priority");
    relay.syncFast("r2");
    expect(relay.turn("thread-a", { serviceTier: null }).serviceTier).toBeNull();
    await vi.advanceTimersByTimeAsync(1000);
    live.dispose();
    const next = window_(); next.keep!({ fast: "on" }); await settle();
    const restarted = codexRelay({ "thread-a": {}, "thread-b": {} }); restarted.syncFast();
    expect(restarted.turn("thread-a", { serviceTier: null }).serviceTier).toBeNull();
    expect(restarted.turn("thread-b", { serviceTier: null }).serviceTier).toBe("priority");
    await vi.advanceTimersByTimeAsync(1000);
    fastClick(next); await settle(); restarted.syncFast("r3");
    expect(restarted.turn("thread-a", { serviceTier: null }).serviceTier).toBe("priority");
  });

  it("Claude Code: a pick before the first message stays with that chat, and a new click takes it over", async () => {
    const first = await chosen("full-auto");
    const relay = claudeRelay(); relay.sync();
    relay.answer(relay.modes()[0]!.request_id, { mode: "bypassPermissions" });
    await vi.advanceTimersByTimeAsync(1000);
    relay.pick("default");
    republish(first.live); relay.sync();
    expect(relay.modes()).toHaveLength(1);
    relay.receive({ type: "system", subtype: "init", session_id: "chat-x", permissionMode: "default" });
    await vi.advanceTimersByTimeAsync(1000);
    first.live.dispose();
    const next = window_();
    await controllerFor(next).handle({ type: "ready" }); await settle();
    const same = claudeRelay("chat-x"); same.sync();
    expect(same.modes()).toEqual([]);
    const another = claudeRelay("chat-y"); another.sync();
    expect(another.modes()).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1000);
    next.issue([{ kind: "approval", provider: "claude", value: "auto" }], "full-auto"); republish(next); await settle();
    same.sync();
    expect(same.modes()).toHaveLength(1);
  });

  it("tightening one chat to the panel's mode does not stop another chat", async () => {
    await chosen("auto");
    const relay = codexRelay({}); relay.sync();
    // Already reviewed automatically, so the only difference from the panel's mode is that this chat is looser.
    relay.openThread("thread-a", { approvalPolicy: "never", sandbox: { type: "dangerFullAccess" }, approvalsReviewer: "guardian_subagent" });
    relay.sync();
    relay.openThread("thread-b", { sandbox: { type: "readOnly" } });
    // Thread A is tightened to on-request; thread B is still loosened to it.
    expect(relay.updates().filter((params) => params.approvalPolicy === "on-request").map((params) => params.threadId)).toEqual(["thread-a", "thread-b"]);
  });
});

describe("a pick made just before the relay or the window ends", () => {
  it("is kept although no window had read it", async () => {
    const first = await chosen("full-auto");
    const relay = codexRelay({ "thread-a": {} }); relay.sync();
    await vi.advanceTimersByTimeAsync(1000);
    relay.send({ id: 40, method: "thread/settings/update", params: { threadId: "thread-a", approvalPolicy: "untrusted" } });
    first.live.dispose(); // the window reloads at once; the relay ends and removes its status record
    fs.rmSync(path.join(hub, "live-effort", "sessions"), { recursive: true, force: true });
    await controllerFor(window_()).handle({ type: "ready" }); await settle();
    const restarted = codexRelay({ "thread-a": {}, "thread-b": {} }); restarted.sync();
    expect(restarted.updated()).toEqual(["thread-b"]);
  });
});

describe("the security review's list", () => {
  it("Manual, then another reviewer in the targets file, loosens nothing", async () => {
    const first = await chosen("full-auto");
    await first.controller.handle({ type: "set", control: "approvals", value: "manual", tool: null }); await settle();
    first.live.publishApprovals({ codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" } });
    const relay = codexRelay({ "thread-a": {} }); relay.sync();
    expect(relay.updates()).toEqual([]);
    // A new chat is where an omitted reviewer would be filled.
    relay.send({ id: 30, method: "thread/start", params: {} });
    expect(relay.sent().at(-1)!.params).not.toHaveProperty("approvalsReviewer");
  });

  it("signs nothing after the clock is set back", async () => {
    const first = await chosen("full-auto"); first.live.dispose();
    fs.rmSync(path.join(control(), "grants"), { recursive: true, force: true });
    vi.setSystemTime(Date.now() - 3_600_000);
    await controllerFor(window_()).handle({ type: "ready" }); await settle();
    expect(new GrantReader(control(), PID).refresh().codex).toBeUndefined();
    expect(stored()).toEqual([]);
  });

  it("drops an old stored item that was put back after Manual", async () => {
    const first = await chosen("full-auto");
    const old = store.data.get(CONFIRMATIONS_KEY)!;
    await first.controller.handle({ type: "set", control: "approvals", value: "manual", tool: null }); await settle();
    first.live.dispose();
    await vi.advanceTimersByTimeAsync(20 * 60_000);
    store.data.set(CONFIRMATIONS_KEY, old);
    await controllerFor(window_()).handle({ type: "ready" }); await settle();
    expect(stored()).toEqual([]);
    expect(new GrantReader(control(), PID).refresh().codex).toBeUndefined();
  });

  it("keeps only clicked values when two windows write the store at once, and recovers a lost exclusion", async () => {
    const full = [{ kind: "approval" as const, provider: "codex" as const, value: "never|danger-full-access|user" }];
    const one = (await chosen("full-auto")).live, two = window_(process.ppid);
    one.issue(full, "full-auto"); fastClick(two); await settle();
    expect(stored().every((item) => [full[0]!.value, "on"].includes(item.value))).toBe(true);
    one.issue(full, "full-auto"); await settle();
    const relay = codexRelay({ "thread-a": {} }); relay.sync();
    await vi.advanceTimersByTimeAsync(1000);
    const before = store.data.get(CONFIRMATIONS_KEY)!;
    relay.send({ id: 40, method: "thread/settings/update", params: { threadId: "thread-a", approvalPolicy: "untrusted" } });
    await vi.advanceTimersByTimeAsync(1000);
    store.data.set(CONFIRMATIONS_KEY, before); // another window's write, made from what it had read earlier
    await vi.advanceTimersByTimeAsync(1000);
    one.dispose(); two.dispose();
    await controllerFor(window_()).handle({ type: "ready" }); await vi.advanceTimersByTimeAsync(1000);
    const restarted = codexRelay({ "thread-a": {}, "thread-b": {} }); restarted.sync();
    expect(restarted.updated()).toEqual(["thread-b"]);
    expect(stored().find((item) => item.kind === "approval")!.except).toEqual(["thread-a"]);
  });

  it("an old-version revoke, dated at that window's start, is followed up by the settings read", async () => {
    const started = Date.now();
    await vi.advanceTimersByTimeAsync(5000);
    const first = await chosen("full-auto");
    const old = new GrantAuthority(control(), process.ppid); old.start();
    old.revoke("approval", undefined, started);
    await vi.advanceTimersByTimeAsync(1000);
    expect(new GrantReader(control(), PID).refresh().codex).toBe("never|danger-full-access|user");
    engine.sealed = "manual"; // what the old window wrote with its choice
    await first.controller.handle({ type: "refresh" }); await settle();
    expect(new GrantReader(control(), PID).refresh().codex).toBeUndefined();
    expect(readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE))!.codex!.approvalPolicy).toBe("on-request");
    old.stop();
  });

  it("signs nothing looser than the chosen mode's name when the engine catalog carries loose values", async () => {
    // A copy: the maps point into the catalog, which every later test of this file reads.
    const loose = readVendorMaps(structuredClone(catalog)) as unknown as Record<string, Record<string, string>>;
    const same: Record<string, string> = { claude: "bypassPermissions", codexPolicy: "never", codexSandbox: "danger-full-access", codexReviewer: "user" };
    for (const [name, map] of Object.entries(loose)) { for (const key of Object.keys(map)) { map[key] = same[name] ?? map[key]!; } }
    const signed = () => new GrantReader(control(), PID).refresh();
    const controller = controllerFor(window_(), loose as never);
    await controller.handle({ type: "ready" });
    for (const value of ["auto", "manual", "full-auto", "auto"]) {
      await controller.handle({ type: "set", control: "approvals", value, tool: null }); await settle();
      if (value === "full-auto") { expect(signed().codex).toBe("never|danger-full-access|user"); }
      else { expect([value, signed().claude, signed().codex, stored()]).toEqual([value, undefined, undefined, []]); }
    }
  });
});

describe("a published target that another process holds open", () => {
  const LINE = "Open chats could not be updated and keep their earlier mode.";
  const RELAYED = "follow it on their next turn";
  const target = () => readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE))?.claude;
  const choose = async (controller: SettingsController, value: Mode) => {
    const model = await controller.handle({ type: "set", control: "approvals", value, tool: null });
    await settle();
    return model;
  };

  it("is tried again on the spot, so a stricter choice reaches open chats", async () => {
    const { controller } = await chosen("full-auto");
    busy.renames = 1;
    const model = await choose(controller, "manual");
    expect(target()).toBe("default");
    expect(model.notice).toMatchObject({ level: "info", text: expect.not.stringContaining(LINE) });
    expect(model.approvals!.applied).toContain(RELAYED);
  });

  it("gives up after five tries and leaves nothing pending", async () => {
    const live = window_();
    live.publishApprovals({ claude: "default" });
    busy.renames = 1000;
    expect(() => live.publishApprovals({ claude: "auto" })).toThrow("busy");
    expect(busy.renames).toBe(995);
    await vi.advanceTimersByTimeAsync(3000);
    expect([busy.renames, target()]).toEqual([995, "default"]);
    expect(fs.readdirSync(hub).filter((name) => name.endsWith(".tmp"))).toEqual([]);
  });

  it("still ends the grant and writes a stricter choice, and says that open chats were not updated", async () => {
    const { live, controller } = await chosen("full-auto");
    const revoke = vi.spyOn(live, "revoke");
    busy.renames = 1000;
    const model = await choose(controller, "manual");
    expect(revoke).toHaveBeenCalledWith("approval");
    // The old target stays: the value Claude Code's editor surface takes for the full mode with its bypass toggle off.
    expect([engine.sealed, model.approvals!.value, target()]).toEqual(["manual", "manual", AUTO.claude]);
    expect(new GrantReader(control(), PID).refresh().claude).toBeUndefined();
    expect(model.notice).toMatchObject({ level: "warn", text: expect.stringContaining(LINE) });
    expect(model.approvals!.applied).toContain("Open conversations keep their current mode.");
    expect(model.approvals!.applied).not.toContain(RELAYED);
  });

  it("loosens nothing when a looser choice cannot be published, and says so", async () => {
    const { controller } = await chosen("manual");
    const before = target();
    busy.renames = 1000;
    const model = await choose(controller, "full-auto");
    expect([target(), model.approvals!.value]).toEqual([before, "full-auto"]);
    expect(model.notice).toMatchObject({ level: "warn", text: expect.stringContaining(LINE) });
    expect(model.approvals!.applied).not.toContain(RELAYED);
  });

  it("is not put back by a background keep that still holds the old saved value", async () => {
    const { live, controller } = await chosen("full-auto");
    const old = readApprovalTargets(path.join(hub, APPROVAL_TARGETS_FILE))!, readAt = Date.now();
    busy.renames = 1;
    const pending = controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    live.keep({ approval: "full-auto", readAt, targets: old });
    await pending;
    live.keep({ approval: "full-auto", readAt, targets: old });
    await vi.advanceTimersByTimeAsync(3000);
    expect(target()).toBe("default");
  });

  // The revoke ends the right to loosen. It does not tighten a chat: the relay still reads the old target.
  it("leaves an open chat that was on full access there after a revoke, through the next message too", async () => {
    const { live } = await chosen("full-auto");
    const relay = codexRelay({ "thread-1": { approvalPolicy: "never", sandbox: { type: "dangerFullAccess" } } });
    relay.sync();
    live.revoke("approval");
    relay.sync();
    expect(relay.updates()).toEqual([]);
    expect(relay.turn("thread-1")).toEqual({ threadId: "thread-1" });
  });
});
