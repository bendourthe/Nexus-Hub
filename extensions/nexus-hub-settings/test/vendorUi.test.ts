import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { env, stub, extensions as vscodeExtensions } from "./vscode-stub";
import { stagedVendorRoots, allowVendorChanges, installNativeUi, pendingLine, resolveEditorScope, undoVendorChanges, vendorChangesOff } from "../src/vendorUi";
import { installVendorUi, installProviderRecovery, installPortableEffort, managedFileTimes, refreshManifestScanCache, restoreVendorChanges, restoreVendorChangesUnlocked, vendorBuildStatus, withNativeUiPass } from "../src/vendorUiInstall";
import { applyNativeEffort } from "../src/nativeEffort";
vi.mock("../src/vendorUiInstall", () => ({ restoreVendorChanges: vi.fn(), restoreVendorChangesUnlocked: vi.fn(), vendorBuildStatus: vi.fn(), installVendorUi: vi.fn(), installProviderRecovery: vi.fn(), installPortableEffort: vi.fn(), withNativeUiPass: vi.fn(async (_storage: string, work: () => Promise<unknown>) => work()), managedFileTimes: vi.fn(async () => ({ code: 0, manifest: 0 })), refreshManifestScanCache: vi.fn(async () => false) }));
vi.mock("../src/nativeEffort", () => ({applyNativeEffort: vi.fn()}));
let directory: string;
let original: string | undefined;
let subscriptions: { dispose(): unknown }[];
// The native UI bridge is Windows-only; these tests exercise that path with the vendor installer mocked, on every runner.
const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
const setPlatform = (value: NodeJS.Platform) => Object.defineProperty(process, "platform", { ...platform, value });
const write = (value: unknown) => fs.writeFile(path.join(directory, "preferences.json"), JSON.stringify({ default_effort: value }));
const setup = () => installNativeUi({ subscriptions } as never);
const QUALIFIED = { version: "1.0.0", exact: true, menu: true, recovery: false, effort: false };
const ANCHORED = { version: "1.0.0", exact: false, menu: true, recovery: true, effort: true };
const NOTHING = { report: { restored: [], settled: [], skipped: [] }, field: { adopted: [], unrecognized: [] }, lines: [] };
const MENU_ONLY = { changed: true, receipt: "receipt", menuOnly: true, pending: false, version: "1.0.0" };
beforeEach(async () => {
  stub.reset(); subscriptions = []; setPlatform("win32");
  original = process.env.NEXUS_HUB_HOME; directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-ui-")); process.env.NEXUS_HUB_HOME = directory;
  vi.mocked(installVendorUi).mockReset().mockResolvedValue({ changed: false, receipt: "receipt", menuOnly: false, pending: false, version: "1.0.0" });
  // By default the running build is qualified for its exact adapter; a test that needs another state says so.
  vi.mocked(vendorBuildStatus).mockReset().mockResolvedValue(QUALIFIED);
  vi.mocked(restoreVendorChanges).mockReset().mockResolvedValue(NOTHING);
  vi.mocked(restoreVendorChangesUnlocked).mockReset().mockResolvedValue(NOTHING);
  vi.mocked(installProviderRecovery).mockReset().mockResolvedValue(false);
  vi.mocked(installPortableEffort).mockReset().mockResolvedValue(false);
  vi.mocked(managedFileTimes).mockReset().mockResolvedValue({ code: 0, manifest: 0 });
  vi.mocked(refreshManifestScanCache).mockReset().mockResolvedValue(false);
  vi.mocked(withNativeUiPass).mockReset().mockImplementation(async (_storage: string, work: () => Promise<unknown>) => work() as never);
  vi.mocked(applyNativeEffort).mockReset().mockResolvedValue({updated: 1});
  await write("medium");
});
afterEach(async () => {
  env.appName = "Visual Studio Code"; env.appRoot = ""; Object.defineProperty(process, "platform", platform);
  subscriptions.forEach((entry) => entry.dispose());
  await fs.rm(directory, { recursive: true, force: true });
  if (original === undefined) { delete process.env.NEXUS_HUB_HOME; } else { process.env.NEXUS_HUB_HOME = original; }
});
it("synchronizes Cursor's built-in Agent without requiring a hosted vendor extension", async () => {
  env.appName = "Cursor"; env.appRoot = "cursor-app";
  const apply = vi.fn().mockResolvedValue({ready: true, updated: 1});
  stub.commands.set("nexusHubSettings.cursor.applyEffort", apply);
  const bridge = (await setup())!;
  expect(installVendorUi).toHaveBeenCalledWith("cursor", "cursor-app", path.join(directory, "native-ui"), { extensionsRoot: path.resolve("cursor-app") });
  expect(apply).toHaveBeenLastCalledWith({effort: "medium", revision: "medium:"});
  await write("low"); await bridge.synchronize();
  expect(apply).toHaveBeenLastCalledWith({effort: "low", revision: "low:"});
  expect(bridge.summary()).toMatchObject({reloadRequired: false, errors: []});
});
it("requires a Cursor restart until its native command is available", async () => {
  env.appName = "Cursor"; env.appRoot = "cursor-app";
  const bridge = (await setup())!;
  expect(bridge.summary().reloadRequired).toBe(true);
  stub.commands.set("nexusHubSettings.cursor.applyEffort", vi.fn());
  await bridge.synchronize(); expect(bridge.summary().reloadRequired).toBe(false);
});
it("updates both active UI owners repeatedly and picks up newly activated vendors", async () => {
  const claude = { extensionPath: "claude", isActive: true, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: vi.fn() } };
  const codex = { extensionPath: "codex", isActive: false, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: vi.fn() } };
  stub.vendorExtensions.set("anthropic.claude-code", claude); stub.vendorExtensions.set("openai.chatgpt", codex);
  const bridge = (await setup())!;
  expect(claude.exports.applyNexusEffort).toHaveBeenLastCalledWith("medium", "medium:");
  expect(codex.exports.applyNexusEffort).not.toHaveBeenCalled(); expect(bridge.summary().reloadRequired).toBe(false);
  codex.isActive = true; await write("ultra"); await bridge.synchronize();
  expect(claude.exports.applyNexusEffort).toHaveBeenLastCalledWith("ultra", "ultra:"); expect(codex.exports.applyNexusEffort).toHaveBeenLastCalledWith("ultra", "ultra:");
  await write("low"); await bridge.synchronize(); expect(codex.exports.applyNexusEffort).toHaveBeenLastCalledWith("low", "low:");
  await write("bad"); await bridge.synchronize(); expect(codex.exports.applyNexusEffort).toHaveBeenCalledTimes(2);
});
it("reports a loaded old UI instead of claiming a live update", async () => {
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
  expect((await setup())!.summary().reloadRequired).toBe(true);
});
it("keeps Codex updating when Claude stalls and does not duplicate the pending Claude request", async () => {
  // Only the timers are faked: the start also reads the editor state from disk, which completes in real time.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"] });
  const claude = vi.fn(() => new Promise(() => {})), codex = vi.fn(async () => {});
  for (const [id, apply] of [["anthropic.claude-code", claude], ["openai.chatgpt", codex]] as const) {
    stub.vendorExtensions.set(id, {extensionPath: id, isActive: true, exports: {nexusEffortBridgeVersion: 3, applyNexusEffort: vi.fn(), applyNexusDefaults: apply}});
  }
  try {
    const starting = setup();
    for (const end = performance.now() + 15000; !codex.mock.calls.length && performance.now() < end;) { await vi.advanceTimersByTimeAsync(0); await new Promise((resolve) => setImmediate(resolve)); }
    expect(codex).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(5000);
    const bridge = (await starting)!;
    expect(bridge.summary().errors).toEqual(["Claude Code: The native effort update failed."]);
    await write("low");
    const updating = bridge.synchronize();
    await vi.advanceTimersByTimeAsync(5000); await updating;
    expect(claude).toHaveBeenCalledTimes(1);
    expect(codex).toHaveBeenLastCalledWith(expect.objectContaining({effort: "low"}));
  } finally {subscriptions.forEach(item => item.dispose()); vi.useRealTimers();}
});
it("preserves an unsupported build and reports its adapter failure", async () => {
  const apply = vi.fn(); stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: apply } });
  vi.mocked(installVendorUi).mockRejectedValueOnce(Error("Build changed and preserved"));
  const bridge = (await setup())!; expect(bridge.summary().errors).toEqual(["Codex: Build changed and preserved"]); expect(apply).not.toHaveBeenCalled();
});
it("runs the anchor recipes on a build qualified for them, without polling a missing effort bridge", async () => {
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
  vi.mocked(vendorBuildStatus).mockResolvedValue(ANCHORED);
  vi.mocked(installVendorUi).mockResolvedValueOnce(MENU_ONLY);
  vi.mocked(managedFileTimes).mockResolvedValue({ code: Date.now() + 1000, manifest: Date.now() + 1000 });
  const bridge = (await setup())!;
  await bridge.synchronize();
  // The anchor recipes cover effort and Restart; Fast mode sync and single-tab Refresh need the exact adapter and stay pending.
  expect(bridge.summary()).toMatchObject({ reloadRequired: true, errors: [], pending: ["Codex: pending for 1.0.0, usually within a day of the vendor release. Not active on this build: Fast mode sync in open conversations, single-tab Refresh. No Codex file was changed."] });
  expect(installPortableEffort).toHaveBeenCalledWith("codex", "codex", path.join(directory, "native-ui"));
  expect(applyNativeEffort).toHaveBeenCalledWith("codex", "medium", "medium:");
  await write("high"); await bridge.synchronize();
  expect(applyNativeEffort).toHaveBeenLastCalledWith("codex", "high", "high:");
});

