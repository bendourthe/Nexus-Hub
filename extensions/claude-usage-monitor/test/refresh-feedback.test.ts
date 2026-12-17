/**
 * v0.10.2: a manual refresh always ends with visible feedback, and an in-flight
 * fetch can never stick. Covers the shared RefreshRunner and the provider timeout.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ClaudeUsageProvider, REQUEST_TIMEOUT_MS } from "../src/providers/claude";
import type { ProviderFetchResult, UsageProvider } from "../src/providers/types";
import {
  FETCH_WATCHDOG_MS,
  RefreshRunner,
  formatLogLine,
  type DashboardView,
  type FetchLogEntry,
} from "../src/refreshRunner";
import type { UsageData } from "../src/types";

const TOKEN = "sk-ant-oat01-SECRET-TOKEN-VALUE";

const sample = (): UsageData =>
  ({
    session: { percent: 10, resetsIn: "in 3 hours", resetsAt: null },
    weeklyAllModels: { percent: 4, resetsIn: "in 5 days", resetsAt: null },
    currentModel: "m",
    lastUpdated: Date.now(),
    dataSource: "api",
  }) as UsageData;

function harness(fetchUsage: () => Promise<ProviderFetchResult>) {
  const calls = {
    notifications: [] as Array<[string, string]>,
    dashboard: [] as DashboardView[],
    logs: [] as FetchLogEntry[],
    loading: 0,
    saved: 0,
  };
  const provider = { id: "claude", displayName: "Claude", readCredential: () => ({ ok: true }), fetchUsage } as UsageProvider;
  const runner = new RefreshRunner({
    provider,
    store: {
      getCurrentModel: () => "m",
      getWithFreshCountdowns: () => sample(),
      getTimeSinceUpdate: () => "26 min ago",
    },
    statusBar: {
      refresh() {},
      showLoading: () => void calls.loading++,
      applyBackoff() {},
      resetBackoff() {},
      nextRefreshMinutes: () => 20,
      deferAutoRefreshUntil() {},
      freshnessWindowMs: () => 595_000,
    },
    updateDashboard: (_d, _t, view) => void calls.dashboard.push(view),
    notify: (m, s) => void calls.notifications.push([m, s]),
    log: (e) => void calls.logs.push(e),
    onSuccess: async () => void calls.saved++,
  });
  return { runner, calls };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("manual refresh feedback", () => {
  it("rate-limited: shows a calm notice and a notification, and redraws (clears loading)", async () => {
    const { runner, calls } = harness(async () => ({ success: false, error: { code: "rate-limited", statusCode: 429 } }));
    await runner.run("manual");
    expect(calls.dashboard).toHaveLength(1);
    expect(calls.dashboard[0]?.notice).toBe(
      "The usage service asked to wait; showing data from 26 min ago; next automatic try in 20 min.",
    );
    expect(calls.notifications).toHaveLength(1);
    expect(calls.notifications[0]?.[1]).toBe("info");
  });

  it("rate-limited automatic fetch stays quiet", async () => {
    const { runner, calls } = harness(async () => ({ success: false, error: { code: "rate-limited" } }));
    await runner.run("auto");
    expect(calls.notifications).toHaveLength(0);
    expect(calls.dashboard[0]?.notice).toBeUndefined();
  });

  it("success updates the dashboard and notifies on manual only", async () => {
    const { runner, calls } = harness(async () => ({ success: true, data: sample() }));
    await runner.run("auto");
    expect(calls.notifications).toHaveLength(0);
    await runner.run("manual");
    expect(calls.notifications).toHaveLength(1);
    expect(calls.saved).toBe(2);
  });

  it("other errors show the error banner data and a warning on manual", async () => {
    const { runner, calls } = harness(async () => ({ success: false, error: { code: "api-error", statusCode: 500 } }));
    await runner.run("manual");
    expect(calls.dashboard[0]?.error?.code).toBe("api-error");
    expect(calls.notifications[0]?.[1]).toBe("warning");
  });

  it("manual refresh while a fetch is in flight reports it and redraws", async () => {
    let release!: (r: ProviderFetchResult) => void;
    const { runner, calls } = harness(() => new Promise((resolve) => (release = resolve)));
    const first = runner.run("auto");
    await runner.run("manual");
    expect(calls.dashboard.at(-1)?.notice).toBe("A refresh is already running.");
    expect(calls.notifications[0]?.[0]).toContain("already running");
    release({ success: false, error: { code: "network-error" } });
    await first;
  });
});

describe("in-flight state cannot stick", () => {
  it("the watchdog frees the flag when the provider never settles", async () => {
    const { runner, calls } = harness(() => new Promise(() => {}));
    const stuck = runner.run("manual");
    await vi.advanceTimersByTimeAsync(FETCH_WATCHDOG_MS);
    await stuck;
    expect(calls.dashboard.at(-1)?.error?.code).toBe("timeout");
    expect(calls.notifications.at(-1)?.[1]).toBe("warning");
    // The next refresh actually runs instead of returning silently.
    const next = runner.run("manual");
    await vi.advanceTimersByTimeAsync(FETCH_WATCHDOG_MS);
    await next;
    expect(calls.logs.map((l) => l.outcome)).not.toContain("skipped (fetch already running)");
  });

  it("a never-settling body read times out in the provider with code timeout", async () => {
    vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, statusText: "OK", json: () => new Promise(() => {}) }));
    const provider = new ClaudeUsageProvider();
    (provider as any).readCredentials = () => ({ accessToken: TOKEN, expiresAt: Date.now() + 3_600_000 });
    const pending = provider.fetchUsage("m");
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS);
    const result = await pending;
    expect(result).toEqual({ success: false, error: { code: "timeout" } });
  });
});

describe("output channel content", () => {
  it("never contains the token, headers or body", async () => {
    vi.stubGlobal("fetch", async (_url: string, init: { headers: Record<string, string> }) => ({
      ok: false,
      status: 429,
      statusText: `Too Many ${init.headers.Authorization}`,
      json: async () => ({ secret: TOKEN }),
    }));
    const provider = new ClaudeUsageProvider();
    (provider as any).readCredentials = () => ({ accessToken: TOKEN, expiresAt: Date.now() + 3_600_000 });
    const { runner, calls } = harness(() => provider.fetchUsage("m"));
    await runner.run("manual");
    const text = calls.logs.map((entry) => formatLogLine(entry)).join("\n");
    expect(text).toContain("trigger=manual outcome=rate-limited (HTTP 429)");
    expect(text).not.toContain(TOKEN);
    expect(text).not.toMatch(/Bearer|Authorization|secret/i);
  });
});
