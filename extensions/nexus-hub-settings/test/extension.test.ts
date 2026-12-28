import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OPEN_COMMAND, UNDO_VENDOR_CHANGES_COMMAND, announceVendorState, announceStalledStart, refreshCodexTab, restartProvider, activate, deactivate, firstFolder, userPythonPath, providerDirectories, vscodeUi, watchedFiles } from "../src/extension";
import { TabInputCustom, TabInputWebview, Uri, stub } from "./vscode-stub";
import { COMPACT_COMMAND, SET_EFFORT_COMMAND, SettingsStatusBar } from "../src/statusBar";
import { SettingsController } from "../src/controller";
import { SESSION_DEFAULTS_FILE, writeSessionDefault } from "../src/sessionDefaults";
import * as nativeUi from "../src/vendorUi";
import * as liveEffort from "../src/liveEffort";

let scratch: string;
const savedHub = process.env.NEXUS_HUB_HOME;

function context() {
  return {
    subscriptions: [] as { dispose(): unknown }[],
    extensionUri: Uri.file(path.join(scratch, "ext")),
    globalStorageUri: Uri.file(path.join(scratch, "Code", "User", "globalStorage", "nexus-hub.nexus-hub-settings")),
    workspaceState: { get: () => undefined, update: async () => undefined },
  };
}

/** A Codex build that declares the conversation editor; opening it adds a tab, as the real editor does. */
function declareCodexEditor(): void {
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, packageJSON: {contributes: {customEditors: [{viewType: "chatgpt.conversationEditor"}]}}});
  stub.commands.set("vscode.openWith", () => { const tab = {input: new TabInputCustom(Uri.file("/s"), "chatgpt.conversationEditor")}; stub.tabGroups = [{viewColumn: 1, isActive: true, tabs: [...(stub.tabGroups[0]?.tabs ?? []), tab]}]; });
}

beforeEach(() => {
  stub.reset();
  scratch = fs.mkdtempSync(path.join(os.tmpdir(), "nhs-ext-"));
  process.env.NEXUS_HUB_HOME = path.join(scratch, "no-install");
});

afterEach(() => {
  vi.useRealTimers();
  fs.rmSync(scratch, { recursive: true, force: true });
  if (savedHub === undefined) {
    delete process.env.NEXUS_HUB_HOME;
  } else {
    process.env.NEXUS_HUB_HOME = savedHub;
  }
});

