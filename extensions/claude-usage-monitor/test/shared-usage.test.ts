/**
 * v0.10.3: several VS Code windows share one usage fetch through files in the
 * global storage folder. Each simulated window is one RefreshRunner with its own
 * provider and its own SharedUsage over the same temp folder.
 */
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ClaudeUsageProvider, parseRetryAfter } from "../src/providers/claude";
import type { ProviderFetchResult, UsageProvider } from "../src/providers/types";
import { RefreshRunner, type FetchLogEntry } from "../src/refreshRunner";
import { LOCK_FILE_NAME, LOCK_STALE_MS, SHARED_FILE_NAME, SharedUsage } from "../src/sharedUsage";
import type { UsageData } from "../src/types";

const FAKE_CREDENTIAL = ["sk", "ant", "oat01", "FAKE", "VALUE"].join("-");

const sample = (percent = 10): UsageData =>
  ({
    session: { percent, resetsIn: "in 3 hours", resetsAt: null },
    weeklyAllModels: { percent: 4, resetsIn: "in 5 days", resetsAt: null },
    currentModel: "m",
    lastUpdated: Date.now(),
    dataSource: "api",
  }) as UsageData;

let dir: string;
beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "usage-shared-"));
});
afterEach(() => {
  fs.rmSync(dir, { recursive: true, force: true });
});

function simulatedWindow(
  id: string,
  fetchUsage: () => Promise<ProviderFetchResult>,
  opts: { lockWaitMs?: number } = {},
) {
  const seen = {
    notifications: [] as string[],
    logs: [] as FetchLogEntry[],
    saved: [] as UsageData[],
    deferred: [] as number[],
    network: 0,
  };
  const provider = {
    id: "claude",
    displayName: "Claude",
    readCredential: () => ({ ok: true }),
    fetchUsage: async () => {
      seen.network++;
      return fetchUsage();
    },
  } as UsageProvider;
  const shared = new SharedUsage(dir, { writerId: id, lockWaitMs: opts.lockWaitMs ?? 2_000, lockPollMs: 10 });
  const runner = new RefreshRunner({
    provider,
    shared,
    store: {
      getCurrentModel: () => "m",
      getWithFreshCountdowns: () => sample(),
      getTimeSinceUpdate: () => "26 min ago",
    },
    statusBar: {
      refresh() {},
      showLoading() {},
      applyBackoff() {},
      resetBackoff() {},
      nextRefreshMinutes: () => 20,
      deferAutoRefreshUntil: (t) => void seen.deferred.push(t),
      freshnessWindowMs: () => 595_000,
    },
    updateDashboard() {},
    notify: (m) => void seen.notifications.push(m),
    log: (e) => void seen.logs.push(e),
    onSuccess: async (d) => void seen.saved.push(d),
  });
  return { runner, seen, shared };
}

const ok = async (): Promise<ProviderFetchResult> => ({ success: true, data: sample(42) });
const limited = (retryAfterSeconds?: number) => async (): Promise<ProviderFetchResult> => ({
  success: false,
  error: { code: "rate-limited", statusCode: 429, retryAfterSeconds },
});
const readShared = () => JSON.parse(fs.readFileSync(path.join(dir, SHARED_FILE_NAME), "utf8"));

