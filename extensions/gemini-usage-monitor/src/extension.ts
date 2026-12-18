import * as vscode from "vscode";
import { UsageStore } from "./usageStore";
import { StatusBarManager } from "./statusBarManager";
import {
  ProviderFetchError,
  AntigravityUsageProvider,
  describeProviderError,
} from "./providers";
import { saveRawUsageResponse } from "./rawUsageResponse";
import { DashboardPanel } from "./dashboardPanel";
import { WarningViewProvider, WARNING_VIEW_ID, WARNING_ACTIVE_CONTEXT } from "./warningView";
import { getRecommendation, getActiveUrgency, pickTriggerMetric, buildUsageSuggestion, classifyUrgency } from "./recommendations";
import { UrgencyLevel, UsageData, getThresholdConfig, getNotificationTimeoutMs, syncColorsToWorkbench, getColorConfig } from "./types";
import { registerUpdateWatcher } from "./updateWatcher";
import { openUsagePage } from "./usagePage";

type NotificationSeverity = "info" | "warning";

/**
 * Show a non-blocking, self-dismissing notification. Uses
 * `vscode.window.withProgress` because `showWarningMessage` cannot be
 * programmatically dismissed - if VS Code is in the background, those popups
 * stack indefinitely until the user clicks each X.
 *
 * The timeout is clamped to a sane range; the user can also click the X (cancel)
 * to dismiss early. The "_severity" parameter is reserved for future styling;
 * `withProgress` itself does not support a severity color, but we honor the
 * argument so call-sites read consistently.
 */
function showAutoDismissNotification(message: string, _severity: NotificationSeverity = "warning"): void {
  const timeoutMs = getNotificationTimeoutMs();
  void vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: message,
      cancellable: true,
    },
    async (_progress, token) => {
      return new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, timeoutMs);
        token.onCancellationRequested(() => {
          clearTimeout(timer);
          resolve();
        });
      });
    }
  );
}

const RECOMMEND_COMMAND = "gemini-usage.recommend";
const RESET_COMMAND = "gemini-usage.reset";
const DASHBOARD_COMMAND = "gemini-usage.dashboard";
const REFRESH_COMMAND = "gemini-usage.refresh";
const SETTINGS_COMMAND = "gemini-usage.settings";
const SAVE_RAW_COMMAND = "gemini-usage.saveRawResponse";

/**
 * Open Antigravity's own Settings > Models (Models & Usage) screen as a manual
 * cross-check. The fallback order across Antigravity builds lives in usagePage.ts.
 */
async function openAntigravityUsagePage(): Promise<void> {
  await openUsagePage((command, ...args) => vscode.commands.executeCommand(command, ...args));
}

let consecutiveFailures = 0;
let lastFetchError: ProviderFetchError | undefined;
let failureNotificationShown = false;
let fetchInFlight = false;
// The warning WebviewView provider, created in activate() so evaluateAndNotify
// (module-level) can reveal the sidebar warning when a threshold is crossed.
let warningView: WarningViewProvider | undefined;

// In-memory threshold tracker — intentionally not persisted so it resets on every
// VS Code startup. This ensures the user sees a notification on startup when usage
// is already above a threshold, while still avoiding duplicate popups within a session.
const notifiedThresholds = new Set<number>();

