import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { extensionGone } from "../src/liveEffortProxy";

// Once the Nexus-Hub extension is uninstalled, nothing can reset the launch settings that start the wrapper (only
// the editor API writes them). The wrapper must then be invisible: same arguments, same bytes in both directions.
const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const proxy = path.join(extension, "out", "liveEffortProxy.js");

let scratch: string, hub: string, extensions: string, launchDirectory: string, config: string;
const stateFile = () => path.join(hub, "native-ui", "wrapper-settings.json");
function writeState(editor: Record<string, unknown>, root = extensions): void {
  fs.mkdirSync(path.dirname(stateFile()), { recursive: true });
  fs.writeFileSync(stateFile(), JSON.stringify({ schema: 1, editors: { [root]: editor } }));
}
const settings = () => ({ "chatgpt.cliExecutable": { present: false, launcher: path.join(launchDirectory, "bridge.exe") } });
const installed = (name = "nexus-hub.nexus-hub-settings-0.9.0") => { const folder = path.join(extensions, name); fs.mkdirSync(folder, { recursive: true }); return folder; };

beforeEach(() => {
  scratch = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "nexus-passthrough-")));
  hub = path.join(scratch, "hub"); extensions = path.join(scratch, "extensions"); launchDirectory = path.join(hub, "live-effort", "codex-abc");
  fs.mkdirSync(launchDirectory, { recursive: true }); fs.mkdirSync(extensions);
  fs.writeFileSync(path.join(hub, "preferences.json"), JSON.stringify({ default_effort: "high" }));
  config = path.join(launchDirectory, "bridge.json");
});
afterEach(() => fs.rmSync(scratch, { recursive: true, force: true }));

describe("whether the extension that configured the wrapper is still installed", () => {
  it("keeps working when there is no record, an unreadable record, or a record of another wrapper", () => {
    expect(extensionGone(config, hub)).toBe(false);
    fs.mkdirSync(path.dirname(stateFile()), { recursive: true }); fs.writeFileSync(stateFile(), "not json");
    expect(extensionGone(config, hub)).toBe(false);
    fs.writeFileSync(stateFile(), JSON.stringify({ schema: 1 }));
    expect(extensionGone(config, hub)).toBe(false);
    writeState({ settings: { "chatgpt.cliExecutable": { present: false, launcher: path.join(hub, "live-effort", "codex-other", "bridge.exe") } } });
    expect(extensionGone(config, hub)).toBe(false);
    writeState({ extensionPath: path.join(extensions, "missing") });
    expect(extensionGone(config, hub)).toBe(false);
  });

  it("is present while its folder exists, and after an update leaves a newer folder in place", () => {
    const folder = installed();
    writeState({ extensionPath: folder, settings: settings() });
    expect(extensionGone(config, hub)).toBe(false);
    fs.rmSync(folder, { recursive: true }); installed("Nexus-Hub.nexus-hub-settings-0.9.1");
    expect(extensionGone(config, hub)).toBe(false);
  });

  it("is gone once the uninstall script marked it, its folder is marked obsolete, or no folder is left", () => {
    const folder = installed();
    writeState({ extensionPath: folder, removed: true, settings: settings() });
    expect(extensionGone(config, hub)).toBe(true);
    // Uninstalled but the editor has not restarted yet: the folder still exists and is listed as obsolete.
    writeState({ extensionPath: folder, settings: settings() });
    fs.writeFileSync(path.join(extensions, ".obsolete"), JSON.stringify({ [path.basename(folder)]: true }));
    expect(extensionGone(config, hub)).toBe(true);
    fs.rmSync(folder, { recursive: true }); fs.rmSync(path.join(extensions, ".obsolete"));
    expect(extensionGone(config, hub)).toBe(true);
    // Deep-pass fix: after "Undo vendor changes" the wrapper changes nothing, even where the launch setting could not be reset.
    const kept = installed("nexus-hub.nexus-hub-settings-0.9.2");
    writeState({ extensionPath: kept, vendorChangesOff: "2026-12-03T10:00:00.000Z", settings: settings() });
    expect(extensionGone(config, hub)).toBe(true);
    writeState({ extensionPath: kept, vendorChangesOff: "", settings: settings() });
    expect(extensionGone(config, hub)).toBe(false);
    fs.rmSync(kept, { recursive: true });
    // A development copy outside the extensions folder is present for as long as it exists.
    const development = path.join(scratch, "checkout"); fs.mkdirSync(development);
    writeState({ extensionPath: development, settings: settings() });
    expect(extensionGone(config, hub)).toBe(false);
    fs.rmSync(extensions, { recursive: true }); fs.rmSync(development, { recursive: true });
    expect(extensionGone(config, hub)).toBe(true);
  });
});

