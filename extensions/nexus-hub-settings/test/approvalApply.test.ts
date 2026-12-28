// @vitest-environment happy-dom
import { createRequire } from "node:module";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionOutcome, ActionSpec, EditorState } from "../src/cliBridge";
import { BridgeLike, SettingsController } from "../src/controller";
import { inspectKey } from "../src/editorWrites";
import type { ActionDoc, ExplainData, ModeChoice, ShowReport } from "../src/types";
import type { ViewModel } from "../src/viewModel";
import { approvalsReport, explains, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

const require = createRequire(import.meta.url);
const panelModule = require("../media/panel.js") as {
  createPanel(doc: Document, post: (m: unknown) => void): { render(m: ViewModel): void };
};

const KEY = "claudeCode.initialPermissionMode";
const EXPECTED: Record<string, string | null> = { manual: "default", auto: null, "full-auto": "bypassPermissions" };

/**
 * A bridge that behaves like the engine for the approval mode: `set` plans the editor key for the mode,
 * and `show` judges the host keys by the editor state it is given, so the button follows the editor key.
 */
class Bridge implements BridgeLike {
  sealed: "manual" | "auto" | "full-auto" = "manual";
  actions: ActionSpec[] = [];
  shows: (EditorState | undefined)[] = [];
  async show(_project?: string, editorState?: EditorState): Promise<ShowReport> {
    this.shows.push(editorState);
    const base = showReport();
    const known = editorState !== undefined && KEY in editorState;
    const held = known ? editorState![KEY] ?? null : EXPECTED[this.sealed];
    const wanted = EXPECTED[this.sealed];
    const matches = held === wanted;
    const approvals = {
      ...approvalsReport("auto"), value: this.sealed, requested: this.sealed, derived_posture: this.sealed === "manual" ? "ask" : this.sealed,
      host_tools_match: matches, text: matches ? "ok" : "host tools not yet set",
      mismatches: matches ? [] : [`Claude Code in VS Code and Cursor: ${KEY} is ${held === null ? "not set" : JSON.stringify(held)}, expected ${wanted === null ? "not set" : JSON.stringify(wanted)}`],
    };
    approvals.tools = { manual: choices("manual"), auto: choices("auto"), "full-auto": choices("full-auto") } as never;
    return { ...base, approvals: approvals as never };
  }
  async explain(control: string): Promise<ExplainData> { return structuredClone(explains()[control] as ExplainData); }
  async action(spec: ActionSpec): Promise<ActionOutcome> {
    this.actions.push(spec);
    const value = spec.value as "manual" | "auto" | "full-auto";
    const wanted = EXPECTED[value];
    const doc: ActionDoc = {
      schema_version: 1, action: "set", control: "approvals", value, exit_code: 0,
      confirmation: { required: value !== "manual", kind: null },
      results: [{ tool: "internal", write: "internal.approval_mode", file: "~/.nexus-hub/approvals.json", key_path: ["mode"], status: spec.dryRun ? "would-write" : "written", detail: "", new: { present: true, value } }],
      editor_writes: [{ tool: "claude", write: "claude-vscode.initial_permission_mode", key: KEY, key_path: [KEY], value: wanted, ...(wanted === null ? { remove: true } : {}), weakens_safety: value !== "manual", takes_effect: "New sessions only." }],
    };
    if (!spec.dryRun) { this.sealed = value; }
    return { exitCode: 0, message: "", doc };
  }
  recorded: unknown[] = [];
  async recordEditorWrite(payload: unknown): Promise<void> { this.recorded.push(payload); }
  describe(): string { return "python nexus_hub_cli.py settings show --json"; }
}

function choices(mode: "manual" | "auto" | "full-auto"): ModeChoice[] {
  return approvalsReport("auto").tools![mode];
}

describe("choosing a mode applies every host key in the same action", () => {
  let bridge: Bridge;
  let confirm: ReturnType<typeof vi.fn>;
  const make = (): SettingsController => new SettingsController({
    bridge, ui: { confirm: confirm as never, openExternal: vi.fn() as never }, inspect: inspectKey,
    isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
  });
  beforeEach(() => {
    stub.reset();
    stub.defaults[KEY] = "default";
    stub.defaults["claudeCode.allowDangerouslySkipPermissions"] = false;
    bridge = new Bridge();
    confirm = vi.fn(async () => true);
  });

  it("writes the editor key when a non-weakening mode is selected, and shows no apply button", async () => {
    stub.user[KEY] = "acceptEdits";
    bridge.sealed = "auto";
    const controller = make();
    await controller.handle({ type: "ready" });
    expect(controller.current().approvals!.hostToolsMatch).toBe(false);
    const next = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(stub.user[KEY]).toBe("default");
    expect(confirm).not.toHaveBeenCalled();
    expect(bridge.recorded).toHaveLength(1);
    expect(next.approvals!.hostToolsMatch).toBe(true);
    expect(next.approvals!.mismatches).toEqual([]);
    expect(bridge.shows.at(-1)).toMatchObject({ [KEY]: "default" });
  });

  it("removes the editor key for Auto after the confirmation, and shows no apply button", async () => {
    stub.user[KEY] = "default";
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(confirm).toHaveBeenCalledOnce();
    expect(stub.user[KEY]).toBeUndefined();
    expect(bridge.recorded[0]).toMatchObject({ removed: true });
    expect(next.approvals!.hostToolsMatch).toBe(true);
  });

  it("writes bypass for Fully automated after the confirmation, and shows no apply button", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "full-auto", tool: null });
    expect(confirm).toHaveBeenCalledOnce();
    expect(stub.user[KEY]).toBe("bypassPermissions");
    expect(next.approvals!.hostToolsMatch).toBe(true);
  });

  it("writes nothing to the editor when the confirmation is declined", async () => {
    confirm = vi.fn(async () => false);
    stub.user[KEY] = "default";
    const controller = make();
    await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    expect(stub.user[KEY]).toBe("default");
    expect(stub.updates).toEqual([]);
  });

  it("shows the apply button with the reason when the editor key is edited by hand afterward", async () => {
    const controller = make();
    await controller.handle({ type: "ready" });
    await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    stub.user[KEY] = "plan";
    const next = await controller.refresh(true);
    expect(next.approvals!.hostToolsMatch).toBe(false);
    expect(next.approvals!.mismatches).toEqual([`Claude Code in VS Code and Cursor: ${KEY} is "plan", expected "default"`]);
  });

  it("reports the reason and leaves the previous mode when VS Code refuses the write", async () => {
    stub.failUpdate.add(KEY);
    stub.user[KEY] = "acceptEdits";
    bridge.sealed = "auto";
    const controller = make();
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    const text = [next.notice?.text, ...(next.notice?.lines ?? [])].join(" ");
    expect(text).toContain("stub refused to update");
    expect(stub.user[KEY]).toBe("acceptEdits");
  });
});

