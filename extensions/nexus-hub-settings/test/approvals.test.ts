// @vitest-environment happy-dom
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { BridgeLike, SettingsController } from "../src/controller";
import { validateMessage } from "../src/messages";
import { summarize } from "../src/statusBar";
import type { ActionDoc, ExplainData, ShowReport } from "../src/types";
import { resolveFeatureStates } from "../src/featureState";
import { APPROVAL_LINE_MAX, APPROVAL_OBSERVATIONS, ViewModel, approvalRows, approvalsConfirmText, approvalsConfirmView, approvalsView, buildModel } from "../src/viewModel";
import { approvalsReport, explains, layers, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

const require = createRequire(import.meta.url);
const panelModule = require("../media/panel.js") as {
  createPanel(doc: Document, post: (m: unknown) => void): { render(m: ViewModel): void };
};

function report(kind: "auto" | "fallback" | null = "auto"): ShowReport {
  const base = showReport();
  return kind ? { ...base, approvals: approvalsReport(kind) } : base;
}

function model(kind: "auto" | "fallback" | null = "auto", over: Partial<ViewModel> = {}): ViewModel {
  const built = buildModel({ report: report(kind), explains: explains(), inspect: (key) => layers(key), trusted: true, profile: "Default" });
  return Object.assign(built, over);
}

describe("approvals view model", () => {
  it("is absent when the engine does not report approvals (an older engine)", () => {
    expect(approvalsView(report(null))).toBeNull();
    expect(model(null).approvals).toBeNull();
  });

  it("offers Manual, Auto and Fully automated with an outcome and per-tool lines", () => {
    const view = approvalsView(report("auto"))!;
    expect(view.options.map((o) => [o.value, o.label, o.weakens])).toEqual([["manual", "Manual", false], ["auto", "Auto", true], ["full-auto", "Fully automated", true]]);
    expect(view.options.every((o) => o.outcome.length > 0)).toBe(true);
    expect(view.options[2]!.outcome).toContain("only Claude Code has it today");
    const claude = view.options[1]!.toolLines.find((line) => line.startsWith("Claude Code"));
    expect(claude).toBeTruthy();
    expect(view.options.some((o) => o.toolLines.some((line) => line.includes("not set by Nexus Hub")))).toBe(true);
  });

  it("reads a sealed Auto whose host tools were never set", () => {
    const view = approvalsView(report("auto"))!;
    expect([view.value, view.fallback, view.hostToolsMatch, view.derivedPosture]).toEqual(["auto", false, false, "auto"]);
    expect(view.text).toBe("Auto (host tools not yet set)");
  });

  it("reads an absent or invalid file as Manual with its reason", () => {
    const view = approvalsView(report("fallback"))!;
    expect([view.value, view.fallback, view.reason, view.text]).toEqual(["manual", true, "absent", "Manual (absent)"]);
  });

  it("flags Fully automated that runs as Auto for lack of a guard", () => {
    const base = report("auto");
    base.approvals = { ...base.approvals!, value: "auto", requested: "full-auto", reason: "no-guard", source: "sealed" };
    expect(approvalsView(base)!.guardMissing).toBe(true);
  });

  it("builds a short confirmation: the mode, the stops on one line, and the tools to set by hand", () => {
    const view = approvalsView(report("auto"))!;
    const text = approvalsConfirmText(view, "full-auto");
    expect(text.startsWith("Fully automated: ")).toBe(true);
    expect(text).toContain("Still stops: the re-push limit (3), the deletion rule");
    expect(text).toContain("Not set by Nexus Hub: ");
    expect(text).not.toContain("yourself");
    // The owner found the long list unreadable: a handful of lines, no nested lists.
    expect(text.split("\n").length).toBeLessThanOrEqual(6);
    expect(text).not.toContain("  - ");
  });

  it("adds the mode to the status tooltip", () => {
    const tooltip = summarize(model("auto"), "nexusHubSettings.open").tooltip;
    expect(tooltip).toContain("**Approvals** Auto \\(host tools not yet set\\)");
    expect(summarize(model(null), "nexusHubSettings.open").tooltip).not.toContain("Approvals");
  });
});

describe("approval rows", () => {
  const extension = (id: string, keys: string[] = [], commands: string[] = []) => ({ id, version: "1", keys, commands });
  const installed = [{ control: "posture", tool: "claude", state: "in-effect" }, { control: "posture", tool: "codex", state: "tool-default" }];
  const states = (editor: string, extensions: Record<string, unknown>, show: unknown[] = installed) => resolveFeatureStates({ editor, commands: ["chatgpt.newCodexPanel"], extensions, show });
  const everyone = { claude: extension("anthropic.claude-code", ["claudeCode.initialPermissionMode"]), codex: extension("openai.chatgpt", [], ["chatgpt.newCodexPanel"]), antigravity: extension("google.google-antigravity") };

  it.each([["manual", "Manual"], ["auto", "Auto"], ["full-auto", "Fully automated"]] as const)("shows at most one short line per host for the %s mode", (value) => {
    const base = report("auto");
    base.approvals = { ...base.approvals!, value, requested: value };
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "claude" && row.surface === "cli" ? { ...row, value: base.approvals!.tools![value]!.find((c) => c.tool === "claude" && c.surface === "cli")!.effective } : row));
    const rows = approvalRows(base, states("Visual Studio Code", everyone));
    expect(rows.map((row) => row.host)).toEqual(["claude", "codex", "antigravity"]);
    for (const row of rows) {
      expect(row.line.length).toBeGreaterThan(0);
      expect(row.line.length).toBeLessThanOrEqual(APPROVAL_LINE_MAX);
      expect(row.line).not.toContain("\n");
    }
    expect(rows.find((row) => row.host === "claude")!.line).toBe("Claude Code: open chats keep their mode; start a new chat.");
  });

  it("names Custom (config.toml) in the Codex line", () => {
    const codex = approvalRows(report("auto"), states("Visual Studio Code", everyone)).find((row) => row.host === "codex")!;
    expect(codex.line).toBe("Codex: select Custom (config.toml) in Codex once.");
  });

  it("reads set the mode in Antigravity itself without inventing a place, and has no row for an absent extension", () => {
    const rows = approvalRows(report("auto"), states("Antigravity IDE", { antigravity: extension("google.google-antigravity") }, []));
    expect(rows.map((row) => row.host)).toEqual(["antigravity"]);
    expect(rows[0]!.line).toBe("Antigravity: set the mode in Antigravity itself.");
    expect(approvalRows(report("auto"), states("Visual Studio Code", {}, []))).toEqual([]);
    expect(approvalRows(report("auto"), undefined)).toEqual([]);
  });

  it("shows no row for a host the relay applies", () => {
    const rows = approvalRows(report("auto"), states("Visual Studio Code", everyone), ["claude", "codex"]);
    expect(rows.map((row) => row.host)).toEqual(["antigravity"]);
  });

  it("never reads observed without a recorded observation", () => {
    expect(Object.keys(APPROVAL_OBSERVATIONS)).toEqual([]);
    for (const row of approvalRows(report("auto"), states("Visual Studio Code", everyone))) {
      expect(row.observed).toBeNull();
      expect(JSON.stringify(row)).not.toMatch(/observed":"/);
      expect(row.line).not.toMatch(/observed/i);
    }
  });

  it("shows no line for a tool that is not installed or cannot be set", () => {
    const base = report("auto");
    expect(approvalRows(base, states("Visual Studio Code", everyone)).find((row) => row.host === "codex")).toBeDefined();
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "codex" ? { ...row, state: "tool-not-installed" as const } : row));
    expect(approvalRows(base, states("Visual Studio Code", everyone)).find((row) => row.host === "codex")).toBeUndefined();
  });
});

