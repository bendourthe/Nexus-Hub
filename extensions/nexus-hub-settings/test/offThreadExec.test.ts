/** Both `execFile` wrappers finish when the child has exited, not when every holder of its pipe has. */
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterAll, beforeEach, describe, expect, it } from "vitest";
import { execFileToExit, offThreadExec, type LaunchFailure, type LaunchOptions } from "../src/offThreadExec";

const directory = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-offthread-"));
const holders: number[] = [];
const alive = (pid: number): boolean => { try { process.kill(pid, 0); return true; } catch { return false; } };
afterAll(() => {
  for (const pid of holders) { if (alive(pid)) { process.kill(pid); } }
  fs.rmSync(directory, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
});

interface Result { failure: LaunchFailure | null; stdout: string; stderr: string; ms: number }
type Exec = typeof offThreadExec;
const onMainThread: Exec = (command, args, options, done) => {
  void execFileToExit(command, args, options).then(
    ({ stdout, stderr }) => done(null, stdout, stderr),
    (error: LaunchFailure & { stdout?: string; stderr?: string }) => done(error, error.stdout ?? "", error.stderr ?? ""),
  );
};
let exec: Exec = offThreadExec;
const run = (command: string, args: string[], over: Partial<LaunchOptions> = {}): Promise<Result> => new Promise((resolve) => {
  const started = Date.now();
  exec(command, args, { cwd: directory, env: process.env, timeout: 15_000, maxBuffer: 8 * 1024 * 1024, shell: false, windowsHide: true, ...over },
    (failure, stdout, stderr) => resolve({ failure, stdout, stderr, ms: Date.now() - started }));
});
const node = (script: string, over: Partial<LaunchOptions> = {}): Promise<Result> => run(process.execPath, ["-e", script], over);

/**
 * Starts a process that keeps the child's stdout and stderr open after the child has exited. It is detached because
 * libuv otherwise ends it with its parent on Windows.
 */
const holdPipes = (pidFile: string): string => `
  const holder = require("node:child_process").spawn(process.execPath, ["-e", "setTimeout(() => {}, 30000)"], { detached: true, windowsHide: true, stdio: ["ignore", "inherit", "inherit"] }); // nexus: console-window-ok test grandchild that must outlive its parent; it opens no console program
  require("node:fs").writeFileSync(${JSON.stringify(pidFile)}, String(holder.pid));
  holder.unref();`;

describe.each([["offThreadExec", offThreadExec], ["execFileToExit", onMainThread]])("%s", (_wrapper, wrapper) => {
  beforeEach(() => { exec = wrapper; });
  it.each([
    ["a short answer", `process.stdout.write("done"); process.stderr.write("note");`, "done", 0],
    ["over a megabyte", `process.stdout.write("x".repeat(3_000_000) + "end"); process.stderr.write("note");`, "x".repeat(3_000_000) + "end", 0],
    ["a failing exit code", `process.stdout.write("partly"); process.stderr.write("note"); process.exitCode = 3;`, "partly", 3],
  ])("settles with %s once the child exited, while another process still holds its output", async (_name, script, expected, code) => {
    const pidFile = path.join(directory, `holder-${holders.length}.pid`);
    const result = await node(holdPipes(pidFile) + script);
    const holder = Number(fs.readFileSync(pidFile, "utf8"));
    holders.push(holder);
    expect(alive(holder)).toBe(true);
    expect(result.ms).toBeLessThan(8_000);
    expect(result.failure?.code ?? 0).toBe(code);
    expect(result.failure?.killed ?? false).toBe(false);
    expect(result.stdout === expected).toBe(true);
    expect(result.stderr).toBe("note");
    process.kill(holder);
  }, 30_000);

  it("returns large output complete", async () => {
    const result = await node(`process.stdout.write("y".repeat(5_000_000) + "end");`);
    expect(result.failure).toBeNull();
    expect(result.stdout.length).toBe(5_000_003);
    expect(result.stdout.endsWith("yend")).toBe(true);
  });
  it("reports the exit code of a failing child with its output", async () => {
    const result = await node(`process.stdout.write("out"); process.stderr.write("err"); process.exitCode = 3;`);
    expect(result).toMatchObject({ failure: { code: 3, killed: false }, stdout: "out", stderr: "err" });
  });
  it("ends a child that runs too long and says it was killed", async () => {
    const result = await node(`setTimeout(() => {}, 20000);`, { timeout: 700 });
    expect(result.failure).toMatchObject({ killed: true });
    expect(result.ms).toBeLessThan(10_000);
  });
  it("reports output over the limit as a failure", async () => {
    const result = await node(`process.stdout.write("z".repeat(2_000_000));`, { maxBuffer: 1_000 });
    expect(result.failure?.code).toBe("ERR_CHILD_PROCESS_STDIO_MAXBUFFER");
  });
  it("reports a missing program", async () => {
    const result = await run(path.join(directory, "no-such-program"), []);
    expect(result.failure?.code).toBe("ENOENT");
  });
});
