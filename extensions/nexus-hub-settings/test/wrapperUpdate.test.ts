import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { vendorBinaryPath } from "../src/liveEffortProxy";

// The Phase 2 verification expectation, run against the compiled wrapper: an unpatched vendor folder is replaced by a
// newer one while the wrapper stays configured; a session starts on the new binary, the effort is sent through the
// protocol, and the value shown is the one the vendor read back. A copy of the Node binary stands in for `codex`:
// it runs the file named `app-server` in its working directory, which answers like the documented app-server.
const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const proxy = path.join(extension, "out", "liveEffortProxy.js");
const suffix = `-${process.platform}-${process.arch}`;
const STAND_IN = `
const fs = require("fs");
process.stderr.write("launched " + process.execPath + "\\n");
const out = (packet) => process.stdout.write(JSON.stringify(packet) + "\\n");
let rest = "";
process.stdin.on("data", (chunk) => {
  rest += chunk;
  for (let end = rest.indexOf("\\n"); end >= 0; end = rest.indexOf("\\n")) {
    const line = rest.slice(0, end); rest = rest.slice(end + 1);
    let message; try { message = JSON.parse(line); } catch { continue; }
    fs.appendFileSync(process.env.STAND_IN_LOG, line + "\\n");
    if (message.method === "initialize") { out({ id: message.id, result: process.env.STAND_IN_VERSION === "unknown-shape" ? { serverInfo: {} } : { userAgent: "codex_vscode/" + process.env.STAND_IN_VERSION, platformFamily: "test", platformOs: "test" } }); }
    else if (message.method === "thread/start") { out({ id: message.id, result: { thread: { id: "thread-1" }, model: "gpt-test", reasoningEffort: "medium" } }); }
    else if (message.method === "thread/settings/update") {
      // A vendor that refuses the change keeps its own value and reports that one.
      const effort = process.env.STAND_IN_REFUSE === "1" ? "medium" : message.params.effort;
      out({ id: message.id, result: {} });
      out({ method: "thread/settings/updated", params: { threadId: message.params.threadId, threadSettings: { model: "gpt-test", effort } } });
    }
  }
});
process.stdin.on("end", () => process.exit(0));
`;

let scratch: string, hub: string, extensions: string, work: string, config: string, log: string;
const children: ChildProcessWithoutNullStreams[] = [];
function vendorFolder(version: string, withBinary = true): string {
  const root = path.join(extensions, `openai.chatgpt-${version}${suffix}`);
  fs.mkdirSync(root, { recursive: true });
  if (withBinary) {
    const binary = path.join(root, vendorBinaryPath("codex"));
    fs.mkdirSync(path.dirname(binary), { recursive: true });
    try { fs.linkSync(process.execPath, binary); } catch { fs.copyFileSync(process.execPath, binary); }
  }
  return root;
}
const setEffort = (value: string): void => { const file = path.join(hub, "preferences.json"); fs.writeFileSync(file + ".tmp", JSON.stringify({ default_effort: value })); fs.renameSync(file + ".tmp", file); };
function start(env: Record<string, string> = {}) {
  const child = spawn(process.execPath, [proxy, config, "app-server"], { cwd: work, windowsHide: true, stdio: ["pipe", "pipe", "pipe"], env: { ...process.env, STAND_IN_LOG: log, STAND_IN_VERSION: "0.173.0", ...env } });
  children.push(child);
  let stdout = "", stderr = "";
  child.stdout.setEncoding("utf8").on("data", (chunk: string) => { stdout += chunk; });
  child.stderr.setEncoding("utf8").on("data", (chunk: string) => { stderr += chunk; });
  const exited = new Promise<number | null>((resolve) => child.once("close", resolve));
  return { child, exited, stdout: () => stdout, stderr: () => stderr, send: (packet: unknown) => child.stdin.write(JSON.stringify(packet) + "\n") };
}
async function until<T>(read: () => T | undefined, what: string, ms = 15000): Promise<T> {
  const end = Date.now() + ms;
  for (;;) { const value = read(); if (value !== undefined) { return value; } if (Date.now() > end) { throw new Error("Timed out waiting for " + what); } await new Promise((resolve) => setTimeout(resolve, 25)); }
}
const sent = (): Record<string, any>[] => fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean).map((line) => JSON.parse(line) as Record<string, any>) : [];
function status(): Record<string, any> | undefined {
  const directory = path.join(hub, "live-effort", "sessions");
  for (const name of fs.existsSync(directory) ? fs.readdirSync(directory) : []) { if (name.endsWith(".json")) { try { return JSON.parse(fs.readFileSync(path.join(directory, name), "utf8")) as Record<string, any>; } catch { /* Being replaced. */ } } }
  return undefined;
}

beforeEach(() => {
  scratch = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "nexus-wrapper-update-")));
  hub = path.join(scratch, "hub"); extensions = path.join(scratch, "extensions"); work = path.join(scratch, "work"); log = path.join(scratch, "vendor-received.jsonl");
  for (const directory of [hub, extensions, work]) { fs.mkdirSync(directory); }
  fs.writeFileSync(path.join(work, "app-server"), STAND_IN);
  fs.writeFileSync(path.join(hub, "models.json"), JSON.stringify({ models: [{ slug: "gpt-test", supported_reasoning_levels: [{ effort: "low" }, { effort: "medium" }, { effort: "high" }] }] }));
  setEffort("high");
  config = path.join(hub, "bridge.json");
  // No vendor path is stored: only where the vendor extension is installed.
  fs.writeFileSync(config, JSON.stringify({ provider: "codex", vendor: { extensionsRoot: extensions, id: "openai.chatgpt" }, preferences: path.join(hub, "preferences.json"), statusDirectory: path.join(hub, "live-effort", "sessions"), modelsCache: path.join(hub, "models.json") }));
});
afterEach(async () => {
  for (const child of children.splice(0)) { child.stdin.end(); if (child.exitCode === null) { await new Promise((resolve) => { child.once("close", resolve); setTimeout(() => { child.kill(); resolve(undefined); }, 3000); }); } }
  fs.rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
});