describe("the apply button and the host note in the panel", () => {
  let app: HTMLElement;
  let panel: { render(m: ViewModel): void };
  beforeEach(() => {
    document.body.innerHTML = '<div id="app"></div>';
    app = document.getElementById("app")!;
    panel = panelModule.createPanel(document, () => undefined);
  });

  async function modelFor(over: { hostToolsMatch?: boolean; mismatches?: string[]; rows?: NonNullable<ViewModel["approvals"]>["rows"] }): Promise<ViewModel> {
    stub.reset();
    stub.defaults[KEY] = "default";
    const bridge = new Bridge();
    const controller = new SettingsController({
      bridge, ui: { confirm: (async () => true) as never, openExternal: vi.fn() as never }, inspect: inspectKey,
      isTrusted: () => true, project: () => "C:\\work\\project", profile: () => "Default", platform: "windows",
    });
    const built = await controller.handle({ type: "ready" });
    Object.assign(built.approvals!, over);
    return built;
  }

  it("offers the button when a key differs, without a list of the differing keys", async () => {
    panel.render(await modelFor({ hostToolsMatch: false, mismatches: ["Claude Code in VS Code and Cursor: x is 1, expected 2"] }));
    expect(app.querySelector("#approvals-mismatches")).toBeNull();
    expect(app.textContent).not.toContain("x is 1, expected 2");
    expect([...app.querySelectorAll("button")].some((b) => b.textContent === "Apply to host tools")).toBe(true);
  });

  it("shows no button and no list when every key matches", async () => {
    panel.render(await modelFor({ hostToolsMatch: true, mismatches: [] }));
    expect(app.querySelector("#approvals-mismatches")).toBeNull();
    expect([...app.querySelectorAll("button")].some((b) => b.textContent === "Apply to host tools")).toBe(false);
  });

  it("draws no per-host line and no step the person must do by hand", async () => {
    const rows = [
      { host: "codex", label: "Codex", line: "Codex: select Custom (config.toml) in Codex once.", timing: "Manual", observed: null },
      { host: "cursor", label: "Cursor", line: "Cursor: set the mode in Cursor itself.", timing: "Manual", observed: null },
    ];
    panel.render(await modelFor({ hostToolsMatch: true, rows }));
    expect(app.querySelector("#approvals-rows")).toBeNull();
    expect(app.textContent).not.toMatch(/select Custom|in Cursor itself|once\./);
  });

  it("draws no list at all when no host has a step", async () => {
    panel.render(await modelFor({ hostToolsMatch: true, rows: [] }));
    expect(app.querySelector("#approvals-rows")).toBeNull();
  });
});