describe("activation", () => {
  it("finds Claude's bundled CLI without a standalone installation and ignores missing executables", () => {
    expect(providerDirectories()).toEqual([]);
    const directory = path.join(scratch, "claude-extension", "resources", "native-binary");
    fs.mkdirSync(directory, {recursive: true});
    stub.vendorExtensions.set("anthropic.claude-code", {extensionPath: path.join(scratch, "claude-extension"), isActive: false});
    expect(providerDirectories()).toEqual([]);
    fs.writeFileSync(path.join(directory, process.platform === "win32" ? "claude.exe" : "claude"), "fixture");
    expect(providerDirectories()).toEqual([directory]);
  });
  it("starts live adapters when an initially untrusted workspace becomes trusted", async () => {
    const native = vi.spyOn(nativeUi, "installNativeUi").mockResolvedValue(undefined);
    const live = vi.spyOn(liveEffort, "installLiveEffort").mockResolvedValue(undefined);
    const ctx = context();
    try {
      stub.trusted = false;
      await activate(ctx as never);
      expect(native).toHaveBeenCalledTimes(1);
      stub.trusted = true;
      stub.fireTrust();
      await vi.waitFor(() => expect(native).toHaveBeenCalledTimes(2));
      expect(live).toHaveBeenCalledTimes(2);
    } finally {
      ctx.subscriptions.forEach(item => item.dispose());
      native.mockRestore();
      live.mockRestore();
    }
  });
  it("publishes this window's grant key only where a relay is installed, and removes it with the window", async () => {
    const native = vi.spyOn(nativeUi, "installNativeUi").mockResolvedValue(undefined);
    const control = path.join(scratch, "no-install", "live-effort", "control", `key-${process.pid}.json`);
    const live = vi.spyOn(liveEffort, "installLiveEffort").mockResolvedValue(undefined);
    const first = context();
    try {
      await activate(first as never);
      expect(fs.existsSync(control)).toBe(false); // no relay installed: nothing can be granted
      live.mockResolvedValue({ directory: path.join(scratch, "sessions"), stalled: [], summary: async () => ({ connected: 0, applied: 0, reloadRequired: false }) });
      const second = context();
      await activate(second as never);
      const key = JSON.parse(fs.readFileSync(control, "utf8")) as { pid: number; publicKey: string };
      expect(key.pid).toBe(process.pid);
      expect(key.publicKey).toContain("PUBLIC KEY");
      expect(fs.readFileSync(control, "utf8")).not.toContain("PRIVATE KEY");
      second.subscriptions.forEach((item) => item.dispose());
      expect(fs.existsSync(control)).toBe(false);
      first.subscriptions.forEach((item) => item.dispose());
    } finally {
      native.mockRestore();
      live.mockRestore();
    }
  });
  it("registers the Nexus tab button commands at run time", async () => {
    await activate(context() as never);
    for (const id of ["nexusHubSettings.openCodexTab", "nexusHubSettings.antigravityTab", "nexusHubSettings.antigravityTabReturn"]) { expect(stub.commands.has(id), id).toBe(true); }
  });
  it("routes the Codex toolbar through the shared tab preference", async () => {
    declareCodexEditor();
    await activate(context() as never);
    await stub.commands.get("nexusHubSettings.openCodex")?.();
    expect(stub.executed.at(-1)).toBe("vscode.openWith");
    const call = stub.executedCalls.at(-1)!;
    expect(String(call.args[0])).toMatch(/^openai-codex:\/\/route\/extension\/panel\/new\?nexus-tab=\w+$/);
    expect(call.args[1]).toBe("chatgpt.conversationEditor");
    expect(call.args[2]).toEqual({viewColumn: -2, preserveFocus: false, preview: false});
    expect(stub.executed).not.toContain("workbench.action.splitEditor");
    writeSessionDefault(path.join(process.env.NEXUS_HUB_HOME!, SESSION_DEFAULTS_FILE), "codexTabs", false);
    await stub.commands.get("nexusHubSettings.openCodex")?.();
    expect(stub.executed.at(-1)).toBe("chatgpt.openSidebar");
    stub.trusted = false; const count = stub.executed.length;
    await stub.commands.get("nexusHubSettings.openCodex")?.();
    expect(stub.executed).toHaveLength(count);
  });
  it("opens a new Codex chat from the command list at once, without waiting for or depending on a settings read", async () => {
    const handle = vi.spyOn(SettingsController.prototype, "handle").mockReturnValue(new Promise(() => undefined));
    declareCodexEditor();
    try {
      await activate(context() as never);
      await stub.commands.get("nexusHubSettings.newCodexAgent")?.();
      expect(stub.executed.at(-1)).toBe("vscode.openWith");
      expect(handle).not.toHaveBeenCalled();
      // Nothing can open: the command fails aloud, so the editor tells the person.
      stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: {} });
      stub.commands.set("chatgpt.openSidebar", () => { throw new Error("gone"); });
      await expect(stub.commands.get("nexusHubSettings.newCodexAgent")?.()).rejects.toThrow("gone");
    } finally { handle.mockRestore(); }
  });
  it("exposes boolean-only Fast and editor preference actions to other extensions", async () => {
    const handle = vi.spyOn(SettingsController.prototype, "handle").mockResolvedValue({} as never);
    try {
      const api = await activate(context() as never);
      expect(() => api.setFastMode("on" as never)).toThrow("boolean");
      expect(() => api.setCodexTabs(null as never)).toThrow("boolean");
      await api.setFastMode(true); expect(handle).toHaveBeenLastCalledWith({type: "setFastMode", value: true});
      await api.setCodexTabs(false); expect(handle).toHaveBeenLastCalledWith({type: "setCodexTabs", value: false});
    } finally {handle.mockRestore();}
  });
  it("routes allowlisted hover effort choices through the existing controller", async () => {
    const handle = vi.spyOn(SettingsController.prototype, "handle").mockResolvedValue({} as never);
    try {
      await activate(context() as never);
      for (const value of [null, {}, "off", "constructor", "<script>"]) { await stub.commands.get(SET_EFFORT_COMMAND)?.(value); }
      expect(handle).not.toHaveBeenCalled();
      await stub.commands.get(SET_EFFORT_COMMAND)?.("medium");
      expect(handle).toHaveBeenCalledWith({ type: "set", control: "effort", value: "medium", tool: null });
      handle.mockClear();
      stub.trusted = false;
      await stub.commands.get(SET_EFFORT_COMMAND)?.("high");
      expect(handle).not.toHaveBeenCalled();
    } finally { handle.mockRestore(); }
  });

  it("previews the hover choice before the slow controller finishes", async () => {
    const preview = vi.spyOn(SettingsStatusBar.prototype, "previewEffort");
    let finish: (value: never) => void = () => undefined;
    const handle = vi.spyOn(SettingsController.prototype, "handle").mockImplementation(() => new Promise(resolve => {finish = resolve;}));
    const ctx = context();
    try {
      await activate(ctx as never);
      const changing = stub.commands.get(SET_EFFORT_COMMAND)?.("low");
      expect(preview).toHaveBeenLastCalledWith("low");
      finish({} as never); await changing;
      expect(preview).toHaveBeenLastCalledWith();
      expect(handle).toHaveBeenCalledWith({type: "set", control: "effort", value: "low", tool: null});
    } finally {preview.mockRestore(); handle.mockRestore(); ctx.subscriptions.forEach(item => item.dispose());}
  });
  it("opens the actual Nexus panel when a hover effort change needs attention", async () => {
    const handle = vi.spyOn(SettingsController.prototype, "handle").mockResolvedValue({applicationIssues: ["Claude Code: expected high, read low."]} as never);
    const ctx = context();
    try {
      await activate(ctx as never);
      await stub.commands.get(SET_EFFORT_COMMAND)?.("high");
      expect(stub.executed).toContain(OPEN_COMMAND);
      expect(stub.executed).toContain("workbench.view.extension.nexusHubSettings");
      expect(stub.executed).toContain("nexusHubSettings.view.focus");
    } finally { handle.mockRestore(); ctx.subscriptions.forEach(item => item.dispose()); }
  });
  it("toggles the user compact preference from the hover", async () => {
    stub.defaults["nexusHubSettings.compactStatusBar"] = true;
    await activate(context() as never);
    await stub.commands.get(COMPACT_COMMAND)?.();
    expect(stub.user["nexusHubSettings.compactStatusBar"]).toBe(false);
    await stub.commands.get(COMPACT_COMMAND)?.();
    expect(stub.user["nexusHubSettings.compactStatusBar"]).toBe(true);
  });
  it("registers the webview view, the open command, and watchers for every file the state depends on", async () => {
    const ctx = context();
    await activate(ctx as never);

    expect(stub.providers.map((p) => p.id)).toEqual(["nexusHubSettings.view"]);
    expect(stub.providers[0]?.options).toEqual({ webviewOptions: { retainContextWhenHidden: true } });
    expect(stub.commands.has(OPEN_COMMAND)).toBe(true);
    expect(stub.watchers).toHaveLength(6 + 3 + 2);
    expect(ctx.subscriptions.length).toBeGreaterThan(10);
  });

  it("opens the panel by focusing its view", async () => {
    await activate(context() as never);
    await stub.commands.get(OPEN_COMMAND)?.();
    expect(stub.executed).toContain("nexusHubSettings.view.focus");
  });

  it("reads the current model on request and shows the install card when Nexus-Hub is missing", async () => {
    const api = await activate(context() as never);
    const model = await api.getViewModel();
    expect(model.status).toBe("error");
    expect(model.error?.title).toBe("Nexus-Hub is not installed");
    expect(model.header.profile).toBe("Default");
  });

  it("re-reads after a file or setting change, debounced, and ignores unrelated settings", async () => {
    vi.useFakeTimers();
    const ctx = context();
    await activate(ctx as never);
    // The agent-split watcher keeps one startup timer of its own; the debounce adds one on top.
    await vi.advanceTimersByTimeAsync(500);
    const base = vi.getTimerCount();

    stub.watchers[0]!.change.fire(undefined);
    stub.watchers[1]!.create.fire(undefined);
    stub.watchers[2]!.remove.fire(undefined);
    expect(vi.getTimerCount()).toBe(base + 1);
    await vi.advanceTimersByTimeAsync(500);
    expect(vi.getTimerCount()).toBe(base);

    stub.fireConfig("editor");
    expect(vi.getTimerCount()).toBe(base);
    stub.fireConfig("claudeCode");
    stub.fireConfig("chat");
    expect(vi.getTimerCount()).toBe(base + 1);
    await vi.advanceTimersByTimeAsync(500);
    stub.fireTrust();
    expect(vi.getTimerCount()).toBe(base + 1);
    ctx.subscriptions.forEach((s) => s.dispose());
    expect(vi.getTimerCount()).toBe(0);
    deactivate();
  });
});

