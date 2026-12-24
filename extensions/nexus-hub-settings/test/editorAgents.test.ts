// @vitest-environment happy-dom
/** Approval mode for Cursor's and Antigravity's own agent in the panel (plan v4.16.15). */
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { agentOptions, ownAgent } from "../src/agents";
import { BridgeError, type ActionSpec } from "../src/cliBridge";
import { SettingsController, type BridgeLike, type ControllerDeps } from "../src/controller";
import { pendingEditorRestores, restoreEditorApprovals } from "../src/extension";
import { panelModel } from "../src/settingsView";
import type { ApprovalsReport, EditorAgentReport, ShowReport } from "../src/types";
import { approvalsConfirmText, approvalsConfirmView, approvalsView, type ViewModel } from "../src/viewModel";
import { approvalsReport, explains, layers, showReport } from "./fixtures";

const panelModule = createRequire(import.meta.url)("../media/panel.js") as {
  createPanel(doc: Document, post: (m: unknown) => void): { render(m: ViewModel): void };
};

const cursor = (selected: EditorAgentReport["selected"] = null): EditorAgentReport => ({ label: "Cursor", installed: true, offers: ["manual", "full-auto"], selected, custom: false });
const antigravity = (selected: EditorAgentReport["selected"] = null, custom = false): EditorAgentReport => ({ label: "Antigravity", installed: true, offers: ["manual", "auto", "full-auto"], selected, custom });

function report(value: "manual" | "auto" | "full-auto", editors: ApprovalsReport["editors"]): ShowReport {
  return { ...showReport(), approvals: { ...approvalsReport("auto"), value, requested: value, source: "sealed", editors } };
}

function controllerFor(shown: ShowReport, appName: string, extensions: string[] = [], over: Partial<ControllerDeps> = {}): { controller: SettingsController; actions: ActionSpec[] } {
  const actions: ActionSpec[] = [];
  const bridge: BridgeLike = {
    show: async () => structuredClone(shown),
    explain: async (id) => explains()[id]!,
    action: async (spec) => { actions.push(spec); return { exitCode: 0, message: "", doc: { action: "set", control: spec.control, value: spec.value, results: [], editor_writes: [] } } as never; },
    recordEditorWrite: async () => undefined,
    describe: () => "settings show",
  };
  const controller = new SettingsController({
    bridge,
    ui: { confirm: vi.fn(async () => true), openExternal: vi.fn(async () => true) },
    inspect: (key) => layers(key, { registered: false }),
    isTrusted: () => true,
    project: () => undefined,
    profile: () => "Default",
    platform: "windows",
    editorAppName: () => appName,
    agents: (offers) => agentOptions({ hasExtension: (id) => extensions.includes(id), appName, offers }),
    ...over,
  });
  return { controller, actions };
}

async function draw(shown: ShowReport, appName: string, extensions: string[] = []): Promise<HTMLElement> {
  const { controller } = controllerFor(shown, appName, extensions);
  await controller.refresh(true);
  document.body.innerHTML = '<main id="app" data-logo="x"></main><div id="live-status"></div><div id="live-alert"></div>';
  panelModule.createPanel(document, () => undefined).render(panelModel(controller.current()) as ViewModel);
  return document.getElementById("app")!;
}

const values = (app: HTMLElement): (string | null)[] => [...app.querySelectorAll("#approvals button.approval-choice")].map((node) => node.getAttribute("data-value"));
const checked = (app: HTMLElement): (string | null)[] => [...app.querySelectorAll("#approvals [aria-checked='true']")].map((node) => node.getAttribute("data-value"));
const line = (app: HTMLElement): string | undefined => app.querySelector(".own-line")?.textContent ?? undefined;
const CHAT = "A chat where you picked a mode keeps it.";

