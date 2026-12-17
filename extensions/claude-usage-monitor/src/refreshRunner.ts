import type { UsageProvider, ProviderFetchError, ProviderFetchResult } from "./providers/types";
import { describeProviderError } from "./providers/errors";
import type { UsageData } from "./types";
import { MANUAL_FRESH_MS, adoptable, clampBackoff, type SharedUsage, type SharedUsageState } from "./sharedUsage";

/** Longest a fetch may hold the in-flight flag, even if a promise never settles. */
export const FETCH_WATCHDOG_MS = 45_000;

export type FetchTrigger = "manual" | "auto";
export type NotificationSeverity = "info" | "warning";

/** One line per fetch outcome. Carries no token, header or body by construction. */
export interface FetchLogEntry {
  trigger: FetchTrigger;
  /** HTTP status, an error code, or "ok" / "shared" / "skipped ...". */
  outcome: string;
  durationMs: number;
}

/** The only text written to the "Claude Usage" output channel for a fetch. */
export function formatLogLine(entry: FetchLogEntry, at: Date = new Date()): string {
  return `${at.toISOString()} trigger=${entry.trigger} outcome=${entry.outcome} duration=${entry.durationMs}ms`;
}

/** What the dashboard shows next to the data: an error banner or a calm notice. */
export interface DashboardView {
  error: ProviderFetchError | undefined;
  notice: string | undefined;
}

export interface RefreshStore {
  getCurrentModel(): string | undefined;
  getWithFreshCountdowns(): UsageData | undefined;
  getTimeSinceUpdate(): string;
}

export interface RefreshStatusBar {
  refresh(): void;
  showLoading(): void;
  applyBackoff(): void;
  resetBackoff(): void;
  nextRefreshMinutes(): number;
  /** Keeps automatic fetches quiet until the given time (ms). */
  deferAutoRefreshUntil(epochMs: number): void;
  /** How long a fetch by any window counts as fresh for an automatic refresh. */
  freshnessWindowMs(): number;
}

/** Everything the runner needs from the host, injected so it can run without VS Code. */
export interface RefreshDeps {
  provider: UsageProvider;
  store: RefreshStore;
  statusBar: RefreshStatusBar;
  /** Redraws the dashboard if it is open; always clears its loading state. */
  updateDashboard(data: UsageData | undefined, timeSince: string, view: DashboardView): void;
  /** Auto-dismissing notification. */
  notify(message: string, severity: NotificationSeverity): void;
  log(entry: FetchLogEntry): void;
  /** Persists a successful result, then runs urgency tracking and threshold popups. */
  onSuccess(data: UsageData, trigger: FetchTrigger): Promise<void>;
  now?: () => number;
  /** Cross-window sharing; without it every refresh calls the service itself. */
  shared?: SharedUsage;
}

/** What one refresh attempt produced before it is reported. */
type Attempt =
  | { kind: "fetched"; result: ProviderFetchResult }
  | { kind: "adopted"; data: UsageData; ageSeconds: number; own: boolean }
  | { kind: "backoff"; until: number }
  | { kind: "busy" };

/**
 * The single code path for every usage fetch. Automatic fetches stay quiet.
 * A manual refresh (dashboard buttons and the Refresh command) always ends with
 * visible feedback and always clears the loading state.
 */
export class RefreshRunner {
  private inFlight = false;
  private consecutiveFailures = 0;
  private failureNotificationShown = false;
  lastFetchError: ProviderFetchError | undefined;
  private lastSeenFetchedAt = 0;

  constructor(private readonly deps: RefreshDeps) {}

  get view(): DashboardView {
    return { error: this.lastFetchError, notice: undefined };
  }

  async run(trigger: FetchTrigger): Promise<void> {
    const { deps } = this;
    const now = deps.now ?? Date.now;
    const started = now();
    const redraw = (notice?: string): void => {
      deps.statusBar.refresh();
      deps.updateDashboard(deps.store.getWithFreshCountdowns(), deps.store.getTimeSinceUpdate(), {
        error: this.lastFetchError,
        notice,
      });
    };

    if (this.inFlight) {
      deps.log({ trigger, outcome: "skipped (fetch already running)", durationMs: 0 });
      const notice = trigger === "manual" ? "A refresh is already running." : undefined;
      redraw(notice);
      if (notice) {
        deps.notify("Claude Usage: a refresh is already running.", "info");
      }
      return;
    }

    this.inFlight = true;
    if (trigger === "manual") {
      deps.statusBar.showLoading();
    }
    let attempt: Attempt;
    let watchdog: ReturnType<typeof setTimeout> | undefined;
    try {
      const stuck = new Promise<Attempt>((resolve) => {
        watchdog = setTimeout(
          () => resolve({ kind: "fetched", result: { success: false, error: { code: "timeout" } } }),
          FETCH_WATCHDOG_MS,
        );
      });
      attempt = await Promise.race([this.obtain(trigger), stuck]);
    } finally {
      clearTimeout(watchdog);
      this.inFlight = false;
    }
    deps.log({ trigger, outcome: describeAttempt(attempt), durationMs: now() - started });

    try {
      await this.report(attempt, trigger, redraw);
    } catch {
      // A failure while reporting must still clear the loading state.
      redraw();
    }
  }