describe("approval row text follows the file", () => {
  const states = () => resolveFeatureStates({ editor: "Visual Studio Code", commands: [], extensions: { claude: { id: "anthropic.claude-code", version: "1", keys: ["claudeCode.initialPermissionMode"], commands: [] } }, show: [{ control: "posture", tool: "claude", state: "in-effect" }] });
  const claudeRow = (patch: Partial<ShowReport["records"][number]>): string | undefined => {
    const base = report("auto");
    const effective = base.approvals!.tools!.auto!.find((c) => c.tool === "claude" && c.surface === "cli")!.effective;
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "claude" && row.surface === "cli" ? { ...row, state: "in-effect" as const, value: effective, layer: null, ...patch } : row));
    return approvalRows(base, states()).find((row) => row.host === "claude")?.line;
  };

  it("shows the plain step when the file holds the selected mode", () => {
    expect(claudeRow({})).toBe("Claude Code: open chats keep their mode; start a new chat.");
  });

  it("says the file holds another value", () => {
    expect(claudeRow({ value: "accept-edits" })).toContain("the file holds accept-edits");
  });

  it("says the file could not be read", () => {
    expect(claudeRow({ state: "cannot-detect", value: null })).toBe("Claude Code: the file could not be read.");
  });

  it("names the layer that overrides what was written", () => {
    expect(claudeRow({ state: "overridden-by", layer: "managed settings", value: "manual" })).toBe("Claude Code: overridden by managed settings.");
  });

  it("shows no line for a tool that is not installed or cannot be set", () => {
    expect(claudeRow({ state: "tool-not-installed", value: null })).toBeUndefined();
    expect(claudeRow({ state: "not-settable", value: null })).toBeUndefined();
  });
});

