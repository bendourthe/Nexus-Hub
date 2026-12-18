// @vitest-environment happy-dom
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { BridgeLike, SettingsController } from "../src/controller";
import { validateMessage } from "../src/messages";
import { summarize } from "../src/statusBar";
import type { ActionDoc, ExplainData, ShowReport } from "../src/types";
import { resolveFeatureStates } from "../src/featureState";
import { APPROVAL_OBSERVATIONS, APPROVAL_STOPS, ViewModel, approvalRows, approvalsConfirmText, approvalsConfirmView, approvalsView, buildModel } from "../src/viewModel";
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
    expect(view.options.some((o) => o.toolLines.some((line) => line.includes("cannot be set")))).toBe(true);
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

  it("builds a confirmation that lists every stop, tools that cannot be set, and the residual risk", () => {
    const view = approvalsView(report("auto"))!;
    const text = approvalsConfirmText(view, "full-auto");
    for (const stop of APPROVAL_STOPS) { expect(text).toContain(stop); }
    expect(text).toContain("Tools whose posture cannot be set:");
    expect(text).toContain("can forge run state");
    expect(text).toContain("A session that is already running keeps its current mode.");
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

  it.each([["manual", "Manual"], ["auto", "Auto"], ["full-auto", "Fully automated"]] as const)("states what was written and the step left for the %s mode, once per host", (value) => {
    const base = report("auto");
    base.approvals = { ...base.approvals!, value, requested: value };
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "claude" && row.surface === "cli" ? { ...row, value: base.approvals!.tools![value]!.find((c) => c.tool === "claude" && c.surface === "cli")!.effective } : row));
    const rows = approvalRows(base, states("Visual Studio Code", everyone));
    expect(rows.map((row) => row.host)).toEqual(["claude", "codex", "antigravity"]);
    for (const row of rows) {
      expect(row.wrote).toBeTruthy();
      expect(row.applies).toBeTruthy();
      expect(row.remaining).toBeTruthy();
    }
    const claude = rows.find((row) => row.host === "claude")!;
    expect(claude.wrote).toContain("permissions.defaultMode");
    expect(claude.applies).toContain("open conversation keeps its mode");
    if (value !== "full-auto") { expect(claude.wrote).toContain(value === "manual" ? "Manual" : "Auto"); }
  });

  it("names Custom (config.toml) in the Codex row and says Nexus Hub cannot select it", () => {
    const codex = approvalRows(report("auto"), states("Visual Studio Code", everyone)).find((row) => row.host === "codex")!;
    expect(codex.remaining).toBe("In the Codex permissions control, select \"Custom (config.toml)\" once. Nexus Hub cannot select it.");
    expect(codex.applies).toContain("Custom (config.toml)");
  });

  it("reads set it in the host for Antigravity without inventing a place, and has no row for an absent extension", () => {
    const rows = approvalRows(report("auto"), states("Antigravity IDE", { antigravity: extension("google.google-antigravity") }, []));
    expect(rows.map((row) => row.host)).toEqual(["antigravity"]);
    expect(rows[0]!.remaining).toContain("Set the mode in the host");
    expect(approvalRows(report("auto"), states("Visual Studio Code", {}, []))).toEqual([]);
    expect(approvalRows(report("auto"), undefined)).toEqual([]);
  });

  it("never reads observed without a recorded observation", () => {
    expect(Object.keys(APPROVAL_OBSERVATIONS)).toEqual([]);
    for (const row of approvalRows(report("auto"), states("Visual Studio Code", everyone))) {
      expect(row.observed).toBeNull();
      expect(JSON.stringify(row)).not.toMatch(/observed":"/);
      expect(`${row.wrote} ${row.applies} ${row.remaining}`).not.toMatch(/observed/i);
    }
  });

  it("says nothing was written for a tool that is not installed or cannot be set", () => {
    const base = report("auto");
    const rows = approvalRows(base, states("Visual Studio Code", everyone));
    expect(rows.find((row) => row.host === "codex")!.wrote).not.toContain("Nothing:");
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "codex" ? { ...row, state: "tool-not-installed" as const } : row));
    expect(approvalRows(base, states("Visual Studio Code", everyone)).find((row) => row.host === "codex")!.wrote).toContain("Nothing:");
  });
});

