import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installProviderRecovery, installVendorUi, restoreVendorUi } from "../src/vendorUiInstall";
import { listReceipts } from "../src/vendorReceipts";
import { claudeUiAdopt, claudeUiApi, codexUiApi, patchClaude, patchCodex, patchedUiSource, recipeForVersion, UI_RECIPES, uiHash, type UiRecipe } from "../src/vendorUiPatch";
import { codexRecoveryApi, codexSessionTracker } from "../src/vendorRecovery";

const claude = recipeForVersion("claude", "2.1.332")!;
const codex = recipeForVersion("codex", "26.1120.50957")!;
const SESSION = "12345678-1234-1234-1234-123456789abc";

// Anchors below are copied from the vendor builds this recipe qualifies; everything between them is a stand-in.
const CLAUDE_HOST = "function G(){}if(r)YQ(e,n,r)}function j6n(e,t){}";
const CLAUDE_WEBVIEW = "Ne(()=>{let i=this.connection.value?.config.value,s=i?.claudeSettings?.applied,a=s!==void 0?s.effort:void 0;});";
const INITIALIZE = 'async initializeWebview(t,r,n,o){let i=0;let s=new K2;this.registerClientCoordinationForWebview(t,n,s);this.workerBusMessageHandler.registerWebview(t);let a=t.onDidReceiveMessage(l=>{if(s.markMessageReceived(),l.type==="ready")o?.()});this.subscriptions.push(a,n(()=>{s.dispose(),this.chunkedMessageSender.dispose(t)})),t.html=await $$(this.extensionUri,t,this.webviewMetaTags(t)),s.start()}';
const PANEL = 'async createNewPanel(){let t=Rq("/extension/panel/new"),r=yt.window.activeTextEditor?.viewColumn??yt.ViewColumn.Active;await yt.commands.executeCommand("vscode.openWith",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}';
const TAIL = 'Ye().warning("Desktop bridge init failed",{safe:{},sensitive:{error:J}})}})()}';
const CODEX_HOST = `class P{startCodexProcess(){return{success:true}}${INITIALIZE}${PANEL}}function qAr(e){process.platform==="darwin"&&(async()=>{try{}catch(J){${TAIL}function next(){}`;
const CODEX_WEBVIEW = "function ycr(e,t){let re;return n[33]!==z||n[34]!==te||n[35]!==_||n[36]!==ne?(re={},re):re}var a;";

describe("qualified build list", () => {
  it("keeps the earlier builds and adds the new ones, each with its own file hashes", () => {
    expect(UI_RECIPES.claude.map((recipe) => recipe.version)).toEqual(["2.1.318", "2.1.332"]);
    expect(UI_RECIPES.codex.map((recipe) => recipe.version)).toEqual(["26.1021.22027", "26.1120.50957", "26.1204.51411", "26.1209.21055"]);
    for (const recipe of [...UI_RECIPES.claude, ...UI_RECIPES.codex]) {
      expect(Object.keys(recipe.files).length).toBe(2);
      for (const hash of Object.values(recipe.files)) { expect(hash).toMatch(/^[a-f0-9]{64}$/); }
    }
    expect(recipeForVersion("codex", "26.9999.1")).toBeUndefined();
  });

  it("refuses any file whose hash no qualified build lists", () => {
    for (const [vendor, relative] of [["claude", "extension.js"], ["claude", "webview/index.js"], ["codex", "out/extension.js"], ["codex", "webview/assets/app-initial-31f2b6f9e90d.js"]] as const) {
      expect(() => patchedUiSource(vendor, relative, CLAUDE_HOST + CODEX_HOST)).toThrow("its current file was preserved");
    }
  });
});

