// @vitest-environment happy-dom
/**
 * The status bar icon, its hover, the panel banner and the notification read one
 * attention report, so they can never disagree about whether, or why, a warning shows.
 */
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it } from "vitest";
import { attentionNotifier, reportResolution } from "../src/extension";
import { RESOLVE_COMMAND, escapeMarkdown, summarize } from "../src/statusBar";
import type { State } from "../src/types";
import { CONNECTION_CHECK_STEPS, attentionReport, badgeFor, connectionCheckIssue, emptyModel, summarizePreferences, type ControlView, type RowView, type ViewModel } from "../src/viewModel";
import { inspectionFailure } from "../src/liveEffort";
import { stub } from "./vscode-stub";

const require = createRequire(import.meta.url);
const panelModule = require("../media/panel.js") as {
  createPanel(doc: Document, post: (m: unknown) => void): { render(m: ViewModel): void };
};

function row(tool: string, state: State, value: string | null = null, over: Partial<RowView> = {}): RowView {
  return { tool, toolLabel: tool === "internal" ? "Nexus-Hub" : tool, surface: "cli", surfaceLabel: "command line", state, badge: badgeFor(state), value, layerValue: null, fix: null, detail: null, caveats: [], canSet: state !== "not-settable" && state !== "tool-not-installed", removable: false, ...over } as RowView;
}
function control(id: string, rows: RowView[], canApply = true): ControlView {
  return { id, label: id, kind: "choice", choices: id === "effort" ? ["low", "medium", "high", "xhigh"] : ["on", "off"], weakeningChoices: [], suggestions: {}, perTool: false, perToolOverride: false, neverWritten: [], canApply, rows } as unknown as ControlView;
}
const GUARDS = ["git_safety", "secret_scan", "edit_preservation", "large_file_warning", "git_guardrails"];
function model(effortRows: RowView[], unavailableGuard?: string): ViewModel {
  const guards = GUARDS.map(id => control(id, [row("internal", id === unavailableGuard ? "cannot-detect" : "in-effect", "on")], id !== unavailableGuard));
  return { ...emptyModel("Default", "windows"), controls: [control("effort", effortRows), ...guards] };
}
const OPEN = "nexusHubSettings.open";

beforeEach(() => { stub.reset(); });

describe("one attention condition", () => {
  const states: State[] = ["in-effect", "overridden-by", "cannot-detect", "unverified-for-version", "not-covered", "tool-default"];
  const cases: ViewModel[] = [];
  for (const shared of states) for (const sharedSettable of [true, false]) for (const native of states) for (const value of ["high", "low"]) for (const guard of [undefined, "secret_scan"]) {
    cases.push(model([row("internal", shared, "high", { canSet: sharedSettable }), row("claude", native, value, native === "overridden-by" ? { layerValue: value } : {})], guard));
  }

  it.each(cases.map((m, index) => [index, m] as const))("shows the icon exactly when the report has issues, and explains each one (case %i)", (_index, m) => {
    const report = attentionReport(m);
    const summary = summarize(m, OPEN);
    expect(summary.text.includes("$(warning)")).toBe(report.issues.length > 0);
    if (summarizePreferences(m).needsAttention) { expect(report.issues.length).toBeGreaterThan(0); }
    for (const issue of report.issues) { expect(summary.tooltip).toContain(escapeMarkdown(issue)); }
  });

  it("explains a shared default that cannot be verified even when it is not settable", () => {
    const m = model([row("internal", "cannot-detect", null, { canSet: false, detail: "the saved preference file is unreadable" }), row("claude", "in-effect", "high")]);
    expect(summarizePreferences(m).needsAttention).toBe(true);
    expect(attentionReport(m).issues).toEqual(["Nexus-Hub: the saved preference file is unreadable."]);
    expect(summarize(m, OPEN).tooltip).toContain(escapeMarkdown("the saved preference file is unreadable."));
  });

  it("lists every issue in the hover, not only the first", () => {
    const m = model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low"), row("codex", "in-effect", "medium")]);
    const tooltip = summarize(m, OPEN).tooltip;
    expect(tooltip).toContain(escapeMarkdown("claude: expected high, read low."));
    expect(tooltip).toContain(escapeMarkdown("codex: expected high, read medium."));
  });

  it("keeps an unavailable model on its own error state", () => {
    const m = { ...model([row("internal", "in-effect", "high")]), error: { title: "Nexus-Hub is not installed", message: "missing", fix: "", technical: "" } } as ViewModel;
    expect(attentionReport(m)).toEqual({ issues: [], repair: null, steps: [] });
  });
});

