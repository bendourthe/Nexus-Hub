// @vitest-environment happy-dom
import * as fs from "node:fs";
import * as os from "node:os";
import { createRequire } from "node:module";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ViewModel, approvalsView, buildModel, errorModel, summarizePreferences } from "../src/viewModel";
import { alertProvidersForEditor, readUsageAlerts, writeUsageAlert } from "../src/usageAlerts";
import { approvalsReport, explains, layers, showReport } from "./fixtures";

const require = createRequire(import.meta.url);
const panelModule = require("../media/panel.js") as {
  createPanel(doc: Document, post: (m: unknown) => void): { render(m: ViewModel): void; onMessage(m: unknown): void; drafts: Record<string, string> };
  boot(win: unknown): unknown;
};
let posted: Record<string, unknown>[];
let app: HTMLElement;
let panel: ReturnType<typeof panelModule.createPanel>;

function fresh(over: Partial<ViewModel> = {}, trusted = true): ViewModel {
  const model = buildModel({ report: showReport(), explains: explains(), inspect: (k) => layers(k), trusted, profile: "Default" });
  const guard = model.controls.find((c) => c.id === "git_guardrails")!;
  for (const id of ["git_safety", "secret_scan", "edit_preservation", "large_file_warning"]) {
    model.controls.push({ ...guard, id, label: id, rows: guard.rows.map((row) => ({ ...row, value: "on", state: "in-effect" })) });
  }
  const effort = model.controls.find((c) => c.id === "effort")!;
  effort.choices = ["low", "medium", "high", "xhigh", "max", "ultra"];
  effort.rows.push({ ...effort.rows.find((row) => row.tool === "codex")!, tool: "internal", toolLabel: "Nexus-Hub", value: "high", state: "in-effect" });
  Object.assign(model, over);
  model.preferences = summarizePreferences(model);
  return model;
}
function button(label: string): HTMLButtonElement {
  const found = [...app.querySelectorAll<HTMLButtonElement>("button")].find((node) => node.textContent === label || (node.getAttribute("aria-labelledby") && app.querySelector("#" + node.getAttribute("aria-labelledby"))?.textContent === label));
  if (!found) { throw new Error(`Button not found: ${label}`); }
  return found;
}
function pick(value: string): void {
  app.querySelector<HTMLButtonElement>(`[role='radio'][data-value='${value}']`)?.click();
}
beforeEach(() => {
  document.body.innerHTML = '<main id="app" data-logo="vscode-webview://x/logo.png"></main><div id="live-status" role="status" aria-live="polite"></div><div id="live-alert" role="alert" aria-live="assertive"></div>';
  app = document.getElementById("app")!;
  posted = [];
  panel = panelModule.createPanel(document, (m) => void posted.push(m as Record<string, unknown>));
});

