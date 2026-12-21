import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { BridgeLike, SettingsController } from "../src/controller";
import { inspectKey } from "../src/editorWrites";
import type { LiveEffortSummary, LiveSessionRow } from "../src/liveEffort";
import { validateMessage } from "../src/messages";
import type { ActionDoc, ExplainData, ModeChoice, ShowReport } from "../src/types";
import { appliedHosts, readVendorMaps } from "../src/viewModel";
import { approvalsReport, explains, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

// The approval mode through the relay, seen from the extension host: one confirmation window per looser change, a
// decline that changes nothing, a stricter change with no window, and the rows that say nothing where the relay applies.
const here = path.dirname(fileURLToPath(import.meta.url));
const catalog = JSON.parse(fs.readFileSync(path.join(here, "..", "..", "..", "scripts", "lib", "settings_control", "catalog.json"), "utf8")) as unknown;
const KEY = "claudeCode.initialPermissionMode";
const EXPECTED: Record<string, string | null> = { manual: "default", auto: null, "full-auto": "bypassPermissions" };
type Mode = "manual" | "auto" | "full-auto";

class Bridge implements BridgeLike {
  sealed: Mode = "manual";
  actions: ActionSpec[] = [];
  async show(): Promise<ShowReport> {
    const approvals = { ...approvalsReport("auto"), value: this.sealed, requested: this.sealed, derived_posture: this.sealed === "manual" ? "ask" : this.sealed, host_tools_match: true, mismatches: [] as string[] };
    approvals.tools = { manual: choices("manual"), auto: choices("auto"), "full-auto": choices("full-auto") } as never;
    return { ...showReport(), approvals: approvals as never };
  }
  async explain(control: string): Promise<ExplainData> { return structuredClone(explains()[control] as ExplainData); }
  async action(spec: ActionSpec): Promise<ActionOutcome> {
    this.actions.push(spec);
    const value = spec.value as Mode, wanted = EXPECTED[value];
    const weaker = value !== "manual" && (value === "full-auto" || this.sealed === "manual");
    const doc: ActionDoc = {
      schema_version: 1, action: "set", control: "approvals", value, exit_code: 0, confirmation: { required: weaker, kind: null },
      results: [{ tool: "internal", write: "internal.approval_mode", file: "~/.nexus-hub/approvals.json", key_path: ["mode"], status: spec.dryRun ? "would-write" : "written", detail: "", new: { present: true, value } }],
      editor_writes: [{ tool: "claude", write: "claude-vscode.initial_permission_mode", key: KEY, key_path: [KEY], value: wanted, ...(wanted === null ? { remove: true } : {}), weakens_safety: weaker, takes_effect: "New conversations" }],
    };
    if (!spec.dryRun) { this.sealed = value; }
    return { exitCode: 0, message: "", doc };
  }
  async recordEditorWrite(): Promise<void> {}
  describe(): string { return "nexus-hub settings"; }
}
const choices = (mode: Mode): ModeChoice[] => approvalsReport("auto").tools![mode];
const row = (over: Partial<LiveSessionRow>): LiveSessionRow => ({ provider: "claude", session: "s", requested: null, acknowledged: null, effective: null, manual: null, stale: null, ...over });
const summary = (over: Partial<LiveEffortSummary> = {}): LiveEffortSummary => ({ connected: 2, applied: 0, reloadRequired: false, installed: ["claude", "codex"], ...over });

describe("the approval mode through the relay, from the host", () => {
  let bridge: Bridge;
  let confirm: ReturnType<typeof vi.fn>;
  let live: { issue: ReturnType<typeof vi.fn>; revoke: ReturnType<typeof vi.fn>; publishApprovals: ReturnType<typeof vi.fn>; dispose: ReturnType<typeof vi.fn> };
  let maps = readVendorMaps(catalog);
  let liveEffort: LiveEffortSummary | undefined;
  let panelOpen = false;
  const make = (): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: inspectKey,
    isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
    liveControl: () => live, vendorMaps: () => maps, liveEffort: async () => liveEffort,
    // With the panel visible a looser change must still use the host's own window, never the page's.
    panelConfirm: () => panelOpen,
  });
  beforeEach(() => {
    stub.reset();
    stub.defaults[KEY] = "default";
    stub.defaults["claudeCode.allowDangerouslySkipPermissions"] = false;
    bridge = new Bridge(); confirm = vi.fn(async () => true);
    live = { issue: vi.fn(), revoke: vi.fn(), publishApprovals: vi.fn(), dispose: vi.fn() };
    maps = readVendorMaps(catalog); liveEffort = summary(); panelOpen = false;
  });

  it("asks once in the host window when the panel is closed, with the exact values, then signs grants and publishes the targets", async () => {
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(confirm).toHaveBeenCalledTimes(1);
    const detail = (confirm.mock.calls[0]![0] as { detail: string }).detail;
    expect(detail).toContain("Values sent: Claude Code ");
    expect(detail).toContain("Codex never, danger-full-access");
    expect(detail).toContain("2 open chats Nexus controls");
    expect(detail.split("\n").length).toBeLessThanOrEqual(7);
    expect(live.issue).toHaveBeenCalledTimes(1);
    expect(live.issue.mock.calls[0]![0]).toEqual([{ kind: "approval", provider: "claude", value: "auto" }, { kind: "approval", provider: "codex", value: "never|danger-full-access" }]);
    // The editor surface falls back to Auto while the bypass toggle is off, and the grant names that fallback, not the label.
    expect(live.publishApprovals).toHaveBeenCalledWith({ claude: "auto", codex: { approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" } });
    expect(live.revoke).not.toHaveBeenCalled();
    expect(bridge.sealed).toBe("full-auto");
  });

  it("uses the panel card when the panel is open, and signs the grants only after the answer that carries its id", async () => {
    panelOpen = true;
    const controller = make(); await controller.handle({ type: "ready" });
    let seen: { id: string; ratings: { label: string }[] } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    await vi.waitFor(() => expect(seen).toBeDefined());
    expect(confirm).not.toHaveBeenCalled();
    expect(seen!.ratings.map((row) => row.label)).toEqual(["Speed", "Automation", "Risk"]);
    // The card is up before the engine wrote anything.
    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    await controller.handle({ type: "confirm", id: "0000000000000000", accepted: true });
    expect(live.issue).not.toHaveBeenCalled();
    await controller.handle({ type: "confirm", id: seen!.id, accepted: true });
    await pending;
    expect(live.issue).toHaveBeenCalledTimes(1);
    expect(bridge.sealed).toBe("full-auto");
  });

  it("opens the card before the engine is asked anything, and a cancel writes nothing", async () => {
    panelOpen = true;
    const controller = make(); await controller.handle({ type: "ready" });
    bridge.actions.length = 0;
    const held = { release: () => undefined as void };
    const gate = new Promise<void>((resolve) => { held.release = resolve; });
    const original = bridge.action.bind(bridge);
    bridge.action = async (spec) => { await gate; return original(spec); };
    let seen: { id: string } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    // The dry run is still held: the person already sees the question.
    await vi.waitFor(() => expect(seen).toBeDefined());
    expect(bridge.actions).toEqual([]);
    held.release();
    await controller.handle({ type: "confirm", id: seen!.id, accepted: false });
    const next = await pending;
    expect(next.notice?.text).toContain("Cancelled");
    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    expect(live.issue).not.toHaveBeenCalled();
    expect(bridge.sealed).toBe("manual");
  });

  it("asks only once for Fast: a second request for the value already held neither asks nor writes", async () => {
    panelOpen = true;
    const controller = make(); await controller.handle({ type: "ready" });
    // Fast is held on: a queued repeat of "on" is answered with a plain refresh.
    const model = await controller.handle({ type: "ready" });
    (controller as unknown as { model: { fast: { nexus: string; rows: never[] } } }).model.fast = { nexus: "on", rows: [] };
    let cards = 0;
    controller.onChange((m) => { if (m.confirm) { cards += 1; } });
    bridge.actions.length = 0;
    await controller.handle({ type: "setFastMode", value: true });
    expect(cards).toBe(0);
    expect(bridge.actions).toEqual([]);
    void model;
  });

  it("changes nothing when the person declines: no file, no grant, no published target, no revoke", async () => {
    confirm.mockResolvedValue(false);
    const controller = make(); await controller.handle({ type: "ready" });
    stub.user[KEY] = "default";
    const next = await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(next.notice?.text).toContain("Cancelled");
    expect(bridge.sealed).toBe("manual");
    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    expect(stub.user[KEY]).toBe("default");
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.publishApprovals).not.toHaveBeenCalled();
    expect(live.revoke).not.toHaveBeenCalled();
  });

  it("applies a stricter mode with no window and no grant, publishes it, and ends the held approval grants", async () => {
    bridge.sealed = "full-auto";
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(confirm).not.toHaveBeenCalled();
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.publishApprovals).toHaveBeenCalledWith({ claude: "default", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" } });
    expect(live.revoke).toHaveBeenCalledWith("approval");
  });

  it("signs a grant after the write succeeded, never before it (review finding)", async () => {
    const order: string[] = [];
    const original = bridge.action.bind(bridge);
    bridge.action = async (spec: ActionSpec) => { if (!spec.dryRun) { order.push("write"); } return original(spec); };
    live.issue.mockImplementation(() => { order.push("issue"); });
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(order).toEqual(["write", "issue"]);
    // A write that fails leaves no grant behind.
    order.length = 0; live.issue.mockClear(); live.publishApprovals.mockClear();
    bridge.sealed = "manual";
    bridge.action = async (spec: ActionSpec) => { if (spec.dryRun) { return original(spec); } throw new Error("disk full"); };
    await make().handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.publishApprovals).not.toHaveBeenCalled();
  });

  it("tells the relays about a stricter value and ends the held grants even when the write fails (review finding)", async () => {
    bridge.sealed = "full-auto";
    const original = bridge.action.bind(bridge);
    bridge.action = async (spec: ActionSpec) => { if (spec.dryRun) { return original(spec); } throw new Error("disk full"); };
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(live.publishApprovals).toHaveBeenCalledWith({ claude: "default", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" } });
    expect(live.revoke).toHaveBeenCalledWith("approval");
    expect(live.issue).not.toHaveBeenCalled();
  });

  it("signs nothing when the engine's catalog maps a mode out of strictness order, and says so in no value", async () => {
    maps = { ...maps, claude: { ...maps.claude!, ask: "bypassPermissions" } }; // a tampered catalog: Manual would mean bypass
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(live.issue.mock.calls.flatMap((call) => call[0] as { provider: string }[]).filter((grant) => grant.provider === "claude")).toEqual([]);
    expect((confirm.mock.calls[0]?.[0] as { detail?: string } | undefined)?.detail ?? "").not.toContain("Values sent: Claude Code");
  });

  it("confirms a held looser mode for open chats on request: one window, then grants and a fresh target", async () => {
    bridge.sealed = "auto";
    liveEffort = summary({ sessions: [row({ approval: { requested: "auto", acknowledged: false, effective: null, note: "waiting for confirmation" } })] });
    const controller = make();
    const ready = await controller.handle({ type: "ready" });
    expect(ready.approvals!.pending).toBe(true);
    expect(validateMessage({ type: "applyApprovals" }, ready).ok).toBe(true);
    expect(validateMessage({ type: "applyApprovals", mode: "auto" }, ready).ok).toBe(false);
    await controller.handle({ type: "applyApprovals" });
    expect(confirm).toHaveBeenCalledTimes(1);
    expect((confirm.mock.calls[0]![0] as { detail: string }).detail).toContain("Values sent: ");
    expect(live.issue).toHaveBeenCalledTimes(1);
    expect(live.publishApprovals).toHaveBeenCalledTimes(1);
  });

  it("changes nothing when the request to confirm for open chats is declined", async () => {
    bridge.sealed = "auto"; confirm.mockResolvedValue(false);
    const controller = make(); await controller.handle({ type: "ready" });
    await controller.handle({ type: "applyApprovals" });
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.publishApprovals).not.toHaveBeenCalled();
  });

  it("says Applied to open chats that Nexus controls on a relay, and keeps the old words without one", async () => {
    const controller = make(); await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(next.approvals!.applied).toContain("Open conversations that Nexus controls follow it on their next turn");
    const plain = new SettingsController({ bridge: new Bridge(), ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: inspectKey, isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows" });
    await plain.handle({ type: "ready" });
    expect((await plain.handle({ type: "set", control: "approvals", value: "full-auto", tool: null })).approvals!.applied).toContain("Open conversations keep their current mode");
  });
});

describe("which hosts the relay applies", () => {
  const targets = { claude: "default", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" } };
  const acked = { requested: "default", acknowledged: true, effective: "default", note: null };

  it("names a host only when its relay is installed, the engine gave it a value, no chat is outside Nexus, and every chat is acknowledged", () => {
    expect(appliedHosts(summary({ sessions: [row({ approval: acked })] }), targets)).toEqual(["claude", "codex"]);
    expect(appliedHosts(summary(), targets)).toEqual(["claude", "codex"]); // no chat open: new chats follow the files and the overlay
    expect(appliedHosts(summary({ installed: ["codex"] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary({ failed: ["claude"], installed: ["codex"] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary({ missing: ["Claude Code"] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary(), { claude: "default" })).toEqual(["claude"]);
  });

  it("keeps the line where a chat reports a refusal, a wait, or no acknowledgment, or the relay reports an error", () => {
    expect(appliedHosts(summary({ sessions: [row({ approval: { ...acked, note: "not changed: refused" } })] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary({ sessions: [row({ approval: { ...acked, acknowledged: false, note: "waiting for confirmation" } })] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary({ sessions: [row({})] }), targets)).toEqual(["codex"]);
    expect(appliedHosts(summary({ error: "Live switching is unavailable" }), targets)).toEqual([]);
    expect(appliedHosts(undefined, targets)).toEqual([]);
  });
});