it("reports a changed Codex toolbar before any effort or Fast preference exists", async () => {
  await fs.unlink(path.join(directory, "preferences.json"));
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
  vi.mocked(vendorBuildStatus).mockResolvedValue(ANCHORED);
  vi.mocked(installVendorUi).mockResolvedValueOnce(MENU_ONLY);
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 0, manifest: Date.now() + 1000 });
  const bridge = (await setup())!;
  expect(bridge.summary().reloadRequired).toBe(true);
  await bridge.synchronize();
  expect(bridge.summary().reloadRequired).toBe(true);
});

it("asks for a reload only when a file was written after this editor process started and its vendor is running", async () => {
  const vendor = { extensionPath: "codex", isActive: true };
  stub.vendorExtensions.set("openai.chatgpt", vendor);
  vi.mocked(vendorBuildStatus).mockResolvedValue(ANCHORED);
  vi.mocked(installVendorUi).mockResolvedValue(MENU_ONLY);
  // Written before this process started: the vendor loaded the final file, so a reload leaves nothing pending.
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 5000, manifest: 5000 });
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 10_000 }))!.summary().reloadRequired).toBe(false);
  // Written after it started, but the vendor has not loaded anything yet: it will load the patched file.
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 20_000, manifest: 0 });
  vendor.isActive = false;
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 10_000 }))!.summary().reloadRequired).toBe(false);
  vendor.isActive = true;
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 10_000 }))!.summary().reloadRequired).toBe(true);
});