describe("Claude 2.1.332", () => {
  const profile = claude.claude!;

  it("returns its API from the end of the activation function and nowhere else", () => {
    const patched = patchClaude(profile, "extension.js", CLAUDE_HOST);
    expect(patched.startsWith("function G(){}if(r)YQ(e,n,r);return{nexusEffortBridgeVersion:3,")).toBe(true);
    expect(patched.endsWith("}function j6n(e,t){}")).toBe(true);
    expect(patched).toContain("YF?.allComms");
    expect(patched).not.toContain("zre");
    expect(() => patchClaude(profile, "extension.js", "no anchor here")).toThrow("does not match");
    expect(() => patchClaude(profile, "extension.js", CLAUDE_HOST + CLAUDE_HOST)).toThrow("does not match");
  });

  it("reads the configuration through this build's variable names", () => {
    const patched = patchClaude(profile, "webview/index.js", CLAUDE_WEBVIEW);
    expect(patched).toContain("let i=this.connection.value?.config.value;const nexus=i?.nexusEffort;");
    expect(patched).toContain("const nexusFast=i?.nexusFast?.[this.claudeChannelId];");
    expect(patched).toContain("let s=i?.claudeSettings?.applied,a=s!==void 0");
    expect(() => patchClaude(profile, "webview/index.js", CLAUDE_WEBVIEW.replace("i?.claudeSettings", "x?.claudeSettings"))).toThrow("does not match");
  });

  it("applies effort, restart and Fast mode through the host singleton named for this build", async () => {
    const write = vi.fn(async (_id: string, settings: { effortLevel: string; ultracode: boolean }): Promise<void> => { comm.cachedClaudeSettings.applied = { effort: settings.effortLevel, ultracode: settings.ultracode }; });
    const query = { applyFlagSettings: vi.fn(), reinitialize: vi.fn(async () => ({ fast_mode_state: "on" })) };
    const comm = {
      cachedClaudeSettings: { applied: { effort: "high", ultracode: false } }, config: Promise.resolve({}), getCurrentState: () => ({}),
      channels: new Map([["chat", {}]]), writeUserSettingsAndPush: write, send: vi.fn(), restartSessionsWhenIdle: vi.fn(),
      withChannel: async (_id: string, work: (channel: unknown) => Promise<void>) => work({ query }),
    };
    const api = new Function("YF", claudeUiApi("YF", profile.recovery))({ allComms: [comm] });
    await api.applyNexusEffort("low", "one");
    expect(write).toHaveBeenCalledWith("chat", { effortLevel: "low", ultracode: false }, true);
    await api.applyNexusFastMode(true, "fast-one");
    expect(query.applyFlagSettings).toHaveBeenCalledWith({ fastMode: true });
    expect(await api.nexusRestartProvider()).toEqual({ sessions: 1 });
    expect(comm.restartSessionsWhenIdle).toHaveBeenCalledTimes(1);
  });

  it("adopts a pushed effort through the variable the build names", () => {
    const model = { adoptAppliedEffort: vi.fn() };
    new Function("i", claudeUiAdopt("i")).call(model, { nexusEffort: { effort: "medium", revision: "one" } });
    expect(model.adoptAppliedEffort).toHaveBeenCalledWith({ effort: "medium", ultracodeRequested: false }, { available: true });
  });
});