describe("the wrapper process with no extension installed", () => {
  const ECHO = "process.stderr.write(JSON.stringify(process.argv.slice(1)));process.stdin.pipe(process.stdout)";
  /** Runs the compiled proxy the way the launcher does, with Node standing in for the vendor's native client. */
  function run(provider: "codex" | "claude", args: string[], input: Buffer): Promise<{ code: number | null; stdout: Buffer; argv: string[] }> {
    fs.writeFileSync(config, JSON.stringify({ provider, target: process.execPath, preferences: path.join(hub, "preferences.json"), statusDirectory: path.join(hub, "live-effort", "sessions") }));
    return new Promise((resolve, reject) => {
      const child = spawn(process.execPath, [proxy, config, "-e", ECHO, "--", ...args], { windowsHide: true, stdio: ["pipe", "pipe", "pipe"] });
      const out: Buffer[] = []; let err = "";
      child.stdout.on("data", (chunk: Buffer) => out.push(chunk)); child.stderr.setEncoding("utf8").on("data", (chunk: string) => { err += chunk; });
      child.once("error", reject);
      child.once("close", (code) => { try { resolve({ code, stdout: Buffer.concat(out), argv: JSON.parse(err) as string[] }); } catch { reject(new Error("The wrapper printed: " + err)); } });
      child.stdin.end(input);
    });
  }
  // Mixed line endings, a line with no JSON, and no final newline: a line-based relay would not return these bytes.
  const TRAFFIC = Buffer.from('{"id":1,"method":"initialize"}\r\n{"id":2,"method":"thread/start","params":{}}\nnot json\n{"last":true}', "utf8");

  it("passes Codex app-server traffic through byte-identical and writes no session status", async () => {
    writeState({ extensionPath: path.join(extensions, "nexus-hub.nexus-hub-settings-0.9.0"), settings: settings() });
    const result = await run("codex", ["app-server"], TRAFFIC);
    expect(result.code).toBe(0);
    expect(result.stdout.equals(TRAFFIC)).toBe(true);
    expect(result.argv).toEqual(["app-server"]);
    expect(fs.existsSync(path.join(hub, "live-effort", "sessions"))).toBe(false);
  }, 30000);

  it("starts Claude Code with its original arguments, adding no settings", async () => {
    writeState({ removed: true, settings: settings() });
    const args = ["--output-format", "stream-json", "--settings", '{"env":{"KEEP":"1"}}'];
    const result = await run("claude", args, TRAFFIC);
    expect(result.argv).toEqual(args);
    expect(result.stdout.equals(TRAFFIC)).toBe(true);
    expect(fs.readdirSync(hub).filter((name) => name.startsWith("live-effort-settings-"))).toEqual([]);
  }, 30000);

  it("passes traffic through unchanged while vendor changes are turned off", async () => {
    writeState({ extensionPath: installed(), vendorChangesOff: "2026-12-03T10:00:00.000Z", settings: settings() });
    const args = ["--output-format", "stream-json"];
    const result = await run("claude", args, TRAFFIC);
    expect(result.argv).toEqual(args);
    expect(result.stdout.equals(TRAFFIC)).toBe(true);
    expect(fs.existsSync(path.join(hub, "live-effort", "sessions"))).toBe(false);
  }, 30000);

  it("still applies the shared preference while the extension is installed", async () => {
    writeState({ extensionPath: installed(), settings: settings() });
    const result = await run("claude", ["--output-format", "stream-json"], Buffer.from(""));
    expect(result.argv.slice(0, 3)).toEqual(["--output-format", "stream-json", "--settings"]);
    expect(JSON.parse(result.argv[3]!)).toEqual({ env: { CLAUDE_CODE_EFFORT_LEVEL: "" } });
    expect(fs.existsSync(path.join(hub, "live-effort", "sessions"))).toBe(true);
  }, 30000);
});