it("asks every window that loaded the vendor before a write to reload, each once", async () => {
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
  vi.mocked(vendorBuildStatus).mockResolvedValue(ANCHORED);
  vi.mocked(installVendorUi).mockResolvedValue(MENU_ONLY);
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 20_000, manifest: 20_000 });
  // Two windows were already open when the files were written: the second is not silenced by the first.
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 10_000 }))!.summary().reloadRequired).toBe(true);
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 11_000 }))!.summary().reloadRequired).toBe(true);
  // The same window is asked once.
  expect((await installNativeUi({ subscriptions } as never, { hostStart: 10_000 }))!.summary().reloadRequired).toBe(false);
});

it("refreshes the editor's manifest cache once for an edited Codex manifest and not for earlier ones", async () => {
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 0, manifest: 20_000 });
  await installNativeUi({ subscriptions } as never, { hostStart: 10_000 });
  expect(refreshManifestScanCache).toHaveBeenCalledWith("codex", path.join(directory, "native-ui"), 20_000);
  vi.mocked(refreshManifestScanCache).mockClear();
  vi.mocked(managedFileTimes).mockResolvedValue({ code: 0, manifest: 5000 });
  await installNativeUi({ subscriptions } as never, { hostStart: 10_000 });
  expect(refreshManifestScanCache).not.toHaveBeenCalled();
});