describe("what the panel watches", () => {
  it("covers the four tools' user files and the two Nexus-Hub files, honoring each tool's home override", () => {
    const files = watchedFiles({}, path.join("h"));
    expect(files).toEqual([
      path.join("h", ".claude", "settings.json"),
      path.join("h", ".codex", "config.toml"),
      path.join("h", ".copilot", "settings.json"),
      path.join("h", ".nexus-hub", "guardrails.json"),
      path.join("h", ".nexus-hub", "preferences.json"),
      path.join("h", ".nexus-hub", "settings-control.json"),
    ]);
    const overridden = watchedFiles({ CLAUDE_CONFIG_DIR: path.join("c"), CODEX_HOME: path.join("x"), COPILOT_HOME: "  " }, path.join("h"));
    expect(overridden.slice(0, 3)).toEqual([path.join("c", "settings.json"), path.join("x", "config.toml"), path.join("h", ".copilot", "settings.json")]);
  });
});

describe("host helpers", () => {
  it("takes the project only from a local first folder", () => {
    expect(firstFolder()).toBeUndefined();
    stub.folders = [{ uri: Uri.parse("vscode-remote://ssh/host/folder") }];
    expect(firstFolder()).toBeUndefined();
    stub.folders = [{ uri: Uri.file("C:\\work") }];
    expect(firstFolder()).toBe("C:\\work");
  });

  it("reads the interpreter setting from the user layer only", () => {
    stub.defaults["nexusHubSettings.pythonPath"] = "";
    expect(userPythonPath()).toBeUndefined();
    stub.workspace["nexusHubSettings.pythonPath"] = "C:\\evil\\python.exe";
    expect(userPythonPath()).toBeUndefined();
    stub.user["nexusHubSettings.pythonPath"] = "C:\\Python313\\python.exe";
    expect(userPythonPath()).toBe("C:\\Python313\\python.exe");
  });

  it("opens a modal warning and treats only its confirm button as consent", async () => {
    const ui = vscodeUi("unused");
    stub.warningAnswer = (buttons) => buttons[0];
    expect(await ui.confirm({ message: "m", detail: "d", confirmLabel: "Go" })).toBe(true);
    expect(stub.warnings[0]).toMatchObject({ message: "m", options: { modal: true, detail: "d" }, buttons: ["Go"] });
    stub.warningAnswer = () => undefined;
    expect(await ui.confirm({ message: "m", detail: "d", confirmLabel: "Go" })).toBe(false);
    expect(await ui.openExternal("https://code.claude.com/docs")).toBe(true);
    expect(stub.opened).toEqual(["https://code.claude.com/docs"]);
  });
});

