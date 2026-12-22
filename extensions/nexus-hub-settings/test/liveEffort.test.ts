import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as vscode from "vscode";
import { NEXT_SESSION, effortTiming, sessionRows, installLiveEffort, nextSessionSettings, preparePortableRuntime, prepareWindowsRuntime, resetWrapperSettings, shellLauncher, unwritableSettings, reconnectProviders, repointLaunchers, type ReconnectDeps } from "../src/liveEffort";
import { RELAY_GENERATION, vendorBinaryPath } from "../src/liveEffortProxy";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { readEditorState, updateEditorState } from "../src/vendorReceipts";
import { connectionCheckIssue } from "../src/viewModel";
import { stub, Uri } from "./vscode-stub";

const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const directories: string[] = [];
beforeEach(() => stub.reset());
afterEach(async () => { vi.unstubAllEnvs(); for (const directory of directories.splice(0)) { await fs.rm(directory, { recursive: true, force: true }); } });

describe.skipIf(process.platform !== "win32")("real Windows protocol launcher", () => {
  async function installation() {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-install-live-")); directories.push(directory); vi.stubEnv("NEXUS_HUB_HOME", directory);
    for (const [id, binary] of [["anthropic.claude-code", "resources/native-binary/claude.exe"], ["openai.chatgpt", "bin/windows-x86_64/codex.exe"]]) {
      const location = path.join(directory, id! + "-1.0.0", binary!); await fs.mkdir(path.dirname(location), { recursive: true }); await fs.writeFile(location, "native-test-placeholder");
      stub.vendorExtensions.set(id!, { extensionPath: path.join(directory, id! + "-1.0.0"), isActive: true });
    }
    stub.defaults["claudeCode.claudeProcessWrapper"] = ""; stub.defaults["chatgpt.cliExecutable"] = "";
    const saved = new Map<string, unknown>();
    const context = { extensionUri: Uri.file(extension), globalStorageUri: Uri.file(path.join(directory, "profile")), globalState: { get: (key: string) => saved.get(key), update: async (key: string, value: unknown) => { saved.set(key, value); } } } as unknown as vscode.ExtensionContext;
    return { directory, context, saved };
  }
  it("installs only native launch keys and preserves later user customizations", async () => {
    const { context, saved } = await installation(); const bridge = await installLiveEffort(context);
    expect(stub.updates.map((entry) => entry.key)).toEqual(["claudeCode.claudeProcessWrapper", "chatgpt.cliExecutable"]);
    expect(await bridge!.summary()).toMatchObject({ reloadRequired: true, connected: 0 });
    expect(saved.get("live-effort-original:claudeCode.claudeProcessWrapper")).toEqual({ present: false, value: undefined });
    // The previous values and the launchers are mirrored to a file for the uninstall script and the wrapper, which have no editor API.
    const mirrored = await readEditorState(path.join(process.env.NEXUS_HUB_HOME!, "native-ui"), path.dirname(extension));
    expect(mirrored).toMatchObject({ extensionPath: extension, settings: { "claudeCode.claudeProcessWrapper": { present: false, launcher: stub.user["claudeCode.claudeProcessWrapper"] }, "chatgpt.cliExecutable": { present: false, launcher: stub.user["chatgpt.cliExecutable"] } } });
    const first = { ...stub.user }; await installLiveEffort(context); expect(stub.user).toEqual(first); expect(stub.updates).toHaveLength(2);
    stub.user["claudeCode.claudeProcessWrapper"] = "C:\\custom\\claude.exe"; stub.user["chatgpt.cliExecutable"] = "C:\\custom\\codex.exe";
    const customized = { ...stub.user }; const again = await installLiveEffort(context);
    expect(stub.user).toEqual(customized); expect((await again!.summary()).error).toContain("preserved");
  }, 45000);
  it("does not count other windows or hide a missing provider behind acknowledged Claude sessions", async () => {
    const { context, directory } = await installation(); const bridge = await installLiveEffort(context);
    await fs.writeFile(path.join(directory, "preferences.json"), '{"default_effort":"medium"}');
    const record = { pid: process.pid, childPid: process.pid, clientPid: process.pid, requested: "medium", applied: true, sessions: 2, relay: RELAY_GENERATION };
    await fs.writeFile(path.join(bridge!.directory, `${process.pid}-aaaa.json`), JSON.stringify({ ...record, provider: "claude", entries: { "sess-0123456789": { requested: "medium", acknowledged: true, effective: "high", manual: true, stale: false, at: 5 }, "bad key!": { requested: "low" } } }));
    await fs.writeFile(path.join(bridge!.directory, `${process.pid}-bbbb.json`), JSON.stringify({ ...record, provider: "codex", clientPid: process.pid + 1, sessions: 20 }));
    const executable = path.join(directory, "codex.exe"); await fs.copyFile(process.execPath, executable);
    const child = spawn(executable, ["-e", "console.log('ready');process.stdin.resume()"], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
    const finished = new Promise<void>((resolve, reject) => { child.once("error", reject); child.once("close", (code) => code === 0 ? resolve() : reject(new Error("Test native process failed"))); });
    try {
      await new Promise<void>((resolve, reject) => { child.stdout.once("data", () => resolve()); child.once("error", reject); });
      const summary = await bridge!.summary();
      expect(summary).toMatchObject({ connected: 2, applied: 2, missing: ["Codex"], reloadRequired: true, failed: [] });
      // Sessions are counted per provider, so one provider's sessions are never read as the other's.
      expect(Object.values(summary.byProvider ?? {}).reduce((sum, count) => sum + (count ?? 0), 0)).toBe(2);
      expect(summary.byProvider?.claude).toBe(2);
      expect(summary.byProvider?.codex).toBeUndefined();
      // Requested, acknowledged and effective stay separate; a record written by an older relay has no entries and prints nulls.
      expect(summary.sessions).toEqual([{ provider: "claude", session: "sess-012", requested: "medium", acknowledged: true, effective: "high", manual: true, stale: false }]);
    } finally { child.stdin.end(); await finished; }
    await fs.writeFile(path.join(bridge!.directory, `${process.pid}-cccc.json`), JSON.stringify({ ...record, provider: "codex", sessions: 0 }));
    const refreshed = await installLiveEffort(context);
    expect(await refreshed!.summary()).toMatchObject({ connected: 2, applied: 2, missing: [], reloadRequired: false });
  }, 45000);
  it("asks for a window reload while a relay of an earlier release is still running, and stops asking once it is current", async () => {
    const { context, directory } = await installation(); const bridge = await installLiveEffort(context);
    await fs.writeFile(path.join(directory, "preferences.json"), '{"default_effort":"medium"}');
    const base = { pid: process.pid, childPid: process.pid, clientPid: process.pid, requested: "medium", applied: true, sessions: 0 };
    const write = (name: string, record: Record<string, unknown>) => fs.writeFile(path.join(bridge!.directory, `${process.pid}-${name}.json`), JSON.stringify({ ...base, ...record }));
    // The v4.16.7 and v4.16.8 relays wrote no `relay` number. They keep their own code until their window reloads, so
    // their Codex app-server never applies Fast or approvals even though it is connected and acknowledges the effort.
    await write("aaaa", { provider: "codex" });
    await write("bbbb", { provider: "claude", relay: RELAY_GENERATION });
    expect(await bridge!.summary()).toMatchObject({ missing: ["Codex"], reloadRequired: true });
    // A lower number is the same case; a number from a newer build is not outdated.
    await write("aaaa", { provider: "codex", relay: RELAY_GENERATION - 1 });
    expect(await bridge!.summary()).toMatchObject({ missing: ["Codex"], reloadRequired: true });
    await write("aaaa", { provider: "codex", relay: RELAY_GENERATION + 1 });
    expect(await bridge!.summary()).toMatchObject({ missing: [], reloadRequired: false });
    // One old Claude Code chat among current ones is enough to name Claude Code.
    await write("cccc", { provider: "claude" });
    expect((await bridge!.summary()).missing).toEqual(["Claude Code"]);
  }, 45000);
  it("retries a failing connection check, rebuilds a launcher removed after startup, and never alerts on a recovered check", async () => {
    const { context, directory } = await installation(); const bridge = await installLiveEffort(context);
    const exe = (await fs.readdir(path.join(directory, "live-effort"))).filter((name) => name.startsWith("runtime-")).map((name) => path.join(directory, "live-effort", name, "launcher.exe"))[0]!;
    const now = vi.spyOn(Date, "now"); let clock = Date.now() + 10_000; now.mockImplementation(() => (clock += 2000));
    try {
      await fs.rm(exe);
      expect((await bridge!.summary()).error).toBeUndefined();
      expect((await bridge!.summary()).error).toBeUndefined();
      expect(await fs.stat(exe).then(() => true, () => false)).toBe(true);
      expect((await bridge!.summary()).error).toBeUndefined();
    } finally { now.mockRestore(); }
  }, 90000);
  it("reports a connection check that keeps failing with its reason, after the retries and one rebuild", async () => {
    const { context, directory } = await installation(); const bridge = await installLiveEffort(context);
    const exe = (await fs.readdir(path.join(directory, "live-effort"))).filter((name) => name.startsWith("runtime-")).map((name) => path.join(directory, "live-effort", name, "launcher.exe"))[0]!;
    const now = vi.spyOn(Date, "now"); let clock = Date.now() + 10_000; now.mockImplementation(() => (clock += 2000));
    vi.stubEnv("SystemRoot", path.join(directory, "no-windows"));
    try {
      await fs.rm(exe);
      expect((await bridge!.summary()).error).toBeUndefined();
      expect((await bridge!.summary()).error).toBeUndefined();
      expect((await bridge!.summary()).error).toBe(connectionCheckIssue("its launcher program is missing"));
    } finally { now.mockRestore(); }
  }, 90000);
  it("records the real editor client parent from the Windows launcher", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-client-")); directories.push(directory);
    const runtime = await prepareWindowsRuntime(extension, directory); const launcher = path.join(directory, "bridge.exe"); await fs.copyFile(runtime.launcher, launcher);
    await fs.writeFile(path.join(directory, "preferences.json"), '{"default_effort":"medium"}');
    const statusDirectory = path.join(directory, "status");
    await fs.writeFile(path.join(directory, "bridge.json"), JSON.stringify({ provider: "codex", target: process.execPath, runtime: process.execPath, script: runtime.script, preferences: path.join(directory, "preferences.json"), statusDirectory }));
    const child = spawn(launcher, ["-e", "console.log('{}');process.stdin.resume()", "app-server"], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
    const finished = new Promise<void>((resolve, reject) => { child.once("error", reject); child.once("close", (code) => code === 0 ? resolve() : reject(new Error("Launcher failed"))); });
    try {
      await new Promise<void>((resolve, reject) => { child.stdout.once("data", () => resolve()); child.once("error", reject); });
      const files = await fs.readdir(statusDirectory); const state = JSON.parse(await fs.readFile(path.join(statusDirectory, files.find((file) => file.endsWith(".json"))!), "utf8"));
      expect(state.clientPid).toBe(process.pid);
    } finally { child.stdin.end(); await finished; }
  }, 45000);
  it("preserves workspace overrides and custom Claude wrappers while connecting Codex", async () => {
    const { context } = await installation(); stub.user["claudeCode.claudeProcessWrapper"] = "C:\\my-wrapper.exe";
    await installLiveEffort(context); expect(stub.user["claudeCode.claudeProcessWrapper"]).toBe("C:\\my-wrapper.exe"); expect(stub.updates.map((entry) => entry.key)).toEqual(["chatgpt.cliExecutable"]);
    stub.reset(); const next = await installation(); stub.workspace["chatgpt.cliExecutable"] = "C:\\workspace.exe";
    await installLiveEffort(next.context); expect(stub.updates.map((entry) => entry.key)).toEqual(["claudeCode.claudeProcessWrapper"]);
  }, 45000);
  it("fails open for blocked status directories and skips installation in untrusted workspaces", async () => {
    const { context, directory } = await installation(); await fs.writeFile(path.join(directory, "live-effort"), "user file");
    const bridge = await installLiveEffort(context); expect((await bridge!.summary()).error).toBeTruthy(); expect(stub.updates).toEqual([]);
    stub.trusted = false; expect(await installLiveEffort(context)).toBeUndefined();
    expect(await fs.readFile(path.join(directory, "live-effort"), "utf8")).toBe("user file");
  }, 45000);
  it("flushes request traffic while the client keeps stdin open", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-flush-")); directories.push(directory);
    const runtime = await prepareWindowsRuntime(extension, directory); const launcher = path.join(directory, "bridge.exe"); await fs.copyFile(runtime.launcher, launcher);
    await fs.writeFile(path.join(directory, "bridge.json"), JSON.stringify({ provider: "codex", target: process.execPath, runtime: process.execPath, script: runtime.script, preferences: path.join(directory, "preferences.json"), statusDirectory: path.join(directory, "status") }));
    await new Promise<void>((resolve, reject) => {
      const child = spawn(launcher, ["-e", "process.stdin.on('data',x=>process.stdout.write(x))"], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
      const timer = setTimeout(() => { child.kill(); reject(new Error("No reply before stdin EOF")); }, 5000);
      let received = false;
      child.on("error", reject); child.stdout.once("data", (value: Buffer) => { expect(value.toString()).toBe("request\n"); received = true; child.stdin.end(); });
      child.once("close", (code) => { clearTimeout(timer); if (received && code === 0) { resolve(); } else { reject(new Error("Launcher exited without replying")); } });
      child.stdin.write("request\n");
    });
  }, 45000);
  it("compiles once, relays UTF-8 streams and preserves quoted arguments and native exit status", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-launcher-")); directories.push(directory);
    const runtime = await prepareWindowsRuntime(extension, directory);
    expect(await prepareWindowsRuntime(extension, directory)).toEqual(runtime);
    const profile = path.join(directory, "profile with spaces-ñ"); await fs.mkdir(profile);
    const launcher = path.join(profile, "bridge.exe"); await fs.copyFile(runtime.launcher, launcher);
    await fs.writeFile(path.join(profile, "bridge.json"), JSON.stringify({ provider: "codex", target: process.execPath, runtime: process.execPath, script: runtime.script, preferences: path.join(profile, "preferences.json"), statusDirectory: path.join(profile, "status") }));
    const argumentsToPreserve = ["two words", 'a "quoted" value', "C:\\ends with slash\\", "日本語"];
    const code = "process.stderr.write(JSON.stringify(process.argv.slice(1)));process.stdin.pipe(process.stdout);process.stdin.on('end',()=>{process.exitCode=7})";
    const result = await new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve, reject) => {
      const child = spawn(launcher, ["-e", code, ...argumentsToPreserve], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
      let stdout = "", stderr = "";
      child.stdout.setEncoding("utf8"); child.stderr.setEncoding("utf8");
      child.stdout.on("data", (chunk: string) => stdout += chunk); child.stderr.on("data", (chunk: string) => stderr += chunk);
      child.on("error", reject); child.on("close", (exit) => resolve({ code: exit, stdout, stderr }));
      child.stdin.end("Nexus 日本語\n");
    });
    expect(result.code).toBe(7); expect(result.stdout).toBe("Nexus 日本語\n"); expect(JSON.parse(result.stderr)).toEqual(argumentsToPreserve);
  }, 45000);

  it("copies every local module the proxy requires into the runtime folder", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-modules-")); directories.push(directory);
    const runtime = await prepareWindowsRuntime(extension, directory);
    const build = path.dirname(runtime.script);
    const files = (await fs.readdir(build)).filter((file) => file.endsWith(".js"));
    const missing: string[] = [];
    for (const file of files) {
      const source = await fs.readFile(path.join(build, file), "utf8");
      for (const [, name] of source.matchAll(/require\("\.\/([^"]+)"\)/g)) {
        if (!files.includes(name!.endsWith(".js") ? name! : name + ".js")) { missing.push(`${file} -> ${name}`); }
      }
    }
    expect(missing).toEqual([]);
    // The proxy must at least load: a missing module fails here before any argument handling.
    const loaded = await new Promise<string>((resolve) => {
      const child = spawn(process.execPath, ["-e", `try{require(${JSON.stringify(runtime.script)})}catch(e){if(e.code==="MODULE_NOT_FOUND"){process.stderr.write(e.message);process.exit(9)}}process.exit(0)`], { windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
      let stderr = ""; child.stderr.on("data", (chunk: Buffer) => stderr += chunk.toString()); child.on("close", (code) => resolve(code === 9 ? stderr : ""));
    });
    expect(loaded).toBe("");
  }, 45000);

  it("names a running provider that started from an incomplete runtime before its launcher was repaired", async () => {
    const { context, directory } = await installation();
    const hub = path.join(directory, "live-effort");
    async function previousLauncher(name: string, files: Record<string, string>): Promise<string> {
      const runtime = path.join(hub, `runtime-${name}`); await fs.mkdir(runtime, { recursive: true });
      for (const [file, content] of Object.entries(files)) { await fs.writeFile(path.join(runtime, file), content); }
      const launch = path.join(hub, `codex-${name}`); await fs.mkdir(launch, { recursive: true });
      await fs.writeFile(path.join(launch, "bridge.json"), JSON.stringify({ provider: "codex", script: path.join(runtime, "proxy.js") }));
      return path.join(launch, "bridge.exe");
    }
    // The v4.15.0 runtime shipped a proxy that requires safeRead without copying safeRead.js.
    stub.user["chatgpt.cliExecutable"] = await previousLauncher("incomplete", { "proxy.js": 'const a=require("./safeRead");const b=require("./nativeStreamProcess");', "nativeStreamProcess.js": "" });
    expect((await installLiveEffort(context))!.stalled).toEqual(["Codex"]);
    // An older build that never imported safeRead started normally.
    stub.user["chatgpt.cliExecutable"] = await previousLauncher("older", { "proxy.js": 'const b=require("./nativeStreamProcess");', "nativeStreamProcess.js": "" });
    expect((await installLiveEffort(context))!.stalled).toEqual([]);
    stub.user["chatgpt.cliExecutable"] = await previousLauncher("complete", { "proxy.js": 'require("./safeRead.js");', "safeRead.js": "" });
    expect((await installLiveEffort(context))!.stalled).toEqual([]);
    stub.user["chatgpt.cliExecutable"] = await previousLauncher("idle", { "proxy.js": 'require("./safeRead");' });
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: path.join(directory, "openai.chatgpt"), isActive: false });
    expect((await installLiveEffort(context))!.stalled).toEqual([]);
  }, 60000);

  it("refuses to overwrite a modified runtime file", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-preserve-")); directories.push(directory);
    const runtime = await prepareWindowsRuntime(extension, directory);
    await fs.writeFile(runtime.script, "user modification");
    await expect(prepareWindowsRuntime(extension, directory)).rejects.toThrow("preserved");
    expect(await fs.readFile(runtime.script, "utf8")).toBe("user modification");
  }, 45000);
});