export function activate(context: vscode.ExtensionContext): void {
  // Registered first: an install that lands underneath this window leaves THIS code
  // stale, so it is the only code able to say so.
  registerUpdateWatcher(context, "Gemini Usage Monitor");
  // The warning sidebar starts hidden; it is revealed only when a threshold fires.
  void vscode.commands.executeCommand("setContext", WARNING_ACTIVE_CONTEXT, false);
  warningView = new WarningViewProvider();
  context.subscriptions.push(warningView.watchAlerts());
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(WARNING_VIEW_ID, warningView, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
  );

  const store = new UsageStore(context.globalState);
  const provider = new AntigravityUsageProvider();
  const statusBar = new StatusBarManager(store, DASHBOARD_COMMAND);
  const config = vscode.workspace.getConfiguration("geminiUsage");
  if (config.get<boolean>("showInStatusBar", true)) {
    statusBar.show();
  }

  // The Antigravity extension may be installed, updated or removed while the editor runs: forget the cached endpoint and read again.
  context.subscriptions.push(
    vscode.extensions.onDidChange(() => {
      provider.resetEndpoint();
      if (vscode.workspace.getConfiguration("geminiUsage").get<boolean>("autoFetch", true)) {
        autoFetchAndUpdate(provider, store, statusBar);
      }
    }),
  );

  // Wire up auto-refresh: when the timer fires, trigger a fetch
  statusBar.setAutoRefreshCallback(() => autoFetchAndUpdate(provider, store, statusBar));

  // Wire up reset-expiry detection: when a cached reset timestamp passes, refetch
  statusBar.setResetExpiredCallback(() => autoFetchAndUpdate(provider, store, statusBar));

  // Apply user color settings to workbench.colorCustomizations on startup
  syncColorsToWorkbench(getColorConfig());

  // Auto-fetch on activation (silent)
  if (config.get<boolean>("autoFetch", true)) {
    autoFetchAndUpdate(provider, store, statusBar);
  }

  // Command: Show dashboard panel
  const dashboardCommand = vscode.commands.registerCommand(DASHBOARD_COMMAND, () => {
    const data = store.getWithFreshCountdowns();
    const timeSince = store.getTimeSinceUpdate();

    DashboardPanel.show(data, timeSince, lastFetchError, {
      onRefresh: async () => {
        statusBar.showLoading();
        await autoFetchAndUpdate(provider, store, statusBar, true);
      },
      onOpenUsagePage: () => void openAntigravityUsagePage(),
    }, context.extensionUri);
  });

  // Command: Save Raw Usage Response (opt-in, local only). Sends the same single
  // loopback calls as a refresh and writes a redacted copy under global storage.
  const saveRawCommand = vscode.commands.registerCommand(SAVE_RAW_COMMAND, async () => {
    const result = await provider.fetchRawUsage();
    if (!result.success) {
      void vscode.window.showWarningMessage(
        `Gemini Usage: could not read the usage response - ${describeProviderError(result.error)}`,
      );
      return;
    }
    const file = saveRawUsageResponse(context.globalStorageUri.fsPath, "Antigravity language server (127.0.0.1)", result.raw);
    const action = await vscode.window.showInformationMessage(
      `Gemini Usage: saved a redacted copy of the usage response to ${file}. Nothing was sent anywhere.`,
      "Open File",
    );
    if (action === "Open File") {
      await vscode.window.showTextDocument(vscode.Uri.file(file));
    }
  });

  // Command: Refresh
  const refreshCommand = vscode.commands.registerCommand(REFRESH_COMMAND, async () => {
    statusBar.showLoading();
    // A manual refresh asks the language server to re-read the quota service,
    // like the refresh arrow in Antigravity's own Models & Usage panel.
    const result = await provider.fetchUsage(true);
    if (result.success) {
      consecutiveFailures = 0;
      lastFetchError = undefined;
      failureNotificationShown = false;
      statusBar.resetBackoff();
      await store.save(result.data);
      await evaluateAndNotify(result.data);
      statusBar.refresh();
      DashboardPanel.updateIfOpen(store.getWithFreshCountdowns(), store.getTimeSinceUpdate(), lastFetchError);
      showAutoDismissNotification("Gemini Usage: usage data refreshed.", "info");
    } else {
      statusBar.refresh();
      if (result.error.code !== "rate-limited") {
        showAutoDismissNotification(
          `Gemini Usage: fetch failed - ${describeProviderError(result.error)}`,
          "warning"
        );
      }
    }
  });

  // Command: Show recommendation
  const recommendCommand = vscode.commands.registerCommand(RECOMMEND_COMMAND, () => {
    const data = store.get();

    if (!data) {
      vscode.window
        .showInformationMessage(
          "No usage data available. Run 'Gemini Usage: Refresh' first.",
          "Refresh Now"
        )
        .then((action) => {
          if (action === "Refresh Now") {
            vscode.commands.executeCommand(REFRESH_COMMAND);
          }
        });
      return;
    }

    const recommendation = getRecommendation(data);
    const timeSince = store.getTimeSinceUpdate();

    const items: vscode.QuickPickItem[] = [
      {
        label: `$(info) ${recommendation.message}`,
        description: `Updated ${timeSince}`,
      },
    ];

    items.push({ label: "", kind: vscode.QuickPickItemKind.Separator });

    for (const tip of recommendation.tips) {
      items.push({ label: `$(lightbulb) ${tip}` });
    }

    items.push({ label: "", kind: vscode.QuickPickItemKind.Separator });
    items.push({
      label: "$(refresh) Refresh usage data",
      description: "Fetch latest usage from API",
    });

    vscode.window
      .showQuickPick(items, {
        title: "Gemini Usage: Recommendation",
        placeHolder: "Review recommendation and tips",
      })
      .then((selected) => {
        if (selected?.label.includes("Refresh usage data")) {
          vscode.commands.executeCommand(REFRESH_COMMAND);
        }
      });
  });

  // Command: Open settings (now an inline section of the dashboard). Open the
  // dashboard and reveal the settings section under it.
  const settingsCommand = vscode.commands.registerCommand(SETTINGS_COMMAND, async () => {
    await vscode.commands.executeCommand(DASHBOARD_COMMAND);
    DashboardPanel.revealSettings();
  });

  // Command: Clear stored data
  const resetCommand = vscode.commands.registerCommand(RESET_COMMAND, async () => {
    const confirm = await vscode.window.showWarningMessage(
      "Clear all stored Gemini usage data?",
      { modal: true },
      "Clear"
    );

    if (confirm === "Clear") {
      await store.clear();
      statusBar.refresh();
      vscode.window.showInformationMessage("Gemini usage data cleared.");
    }
  });

  // Watch for config changes
  const configWatcher = vscode.workspace.onDidChangeConfiguration((event) => {
    if (event.affectsConfiguration("geminiUsage.showInStatusBar")) {
      const show = vscode.workspace
        .getConfiguration("geminiUsage")
        .get<boolean>("showInStatusBar", true);
      if (show) {
        statusBar.show();
      } else {
        statusBar.hide();
      }
    }

    if (
      event.affectsConfiguration("geminiUsage.refreshInterval") ||
      event.affectsConfiguration("geminiUsage.autoFetch")
    ) {
      statusBar.hide();
      statusBar.show();
    }

    // When threshold, color, or metric settings change, re-evaluate the status bar immediately.
    if (
      event.affectsConfiguration("geminiUsage.thresholds") ||
      event.affectsConfiguration("geminiUsage.colors") ||
      event.affectsConfiguration("geminiUsage.thresholdMetric") ||
      event.affectsConfiguration("geminiUsage.compactStatusBar")
    ) {
      statusBar.refresh();
      DashboardPanel.updateIfOpen(
        store.getWithFreshCountdowns(),
        store.getTimeSinceUpdate(),
        lastFetchError,
      );
    }
  });

  context.subscriptions.push(
    dashboardCommand,
    refreshCommand,
    recommendCommand,
    resetCommand,
    settingsCommand,
    saveRawCommand,
    configWatcher,
    { dispose: () => statusBar.dispose() },
  );
}