it("runs every layer of every vendor inside one cross-window pass and reports a pass that could not start", async () => {
  stub.vendorExtensions.set("anthropic.claude-code", { extensionPath: "claude", isActive: false });
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
  vi.mocked(vendorBuildStatus).mockResolvedValue(ANCHORED);
  const order: string[] = [];
  vi.mocked(withNativeUiPass).mockImplementation(async (_storage: string, work: () => Promise<unknown>) => { order.push("pass:start"); const result = await work(); order.push("pass:end"); return result as never; });
  vi.mocked(restoreVendorChangesUnlocked).mockImplementation(async () => { order.push("restore"); return NOTHING; });
  vi.mocked(installVendorUi).mockImplementation(async () => { order.push("ui"); return { ...MENU_ONLY, changed: false }; });
  vi.mocked(installProviderRecovery).mockImplementation(async () => { order.push("recovery"); return false; });
  vi.mocked(installPortableEffort).mockImplementation(async () => { order.push("effort"); return false; });
  await setup();
  expect(order).toEqual(["pass:start", "restore", "ui", "recovery", "effort", "ui", "recovery", "effort", "pass:end"]);
  // Windows that start together queue behind one another's pass instead of reporting it as an error (15 minutes;
  // the holder refreshes its lock, so only live work is waited for).
  expect(vi.mocked(withNativeUiPass).mock.calls.every((call) => call[2] === 15 * 60_000)).toBe(true);
  vi.mocked(withNativeUiPass).mockRejectedValue(new Error("Another native UI operation is in progress. Nothing was changed."));
  expect((await setup())!.summary().errors).toEqual(["Another native UI operation is in progress. Nothing was changed."]);
});
it("does not install adapters in an untrusted workspace or without native vendors", async () => {
  expect(await setup()).toBeUndefined();
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true }); stub.trusted = false;
  expect(await setup()).toBeUndefined(); expect(installVendorUi).not.toHaveBeenCalled();
});
it.each(["linux", "darwin"] as const)("does not install adapters on %s", async (name) => {
  setPlatform(name); env.appName = "Cursor";
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
  expect(await setup()).toBeUndefined(); expect(installVendorUi).not.toHaveBeenCalled();
});