describe("shared settings view", () => {
  it("shows no status text, connection errors or Details block in the effort card", () => {
    panel.render(fresh({ liveEffort: { connected: 1, applied: 0, reloadRequired: true, error: "Native update refused." }, effortEffect: ["Codex: requested High; 0 of 1 session acknowledged it."], liveLines: ["Claude Code Fast: requested on."], tabNotes: ["Manual step."], uiEffort: { reloadRequired: false, errors: [], pending: ["pending build"], notes: ["restored file"] } } as Partial<ViewModel>));
    const section = app.querySelector(".effort-section")!;
    expect(app.querySelector("#effort-title")?.textContent).toBe("Global effort level");
    expect(section.querySelector(".connection-errors, .effort-effect, .vendor-state, .feature-state, .fast-state, details")).toBeNull();
    expect(app.textContent).not.toMatch(/Native update refused|requested High|pending build|restored file|Manual step/);
    expect(app.querySelector("#effort-status, .save-state")).toBeNull();
  });
  it("keeps Refresh in the Version section and posts refresh", () => {
    panel.render(fresh());
    expect(app.querySelector("header")?.textContent).toBe("Nexus Hub");
    expect(app.querySelector(".version-section")!.contains(button("Refresh"))).toBe(true);
    expect(app.querySelector(".effort-section details")).toBeNull();
    button("Refresh").click();
    expect(posted).toEqual([{ type: "refresh" }]);
  });
  it.each(["low", "max", "ultra"])("saves %s and positions the endpoint fill", (value) => {
    const model = fresh();
    model.controls.find((c) => c.id === "effort")!.rows.find((row) => row.tool === "internal")!.value = value;
    model.preferences = summarizePreferences(model);
    panel.render(model);
    expect(app.querySelector("[aria-checked='true'][role='radio']")?.getAttribute("data-value")).toBe(value);
    expect(app.querySelector<HTMLElement>(".effort-choices")!.style.getPropertyValue("--effort-fill")).toBe(value === "low" ? "0%" : value === "ultra" ? "100%" : "80%");
    panel.render(fresh());
    pick(value);
    expect(posted.at(-1)).toEqual({ type: "set", control: "effort", value, tool: null });
  });
  it("shows one effort selector, Fast mode and five guardrails without platform rows", () => {
    panel.render(fresh());
    expect(app.querySelector("h1")?.textContent).toBe("Nexus Hub");
    expect(app.querySelector("select")).toBeNull();
    expect(app.querySelectorAll("[role='radiogroup']")).toHaveLength(1);
    expect(app.querySelectorAll("[role='radio']")).toHaveLength(6);
    expect(app.querySelectorAll(".setting-list button[role='switch']")).toHaveLength(5);
    expect(app.querySelector(".effort-section button[data-setting='fast']")).toBeTruthy();
    expect(app.querySelector("table, input[type='text']")).toBeNull();
    expect(app.querySelector(".effort-choices")?.textContent).not.toMatch(/Claude Code|Codex|Copilot|Default model|attribution|Every tool|Current value|settings\.json/);
    expect(app.querySelector("img")?.getAttribute("src")).toBe("vscode-webview://x/logo.png");
    expect(app.querySelector("img")?.getAttribute("alt")).toBe("");
    expect(app.querySelector(".engine-update")).toBeNull();
    expect(app.querySelector(".effort-value")).toBeNull();
  });
  it("draws no per-tool Fast lines or apply actions, whatever the vendor files hold", () => {
    const rows = [
      {host: "claude", label: "Claude Code", vendor: "off", timing: "Next session", differs: true, outside: false, note: "Claude Code: Fast is off in its own setting; the Nexus switch is on."},
      {host: "codex", label: "Codex", vendor: "on", timing: "Next session", differs: false, outside: false, note: "Codex: Fast is on in its own setting."},
    ];
    panel.render({...fresh(), sessionDefaults: {fastMode: true, fastRevision: "r", codexTabs: true}, fast: {nexus: "on", rows}} as ViewModel);
    expect(app.querySelector(".fast-row, .fast-state")).toBeNull();
    expect(app.textContent).not.toMatch(/in its own setting|Next session/);
    expect([...app.querySelectorAll("button")].some((node) => node.getAttribute("data-setting") === "applyFast")).toBe(false);
  });
  it("draws the spinner in the click handler, before any message goes to the host", () => {
    const seen: { type: unknown; spinner: boolean }[] = [];
    const app2 = app;
    const spy = panelModule.createPanel(document, (m) => { seen.push({ type: (m as { type?: unknown }).type, spinner: !!app2.querySelector("[data-loading] .spinner") }); });
    const model = { ...fresh(), codexAvailable: true, sessionDefaults: { fastMode: false, fastRevision: "first", codexTabs: true } };
    spy.render(model);
    app.querySelector<HTMLButtonElement>("[data-setting='fast']")!.click();
    app.querySelector<HTMLButtonElement>("[data-setting='effort'][data-value='xhigh']")!.click();
    app.querySelector<HTMLButtonElement>("[data-setting='approvals'][data-value='auto']")?.click();
    expect(seen.length).toBeGreaterThanOrEqual(1);
    expect(seen.find((entry) => entry.type === "setFastMode")?.spinner).toBe(true);
    // A choice made while the host is still working is queued: its spinner is already on the control.
    expect(app.querySelector("[data-loading] .spinner")).not.toBeNull();
  });
  it("posts strict Fast and Codex tab preferences without changing effort or exposing provider selectors", () => {
    const model = {...fresh(), codexAvailable: true, sessionDefaults: {fastMode: false, fastRevision: "first", codexTabs: true}};
    panel.render(model);
    app.querySelector<HTMLButtonElement>("[data-setting='fast']")!.click();
    expect(posted.at(-1)).toEqual({type: "setFastMode", value: true});
    panel.render({...model, sessionDefaults: {...model.sessionDefaults, fastMode: true}});
    app.querySelector<HTMLButtonElement>("[data-setting='codexTabs']")!.click();
    expect(posted.at(-1)).toEqual({type: "setCodexTabs", value: false});
    expect(app.querySelector(".effort-section [data-setting='fast']")).toBeTruthy();
    expect(app.querySelector(".editor-section [data-setting='codexTabs']")).toBeTruthy();
    const editor = app.querySelector(".editor-section")!.textContent!;
    expect(editor).toContain("Open Codex in a new tab");
    expect(editor).toContain("Opens beside the current file. Off keeps Codex in the side bar.");
    expect(editor).not.toContain("beside current editor");
  });
  it("keeps all five guardrails visible when an old engine lacks four controls", () => {
    const oldModel = buildModel({ report: showReport(), explains: explains(), inspect: (k) => layers(k), trusted: true, profile: "Default" });
    panel.render(oldModel);
    const switches = [...app.querySelectorAll<HTMLButtonElement>(".setting-list button[role='switch']")];
    expect(switches).toHaveLength(5);
    expect(switches.filter((node) => node.disabled)).toHaveLength(4);
    expect(button("Block Git bypass flags").disabled).toBe(false);
    expect(app.querySelectorAll(".engine-update")).toHaveLength(1);
    expect(app.querySelector(".engine-update")?.textContent).toBe("Update the Nexus-Hub settings engine to use all guardrail switches.");
    expect(document.getElementById("live-status")?.textContent).toContain("Update the Nexus-Hub settings engine");
    for (const node of switches.filter((item) => item.disabled)) { node.click(); }
    expect(posted).toEqual([]);
    expect(app.querySelector(".effort-choices")?.textContent).not.toMatch(/Claude Code|Codex|Copilot/);
  });
  it("starts at the saved shared choice instead of an overriding platform value", () => {
    const model = fresh();
    model.controls.find((c) => c.id === "effort")!.rows.find((row) => row.tool === "internal")!.value = "low";
    model.preferences = summarizePreferences(model);
    panel.render(model);
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("low");
    expect(app.querySelector("#effort-status")).toBeNull();
  });
  it("auto-saves a changed effort once for all tools", () => {
    panel.render(fresh());
    pick("medium");
    expect(posted).toEqual([{ type: "set", control: "effort", value: "medium", tool: null }]);
    expect(app.querySelector(".save-state")).toBeNull();
    pick("low");
    expect(posted).toHaveLength(1);
  });
  it("keeps a native mapped effort in sync when a preference summary is absent", () => {
    const model = fresh();
    const effort = model.controls.find((c) => c.id === "effort")!;
    const shared = { ...effort.rows.find((row) => row.tool === "internal")!, value: "ultra" };
    const native = { ...effort.rows.find((row) => row.tool === "codex")!, value: "xhigh", state: "in-effect" as const, matchesDefault: true };
    effort.rows = [shared, native];
    delete model.preferences;
    panel.render(model);
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("ultra");
    expect(app.querySelector("#effort-status")).toBeNull();
  });
  it("leaves the effort bar unselected when no shared or common default exists", () => {
    const model = fresh();
    model.controls.find((c) => c.id === "effort")!.rows.forEach((row) => { row.value = null; row.layerValue = null; });
    model.preferences = summarizePreferences(model);
    panel.render(model);
    expect(app.querySelector("[role='radio'][aria-checked='true']")).toBeNull();
    expect(app.querySelector("[role='radiogroup']")?.getAttribute("aria-labelledby")).toBe("effort-title");
  });
  it("does not send invalid choices", () => {
    const model = fresh();
    model.controls.find((c) => c.id === "effort")!.choices.push("bogus");
    panel.render(model);
    expect(app.querySelector("[data-value='bogus']")).toBeNull();
    pick("bogus");
    expect(posted).toEqual([]);
  });
  it("sends an explicit off request and waits for readback before changing a switch", () => {
    panel.render(fresh());
    const toggle = button("Git safety");
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    toggle.click();
    expect(posted).toEqual([{ type: "set", control: "git_safety", value: "off", tool: null }]);
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    toggle.click();
    expect(posted).toHaveLength(1);
    const changed = fresh();
    changed.controls.find((c) => c.id === "git_safety")!.rows[0]!.value = "off";
    panel.render(changed);
    expect(button("Git safety").getAttribute("aria-checked")).toBe("false");
  });
  it("keeps the existing bypass guard off by default and can enable it", () => {
    panel.render(fresh());
    const toggle = button("Block Git bypass flags");
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    toggle.click();
    expect(posted.at(-1)).toEqual({ type: "set", control: "git_guardrails", value: "on", tool: null });
  });
  it("shows default-on guards as on before a preference has been written", () => {
    const model = fresh();
    const guard = model.controls.find((c) => c.id === "secret_scan")!;
    guard.rows[0]!.state = "tool-default";
    guard.rows[0]!.value = null;
    panel.render(model);
    expect(button("Secret scanning").getAttribute("aria-checked")).toBe("true");
  });
  it("disables unreadable guardrails instead of pretending their state is known", () => {
    const model = fresh();
    model.controls.find((c) => c.id === "secret_scan")!.rows[0]!.state = "cannot-detect";
    panel.render(model);
    expect(button("Secret scanning").disabled).toBe(true);
    button("Secret scanning").click();
    expect(posted).toEqual([]);
    expect(app.textContent).toContain("Unavailable. Refresh");
  });
  it("names every switch and associates its description", () => {
    panel.render(fresh());
    for (const toggle of app.querySelectorAll("[role='switch']")) {
      const name = app.querySelector("#" + toggle.getAttribute("aria-labelledby"));
      const description = app.querySelector("#" + toggle.getAttribute("aria-describedby"));
      expect(name?.textContent).toBeTruthy();
      expect(description?.textContent).toBeTruthy();
      expect(toggle.tagName).toBe("BUTTON");
    }
    expect(app.querySelector("[role='radiogroup']")?.getAttribute("aria-labelledby")).toBe("effort-title");
  });
  it("draws no coverage footer and no persistent warning", () => {
    panel.render(fresh());
    expect(app.querySelector("#effort-status, .compatibility")).toBeNull();
    expect(app.querySelector(".notice[data-level=warn]")).toBeNull();
    expect(app.querySelector("table")).toBeNull();
  });
  it("keeps success feedback out of the visual panel", () => {
    panel.render(fresh({ notice: { level: "info", text: "Saved.", lines: ["private setting detail"] } }));
    expect(app.querySelector(".notice")).toBeNull();
    expect(document.getElementById("live-status")?.textContent).toBe("Saved.");
    expect(app.textContent).not.toContain("private setting detail");
  });
  it("keeps error details folded and inserts hostile data as text", () => {
    panel.render(fresh({ notice: { level: "error", text: '<img src=x onerror="bad()">', lines: ["<script>bad()</script>"] } }));
    expect(app.querySelector("script, img[src='x']")).toBeNull();
    expect(app.querySelector<HTMLDetailsElement>("details")!.open).toBe(false);
    expect(app.querySelector(".notice")?.textContent).toContain("<script>bad()</script>");
    expect(document.getElementById("live-alert")?.textContent).toContain("<img");
  });
  it("announces a notice once and clears it when the notice disappears", () => {
    panel.render(fresh({ notice: { level: "warn", text: "Not applied." } }));
    expect(document.getElementById("live-status")?.textContent).toBe("Not applied.");
    panel.render(fresh());
    expect(document.getElementById("live-status")?.textContent).toBe("");
  });
});