  /**
   * Picks up a result another window just wrote, without fetching. Used by the
   * file watcher. Ignores the window's own writes and anything already seen.
   */
  async syncFromShared(): Promise<void> {
    const { deps } = this;
    const state = deps.shared?.read();
    if (!deps.shared || !state || state.writerId === deps.shared.writerId) {
      return;
    }
    if (state.backoffUntil > (deps.now ?? Date.now)()) {
      deps.statusBar.deferAutoRefreshUntil(state.backoffUntil);
    }
    if (!state.data || state.fetchedAt <= this.lastSeenFetchedAt || this.inFlight) {
      return;
    }
    this.lastSeenFetchedAt = state.fetchedAt;
    deps.log({ trigger: "auto", outcome: "shared", durationMs: 0 });
    this.lastFetchError = undefined;
    deps.statusBar.resetBackoff();
    await deps.onSuccess(state.data, "auto");
    deps.statusBar.refresh();
    deps.updateDashboard(deps.store.getWithFreshCountdowns(), deps.store.getTimeSinceUpdate(), this.view);
  }

  /** Decides between adopting a shared result, skipping for backoff, waiting, or fetching. */
  private async obtain(trigger: FetchTrigger): Promise<Attempt> {
    const { shared, statusBar } = this.deps;
    if (!shared) {
      return { kind: "fetched", result: await this.safeFetch() };
    }
    const now = this.deps.now ?? Date.now;
    const freshMs = trigger === "manual" ? MANUAL_FRESH_MS : statusBar.freshnessWindowMs();
    const deadline = now() + shared.lockWaitMs;
    for (;;) {
      const early = this.fromShared(shared.read(), freshMs, now());
      if (early) {
        return early;
      }
      const lock = shared.tryLock();
      if (lock) {
        try {
          // Another window may have finished between the read and taking the lock.
          const late = this.fromShared(shared.read(), freshMs, now());
          return late ?? (await this.fetchAndShare(shared));
        } finally {
          lock.release();
        }
      }
      if (now() >= deadline) {
        return { kind: "busy" };
      }
      await new Promise((resolve) => setTimeout(resolve, shared.lockPollMs));
    }
  }

  private fromShared(state: SharedUsageState | undefined, freshMs: number, at: number): Attempt | undefined {
    if (state && state.backoffUntil > at) {
      return { kind: "backoff", until: state.backoffUntil };
    }
    if (adoptable(state, at, freshMs)) {
      return {
        kind: "adopted",
        data: state.data,
        ageSeconds: Math.max(0, Math.round((at - state.fetchedAt) / 1000)),
        own: state.writerId === this.deps.shared?.writerId,
      };
    }
    return undefined;
  }

  private async fetchAndShare(shared: SharedUsage): Promise<Attempt> {
    const result = await this.safeFetch();
    const now = (this.deps.now ?? Date.now)();
    const previous = shared.read();
    if (result.success) {
      shared.write({ fetchedAt: now, data: result.data, backoffUntil: 0 });
      this.lastSeenFetchedAt = now;
    } else {
      const backoffUntil =
        result.error.code === "rate-limited" ? now + this.backoffMs(result.error) : (previous?.backoffUntil ?? 0);
      if (backoffUntil > now) {
        this.deps.statusBar.deferAutoRefreshUntil(backoffUntil);
      }
      shared.write({
        fetchedAt: previous?.fetchedAt ?? 0,
        data: previous?.data,
        lastError: result.error.code,
        backoffUntil: backoffUntil > now ? backoffUntil : 0,
      });
    }
    return { kind: "fetched", result };
  }

