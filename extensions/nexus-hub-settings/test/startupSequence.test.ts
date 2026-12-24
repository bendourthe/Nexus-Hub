import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, undoVendorChangesCommand } from "../src/extension";
import { installNativeUi } from "../src/vendorUi";
import * as liveEffort from "../src/liveEffort";
import { Uri, stub, extensions as stubExtensions } from "./vscode-stub";

// The fixture builds are not on the bundled qualified list, and the product has no way to qualify a build at run
// time. These tests therefore replace the list lookup: `ANCHORS` models a build qualified for the anchor recipes and
// the Codex tab menu, and an empty list models a build nothing is qualified for.
const qualified = vi.hoisted(() => ({ recipes: [] as string[] }));
vi.mock("../src/vendorQualification", async (original) => ({ ...(await original<typeof import("../src/vendorQualification")>()), qualifiedRecipes: () => qualified.recipes, listedMatch: async () => ({ recipes: qualified.recipes }), recipeQualifiedForFile: (_vendor: string, _version: string, recipe: string) => qualified.recipes.includes(recipe) }));
const ANCHORS = ["codex-tab-menu", "native-recovery-anchor", "native-effort-anchor"];
// Each test starts real installers (file writes and a syntax check in a child process) several times; a loaded runner needs more than the default.
vi.setConfig({ testTimeout: 20_000 });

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
const globalState = new Map<string, unknown>();
const context = () => ({ subscriptions: [] as { dispose(): unknown }[], extensionUri: Uri.file(path.join(extensions, "nexus-hub.nexus-hub-settings-0.0.0")), globalStorageUri: Uri.file(path.join(scratch, "storage")), workspaceState: { get: () => undefined, update: async () => undefined }, globalState: { get: (key: string) => globalState.get(key), update: async (key: string, value: unknown) => { if (value === undefined) { globalState.delete(key); } else { globalState.set(key, value); } } } });
/** The editor reloads: a new extension-host process starts after everything already written. */
function reloadHost(): void { vi.spyOn(process, "uptime").mockReturnValue(0.001); }