describe("Codex 26.1120.50957", () => {
  const profile = codex.codex!;

  it("opens a distinct panel document per request using this build's names", async () => {
    const executeCommand = vi.fn(); let sequence = 0;
    const provider = new Function("yt", "Rq", "e", "Bdt", `return{${profile.panel.unique}}`)(
      { window: { activeTextEditor: { viewColumn: 2 } }, ViewColumn: { Active: -1 }, commands: { executeCommand } },
      (route: string) => new URL("codex://editor" + route), { customEditorViewType: "editor" }, { randomUUID: () => String(++sequence) },
    );
    await provider.createNewPanel(); await provider.createNewPanel();
    expect(executeCommand.mock.calls[0]![1].pathname).toBe("/extension/panel/new");
    expect(executeCommand.mock.calls[0]![1].href).not.toBe(executeCommand.mock.calls[1]![1].href);
  });

  it("restarts the connection and refreshes through the provider and connection it names", async () => {
    const handler = () => undefined;
    const provider = { fatalError: new Error("old"), nexusRefreshPanels: vi.fn().mockResolvedValue({ refreshed: 1 }), broadcastToAllViews: vi.fn() };
    const connection = { initialized: false, internalNotificationHandlers: new Set([handler]), startCodexProcess: vi.fn(() => { connection.internalNotificationHandlers.clear(); connection.initialized = true; return { success: true }; }) };
    const api = new Function("H", "m", codexUiApi("H", { host: "H", conn: "m" }))(provider, connection);
    expect(await api.nexusRestartProvider()).toEqual({ refreshed: 1 });
    expect(connection.internalNotificationHandlers.has(handler)).toBe(true);
    expect(provider.fatalError).toBeNull();
    api.applyNexusDefaults({ effort: "low", effortRevision: "one" });
    expect(provider.broadcastToAllViews).toHaveBeenCalledWith({ type: "nexus-defaults-v2", effort: "low", effortRevision: "one" });
  });

  it("patches the host in place and refuses an unmatched or ambiguous anchor", () => {
    const patched = patchCodex(profile, "out/extension.js", CODEX_HOST);
    expect(patched).toContain("nexusEffortBridgeVersion:3");
    expect(patched).toContain("H.broadcastToAllViews");
    expect(patched).toContain('"/extension/panel/new?nexus="');
    expect(patched).toContain("async nexusRefreshPanels(all)");
    expect(patched).toContain('t.html="";t.html=await $$(this.extensionUri,t,this.webviewMetaTags(t));');
    expect(() => patchCodex(profile, "out/extension.js", CODEX_HOST.replace(TAIL, "no tail"))).toThrow("does not match");
    expect(() => patchCodex(profile, "out/extension.js", CODEX_HOST + PANEL)).toThrow("does not match");
  });

  it("calls both bridges where the settings hook returns, with this build's names", () => {
    const patched = patchCodex(profile, "webview/assets/app-initial-31f2b6f9e90d.js", CODEX_WEBVIEW);
    expect(patched.includes("function ycr(e,t){nexusUseEffortBridge(z,te,C,r);nexusUseDefaultsBridge(z,te,C,r,ne,h);let re;return")).toBe(true);
    expect(patched).toContain("const catalog=eU({hostId");
    expect(patched).toContain("hU.useEffect(()=>");
    expect(patched).toContain('mg();pg.postMessage({type:"nexus-panel-session"');
    expect(patched).not.toContain("nexusInitVscode");
    expect(patched).not.toContain("message-bus");
    expect(() => patchCodex(profile, "webview/assets/app-initial-31f2b6f9e90d.js", "no anchor")).toThrow("does not match");
  });

  it("reports the conversation id only for a valid local route", () => {
    const bridge = { postMessage: vi.fn() }, init = vi.fn();
    const effect = new Function("hU", "hostId", "sessionId", "mg", "pg", codexSessionTracker(profile.webview.tracker));
    const react = { useEffect: (run: () => void) => run() };
    effect(react, "remote", SESSION, init, bridge); effect(react, "local", "../x", init, bridge);
    expect(bridge.postMessage).not.toHaveBeenCalled();
    effect(react, "local", SESSION, init, bridge);
    expect(init).toHaveBeenCalledTimes(1);
    expect(bridge.postMessage).toHaveBeenCalledWith({ type: "nexus-panel-session", id: SESSION });
    expect(codexRecoveryApi({ host: "H", conn: "m" })).toContain("m.startCodexProcess()");
  });
});

