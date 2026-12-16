import type { UsageProvider, ProviderFetchError, ProviderFetchResult } from "./providers/types";
import { describeProviderError } from "./providers/errors";
import type { UsageData } from "./types";

/** Longest a fetch may hold the in-flight flag, even if a promise never settles. */
export const FETCH_WATCHDOG_MS = 45_000;

export type FetchTrigger = "manual" | "auto";
export type NotificationSeverity = "info" | "warning";

/** One line per fetch outcome. Carries no token, header or body by construction. */
export interface FetchLogEntry {
  trigger: FetchTrigger;
  /** HTTP status, an error code, or "ok" / "skipped". */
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
}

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
    let result: ProviderFetchResult;
    let watchdog: ReturnType<typeof setTimeout> | undefined;
    try {
      const stuck = new Promise<ProviderFetchResult>((resolve) => {
        watchdog = setTimeout(
          () => resolve({ success: false, error: { code: "timeout" } }),
          FETCH_WATCHDOG_MS,
        );
      });
      result = await Promise.race([this.safeFetch(), stuck]);
    } finally {
      clearTimeout(watchdog);
      this.inFlight = false;
    }
    deps.log({ trigger, outcome: describeOutcome(result), durationMs: now() - started });

    try {
      await this.apply(result, trigger, redraw);
    } catch {
      // A failure while reporting must still clear the loading state.
      redraw();
    }
  }

  private async safeFetch(): Promise<ProviderFetchResult> {
    try {
      return await this.deps.provider.fetchUsage(this.deps.store.getCurrentModel());
    } catch {
      return { success: false, error: { code: "network-error" } };
    }
  }

  private async apply(
    result: ProviderFetchResult,
    trigger: FetchTrigger,
    redraw: (notice?: string) => void,
  ): Promise<void> {
    const { deps } = this;
    if (result.success) {
      this.consecutiveFailures = 0;
      this.lastFetchError = undefined;
      this.failureNotificationShown = false;
      deps.statusBar.resetBackoff();
      await deps.onSuccess(result.data, trigger);
      redraw();
      if (trigger === "manual") {
        deps.notify("Claude Usage: usage data refreshed.", "info");
      }
      return;
    }

    const error = result.error;
    this.consecutiveFailures++;
    this.lastFetchError = error;

    if (error.code === "rate-limited") {
      deps.statusBar.applyBackoff();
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

function describeOutcome(result: ProviderFetchResult): string {
  if (result.success) {
    return "ok";
  }
  const { code, statusCode } = result.error;
  return statusCode != null ? `${code} (HTTP ${statusCode})` : code;
}