describe("workspace, busy and focus handling", () => {
  it("uses one tab stop and supports arrow, Home and End selection", () => {
    for (const [key, value] of [["ArrowRight", "xhigh"], ["ArrowLeft", "medium"], ["Home", "low"], ["End", "ultra"]]) {
      panel.render(fresh({ busy: true })); panel.render(fresh());
      const selected = app.querySelector<HTMLButtonElement>("[role='radio'][aria-checked='true']")!;
      expect(app.querySelectorAll("[role='radio'][tabindex='0']")).toHaveLength(1);
      selected.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
      expect(posted.at(-1)).toEqual({ type: "set", control: "effort", value, tool: null });
      expect(document.activeElement?.getAttribute("data-value")).toBe(value);
    }
  });
  it("does not save the current choice again", () => {
    panel.render(fresh());
    pick("high");
    expect(posted).toEqual([]);
  });
  it("allows only refresh in a read-only workspace", () => {
    panel.render(fresh({}, false));
    expect(app.textContent).toContain("Trust this workspace");
    expect([...app.querySelectorAll<HTMLButtonElement>("[role='switch']")].every((node) => node.disabled)).toBe(true);
    expect([...app.querySelectorAll<HTMLButtonElement>("[role='radio']")].every((node) => node.disabled)).toBe(true);
    button("Refresh").click();
    expect(posted).toEqual([{ type: "refresh" }]);
  });
  it("keeps controls usable while busy: a choice is kept and sent when the request ends, and refresh is ignored", () => {
    panel.render(fresh({ busy: true }));
    expect(app.getAttribute("aria-busy")).toBe("true");
    expect([...app.querySelectorAll<HTMLButtonElement>("[role='radio']")].every((node) => !node.disabled && node.getAttribute("aria-disabled") !== "true")).toBe(true);
    button("Refresh").click();
    pick("medium");
    pick("low");
    expect(posted).toEqual([]);
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("low");
    panel.render(fresh());
    expect(posted).toEqual([{ type: "set", control: "effort", value: "low", tool: null }]);
  });
  it("never drops a click: 60 quick clicks while the host answers slowly end on the last one", () => {
    const values = ["low", "medium", "high", "xhigh", "max", "ultra"];
    panel.render(fresh());
    for (let index = 0; index < 60; index += 1) {
      pick(values[index % 6]!);
      // The host answers every request: busy, then idle, with the value it now holds.
      const sent = posted.at(-1) as { value?: string } | undefined;
      const held = fresh({ busy: true }); panel.render(held);
      const done = fresh(); const effort = done.controls.find((c) => c.id === "effort")!; effort.rows.find((row) => row.tool === "internal")!.value = sent?.value ?? "high"; done.preferences = summarizePreferences(done);
      panel.render(done);
    }
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("ultra");
    expect(posted.length).toBeGreaterThan(0);
  }, 20000);
  it("keeps the shown choice at once and sends the latest one when the request ends", () => {
    panel.render(fresh());
    pick("medium");
    expect(posted).toHaveLength(1);
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("medium");
    pick("max"); pick("low");
    expect(posted).toHaveLength(1);
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("low");
    panel.render(fresh({ busy: true }));
    expect(posted).toHaveLength(1);
    panel.render(fresh());
    expect(posted.at(-1)).toEqual({ type: "set", control: "effort", value: "low", tool: null });
  });
  it("keeps a sent choice shown through a stale idle render until its own request has run", () => {
    panel.render(fresh());
    pick("medium");
    panel.render(fresh({ busy: true }));
    pick("max");
    panel.render(fresh({ busy: true }));
    panel.render(fresh());
    expect(posted.at(-1)).toEqual({ type: "set", control: "effort", value: "max", tool: null });
    // A background re-read ends before the request of "max" starts: the stop stays on max.
    panel.render(fresh({ notice: { level: "info", text: "x" } }));
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("max");
    panel.render(fresh({ busy: true }));
    panel.render(fresh());
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("high");
  });
  it("redraws only when the shown model changed, and not under a pressed pointer", () => {
    panel.render(fresh());
    const first = app.querySelector("[role='radio']")!;
    panel.render(fresh());
    expect(app.querySelector("[role='radio']")).toBe(first);
    document.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    panel.render(fresh({ busy: true }));
    expect(app.querySelector("[role='radio']")).toBe(first);
    document.dispatchEvent(new Event("pointerup", { bubbles: true }));
    return new Promise<void>((resolve) => setTimeout(() => { expect(app.querySelector("[role='radio']")).not.toBe(first); resolve(); }, 5));
  });
  it("keeps effort focus through saving and restores a cancelled choice from readback", () => {
    panel.render(fresh());
    app.querySelector<HTMLButtonElement>("[data-value='medium']")!.focus();
    pick("medium");
    panel.render(fresh({ busy: true }));
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("medium");
    panel.render(fresh({ notice: { level: "info", text: "Cancelled. Nothing was written." } }));
    expect(app.querySelector("[role='radio'][aria-checked='true']")?.getAttribute("data-value")).toBe("high");
    expect(document.activeElement?.getAttribute("data-focus")).toBe("effort:medium");
  });
  it("preserves switch focus across readback", () => {
    panel.render(fresh());
    button("Protect my edits").focus();
    panel.render(fresh({ busy: true }));
    panel.render(fresh());
    expect(document.activeElement?.getAttribute("data-focus")).toBe("toggle:edit_preservation");
  });
  it("falls back to Details when the focused setting disappears", () => {
    panel.render(fresh());
    button("Protect my edits").focus();
    const model = fresh();
    model.controls = model.controls.filter((c) => c.id !== "edit_preservation");
    panel.render(model);
    expect(document.activeElement?.getAttribute("data-focus")).toBe("refresh");
  });
  it("puts focus back without moving the page", () => {
    panel.render(fresh());
    button("Refresh").focus();
    const calls = vi.spyOn(HTMLElement.prototype, "focus");
    try {
      panel.render(fresh({ hubVersion: "9.9.9" }));
      expect(calls.mock.calls).toEqual([[{ preventScroll: true }]]);
    } finally { calls.mockRestore(); }
  });
  it("returns to the same control, or to the open card, when the person comes back after a redraw", () => {
    const card = { id: "c1", origin: "fast", title: "Turn on Fast mode", summary: "Faster.", confirmLabel: "Turn on", ratings: [] } as unknown as ViewModel["confirm"];
    panel.render(fresh());
    app.querySelector<HTMLButtonElement>("[data-focus='session:fast']")!.focus();
    const away = vi.spyOn(document, "hasFocus").mockReturnValue(false);
    try {
      panel.render(fresh({ hubVersion: "9.9.8" }));
      panel.render(fresh({ hubVersion: "9.9.9" }));
      expect(document.activeElement).toBe(document.body);
      window.dispatchEvent(new Event("focus"));
      expect(document.activeElement?.getAttribute("data-focus")).toBe("session:fast");
      panel.render(fresh({ confirm: card }));
      window.dispatchEvent(new Event("focus"));
      expect(document.activeElement).toBe(app.querySelector(".confirm-dialog"));
    } finally { away.mockRestore(); }
  });
  it("does not take focus from outside the panel", () => {
    panel.render(fresh());
    (document.body as HTMLElement).focus();
    panel.render(fresh({ busy: true }));
    expect(document.activeElement).toBe(document.body);
  });
  it("shows an actionable error and leaves refresh available", () => {
    panel.render(errorModel("Default", "windows", { title: "Engine unavailable", message: "Could not read settings.", command: "python cli settings show", fix: "Install the engine." }));
    expect(app.querySelector("[role='alert'] h2")?.textContent).toBe("Engine unavailable");
    expect(app.querySelector("select, [role='switch']")).toBeNull();
    button("Refresh").click();
    expect(posted).toEqual([{ type: "refresh" }]);
  });
  it("distinguishes loading from an empty report", () => {
    panel.render(fresh({ controls: [], busy: true }));
    expect(app.textContent).toContain("Loading settings...");
    panel.render(fresh({ controls: [] }));
    expect(app.textContent).toContain("No settings were reported");
  });
});