describe("approval row text follows the file", () => {
  const states = () => resolveFeatureStates({ editor: "Visual Studio Code", commands: [], extensions: { claude: { id: "anthropic.claude-code", version: "1", keys: ["claudeCode.initialPermissionMode"], commands: [] } }, show: [{ control: "posture", tool: "claude", state: "in-effect" }] });
  const claudeRow = (patch: Partial<ShowReport["records"][number]>): string => {
    const base = report("auto");
    const effective = base.approvals!.tools!.auto!.find((c) => c.tool === "claude" && c.surface === "cli")!.effective;
    base.records = base.records.map((row) => (row.control === "posture" && row.tool === "claude" && row.surface === "cli" ? { ...row, state: "in-effect" as const, value: effective, layer: null, ...patch } : row));
    return approvalRows(base, states()).find((row) => row.host === "claude")!.wrote;
  };

  it("says Wrote when the file holds the selected mode", () => {
    expect(claudeRow({})).toMatch(/^Auto through .*permissions\.defaultMode/);
  });

  it("says Not applied when the file holds another value", () => {
    expect(claudeRow({ value: "accept-edits" })).toContain("Not applied: the file holds accept-edits");
  });

  it("says Nothing when the file could not be read", () => {
    expect(claudeRow({ state: "cannot-detect", value: null })).toBe("Nothing: the file could not be read (Claude Code).");
  });

  it("names the layer that overrides what was written", () => {
    expect(claudeRow({ state: "overridden-by", layer: "managed settings", value: "manual" })).toMatch(/^Auto through .*; overridden by managed settings\.$/);
  });

  it("keeps Nothing for a tool that is not installed or cannot be set", () => {
    expect(claudeRow({ state: "tool-not-installed", value: null })).toContain("not installed");
    expect(claudeRow({ state: "not-settable", value: null })).toContain("cannot be set");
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
    expect(app.querySelector("#approvals-status")!.textContent).toBe("Auto (host tools not yet set)");
    expect(app.querySelector("#approvals-status")!.getAttribute("aria-live")).toBe("polite");
  });

  it("posts one allowlisted set message when an option is chosen", () => {
    panel.render(model("auto"));
    radio("full-auto").click();
    expect(posted).toEqual([{ type: "set", control: "approvals", value: "full-auto", tool: null }]);
  });

  it("announces the Manual fallback with its reason and offers no selected option", () => {
    panel.render(model("fallback"));
    expect(app.querySelector("#approvals-status")!.textContent).toContain("Acting as Manual: absent");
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
    hostile.approvals!.text = "<img src=x onerror=alert(1)>";
    panel.render(hostile);
    expect(app.querySelector("#approvals-status")!.textContent).toBe("<img src=x onerror=alert(1)>");
    expect(app.querySelector("#approvals-status img")).toBeNull();
  });
});