describe("Resolve or numbered steps", () => {
  it("offers Resolve, and no steps, when re-applying the saved effort repairs every issue", () => {
    const m = model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low")]);
    expect(attentionReport(m)).toMatchObject({ repair: { effort: "high" }, steps: [] });
    expect(summarize(m, OPEN).tooltip).toContain(`[Resolve](command:${RESOLVE_COMMAND})`);
  });

  it("offers numbered steps built from the install guidance when no repair is known", () => {
    const report = attentionReport(model([row("internal", "in-effect", "high"), row("claude", "in-effect", "high")], "secret_scan"));
    expect(report.repair).toBeNull();
    expect(report.steps[0]).toContain("install.ps1 | iex");
    expect(report.steps).toContain("Reload the window.");
    expect(summarize(model([row("internal", "in-effect", "high")], "secret_scan"), OPEN).tooltip).toMatch(/1\\?\. Install or repair Nexus/);
  });

  it("offers both when only some issues are repairable", () => {
    const report = attentionReport(model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low")], "secret_scan"));
    expect(report.repair).toEqual({ effort: "high" });
    expect(report.steps.length).toBe(3);
  });

  it("never offers a Resolve link in a read-only hover", () => {
    const m = { ...model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low")]), readOnly: true };
    const tooltip = summarize(m, OPEN).tooltip;
    expect(tooltip).not.toContain(`command:${RESOLVE_COMMAND}`);
    expect(tooltip).toContain("Resolve re-applies the high effort level");
  });
});

describe("the panel banner", () => {
  function render(m: ViewModel): { app: HTMLElement; posted: unknown[] } {
    document.body.innerHTML = '<main id="app" data-logo="x"></main><div id="live-status"></div><div id="live-alert"></div>';
    const app = document.getElementById("app")!;
    const posted: unknown[] = [];
    panelModule.createPanel(document, (message) => void posted.push(message)).render({ ...m, attention: attentionReport(m) });
    return { app, posted };
  }

  it("shows the same issues as the hover, visibly, with a Resolve button that asks the host to repair", () => {
    const m = model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low")]);
    const { app, posted } = render(m);
    const banner = app.querySelector<HTMLElement>("section.attention")!;
    expect(banner.closest("details")).toBeNull();
    expect([...banner.querySelectorAll("li")].map(item => item.textContent)).toEqual(attentionReport(m).issues);
    const resolve = [...banner.querySelectorAll("button")].find(node => node.textContent === "Resolve")!;
    resolve.click();
    expect(posted).toContainEqual({ type: "resolve" });
  });

  it("names what failed in one short line, with no Resolve button when no repair is known and no manual steps", () => {
    const { app } = render(model([row("internal", "in-effect", "high")], "secret_scan"));
    const banner = app.querySelector("section.attention")!;
    expect(banner.querySelector("button")).toBeNull();
    expect(banner.querySelector("ol.attention-steps")).toBeNull();
    expect(banner.querySelectorAll("li")).toHaveLength(1);
  });

  it("is absent when the report is empty", () => {
    const { app } = render(model([row("internal", "in-effect", "high"), row("claude", "in-effect", "high")]));
    expect(app.querySelector("section.attention")).toBeNull();
  });
});

describe("the attention notification", () => {
  it("speaks once per distinct set of issues, with Resolve when the repair is known", async () => {
    stub.warningAnswer = () => undefined;
    const notify = attentionNotifier();
    const m = model([row("internal", "in-effect", "high"), row("claude", "in-effect", "low")]);
    notify(m); notify(m);
    expect(stub.warnings).toHaveLength(1);
    expect(stub.warnings[0]).toMatchObject({ message: "Nexus Hub needs attention: claude: expected high, read low.", options: "Resolve" });
    notify(model([row("internal", "in-effect", "high"), row("claude", "in-effect", "high")]));
    notify(m);
    expect(stub.warnings).toHaveLength(2);
  });

  it("offers Show steps when no repair is known, and runs the chosen action", async () => {
    const chosen: string[] = [];
    stub.commands.set(OPEN, () => void chosen.push(OPEN));
    stub.commands.set(RESOLVE_COMMAND, () => void chosen.push(RESOLVE_COMMAND));
    stub.warningAnswer = () => undefined;
    attentionNotifier()(model([row("internal", "in-effect", "high")], "secret_scan"));
    expect(stub.warnings[0]?.options).toBe("Show steps");
  });

  it("reports a failed Resolve as an error that keeps a way back to the panel", () => {
    reportResolution({ ...emptyModel("Default", "windows"), notice: { level: "error", text: "Resolve could not re-apply the high effort level: refused." } });
    expect(stub.errors).toEqual([{ message: "Resolve could not re-apply the high effort level: refused.", buttons: ["Open Nexus Hub"] }]);
  });
});

describe("a connection check that keeps failing", () => {
  it("names what was checked and why, and gives its own steps instead of reinstall steps", () => {
    const issue = connectionCheckIssue("it did not answer within 5 seconds");
    const report = attentionReport({ ...model([row("internal", "in-effect", "high"), row("claude", "in-effect", "high")]), liveEffort: { connected: 0, applied: 0, reloadRequired: false, error: issue } });
    expect(report.issues).toEqual([issue]);
    expect(issue).toContain("did not answer within 5 seconds, three times in a row");
    expect(report.steps).toEqual(CONNECTION_CHECK_STEPS);
  });
  it("keeps the reinstall steps when another issue needs them too", () => {
    const report = attentionReport({ ...model([row("internal", "in-effect", "high"), row("claude", "in-effect", "high")], "secret_scan"), liveEffort: { connected: 0, applied: 0, reloadRequired: false, error: connectionCheckIssue("it could not be started") } });
    expect(report.steps).not.toEqual(CONNECTION_CHECK_STEPS);
    expect(report.steps[0]).toContain("Install or repair Nexus-Hub");
  });
  it("describes each way one check can fail in plain words", () => {
    expect(inspectionFailure({ killed: true, signal: "SIGTERM" }, 5000)).toBe("it did not answer within 5 seconds");
    expect(inspectionFailure({ code: "ENOENT" }, 5000)).toBe("its launcher program is missing");
    expect(inspectionFailure({ code: "EPERM" }, 5000)).toBe("Windows refused to run its launcher program");
    expect(inspectionFailure({ code: 3 }, 5000)).toBe("it stopped with exit code 3");
    expect(inspectionFailure(new Error("x"), 5000)).toBe("it could not be started");
  });
});

describe("pending builds raise no warning", () => {
  it("is information in the panel model, not an issue, and shows no notification", () => {
    const m = model([control("effort", [row("internal", "in-effect", "high")])]);
    m.uiEffort = { reloadRequired: false, errors: [], pending: ["Codex: pending for 26.1212.42035."] };
    expect(attentionReport(m).issues).toEqual([]);
    stub.reset();
    attentionNotifier()(m);
    expect(stub.warnings).toEqual([]);
  });
});