describe("approvals messages", () => {
  it("accepts a set for a known mode with no tool", () => {
    const result = validateMessage({ type: "set", control: "approvals", value: "auto", tool: null }, model());
    expect(result).toEqual({ ok: true, message: { type: "set", control: "approvals", value: "auto", tool: null } });
  });

  it.each([
    [{ type: "set", control: "approvals", value: "yolo", tool: null }],
    [{ type: "set", control: "approvals", value: "auto", tool: "claude" }],
    [{ type: "set", control: "approvals", tool: null }],
    [{ type: "set", control: "approvals", value: 3, tool: null }],
  ])("rejects %j", (raw) => {
    expect(validateMessage(raw, model()).ok).toBe(false);
  });

  it("rejects a set when the engine does not report approvals or the panel is read-only", () => {
    expect(validateMessage({ type: "set", control: "approvals", value: "auto", tool: null }, model(null)).ok).toBe(false);
    expect(validateMessage({ type: "set", control: "approvals", value: "auto", tool: null }, model("auto", { readOnly: true })).ok).toBe(false);
  });
});

describe("approvals panel section", () => {
  let posted: Record<string, unknown>[];
  let app: HTMLElement;
  let panel: ReturnType<typeof panelModule.createPanel>;

  beforeEach(() => {
    document.body.innerHTML = '<main id="app" data-logo="x"></main><div id="live-status"></div><div id="live-alert"></div>';
    app = document.getElementById("app")!;
    posted = [];
    panel = panelModule.createPanel(document, (m) => void posted.push(m as Record<string, unknown>));
  });
  const radio = (value: string): HTMLButtonElement => app.querySelector<HTMLButtonElement>(`[data-setting='approvals'][data-value='${value}']`)!;

  it("is not drawn without approvals", () => {
    panel.render(model(null));
    expect(app.querySelector("#approvals-title")).toBeNull();
  });

  it("shows three options above the guardrails and marks the sealed mode", () => {
    panel.render(model("auto"));
    const heading = app.querySelector("#approvals-title")!;
    expect(heading.textContent).toBe("Approval mode");
    expect(heading.compareDocumentPosition(app.querySelector("#guardrails-title")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect([...app.querySelectorAll("[data-setting='approvals']")].map((n) => n.getAttribute("aria-checked"))).toEqual(["false", "true", "false"]);
    expect(app.querySelector("#approvals-status")).toBeNull();
  });

  it("posts one allowlisted set message when an option is chosen", () => {
    panel.render(model("auto"));
    radio("full-auto").click();
    expect(posted).toEqual([{ type: "set", control: "approvals", value: "full-auto", tool: null }]);
  });

  it("offers no selected option in the Manual fallback and says nothing about how to confirm it", () => {
    panel.render(model("fallback"));
    expect(app.textContent).not.toContain("Acting as Manual");
    expect([...app.querySelectorAll("[data-setting='approvals']")].every((n) => n.getAttribute("aria-checked") === "false")).toBe(true);
    radio("manual").click();
    expect(posted[0]).toEqual({ type: "set", control: "approvals", value: "manual", tool: null });
  });

  it("offers Apply to host tools while the host posture differs", () => {
    panel.render(model("auto"));
    const apply = [...app.querySelectorAll("button")].find((b) => b.textContent === "Apply to host tools")!;
    apply.click();
    expect(posted).toEqual([{ type: "set", control: "approvals", value: "auto", tool: null }]);
  });

  it("keeps options keyboard reachable and ignores clicks in a read-only panel", () => {
    panel.render(model("auto", { readOnly: true }));
    radio("manual").click();
    expect(posted).toEqual([]);
    expect([...app.querySelectorAll("[data-setting='approvals']")].some((n) => n.getAttribute("tabindex") === "0")).toBe(true);
  });

  it("draws text only, never markup from engine data", () => {
    const hostile = model("auto");
    hostile.approvals!.options[0]!.outcome = "<img src=x onerror=alert(1)>";
    panel.render(hostile);
    expect(app.querySelector(".approval-outcome")!.textContent).toBe("<img src=x onerror=alert(1)>");
    expect(app.querySelector(".approval-outcome img")).toBeNull();
  });
});

class Bridge implements BridgeLike {
  actions: ActionSpec[] = [];
  report: ShowReport = report("auto");
  /** When set, show() waits for it: a background re-read that is still running. */
  gate: Promise<void> | null = null;
  calls: string[] = [];
  async show(): Promise<ShowReport> { this.calls.push("show"); if (this.gate) { await this.gate; } return structuredClone(this.report); }
  async explain(control: string): Promise<ExplainData> { return structuredClone(explains()[control] as ExplainData); }
  async action(spec: ActionSpec): Promise<ActionOutcome> {
    this.actions.push(spec);
    this.calls.push(spec.dryRun ? "dry" : "write");
    const doc: ActionDoc = {
      schema_version: 1, action: "set", control: "approvals", value: spec.value, exit_code: 0,
      confirmation: { required: spec.value !== "manual", kind: null },
      results: [{ tool: "internal", write: "internal.approval_mode", file: "~/.nexus-hub/approvals.json", key_path: ["mode"], status: spec.dryRun ? "would-write" : "written", detail: "", new: { present: true, value: spec.value } }],
      editor_writes: [],
    };
    return { exitCode: 0, message: "", doc };
  }
  async recordEditorWrite(): Promise<void> {}
  describe(): string { return "python nexus_hub_cli.py settings show --json"; }
}

describe("approvals confirmation card", () => {
  const confirmFor = (value: "manual" | "auto" | "full-auto") => approvalsConfirmView(value);

  it("gives every mode a title, one short line and Speed, Automation and Risk rows", () => {
    for (const [value, title] of [["manual", "Switch to Manual"], ["auto", "Switch to Auto"], ["full-auto", "Switch to Fully automated"]] as const) {
      const confirm = confirmFor(value);
      expect(confirm.title).toBe(title);
      expect(confirm.confirmLabel).toBe("Apply");
      expect(confirm.summary.split(/\s+/).length).toBeLessThanOrEqual(7);
      expect(confirm.ratings.map((row) => row.label)).toEqual(["Speed", "Automation", "Risk"]);
      for (const row of confirm.ratings) { expect(row.note.split(/\s+/).length).toBeLessThanOrEqual(6); }
    }
  });

  it("rates a stricter mode lower for Automation and Risk and higher for nothing it does not earn", () => {
    const level = (value: "manual" | "auto" | "full-auto", label: string): number => confirmFor(value).ratings.find((row) => row.label === label)!.level;
    for (const label of ["Automation", "Risk"]) {
      expect(level("manual", label)).toBeLessThan(level("auto", label));
      expect(level("auto", label)).toBeLessThan(level("full-auto", label));
    }
    expect(confirmFor("full-auto").ratings.find((row) => row.label === "Risk")).toMatchObject({ level: 5, better: "low", note: "Runs unasked." });
    expect(confirmFor("manual").ratings.find((row) => row.label === "Risk")).toMatchObject({ level: 1, better: "low" });
  });
});

describe("approvals controller flow", () => {
  let bridge: Bridge;
  let confirm: ReturnType<typeof vi.fn>;
  const make = (): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: (key) => layers(key),
    isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  });
  beforeEach(() => { stub.reset(); bridge = new Bridge(); confirm = vi.fn(async () => true); });

  it("asks for confirmation with the approvals text before writing a weaker mode, then writes with a token", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    const request = confirm.mock.calls[0]![0] as { detail: string };
    expect(request.detail).toContain("Still stops:");
    expect(request.detail).toContain("Fully automated: ");
    expect(bridge.actions.map((a) => [a.dryRun ?? false, a.token ? "token" : "none"])).toEqual([[true, "none"], [false, "token"]]);
    expect(next.notice?.text).toMatch(/^Approval mode saved\. Saved for: .+\.( Not changed: .+\.)?$/);
  });

  const panelController = (): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: (key) => layers(key), panelConfirm: () => true,
    isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  });

  it("asks inside the panel when it is open: nothing is written until the person accepts", async () => {
    const controller = panelController();
    await controller.handle({ type: "ready" });
    let seen: { id: string } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    await vi.waitFor(() => expect(seen).toBeDefined());
    expect(bridge.actions.map((a) => a.dryRun ?? false)).toEqual([true]);
    expect(confirm).not.toHaveBeenCalled();
    await controller.handle({ type: "confirm", id: "0000000000000000", accepted: true });
    expect(controller.current().confirm?.id).toBe(seen!.id);
    await controller.handle({ type: "confirm", id: seen!.id, accepted: true });
    const next = await pending;
    expect(bridge.actions.map((a) => [a.dryRun ?? false, a.token ? "token" : "none"])).toEqual([[true, "none"], [false, "token"]]);
    expect(next.confirm).toBeUndefined();
    expect(next.notice?.text).toMatch(/^Approval mode saved\. Saved for: .+\.( Not changed: .+\.)?$/);
  });

  it.each(["cancel", "dismiss"])("writes nothing when the panel confirmation ends by %s", async (how) => {
    const controller = panelController();
    await controller.handle({ type: "ready" });
    let seen: { id: string } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    await vi.waitFor(() => expect(seen).toBeDefined());
    if (how === "cancel") { await controller.handle({ type: "confirm", id: seen!.id, accepted: false }); } else { controller.cancelConfirm(); }
    const next = await pending;
    expect(bridge.actions.map((a) => a.dryRun ?? false)).toEqual([true]);
    expect(next.notice?.text).toBe("Cancelled. Nothing was written.");
  });

  it("writes nothing when the confirmation is declined", async () => {
    confirm = vi.fn(async () => false);
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(bridge.actions.every((a) => a.dryRun === true)).toBe(true);
    expect(next.notice?.text).toContain("Cancelled");
  });

  it("shows the window for Manual in the panel, takes one click, and sends no token", async () => {
    const controller = panelController();
    await controller.handle({ type: "ready" });
    let seen: { id: string; title: string } | undefined;
    controller.onChange((m) => { if (m.confirm && !seen) { seen = m.confirm; } });
    const pending = controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    await vi.waitFor(() => expect(seen).toBeDefined());
    expect(seen!.title).toBe("Switch to Manual");
    expect(bridge.actions.map((a) => a.dryRun ?? false)).toEqual([true]);
    await controller.handle({ type: "confirm", id: seen!.id, accepted: true });
    await pending;
    expect(bridge.actions.at(-1)!.token).toBeUndefined();
    expect(confirm).not.toHaveBeenCalled();
  });

  it("writes a stricter mode without a confirmation", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(confirm).not.toHaveBeenCalled();
    expect(bridge.actions.at(-1)!.token).toBeUndefined();
  });
});

