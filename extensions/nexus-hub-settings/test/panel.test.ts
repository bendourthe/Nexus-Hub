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
  it("keeps transient effort status out of the effort card", () => {
    panel.render(fresh({ liveEffort: { connected: 1, applied: 0, reloadRequired: true, error: "Native update refused." } }));
    expect(app.querySelector("#effort-title")?.textContent).toBe("Global effort level");
    expect(app.querySelector(".effort-section > .connection-errors")).toBeNull();
    const details = app.querySelector<HTMLDetailsElement>(".settings-details")!;
    expect(details.open).toBe(false);
    expect(details.textContent).toContain("Native update refused.");
    expect(app.querySelector("#effort-status, .save-state")).toBeNull();
  });
  it("keeps behavior notes and refresh in a collapsed Details section across readback", () => {
    panel.render(fresh());
    const detail = app.querySelector<HTMLDetailsElement>(".effort-section .settings-details")!;
    expect(detail.open).toBe(false);
    expect(detail.querySelector("summary")?.textContent).toBe("Details");
    expect(detail.textContent).toContain("Manual session choices stay");
    expect(detail.contains(button("Refresh"))).toBe(true);
    expect(app.querySelector("header")?.textContent).toBe("Nexus Hub");
    expect(app.querySelector(".version-section")?.textContent).not.toContain("guardrails apply");
    detail.open = true;
    detail.dispatchEvent(new Event("toggle"));
    panel.render(fresh());
    expect(app.querySelector<HTMLDetailsElement>(".settings-details")?.open).toBe(true);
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
  it("shows the vendor's own Fast setting and offers an explicit apply only where it differs", () => {
    const rows = [
      {host: "claude", label: "Claude Code", vendor: "off", timing: "Next session", differs: true, outside: false, note: "Claude Code: Fast is off in its own setting; the Nexus switch is on."},
      {host: "codex", label: "Codex", vendor: "on", timing: "Next session", differs: false, outside: false, note: "Codex: Fast is on in its own setting."},
    ];
    panel.render({...fresh(), sessionDefaults: {fastMode: true, fastRevision: "r", codexTabs: true}, fast: {nexus: "on", rows}} as ViewModel);
    expect(app.querySelectorAll(".fast-row")).toHaveLength(2);
    expect(app.querySelector(".fast-row[data-host='claude']")!.textContent).toContain("the Nexus switch is on");
    expect(app.querySelector(".fast-row[data-host='codex'] button")).toBeNull();
    expect(posted.filter((m) => m.type === "applyFast")).toHaveLength(0);
    app.querySelector<HTMLButtonElement>(".fast-row[data-host='claude'] button")!.click();
    expect(posted.at(-1)).toEqual({type: "applyFast"});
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
  it("keeps coverage information in the footer without a persistent warning", () => {
    panel.render(fresh());
    expect(app.querySelector("#effort-status")).toBeNull();
    expect(app.querySelector(".compatibility")?.textContent).toContain("qualified Cursor Agent builds");
    expect(app.querySelector(".compatibility")?.textContent).toContain("Manual effort: GitHub Copilot and Antigravity native");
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
      panel.render(fresh());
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
  it("keeps controls focusable while busy and ignores all writes and refreshes", () => {
    panel.render(fresh({ busy: true }));
    expect(app.getAttribute("aria-busy")).toBe("true");
    expect([...app.querySelectorAll<HTMLButtonElement>("button")].every((node) => !node.disabled && node.getAttribute("aria-disabled") === "true")).toBe(true);
    for (const node of app.querySelectorAll<HTMLButtonElement>("button")) { node.click(); }
    pick("medium");
    expect(posted).toEqual([]);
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
    expect(document.activeElement?.getAttribute("data-focus")).toBe("details");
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
    id: "abcdef0123456789", title: "Switch to Fully automated", summary: "Never asks.", footer: "Applies to new conversations. Open ones keep their mode.",
    confirmLabel: "Apply", pros: ["No prompts; runs can finish unattended.", "Fixed limits still stop a run."], cons: ["Any command can run without asking."],
    rows: [
      { name: "Claude Code CLI", mode: "Bypass permissions", fallback: false, backup: "Auto" },
      { name: "Claude Code in VS Code and Cursor", mode: "Auto", fallback: true, backup: "Bypass permissions", needs: "turn on the toggle" },
    ],
    manual: ["Codex in VS Code", "Copilot"], why: ["Codex in VS Code: pick it yourself."],
    sections: [{ label: "Still stops", lines: ["Rule one.", "Not prevented: forged run state."] }, { label: "Files and keys", lines: ["Codex: file  key = 1"] }],
  };
  const approvals = approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, false);
  function open(): HTMLElement {
    panel.render(fresh({ approvals, confirm: confirmView } as Partial<ViewModel>));
    return app.querySelector<HTMLElement>("[role='dialog']")!;
  }
  it("renders inside the Approval mode section, under its heading and status, pushing the mode cards down", () => {
    const scrolled = vi.fn();
    (HTMLElement.prototype as unknown as { scrollIntoView: unknown }).scrollIntoView = scrolled;
    const dialog = open();
    const section = app.querySelector(".approvals-section")!;
    expect(section.contains(dialog)).toBe(true);
    expect(app.querySelector(".confirm-backdrop")).toBeNull();
    expect([...section.children].slice(0, 4).map((node) => node.id || node.tagName.toLowerCase() + (node.getAttribute("role") ?? ""))).toEqual(["approvals-title", "approvals-status", "divdialog", "approvals"]);
    expect(document.activeElement).toBe(dialog);
    expect(scrolled).toHaveBeenCalledTimes(1);
    expect(app.querySelector("#approvals")!.hasAttribute("inert")).toBe(true);
    expect(app.querySelector(".effort-section")!.hasAttribute("inert")).toBe(true);
    expect(dialog.hasAttribute("inert")).toBe(false);
  });
  it("puts the cards back and focuses the chosen card when the window closes", () => {
    open();
    panel.render(fresh({ approvals }));
    expect(app.querySelector("[role='dialog']")).toBeNull();
    expect(app.querySelector("#approvals")!.hasAttribute("inert")).toBe(false);
    expect(app.querySelector(".effort-section")!.hasAttribute("inert")).toBe(false);
    expect((document.activeElement as HTMLElement).getAttribute("data-focus")?.startsWith("approval:")).toBe(true);
  });
  const click = (dialog: HTMLElement, label: string): void => [...dialog.querySelectorAll("button")].find((node) => node.textContent === label)!.click();
  it("renders a labeled dialog, focuses it, and keeps long text collapsed", () => {
    const dialog = open();
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(app.querySelector("#" + dialog.getAttribute("aria-labelledby"))?.textContent).toBe("Switch to Fully automated");
    expect(document.activeElement).toBe(dialog);
    const details = [...dialog.querySelectorAll<HTMLDetailsElement>("details")];
    expect(details.map((node) => node.querySelector("summary")!.textContent)).toEqual(["Why", "Still stops", "Files and keys"]);
    expect(details.every((node) => !node.open)).toBe(true);
  });
  it("marks pros and cons with icons and words, never color alone", () => {
    const dialog = open();
    const pros = [...dialog.querySelectorAll(".confirm-pro")];
    const cons = [...dialog.querySelectorAll(".confirm-con")];
    expect([pros.length, cons.length]).toEqual([2, 1]);
    for (const item of [...pros, ...cons]) { expect(item.querySelector("svg")!.getAttribute("aria-hidden")).toBe("true"); }
    expect(pros[0]!.querySelector(".visually-hidden")!.textContent).toBe("Pro: ");
    expect(cons[0]!.querySelector(".visually-hidden")!.textContent).toBe("Con: ");
  });
  it("draws a real table with Tool, Mode and Backup, striking the preferred mode when a fallback is in use", () => {
    const table = open().querySelector("table")!;
    expect([...table.querySelectorAll("thead th")].map((node) => [node.textContent, node.getAttribute("scope")])).toEqual([["Tool", "col"], ["Mode", "col"], ["Backup", "col"]]);
    const rows = [...table.querySelectorAll("tbody tr")];
    expect(rows.map((row) => row.querySelector("th")!.getAttribute("scope"))).toEqual(["row", "row"]);
    expect(rows[0]!.querySelectorAll("td")[0]!.textContent).toBe("Bypass permissions");
    expect(rows[0]!.querySelector("s")).toBeNull();
    expect(rows[1]!.querySelector(".confirm-mode svg")).not.toBeNull();
    expect(rows[1]!.querySelector(".confirm-backup s")!.textContent).toBe("Bypass permissions");
    expect(rows[1]!.querySelector(".confirm-needs")!.textContent).toBe("needs: turn on the toggle");
  });
  it("names the tools to set yourself and shows the footer", () => {
    const dialog = open();
    expect(dialog.querySelector(".confirm-manual")!.textContent).toBe("Set it yourself: Codex in VS Code, Copilot");
    expect(dialog.querySelector(".confirm-running")!.textContent).toBe("Applies to new conversations. Open ones keep their mode.");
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
  it("a repeated render keeps opened details and sends nothing", () => {
    const first = open();
    const node = first.querySelector<HTMLDetailsElement>("details")!;
    node.open = true;
    node.dispatchEvent(new Event("toggle"));
    expect(open().querySelector<HTMLDetailsElement>("details")!.open).toBe(true);
    expect(posted).toEqual([]);
  });
});

describe("vendor state in Details", () => {
  const pending = "Codex: pending for 26.1201.5. Not active on this build: single-tab Refresh. No Codex file was changed.";
  const restored = "Restored Codex 26.1201.5: package.json.";

  it("lists pending builds and restored files as information, without making them problems", async () => {
    const { effortApplicationIssues } = await import("../src/viewModel");
    const { summarize } = await import("../src/statusBar");
    const model = fresh({ uiEffort: { reloadRequired: false, errors: [], pending: [pending], notes: [restored] } });
    model.applicationIssues = effortApplicationIssues(model);
    panel.render(model);
    const items = [...app.querySelectorAll(".settings-details .vendor-state li")].map((item) => item.textContent);
    expect(items).toEqual([pending, restored]);
    expect(app.querySelector(".connection-errors")).toBeNull();
    // Neither line is an application issue, so the status bar shows no warning and an effort save stays informational.
    expect(model.applicationIssues).toEqual([]);
    expect(summarize(model, "nexusHubSettings.open").text).not.toContain("$(warning)");
    expect(summarize(model, "nexusHubSettings.open").tooltip).not.toContain("Attention");
  });

  it("keeps a file that could not be restored among the problems, and shows the off state instead of pending builds", () => {
    const failed = "Not restored Codex 26.1201.5: out/extension.js: left alone. Reinstall Codex to get a clean copy.";
    panel.render(fresh({ applicationIssues: [failed], uiEffort: { reloadRequired: false, errors: [failed], pending: [pending], notes: [restored], vendorChangesOff: true } }));
    expect([...app.querySelectorAll(".connection-errors li")].map((item) => item.textContent)).toEqual([failed]);
    expect([...app.querySelectorAll(".vendor-state li")].map((item) => item.textContent)).toEqual(["Vendor changes are off in this editor. Run Nexus-Hub: Undo vendor changes to turn them back on.", restored]);
  });

  it("says when the saved effort takes effect, as the wrapper reported it", () => {
    panel.render(fresh({ liveEffort: { connected: 0, applied: 0, reloadRequired: false, timing: "Applies at the next session." } }));
    expect([...app.querySelectorAll(".vendor-state li")].map((item) => item.textContent)).toEqual(["Applies at the next session."]);
    panel.render(fresh({ liveEffort: { connected: 2, applied: 2, reloadRequired: false, timing: "Acknowledged by read-back in 2 connected sessions." } }));
    expect(app.querySelector(".vendor-state")?.textContent).toContain("Acknowledged by read-back in 2 connected sessions.");
    expect(app.querySelector(".connection-errors")).toBeNull();
  });

  it("draws nothing when there is no vendor state", () => {
    panel.render(fresh({ uiEffort: { reloadRequired: false, errors: [] } }));
    expect(app.querySelector(".vendor-state")).toBeNull();
    panel.render(fresh({}));
    expect(app.querySelector(".vendor-state")).toBeNull();
  });
});

it("draws the feature states with timing in words, source and reason, and the three effort values", () => {
  panel.render(fresh({
    featureLines: [{ control: "effort", label: "Effort", hosts: [{ host: "codex", label: "Codex", headline: "next-session", words: "Next session", paths: [{ source: "documented", timing: "Next session", reason: "Codex reads the saved effort when a session starts." }] }] }, { control: "tab", label: "Tab button", hosts: [], unchecked: true }],
    effortEffect: ["Codex: requested High; 1 of 2 sessions acknowledged it; in effect: 1 session High, 1 session Medium (your choice in the session).", "An acknowledgment is not the value in effect."],
    tabNotes: ["The Antigravity tab is not restored after a window reload."],
  }));
  const features = app.querySelector(".feature-state")!;
  expect(features.textContent).toContain("Codex: Next session.");
  expect(features.textContent).toContain("Next session (documented): Codex reads the saved effort when a session starts.");
  expect(features.textContent).toContain("Could not check.");
  expect(features.textContent).toContain("not restored after a window reload");
  expect(app.querySelector(".effort-effect")!.textContent).toContain("1 session Medium (your choice in the session)");
});
it("draws Fast and approval states per provider, names chats Nexus does not control, and offers the host's confirmation only where a chat waits", () => {
  const lines = ["Claude Code Fast: requested on; 0 of 1 chat acknowledged it; in effect after read-back: 1 chat not read back yet (waiting for confirmation). A change applies on the next turn.", "Codex: some open chats are not controlled by Nexus (opened before the relay or before the window reload). Reload the window to connect them."];
  panel.render(fresh({ liveLines: lines, fastPending: true }));
  const text = app.querySelector(".effort-effect")!.textContent!;
  expect(text).toContain("waiting for confirmation");
  expect(text).toContain("not controlled by Nexus");
  button("Confirm Fast for open chats").click();
  expect(posted.at(-1)).toEqual({ type: "applyFast" });
  panel.render(fresh({ liveLines: lines, fastPending: false }));
  expect([...app.querySelectorAll("button")].some((node) => node.textContent === "Confirm Fast for open chats")).toBe(false);
});
it("offers the approval confirmation for open chats only while one waits, and posts one plain message", () => {
  const withApprovals = (pending: boolean): ViewModel => { const model = fresh({}); model.approvals = { ...approvalsView({ ...showReport(), approvals: approvalsReport("auto") }, true)!, rows: [], pending }; return model; };
  panel.render(withApprovals(false));
  expect([...app.querySelectorAll("button")].some((node) => node.textContent === "Confirm for open chats")).toBe(false);
  panel.render(withApprovals(true));
  button("Confirm for open chats").click();
  expect(posted.at(-1)).toEqual({ type: "applyApprovals" });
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