describe("launch settings and Nexus-Hub: Undo vendor changes", () => {
  async function fixture() {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-wrapper-reset-")); directories.push(directory); vi.stubEnv("NEXUS_HUB_HOME", directory);
    stub.defaults["claudeCode.claudeProcessWrapper"] = ""; stub.defaults["chatgpt.cliExecutable"] = "";
    const saved = new Map<string, unknown>();
    const context = { extensionUri: Uri.file(path.join(directory, "extensions", "nexus-hub.nexus-hub-settings-0.0.0")), globalState: { get: (key: string) => saved.get(key), update: async (key: string, value: unknown) => { if (value === undefined) { saved.delete(key); } else { saved.set(key, value); } } } } as unknown as vscode.ExtensionContext;
    const wrapper = (name: string): string => path.join(directory, "live-effort", name, "bridge.exe");
    return { directory, context, saved, wrapper, storage: path.join(directory, "native-ui"), root: path.join(directory, "extensions") };
  }

  it("resets each wrapper setting to its recorded previous value, from the editor's own record or the mirrored file", async () => {
    const { context, saved, wrapper, storage, root } = await fixture();
    stub.user["chatgpt.cliExecutable"] = wrapper("codex-1"); stub.user["claudeCode.claudeProcessWrapper"] = wrapper("claude-1");
    saved.set("live-effort-original:chatgpt.cliExecutable", { present: true, value: "C:\\tools\\codex.exe" });
    await updateEditorState(storage, root, (state) => ({ ...state, settings: { "claudeCode.claudeProcessWrapper": { present: false, launcher: wrapper("claude-1") } } }));
    expect(await resetWrapperSettings(context)).toEqual(["Reset claudeCode.claudeProcessWrapper to its default (not set).", "Reset chatgpt.cliExecutable to its previous value."]);
    expect(stub.user["chatgpt.cliExecutable"]).toBe("C:\\tools\\codex.exe");
    expect("claudeCode.claudeProcessWrapper" in stub.user).toBe(false);
    expect(saved.size).toBe(0);
    expect((await readEditorState(storage, root)).settings).toBeUndefined();
    // Nothing points at a Nexus-Hub wrapper any more: a second run changes nothing.
    expect(await resetWrapperSettings(context)).toEqual([]);
  });

  it("leaves a value the user set, never restores a wrapper as the previous value, and reports a refused change", async () => {
    const { context, saved, wrapper } = await fixture();
    stub.user["chatgpt.cliExecutable"] = "C:\\mine\\codex.exe"; stub.user["claudeCode.claudeProcessWrapper"] = wrapper("claude-2");
    saved.set("live-effort-original:claudeCode.claudeProcessWrapper", { present: true, value: wrapper("claude-1") });
    expect(await resetWrapperSettings(context)).toEqual(["Reset claudeCode.claudeProcessWrapper to its default (not set)."]);
    expect(stub.user["chatgpt.cliExecutable"]).toBe("C:\\mine\\codex.exe");
    stub.user["claudeCode.claudeProcessWrapper"] = wrapper("claude-2"); stub.failUpdate.add("claudeCode.claudeProcessWrapper");
    const [line] = await resetWrapperSettings(context);
    expect(line).toContain("Not reset claudeCode.claudeProcessWrapper:"); expect(line).toContain("Remove it in the editor's settings.");
    expect(stub.user["claudeCode.claudeProcessWrapper"]).toBe(wrapper("claude-2"));
  });

  it("writes no launch setting while vendor changes are off", async () => {
    const { context, directory, storage, root } = await fixture();
    for (const [id, binary] of [["anthropic.claude-code", "resources/native-binary/claude.exe"], ["openai.chatgpt", "bin/windows-x86_64/codex.exe"]]) {
      const location = path.join(directory, id! + "-1.0.0", binary!); await fs.mkdir(path.dirname(location), { recursive: true }); await fs.writeFile(location, "native-test-placeholder");
      stub.vendorExtensions.set(id!, { extensionPath: path.join(directory, id! + "-1.0.0"), isActive: true });
    }
    await updateEditorState(storage, root, (state) => ({ ...state, vendorChangesOff: "2026-12-03T00:00:00.000Z" }));
    const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
    Object.defineProperty(process, "platform", { ...platform, value: "win32" });
    try { expect(await installLiveEffort(context)).toBeUndefined(); } finally { Object.defineProperty(process, "platform", platform); }
    expect(stub.updates).toEqual([]);
    expect(await fs.readdir(directory)).not.toContain("live-effort");
  });
});

