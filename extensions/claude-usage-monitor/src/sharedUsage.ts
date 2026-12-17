import * as fs from "fs";
import * as path from "path";
import type { UsageData } from "./types";

/**
 * One usage fetch shared by every VS Code window of a profile. The files live in
 * the extension's global storage folder, which all windows of that profile share.
 * Plain Node fs only. The shared file holds the mapped usage numbers, never the
 * token, a header or a raw response body.
 */

export const SHARED_FILE_NAME = "shared-usage.json";
export const LOCK_FILE_NAME = "fetch.lock";
export const SHARED_SCHEMA = 1;
/** A lock older than this is stale and may be replaced. */
export const LOCK_STALE_MS = 60_000;
/** Longest a window waits for another window's fetch before giving up. */
export const LOCK_WAIT_MS = 10_000;
export const LOCK_POLL_MS = 250;
/** A manual refresh adopts a shared result younger than this. */
export const MANUAL_FRESH_MS = 60_000;
/** Backoff bounds when a 429 arrives. */
export const MIN_BACKOFF_MS = 60_000;
export const MAX_BACKOFF_MS = 2 * 60 * 60_000;
/** Poll fallback for file watching; only stats the local file. */
const WATCH_POLL_MS = 15_000;

export interface SharedUsageState {
  schema: number;
  /** When `data` was fetched (ms). 0 when there is no data yet. */
  fetchedAt: number;
  data?: UsageData;
  /** Code of the last fetch error, if the last fetch failed. */
  lastError?: string;
  /** No window may call the service before this time (ms). */
  backoffUntil: number;
  writerId: string;
}

export interface LockHandle {
  release(): void;
}

export interface SharedUsageOptions {
  writerId?: string;
  now?: () => number;
  lockWaitMs?: number;
  lockPollMs?: number;
}

export class SharedUsage {
  readonly writerId: string;
  readonly lockWaitMs: number;
  readonly lockPollMs: number;
  private readonly now: () => number;
  private readonly sharedPath: string;
  private readonly lockPath: string;

  constructor(
    private readonly dir: string,
    options: SharedUsageOptions = {},
  ) {
    this.writerId = options.writerId ?? `${process.pid}-${Math.random().toString(36).slice(2, 10)}`;
    this.now = options.now ?? Date.now;
    this.lockWaitMs = options.lockWaitMs ?? LOCK_WAIT_MS;
    this.lockPollMs = options.lockPollMs ?? LOCK_POLL_MS;
    this.sharedPath = path.join(dir, SHARED_FILE_NAME);
    this.lockPath = path.join(dir, LOCK_FILE_NAME);
  }

  /** The shared state, or undefined when the file is missing, partial or malformed. */
  read(): SharedUsageState | undefined {
    try {
      const parsed = JSON.parse(fs.readFileSync(this.sharedPath, "utf8")) as Partial<SharedUsageState>;
      if (
        parsed === null ||
        typeof parsed !== "object" ||
        parsed.schema !== SHARED_SCHEMA ||
        typeof parsed.fetchedAt !== "number" ||
        typeof parsed.backoffUntil !== "number" ||
        typeof parsed.writerId !== "string"
      ) {
        return undefined;
      }
      const data = parsed.data;
      if (data !== undefined && (data === null || typeof data !== "object" || !("session" in data))) {
        return undefined;
      }
      return parsed as SharedUsageState;
    } catch {
      return undefined;
    }
  }

  /** Atomic write: a temp file in the same folder, then a rename over the target. */
  write(state: Omit<SharedUsageState, "schema" | "writerId">): void {
    const full: SharedUsageState = { ...state, schema: SHARED_SCHEMA, writerId: this.writerId };
    const temp = path.join(this.dir, `${SHARED_FILE_NAME}.${this.writerId}.tmp`);
    try {
      fs.mkdirSync(this.dir, { recursive: true });
      fs.writeFileSync(temp, JSON.stringify(full), "utf8");
      fs.renameSync(temp, this.sharedPath);
    } catch {
      try {
        fs.unlinkSync(temp);
      } catch {
        // Nothing to clean up.
      }
    }
  }