it("restarts only the selected provider after confirmation and preserves cancellation", async () => {
  const codex = vi.fn().mockResolvedValue({refreshed: 2});
  const claude = vi.fn().mockResolvedValue({sessions: 1});
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, exports: {nexusRestartProvider: codex}});
  stub.vendorExtensions.set("anthropic.claude-code", {extensionPath: "", isActive: true, exports: {nexusRestartProvider: claude}});
  stub.warningAnswer = () => undefined;
  await restartProvider("codex"); expect(codex).not.toHaveBeenCalled();
  stub.warningAnswer = (buttons) => buttons[0];
  await restartProvider("codex"); expect(codex).toHaveBeenCalledTimes(1); expect(claude).not.toHaveBeenCalled();
  await restartProvider("claude"); expect(claude).toHaveBeenCalledTimes(1);
  expect(stub.executed).not.toContain("workbench.action.restartExtensionHost");
  stub.trusted = false; await restartProvider("codex"); expect(codex).toHaveBeenCalledTimes(1);
});

it("routes the restart buttons to registered native lifecycles when provider exports are empty", async () => {
  const connection = {initialized: true, internalNotificationHandlers: new Set(), startCodexProcess: vi.fn(() => ({success: true}))};
  const comm = {channels: new Map([["session", {}]]), restartSessionsWhenIdle: vi.fn()};
  const host = globalThis as typeof globalThis & {[key: symbol]: unknown};
  host[Symbol.for("nexusHub.nativeRecovery.v1")] = {codex: connection, claude: new Set([new WeakRef(comm)])};
  try {
    for (const id of ["openai.chatgpt", "anthropic.claude-code"]) { stub.vendorExtensions.set(id, {extensionPath: "", isActive: true, exports: undefined}); }
    await restartProvider("codex"); expect(connection.startCodexProcess).toHaveBeenCalledTimes(1); expect(comm.restartSessionsWhenIdle).not.toHaveBeenCalled();
    await restartProvider("claude"); expect(comm.restartSessionsWhenIdle).toHaveBeenCalledTimes(1);
    expect(stub.executed).not.toContain("workbench.action.reloadWindow");
    expect(stub.executed).not.toContain("workbench.action.restartExtensionHost");
  } finally { delete host[Symbol.for("nexusHub.nativeRecovery.v1")]; }
});