  /** Retry-After when the service sent one, else this window's own next-try delay. */
  private backoffMs(error: ProviderFetchError): number {
    this.deps.statusBar.applyBackoff();
    return clampBackoff(
      error.retryAfterSeconds != null
        ? error.retryAfterSeconds * 1000
        : this.deps.statusBar.nextRefreshMinutes() * 60_000,
    );
  }

  private async safeFetch(): Promise<ProviderFetchResult> {
    try {
      return await this.deps.provider.fetchUsage(this.deps.store.getCurrentModel());
    } catch {
      return { success: false, error: { code: "network-error" } };
    }
  }

  private async report(
    attempt: Attempt,
    trigger: FetchTrigger,
    redraw: (notice?: string) => void,
  ): Promise<void> {
    const { deps } = this;
    if (attempt.kind === "fetched") {
      await this.apply(attempt.result, trigger, redraw);
    } else if (attempt.kind === "adopted") {
      const who = attempt.own
        ? `usage data is up to date (refreshed ${attempt.ageSeconds} s ago).`
        : `usage data was refreshed by another window ${attempt.ageSeconds} s ago.`;
      await this.applySuccess(attempt.data, trigger, redraw, who);
    } else if (attempt.kind === "backoff") {
      deps.statusBar.deferAutoRefreshUntil(attempt.until);
      this.lastFetchError = { code: "rate-limited" };
      const notice = this.rateLimitNotice();
      redraw(trigger === "manual" ? notice : undefined);
      if (trigger === "manual") {
        deps.notify(`Claude Usage: ${notice}`, "info");
      }
    } else {
      const notice = trigger === "manual" ? "A refresh is already running in another window." : undefined;
      redraw(notice);
      if (notice) {
        deps.notify(`Claude Usage: ${notice.charAt(0).toLowerCase()}${notice.slice(1)}`, "info");
      }
    }
  }

  private async applySuccess(
    data: UsageData,
    trigger: FetchTrigger,
    redraw: (notice?: string) => void,
    manualMessage: string,
  ): Promise<void> {
    const { deps } = this;
    this.consecutiveFailures = 0;
    this.lastFetchError = undefined;
    this.failureNotificationShown = false;
    deps.statusBar.resetBackoff();
    await deps.onSuccess(data, trigger);
    redraw();
    if (trigger === "manual") {
      deps.notify(`Claude Usage: ${manualMessage}`, "info");
    }
  }

  private async apply(
    result: ProviderFetchResult,
    trigger: FetchTrigger,
    redraw: (notice?: string) => void,
  ): Promise<void> {
    const { deps } = this;
    if (result.success) {
      await this.applySuccess(result.data, trigger, redraw, "usage data refreshed.");
      return;
    }

    const error = result.error;
    this.consecutiveFailures++;
    this.lastFetchError = error;

    if (error.code === "rate-limited") {
      if (!deps.shared) {
        // With sharing, fetchAndShare() already applied the backoff and the deferral.
        deps.statusBar.applyBackoff();
      }
      const notice = this.rateLimitNotice();
      redraw(trigger === "manual" ? notice : undefined);
      if (trigger === "manual") {
        deps.notify(`Claude Usage: ${notice}`, "info");
      }
      return;
    }

    redraw();
    if (trigger === "manual") {
      deps.notify(`Claude Usage: fetch failed - ${describeProviderError(error)}`, "warning");
    } else if (this.consecutiveFailures >= 2 && !this.failureNotificationShown) {
      this.failureNotificationShown = true;
      deps.notify(`Claude Usage: auto-fetch failed - ${describeProviderError(error)}`, "warning");
    }
  }

  private rateLimitNotice(): string {
    const data = this.deps.store.getWithFreshCountdowns();
    const since = this.deps.store.getTimeSinceUpdate();
    const minutes = this.deps.statusBar.nextRefreshMinutes();
    const shown = data ? `showing data from ${since}` : "no data yet";
    return `The usage service asked to wait; ${shown}; next automatic try in ${minutes} min.`;
  }
}

function describeAttempt(attempt: Attempt): string {
  switch (attempt.kind) {
    case "fetched":
      return describeOutcome(attempt.result);
    case "adopted":
      return "shared";
    case "backoff":
      return "skipped: backoff";
    default:
      return "skipped (fetch running in another window)";
  }
}

function describeOutcome(result: ProviderFetchResult): string {
  if (result.success) {
    return "ok";
  }
  const { code, statusCode } = result.error;
  return statusCode != null ? `${code} (HTTP ${statusCode})` : code;
}