  /** Takes the fetch lock, or returns undefined while another window holds a live one. */
  tryLock(): LockHandle | undefined {
    try {
      fs.mkdirSync(this.dir, { recursive: true });
    } catch {
      return undefined;
    }
    if (this.create()) {
      return this.handle();
    }
    if (this.lockIsStale()) {
      try {
        fs.unlinkSync(this.lockPath);
      } catch {
        // Another window may have taken it over first.
      }
      if (this.create()) {
        return this.handle();
      }
    }
    return undefined;
  }

  /**
   * Calls `onChange` when another window writes new shared state. Uses fs.watch on
   * the folder (the file is replaced by rename) plus a local-only stat poll as a
   * fallback. Returns a disposer.
   */
  watch(onChange: () => void): () => void {
    let lastStamp = this.stamp();
    const check = (): void => {
      const stamp = this.stamp();
      if (stamp !== lastStamp) {
        lastStamp = stamp;
        onChange();
      }
    };
    let watcher: fs.FSWatcher | undefined;
    try {
      fs.mkdirSync(this.dir, { recursive: true });
      watcher = fs.watch(this.dir, (_event, name) => {
        if (name === null || name === undefined || String(name) === SHARED_FILE_NAME) {
          check();
        }
      });
      watcher.on("error", () => undefined);
    } catch {
      watcher = undefined;
    }
    const timer = setInterval(check, WATCH_POLL_MS);
    timer.unref?.();
    return () => {
      clearInterval(timer);
      watcher?.close();
    };
  }

  private stamp(): string {
    try {
      const s = fs.statSync(this.sharedPath);
      return `${s.mtimeMs}:${s.size}`;
    } catch {
      return "";
    }
  }

  private create(): boolean {
    try {
      const fd = fs.openSync(this.lockPath, "wx");
      try {
        fs.writeSync(fd, JSON.stringify({ pid: process.pid, windowId: this.writerId, startedAt: this.now() }));
      } finally {
        fs.closeSync(fd);
      }
      return true;
    } catch {
      return false;
    }
  }

  private lockIsStale(): boolean {
    try {
      const info = JSON.parse(fs.readFileSync(this.lockPath, "utf8")) as { startedAt?: unknown };
      if (typeof info.startedAt === "number") {
        return this.now() - info.startedAt > LOCK_STALE_MS;
      }
    } catch {
      // Unreadable or partial content: judge it by the file's age instead.
    }
    try {
      return this.now() - fs.statSync(this.lockPath).mtimeMs > LOCK_STALE_MS;
    } catch {
      return true;
    }
  }

  private handle(): LockHandle {
    return {
      release: () => {
        try {
          const info = JSON.parse(fs.readFileSync(this.lockPath, "utf8")) as { windowId?: unknown };
          if (info.windowId === this.writerId) {
            fs.unlinkSync(this.lockPath);
          }
        } catch {
          // Already gone, or replaced by another window.
        }
      },
    };
  }
}

/** True when a metric has reset since the data was fetched, so the data is out of date. */
export function resetPassed(data: UsageData, at: number): boolean {
  const metrics = [data.session, data.weeklyAllModels, data.weeklyScoped];
  return metrics.some((m) => m?.resetsAt != null && m.resetsAt <= at && data.lastUpdated < m.resetsAt);
}

/** Shared data worth adopting at `at`: young enough and not outdated by a reset. */
export function adoptable(
  state: SharedUsageState | undefined,
  at: number,
  freshMs: number,
): state is SharedUsageState & { data: UsageData } {
  return (
    state?.data !== undefined &&
    state.fetchedAt > 0 &&
    at - state.fetchedAt < freshMs &&
    !resetPassed(state.data, at)
  );
}

export function clampBackoff(ms: number): number {
  return Math.min(MAX_BACKOFF_MS, Math.max(MIN_BACKOFF_MS, ms));
}