describe("which editor has an agent of its own", () => {
  it.each([["Cursor", "cursor"], ["Antigravity IDE", "antigravity"], ["Visual Studio Code", null]])("reads %s", (name, editor) => {
    expect(ownAgent(name)).toBe(editor);
  });
  it("offers only the approval modes the engine can write, and nothing in another editor", () => {
    const offers = () => ["manual", "full-auto"] as const;
    expect(agentOptions({ hasExtension: () => false, appName: "Cursor", offers })).toEqual({ effort: false, fast: false, approvals: ["manual", "full-auto"] });
    expect(agentOptions({ hasExtension: () => false, appName: "Visual Studio Code", offers }).approvals).toEqual([]);
  });
});

describe("the panel inside an editor with its own agent", () => {
  beforeEach(() => { document.body.innerHTML = ""; });

  it("offers Cursor two modes, no effort, no Fast and no run descriptions", async () => {
    const app = await draw(report("manual", { cursor: cursor("manual") }), "Cursor");
    expect(values(app)).toEqual(["manual", "full-auto"]);
    expect(checked(app)).toEqual(["manual"]);
    expect(app.querySelector(".effort-section, .no-agent, .approval-outcome, .approvals-section details")).toBeNull();
    expect(line(app)).toBeUndefined();
  });
  it("selects nothing in Cursor when the shared value is Auto, and says so in one line", async () => {
    const app = await draw(report("auto", { cursor: cursor("manual") }), "Cursor");
    expect(checked(app)).toEqual([]);
    expect(line(app)).toBe("Auto is on. Cursor uses Manual.");
  });
  it("takes the selection from the editor's file, not from the shared value", async () => {
    expect(checked(await draw(report("manual", { antigravity: antigravity("full-auto") }), "Antigravity IDE"))).toEqual(["full-auto"]);
    expect(checked(await draw(report("manual", { antigravity: antigravity(null) }), "Antigravity IDE"))).toEqual([]);
  });
  it.each([[[]], [["anthropic.claude-code"]]])("shows Custom with no option selected (other agents: %j)", async (extensions) => {
    const app = await draw(report("manual", { antigravity: antigravity(null, true) }), "Antigravity IDE", extensions);
    expect(checked(app)).toEqual([]);
    expect(line(app)).toBe("Custom (set in Antigravity).");
  });
  it.each([[[]], [["anthropic.claude-code"]]])("says in Antigravity that a chat keeps its own pick (other agents: %j)", async (extensions) => {
    const app = await draw(report("manual", { antigravity: antigravity("manual") }), "Antigravity IDE", extensions);
    expect([...app.querySelectorAll(".own-line")].map((node) => node.textContent)).toEqual([CHAT]);
  });
  it("offers only what the engine can write when Antigravity has no Manual", async () => {
    const app = await draw(report("manual", { antigravity: { ...antigravity(null, true), offers: ["auto", "full-auto"] } }), "Antigravity IDE");
    expect(values(app)).toEqual(["auto", "full-auto"]);
    expect(checked(app)).toEqual([]);
    expect(line(app)).toBe("Custom (set in Antigravity).");
  });
  it.each([
    ["Cursor", { cursor: cursor("full-auto") }, "Cursor is on Fully automated."],
    ["Antigravity IDE", { antigravity: antigravity("auto") }, "Antigravity is on Auto."],
    ["Cursor", { cursor: { ...cursor(), custom: true } }, "Custom (set in Cursor)."],
  ])("names the editor's real mode beside other agents in %s", async (app, editors, said) => {
    const drawn = await draw(report("manual", editors), app, ["anthropic.claude-code"]);
    expect(checked(drawn)).toEqual([]);
    expect([...drawn.querySelectorAll(".own-line")].map((node) => node.textContent)).toEqual([said]);
  });
  it("keeps the shared selection when the editor's file agrees", async () => {
    const drawn = await draw(report("manual", { cursor: cursor("manual") }), "Cursor", ["anthropic.claude-code"]);
    expect(checked(drawn)).toEqual(["manual"]);
    expect(line(drawn)).toBeUndefined();
  });
  it.each([
    ["Cursor", { cursor: cursor() }, [], "Cursor's own mode is not known."],
    ["Cursor", { cursor: cursor() }, ["anthropic.claude-code"], "Cursor's own mode is not known."],
    ["Antigravity IDE", { antigravity: antigravity() }, [], "Antigravity's own mode is not known."],
    ["Antigravity IDE", { antigravity: antigravity() }, ["anthropic.claude-code"], "Antigravity's own mode is not known."],
  ])("selects nothing in %s when its own value is not known", async (app, editors, extensions, said) => {
    const drawn = await draw(report("manual", editors), app, extensions);
    expect(values(drawn)).toContain("manual");
    expect(checked(drawn)).toEqual([]);
    expect([...drawn.querySelectorAll(".own-line")].map((node) => node.textContent)).toEqual([said]);
  });
  it.each([[[]], [["anthropic.claude-code"]]])("sends Manual again while Cursor's own mode is not known (other agents: %j)", async (extensions) => {
    const shown = report("manual", { cursor: cursor() });
    shown.approvals!.host_tools_match = true;
    const { controller } = controllerFor(shown, "Cursor", extensions);
    await controller.refresh(true);
    document.body.innerHTML = '<main id="app" data-logo="x"></main>';
    const posted: unknown[] = [];
    panelModule.createPanel(document, (m) => void posted.push(m)).render(panelModel(controller.current()) as ViewModel);
    document.querySelector<HTMLButtonElement>("[data-value='manual']")!.click();
    expect(posted).toEqual([{ type: "set", control: "approvals", value: "manual", tool: null }]);
  });
  it.each([
    ["Cursor", { cursor: { ...cursor(), installed: false, offers: [] } }, "Cursor's own mode is not known."],
    ["Antigravity IDE", { antigravity: { ...antigravity(), installed: false, offers: [] } }, "Antigravity's own mode is not known."],
  ])("reads an editor data folder that is not found inside %s as not known", async (app, editors, said) => {
    const drawn = await draw(report("manual", editors), app, ["anthropic.claude-code"]);
    expect(checked(drawn)).toEqual([]);
    expect([...drawn.querySelectorAll(".own-line")].map((node) => node.textContent)).toEqual([said]);
  });
  it("keeps the guard fallback off the button an editor's own agent shares", async () => {
    const shown = report("auto", { cursor: cursor("full-auto") });
    Object.assign(shown.approvals!, { value: "auto", requested: "full-auto", reason: "no-guard" });
    const full = (app: HTMLElement, part: string): string => app.querySelector(`#approvals [data-value='full-auto'] .${part}`)!.textContent!;
    const note = "(runs as Auto here: no guard)";
    const inCursor = await draw(shown, "Cursor", ["anthropic.claude-code"]);
    expect(full(inCursor, "approval-label")).not.toContain(note);
    expect(full(inCursor, "approval-outcome")).toContain(note);
    const inCode = await draw(shown, "Visual Studio Code", ["anthropic.claude-code"]);
    expect(full(inCode, "approval-label")).toContain(note);
    expect(full(inCode, "approval-outcome")).not.toContain(note);
  });
  it("knows a rebranded Cursor by its URI scheme", async () => {
    const { controller } = controllerFor(report("manual", { cursor: cursor("manual") }), "Grok Build", [], { editorScheme: () => "cursor", agents: (offers) => agentOptions({ hasExtension: () => false, appName: "Grok Build cursor", offers }) });
    await controller.refresh(true);
    expect(controller.current().approvals?.own).toEqual({ only: true, line: null, selected: "manual" });
  });
  it("adds no line in VS Code", async () => {
    const app = await draw(report("auto", { cursor: cursor("manual") }), "Visual Studio Code", ["anthropic.claude-code"]);
    expect(checked(app)).toEqual(["auto"]);
    expect(line(app)).toBeUndefined();
  });
  it.each([[{}], [{ cursor: { ...cursor(), offers: [] } }]])("keeps the old notice when the engine offers nothing: %j", async (editors) => {
    const app = await draw(report("manual", editors), "Cursor");
    expect(app.querySelector(".no-agent")?.textContent).toBe("No agent here can be controlled.");
    expect(app.querySelector("#approvals")).toBeNull();
  });
  it("sends the shared value again when the editor's file disagrees with it", async () => {
    const shown = report("manual", { antigravity: antigravity(null, true) });
    shown.approvals!.host_tools_match = true;
    const { controller } = controllerFor(shown, "Antigravity IDE");
    await controller.refresh(true);
    document.body.innerHTML = '<main id="app" data-logo="x"></main>';
    const posted: unknown[] = [];
    panelModule.createPanel(document, (m) => void posted.push(m)).render(panelModel(controller.current()) as ViewModel);
    document.querySelector<HTMLButtonElement>("[data-value='manual']")!.click();
    expect(posted).toEqual([{ type: "set", control: "approvals", value: "manual", tool: null }]);
  });
});