describe("webview protocol", () => {
  it("ignores incomplete and unrelated render messages", () => {
    for (const message of [null, { type: "render" }, { type: "other", model: fresh() }, { type: "render", model: { controls: null } }]) { panel.onMessage(message); }
    expect(app.querySelector("h1")).toBeNull();
    panel.onMessage({ type: "render", model: fresh() });
    expect(app.querySelector("h1")).not.toBeNull();
  });
  it("boots once and asks the host to render", () => {
    const post = vi.fn();
    const listeners: Record<string, (event: { data: unknown }) => void> = {};
    panelModule.boot({ document, acquireVsCodeApi: () => ({ postMessage: post }), addEventListener: (name: string, cb: (event: { data: unknown }) => void) => void (listeners[name] = cb) });
    expect(post).toHaveBeenCalledWith({ type: "ready" });
    listeners.message!({ data: { type: "render", model: fresh() } });
    expect(app.querySelector("[role='radiogroup']")).not.toBeNull();
  });
  it("does not build HTML strings, invoke eval, or contact a network", () => {
    const source = fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "../media/panel.js"), "utf8");
    expect(source).not.toMatch(/innerHTML|outerHTML|insertAdjacentHTML|\beval\(|\bfetch\(|XMLHttpRequest/);
  });
});


it("does not offer replacement sessions as a live-update workaround", () => {
  const model = fresh({ codexAvailable: true, uiEffort: { reloadRequired: false, errors: [] } });
  model.preferences!.needsAttention = false;
  panel.render(model);
  expect(app.querySelector("#effort-status")).toBeNull();
  expect(app.querySelector(".native-action")).toBeNull();
  expect(posted).toEqual([]);
  model.uiEffort!.reloadRequired = true; panel.render(model);
  expect(app.querySelector("#effort-status")).toBeNull();
});

it("groups provider restart buttons under Extensions and sends only provider identifiers", () => {
  panel.render(fresh({codexAvailable: true, sessionDefaults: {fastMode: false, fastRevision: "initial", codexTabs: true}}));
  expect(app.querySelector("#editor-title")?.textContent).toBe("Extensions");
  app.querySelector<HTMLButtonElement>("[aria-label='Restart Claude Code']")!.click();
  expect(posted).toEqual([{type: "restartExtension", provider: "claude"}]);
  panel.render(fresh({codexAvailable: true, sessionDefaults: {fastMode: false, fastRevision: "initial", codexTabs: true}}));
  app.querySelector<HTMLButtonElement>("[aria-label='Restart Codex']")!.click();
  expect(posted.at(-1)).toEqual({type: "restartExtension", provider: "codex"});
});

