import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as vscode from "vscode";
import { stub } from "./vscode-stub";
import { ANTIGRAVITY_MOVE, ANTIGRAVITY_TAB_COMMAND, CODEX_BUTTON_KEY, CODEX_NEW_PANEL, CODEX_OPEN_SIDEBAR, CODEX_VIEW_TYPE, ROUTE_TIMEOUT_MS, antigravityButtonVisible, codexButtonVisible, codexTabRouteDeclared, moveAntigravityTab, openCodexTab, updateButtonKeys } from "../src/tabButtons";
import { resolveFeatureStates } from "../src/featureState";

let dir: string; let sessionFile: string;
const codexManifest = (over: object = {}) => ({ version: "26.1212.42035", contributes: { commands: [{ command: CODEX_NEW_PANEL }], customEditors: [{ viewType: CODEX_VIEW_TYPE }], ...over } });
function setCodexTabs(value: boolean) { fs.writeFileSync(sessionFile, JSON.stringify({ codexTabs: value })); }
const codexTabs = () => stub.tabGroups.flatMap((g) => g.tabs).filter((t) => t.input instanceof vscode.TabInputCustom && (t.input as { viewType: string }).viewType === CODEX_VIEW_TYPE).length;
function addCodexTab() { const group = stub.tabGroups[0] ?? { viewColumn: 1, isActive: true, tabs: [] }; if (!stub.tabGroups.length) { stub.tabGroups.push(group); } group.tabs.push({ input: new vscode.TabInputCustom(vscode.Uri.file("x"), CODEX_VIEW_TYPE) }); }

beforeEach(() => {
  stub.reset(); dir = fs.mkdtempSync(path.join(os.tmpdir(), "tab-buttons-")); sessionFile = path.join(dir, "session-defaults.json"); setCodexTabs(true);
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: codexManifest() });
  stub.commands.set(CODEX_NEW_PANEL, () => addCodexTab());
  stub.commands.set(CODEX_OPEN_SIDEBAR, () => undefined);
  stub.commands.set("vscode.openWith", () => addCodexTab());
});
afterEach(() => { vi.useRealTimers(); fs.rmSync(dir, { recursive: true, force: true }); });

describe("Codex tab button routes", () => {
  it("opens the declared editor with a unique query and confirms through the tab API", async () => {
    const result = await openCodexTab({ sessionFile });
    expect(result).toEqual({ route: "editor", opened: true });
    expect(codexTabs()).toBe(1);
    const call = stub.executedCalls.find((c) => c.id === "vscode.openWith")!;
    expect(String(call.args[0])).toMatch(/\?nexus-tab=\w+$/);
    expect(call.args[1]).toBe(CODEX_VIEW_TYPE);
    expect(call.args[2]).toEqual({ viewColumn: -2, preserveFocus: false, preview: false });
  });
  it("opens a later Codex tab in the group that already holds a Codex tab", async () => {
    stub.tabGroups.push({ viewColumn: 1, isActive: true, tabs: [] }, { viewColumn: 2, isActive: false, tabs: [{ input: new vscode.TabInputCustom(vscode.Uri.file("y"), CODEX_VIEW_TYPE) }] });
    await openCodexTab({ sessionFile });
    const call = stub.executedCalls.filter((c) => c.id === "vscode.openWith").pop()!;
    expect(call.args[2]).toEqual({ viewColumn: 2, preserveFocus: false, preview: false });
  });
  it("uses a different query for every click", async () => {
    await openCodexTab({ sessionFile }); await openCodexTab({ sessionFile });
    const queries = stub.executedCalls.filter((c) => c.id === "vscode.openWith").map((c) => String(c.args[0]));
    expect(new Set(queries).size).toBe(2);
  });
  it("opens a second tab on a second click", async () => {
    await openCodexTab({ sessionFile }); await openCodexTab({ sessionFile });
    expect(codexTabs()).toBe(2);
  });
  it("serializes two clicks in quick succession", async () => {
    const [a, b] = await Promise.all([openCodexTab({ sessionFile }), openCodexTab({ sessionFile })]);
    expect([a.opened, b.opened]).toEqual([true, true]);
    expect(codexTabs()).toBe(2);
  });
  it("falls back to the documented command when the editor is not declared", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: codexManifest({ customEditors: [] }) });
    const result = await openCodexTab({ sessionFile });
    expect(result).toEqual({ route: "command", opened: true });
    expect(stub.executed).toContain(CODEX_NEW_PANEL);
    expect(stub.executed).not.toContain("vscode.openWith");
  });
  it("falls back to the side bar with one notice naming what failed when no editor appears within the timeout", async () => {
    vi.useFakeTimers();
    stub.commands.set(CODEX_NEW_PANEL, () => undefined); stub.commands.set("vscode.openWith", () => undefined);
    const pending = openCodexTab({ sessionFile });
    await vi.advanceTimersByTimeAsync(ROUTE_TIMEOUT_MS * 2 + 500);
    expect(await pending).toEqual({ route: "sidebar", opened: false });
    expect(stub.executed).toContain(CODEX_OPEN_SIDEBAR);
    expect(stub.infos).toHaveLength(1);
    expect(stub.infos[0]).toContain(CODEX_NEW_PANEL);
    expect(stub.infos[0]).toContain("No Codex file was changed");
  });
  it("treats a route that throws as failed and tries the next", async () => {
    stub.commands.set("vscode.openWith", () => { throw new Error("boom"); });
    expect(await openCodexTab({ sessionFile })).toEqual({ route: "command", opened: true });
  });
  it("respects the codexTabs preference by opening the side bar only", async () => {
    setCodexTabs(false);
    expect(await openCodexTab({ sessionFile })).toEqual({ route: "sidebar", opened: false });
    expect(codexTabs()).toBe(0);
  });
  it("does nothing in an untrusted workspace", async () => {
    stub.trusted = false;
    expect(await openCodexTab({ sessionFile })).toEqual({ route: "none", opened: false });
    expect(stub.executed).toEqual([]);
  });
});