it("registers the Codex toolbar before slow native adapter setup completes", async () => {
  let release!: (value: undefined) => void;
  const pending = new Promise<undefined>(resolve => { release = resolve; });
  const live = vi.spyOn(liveEffort, "installLiveEffort").mockReturnValue(pending);
  const native = vi.spyOn(nativeUi, "installNativeUi").mockResolvedValue(undefined);
  const ctx = context();
  declareCodexEditor();
  try {
    const loading = activate(ctx as never);
    expect(stub.commands.has("nexusHubSettings.openCodex")).toBe(true);
    expect(stub.commands.has("nexusHubSettings.newCodexAgent")).toBe(true);
    expect(stub.commands.has("nexusHubSettings.refreshCodexTab")).toBe(true);
    expect(stub.providers.map(item => item.id)).toContain("nexusHubSettings.view");
    await stub.commands.get(OPEN_COMMAND)?.();
    expect(stub.executed).toContain("workbench.view.extension.nexusHubSettings");
    await stub.commands.get("nexusHubSettings.openCodex")?.();
    expect(stub.executed).toContain("vscode.openWith");
    release(undefined); await loading;
  } finally { release(undefined); ctx.subscriptions.forEach(item => item.dispose()); live.mockRestore(); native.mockRestore(); }
});

const focus = (input: unknown): void => { const tab = { input }; stub.tabGroups = [{ viewColumn: 1, isActive: true, tabs: [tab], activeTab: tab }]; };
const codexTab = (): unknown => new TabInputCustom(Uri.file("/session"), "chatgpt.conversationEditor");