it("keeps Codex navigation and restart in the Codex group, separate from Claude", () => {
  panel.render(fresh({codexAvailable: true}));
  const groups = app.querySelectorAll(".extension-group");
  expect(groups).toHaveLength(2);
  expect(groups[1].querySelector("h3")?.textContent).toBe("Codex");
  expect(groups[1].querySelector("[data-setting='codexTabs']")).not.toBeNull();
  expect(groups[1].querySelector("[aria-label='Restart Codex']")).not.toBeNull();
  expect(groups[0].querySelector("h3")?.textContent).toBe("Claude Code");
  expect(groups[0].querySelector("[data-setting='codexTabs']")).toBeNull();
});

it("shows a prominent mixed master and lets it enable every provider", () => {
  panel.render(fresh({usageAlerts: {claude:true,codex:false,copilot:false,cursor:false,gemini:false}}));
  const master = app.querySelector<HTMLButtonElement>("[data-setting='alert-all']")!;
  expect(master.getAttribute("aria-checked")).toBe("mixed"); expect(master.closest(".alerts-master")).not.toBeNull();
  master.click(); expect(posted.at(-1)).toEqual({type:"setUsageAlert",provider:"all",enabled:true});
  panel.render(fresh({usageAlerts: {claude:true,codex:true,copilot:true,cursor:true,gemini:true}}));
  app.querySelector<HTMLButtonElement>("[data-setting='alert-all']")!.click(); expect(posted.at(-1)).toEqual({type:"setUsageAlert",provider:"all",enabled:false});
  panel.render(fresh()); app.querySelector<HTMLButtonElement>("[data-setting='alert-codex']")!.click();
  expect(posted.at(-1)).toEqual({type:"setUsageAlert",provider:"codex",enabled:false});
});

it("shows only VS Code providers and ignores hidden providers in the master state", () => {
  panel.render(fresh({usageAlertProviders: ["claude","codex","copilot"], usageAlerts: {claude:true,codex:true,copilot:true,cursor:false,gemini:false}}));
  expect(app.querySelectorAll(".alerts-list .setting-row")).toHaveLength(3);
  expect(app.querySelector("[data-setting='alert-cursor']")).toBeNull();
  expect(app.querySelector("[data-setting='alert-gemini']")).toBeNull();
  expect(app.querySelector("[data-setting='alert-all']")?.getAttribute("aria-checked")).toBe("true");
  expect(app.querySelector(".alerts-master .hint")?.textContent).toBe("3 of 3 enabled");
});
it.each(["cursor", "gemini"] as const)("shows only the master for %s and follows its provider", provider => {
  panel.render(fresh({usageAlertProviders: [provider], usageAlerts: {claude:true,codex:true,copilot:true,cursor:false,gemini:false}}));
  expect(app.querySelector(".alerts-list")).toBeNull();
  const master = app.querySelector<HTMLButtonElement>("[data-setting='alert-all']")!;
  expect(master.getAttribute("aria-checked")).toBe("false");
  expect(app.querySelectorAll(".usage-alerts-section button")).toHaveLength(1);
  master.click(); expect(posted.at(-1)).toEqual({type:"setUsageAlert",provider:"all",enabled:true});
});

it("drives the VS Code master 2/3, 3/3, 0/3, 3/3 through the real preference file and leaves other hosts untouched", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-master-")), file = path.join(dir, "usage-alerts.json");
  try {
    const scope = alertProvidersForEditor("Visual Studio Code");
    fs.writeFileSync(file, JSON.stringify({claude: true, codex: false, copilot: true, cursor: false, gemini: true}, null, 2) + "\n");
    const offHost = (): string => JSON.stringify([readUsageAlerts(file).cursor, readUsageAlerts(file).gemini]);
    const before = offHost();
    const view = (): void => panel.render(fresh({usageAlertProviders: scope, usageAlerts: readUsageAlerts(file)}));
    const click = (): void => {
      app.querySelector<HTMLButtonElement>("[data-setting='alert-all']")!.click();
      const message = posted.at(-1) as {provider: "all"; enabled: boolean};
      writeUsageAlert(file, message.provider, message.enabled, scope); view();
    };
    view();
    const count = (): string => app.querySelector(".alerts-master .hint")!.textContent!;
    const master = (): string => app.querySelector("[data-setting='alert-all']")!.getAttribute("aria-checked")!;
    expect([count(), master()]).toEqual(["2 of 3 enabled", "mixed"]);
    click(); expect([count(), master()]).toEqual(["3 of 3 enabled", "true"]);
    click(); expect([count(), master()]).toEqual(["0 of 3 enabled", "false"]);
    click(); expect([count(), master()]).toEqual(["3 of 3 enabled", "true"]);
    expect(offHost()).toBe(before);
    expect(app.querySelectorAll(".alerts-list [role='switch']")).toHaveLength(3);
    for (const provider of scope) { expect(app.querySelector("#label-alert-" + provider)).not.toBeNull(); }
  } finally { fs.rmSync(dir, {recursive: true, force: true}); }
});
it.each([["Cursor", "cursor"], ["Antigravity", "gemini"]] as const)("labels the single %s master by its provider only and leaves other hosts untouched", (editor, provider) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-master-")), file = path.join(dir, "usage-alerts.json");
  try {
    const scope = alertProvidersForEditor(editor);
    fs.writeFileSync(file, JSON.stringify({claude: false, codex: true, copilot: false, cursor: true, gemini: true}));
    const others = (): string => JSON.stringify(Object.entries(readUsageAlerts(file)).filter(([key]) => key !== provider));
    const before = others();
    for (const expected of ["false", "true"]) {
      panel.render(fresh({usageAlertProviders: scope, usageAlerts: readUsageAlerts(file)}));
      expect(app.querySelectorAll(".usage-alerts-section button")).toHaveLength(1);
      expect(app.querySelector(".alerts-master .hint")).toBeNull();
      app.querySelector<HTMLButtonElement>("[data-setting='alert-all']")!.click();
      const message = posted.at(-1) as {provider: "all"; enabled: boolean};
      expect(String(message.enabled)).toBe(String(expected === "false" ? false : true));
      writeUsageAlert(file, message.provider, message.enabled, scope);
    }
    expect(others()).toBe(before);
  } finally { fs.rmSync(dir, {recursive: true, force: true}); }
});