describe("qualified-only patching", () => {
  const PENDING = { version: "26.9999.1", exact: false, menu: false, recovery: false, effort: false };
  const pendingCodex = () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true });
    vi.mocked(vendorBuildStatus).mockResolvedValue(PENDING);
    vi.mocked(installVendorUi).mockResolvedValue({ changed: false, receipt: "", menuOnly: true, pending: true, version: "26.9999.1" });
  };

  it("writes nothing to an unqualified build and states what is pending for it, once per computer", async () => {
    pendingCodex();
    const announce = vi.fn();
    const bridge = (await installNativeUi({ subscriptions } as never, { announce }))!;
    const line = "Codex: pending for 26.9999.1, usually within a day of the vendor release. Not active on this build: the effort shown in open conversations, Fast mode sync in open conversations, single-tab Refresh, Codex-only Restart, the Open Codex tab button. No Codex file was changed.";
    expect(bridge.summary()).toMatchObject({ reloadRequired: false, errors: [], pending: [line] });
    expect(installProviderRecovery).not.toHaveBeenCalled(); expect(installPortableEffort).not.toHaveBeenCalled();
    expect(applyNativeEffort).not.toHaveBeenCalled();
    expect(announce.mock.calls).toEqual([["pending", [line]]]);
    await write("high"); await bridge.synchronize();
    expect(bridge.summary().pending).toEqual([line]);
    // A second window, or the next start, shows the same state without announcing it again.
    const again = vi.fn();
    expect((await installNativeUi({ subscriptions } as never, { announce: again }))!.summary().pending).toEqual([line]);
    expect(again).not.toHaveBeenCalled();
  });

  it("states what is pending for an unqualified Cursor build instead of failing", async () => {
    env.appName = "Cursor"; env.appRoot = "cursor-app";
    vi.mocked(installVendorUi).mockResolvedValue({ changed: false, receipt: "", menuOnly: true, pending: true, version: "3.30.0" });
    const bridge = (await setup())!;
    expect(bridge.summary()).toMatchObject({ reloadRequired: false, errors: [], pending: ["Cursor: pending for 3.30.0: run the Cursor qualification script. Not active on this build: effort and Fast mode sync in Cursor's Agent. No Cursor file was changed."] });
  });

  it("names only the parts a partly qualified build lacks, and nothing for a fully qualified one", () => {
    expect(pendingLine("Codex", "codex", { ...PENDING, exact: true, menu: true })).toBeUndefined();
    expect(pendingLine("Claude Code", "claude", { ...PENDING, recovery: true, effort: true })).toBe("Claude Code: pending for 26.9999.1, usually within a day of the vendor release. Not active on this build: Fast mode sync in open conversations. No Claude Code file was changed.");
    expect(pendingLine("Codex update", "codex", { ...PENDING, menu: true })).toContain("No Codex file was changed.");
    // The Nexus-owned tab button replaces the vendor-menu edit, so the tab button is not listed as inactive.
    expect(pendingLine("Codex", "codex", { ...PENDING }, false)).toContain("the Open Codex tab button");
    expect(pendingLine("Codex", "codex", { ...PENDING }, true)).not.toContain("the Open Codex tab button");
    expect(pendingLine("Cursor", "cursor", { ...PENDING, exact: true })).toBeUndefined();
  });

  it("never writes a newer build before it runs: the rescan only reports it and runs restores", async () => {
    const extensions = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-rescan-"));
    try {
      const running = path.join(extensions, "openai.chatgpt-26.1120.50957-win32-x64"), newer = path.join(extensions, "openai.chatgpt-26.9999.1-win32-x64");
      await fs.mkdir(running); await fs.mkdir(newer);
      stub.vendorExtensions.set("openai.chatgpt", { extensionPath: running, isActive: true, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: vi.fn() } });
      vi.mocked(vendorBuildStatus).mockImplementation(async (_vendor, root) => root === newer ? PENDING : { version: "26.1120.50957", exact: true, menu: true, recovery: false, effort: false });
      const announce = vi.fn();
      const bridge = (await installNativeUi({ subscriptions } as never, { announce, changeDelayMs: 0 }))!;
      expect(bridge.summary().pending).toBeUndefined();
      vi.mocked(installVendorUi).mockClear();
      vi.mocked(restoreVendorChanges).mockResolvedValueOnce({ report: { restored: [], settled: [], skipped: [] }, field: { adopted: [], unrecognized: [] }, lines: ["Restored Codex 26.9999.0: out/extension.js."] });
      (vscodeExtensions as unknown as { fireChange(): void }).fireChange();
      await vi.waitFor(() => expect(bridge.summary().pending).toHaveLength(1));
      expect(bridge.summary().pending![0]).toContain("Codex update: pending for 26.9999.1, usually within a day of the vendor release.");
      expect(bridge.summary().notes).toEqual(["Restored Codex 26.9999.0: out/extension.js."]);
      expect(restoreVendorChanges).toHaveBeenCalledWith(path.join(directory, "native-ui"), expect.objectContaining({ extensionsRoots: expect.arrayContaining([extensions]) }), "unqualified", { adopt: false });
      expect(installVendorUi).not.toHaveBeenCalled(); expect(installProviderRecovery).not.toHaveBeenCalled(); expect(installPortableEffort).not.toHaveBeenCalled();
      expect(announce.mock.calls.map((call) => call[0])).toEqual(["restored", "pending"]);
    } finally { subscriptions.forEach((entry) => entry.dispose()); subscriptions = []; await fs.rm(extensions, { recursive: true, force: true }); }
  });
});