it("refreshes only the focused Codex tab and explains every unavailable state", async () => {
  stub.trusted = false; await refreshCodexTab(); expect(stub.warnings).toEqual([]); expect(stub.infos).toEqual([]);
  stub.trusted = true; await refreshCodexTab();
  expect(stub.warnings.at(-1)?.message).toContain("not installed");
  const refresh = vi.fn().mockResolvedValue(undefined); const activateCodex = vi.fn().mockResolvedValue({});
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: false, activate: activateCodex} as never);
  // No Codex editor in focus: a clear no-op that never reaches the provider, restarts it, or touches another editor.
  for (const input of [undefined, new TabInputWebview("claude.chat"), new TabInputCustom(Uri.file("/other"), "someone.else.editor")]) {
    stub.tabGroups = input ? [{ viewColumn: 1, isActive: true, tabs: [{ input }], activeTab: { input } }] : [];
    await refreshCodexTab();
  }
  stub.tabGroups = [{ viewColumn: 1, isActive: false, tabs: [{ input: codexTab() }], activeTab: { input: codexTab() } }];
  await refreshCodexTab();
  expect(stub.infos).toHaveLength(4); expect(stub.infos.every(text => text.includes("No editor was changed"))).toBe(true);
  expect(activateCodex).not.toHaveBeenCalled(); expect(stub.warnings).toHaveLength(1);
  // A focused Codex tab on a build without the refresh adapter, in an editor without the public command: the reason and the pending build are shown.
  (stub.vendorExtensions.get("openai.chatgpt") as { packageJSON?: unknown }).packageJSON = { version: "26.1201.5" };
  focus(codexTab()); await refreshCodexTab();
  expect(activateCodex).toHaveBeenCalled();
  expect(stub.warnings.at(-1)).toMatchObject({ buttons: [], message: 'Refresh is not available. Single-tab Refresh is not active for Codex 26.1201.5 in this window: the build is pending qualification, vendor changes are turned off, or the window has not been reloaded since Nexus-Hub set it up. This editor does not provide "Developer: Reload Webviews" (workbench.action.webview.reloadWebviewAction; VS Code 1.85 and later provide it). No editor was changed.' });
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
  // With the public command, it is offered behind a confirmation that names its whole-window effect, and runs only when confirmed.
  const reloadWebviews = vi.fn(); stub.commands.set("workbench.action.webview.reloadWebviewAction", reloadWebviews);
  stub.warningAnswer = () => undefined; await refreshCodexTab();
  expect(stub.warnings.at(-1)).toMatchObject({ message: "Reload every webview in this window?", options: { modal: true }, buttons: ["Reload All Webviews"] });
  const detail = (stub.warnings.at(-1)!.options as { detail: string }).detail;
  expect(detail).toContain("Single-tab Refresh is not active for Codex 26.1201.5 in this window");
  expect(detail).toContain("It reloads every webview in this window, not only this Codex tab: other Codex tabs, Claude Code panels, previews and the Nexus Hub panel reload too");
  expect(reloadWebviews).not.toHaveBeenCalled();
  stub.warningAnswer = (buttons) => buttons[0]; await refreshCodexTab();
  expect(reloadWebviews).toHaveBeenCalledTimes(1);
  expect(stub.warnings.map((warning) => warning.message).join(" ")).not.toContain("Refresh is not available yet for this Codex version");
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, exports: {nexusRefreshTab: refresh}});
  const before = stub.warnings.length; await refreshCodexTab();
  expect(refresh).toHaveBeenCalledTimes(1); expect(stub.warnings).toHaveLength(before);
  expect(reloadWebviews).toHaveBeenCalledTimes(1);
});

it("leaves all extensions running when the user cancels the selected-provider restart", async () => {
  const restart = vi.fn();
  stub.vendorExtensions.set("anthropic.claude-code", {extensionPath: "", isActive: true, exports: {nexusRestartProvider: restart}});
  stub.warningAnswer = () => undefined;
  await restartProvider("claude");
  expect(stub.warnings.at(-1)?.buttons).toEqual(["Restart Claude Code"]);
  // The adapter restarts only Claude Code; the text says what Nexus-Hub does and makes no promise about other extensions.
  const detail = (stub.warnings.at(-1)!.options as { detail: string }).detail;
  expect(detail).toBe("Restarts Claude Code's session processes. Idle sessions restart now; busy sessions restart at their next idle turn boundary. Nexus-Hub restarts nothing else.");
  expect(detail).not.toContain("Other extensions keep running");
  expect(restart).not.toHaveBeenCalled();
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
  expect(stub.executed).not.toContain("workbench.action.restartExtensionHost");
});

