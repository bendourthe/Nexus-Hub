import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { stub } from "./vscode-stub";
import { COULD_NOT_CHECK, isWorking } from "../src/featureState";
import { capabilitiesFor, fastModeReason } from "../src/viewModel";
import { FeatureProbe, loadHostDescriptors, PROBE_TIMEOUT_MS, REPROBE_DELAY_MS } from "../src/featureProbe";

const descriptors = loadHostDescriptors();
const codexManifest = { version: "26.1212.42035", contributes: { commands: [{ command: "chatgpt.newCodexPanel" }] } };
const claudeManifest = { version: "2.1.351", contributes: { configuration: { properties: { "claudeCode.initialPermissionMode": {}, "claudeCode.preferredLocation": {} } } } };
const show = [{ control: "effort", tool: "codex", state: "in-effect" }, { control: "effort", tool: "claude", state: "in-effect" }] as never;

beforeEach(() => {
  stub.reset();
  stub.commands.set("chatgpt.newCodexPanel", () => undefined);
  stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: codexManifest });
  stub.vendorExtensions.set("anthropic.claude-code", { extensionPath: "", isActive: true, packageJSON: claudeManifest });
});
afterEach(() => { vi.useRealTimers(); });

describe("host descriptor", () => {
  it("names the four hosts with their ids", () => {
    expect(descriptors.codex.extension).toBe("openai.chatgpt");
    expect(descriptors.claude.keys).toContain("claudeCode.initialPermissionMode");
    expect(descriptors.antigravity.commands).toContain("antigravity.moveBetweenEditorAndSidebar");
    expect(descriptors.cursor.extension).toBeNull();
  });
  it("fails soft when the descriptor is missing", () => {
    expect(loadHostDescriptors("Z:/does-not-exist").codex.extension).toBeNull();
  });
});

describe("feature probe", () => {
  it("reads the editor and the declared manifests into feature states", async () => {
    const states = await new FeatureProbe(descriptors).refresh({ show });
    expect(states.tab.codex!.headline).toBe("live");
    expect(states.approvals.claude!.headline).toBe("next-session");
    expect(states.effort.codex!.headline).toBe("next-session");
  });
  it("counts a Codex command only when the manifest declares it", async () => {
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: "", isActive: true, packageJSON: { version: "1", contributes: {} } });
    const states = await new FeatureProbe(descriptors).refresh({ show });
    expect(states.tab.codex!.headline).toBe("unavailable");
  });
  it("carries the relay and the listed build into the states", async () => {
    const states = await new FeatureProbe(descriptors).refresh({ show, liveEffort: { connected: 2, byProvider: { codex: 2 }, applied: 2, reloadRequired: false }, uiEffort: { reloadRequired: false, errors: [], builds: { codex: { version: "26.1209.21055", exact: true, menu: true, recovery: true, effort: true } } } });
    expect(states.effort.codex!.headline).toBe("live");
    expect(states.refresh.codex!.paths[0]!.source).toBe("adapter");
  });
  it("keeps the previous states, marked stale, when the editor lookup throws, and logs once", async () => {
    const lines: string[] = [];
    const probe = new FeatureProbe(descriptors, (line) => lines.push(line));
    await probe.refresh({ show });
    const original = stub.commands;
    const failing = { get keys(): never { throw new Error("boom"); }, get size(): number { throw new Error("boom"); }, [Symbol.iterator](): never { throw new Error("boom"); } };
    stub.commands = failing as never;
    const states = await probe.refresh({ show });
    stub.commands = original;
    expect(states.tab.codex!.paths.every((p) => p.reason.endsWith("(last known result)"))).toBe(true);
    expect(lines).toHaveLength(1);
  });
  it("keeps the previous states when the editor does not answer in time", async () => {
    vi.useFakeTimers();
    const probe = new FeatureProbe(descriptors);
    const first = probe.refresh({ show }); await vi.advanceTimersByTimeAsync(0); await first;
    const slow = (await import("vscode")).commands as unknown as { getCommands: () => Promise<string[]> };
    const original = slow.getCommands; slow.getCommands = () => new Promise(() => undefined);
    const pending = probe.refresh({ show }); await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS + 10);
    const states = await pending; slow.getCommands = original;
    expect(states.tab.codex!.paths[0]!.reason).toContain("(last known result)");
  });
  it("serializes overlapping refreshes and applies the newest", async () => {
    const probe = new FeatureProbe(descriptors);
    const a = probe.refresh({ show: [] as never }); const b = probe.refresh({ show });
    await a; await b;
    expect(probe.current().effort.codex!.headline).toBe("next-session");
  });
  it("re-probes after an extension change settles and on the interval", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const disposables = new FeatureProbe(descriptors).watch(refresh);
    (await import("vscode")).extensions.fireChange(); (await import("vscode")).extensions.fireChange();
    vi.advanceTimersByTime(REPROBE_DELAY_MS + 1);
    expect(refresh).toHaveBeenCalledTimes(1);
    disposables.forEach((d) => d.dispose());
  });
});

