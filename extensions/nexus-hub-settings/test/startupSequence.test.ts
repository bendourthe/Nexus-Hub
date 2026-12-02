import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate } from "../src/extension";
import { installNativeUi } from "../src/vendorUi";
import * as liveEffort from "../src/liveEffort";
import { Uri, stub, extensions as stubExtensions } from "./vscode-stub";

// These tests run the real installers on synthetic vendor trees and follow what a user sees across an install:
// first start, reload, second start. A "host start" is the extension-host process start, which the reload rule reads.
const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
const savedHub = process.env.NEXUS_HUB_HOME;
const CODEX_EXT = "class P{internalNotificationHandlers=new Set;initialized=false;startCodexProcess(){return{success:true}}async initializeWebview(a,b,c,d){}}";
const CODEX_WEB = 'function Other({listModelsData:unused}){}function Catalog(){let{data:x,isLoading:y}=query(z);return {listModelsData:x}}function Select(e,t){let session=e===void 0?null:e;let context=(0,React.use)(Context);let result;return result={...base,modelSettings:settings,setModelAndReasoningEffortForNextTurn:next,setModelAndReasoningEffort:draft},result}';
const CLAUDE_EXT = "class C{channels=new Map;restartSessionsWhenIdle(){}getCurrentState(){return{}}}";
const CLAUDE_WEB = "class Owner {adoptAppliedEffort(){} update(){let config=this.connection.value?.config.value,applied=config?.claudeSettings?.applied,next=applied.effort;}}";
const WARNING = "Nexus Hub updated the editor integration. Reload this window to apply the Codex toolbar routing and native controls.";

let scratch: string, hub: string, extensions: string, claude: string, codex: string;
const manifest = (publisher: string, name: string, version: string, withMenu: boolean) => JSON.stringify({ publisher, name, version, ...withMenu ? { contributes: { commands: [{ command: "chatgpt.openSidebar", title: "Open", icon: "$(codex)" }, { command: "chatgpt.newCodexPanel", title: "New" }], menus: { "editor/title": [{ command: "chatgpt.openSidebar", group: "navigation" }] } } } : {} }, null, 2) + "\n";
function tree(root: string, files: Record<string, string>): void { for (const [relative, text] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(root, relative)), { recursive: true }); fs.writeFileSync(path.join(root, relative), text); } }
function snapshot(dir: string, out: Record<string, string> = {}): Record<string, string> {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) { snapshot(full, out); } else { out[full] = createHash("sha256").update(fs.readFileSync(full)).digest("hex") + "@" + fs.statSync(full).mtimeMs; }
  }
  return out;
}
const changedFiles = (before: Record<string, string>, after: Record<string, string>): string[] => Object.keys({ ...before, ...after }).filter((file) => before[file] !== after[file]).filter((file) => !file.startsWith(hub) || file.includes("native-ui"));
const pause = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));
const until = async (done: () => boolean, ms = 8000): Promise<void> => { const end = Date.now() + ms; while (!done() && Date.now() < end) { await pause(25); } };
function vendorsRunning(isActive = true): void {
  stub.vendorExtensions.set("anthropic.claude-code", { extensionPath: claude, isActive });
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: codex, isActive });
}
const context = () => ({ subscriptions: [] as { dispose(): unknown }[], extensionUri: Uri.file(path.join(scratch, "self")), globalStorageUri: Uri.file(path.join(scratch, "storage")), workspaceState: { get: () => undefined, update: async () => undefined } });
/** The editor reloads: a new extension-host process starts after everything already written. */
function reloadHost(): void { vi.spyOn(process, "uptime").mockReturnValue(0.001); }

beforeEach(() => {
  stub.reset(); Object.defineProperty(process, "platform", { ...platform, value: "win32" });
  scratch = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "nhs-start-")));
  hub = path.join(scratch, "hub"); fs.mkdirSync(hub); fs.writeFileSync(path.join(hub, "preferences.json"), JSON.stringify({ default_effort: "medium" }));
  process.env.NEXUS_HUB_HOME = hub; extensions = path.join(scratch, "extensions");
  claude = path.join(extensions, "anthropic.claude-code-9.9.9-win32-x64"); codex = path.join(extensions, "openai.chatgpt-26.9999.1-win32-x64");
  tree(claude, { "package.json": manifest("anthropic", "claude-code", "9.9.9", false), "extension.js": CLAUDE_EXT, "webview/index.js": CLAUDE_WEB });
  tree(codex, { "package.json": manifest("openai", "chatgpt", "26.9999.1", true), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
  vi.spyOn(liveEffort, "installLiveEffort").mockResolvedValue(undefined);
});
afterEach(() => { vi.restoreAllMocks(); Object.defineProperty(process, "platform", platform); fs.rmSync(scratch, { recursive: true, force: true }); if (savedHub === undefined) { delete process.env.NEXUS_HUB_HOME; } else { process.env.NEXUS_HUB_HOME = savedHub; } });