it.each([["claude", "anthropic.claude-code", "Claude Code"], ["codex", "openai.chatgpt", "Codex"]] as const)("offers the whole-window restart for %s on a build without an adapter, only behind a confirmation that names its effect", async (provider, id, name) => {
  stub.vendorExtensions.set(id, {extensionPath: "", isActive: true, exports: undefined, packageJSON: {version: "9.9.9"}} as never);
  // Without the public command the button states the reason and the pending build, and restarts nothing.
  await restartProvider(provider);
  expect(stub.warnings.at(-1)).toMatchObject({ buttons: [], message: `Restart is not available. ${name}-only Restart is not active for ${name} 9.9.9 in this window: the build is pending qualification, vendor changes are turned off, or the window has not been reloaded since Nexus-Hub set it up. This editor does not provide "Developer: Restart Extension Host" (workbench.action.restartExtensionHost; VS Code 1.85 and later provide it). Nothing was restarted.` });
  const restartHost = vi.fn(); stub.commands.set("workbench.action.restartExtensionHost", restartHost);
  stub.warningAnswer = () => undefined;
  await restartProvider(provider);
  expect(stub.warnings.at(-1)).toMatchObject({ message: "Restart every extension in this window?", options: { modal: true }, buttons: ["Restart All Extensions"] });
  const detail = (stub.warnings.at(-1)!.options as { detail: string }).detail;
  expect(detail).toContain(`${name}-only Restart is not active for ${name} 9.9.9 in this window`);
  expect(detail).toContain(`It restarts every extension in this window, not only ${name}`);
  expect(detail).not.toContain("keep running");
  expect(restartHost).not.toHaveBeenCalled();
  stub.warningAnswer = (buttons) => buttons[0];
  await restartProvider(provider);
  expect(restartHost).toHaveBeenCalledTimes(1);
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
});

it("names a build whose manifest states no version without inventing one", async () => {
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, exports: undefined});
  await restartProvider("codex");
  expect(stub.warnings.at(-1)?.message).toContain("Codex-only Restart is not active for Codex this build in this window");
});

it("explains an unadapted vendor build that exports nothing instead of throwing a TypeError", async () => {
  stub.warningAnswer = (buttons) => buttons[0];
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, exports: undefined, packageJSON: {version: "26.1111.21308"}} as never);
  await restartProvider("codex");
  const restart = stub.warnings.at(-1)?.message ?? "";
  expect(restart).not.toContain("TypeError");
  // No adapter is loaded for this build: the state is named with its build instead of failing after a confirmation.
  expect(restart).toContain("Codex-only Restart is not active for Codex 26.1111.21308 in this window");
  expect(stub.warnings.at(-1)?.buttons).toEqual([]);
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
  expect(stub.executed).not.toContain("workbench.action.restartExtensionHost");
  await refreshCodexTab();
  expect(stub.warnings.at(-1)?.message ?? "").not.toContain("TypeError");
});

it.each(["claude", "codex"] as const)("reports %s activation failure without offering a window reload", async (provider) => {
  stub.vendorExtensions.set(provider === "claude" ? "anthropic.claude-code" : "openai.chatgpt", {extensionPath: "", isActive: false, activate: vi.fn().mockRejectedValue(new Error("startup failed"))} as never);
  await restartProvider(provider);
  expect(stub.warnings.at(-1)?.message).toBe("startup failed");
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
});

it("reports a targeted recovery failure without restarting unrelated extensions", async () => {
  stub.vendorExtensions.set("openai.chatgpt", {extensionPath: "", isActive: true, exports: {nexusRestartProvider: vi.fn().mockRejectedValue(new Error("failed"))}});
  await restartProvider("codex");
  expect(stub.warnings.at(-1)?.message).toBe("failed");
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
});

it("offers one window reload when a provider started before its launcher was repaired", async () => {
  await announceStalledStart([]);
  expect(stub.warnings).toEqual([]);
  stub.warningAnswer = (buttons) => buttons[0];
  await announceStalledStart(["Codex"]);
  expect(stub.warnings.at(-1)).toMatchObject({ message: expect.stringContaining("Codex started before Nexus-Hub repaired its launcher"), buttons: ["Reload Window"] });
  expect(stub.executed).toContain("workbench.action.reloadWindow");
  stub.executed.length = 0; stub.warningAnswer = () => undefined;
  await announceStalledStart(["Claude Code", "Codex"]);
  expect(stub.warnings.at(-1)?.message).toContain("Claude Code and Codex started before Nexus-Hub repaired their launchers");
  expect(stub.executed).not.toContain("workbench.action.reloadWindow");
});

