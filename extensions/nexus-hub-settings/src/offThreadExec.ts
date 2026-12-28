import { execFile } from "node:child_process";
import type { ChildProcess, ExecFileOptions } from "node:child_process";
import { Worker } from "node:worker_threads";

/**
 * `execFile` on a worker thread.
 *
 * Creating a process is synchronous in the thread that asks for it, and on Windows it can take
 * about a second. The extension host runs every extension on one thread, so an engine read started
 * by a refresh would hold back a click that arrives meanwhile, and the card the click raises.
 */

export interface LaunchFailure {
  message: string;
  /** A number is the child's exit code; a string is the reason it did not run to the end. */
  code?: number | string;
  killed?: boolean;
}

export interface LaunchOptions {
  cwd: string;
  env: NodeJS.ProcessEnv;
  timeout: number;
  maxBuffer: number;
  shell: false;
  windowsHide: true;
}

/** How long the output must be silent, after the child has exited, before its pipes are given up. */
const QUIET_MS = 250;

/**
 * `execFile` reports when the child's pipes close, and a process that another thread started at the same moment can hold
 * them open after the child has exited: a finished read then sat until the timeout. So once the child has exited and its
 * output has been silent, the pipes are closed here. The extra turn after the timer lets data that is already waiting be
 * read first, also when this thread was too busy to read it in time.
 */
const WORKER = `
const { parentPort, workerData } = require("node:worker_threads");
const { execFile } = require("node:child_process");
const child = execFile(workerData.command, workerData.args, { ...workerData.options, encoding: "utf8", shell: false, windowsHide: true }, (error, stdout, stderr) => {
  parentPort.postMessage({ failure: error ? { message: error.message, code: error.code, killed: error.killed } : null, stdout, stderr });
});
child.once("exit", () => {
  let timer, reads = 0;
  const wait = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const seen = reads;
      setImmediate(() => { if (reads === seen) { child.stdout.destroy(); child.stderr.destroy(); } });
    }, ${QUIET_MS});
  };
  const read = () => { reads++; wait(); };
  child.stdout.on("data", read); child.stderr.on("data", read);
  child.once("close", () => clearTimeout(timer));
  wait();
});
`;

/**
 * The rule the worker code above follows, for a launch that stays on this thread: a process another thread starts can
 * hold these pipes too. Change both together.
 */
function releaseAfterExit(child: ChildProcess): void {
  child.once("exit", () => {
    let timer: NodeJS.Timeout | undefined, reads = 0;
    const wait = (): void => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const seen = reads;
        setImmediate(() => { if (reads === seen) { child.stdout?.destroy(); child.stderr?.destroy(); } });
      }, QUIET_MS);
    };
    const read = (): void => { reads++; wait(); };
    child.stdout?.on("data", read);
    child.stderr?.on("data", read);
    child.once("close", () => clearTimeout(timer));
    wait();
  });
}

/** `execFile` on this thread that finishes when the child has exited. */
export function execFileToExit(command: string, args: string[], options: ExecFileOptions): Promise<{ stdout: string; stderr: string }> {
  return new Promise((resolve, reject) => {
    const child = execFile(command, args, { ...options, encoding: "utf8", shell: false, windowsHide: true }, (error, stdout, stderr) => {
      if (error) { reject(Object.assign(error, { stdout, stderr })); }
      else { resolve({ stdout, stderr }); }
    });
    releaseAfterExit(child);
  });
}

export function offThreadExec(command: string, args: string[], options: LaunchOptions, done: (failure: LaunchFailure | null, stdout: string, stderr: string) => void): void {
  let settled = false;
  const settle = (failure: LaunchFailure | null, stdout = "", stderr = ""): void => {
    if (!settled) {
      settled = true;
      done(failure, stdout, stderr);
    }
  };
  try {
    const worker = new Worker(WORKER, { eval: true, workerData: { command, args, options } });
    worker.once("message", (result: { failure: LaunchFailure | null; stdout: string; stderr: string }) => settle(result.failure, result.stdout, result.stderr));
    worker.once("error", (error: NodeJS.ErrnoException) => settle({ message: error.message, code: error.code }));
    worker.once("exit", () => settle({ message: "the launcher thread stopped without a result" }));
  } catch (error) {
    settle({ message: error instanceof Error ? error.message : String(error) });
  }
}