describe("the wrapper on macOS and Linux", () => {
  const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
  afterEach(() => Object.defineProperty(process, "platform", platform));

  it("writes a shell launcher that quotes every path and passes arguments through untouched", () => {
    const script = shellLauncher("/Applications/It's Code.app/Code Helper (Plugin)", "/home/u/.nexus-hub/live-effort/runtime-1/proxy.js", "/home/u/.nexus-hub/live-effort/codex-1/bridge.json");
    expect(script.split("\n")).toEqual([
      "#!/bin/sh",
      "# Nexus-Hub live-effort launcher. No shell expansion of arguments, no terminal, no credentials.",
      `NEXUS_EFFORT_CLIENT_PID="$PPID" ELECTRON_RUN_AS_NODE=1 exec '/Applications/It'\\''s Code.app/Code Helper (Plugin)' '/home/u/.nexus-hub/live-effort/runtime-1/proxy.js' '/home/u/.nexus-hub/live-effort/codex-1/bridge.json' "$@"`,
      "",
    ]);
  });

  it.each(["linux", "darwin"] as const)("connects both vendors on %s through a launcher script, storing no vendor binary path", async (name) => {
    Object.defineProperty(process, "platform", { ...platform, value: name });
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-posix-")); directories.push(directory); vi.stubEnv("NEXUS_HUB_HOME", path.join(directory, "hub"));
    const extensions = path.join(directory, "extensions");
    for (const [id, provider] of [["anthropic.claude-code", "claude"], ["openai.chatgpt", "codex"]] as const) {
      const root = path.join(extensions, `${id}-1.0.0-${name}-${process.arch}`), binary = path.join(root, vendorBinaryPath(provider, name));
      await fs.mkdir(path.dirname(binary), { recursive: true }); await fs.writeFile(binary, "native-test-placeholder");
      stub.vendorExtensions.set(id, { extensionPath: root, isActive: false });
    }
    stub.defaults["claudeCode.claudeProcessWrapper"] = ""; stub.defaults["chatgpt.cliExecutable"] = "";
    const saved = new Map<string, unknown>();
    const context = { extensionUri: Uri.file(extension), globalStorageUri: Uri.file(path.join(directory, "profile")), globalState: { get: (key: string) => saved.get(key), update: async (key: string, value: unknown) => { saved.set(key, value); } } } as unknown as vscode.ExtensionContext;
    const bridge = await installLiveEffort(context);
    expect((await bridge!.summary()).error).toBeUndefined();
    expect(stub.updates.map((entry) => entry.key)).toEqual(["claudeCode.claudeProcessWrapper", "chatgpt.cliExecutable"]);
    for (const [setting, provider, id] of [["claudeCode.claudeProcessWrapper", "claude", "anthropic.claude-code"], ["chatgpt.cliExecutable", "codex", "openai.chatgpt"]] as const) {
      const launcher = String(stub.user[setting]);
      expect(path.basename(launcher)).toBe("bridge");
      const configuration = JSON.parse(await fs.readFile(path.join(path.dirname(launcher), "bridge.json"), "utf8"));
      expect(configuration).toMatchObject({ provider, vendor: { extensionsRoot: extensions, id } });
      expect(configuration.target).toBeUndefined();
      expect(JSON.stringify(configuration)).not.toContain("1.0.0");
      const text = await fs.readFile(launcher, "utf8");
      expect(text.startsWith("#!/bin/sh\n")).toBe(true);
      expect(text).toContain(`'${configuration.script}' '${path.join(path.dirname(launcher), "bridge.json")}' "$@"`);
      // The wrapper files are complete next to the script, so a later extension update cannot break a running session.
      expect((await fs.readdir(path.dirname(configuration.script))).sort()).toEqual(expect.arrayContaining(["proxy.js", "safeRead.js", "nativeStreamProcess.js"]));
    }
    // A second start changes nothing: the launch setting does not move when the vendor updates.
    const again = { ...stub.user }; await installLiveEffort(context);
    expect(stub.user).toEqual(again); expect(stub.updates).toHaveLength(2);
  }, 45000);

  it("reports the expected path when a vendor has no binary for this platform", async () => {
    Object.defineProperty(process, "platform", { ...platform, value: "linux" });
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-posix-")); directories.push(directory); vi.stubEnv("NEXUS_HUB_HOME", path.join(directory, "hub"));
    const root = path.join(directory, "extensions", `openai.chatgpt-1.0.0-linux-${process.arch}`); await fs.mkdir(root, { recursive: true });
    stub.vendorExtensions.set("openai.chatgpt", { extensionPath: root, isActive: false }); stub.defaults["chatgpt.cliExecutable"] = "";
    const context = { extensionUri: Uri.file(extension), globalStorageUri: Uri.file(path.join(directory, "profile")), globalState: { get: () => undefined, update: async () => undefined } } as unknown as vscode.ExtensionContext;
    const bridge = await installLiveEffort(context);
    expect((await bridge!.summary()).failed).toEqual(["codex"]);
    expect((await bridge!.summary()).error).toBe(`The codex native executable is unavailable: the Codex native binary was not found at ${path.join(root, vendorBinaryPath("codex", "linux"))}.`);
    expect(stub.updates).toEqual([]);
  });

  it.skipIf(process.platform === "win32")("runs: the launcher starts the wrapper, which starts the newest vendor binary and relays its streams", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-live-run-")); directories.push(directory);
    const runtime = await preparePortableRuntime(extension, directory);
    const vendor = path.join(directory, "extensions", `openai.chatgpt-1.0.0-${process.platform}-${process.arch}`), binary = path.join(vendor, vendorBinaryPath("codex"));
    await fs.mkdir(path.dirname(binary), { recursive: true });
    await fs.writeFile(binary, "#!/bin/sh\necho \"args:$*\"\ncat\n"); await fs.chmod(binary, 0o755);
    const configuration = path.join(directory, "bridge.json"), launcher = path.join(directory, "bridge");
    await fs.writeFile(configuration, JSON.stringify({ provider: "codex", vendor: { extensionsRoot: path.join(directory, "extensions"), id: "openai.chatgpt" }, preferences: path.join(directory, "preferences.json"), statusDirectory: path.join(directory, "status") }));
    await fs.writeFile(launcher, shellLauncher(process.execPath, runtime.script, configuration)); await fs.chmod(launcher, 0o755);
    const child = promisify(execFile)(launcher, ["two words", "it's"], { timeout: 20000 });
    child.child.stdin!.end("line one\nline two");
    expect((await child).stdout).toBe("args:two words it's\nline one\nline two");
  }, 45000);
});