describe("upgrading a build the provider-only integrations already handled", () => {
  let scratch: string, root: string, storage: string, recipe: UiRecipe;
  // The fixture build is qualified through the test seam: first for the anchor recipe only, then for the exact adapter and the menu.
  const anchor = { qualified: [{ vendor: "codex" as const, version: "26.9999.5", files: {}, recipes: ["native-recovery-anchor"] }] };
  const exact = { qualified: [{ vendor: "codex" as const, version: "26.9999.5", files: {}, recipes: ["codex-ui-exact", "codex-tab-menu"] }] };
  const manifest = () => JSON.stringify({
    publisher: "openai", name: "chatgpt", version: "26.9999.5",
    contributes: { commands: [{ command: "chatgpt.openSidebar", title: "Open Codex", icon: "$(codex)" }, { command: "chatgpt.newCodexPanel", title: "New" }], menus: { "editor/title": [{ command: "chatgpt.openSidebar", group: "navigation" }] } },
  }, null, 2) + "\n";
  const read = (relative: string) => fs.readFile(path.join(root, relative), "utf8");

  beforeEach(async () => {
    scratch = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-recipe-"));
    root = path.join(await fs.realpath(scratch), "openai.chatgpt-26.9999.5");
    storage = path.join(scratch, "native-ui");
    await fs.mkdir(path.join(root, "out"), { recursive: true });
    await fs.writeFile(path.join(root, "package.json"), manifest());
    await fs.writeFile(path.join(root, "out", "extension.js"), CODEX_HOST);
    recipe = { version: "26.9999.5", files: { "out/extension.js": uiHash(CODEX_HOST) }, codex: codex.codex! };
    (UI_RECIPES.codex as UiRecipe[]).push(recipe);
  });
  afterEach(async () => { (UI_RECIPES.codex as UiRecipe[]).splice(UI_RECIPES.codex.indexOf(recipe), 1); await fs.rm(scratch, { recursive: true, force: true }); });

  it("replaces the provider-only registration with the exact adapter and restores the untouched file", async () => {
    expect(await installProviderRecovery("codex", root, storage, anchor)).toBe(true);
    expect(await read("out/extension.js")).toContain("nexusHub.nativeRecovery.v1");
    const result = await installVendorUi("codex", root, storage, exact);
    expect(result).toMatchObject({ changed: true, menuOnly: false, pending: false });
    const patched = await read("out/extension.js");
    expect(patched).toContain("nexusRefreshPanels(false)");
    expect(patched).not.toContain("nexusHub.nativeRecovery.v1");
    expect((await installVendorUi("codex", root, storage, exact)).changed).toBe(false);
    // One receipt per file covers both layers, so the restore returns the vendor bytes, not the first layer.
    expect((await restoreVendorUi(storage, root)).restored.map((entry) => entry.relative).sort()).toEqual(["out/extension.js", "package.json"]);
    expect(await read("out/extension.js")).toBe(CODEX_HOST);
    expect(await read("package.json")).toBe(manifest());
  });

  it("rolls back and keeps no receipt when a later step of the same install fails", async () => {
    await expect(installVendorUi("codex", root, storage, { ...exact, afterWrite: (file) => { if (file.endsWith("extension.js")) { throw new Error("the second file could not be written"); } } })).rejects.toThrow("the second file could not be written");
    expect(await read("out/extension.js")).toBe(CODEX_HOST);
    expect(await read("package.json")).toBe(manifest());
    expect(await listReceipts(storage)).toEqual([]);
    expect((await installVendorUi("codex", root, storage, exact)).changed).toBe(true);
  });

  it("throws the first error even when the rollback itself fails, and keeps the receipt of the file it could not roll back", async () => {
    const file = path.join(root, "out", "extension.js");
    await expect(installVendorUi("codex", root, storage, { ...exact, afterWrite: async (written) => {
      if (!written.endsWith("extension.js")) { return; }
      // The written file becomes unreadable for the rollback.
      await fs.rm(file); await fs.mkdir(file);
      throw new Error("the first failure");
    } })).rejects.toThrow("the first failure");
    expect((await listReceipts(storage)).map((entry) => entry.receipt?.relative)).toEqual(["out/extension.js"]);
  });

  it("still refuses a file somebody else edited after the provider-only step", async () => {
    await installProviderRecovery("codex", root, storage, anchor);
    const edited = (await read("out/extension.js")) + "\n// local change\n";
    await fs.writeFile(path.join(root, "out", "extension.js"), edited);
    await expect(installVendorUi("codex", root, storage, exact)).rejects.toThrow("customized");
    expect(await read("out/extension.js")).toBe(edited);
  });
});