describe("the card does not wait for background work", () => {
  let bridge: Bridge;
  const confirm = vi.fn(async () => true);
  const controller = (trusted = true): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: (key) => layers(key), panelConfirm: () => true,
    isTrusted: () => trusted, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  });
  const hold = (): (() => void) => { let open!: () => void; bridge.gate = new Promise<void>((resolve) => { open = resolve; }); return () => { bridge.gate = null; open(); }; };
  beforeEach(() => { stub.reset(); bridge = new Bridge(); confirm.mockClear(); });

  it("raises the card while a background refresh is still running, and writes only after the answer", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    bridge.actions = []; bridge.calls = [];
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls).toContain("show"));
    const pending = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(c.current().confirm?.title).toBe("Switch to Fully automated");
    expect(bridge.actions).toEqual([]);
    // The person answers while the refresh still runs: nothing is written yet, and the card stays until the job has asked its own questions.
    const id = c.current().confirm!.id;
    await c.handle({ type: "confirm", id, accepted: true });
    expect(bridge.actions).toEqual([]);
    release();
    await background;
    const next = await pending;
    expect(bridge.calls.filter((call) => call !== "show")).toEqual(["dry", "write"]);
    expect(bridge.actions.map((a) => a.token ? "token" : "none")).toEqual(["none", "token"]);
    expect(next.confirm).toBeUndefined();
  });

  it("keeps the open card when the background refresh finishes and rebuilds the model", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls.length).toBeGreaterThan(1));
    const pending = c.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    const id = c.current().confirm!.id;
    release();
    await background;
    expect(c.current().confirm?.id).toBe(id);
    c.cancelConfirm();
    expect((await pending).notice?.text).toBe("Cancelled. Nothing was written.");
    expect(bridge.actions.every((a) => a.dryRun === true)).toBe(true);
  });

  it("raises the card of a click made right after Cancel while the refresh still runs", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    bridge.actions = [];
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls.length).toBeGreaterThan(1));
    const first = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    await c.handle({ type: "confirm", id: c.current().confirm!.id, accepted: false });
    expect(c.current().confirm).toBeUndefined();
    const second = c.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(c.current().confirm?.title).toBe("Switch to Auto");
    expect(bridge.actions).toEqual([]);
    release();
    await background;
    await first;
    c.cancelConfirm();
    await second;
    expect(bridge.actions.every((a) => a.dryRun === true)).toBe(true);
  });

  it("answers the open card as declined when a second click replaces it", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    bridge.actions = [];
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls.length).toBeGreaterThan(1));
    const first = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    const firstId = c.current().confirm!.id;
    const second = c.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(c.current().confirm?.title).toBe("Switch to Manual");
    expect(c.current().confirm?.id).not.toBe(firstId);
    await c.handle({ type: "confirm", id: firstId, accepted: true });
    expect(c.current().confirm?.title).toBe("Switch to Manual");
    release();
    await background;
    expect((await first).notice?.text).toBe("Cancelled. Nothing was written.");
    await c.handle({ type: "confirm", id: c.current().confirm!.id, accepted: true });
    await second;
    expect(bridge.actions.filter((a) => a.dryRun !== true).map((a) => a.value)).toEqual(["manual"]);
  });

  it("makes the card say which mode it is about, also when a second click replaces the first card", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls.length).toBeGreaterThan(1));
    const first = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(c.current().confirm?.value).toBe("full-auto");
    const second = c.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(c.current().confirm?.value).toBe("manual");
    release();
    await background;
    expect(c.current().confirm?.value).toBe("manual");
    await first;
    c.cancelConfirm();
    await second;
  });

  it("raises no early card when the person may not change anything", async () => {
    const c = controller(false);
    await c.handle({ type: "ready" });
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls.length).toBeGreaterThan(1));
    const pending = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(c.current().confirm).toBeUndefined();
    release();
    await background;
    // The old path still asks once the job has its turn; it is not raised early.
    await vi.waitFor(() => expect(c.current().confirm).toBeDefined());
    c.cancelConfirm();
    await pending;
  });

  it("never lets a background effort reconciliation decline the card a person is looking at", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    // Drift: an installed tool no longer matches the saved effort, so the quiet refresh writes the effort itself (doSet "effort").
    const effort = bridge.report.records.filter((row) => row.control === "effort");
    bridge.report.records.push({ ...effort[0]!, tool: "internal", surface: "cli", state: "in-effect", value: "high", matches_default: true });
    Object.assign(effort.find((row) => row.tool === "codex")!, { state: "in-effect", value: "low", matches_default: false });
    bridge.actions = [];
    const release = hold();
    const background = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls).toContain("show"));
    const pending = c.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    const id = c.current().confirm!.id;
    release();
    await background;
    // The reconciliation ran its own effort write while the card stayed open and unanswered.
    expect(bridge.actions.some((a) => a.control === "effort" && a.dryRun !== true)).toBe(true);
    expect(c.current().confirm?.id).toBe(id);
    expect(bridge.actions.some((a) => a.control === "approvals")).toBe(false);
    await c.handle({ type: "confirm", id, accepted: true });
    await pending;
    expect(bridge.actions.filter((a) => a.control === "approvals" && a.dryRun !== true)).toHaveLength(1);
  });

  it("runs a person's choice before a refresh that is still waiting, never in the middle of one that runs", async () => {
    const c = controller();
    await c.handle({ type: "ready" });
    bridge.calls = [];
    const release = hold();
    const running = c.synchronizeDefaults();
    await vi.waitFor(() => expect(bridge.calls).toEqual(["show"]));
    const waiting = c.synchronizeDefaults();
    const choice = c.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    release();
    await running;
    await vi.waitFor(() => expect(c.current().confirm).toBeDefined());
    await c.handle({ type: "confirm", id: c.current().confirm!.id, accepted: true });
    await choice;
    await waiting;
    // The running refresh finishes first, then the person's choice (its dry run), then the refresh that waited.
    expect(bridge.calls.slice(0, 2)).toEqual(["show", "dry"]);
  });
});