describe("restores at start", () => {
  it("runs the field restore once, then only restores what the list no longer allows", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
    await setup();
    expect(vi.mocked(restoreVendorChangesUnlocked).mock.calls[0]!.slice(2)).toEqual(["unqualified", { adopt: true }]);
    await setup();
    expect(vi.mocked(restoreVendorChangesUnlocked).mock.calls[1]!.slice(2)).toEqual(["unqualified", { adopt: false }]);
  });

  it("shows restored files as notes and files that could not be restored as problems, before any install", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
    const order: string[] = [];
    vi.mocked(restoreVendorChangesUnlocked).mockImplementation(async () => { order.push("restore"); return { report: { restored: [], settled: [], skipped: [] }, field: { adopted: [], unrecognized: [] }, lines: ["Restored Codex 26.9999.1: package.json.", "Not restored Codex 26.9999.1: out/extension.js: left alone. Reinstall Codex to get a clean copy."] }; });
    vi.mocked(installVendorUi).mockImplementation(async () => { order.push("install"); return { changed: false, receipt: "receipt", menuOnly: false, pending: false, version: "1" }; });
    const announce = vi.fn();
    const bridge = (await installNativeUi({ subscriptions } as never, { announce }))!;
    expect(order).toEqual(["restore", "install"]);
    expect(bridge.summary()).toMatchObject({ reloadRequired: false, errors: ["Not restored Codex 26.9999.1: out/extension.js: left alone. Reinstall Codex to get a clean copy."], notes: ["Restored Codex 26.9999.1: package.json."] });
    expect(announce).toHaveBeenCalledWith("restored", expect.arrayContaining(["Restored Codex 26.9999.1: package.json."]));
  });

  it("keeps the field restore open while a marked file is unrecognized, and lists it again at the next start", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
    const line = "Not restored Codex: out/extension.js in openai.chatgpt-1.0.0: it matches neither the vendor original nor what Nexus-Hub wrote, so it was left alone. Reinstall Codex to get a clean copy.";
    const unrecognized = { ...NOTHING, field: { adopted: [], unrecognized: [{ vendor: "codex" as const, root: "codex", relative: "out/extension.js", reason: "left alone" }] }, lines: [line] };
    vi.mocked(restoreVendorChangesUnlocked).mockResolvedValue(unrecognized);
    const blocked = "Codex: not changed, because an earlier change could not be restored.";
    expect((await setup())!.summary().errors).toEqual([line, blocked]);
    expect((await setup())!.summary().errors).toEqual([line, blocked]);
    expect(vi.mocked(restoreVendorChangesUnlocked).mock.calls.map((call) => call[3])).toEqual([{ adopt: true }, { adopt: true }]);
    // Once the user reinstalled the vendor extension nothing is unrecognized, and the field restore is done.
    vi.mocked(restoreVendorChangesUnlocked).mockResolvedValue(NOTHING);
    await setup(); await setup();
    expect(vi.mocked(restoreVendorChangesUnlocked).mock.calls.map((call) => call[3]).slice(2)).toEqual([{ adopt: true }, { adopt: false }]);
  });

  it("writes nothing more to a vendor whose earlier change could not be restored, and says so", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
    stub.vendorExtensions.set("anthropic.claude-code", { extensionPath: "claude", isActive: false });
    const failed = "Not restored Codex 26.9999.1: out/extension.js: the file changed after Nexus-Hub changed it, so it was left alone. Reinstall Codex to get a clean copy.";
    vi.mocked(restoreVendorChangesUnlocked).mockResolvedValue({ ...NOTHING, report: { restored: [], settled: [], skipped: [{ vendor: "codex", root: "codex", relative: "out/extension.js", recipe: "native-recovery-anchor", build: "26.9999.1", reason: "left alone" }] }, lines: [failed] });
    const bridge = (await setup())!;
    expect(vi.mocked(installVendorUi).mock.calls.map((call) => call[0])).toEqual(["claude"]);
    expect(bridge.summary().errors).toEqual([failed, "Codex: not changed, because an earlier change could not be restored."]);
  });

  it("reports a restore that could not run and still installs qualified adapters", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: false });
    vi.mocked(restoreVendorChangesUnlocked).mockRejectedValueOnce(new Error("disk error"));
    const bridge = (await setup())!;
    expect(bridge.summary().errors).toEqual(["Vendor files were not checked for earlier changes: disk error"]);
    expect(installVendorUi).toHaveBeenCalled();
    // The field restore is not marked done, so the next start tries it again.
    await setup();
    expect(vi.mocked(restoreVendorChangesUnlocked).mock.calls.at(-1)!.slice(2)).toEqual(["unqualified", { adopt: true }]);
  });
});