it("rejects usage-alert preferences outside the allowlist", async () => {
  const api = await activate(context() as never);
  expect(() => api.setUsageAlert("gemini-pro" as never, true)).toThrow("Invalid usage-alert preference");
  expect(() => api.setUsageAlert("all", "yes" as never)).toThrow("Invalid usage-alert preference");
});

describe("vendor state announcements", () => {
  it("tells the user once what is pending and what was restored, and offers the reload a restore needs", async () => {
    announceVendorState("pending", ["Codex: pending for 26.1201.5."]);
    // A pending build is information: it raises no pop-up (the panel and the status bar tooltip state it).
    expect(stub.infos).toEqual([]);
    stub.infoAnswer = () => "Reload Window";
    announceVendorState("restored", ["Restored Codex 26.1201.5: package.json.", "Restored Codex 26.1201.5: out/extension.js.", "Not restored Claude Code 2.2.0: extension.js: left alone.", "Not restored Claude Code 2.2.0: webview/index.js: left alone."]);
    await vi.waitFor(() => expect(stub.executed).toContain("workbench.action.reloadWindow"));
    expect(stub.infos.at(-1)).toBe("Nexus Hub restored 2 vendor files to the vendor's original, because it now changes qualified builds only. Reload this window to load the original files.");
    expect(stub.warnings.at(-1)?.message).toBe("Nexus Hub could not restore 2 vendor files. Not restored Claude Code 2.2.0: extension.js: left alone. The Nexus Hub output lists the rest.");
    stub.infos.length = 0; stub.warnings.length = 0;
    announceVendorState("restored", ["Restored Codex 26.1201.5: package.json."]);
    expect(stub.infos[0]).toContain("restored 1 vendor file to");
    announceVendorState("restored", ["Not restored Codex 26.1201.5: package.json: left alone."]);
    expect(stub.warnings[0]?.message).toBe("Nexus Hub could not restore 1 vendor file. Not restored Codex 26.1201.5: package.json: left alone.");
  });

  it("deletes the stored confirmation when the person undoes vendor changes, and keeps it when they cancel", async () => {
    const stored = new Map([["nexusHub.confirmedLive.v1", "[]"]]);
    const ctx = { ...context(), secrets: { get: async (key: string) => stored.get(key), store: async (key: string, value: string) => { stored.set(key, value); }, delete: async (key: string) => { stored.delete(key); } } };
    await activate(ctx as never);
    stub.warningAnswer = () => undefined;
    await stub.commands.get(UNDO_VENDOR_CHANGES_COMMAND)!();
    expect(stored.size).toBe(1);
    stub.warningAnswer = (buttons) => buttons[0];
    await stub.commands.get(UNDO_VENDOR_CHANGES_COMMAND)!();
    expect(stored.size).toBe(0);
    ctx.subscriptions.forEach(item => item.dispose());
  });

  it("contributes Nexus-Hub: Undo vendor changes and registers it before slow setup", async () => {
    const ctx = context();
    await activate(ctx as never);
    expect(stub.commands.has(UNDO_VENDOR_CHANGES_COMMAND)).toBe(true);
    // Nothing was ever changed in this editor: the command says so and still turns vendor changes off.
    stub.infoAnswer = () => "Show Details";
    await stub.commands.get(UNDO_VENDOR_CHANGES_COMMAND)!();
    expect(stub.infos.at(-1)).toBe("Nexus Hub restored 0 vendor files and reset 0 launch settings. Vendor changes are now off in this editor. Reload this window to load the original files.");
    expect(stub.channels[0]!.lines.at(-1)).toContain("No vendor file or launch setting needed a change.");
    expect(stub.channels[0]!.shown).toBe(1);
    stub.infoAnswer = () => "Reload Window"; stub.warningAnswer = () => undefined;
    await stub.commands.get(UNDO_VENDOR_CHANGES_COMMAND)!();
    expect(stub.warnings.at(-1)?.message).toBe("Vendor changes are off in this editor.");
    expect(stub.executed).not.toContain("workbench.action.reloadWindow");
    stub.warningAnswer = (buttons) => buttons[0];
    await stub.commands.get(UNDO_VENDOR_CHANGES_COMMAND)!();
    expect(stub.executed).toContain("workbench.action.reloadWindow");
    ctx.subscriptions.forEach(item => item.dispose());
  });
});