describe("the card", () => {
  const editors = { cursor: cursor(), antigravity: antigravity() };
  it("says a looser mode reaches every installed editor, in one sentence", () => {
    expect(approvalsConfirmView("auto").summary).toBe("Asks only when risky, in every editor.");
    expect(approvalsConfirmView("auto", editors).summary).toBe("Every editor; Cursor has no Auto.");
    expect(approvalsConfirmView("full-auto").summary).toBe("Any command runs unasked, in every editor.");
    expect(approvalsConfirmView("full-auto", editors).summary).toBe("Every editor and Antigravity app; no sandbox.");
    expect(approvalsConfirmView("manual", editors).summary).toBe("Strictest mode: asks you most often.");
  });
  it("says the same in the window shown when the panel is closed", () => {
    const view = approvalsView(report("manual", editors))!;
    expect(approvalsConfirmText(view, "full-auto")).toContain("no sandbox");
  });
});

describe("Undo vendor changes", () => {
  const bridge = (action: () => Promise<unknown>) => ({ action: action as never });
  it("asks the engine to restore the editors' modes and names each result", async () => {
    const action = vi.fn(async () => ({ exitCode: 1, message: "", doc: { results: [{ tool: "cursor", status: "restored" }, { tool: "antigravity", status: "drifted" }, { tool: "cursor", status: "refused", detail: "does not parse" }] } }));
    expect(await restoreEditorApprovals(bridge(action))).toEqual([
      "Restored Cursor approval mode.",
      "Kept Antigravity approval mode: it changed since Nexus Hub set it.",
      "Not restored Cursor approval mode: does not parse",
    ]);
    expect(action).toHaveBeenCalledWith({ action: "reset", control: "editor_approvals", tool: null });
  });
  it("never reports success for the editors when Python is missing", async () => {
    const lines = await restoreEditorApprovals(bridge(async () => { throw new BridgeError("no-python", "x", "", ""); }));
    expect(lines).toEqual(["Not restored editor approval modes: Python was not found."]);
  });
  it("says nothing without an engine, and reports any other failure", async () => {
    expect(await restoreEditorApprovals(bridge(async () => { throw new BridgeError("no-install", "x", "", ""); }))).toEqual([]);
    expect(await restoreEditorApprovals(bridge(async () => { throw new Error("boom"); }))).toEqual(["Not restored editor approval modes: boom"]);
  });
});

