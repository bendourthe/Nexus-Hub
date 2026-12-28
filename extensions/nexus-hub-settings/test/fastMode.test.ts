import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { type BridgeLike, SettingsController } from "../src/controller";
import { resolveFeatureStates } from "../src/featureState";
import { validateMessage } from "../src/messages";
import type { ActionDoc, ExplainData, ShowRecord, ShowReport } from "../src/types";
import { fastModeReason, fastView } from "../src/viewModel";
import { explains, layers, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

/** Fast mode: the engine owns the Nexus value, the vendor rows are shown beside it, and nothing is written silently. */

type Tool = "internal" | "claude" | "codex";

function fastRecord(tool: Tool, over: Partial<ShowRecord> = {}): ShowRecord {
  const base = structuredClone(showReport().records.find((row) => row.control === "git_guardrails")!);
  return { ...base, control: "fast", tool, value: null, state: "tool-default", layer: null, layer_value: null, fix: null, detail: null, caveats: [], native: null, writes: [`${tool}.fast`], removable_override: null, ...over };
}

function report(records: ShowRecord[]): ShowReport {
  const base = showReport();
  return { ...base, tools: { ...base.tools, claude: { ...base.tools.claude!, label: "Claude Code" }, codex: { ...base.tools.codex!, label: "Codex" } }, records: [...base.records.filter((row) => row.control !== "fast"), ...records] };
}

function fastExplain(): ExplainData {
  const data = structuredClone(explains().git_guardrails!);
  data.control = { id: "fast", label: "Fast mode", values: ["on", "off"], per_tool: false, never_written: [] };
  data.writes = data.writes.map((write) => ({ ...write, id: "internal.fast", weakens_safety: false, weakening_values: [], override_layers: [] }));
  return data;
}

const outcome = (over: Partial<ActionDoc> = {}, exitCode = 0): ActionOutcome => ({
  exitCode, message: "", doc: { schema_version: 1, action: "set", exit_code: exitCode, confirmation: { required: false, kind: null }, results: [], editor_writes: [], ...over },
});

describe("fastView", () => {
  it("reads an unset vendor key as off and shows both values when they differ", () => {
    const view = fastView(report([fastRecord("internal", { value: "on" }), fastRecord("claude"), fastRecord("codex", { value: "on", state: "in-effect" })]), undefined);
    expect(view.nexus).toBe("on");
    expect(view.rows.map((row) => [row.host, row.vendor, row.differs])).toEqual([["claude", "off", true], ["codex", "on", false]]);
    expect(view.rows[0]!.note).toContain("Fast is off in its own setting; the Nexus switch is on");
  });

  it("reports Fast set outside Nexus when the vendor is on and Nexus holds no value", () => {
    const view = fastView(report([fastRecord("codex", { value: "on", state: "in-effect", caveats: ["Fast mode is on in service_tier, and Nexus-Hub holds no Fast value, so it was set outside Nexus-Hub."] })]), undefined);
    expect(view.nexus).toBeNull();
    expect(view.rows[0]).toMatchObject({ vendor: "on", outside: true, differs: false });
  });

  it("does not offer to overwrite a file it cannot read or a value it does not write", () => {
    const view = fastView(report([fastRecord("internal", { value: "off" }), fastRecord("claude", { state: "cannot-detect", detail: "broken json" }), fastRecord("codex", { value: "flex-tier", state: "in-effect" })]), undefined);
    expect(view.rows[0]).toMatchObject({ vendor: null, differs: false });
    expect(view.rows[1]).toMatchObject({ vendor: "other", differs: false });
    expect(view.rows[0]!.note).toContain("nothing is written");
  });

  it("leaves out a tool that is not installed", () => {
    expect(fastView(report([fastRecord("claude", { state: "tool-not-installed" })]), undefined).rows).toEqual([]);
  });
});

describe("Fast feature paths", () => {
  const inputs = (model: string | null, relay = false) => ({
    editor: "Visual Studio Code", commands: [], extensions: { claude: { id: "anthropic.claude-code", version: "2.1.352", keys: [], commands: [] }, codex: { id: "openai.chatgpt", version: "26.1", keys: [], commands: [] } },
    ...(relay ? { relay: { claude: { installed: true, connected: 0 } } } : {}),
    show: [{ control: "fast", tool: "claude", state: "tool-default" }, { control: "fast", tool: "codex", state: "tool-default" }, ...(model ? [{ control: "model", tool: "claude", state: "in-effect", value: model }] : [])],
  });

  it("documents next-session paths from the vendor keys", () => {
    const states = resolveFeatureStates(inputs("claude-opus-5-5"));
    expect(states.fast.claude!.headline).toBe("next-session");
    expect(states.fast.claude!.paths[0]).toMatchObject({ source: "documented", timing: "next-session" });
    expect(states.fast.codex!.paths[0]!.reason).toContain("service_tier");
  });

  it("uses the relay for a model whose settings file alone does not turn Fast on", () => {
    const states = resolveFeatureStates(inputs("claude-fable-5-2", true));
    expect(states.fast.claude!.paths.find((path) => path.source === "documented")).toMatchObject({ timing: "manual", reason: "On the configured model the fastMode setting alone has no effect." });
    expect(states.fast.claude!.paths.find((path) => path.source === "relay")).toMatchObject({ timing: "next-session", reason: "The Nexus relay sends /fast to Claude Code sessions on this model." });
  });

  it("never asks the person for a manual step, and gives one short reason when Fast has no path", () => {
    for (const model of ["claude-fable-5-2", "claude-opus-5-5"]) {
      const states = resolveFeatureStates(inputs(model, true));
      const reasons = [states.effort, states.fast, states.tab].flatMap((group) => Object.values(group ?? {})).flatMap((value) => value!.paths.map((path) => path.reason));
      expect(reasons.filter((reason) => /type \/fast|needs a listed build|^Move |[Cc]hoose (the|it) /.test(reason))).toEqual([]);
    }
    const none = resolveFeatureStates({ ...inputs("claude-opus-5-5"), show: [] });
    expect(fastModeReason({ ...none, fast: { claude: { headline: "unavailable", paths: [{ source: "none", timing: "unavailable", reason: "A long technical reason." }] } } } as never)).toBe("Not available here.");
  });

  it("offers no documented path when the engine has no row for the tool", () => {
    const states = resolveFeatureStates({ ...inputs("claude-opus-5-5"), show: [] });
    expect(states.fast.claude!.paths.some((path) => path.source === "documented")).toBe(false);
  });
});

describe("Fast mode through the engine", () => {
  class Bridge implements BridgeLike {
    records: ShowRecord[] = [fastRecord("internal"), fastRecord("claude"), fastRecord("codex")];
    actions: ActionSpec[] = [];
    handler: (spec: ActionSpec) => ActionOutcome = () => outcome();
    async show(): Promise<ShowReport> { return report(structuredClone(this.records)); }
    async explain(control: string): Promise<ExplainData> { return control === "fast" ? fastExplain() : structuredClone(explains()[control]!); }
    async action(spec: ActionSpec): Promise<ActionOutcome> { this.actions.push(spec); return this.handler(spec); }
    async recordEditorWrite(): Promise<void> {}
    describe(): string { return "nexus-hub settings"; }
  }

  let bridge: Bridge;
  let confirm: ReturnType<typeof vi.fn>;
  let derived: boolean[];
  let session: { fastMode: boolean | null; fastRevision: string; codexTabs: boolean };

  const make = (extra: Partial<ConstructorParameters<typeof SettingsController>[0]> = {}): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never },
    inspect: (key) => layers(key), isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
    sessionDefaults: () => ({ ...session }),
    setFastMode: async (value) => { derived.push(value); session = { ...session, fastMode: value }; },
    ...extra,
  });
  const liveControl = () => ({ issue: vi.fn(), revoke: vi.fn(), publishApprovals: vi.fn(), dispose: vi.fn() });

  /** The engine's `set`: a dry run plans a write, a real run saves the Nexus value in the report. */
  function engine(cost: boolean): void {
    bridge.handler = (spec) => {
      const value = spec.value as "on" | "off";
      const results = [{ tool: "claude", write: "claude.fast_mode", file: "~/.claude/settings.json", key_path: ["fastMode"], status: spec.dryRun ? "would-write" : "written", detail: "", new: { present: true, value: value === "on" } }];
      if (!spec.dryRun) { bridge.records = [fastRecord("internal", { value, state: "in-effect" }), fastRecord("claude", { value, state: "in-effect" }), fastRecord("codex")]; }
      return outcome({ control: "fast", value, confirmation: { required: cost && value === "on", kind: null, ...(cost && value === "on" ? { cost: true } : {}) }, results });
    };
  }

  beforeEach(() => {
    stub.reset();
    bridge = new Bridge();
    confirm = vi.fn(async () => true);
    derived = [];
    session = { fastMode: null, fastRevision: "", codexTabs: true };
  });

  it("asks a person before turning Fast on, with the cost sentence, then sends the confirmation token", async () => {
    engine(true);
    const controller = make();
    await controller.handle({ type: "ready" });
    const model = await controller.handle({ type: "setFastMode", value: true });

    expect(confirm).toHaveBeenCalledTimes(1);
    expect((confirm.mock.calls[0]![0] as { detail: string }).detail).toContain("Costs more");
    const written = bridge.actions.find((spec) => !spec.dryRun)!;
    expect(written).toMatchObject({ action: "set", control: "fast", value: "on", token: { action: "set", control: "fast", value: "on", tool: null } });
    expect(model.notice?.text).toContain("Fast mode saved.");
    expect(model.notice?.text).toContain("Saved for: ");
  });

  it("writes nothing when the person declines", async () => {
    engine(true);
    confirm.mockResolvedValue(false);
    const controller = make();
    await controller.handle({ type: "ready" });
    const model = await controller.handle({ type: "setFastMode", value: true });

    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    expect(model.notice?.text).toContain("Cancelled");
    expect(derived).toEqual([]);
  });

  it("turns Fast off without a confirmation and derives the session default from the engine value", async () => {
    engine(true);
    const controller = make();
    await controller.handle({ type: "ready" });
    const model = await controller.handle({ type: "setFastMode", value: false });

    expect(confirm).not.toHaveBeenCalled();
    expect(bridge.actions.find((spec) => !spec.dryRun)!.token).toBeUndefined();
    expect(derived).toEqual([false]);
    expect(model.sessionDefaults?.fastMode).toBe(false);
  });

  it("derives the session default only from a value the engine holds", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    expect(derived).toEqual([]);

    bridge.records = [fastRecord("internal", { value: "on", state: "in-effect" }), fastRecord("claude"), fastRecord("codex")];
    const model = await controller.refresh();
    expect(derived).toEqual([true]);
    expect(model.sessionDefaults?.fastMode).toBe(true);
  });

  it("leaves a vendor value alone on load", async () => {
    bridge.records = [fastRecord("internal", { value: "off", state: "in-effect" }), fastRecord("claude"), fastRecord("codex", { value: "on", state: "in-effect" })];
    engine(false);
    const controller = make();
    const model = await controller.handle({ type: "ready" });

    expect(model.fast!.rows.find((row) => row.host === "codex")).toMatchObject({ differs: true, vendor: "on" });
    expect(bridge.actions).toEqual([]);
  });

  it("signs a Fast grant only after the panel card is answered with its own one-time id, naming the open chats", async () => {
    engine(true);
    const live = liveControl(); const panelConfirm = vi.fn(() => true);
    const controller = make({ liveControl: () => live, panelConfirm });
    await controller.handle({ type: "ready" });
    let seen: { id: string; ratings: { label: string }[] } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "setFastMode", value: true });
    await vi.waitFor(() => expect(seen).toBeDefined());
    // The owner chose the panel card over the host window (2026-12-19); the host window is not shown while the panel is open.
    expect(confirm).not.toHaveBeenCalled();
    expect(seen!.ratings.map((row) => row.label)).toEqual(["Speed", "Cost"]);
    // An answer with any other id is ignored: nothing is written or signed.
    await controller.handle({ type: "confirm", id: "0000000000000000", accepted: true });
    expect(live.issue).not.toHaveBeenCalled();
    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    await controller.handle({ type: "confirm", id: seen!.id, accepted: true });
    await pending;
    expect(live.issue).toHaveBeenCalledWith([{ kind: "fast", provider: "all", value: "on" }], "on");
    expect(bridge.actions.find((spec) => !spec.dryRun)).toMatchObject({ control: "fast", value: "on" });
  });

  it("signs nothing and writes nothing when the person declines the host window", async () => {
    engine(true); confirm.mockResolvedValue(false);
    const live = liveControl();
    const controller = make({ liveControl: () => live });
    await controller.handle({ type: "ready" });
    const model = await controller.handle({ type: "setFastMode", value: true });
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.revoke).not.toHaveBeenCalled();
    expect(bridge.actions.every((spec) => spec.dryRun === true)).toBe(true);
    expect(derived).toEqual([]);
    expect(model.notice?.text).toContain("Cancelled");
  });

  it("turns Fast off with no window and no grant, and ends the Fast grants still held", async () => {
    engine(true);
    const live = liveControl();
    const controller = make({ liveControl: () => live });
    await controller.handle({ type: "ready" });
    await controller.handle({ type: "setFastMode", value: false });
    expect(confirm).not.toHaveBeenCalled();
    expect(live.issue).not.toHaveBeenCalled();
    expect(live.revoke).toHaveBeenCalledWith("fast");
  });

  it("disables the switch with the engine's reason when the engine is unavailable", async () => {
    bridge.show = async () => { throw new Error("no engine"); };
    const controller = make();
    const model = await controller.handle({ type: "ready" });
    expect(model.status).toBe("error");
    expect(model.fast).toBeUndefined();
  });
});

describe("Fast messages", () => {
  const model = (nexus: "on" | "off" | null, readOnly = false) => ({ readOnly, fast: { nexus, rows: [] }, controls: [] }) as never;

  it("has no message that applies a value to open chats by itself", () => {
    expect(validateMessage({ type: "applyFast" }, model("on")).ok).toBe(false);
    expect(validateMessage({ type: "applyApprovals" }, model("on")).ok).toBe(false);
  });

  it("keeps setFastMode a boolean", () => {
    expect(validateMessage({ type: "setFastMode", value: true }, model("off")).ok).toBe(true);
    expect(validateMessage({ type: "setFastMode", value: "on" }, model("off")).ok).toBe(false);
  });
});