describe("button visibility", () => {
  const states = (manifest = codexManifest()) => resolveFeatureStates({ editor: "Visual Studio Code", commands: [CODEX_NEW_PANEL], extensions: { codex: { id: "openai.chatgpt", version: "1", keys: [], commands: [CODEX_NEW_PANEL] } }, show: [{ control: "effort", tool: "codex", state: "in-effect" }] });
  it("shows where Codex's own button is not routed, hides where it is, and respects the preference", () => {
    expect(codexButtonVisible({ states: states(), codexTabs: true, manifest: codexManifest() })).toBe(true);
    expect(codexButtonVisible({ states: states(), codexTabs: false, manifest: codexManifest() })).toBe(false);
    const routed = { contributes: { menus: { "editor/title": [{ command: "nexusHubSettings.openCodex" }] } } };
    expect(codexButtonVisible({ states: states(), codexTabs: true, manifest: routed })).toBe(false);
  });
  it("counts an unreadable manifest as not routed and no states as no route", () => {
    expect(codexButtonVisible({ states: states(), codexTabs: true })).toBe(true);
    expect(codexButtonVisible({ codexTabs: true })).toBe(false);
  });
  it("sets the context keys from the loaded manifest on each call", async () => {
    expect(await updateButtonKeys(states(), sessionFile)).toEqual({ codex: true, antigravity: false });
    expect(stub.executedCalls.filter((c) => c.id === "setContext").some((c) => c.args[0] === CODEX_BUTTON_KEY && c.args[1] === true)).toBe(true);
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: { contributes: { menus: { "editor/title": [{ command: "nexusHubSettings.openCodex" }] } } } });
    expect((await updateButtonKeys(states(), sessionFile)).codex).toBe(false);
  });
  it("reports whether a tab route is declared", () => {
    expect(codexTabRouteDeclared()).toBe(true);
    stub.vendorExtensions.delete("openai.chatgpt");
    expect(codexTabRouteDeclared()).toBe(false);
  });
});

describe("Antigravity tab button", () => {
  const view = "mainThreadWebview-google.antigravity.jetski-web.editor";
  const add = () => { const group = stub.tabGroups[0] ?? { viewColumn: 1, isActive: true, tabs: [] }; if (!stub.tabGroups.length) { stub.tabGroups.push(group); } group.tabs.push({ input: new vscode.TabInputWebview(view) }); };
  const remove = () => { stub.tabGroups[0]!.tabs.pop(); };
  beforeEach(() => { stub.vendorExtensions.set("google.google-antigravity", { extensionPath: "", isActive: true, packageJSON: {} }); });
  it("moves the chat into a tab and back, confirmed through the tab API", async () => {
    stub.commands.set(ANTIGRAVITY_MOVE, add);
    expect(await moveAntigravityTab()).toEqual({ moved: true });
    stub.commands.set(ANTIGRAVITY_MOVE, remove);
    expect(await moveAntigravityTab()).toEqual({ moved: true });
  });
  it("does nothing when the command is absent", async () => {
    expect(await moveAntigravityTab()).toMatchObject({ moved: false, reason: expect.stringContaining("not registered") });
  });
  it("reports one notice and a failure when the command throws", async () => {
    stub.commands.set(ANTIGRAVITY_MOVE, () => { throw new Error("gone"); });
    expect((await moveAntigravityTab()).moved).toBe(false);
    expect(stub.warnings).toHaveLength(1);
    expect(stub.warnings[0]!.message).toContain("gone");
  });
  it("activates an inactive extension and waits at most five seconds", async () => {
    vi.useFakeTimers();
    stub.vendorExtensions.set("google.google-antigravity", { extensionPath: "", isActive: false, packageJSON: {}, activate: () => new Promise(() => undefined) } as never);
    (vscode.extensions.getExtension("google.google-antigravity") as { activate?: () => Promise<unknown> }).activate = () => new Promise(() => undefined);
    stub.commands.set(ANTIGRAVITY_MOVE, add);
    const pending = moveAntigravityTab();
    await vi.advanceTimersByTimeAsync(5100);
    expect(await pending).toMatchObject({ moved: false, reason: "the extension did not activate" });
    expect(stub.warnings).toHaveLength(1);
  });
  it("reports when the vendor accepts the command but no tab changes", async () => {
    vi.useFakeTimers();
    stub.commands.set(ANTIGRAVITY_MOVE, () => undefined);
    const pending = moveAntigravityTab();
    await vi.advanceTimersByTimeAsync(ROUTE_TIMEOUT_MS + 200);
    expect(await pending).toMatchObject({ moved: false });
    expect(stub.infos).toHaveLength(1);
  });
  it("exposes the command ids and the button key follows the undocumented path", () => {
    expect(ANTIGRAVITY_TAB_COMMAND).toBe("nexusHubSettings.antigravityTab");
    const present = resolveFeatureStates({ editor: "Visual Studio Code", commands: [ANTIGRAVITY_MOVE], extensions: { antigravity: { id: "google.google-antigravity", version: "1", keys: [], commands: [] } } });
    expect(antigravityButtonVisible(present)).toBe(true);
    expect(antigravityButtonVisible(undefined)).toBe(false);
  });
});