it("omits the Extensions section when the editor does not use provider extensions", () => {
  panel.render(fresh({codexAvailable:true,editorCapabilities:{extensionSettings:false,fastMode:true}}));
  expect(app.querySelector(".editor-section")).toBeNull();
  expect(app.querySelector("[data-setting='codexTabs']")).toBeNull();
  expect(app.querySelector("[aria-label='Restart Claude Code']")).toBeNull();
  expect(app.querySelector("[aria-label='Restart Codex']")).toBeNull();
});
it("disables unsupported Fast mode without changing the shared preference", () => {
  panel.render(fresh({editorCapabilities:{extensionSettings:false,fastMode:false},sessionDefaults:{fastMode:true,fastRevision:"saved",codexTabs:true}}));
  const toggle=app.querySelector<HTMLButtonElement>("[data-setting='fast']")!;
  expect(toggle.disabled).toBe(true);
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  expect(toggle.getAttribute("aria-disabled")).toBe("true");
  expect(app.querySelector("#description-fast")?.textContent).toBe("Not available in this editor.");
  toggle.click();expect(posted).toEqual([]);
});

describe("approvals confirmation dialog", () => {
  const confirmView = {
    id: "abcdef0123456789", title: "Switch to Fully automated", summary: "Any command runs unasked, in every editor.", confirmLabel: "Apply",
    ratings: [
      { label: "Speed", level: 5, better: "high", note: "No pauses." },
      { label: "Automation", level: 5, better: "high", note: "Unattended." },
      { label: "Risk", level: 5, better: "low", note: "Runs unasked." },
    ],
  };
  const approvals = approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false);
  function open(): HTMLElement {
    panel.render(fresh({ approvals, confirm: confirmView } as Partial<ViewModel>));
    return app.querySelector<HTMLElement>("[role='dialog']")!;
  }
  it("renders inside the Approval mode section, under its heading, pushing the mode cards down", () => {
    const scrolled = vi.fn();
    (HTMLElement.prototype as unknown as { scrollIntoView: unknown }).scrollIntoView = scrolled;
    const dialog = open();
    const section = app.querySelector(".approvals-section")!;
    expect(section.contains(dialog)).toBe(true);
    expect(app.querySelector(".confirm-backdrop")).toBeNull();
    // The card opens directly under the option that was clicked, inside the list of options.
    expect([...section.children].slice(0, 2).map((node) => node.id)).toEqual(["approvals-title", "approvals"]);
    const group = app.querySelector("#approvals")!; const target = group.querySelector("[aria-checked='true']")!;
    expect(dialog.previousElementSibling).toBe(target);
    expect(document.activeElement).toBe(dialog);
    expect(scrolled).toHaveBeenCalledTimes(1);
    expect([...group.querySelectorAll("button.approval-choice")].every((node) => node.hasAttribute("inert"))).toBe(true);
    expect(app.querySelector(".effort-section")!.hasAttribute("inert")).toBe(true);
    expect(dialog.hasAttribute("inert")).toBe(false);
  });
  describe("the card says which option it is about", () => {
    const fallbackApprovals = approvalsView({ ...showReport(), approvals: approvalsReport("fallback") }, false);
    const cardFor = (value: "manual" | "auto" | "full-auto"): ViewModel["confirm"] => ({ ...confirmView, title: `Switch to ${value}`, value } as ViewModel["confirm"]);
    // The end of an earlier job redraws the panel busy and then idle before the card's own model arrives.
    function clickThenEarlierJobEnds(view: typeof approvals, value: "manual" | "auto" | "full-auto"): HTMLElement {
      panel.render(fresh({ approvals: view }));
      app.querySelector<HTMLButtonElement>(`#approvals button[data-value='${value}']`)!.click();
      panel.render(fresh({ approvals: view, busy: true }));
      panel.render(fresh({ approvals: view, busy: false }));
      panel.render(fresh({ approvals: view, confirm: cardFor(value) }));
      return app.querySelector<HTMLElement>("[role='dialog']")!;
    }
    it.each([["a saved mode", approvals], ["no saved mode", fallbackApprovals]] as const)("places the card under the clicked option with %s", (_name, view) => {
      const dialog = clickThenEarlierJobEnds(view, "manual");
      expect((dialog.previousElementSibling as HTMLElement).getAttribute("data-value")).toBe("manual");
      expect(app.querySelector("#approvals button[data-value='manual']")!.getAttribute("aria-checked")).toBe("true");
    });
    it("shows Applying and the spinner on the clicked option after Apply, although the draft was cleared earlier", () => {
      // A mode other than the one in force (the fallback acts as Manual), so the draft is not dropped as already held.
      const dialog = clickThenEarlierJobEnds(fallbackApprovals, "auto");
      [...dialog.querySelectorAll("button")].find((node) => node.textContent === "Apply")!.click();
      panel.render(fresh({ approvals: fallbackApprovals, busy: true }));
      const chosen = app.querySelector("#approvals button[data-value='auto']")!;
      expect(chosen.textContent).toContain("Auto - Applying...");
      expect(chosen.querySelector(".spinner")).not.toBeNull();
    });
    it("puts the choice back to the saved mode at once on Cancel", () => {
      const dialog = clickThenEarlierJobEnds(approvals, "manual");
      [...dialog.querySelectorAll("button")].find((node) => node.textContent === "Cancel")!.click();
      expect(app.querySelector("[role='dialog']")).toBeNull();
      const checked = [...app.querySelectorAll("#approvals button.approval-choice")].filter((node) => node.getAttribute("aria-checked") === "true");
      expect(checked.map((node) => node.getAttribute("data-value"))).toEqual([approvals!.value]);
      expect(app.querySelector("#approvals .spinner")).toBeNull();
    });
  });
  it("puts the cards back and focuses the chosen card when the window closes", () => {
    open();
    panel.render(fresh({ approvals }));
    expect(app.querySelector("[role='dialog']")).toBeNull();
    expect([...app.querySelectorAll("#approvals button.approval-choice")].some((node) => node.hasAttribute("inert"))).toBe(false);
    expect(app.querySelector(".effort-section")!.hasAttribute("inert")).toBe(false);
    expect((document.activeElement as HTMLElement).getAttribute("data-focus")?.startsWith("approval:")).toBe(true);
  });
  const click = (dialog: HTMLElement, label: string): void => [...dialog.querySelectorAll("button")].find((node) => node.textContent === label)!.click();
  it("renders a labeled dialog with a title, one line, three rated rows and two buttons, and nothing else", () => {
    const dialog = open();
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(app.querySelector("#" + dialog.getAttribute("aria-labelledby"))?.textContent).toBe("Switch to Fully automated");
    expect(document.activeElement).toBe(dialog);
    expect(dialog.querySelector("details, table, .confirm-points")).toBeNull();
    expect([...dialog.querySelectorAll(".confirm-rating")].map((row) => row.querySelector(".rating-label")!.textContent)).toEqual(["Speed", "Automation", "Risk"]);
    expect([...dialog.querySelectorAll("button")].map((node) => node.textContent)).toEqual(["Cancel", "Apply"]);
    const words = [...dialog.children].filter((node) => !node.classList.contains("confirm-actions")).map((node) => node.textContent).join(" ").split(/\s+/).filter(Boolean);
    expect(words.length).toBeLessThanOrEqual(35);
  });
  it("draws five dots per row, colored by how good the value is, and never by color alone", () => {
    const rows = [...open().querySelectorAll<HTMLElement>(".confirm-rating")];
    expect(rows.map((row) => row.getAttribute("data-tone"))).toEqual(["good", "good", "bad"]);
    expect(rows.map((row) => [row.querySelectorAll(".rating-dot").length, row.querySelectorAll(".rating-dot.filled").length])).toEqual([[5, 5], [5, 5], [5, 5]]);
    expect(rows[2]!.querySelector("[role='img']")!.getAttribute("aria-label")).toBe("Risk 5 of 5");
    expect(rows[2]!.querySelector(".rating-note")!.textContent).toBe("Runs unasked.");
    // Middle values are orange, and for Risk and Cost a low value is the good one.
    panel.render(fresh({ approvals, confirm: { ...confirmView, ratings: [{ label: "Speed", level: 3, better: "high", note: "x" }, { label: "Risk", level: 1, better: "low", note: "y" }, { label: "Cost", level: 4, better: "low", note: "z" }] } } as Partial<ViewModel>));
    expect([...app.querySelectorAll(".confirm-rating")].map((row) => row.getAttribute("data-tone"))).toEqual(["mid", "good", "bad"]);
  });
  it("keeps Tab inside the dialog", () => {
    const dialog = open();
    const stops = [...dialog.querySelectorAll<HTMLElement>("summary, button")];
    stops.at(-1)!.focus();
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
    expect(document.activeElement).toBe(stops[0]);
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true }));
    expect(document.activeElement).toBe(stops.at(-1));
  });
  it("sends nothing until a button is clicked, then sends confirm with the id", () => {
    const dialog = open();
    expect(posted).toEqual([]);
    click(dialog, "Apply");
    expect(posted).toEqual([{ type: "confirm", id: "abcdef0123456789", accepted: true }]);
  });
  it("Cancel and Escape decline and never send set", () => {
    click(open(), "Cancel");
    expect(posted).toEqual([{ type: "confirm", id: "abcdef0123456789", accepted: false }]);
    posted = [];
    panel.render(fresh({ approvals, confirm: { ...confirmView, id: "1234567890abcdef" } } as Partial<ViewModel>));
    app.querySelector("[role='dialog']")!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(posted).toEqual([{ type: "confirm", id: "1234567890abcdef", accepted: false }]);
  });
  it("a repeated render of the same card sends nothing", () => {
    open();
    open();
    expect(posted).toEqual([]);
  });
  it("Cancel puts the radio back to the mode in force at once and draws no Applying", () => {
    panel.render(fresh({ approvals }));
    const before = approvals!.value;
    const other = approvals!.options.find((option) => option.value !== before)!.value;
    app.querySelector<HTMLElement>(`[data-setting='approvals'][data-value='${other}']`)!.click();
    expect(app.querySelector(`[data-setting='approvals'][data-value='${other}']`)!.getAttribute("aria-checked")).toBe("true");
    panel.render(fresh({ approvals, busy: true, confirm: { ...confirmView, id: "feedfeedfeedfeed" } } as Partial<ViewModel>));
    expect(app.textContent).not.toContain("Applying");
    click(app.querySelector<HTMLElement>("[role='dialog']")!, "Cancel");
    expect(app.querySelector(`[data-setting='approvals'][data-value='${before}']`)!.getAttribute("aria-checked")).toBe("true");
    expect(app.querySelector(`[data-setting='approvals'][data-value='${other}']`)!.getAttribute("aria-checked")).toBe("false");
    expect(app.querySelector("[data-loading]")).toBeNull();
  });
});