describe("one install followed by a reload", () => {
  it("patches every layer in the first start, prompts once, and the next start writes nothing and prompts never", async () => {
    vendorsRunning();
    const first = context();
    const before = snapshot(scratch);
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    const written = changedFiles(before, snapshot(scratch));
    // Both vendors' recovery layer, effort layer and the Codex menu are all in this one pass.
    for (const expected of [path.join("claude-code-9.9.9-win32-x64", "extension.js"), path.join("claude-code-9.9.9-win32-x64", "webview", "index.js"), path.join("chatgpt-26.9999.1-win32-x64", "out", "extension.js"), path.join("chatgpt-26.9999.1-win32-x64", "webview", "assets", "app-initial-x.js"), path.join("chatgpt-26.9999.1-win32-x64", "package.json")]) {
      expect(written.some((file) => file.endsWith(expected)), expected).toBe(true);
    }
    expect(stub.warnings.map((warning) => warning.message)).toEqual([WARNING]);
    first.subscriptions.forEach((item) => item.dispose());

    await pause(40); reloadHost();
    const settled = snapshot(scratch);
    const second = context();
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    expect(changedFiles(settled, snapshot(scratch))).toEqual([]);
    expect(stub.warnings).toHaveLength(1);
    second.subscriptions.forEach((item) => item.dispose());
  });

  it("does not prompt for a vendor that has not started yet, because it will load the patched files", async () => {
    stub.vendorExtensions.set("anthropic.claude-code", { extensionPath: claude, isActive: false });
    const context1 = context();
    await ((await activate(context1 as never)).nativeUiReady); await pause(50);
    expect(fs.readFileSync(path.join(claude, "extension.js"), "utf8")).toContain("nexusHub.nativeRecovery.v1");
    expect(stub.warnings).toHaveLength(0);
    context1.subscriptions.forEach((item) => item.dispose());
  });

  it("prompts again only for a pass that finished after the reload, never for work done before it", async () => {
    vendorsRunning();
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    first.subscriptions.forEach((item) => item.dispose());
    await pause(40); reloadHost();
    // An update replaces a vendor file after this editor process started: that window needs one more reload, and only that one.
    fs.writeFileSync(path.join(claude, "extension.js"), CLAUDE_EXT + "/*updated*/");
    const second = context();
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    expect(stub.warnings).toHaveLength(2);
    second.subscriptions.forEach((item) => item.dispose());
    await pause(40); reloadHost();
    const third = context();
    const settled = snapshot(scratch);
    await ((await activate(third as never)).nativeUiReady); await pause(50);
    expect(stub.warnings).toHaveLength(2);
    expect(changedFiles(settled, snapshot(scratch))).toEqual([]);
    third.subscriptions.forEach((item) => item.dispose());
  });
});

describe("several windows starting together", () => {
  it("serializes their passes, so the work happens once, none fails, and each window that loaded old code is told once", async () => {
    vendorsRunning();
    const subscriptions: { dispose(): unknown }[] = [];
    const windows = await Promise.all([1, 2, 3, 4, 5].map(() => installNativeUi({ subscriptions } as never)));
    expect(windows.map((bridge) => bridge!.summary().reloadRequired).filter(Boolean)).toHaveLength(1);
    for (const bridge of windows) { expect(bridge!.summary().errors).toEqual([]); }
    const patched = fs.readFileSync(path.join(codex, "out", "extension.js"), "utf8");
    expect(patched.split("nexusHub.nativeRecovery.v1:codex").length - 1).toBe(1);
    const backups = fs.readdirSync(path.join(hub, "native-ui", "recovery")).flatMap((directory) => fs.readdirSync(path.join(hub, "native-ui", "recovery", directory)));
    expect(backups).toHaveLength(2);
    expect(fs.existsSync(path.join(hub, "native-ui", "pass", "adapter.lock"))).toBe(false);

    await pause(40); reloadHost();
    const settled = snapshot(scratch);
    const reloaded = await Promise.all([1, 2, 3, 4, 5].map(() => installNativeUi({ subscriptions } as never)));
    for (const bridge of reloaded) { expect(bridge!.summary()).toEqual({ reloadRequired: false, errors: [] }); }
    expect(changedFiles(settled, snapshot(scratch))).toEqual([]);
    subscriptions.forEach((item) => item.dispose());
  });
});

describe("the editor's manifest cache", () => {
  it("is refreshed once after the Codex manifest is edited, so the reload reads the edited manifest", async () => {
    const index = path.join(extensions, "extensions.json");
    fs.writeFileSync(index, "[]");
    const old = new Date(Date.now() - 3_600_000); fs.utimesSync(index, old, old);
    vendorsRunning();
    const subscriptions: { dispose(): unknown }[] = [];
    await installNativeUi({ subscriptions } as never);
    expect(fs.readFileSync(index, "utf8")).toBe("[]");
    expect(fs.statSync(index).mtimeMs).toBeGreaterThan(old.getTime() + 3_000_000);
    const bumped = fs.statSync(index).mtimeMs;
    await pause(40); fs.utimesSync(index, new Date(bumped - 1000), new Date(bumped - 1000));
    const lowered = fs.statSync(index).mtimeMs;
    await installNativeUi({ subscriptions } as never);
    expect(fs.statSync(index).mtimeMs).toBe(lowered);
    subscriptions.forEach((item) => item.dispose());
  });
});