describe("the wrapper across a vendor update", () => {
  it("launches the new binary, sends the effort through the protocol, and shows the value the vendor read back", async () => {
    const previous = vendorFolder("26.1120.50957");
    const current = vendorFolder("26.1123.101703");
    // The update removes the folder the launch setting was configured with.
    fs.rmSync(previous, { recursive: true, force: true });
    const session = start();
    await until(() => session.stderr().includes("launched ") ? true : undefined, "the vendor binary to start");
    expect(session.stderr()).toContain("launched " + path.join(current, vendorBinaryPath("codex")));
    session.send({ id: 1, method: "initialize", params: { clientInfo: { name: "test", title: "Test", version: "1" } } });
    await until(() => session.stdout().includes('"userAgent"') ? true : undefined, "the initialize response");
    session.send({ id: 2, method: "thread/start", params: { model: "gpt-test" } });
    // The conversation starts from the shared effort, and the wrapper asks the vendor to set it on the open thread.
    const update = await until(() => sent().find((message) => message.method === "thread/settings/update"), "the effort request");
    expect(update).toMatchObject({ params: { threadId: "thread-1", effort: "high" } });
    expect(sent().find((message) => message.method === "thread/start")).toMatchObject({ params: { model: "gpt-test", config: { model_reasoning_effort: "high" } } });
    expect(await until(() => status()?.applied ? status() : undefined, "the read-back")).toMatchObject({ provider: "codex", requested: "high", mapped: "high", applied: true, sessions: 1 });
    // The vendor's own lines reach the client unchanged; the wrapper's own request is answered to the wrapper only.
    // The status file can be published before the last relayed line reaches this process, so wait for the output.
    await until(() => session.stdout().includes('"thread/settings/updated"') ? true : undefined, "the vendor's notification to reach the client");
    expect(session.stdout()).toContain('{"id":2,"result":{"thread":{"id":"thread-1"},"model":"gpt-test","reasoningEffort":"medium"}}\n');
    expect(session.stdout()).not.toContain("nexus-effort-");

    // The effort is switched in the panel while the session runs.
    setEffort("low");
    expect(await until(() => status()?.requested === "low" && status()?.applied ? status() : undefined, "the switched effort")).toMatchObject({ requested: "low", mapped: "low", applied: true });
    expect(sent().filter((message) => message.method === "thread/settings/update").at(-1)).toMatchObject({ params: { effort: "low" } });
    session.child.stdin.end();
    expect(await session.exited).toBe(0);
    expect(fs.readdirSync(path.join(hub, "live-effort", "sessions"))).toEqual([]);
  }, 60000);

  it("never claims an effort the vendor refused", async () => {
    vendorFolder("26.1123.101703");
    const session = start({ STAND_IN_REFUSE: "1" });
    session.send({ id: 1, method: "initialize", params: {} });
    await until(() => session.stdout().includes('"userAgent"') ? true : undefined, "the initialize response");
    session.send({ id: 2, method: "thread/start", params: { model: "gpt-test" } });
    await until(() => session.stdout().includes('"thread/settings/updated"') ? true : undefined, "the vendor's own value");
    const shown = await until(() => status()?.error ? status() : undefined, "the refusal to be shown");
    expect(shown).toMatchObject({ requested: "high", applied: false, error: "A native session has not acknowledged the selected effort." });
  }, 60000);

  it("passes everything through and says so when the vendor runs a protocol shape it does not know", async () => {
    vendorFolder("27.0.0");
    const session = start({ STAND_IN_VERSION: "unknown-shape" });
    session.send({ id: 1, method: "initialize", params: {} });
    await until(() => session.stdout().includes('"serverInfo"') ? true : undefined, "the initialize response");
    session.send({ id: 2, method: "thread/start", params: { model: "gpt-test" } });
    await until(() => session.stdout().includes('"thread-1"') ? true : undefined, "the thread to start");
    expect(sent().find((message) => message.method === "thread/start")).toEqual({ id: 2, method: "thread/start", params: { model: "gpt-test" } });
    expect(sent().some((message) => message.method === "thread/settings/update")).toBe(false);
    expect((await until(() => status()?.error ? status() : undefined, "the unavailable state")).error).toBe("Live switching is unavailable: Codex uses a protocol Nexus-Hub does not know (its initialize response has no userAgent). All traffic passes through unchanged.");
  }, 60000);

  it("fails with the expected path when the newest folder has no binary, and never launches the older one", async () => {
    vendorFolder("26.1120.50957");
    const broken = vendorFolder("26.1123.101703", false);
    const session = start();
    expect(await session.exited).toBe(1);
    expect(session.stderr()).toBe(`Nexus live effort: the Codex native binary was not found at ${path.join(broken, vendorBinaryPath("codex"))}.\n`);
    expect(sent()).toEqual([]);
  }, 60000);
});