describe("vendor state", () => {
  const pending = "Codex: pending for 26.1201.5. Not active on this build: single-tab Refresh. No Codex file was changed.";
  const restored = "Restored Codex 26.1201.5: package.json.";

  it("draws neither pending builds, restored files, the off state nor timing lines", () => {
    panel.render(fresh({ uiEffort: { reloadRequired: false, errors: [], pending: [pending], notes: [restored], vendorChangesOff: true }, liveEffort: { connected: 2, applied: 2, reloadRequired: false, timing: "Acknowledged by read-back in 2 connected sessions." } }));
    expect(app.querySelector(".vendor-state, .connection-errors, .settings-details .hint")).toBeNull();
    expect(app.textContent).not.toMatch(/pending for|Restored Codex|Vendor changes are off|Acknowledged by read-back|Applies at the next session/);
  });

  it("still shows a file that could not be restored as the one failure line", async () => {
    const { attentionReport } = await import("../src/viewModel");
    const failed = "Not restored Codex 26.1201.5: out/extension.js: left alone. Reinstall Codex to get a clean copy.";
    const model = fresh({ applicationIssues: [failed], uiEffort: { reloadRequired: false, errors: [failed], pending: [pending], notes: [restored] } });
    panel.render({ ...model, attention: attentionReport(model) });
    expect([...app.querySelectorAll(".attention-issues li")].map((item) => item.textContent)).toEqual([failed]);
  });
});