beforeEach(() => {
  stub.reset(); Object.defineProperty(process, "platform", { ...platform, value: "win32" }); qualified.recipes = ANCHORS; globalState.clear();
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
    for (const bridge of reloaded) { expect(bridge!.summary().errors).toEqual([]); expect(bridge!.summary().reloadRequired).toBe(false); }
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

  it("never writes a newer build before it runs, even a qualified one, and patches it once it is the running build", async () => {
    vendorsRunning();
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    expect(stub.warnings).toHaveLength(1);
    // VS Code unpacks the update next to the running build and marks the old one obsolete.
    tree(nextCodex(), { "package.json": manifest("openai", "chatgpt", "26.9999.2", true), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
    fs.writeFileSync(path.join(extensions, ".obsolete"), JSON.stringify({ [path.basename(codex)]: true }));
    const before = snapshot(nextCodex());
    (stubExtensions as unknown as { fireChange(): void }).fireChange();
    await pause(1600);
    expect(snapshot(nextCodex())).toEqual(before);
    expect(stub.warnings).toHaveLength(1);
    first.subscriptions.forEach((item) => item.dispose());

    // After the reload the new build is the running one: it is patched then, with receipts, and that window is told once.
    await pause(40); reloadHost();
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: nextCodex(), isActive: true });
    const second = context();
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    expect(fs.readFileSync(path.join(nextCodex(), "out", "extension.js"), "utf8").split("nexusHub.nativeRecovery.v1:codex").length - 1).toBe(1);
    expect(stub.warnings).toHaveLength(2);
    second.subscriptions.forEach((item) => item.dispose());
  });

  it("reports an unqualified newer build as pending, once across five windows, and writes nothing to it", async () => {
    vendorsRunning();
    const subscriptions: { dispose(): unknown }[] = [];
    const announced: string[] = [];
    const handles = await Promise.all([1, 2, 3, 4, 5].map(() => installNativeUi({ subscriptions } as never, { changeDelayMs: 0, announce: (kind, lines) => { if (kind === "pending") { announced.push(...lines); } } })));
    await Promise.all(handles.map((handle) => handle!.ready));
    announced.length = 0; qualified.recipes = [];
    tree(nextCodex(), { "package.json": manifest("openai", "chatgpt", "26.9999.2", true), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
    const before = snapshot(nextCodex());
    (stubExtensions as unknown as { fireChange(): void }).fireChange();
    await until(() => handles.every((handle) => handle!.summary().pending?.some((line) => line.startsWith("Codex update: pending for 26.9999.2, usually within a day of the vendor release."))));
    await pause(200);
    expect(announced.filter((line) => line.startsWith("Codex update: pending for 26.9999.2, usually within a day of the vendor release."))).toHaveLength(1);
    expect(snapshot(nextCodex())).toEqual(before);
    subscriptions.forEach((item) => item.dispose());
  });
});

describe("builds the qualified list does not name", () => {
  const vendorFiles = (): Record<string, string> => ({ ...snapshotText(claude), ...snapshotText(codex) });
  function snapshotText(dir: string, out: Record<string, string> = {}): Record<string, string> {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) { const full = path.join(dir, entry.name); if (entry.isDirectory()) { snapshotText(full, out); } else { out[full] = fs.readFileSync(full, "utf8"); } }
    return out;
  }

  it("are never written: the panel model and one notice per build say what is pending", async () => {
    qualified.recipes = [];
    vendorsRunning();
    const before = vendorFiles();
    const first = context();
    const api = await activate(first as never); await api.nativeUiReady; await pause(50);
    expect(vendorFiles()).toEqual(before);
    expect(fs.existsSync(path.join(hub, "native-ui", "receipts"))).toBe(false);
    expect(stub.warnings.map((warning) => warning.message)).toEqual([]);
    // A pending build raises no pop-up; the output channel (checked below) and the panel summary state it.
    expect(stub.infos.filter((text) => text.includes("pending for"))).toEqual([]);
    expect(api.getViewModel).toBeTypeOf("function");
    expect(stub.channels[0]!.lines.filter((line) => line.includes("pending for"))).toHaveLength(2);
    first.subscriptions.forEach((item) => item.dispose());
    // The next start shows the same state and does not repeat the notice.
    await pause(40); reloadHost(); stub.infos.length = 0;
    const second = context();
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    expect(stub.infos).toEqual([]);
    expect(vendorFiles()).toEqual(before);
    second.subscriptions.forEach((item) => item.dispose());
  });

  it("restores, once, every change an earlier release made to them without a receipt", async () => {
    vendorsRunning();
    const originals = vendorFiles();
    // An earlier release patched both builds; it stored originals but wrote no receipt and no editor state.
    const earlier = context();
    await ((await activate(earlier as never)).nativeUiReady); await pause(50);
    earlier.subscriptions.forEach((item) => item.dispose());
    expect(vendorFiles()).not.toEqual(originals);
    fs.rmSync(path.join(hub, "native-ui", "receipts"), { recursive: true });
    fs.rmSync(path.join(hub, "native-ui", "wrapper-settings.json"));
    // This release: neither build is on the qualified list.
    qualified.recipes = []; stub.infos.length = 0; stub.warnings.length = 0; stub.channels.length = 0;
    await pause(40); reloadHost();
    const first = context();
    const api = await activate(first as never); await api.nativeUiReady; await pause(50);
    expect(vendorFiles()).toEqual(originals);
    expect(stub.infos.some((text) => text.startsWith("Nexus Hub restored 5 vendor files to the vendor's original"))).toBe(true);
    expect(stub.channels[0]!.lines.filter((line) => line.includes(" Restored "))).toHaveLength(5);
    expect(stub.infos.filter((text) => text.includes("pending for"))).toEqual([]);
    expect(stub.channels[0]!.lines.filter((line) => line.includes("pending for"))).toHaveLength(2);
    expect(stub.warnings).toEqual([]);
    first.subscriptions.forEach((item) => item.dispose());
    // Nothing is left to restore, and nothing is patched again.
    await pause(40); reloadHost(); stub.infos.length = 0;
    const settled = snapshot(scratch);
    const second = context();
    await ((await activate(second as never)).nativeUiReady); await pause(50);
    expect(changedFiles(settled, snapshot(scratch))).toEqual([]);
    expect(stub.infos).toEqual([]);
    second.subscriptions.forEach((item) => item.dispose());
  });
});

describe("Nexus-Hub: Undo vendor changes", () => {
  const read = (dir: string, out: Record<string, string> = {}): Record<string, string> => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) { const full = path.join(dir, entry.name); if (entry.isDirectory()) { read(full, out); } else { out[full] = fs.readFileSync(full, "utf8"); } }
    return out;
  };

  it("restores every file, resets the launch settings to their previous values, and stays undone across reloads", async () => {
    vendorsRunning();
    const originals = { ...read(claude), ...read(codex) };
    // The launch settings point at Nexus-Hub wrappers; Codex had a custom value before, Claude Code had none.
    const wrapper = (name: string): string => path.join(hub, "live-effort", name, "bridge.exe");
    stub.defaults["chatgpt.cliExecutable"] = ""; stub.defaults["claudeCode.claudeProcessWrapper"] = "";
    stub.user["chatgpt.cliExecutable"] = wrapper("codex-1"); stub.user["claudeCode.claudeProcessWrapper"] = wrapper("claude-1");
    globalState.set("live-effort-original:chatgpt.cliExecutable", { present: true, value: "C:\\tools\\codex.exe" });
    const first = context();
    const api = await activate(first as never); await api.nativeUiReady; await pause(50);
    expect({ ...read(claude), ...read(codex) }).not.toEqual(originals);
    stub.infos.length = 0;

    stub.warningAnswer = () => undefined;
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect({ ...read(claude), ...read(codex) }).not.toEqual(originals);
    stub.warningAnswer = (buttons) => buttons[0];
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)).toMatchObject({ message: "Undo vendor changes?", options: { modal: true }, buttons: ["Undo Vendor Changes"] });
    expect({ ...read(claude), ...read(codex) }).toEqual(originals);
    expect(stub.user["chatgpt.cliExecutable"]).toBe("C:\\tools\\codex.exe");
    expect("claudeCode.claudeProcessWrapper" in stub.user).toBe(false);
    expect(globalState.has("live-effort-original:chatgpt.cliExecutable")).toBe(false);
    expect(stub.infos.at(-1)).toBe("Nexus Hub restored 5 vendor files and reset 2 launch settings. Vendor changes are now off in this editor. Reload this window to load the original files.");
    const lines = stub.channels[0]!.lines.join("\n");
    expect(lines).toContain("Restored Codex 26.9999.1: package.json.");
    expect(lines).toContain("Reset chatgpt.cliExecutable to its previous value.");
    expect(lines).toContain("Reset claudeCode.claudeProcessWrapper to its default (not set).");
    first.subscriptions.forEach((item) => item.dispose());

    // A reload does not apply anything again while vendor changes are off.
    await pause(40); reloadHost();
    const second = context();
    const reloaded = await activate(second as never); await reloaded.nativeUiReady; await pause(50);
    expect({ ...read(claude), ...read(codex) }).toEqual(originals);
    expect(fs.existsSync(path.join(hub, "native-ui", "receipts")) ? fs.readdirSync(path.join(hub, "native-ui", "receipts")) : []).toEqual([]);

    // The same command turns vendor changes back on, behind its own confirmation.
    stub.infoAnswer = () => "Show Details";
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)).toMatchObject({ message: "Vendor changes are off in this editor.", buttons: ["Turn Vendor Changes Back On"] });
    expect(stub.infos.at(-1)).toBe("Nexus Hub: vendor changes are on again. Reload this window to apply them.");
    expect(stub.channels.at(-1)!.shown).toBe(1);
    second.subscriptions.forEach((item) => item.dispose());
    await pause(40); reloadHost();
    const third = context();
    await ((await activate(third as never)).nativeUiReady); await pause(50);
    expect({ ...read(claude), ...read(codex) }).not.toEqual(originals);
    third.subscriptions.forEach((item) => item.dispose());
  });

  it("does not let a window that starts during an undo write anything", async () => {
    vendorsRunning();
    const originals = { ...read(claude), ...read(codex) };
    const { withNativeUiPass } = await import("../src/vendorUiInstall");
    const { updateEditorState } = await import("../src/vendorReceipts");
    // The undo has set vendor changes off and holds the pass for its restore; a second window starts meanwhile.
    let release!: () => void, acquired!: () => void;
    const holding = new Promise<void>((resolve) => { acquired = resolve; });
    const undo = withNativeUiPass(path.join(hub, "native-ui"), () => new Promise<void>((resolve) => { release = resolve; acquired(); }));
    await holding;
    const starting = context();
    const api = await activate(starting as never);
    await pause(150);
    await updateEditorState(path.join(hub, "native-ui"), extensions, (state) => ({ ...state, vendorChangesOff: new Date().toISOString() }));
    release(); await undo; await api.nativeUiReady; await pause(50);
    expect({ ...read(claude), ...read(codex) }).toEqual(originals);
    expect(fs.existsSync(path.join(hub, "native-ui", "receipts"))).toBe(false);
    expect(stub.warnings).toEqual([]);
    starting.subscriptions.forEach((item) => item.dispose());
  });

  it("offers to retry an undo that could not restore every file, while vendor changes stay off", async () => {
    vendorsRunning();
    const originals = { ...read(claude), ...read(codex) };
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    // One patched file is changed by someone else, so the undo leaves it alone.
    const file = path.join(codex, "out", "extension.js"), patched = fs.readFileSync(file, "utf8");
    fs.writeFileSync(file, patched + "/* in use */");
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.map((warning) => warning.message).filter((message) => message.includes("could not be undone"))).toEqual([expect.stringContaining("1 item could not be undone: Not restored Codex 26.9999.1: out/extension.js")]);
    expect(fs.readFileSync(file, "utf8")).toBe(patched + "/* in use */");
    // The file is back to what Nexus-Hub wrote; running the command again offers the retry first.
    fs.writeFileSync(file, patched);
    stub.warningAnswer = () => undefined;
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)).toMatchObject({ message: "Vendor changes are off in this editor.", buttons: ["Retry Undo", "Turn Vendor Changes Back On"] });
    expect((stub.warnings.at(-1)!.options as { detail: string }).detail).toContain("1 vendor file was not restored by the last undo");
    expect(fs.readFileSync(file, "utf8")).toBe(patched);
    stub.warningAnswer = (buttons) => buttons[0];
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect({ ...read(claude), ...read(codex) }).toEqual(originals);
    expect(stub.infos.at(-1)).toBe("Nexus Hub restored 1 vendor file. Vendor changes stay off in this editor. Reload this window to load the original files.");
    // Nothing is left: the command is back to its plain off state.
    stub.warningAnswer = () => undefined;
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)?.buttons).toEqual(["Turn Vendor Changes Back On"]);
    first.subscriptions.forEach((item) => item.dispose());
  });

  it("restores the approval files again when a mode was picked after the undo", async () => {
    vendorsRunning();
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    const revoke = vi.fn(), restore = vi.fn(async () => ["Restored Cursor approval mode."]), forget = vi.fn(async () => undefined);
    const host = { ...first, secrets: { delete: forget } };
    stub.warningAnswer = (buttons) => buttons[0];
    // Each Undo ends the stored confirmation and puts the editor files back, the first one and a later one.
    await undoVendorChangesCommand(host as never, () => undefined, undefined, revoke, restore, async () => false);
    expect([revoke, forget, restore].map((spy) => spy.mock.calls.length)).toEqual([1, 1, 1]);
    await undoVendorChangesCommand(host as never, () => undefined, undefined, revoke, restore, async () => true);
    expect(stub.warnings.at(-1)).toMatchObject({ buttons: ["Retry Undo", "Turn Vendor Changes Back On"] });
    expect((stub.warnings.at(-1)!.options as { detail: string }).detail).toContain("approval mode was picked since");
    expect([revoke, forget, restore].map((spy) => spy.mock.calls.length)).toEqual([2, 2, 2]);
    expect(stub.infos.at(-1)).toBe("Nexus Hub put the approval mode back. Vendor changes stay off in this editor.");
    first.subscriptions.forEach((item) => item.dispose());
  });

  it("changes nothing in an untrusted workspace and reports a restore that could not run", async () => {
    vendorsRunning();
    const first = context();
    await ((await activate(first as never)).nativeUiReady); await pause(50);
    const patched = { ...read(claude), ...read(codex) };
    stub.trusted = false;
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)?.message).toBe("Trust this workspace to undo vendor changes. Nothing was changed.");
    expect({ ...read(claude), ...read(codex) }).toEqual(patched);
    stub.trusted = true;
    // The editor state cannot be written: the command stops before any restore and says so.
    fs.rmSync(path.join(hub, "native-ui", "state"), { recursive: true, force: true });
    fs.writeFileSync(path.join(hub, "native-ui", "state"), "not a folder");
    await stub.commands.get("nexusHubSettings.undoVendorChanges")!();
    expect(stub.warnings.at(-1)?.message).toMatch(/^Vendor changes could not be undone: .* Run Nexus-Hub: Undo vendor changes again\.$/);
    expect({ ...read(claude), ...read(codex) }).toEqual(patched);
    first.subscriptions.forEach((item) => item.dispose());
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