describe("the Approval mode section while a mode is being applied", () => {
  let app: HTMLElement;
  let posted: unknown[];
  let panel: { render(m: ViewModel): void };
  beforeEach(() => {
    stub.reset();
    stub.defaults[KEY] = "default";
    document.body.innerHTML = '<div id="app"></div>';
    app = document.getElementById("app")!;
    posted = [];
    panel = panelModule.createPanel(document, (m) => posted.push(m));
  });

  const make = (bridge: Bridge): SettingsController => new SettingsController({
    bridge, ui: { confirm: (async () => true) as never, openExternal: vi.fn() as never }, inspect: inspectKey,
    isTrusted: () => true, project: () => "C:\work\project", profile: () => "Default", platform: "windows",
  });
  const choice = (value: string): HTMLElement => app.querySelector(`[data-setting='approvals'][data-value='${value}']`)!;
  const applyButton = (): boolean => [...app.querySelectorAll("button")].some((b) => b.textContent === "Apply to host tools");

  it("marks the chosen card Applying, disables the cards, and never draws the apply button while busy", async () => {
    const bridge = new Bridge();
    const controller = make(bridge);
    const seen: ViewModel[] = [];
    controller.onChange((m) => seen.push(structuredClone(m)));
    await controller.handle({ type: "ready" });
    seen.length = 0;
    const gate = { release: () => undefined as void };
    const held = new Promise<void>((resolve) => { gate.release = resolve; });
    const original = bridge.action.bind(bridge);
    bridge.action = async (spec) => { if (!spec.dryRun) { await held; } return original(spec); };
    const pending = controller.handle({ type: "set", control: "approvals", value: "auto", tool: null });
    await vi.waitFor(() => expect(seen.some((m) => m.busy)).toBe(true));
    const busy = seen.find((m) => m.busy)!;
    busy.approvals!.hostToolsMatch = false; // even a stale, mismatching state must not draw the button
    panel.render(busy);
    expect(app.querySelector("#approvals-section, .approvals-section")!.getAttribute("aria-busy")).toBe("true");
    // A choice is never refused while the panel works: it is kept and sent afterwards.
    expect([...app.querySelectorAll("[data-setting='approvals']")].every((n) => n.getAttribute("aria-disabled") !== "true")).toBe(true);
    expect(applyButton()).toBe(false);
    expect(app.querySelector("#approvals-status")).toBeNull();
    gate.release();
    await pending;
  });

  it("shows a spinner at the click, says Applying... only after the card was approved, and keeps a further click until the request ends", async () => {
    const bridge = new Bridge();
    const controller = make(bridge);
    const model = await controller.handle({ type: "ready" });
    panel.render({ ...model, busy: false });
    posted.length = 0;
    choice("auto").click();
    expect(posted).toHaveLength(1);
    // At once, before any answer from the host: a spinner on the pressed choice, and no "Applying".
    expect(choice("auto").getAttribute("data-loading")).toBe("true");
    expect(choice("auto").querySelector(".spinner")).not.toBeNull();
    panel.render({ ...model, busy: true });
    expect(choice("auto").textContent).not.toContain("Applying...");
    // The card is up: the question comes first, with no spinner and no "Applying".
    const card = { id: "c1", title: "Switch to Auto", summary: "Asks only when risky, in every editor.", confirmLabel: "Apply", ratings: [] };
    panel.render({ ...model, busy: true, confirm: card });
    expect(app.textContent).not.toContain("Applying");
    expect(app.querySelector(".approval-choice .spinner")).toBeNull();
    [...app.querySelectorAll<HTMLButtonElement>(".confirm-dialog button")].find((node) => node.textContent === "Apply")!.click();
    panel.render({ ...model, busy: true });
    expect(choice("auto").textContent).toContain("Applying...");
    expect(choice("auto").querySelector(".spinner")).not.toBeNull();
    expect(choice("manual").textContent).not.toContain("Applying...");
    const sets = (): unknown[] => posted.filter((message) => (message as { type: string }).type === "set");
    choice("full-auto").click();
    expect(sets()).toHaveLength(1);
    expect(choice("full-auto").getAttribute("aria-checked")).toBe("true");
    panel.render({ ...model, busy: false });
    expect(sets()).toHaveLength(2);
    expect(sets()[1]).toMatchObject({ type: "set", control: "approvals", value: "full-auto" });
  });

  it("draws no success line after the apply", async () => {
    const bridge = new Bridge();
    const controller = make(bridge);
    await controller.handle({ type: "ready" });
    const done = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(done.approvals!.applied).toMatch(/^Saved for: /);
    panel.render(done);
    expect(app.querySelector("#approvals-applied")).toBeNull();
    expect(app.textContent).not.toContain("Saved for");
  });

  it("gives no success line when VS Code refuses the write, and shows the reason", async () => {
    stub.failUpdate.add(KEY);
    stub.user[KEY] = "acceptEdits";
    const bridge = new Bridge();
    bridge.sealed = "auto";
    const controller = make(bridge);
    await controller.handle({ type: "ready" });
    const next = await controller.handle({ type: "set", control: "approvals", value: "manual", tool: null });
    expect(next.approvals?.applied ?? null).toBeNull();
    expect([next.notice?.text, ...(next.notice?.lines ?? [])].join(" ")).toContain("stub refused to update");
    panel.render(next);
    expect(app.querySelector("#approvals-applied")).toBeNull();
  });
});
