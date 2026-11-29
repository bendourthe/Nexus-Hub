// @vitest-environment happy-dom
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionOutcome, ActionSpec } from "../src/cliBridge";
import { BridgeLike, SettingsController } from "../src/controller";
import { validateMessage } from "../src/messages";
import { summarize } from "../src/statusBar";
import type { ActionDoc, ExplainData, ShowReport } from "../src/types";
import { APPROVAL_STOPS, ViewModel, approvalsConfirmText, approvalsView, buildModel } from "../src/viewModel";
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
    expect([view.value, view.fallback, view.hostToolsMatch, view.derivedPosture]).toEqual(["auto", false, false, "accept-edits"]);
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
    expect(next.notice?.text).toBe("Approval mode saved.");
  });

  it("writes nothing when the confirmation is declined", async () => {
    confirm = vi.fn(async () => false);
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(bridge.actions.every((a) => a.dryRun === true)).toBe(true);
    expect(next.notice?.text).toContain("Cancelled");
  });

  it("writes a stricter mode without a confirmation", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(confirm).not.toHaveBeenCalled();
    expect(bridge.actions.at(-1)!.token).toBeUndefined();
  });
});
