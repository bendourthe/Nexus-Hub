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

const WORKER = `
const { parentPort, workerData } = require("node:worker_threads");
const { execFile } = require("node:child_process");
execFile(workerData.command, workerData.args, { ...workerData.options, encoding: "utf8", shell: false, windowsHide: true }, (error, stdout, stderr) => {
  parentPort.postMessage({ failure: error ? { message: error.message, code: error.code, killed: error.killed } : null, stdout, stderr });
});
`;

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