describe("one fetch for several windows", () => {
  it("only one network call when three windows refresh together", async () => {
    const slow = async (): Promise<ProviderFetchResult> => {
      await new Promise((r) => setTimeout(r, 80));
      return ok();
    };
    const windows = ["a", "b", "c"].map((id) => simulatedWindow(id, slow));
    await Promise.all(windows.map((w) => w.runner.run("auto")));
    expect(windows.reduce((n, w) => n + w.seen.network, 0)).toBe(1);
    for (const w of windows) {
      expect(w.seen.saved).toHaveLength(1);
      expect(w.seen.saved[0]?.session.percent).toBe(42);
    }
    const outcomes = windows.flatMap((w) => w.seen.logs.map((l) => l.outcome)).sort();
    expect(outcomes).toEqual(["ok", "shared", "shared"]);
    expect(fs.existsSync(path.join(dir, LOCK_FILE_NAME))).toBe(false);
  });

  it("adopts a fresh shared result without a network call", async () => {
    const a = simulatedWindow("a", ok);
    const b = simulatedWindow("b", ok);
    await a.runner.run("auto");
    await b.runner.run("manual");
    expect(b.seen.network).toBe(0);
    expect(b.seen.saved).toHaveLength(1);
    expect(b.seen.notifications.at(-1)).toMatch(/refreshed by another window \d+ s ago/);
    expect(b.seen.logs.at(-1)?.outcome).toBe("shared");
  });

  it("fetches again once the shared result is older than the freshness window", async () => {
    const a = simulatedWindow("a", ok);
    await a.runner.run("auto");
    const state = readShared();
    state.fetchedAt -= 61_000;
    fs.writeFileSync(path.join(dir, SHARED_FILE_NAME), JSON.stringify(state));
    const b = simulatedWindow("b", ok);
    await b.runner.run("manual");
    expect(b.seen.network).toBe(1);
  });
});

describe("rate limit backoff", () => {
  it("a 429 written by one window stops the others from calling", async () => {
    const a = simulatedWindow("a", limited(300));
    const b = simulatedWindow("b", ok);
    const c = simulatedWindow("c", ok);
    await a.runner.run("auto");
    await b.runner.run("auto");
    await c.runner.run("manual");
    expect(b.seen.network + c.seen.network).toBe(0);
    expect(b.seen.logs.at(-1)?.outcome).toBe("skipped: backoff");
    expect(b.seen.notifications).toHaveLength(0);
    expect(b.seen.deferred.at(-1)).toBeGreaterThan(Date.now() + 200_000);
    expect(c.seen.notifications.at(-1)).toContain("The usage service asked to wait");
    const state = readShared();
    expect(state.lastError).toBe("rate-limited");
    expect(state.backoffUntil).toBeGreaterThan(Date.now() + 200_000);
  });

  it("uses the next-try delay when there is no Retry-After, and clears it on success", async () => {
    const a = simulatedWindow("a", limited());
    await a.runner.run("auto");
    const state = readShared();
    expect(state.backoffUntil).toBeGreaterThan(Date.now() + 19 * 60_000);
    state.backoffUntil = Date.now() - 1;
    fs.writeFileSync(path.join(dir, SHARED_FILE_NAME), JSON.stringify(state));
    const b = simulatedWindow("b", ok);
    await b.runner.run("auto");
    expect(b.seen.network).toBe(1);
    expect(readShared().backoffUntil).toBe(0);
  });

  it("parses Retry-After seconds and dates", () => {
    expect(parseRetryAfter("120")).toBe(120);
    expect(parseRetryAfter(undefined)).toBeUndefined();
    expect(parseRetryAfter("soon")).toBeUndefined();
    expect(parseRetryAfter(new Date(Date.now() + 90_000).toUTCString())).toBeGreaterThan(80);
  });
});