describe("relay facts by provider", () => {
  const twoClaude = { connected: 2, byProvider: { claude: 2 }, applied: 2, reloadRequired: false };
  it("does not count Claude sessions for Codex or offer Codex a live path without its own relay", async () => {
    const states = await new FeatureProbe(descriptors).refresh({ show, liveEffort: twoClaude });
    expect(states.effort.claude!.paths.some((p) => p.source === "relay" && p.timing === "live")).toBe(true);
    expect(states.effort.codex!.paths.some((p) => p.timing === "live" && p.source === "relay")).toBe(false);
    expect(states.effort.codex!.headline).toBe("next-session");
  });
  it("counts sessions by provider from the rows when no count map is given", async () => {
    const rows = [{ provider: "claude", session: "a", requested: null, acknowledged: null, effective: null, manual: null, stale: null }] as never;
    const states = await new FeatureProbe(descriptors).refresh({ show, liveEffort: { connected: 1, applied: 0, reloadRequired: false, sessions: rows } });
    expect(states.effort.claude!.paths.find((p) => p.source === "relay")!.reason).toContain("1 connected Claude Code session");
    expect(states.effort.codex!.paths.find((p) => p.source === "relay")!.timing).toBe("next-session");
  });
  it("offers no Claude Fast path when Claude Code is not installed", async () => {
    stub.vendorExtensions.delete("anthropic.claude-code");
    const states = await new FeatureProbe(descriptors).refresh({ show: [{ control: "effort", tool: "codex", state: "in-effect" }] as never, liveEffort: { connected: 0, byProvider: {}, applied: 0, reloadRequired: false } });
    expect(states.fast.claude).toBeUndefined();
  });
  it("offers no Claude Fast path when Claude Code is not bridged or its setup failed", async () => {
    const base = { connected: 0, byProvider: {}, applied: 0, reloadRequired: false };
    const missing = await new FeatureProbe(descriptors).refresh({ show, liveEffort: { ...base, missing: ["Claude Code"], reloadRequired: true } });
    expect(isWorking(missing.fast.claude)).toBe(false);
    const failed = await new FeatureProbe(descriptors).refresh({ show, liveEffort: { ...base, failed: ["claude"], error: "A custom Claude process wrapper is already configured; it was preserved." } });
    expect(isWorking(failed.fast.claude)).toBe(false);
    const ok = await new FeatureProbe(descriptors).refresh({ show, liveEffort: base });
    expect(isWorking(ok.fast.claude)).toBe(true);
  });
});

describe("first probe that fails", () => {
  it("reads could not check, not an empty editor, when the first probe throws", async () => {
    const probe = new FeatureProbe(descriptors);
    const original = stub.commands;
    stub.commands = { get keys(): never { throw new Error("boom"); }, get size(): number { throw new Error("boom"); }, [Symbol.iterator](): never { throw new Error("boom"); } } as never;
    const states = await probe.refresh({ show });
    stub.commands = original;
    expect(states.restart.claude).toMatchObject({ headline: "unavailable" });
    expect(states.restart.claude!.paths[0]!.reason).toBe(COULD_NOT_CHECK);
    expect(capabilitiesFor("Visual Studio Code", states)?.extensionSettings).toBe(true);
    expect(fastModeReason(states)).toBe(COULD_NOT_CHECK);
  });
  it("reads could not check when the first probe times out, and before any probe", async () => {
    vi.useFakeTimers();
    const probe = new FeatureProbe(descriptors);
    expect(probe.current().effort.claude!.paths[0]!.reason).toBe(COULD_NOT_CHECK);
    const slow = (await import("vscode")).commands as unknown as { getCommands: () => Promise<string[]> };
    const original = slow.getCommands; slow.getCommands = () => new Promise(() => undefined);
    const pending = probe.refresh({ show }); await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS + 10);
    const states = await pending; slow.getCommands = original;
    expect(states.tab.codex!.paths[0]!.reason).toBe(COULD_NOT_CHECK);
  });
});