describe("Nexus-Hub: Undo vendor changes", () => {
  const context = { extensionUri: { fsPath: path.join("editor-extensions", "nexus-hub.nexus-hub-settings-0.0.0") } };

  it("turns vendor changes off first, restores everything in this editor's scope, and stays off until allowed again", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: path.join("editor-extensions", "openai.chatgpt-1.0.0"), isActive: true, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: vi.fn() } });
    expect(await vendorChangesOff(context)).toBe(false);
    vi.mocked(restoreVendorChanges).mockImplementationOnce(async () => { expect(await vendorChangesOff(context)).toBe(true); return { report: { restored: [], settled: [], skipped: [] }, field: { adopted: [], unrecognized: [] }, lines: ["Restored Codex 1.0.0: package.json."] }; });
    expect((await undoVendorChanges(context)).lines).toEqual(["Restored Codex 1.0.0: package.json."]);
    expect(restoreVendorChanges).toHaveBeenCalledWith(path.join(directory, "native-ui"), { extensionsRoots: [path.resolve("editor-extensions")], cursorRoot: undefined }, "all");
    // While off, a start restores but installs nothing and applies nothing.
    vi.mocked(installVendorUi).mockClear();
    const bridge = (await installNativeUi({ subscriptions, ...context } as never))!;
    expect(installVendorUi).not.toHaveBeenCalled();
    expect(bridge.summary()).toEqual({ reloadRequired: false, errors: [], vendorChangesOff: true });
    await allowVendorChanges(context);
    expect(await vendorChangesOff(context)).toBe(false);
    bridge.record([], false);
    expect(bridge.summary().vendorChangesOff).toBeUndefined();
  });

  it("leaves vendor changes on when the restore could not run, so the command offers the undo again", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: path.join("editor-extensions", "openai.chatgpt-1.0.0"), isActive: true });
    vi.mocked(restoreVendorChanges).mockRejectedValueOnce(new Error("Another native UI operation is in progress. Nothing was changed."));
    await expect(undoVendorChanges(context)).rejects.toThrow("Another native UI operation is in progress");
    expect(await vendorChangesOff(context)).toBe(false);
  });

  it("shows the undo result in a window that was already running and stops applying effort there", async () => {
    const apply = vi.fn();
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "codex", isActive: true, exports: { nexusEffortBridgeVersion: 2, applyNexusEffort: apply } });
    const bridge = (await setup())!;
    expect(apply).toHaveBeenCalledTimes(1);
    bridge.record(["Restored Codex 1.0.0: package.json.", "Not restored Codex 1.0.0: out/extension.js: left alone."], true);
    expect(bridge.summary()).toMatchObject({ reloadRequired: false, errors: ["Not restored Codex 1.0.0: out/extension.js: left alone."], notes: ["Restored Codex 1.0.0: package.json."], vendorChangesOff: true });
    await write("low"); await bridge.synchronize();
    expect(apply).toHaveBeenCalledTimes(1);
  });

  it("scopes Cursor to its own application folder", async () => {
    env.appName = "Cursor"; env.appRoot = "cursor-app";
    const { scope, key } = await resolveEditorScope(context);
    expect(scope).toEqual({ extensionsRoots: [path.resolve("editor-extensions")], cursorRoot: path.resolve("cursor-app") });
    expect(key).toBe(path.resolve("editor-extensions"));
    expect((await resolveEditorScope({})).key).toBe(path.resolve("cursor-app"));
  });
});