export function deactivate(): void {
  // Cleanup handled by subscriptions
}

async function autoFetchAndUpdate(
  provider: AntigravityUsageProvider,
  store: UsageStore,
  statusBar: StatusBarManager,
  forceRefresh = false,
): Promise<void> {
  if (fetchInFlight) {
    // A fetch is already running; clear any loading states that the caller may have set
    statusBar.refresh();
    DashboardPanel.updateIfOpen(store.getWithFreshCountdowns(), store.getTimeSinceUpdate(), lastFetchError);
    return;
  }
  fetchInFlight = true;
  try {
    const result = await provider.fetchUsage(forceRefresh);
    if (result.success) {
      consecutiveFailures = 0;
      lastFetchError = undefined;
      failureNotificationShown = false;
      statusBar.resetBackoff();

      const previousUrgency = store.getLastUrgency();
      await store.save(result.data);

      const newUrgency = getActiveUrgency(result.data);
      await store.saveLastUrgency(newUrgency);

      // Evaluate suggestion thresholds and show one-time notifications.
      // If a suggestion notification fired, skip the urgency-escalation notification
      // — both describe the same event and would produce a duplicate popup.
      const suggestionFired = await evaluateAndNotify(result.data);

      if (!suggestionFired && previousUrgency && urgencyEscalated(previousUrgency, newUrgency)) {
        const recommendation = getRecommendation(result.data);
        showAutoDismissNotification(`Gemini Usage: ${recommendation.message}`, "warning");
      }

      statusBar.refresh();
      DashboardPanel.updateIfOpen(store.getWithFreshCountdowns(), store.getTimeSinceUpdate(), lastFetchError);
    } else {
      consecutiveFailures++;
      lastFetchError = result.error;

      if (result.error.code === "rate-limited") {
        statusBar.applyBackoff();
        // Don't show a popup for rate-limiting; showing cached data is enough.
      } else if (consecutiveFailures >= 2 && !failureNotificationShown) {
        // Only show popup for actionable errors
        failureNotificationShown = true;
        showAutoDismissNotification(
          `Gemini Usage: auto-fetch failed - ${describeProviderError(result.error)}`,
          "warning"
        );
      }

      statusBar.refresh();
      DashboardPanel.updateIfOpen(store.getWithFreshCountdowns(), store.getTimeSinceUpdate(), lastFetchError);
    }
  } finally {
    fetchInFlight = false;
  }
}