describe("when a saved effort takes effect", () => {
  it("claims a live change only for sessions that read it back", () => {
    expect(effortTiming(0, 0)).toBe("Applies at the next session.");
    expect(NEXT_SESSION).toBe("Applies at the next session.");
    expect(effortTiming(2, 2)).toBe("Acknowledged by read-back in 2 connected sessions. That is an acknowledgment, not the value in effect; each session's own value is listed beside it. New sessions start with the saved effort.");
    expect(effortTiming(1, 1)).toBe("Acknowledged by read-back in 1 connected session. That is an acknowledgment, not the value in effect; each session's own value is listed beside it. New sessions start with the saved effort.");
    expect(effortTiming(3, 1)).toBe("Applies at the next session. 1 of 3 connected sessions acknowledged it by read-back; an acknowledgment is not the value in effect.");
    expect(effortTiming(1, 0)).toBe("Applies at the next session. 0 of 1 connected session acknowledged it by read-back; an acknowledgment is not the value in effect.");
  });

  it("states no label note for a connected Claude Code chat: its label now redraws after an effort change", () => {
    expect(effortTiming(2, 2, 1)).toBe(effortTiming(2, 2));
    expect(effortTiming(3, 1, 2)).toBe(effortTiming(3, 1));
    expect(effortTiming(2, 2, 1)).not.toContain("label");
  });
  it("returns one null-filled row for a record from an older relay and drops invalid keys", () => {
    expect(sessionRows({ provider: "codex", requested: "high", applied: true })).toEqual([{ provider: "codex", session: null, requested: "high", acknowledged: true, effective: null, manual: null, stale: null }]);
    expect(sessionRows({ provider: "codex", entries: { "bad key": { requested: "low" } } })).toHaveLength(1);
  });
  it("keeps requested, acknowledged and effective as separate fields and ignores values of the wrong type", () => {
    const rows = sessionRows({ provider: "claude", entries: { "abc-1": { requested: "high", acknowledged: "yes", effective: 3, manual: false, stale: true } } });
    expect(rows).toEqual([{ provider: "claude", session: "abc-1", requested: "high", acknowledged: null, effective: null, manual: false, stale: true }]);
  });
  it("reads at most 64 entries", () => {
    const entries = Object.fromEntries(Array.from({ length: 80 }, (_, n) => [`s${n}`, { requested: "high" }]));
    expect(sessionRows({ provider: "codex", entries })).toHaveLength(64);
  });
});