describe("a second Undo", () => {
  const bridge = (status: string) => ({ action: vi.fn(async () => ({ exitCode: 0, message: "", doc: { results: [{ tool: "cursor", status }] } })) as never });
  it("knows from a dry run that there is something to put back", async () => {
    const pending = bridge("would-restore");
    expect(await pendingEditorRestores(pending)).toBe(true);
    expect(pending.action).toHaveBeenCalledWith({ action: "reset", control: "editor_approvals", tool: null, dryRun: true });
    expect(await pendingEditorRestores(bridge("drifted"))).toBe(false);
    expect(await pendingEditorRestores({ action: async () => { throw new Error("boom"); } })).toBe(false);
  });
});

describe("what a set reports", () => {
  const rows = [{ tool: "internal", status: "written" }, { tool: "antigravity", status: "written" }, { tool: "cursor", status: "refused", detail: "~/.cursor/permissions.json does not parse" }];
  function withRows(confirmation: object | undefined): { controller: SettingsController; revoke: ReturnType<typeof vi.fn> } {
    const revoke = vi.fn();
    const shown = report("full-auto", { cursor: cursor(), antigravity: antigravity("full-auto") });
    const bridge: BridgeLike = {
      show: async () => structuredClone(shown),
      explain: async (id) => explains()[id]!,
      action: async (spec) => ({ exitCode: 1, message: "", doc: { action: "set", control: spec.control, value: spec.value, confirmation, results: rows.map((row) => ({ ...row, status: spec.dryRun && row.status === "written" ? "would-write" : row.status })), editor_writes: [] } }) as never,
      recordEditorWrite: async () => undefined,
      describe: () => "settings show",
    };
    const liveControl = () => ({ revoke, issue: vi.fn(), publishApprovals: vi.fn(), keep: vi.fn() }) as never;
    return { controller: controllerFor(shown, "Cursor", [], { bridge, liveControl }).controller, revoke };
  }
  it("names the editor that did not change in the notice line", async () => {
    const { controller } = withRows(undefined);
    await controller.refresh(true);
    const model = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(model.notice?.text).toContain("Saved for: Nexus-Hub, Antigravity. Not changed: Cursor (refused: ~/.cursor/permissions.json does not parse).");
  });
  it.each([["Cursor", "cursor"], ["Antigravity IDE", "antigravity"]] as const)("says that %s did not change when its data folder is not found", async (app, id) => {
    const state = id === "cursor" ? cursor() : antigravity();
    const shown = report("full-auto", { [id]: { ...state, installed: false, offers: [] } });
    const bridge: BridgeLike = {
      show: async () => structuredClone(shown),
      explain: async (control) => explains()[control]!,
      action: async (spec) => ({ exitCode: 0, message: "", doc: { action: "set", control: spec.control, value: spec.value, results: [{ tool: "internal", status: spec.dryRun ? "would-write" : "written" }], editor_writes: [] } }) as never,
      recordEditorWrite: async () => undefined,
      describe: () => "settings show",
    };
    const { controller } = controllerFor(shown, app, ["anthropic.claude-code"], { bridge });
    await controller.refresh(true);
    const model = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(model.notice?.text).toContain(`Not changed: ${state.label} (data folder not found).`);
  });
  it("says in one line when the person's own rule keeps Antigravity asking", async () => {
    const note = "Antigravity still asks because of your own command rule.";
    const shown = report("full-auto", { antigravity: antigravity(null, true) });
    const bridge: BridgeLike = {
      show: async () => structuredClone(shown),
      explain: async (id) => explains()[id]!,
      action: async (spec) => ({ exitCode: 0, message: "", doc: { action: "set", control: spec.control, value: spec.value, results: [{ tool: "antigravity", status: spec.dryRun ? "would-write" : "written", note }], editor_writes: [] } }) as never,
      recordEditorWrite: async () => undefined,
      describe: () => "settings show",
    };
    const { controller } = controllerFor(shown, "Antigravity IDE", [], { bridge });
    await controller.refresh(true);
    const model = await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(model.notice?.text).toContain(note);
  });
  it("treats a stricter mode as stricter even when one editor's file needed a click", async () => {
    const { controller, revoke } = withRows({ required: true, editor_only: true });
    await controller.refresh(true);
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(revoke).toHaveBeenCalledWith("approval");
  });
});