describe("a vendor update installed while the window runs", () => {
  async function extensionsWith(entries: unknown, staged = true): Promise<{ root: string; running: string; next: string }> {
    const root = path.join(directory, "extensions"), running = path.join(root, "openai.chatgpt-1.0.0"), next = path.join(root, "openai.chatgpt-2.0.0");
    await fs.mkdir(running, { recursive: true }); await fs.writeFile(path.join(running, "package.json"), "{}");
    if (staged) { await fs.mkdir(next, { recursive: true }); await fs.writeFile(path.join(next, "package.json"), "{}"); }
    await fs.writeFile(path.join(root, "extensions.json"), JSON.stringify(entries));
    return { root, running, next };
  }

  it("finds the newly installed folder, never the running one or a path outside the extensions folder", async () => {
    const { root, running, next } = await extensionsWith([
      { identifier: { id: "openai.chatgpt" }, relativeLocation: "openai.chatgpt-2.0.0" },
      { identifier: { id: "openai.chatgpt" }, relativeLocation: "openai.chatgpt-1.0.0" },
      { identifier: { id: "openai.chatgpt" }, relativeLocation: "..\\outside" },
      { identifier: { id: "anthropic.claude-code" }, relativeLocation: "anthropic.claude-code-9.0.0" },
    ]);
    expect(await stagedVendorRoots(root, "openai.chatgpt", running)).toEqual([next]);
    expect(await stagedVendorRoots(path.join(directory, "missing"), "openai.chatgpt", running)).toEqual([]);
  });

  it("prepares the new folder when the editor records the update, so the next start needs no reload", async () => {
    const { running, next } = await extensionsWith([{ identifier: { id: "openai.chatgpt" }, relativeLocation: "openai.chatgpt-2.0.0" }]);
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: running, isActive: true });
    vi.mocked(vendorBuildStatus).mockResolvedValue({ ...ANCHORED, exact: true });
    vi.mocked(installVendorUi).mockResolvedValue(MENU_ONLY);
    await installNativeUi({ subscriptions } as never, { hostStart: 10_000, stagedDelayMs: 0 });
    vi.mocked(installVendorUi).mockClear();
    vscodeExtensions.fireChange();
    await vi.waitFor(() => expect(installVendorUi).toHaveBeenCalledWith("codex", next, path.join(directory, "native-ui")));
    expect(installVendorUi).not.toHaveBeenCalledWith("codex", running, expect.anything());
    await vi.waitFor(() => expect(refreshManifestScanCache).toHaveBeenCalledWith(next, path.join(directory, "native-ui"), expect.any(Number)));
  });
});