describe("an earlier release's launch folder runs this build's relay", () => {
  const setup = async (): Promise<{ directory: string; launcher: string; configuration: string; oldScript: string }> => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-repoint-"));
    directories.push(root);
    const directory = path.join(root, "live-effort");
    const folder = path.join(directory, "codex-0123456789abcdef0123");
    const oldScript = path.join(directory, "runtime-aaaaaaaaaaaaaaaaaaaa", "proxy.js");
    await fs.mkdir(path.dirname(oldScript), { recursive: true }); await fs.mkdir(folder, { recursive: true });
    await fs.writeFile(oldScript, "// the previous relay");
    const configuration = path.join(folder, "bridge.json");
    await fs.writeFile(configuration, JSON.stringify({ provider: "codex", preferences: "p", statusDirectory: "s", runtime: "C:\\old\\electron.exe", script: oldScript }));
    return { directory, launcher: path.join(folder, "bridge.exe"), configuration, oldScript };
  };
  it("points the launch folder the setting names at this build's relay, and leaves the launcher program alone", async () => {
    const { directory, launcher, configuration, oldScript } = await setup();
    await fs.writeFile(launcher, "launcher program");
    expect(repointLaunchers(extension, directory, { codex: launcher }, true)).toEqual(["codex"]);
    const after = JSON.parse(await fs.readFile(configuration, "utf8")) as { script: string; runtime: string; provider: string };
    expect(after.script).not.toBe(oldScript);
    expect(path.dirname(path.dirname(after.script))).toBe(directory);
    expect(path.basename(after.script)).toBe("proxy.js");
    expect(await fs.readFile(after.script, "utf8")).toContain("RELAY_GENERATION");
    expect(after.runtime).toBe(process.execPath);
    expect(after.provider).toBe("codex");
    expect(await fs.readFile(launcher, "utf8")).toBe("launcher program");
    expect(await fs.readFile(oldScript, "utf8")).toBe("// the previous relay");
    // Idempotent: the second activation changes nothing.
    expect(repointLaunchers(extension, directory, { codex: launcher }, true)).toEqual([]);
  });
  it("leaves a setting that is not Nexus-Hub's, a folder of another provider and an unreadable one untouched", async () => {
    const { directory, launcher, configuration } = await setup();
    const before = await fs.readFile(configuration, "utf8");
    expect(repointLaunchers(extension, directory, { codex: "C:\\Users\\me\\codex.exe", claude: launcher }, true)).toEqual([]);
    expect(await fs.readFile(configuration, "utf8")).toBe(before);
    await fs.writeFile(configuration, "{ not json");
    expect(repointLaunchers(extension, directory, { codex: launcher }, true)).toEqual([]);
    expect(await fs.readFile(configuration, "utf8")).toBe("{ not json");
  });
  it("rewrites the shell launcher on macOS and Linux too", async () => {
    const { directory, launcher } = await setup();
    const shell = path.join(path.dirname(launcher), "bridge");
    await fs.writeFile(shell, "#!/bin/sh\n# old\n");
    expect(repointLaunchers(extension, directory, { codex: shell }, false)).toEqual(["codex"]);
    const text = await fs.readFile(shell, "utf8");
    expect(text).toContain("exec ");
    expect(text).toContain("proxy.js");
    expect(text).not.toContain("# old");
  });
});