it("draws no feature states, effort effect lines, tab notes or Fast and approval status lines", () => {
  panel.render(fresh({
    featureLines: [{ control: "effort", label: "Effort", hosts: [{ host: "codex", label: "Codex", headline: "next-session", words: "Next session", paths: [{ source: "documented", timing: "Next session", reason: "Codex reads the saved effort when a session starts." }] }] }],
    effortEffect: ["Codex: requested High; 1 of 2 sessions acknowledged it."],
    liveLines: ["Claude Code Fast: requested on; waiting for confirmation."],
    tabNotes: ["The Antigravity tab is not restored after a window reload."],
  }));
  expect(app.querySelector(".feature-state, .effort-effect, .feature-label")).toBeNull();
  expect(app.textContent).not.toMatch(/Codex reads the saved effort|requested High|waiting for confirmation|Antigravity tab/);
});
it("says in one line that an open chat does not follow Fast, with no button", () => {
  panel.render(fresh({ fastPending: true }));
  expect(app.querySelector(".effort-section .follow-line")?.textContent).toBe("Some open chats keep their current speed.");
  expect([...app.querySelectorAll("button")].some((node) => /Confirm/.test(node.textContent ?? ""))).toBe(false);
  panel.render(fresh({ fastPending: false }));
  expect(app.querySelector(".follow-line")).toBeNull();
});
describe("the Fast confirmation card", () => {
  const view = { id: "fast0123456789abc", origin: "fast" as const, title: "Turn on Fast mode", summary: "Faster replies from Claude Code and Codex.", footer: "applies to new chats", confirmLabel: "Turn on", pros: ["Replies arrive faster."], cons: ["Costs more."], rows: [], manual: [], why: [], sections: [{ label: "Files and keys", lines: ["a file"] }] };
  const approvals = approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false);
  it("sits right under the Fast switch, inside the effort section, and leaves Approval mode alone", () => {
    panel.render(fresh({ approvals, confirm: view } as Partial<ViewModel>));
    const dialog = app.querySelector<HTMLElement>("[role='dialog']")!;
    const effort = app.querySelector(".effort-section")!;
    expect(effort.contains(dialog)).toBe(true);
    expect(app.querySelector(".approvals-section")!.contains(dialog)).toBe(false);
    const fastRow = effort.querySelector(".session-row")!;
    expect(fastRow.nextElementSibling).toBe(dialog);
    expect(effort.querySelector("#effort")!.hasAttribute("inert")).toBe(true);
    expect(app.querySelector(".approvals-section")!.hasAttribute("inert")).toBe(true);
    expect(dialog.hasAttribute("inert")).toBe(false);
    expect(document.activeElement).toBe(dialog);
  });
  it("answers with the id, and focus returns to the Fast switch", () => {
    panel.render(fresh({ approvals, confirm: view } as Partial<ViewModel>));
    [...app.querySelectorAll("button")].find((node) => node.textContent === "Turn on")!.click();
    expect(posted.at(-1)).toEqual({ type: "confirm", id: "fast0123456789abc", accepted: true });
    panel.render(fresh({ approvals }));
    expect(document.activeElement?.getAttribute("data-focus")).toBe("session:fast");
    expect(app.querySelector(".approvals-section")!.hasAttribute("inert")).toBe(false);
  });
  it("never takes the keyboard from a chat the person is typing in: not when it opens, is redrawn or closes", () => {
    panel.render(fresh({ approvals }));
    app.querySelector<HTMLButtonElement>("[data-focus='session:fast']")!.focus();
    const away = vi.spyOn(document, "hasFocus").mockReturnValue(false);
    const taken = vi.spyOn(HTMLElement.prototype, "focus");
    try {
      panel.render(fresh({ approvals, confirm: view } as Partial<ViewModel>));
      panel.render(fresh({ approvals, confirm: view, hubVersion: "9.9.8" } as Partial<ViewModel>));
      expect(app.querySelector("[role='dialog']")).not.toBeNull();
      panel.render(fresh({ approvals, hubVersion: "9.9.9" }));
      expect(taken).not.toHaveBeenCalled();
    } finally { away.mockRestore(); taken.mockRestore(); }
  });
});
it("says in one plain line which running providers Nexus Hub cannot reach, and nothing when all are reached", () => {
  panel.render(fresh({ notControlled: ["Claude Code", "Codex"] } as Partial<ViewModel>));
  expect(app.querySelector(".failure-line")?.textContent).toBe("Claude Code and Codex are not connected to Nexus Hub.");
  panel.render(fresh({ notControlled: [] } as Partial<ViewModel>));
  expect(app.querySelector(".failure-line")).toBeNull();
});
it("says in one line that an open chat does not follow the mode, with no button", () => {
  const withApprovals = (pending: boolean): ViewModel => { const model = fresh({}); model.approvals = { ...approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, true)!, rows: [], pending }; return model; };
  panel.render(withApprovals(false));
  expect(app.querySelector(".follow-line")).toBeNull();
  panel.render(withApprovals(true));
  expect(app.querySelector(".approvals-section .follow-line")?.textContent).toBe("Some open chats keep their current mode.");
  expect([...app.querySelectorAll("button")].some((node) => /Confirm/.test(node.textContent ?? ""))).toBe(false);
});
it("disables Restart with its reason instead of explaining after a click", () => {
  panel.render(fresh({ codexAvailable: true, editorCapabilities: { extensionSettings: true, fastMode: true }, restartReasons: { codex: "This editor does not provide Developer: Restart Extension Host." } }));
  const button = app.querySelector<HTMLButtonElement>("[aria-label='Restart Codex']")!;
  expect(button.disabled).toBe(true);
  expect(button.getAttribute("aria-disabled")).toBe("true");
  expect(app.querySelector(".editor-section")!.textContent).toContain("Restart is unavailable: This editor does not provide Developer: Restart Extension Host.");
  button.click(); expect(posted).toEqual([]);
  expect(app.querySelector<HTMLButtonElement>("[aria-label='Restart Claude Code']")!.disabled).toBeFalsy();
});
it("shows why Fast mode has no working path next to the disabled switch", () => {
  panel.render(fresh({ editorCapabilities: { extensionSettings: false, fastMode: false }, fastModeReason: "Fast mode in open Codex chats needs a listed build; 26.1212 is not listed yet.", sessionDefaults: { fastMode: true, fastRevision: "saved", codexTabs: true } }));
  expect(app.querySelector<HTMLButtonElement>("[data-setting='fast']")!.disabled).toBe(true);
  expect(app.querySelector("#description-fast")?.textContent).toContain("needs a listed build");
});

describe("agents in this editor", () => {
  const line = "No agent here can be controlled.";
  it("draws effort, Fast and approval with an agent and no connected chat", () => {
    panel.render(fresh({ approvals: approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false), agentOptions: { effort: true, fast: true, approvals: ["manual", "auto", "full-auto"] }, liveEffort: { connected: 0, applied: 0, reloadRequired: false } as ViewModel["liveEffort"] }));
    expect(app.querySelector(".effort-section")).not.toBeNull();
    expect(app.querySelector("[data-setting='fast']")).not.toBeNull();
    expect(app.querySelectorAll(".approval-choice")).toHaveLength(3);
    expect(app.textContent).not.toContain(line);
  });
  it("shows one line instead of the three controls without an agent", () => {
    panel.render(fresh({ approvals: approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false), agentOptions: { effort: false, fast: false, approvals: [] } }));
    expect(app.querySelector(".effort-section, [data-setting='fast'], #approvals")).toBeNull();
    expect([...app.querySelectorAll("p")].filter((node) => node.textContent === line)).toHaveLength(1);
  });
  it("draws only the options the present agents take", () => {
    panel.render(fresh({ approvals: approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false), agentOptions: { effort: false, fast: false, approvals: ["manual", "full-auto"] } }));
    expect(app.querySelector(".effort-section, [data-setting='fast']")).toBeNull();
    expect([...app.querySelectorAll(".approval-choice")].map((node) => node.getAttribute("data-value"))).toEqual(["manual", "full-auto"]);
    expect(app.textContent).not.toContain(line);
  });
});