class Bridge implements BridgeLike {
  actions: ActionSpec[] = [];
  report: ShowReport = report("auto");
  async show(): Promise<ShowReport> { return structuredClone(this.report); }
  async explain(control: string): Promise<ExplainData> { return structuredClone(explains()[control] as ExplainData); }
  async action(spec: ActionSpec): Promise<ActionOutcome> {
    this.actions.push(spec);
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

describe("approvals compact confirmation", () => {
  const confirmFor = (value: "manual" | "auto" | "full-auto", toggle: boolean | null = false, lines: string[] = []) => approvalsConfirmView(approvalsView(report("auto"), toggle)!, value, lines);

  it("gives every mode a label, one line, pros, and cons", () => {
    for (const [value, title] of [["manual", "Switch to Manual"], ["auto", "Switch to Auto"], ["full-auto", "Switch to Fully automated"]] as const) {
      const confirm = confirmFor(value);
      expect(confirm.title).toBe(title);
      expect(confirm.confirmLabel).toBe("Apply");
      expect(confirm.footer).toBe("Applies to new conversations. Open ones keep their mode.");
      expect(confirm.pros.length).toBeGreaterThanOrEqual(2);
      expect(confirm.pros.length).toBeLessThanOrEqual(3);
      expect(confirm.cons.length).toBeGreaterThanOrEqual(1);
    }
    expect(confirmFor("manual").pros).toEqual(["You approve every action.", "Safest for unfamiliar work."]);
    expect(confirmFor("manual").cons).toEqual(["Many prompts; runs pause until you answer."]);
    expect(confirmFor("auto").pros).toEqual(["Few prompts; routine work runs on its own.", "Risky actions still ask."]);
    expect(confirmFor("auto").cons).toEqual(["The tool decides what counts as risky."]);
    expect(confirmFor("full-auto").pros).toEqual(["No prompts; runs can finish unattended.", "Fixed limits still stop a run."]);
  });

  it("adds the Codex sandbox con only when Codex's chosen mode is Full access", () => {
    const codexCon = "Codex runs without its sandbox (Full access).";
    expect(confirmFor("full-auto").cons).toEqual(["Any command can run without asking.", codexCon]);
    expect(confirmFor("auto").cons).not.toContain(codexCon);
    expect(confirmFor("manual").cons).not.toContain(codexCon);
    const base = report("auto");
    const codex = base.approvals!.tools!["full-auto"].find((choice) => choice.tool === "codex")!;
    codex.effective = "auto";
    codex.label = "Approve for me";
    expect(approvalsConfirmView(approvalsView(base, false)!, "full-auto", []).cons).toEqual(["Any command can run without asking."]);
  });

  it("lists one row per settable tool surface with its mode and backup", () => {
    const rows = confirmFor("auto").rows;
    expect(rows.map((row) => row.name)).toEqual(["Claude Code CLI", "Claude Code in VS Code and Cursor", "Codex CLI", "Cursor CLI", "Antigravity CLI"]);
    expect(rows.map((row) => [row.mode, row.backup])).toEqual([["Auto", "Edit automatically"], ["Auto", "Edit automatically"], ["Approve for me", "Ask for approval"], ["Auto-review", "-"], ["Auto", "-"]]);
    const full = confirmFor("full-auto", true).rows;
    expect(full.find((row) => row.name === "Claude Code CLI")).toMatchObject({ mode: "Bypass permissions", backup: "Auto", fallback: false });
    expect(full.find((row) => row.name === "Codex CLI")).toMatchObject({ mode: "Full access", backup: "Approve for me" });
    expect(full.find((row) => row.name === "Cursor CLI")).toMatchObject({ mode: "Run Everything", backup: "Auto-review" });
    expect(confirmFor("manual").rows.every((row) => row.backup === "-")).toBe(true);
  });

  it("shows the fallback in the mode cell and the preferred mode with what it needs in the backup cell", () => {
    const row = confirmFor("full-auto", false).rows.find((item) => item.name === "Claude Code in VS Code and Cursor")!;
    expect(row).toMatchObject({ mode: "Auto", fallback: true, backup: "Bypass permissions", needs: 'turn on "Allow dangerously skip permissions"' });
  });

  it("puts stops, the residual risk in one line, and the raw lines in two sections", () => {
    const lines = ["Codex: config.toml  approval_policy = \"never\""];
    const confirm = confirmFor("full-auto", false, lines);
    expect(confirm.sections.map((section) => section.label)).toEqual(["Still stops", "Files and keys"]);
    expect(confirm.sections[0]!.lines.slice(0, APPROVAL_STOPS.length)).toEqual([...APPROVAL_STOPS]);
    expect(confirm.sections[0]!.lines.at(-1)).toContain("can forge run state");
    expect(confirm.sections[1]!.lines).toEqual(lines);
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
    expect(request.detail).toContain("can forge run state");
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
    expect(lines).toContain(`Codex in VS Code: cannot be set (${CODEX_REASON})`);
  });

  it("names the tools to set yourself and keeps their reasons behind a link", () => {
    const confirm = approvalsConfirmView(approvalsView(withCodexVsCode())!, "full-auto", []);
    expect(confirm.manual).toContain("Codex in VS Code");
    expect(confirm.why.some((line) => line.startsWith("Codex in VS Code: ") && line.includes(CODEX_REASON))).toBe(true);
    expect(confirm.rows.some((row) => row.name === "Codex in VS Code")).toBe(false);
  });

  it("says in plain words that Fully automated needs the user's own toggle, unless it is already on", () => {
    const off = approvalsView(report("auto"), false)!;
    const unknown = approvalsView(report("auto"), null)!;
    const on = approvalsView(report("auto"), true)!;
    for (const view of [off, unknown]) {
      const note = view.options[2]!.toolLines.find((line) => line.startsWith("Note: "));
      expect(note).toContain('"Allow dangerously skip permissions" yourself');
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