describe("one reload is enough after an upgrade", () => {
  const deps = (over: Partial<ReconnectDeps> = {}): ReconnectDeps & { logs: string[] } => {
    const logs: string[] = [];
    return { restart: vi.fn(async () => undefined), ready: () => true, windowAge: () => 5, log: (line) => { logs.push(line); }, wait: async () => undefined, logs, ...over };
  };
  it("restarts Codex once at window start so it reads the new launcher, and never Claude Code", async () => {
    const bridge = { restartable: ["claude", "codex"] as ("claude" | "codex")[], reconnecting: new Set<"claude" | "codex">() };
    const d = deps();
    expect(await reconnectProviders(bridge, d)).toEqual(["codex"]);
    expect(d.restart).toHaveBeenCalledTimes(1);
    expect(d.restart).toHaveBeenCalledWith("codex");
    expect(bridge.reconnecting.size).toBe(0);
  });
  it("marks the provider as reconnecting while it restarts, so the panel says nothing meanwhile", async () => {
    const bridge = { restartable: ["codex"] as ("claude" | "codex")[], reconnecting: new Set<"claude" | "codex">() };
    let during = -1;
    await reconnectProviders(bridge, deps({ restart: async () => { during = bridge.reconnecting.size; } }));
    expect(during).toBe(1);
  });
  it("does nothing later in a session, when a turn could be running", async () => {
    const bridge = { restartable: ["codex"] as ("claude" | "codex")[], reconnecting: new Set<"claude" | "codex">() };
    const d = deps({ windowAge: () => 600 });
    expect(await reconnectProviders(bridge, d)).toEqual([]);
    expect(d.restart).not.toHaveBeenCalled();
  });
  it("leaves the reload instruction in place when the restart hook never loads or the restart fails", async () => {
    const bridge = { restartable: ["codex"] as ("claude" | "codex")[], reconnecting: new Set<"claude" | "codex">() };
    vi.useFakeTimers();
    try {
      const never = deps({ ready: () => false, wait: async () => { vi.advanceTimersByTime(30_000); } });
      expect(await reconnectProviders(bridge, never)).toEqual([]);
      expect(never.logs.join(" ")).toContain("window reload");
    } finally { vi.useRealTimers(); }
    const failing = deps({ restart: async () => { throw new Error("boom"); } });
    expect(await reconnectProviders(bridge, failing)).toEqual([]);
    expect(failing.logs.join(" ")).toContain("boom");
    expect(bridge.reconnecting.size).toBe(0);
  });
});