describe("fetch lock", () => {
  it("takes over a lock older than 60 seconds", async () => {
    fs.writeFileSync(
      path.join(dir, LOCK_FILE_NAME),
      JSON.stringify({ pid: 1, windowId: "dead", startedAt: Date.now() - LOCK_STALE_MS - 5_000 }),
    );
    const a = simulatedWindow("a", ok);
    await a.runner.run("auto");
    expect(a.seen.network).toBe(1);
    expect(fs.existsSync(path.join(dir, LOCK_FILE_NAME))).toBe(false);
  });

  it("manual refresh says so when another window holds a live lock", async () => {
    fs.writeFileSync(
      path.join(dir, LOCK_FILE_NAME),
      JSON.stringify({ pid: 1, windowId: "other", startedAt: Date.now() }),
    );
    const a = simulatedWindow("a", ok, { lockWaitMs: 60 });
    await a.runner.run("manual");
    expect(a.seen.network).toBe(0);
    expect(a.seen.notifications.at(-1)).toBe("Claude Usage: a refresh is already running in another window.");
    expect(a.seen.logs.at(-1)?.outcome).toBe("skipped (fetch running in another window)");
    const quiet = simulatedWindow("q", ok, { lockWaitMs: 60 });
    await quiet.runner.run("auto");
    expect(quiet.seen.notifications).toHaveLength(0);
  });

  it("does not delete a lock another window took over", () => {
    const a = new SharedUsage(dir, { writerId: "a" });
    const lock = a.tryLock();
    expect(lock).toBeDefined();
    fs.writeFileSync(path.join(dir, LOCK_FILE_NAME), JSON.stringify({ pid: 2, windowId: "b", startedAt: Date.now() }));
    lock!.release();
    expect(fs.existsSync(path.join(dir, LOCK_FILE_NAME))).toBe(true);
  });
});

describe("shared file robustness", () => {
  it.each(["", "{not json", '{"schema":1,"fetchedAt":'])("ignores and replaces a malformed file (%j)", async (junk) => {
    fs.writeFileSync(path.join(dir, SHARED_FILE_NAME), junk);
    expect(new SharedUsage(dir).read()).toBeUndefined();
    const a = simulatedWindow("a", ok);
    await a.runner.run("auto");
    expect(a.seen.network).toBe(1);
    expect(new SharedUsage(dir).read()?.data?.session.percent).toBe(42);
  });

  it("ignores a file with the wrong shape", () => {
    fs.writeFileSync(path.join(dir, SHARED_FILE_NAME), JSON.stringify({ schema: 99, fetchedAt: 1 }));
    expect(new SharedUsage(dir).read()).toBeUndefined();
  });

  it("never writes the credential, headers or body", async () => {
    const original = globalThis.fetch;
    (globalThis as any).fetch = async (_url: string, init: { headers: Record<string, string> }) => ({
      ok: false,
      status: 429,
      statusText: `Too Many ${init.headers.Authorization}`,
      headers: { get: () => "120" },
      json: async () => ({ note: FAKE_CREDENTIAL }),
    });
    try {
      const provider = new ClaudeUsageProvider();
      (provider as any).readCredentials = () => ({ accessToken: FAKE_CREDENTIAL, expiresAt: Date.now() + 3_600_000 });
      const a = simulatedWindow("a", () => provider.fetchUsage("m"));
      await a.runner.run("manual");
    } finally {
      (globalThis as any).fetch = original;
    }
    for (const name of fs.readdirSync(dir)) {
      const text = fs.readFileSync(path.join(dir, name), "utf8");
      expect(text).not.toContain(FAKE_CREDENTIAL);
      expect(text).not.toMatch(/Bearer|Authorization/i);
    }
    expect(readShared().backoffUntil).toBeGreaterThan(Date.now() + 100_000);
  });
});

describe("watching", () => {
  it("another window's write updates this window without a fetch", async () => {
    const a = simulatedWindow("a", ok);
    const b = simulatedWindow("b", ok);
    await a.runner.run("auto");
    await b.runner.syncFromShared();
    expect(b.seen.network).toBe(0);
    expect(b.seen.saved).toHaveLength(1);
    await b.runner.syncFromShared();
    expect(b.seen.saved).toHaveLength(1);
    await a.runner.syncFromShared();
    expect(a.seen.saved).toHaveLength(1);
  });

  it("fs.watch fires the callback when the shared file is replaced", async () => {
    const a = simulatedWindow("a", ok);
    let fired = 0;
    const stop = new SharedUsage(dir, { writerId: "w" }).watch(() => void fired++);
    try {
      await a.runner.run("auto");
      const deadline = Date.now() + 3_000;
      while (fired === 0 && Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 25));
      }
      expect(fired).toBeGreaterThan(0);
    } finally {
      stop();
    }
  });
});