/**
 * Evaluate usage against suggestion thresholds and show a one-time VS Code
 * notification the first time each threshold is crossed in a session.
 * Uses an in-memory set so the state resets on every VS Code startup — this
 * guarantees the user sees a notification on launch when usage is already high.
 * Only the highest unnotified threshold fires a notification per evaluation.
 * Metric selection and message wording live in pickTriggerMetric /
 * buildUsageSuggestion (recommendations.ts), shared with the dashboard so the
 * popup and the dashboard suggestion always agree.
 * Returns true if a notification was shown, false otherwise.
 */
async function evaluateAndNotify(data: UsageData): Promise<boolean> {
  const trigger = pickTriggerMetric(data);
  const suggestion = buildUsageSuggestion(data, trigger);

  // Below the moderate threshold: reset within-session tracking.
  if (!suggestion) {
    notifiedThresholds.clear();
    return false;
  }

  // Already notified for this bucket in the current session — nothing to do.
  if (notifiedThresholds.has(suggestion.bucket)) {
    return false;
  }

  // Mark this bucket and every lower one as notified so they never fire
  // individually if usage continues to climb during the same session.
  const t = getThresholdConfig();
  [t.critical, t.high, t.moderate].filter(thresh => trigger.percent >= thresh).forEach(thresh => notifiedThresholds.add(thresh));

  // Reveal the rich warning in its narrow sidebar view (icons + usage ring +
  // stacked recommendations): VS Code notifications render `$(...)` literally and
  // collapse newlines, so the mockup's layout is only achievable in a webview.
  // A single view is reused across threshold crossings, and the notifiedThresholds
  // dedup above means it reveals at most once per bucket per session.
  await warningView?.show(
    suggestion,
    classifyUrgency(trigger.percent),
    { onOpenDashboard: () => vscode.commands.executeCommand(DASHBOARD_COMMAND) },
  );
  return true;
}

const URGENCY_ORDER: Record<UrgencyLevel, number> = {
  low: 0,
  moderate: 1,
  high: 2,
  critical: 3,
};

function urgencyEscalated(previous: UrgencyLevel, current: UrgencyLevel): boolean {
  return URGENCY_ORDER[current] > URGENCY_ORDER[previous];
}