describe("approvals per-surface tool lines and the bypass toggle (DF-27)", () => {
  const TOGGLE = "claudeCode.allowDangerouslySkipPermissions";
  const CODEX_REASON = "Select it yourself in Codex: its permissions control lists Ask for approval, Approve for me, Full access and Custom (config.toml), which the vendor describes as using the permissions defined in config.toml. Nexus-Hub writes approval_policy and sandbox_mode to config.toml but cannot select Custom (config.toml) for you, and the vendor does not say whether the other modes ignore those keys.";

  function withCodexVsCode(): ShowReport {
    const base = report("auto");
    base.records.push({ ...base.records.find((r) => r.control === "posture" && r.tool === "codex")!, surface: "vscode-host", state: "not-settable", detail: CODEX_REASON });
    return base;
  }

  it("lists Claude Code in VS Code and Cursor as its own line", () => {
    const lines = approvalsView(report("auto"))!.options[1]!.toolLines;
    expect(lines).toContain("Claude Code: Auto");
    expect(lines.some((line) => line.startsWith("Claude Code in VS Code and Cursor: Auto"))).toBe(true);
  });

  it("shows Codex in VS Code as not settable with the plain reason", () => {
    const lines = approvalsView(withCodexVsCode())!.options[0]!.toolLines;
    expect(lines).toContain("Codex in VS Code: not set by Nexus Hub");
    expect(lines.join(" ")).not.toContain(CODEX_REASON);
  });

  it("says in plain words that Fully automated needs the user's own toggle, unless it is already on", () => {
    const off = approvalsView(report("auto"), false)!;
    const unknown = approvalsView(report("auto"), null)!;
    const on = approvalsView(report("auto"), true)!;
    for (const view of [off, unknown]) {
      const note = view.options[2]!.toolLines.find((line) => line.startsWith("Note: "));
      expect(note).toContain('needs "Allow dangerously skip permissions"');
      expect(note).toContain("never sets that toggle");
    }
    expect(on.options[2]!.toolLines.some((line) => line.startsWith("Note: "))).toBe(false);
    expect(off.options[0]!.toolLines.some((line) => line.startsWith("Note: "))).toBe(false);
    expect(off.options[1]!.toolLines.some((line) => line.startsWith("Note: "))).toBe(false);
  });

  it("reads the toggle from the editor layers when the model is built", () => {
    const build = (value: unknown) =>
      buildModel({ report: report("auto"), explains: explains(), inspect: (key) => layers(key, key === TOGGLE ? { globalValue: value } : {}), trusted: true, profile: "Default" });
    const noteOf = (value: unknown) => build(value).approvals!.options[2]!.toolLines.some((line) => line.startsWith("Note: "));
    expect(noteOf(undefined)).toBe(true);
    expect(noteOf(false)).toBe(true);
    expect(noteOf(true)).toBe(false);
  });

  it("puts the note in the Fully automated confirmation", () => {
    const view = approvalsView(report("auto"), false)!;
    expect(approvalsConfirmText(view, "full-auto")).toContain("never sets that toggle");
    expect(approvalsConfirmText(view, "auto")).not.toContain("never sets that toggle");
  });
});