describe("updates while the editor runs", () => {
  const nextCodex = (): string => path.join(extensions, "openai.chatgpt-26.9999.2-win32-x64");
  const patchedCount = (root: string): number => fs.readFileSync(path.join(root, "out", "extension.js"), "utf8").split("nexusHub.nativeRecovery.v1:codex").length - 1;

  it("patches a newer build once and prompts once, then a restart with nothing new stays silent", async () => {
    vendorsRunning();
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    await pause(40);
    expect(stub.warnings).toHaveLength(1);
    // VS Code unpacks the update next to the running build and marks the old one obsolete.
    tree(nextCodex(), { "package.json": manifest("openai", "chatgpt", "26.9999.2", true), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
    fs.writeFileSync(path.join(extensions, ".obsolete"), JSON.stringify({ [path.basename(codex)]: true }));
    const before = snapshot(scratch);
    (stubExtensions as unknown as { fireChange(): void }).fireChange();
    await until(() => stub.warnings.length >= 2);
    const written = changedFiles(before, snapshot(scratch));
    expect(written.some((file) => file.startsWith(nextCodex()) && file.endsWith(path.join("out", "extension.js")))).toBe(true);
    expect(patchedCount(nextCodex())).toBe(1);
    expect(stub.warnings).toHaveLength(2);
    // The same change reported again finds the build already patched: no write, no prompt.
    const settled = snapshot(scratch);
    (stubExtensions as unknown as { fireChange(): void }).fireChange();
    await pause(1600);
    expect(changedFiles(settled, snapshot(scratch))).toEqual([]);
    expect(stub.warnings).toHaveLength(2);
    first.subscriptions.forEach((item) => item.dispose());

    // After the reload the new build is the running one and was patched before it started.
    await pause(40); reloadHost();
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: nextCodex(), isActive: true });
    const second = context();
    const quiet = snapshot(scratch);
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    await pause(100);
    expect(changedFiles(quiet, snapshot(scratch))).toEqual([]);
    expect(stub.warnings).toHaveLength(2);
    second.subscriptions.forEach((item) => item.dispose());
  });

  it("prompts only one window when five windows see the same update", async () => {
    vendorsRunning();
    const subscriptions: { dispose(): unknown }[] = [];
    let prompts = 0;
    const handles = await Promise.all([1, 2, 3, 4, 5].map(() => installNativeUi({ subscriptions } as never, { changeDelayMs: 0, onReloadRequired: () => { prompts += 1; } })));
    await Promise.all(handles.map((handle) => handle!.ready));
    tree(nextCodex(), { "package.json": manifest("openai", "chatgpt", "26.9999.2", true), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
    (stubExtensions as unknown as { fireChange(): void }).fireChange();
    await until(() => prompts >= 1);
    await pause(200);
    expect(prompts).toBe(1);
    expect(patchedCount(nextCodex())).toBe(1);
    subscriptions.forEach((item) => item.dispose());
  });
});

describe("activation does not wait for the install pass", () => {
  it("sets the routing context and returns before a slow pass finishes", async () => {
    vendorsRunning();
    // Hold the cross-window pass lock so the install pass cannot start until the test lets it.
    const lockDir = path.join(hub, "native-ui", "pass");
    fs.mkdirSync(lockDir, { recursive: true });
    const { withNativeUiPass } = await import("../src/vendorUiInstall");
    let release!: () => void;
    // The lock is taken asynchronously, so wait until the holder has actually started before activating.
    let acquired!: () => void;
    const holding = new Promise<void>((resolve) => { acquired = resolve; });
    const held = withNativeUiPass(path.join(hub, "native-ui"), () => new Promise<void>((resolve) => { release = resolve; acquired(); }));
    await holding;
    const subscriptions = context();
    const started = Date.now();
    await activate(subscriptions as never);
    expect(Date.now() - started).toBeLessThan(2000);
    expect(stub.executedCalls.some((call) => call.id === "setContext" && call.args[0] === "nexusHubSettings.enabled" && call.args[1] === true)).toBe(true);
    expect(stub.warnings).toHaveLength(0);
    expect(fs.readFileSync(path.join(codex, "out", "extension.js"), "utf8")).not.toContain("nexusHub.nativeRecovery.v1");
    release(); await held; await until(() => stub.warnings.length >= 1);
    expect(fs.readFileSync(path.join(codex, "out", "extension.js"), "utf8")).toContain("nexusHub.nativeRecovery.v1");
    expect(stub.warnings).toHaveLength(1);
    subscriptions.subscriptions.forEach((item) => item.dispose());
  });
});
