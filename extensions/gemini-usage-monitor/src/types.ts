import * as vscode from "vscode";

export type UrgencyLevel = "low" | "moderate" | "high" | "critical";

export interface UsageMetric {
  percent: number;
  resetsIn: string;
  resetsAt: number | null;
}

/**
 * Sentinel percent marking a rate-limit window the account does NOT expose (e.g.
 * a bucket Antigravity reports as disabled, or a group with no 5-hour "session"
 * window). Kept negative so the urgency / trigger math treats it as the lowest
 * possible value and never inflates a warning or surfaces a fake 0% window; the
 * display surfaces (status bar, tooltip, dashboard) hide untracked windows via
 * {@link isTracked}.
 */
export const UNTRACKED_PERCENT = -1;

/** A window the account does not expose. See {@link UNTRACKED_PERCENT}. */
export const UNTRACKED_METRIC: UsageMetric = {
  percent: UNTRACKED_PERCENT,
  resetsIn: "N/A",
  resetsAt: null,
};

/** True when a window is actually exposed by the account (not the untracked sentinel). */
export function isTracked(metric: UsageMetric | undefined): boolean {
  return metric != null && metric.percent >= 0;
}

/**
 * A window from an Antigravity model group other than the headline Gemini group
 * (e.g. "Claude and GPT Models: Weekly"). Rendered as a dashboard and tooltip row.
 */
export interface UsageMetricRow {
  label: string;
  percent: number;
  resetsIn: string;
  resetsAt: number | null;
}

export type DataSource = "api" | "manual";

export interface UsageData {
  session: UsageMetric;
  weeklyAllModels: UsageMetric;
  /** The headline Antigravity model group, e.g. "Gemini Models". */
  currentModel: string;
  lastUpdated: number;
  dataSource?: DataSource;
  /** The Antigravity plan label (e.g. "Google AI Pro"). */
  planLabel?: string;
  /** Windows of the other model groups, rendered as additional dashboard and tooltip rows. */
  additionalLimits?: UsageMetricRow[];
}

export interface Recommendation {
  urgency: UrgencyLevel;
  message: string;
  /** Another Antigravity model group that still has quota, or null when none has. */
  suggestedModel: string | null;
  tips: string[];
}

export interface StatusBarState {
  sessionPercent: number;
  weeklyPercent: number;
  urgency: UrgencyLevel;
  tooltip: string;
}

/** Upper boundary for each level. At or above this value, you enter the next level. */
export const URGENCY_THRESHOLDS = {
  /** At or above 50% → moderate */
  moderate: 50,
  /** At or above 75% → high */
  high: 75,
  /** At or above 95% → critical */
  critical: 95,
} as const;

/** Default notification timeout (seconds) before a threshold popup auto-dismisses. */
export const DEFAULT_NOTIFICATION_TIMEOUT_SECONDS = 12;

/**
 * Status bar color for a given urgency level.
 * Either a CSS hex color string (e.g. "#cca700") or "none" to disable highlighting.
 */
export type ColorOption = string;

/** Which usage metric the urgency thresholds are evaluated against. */
/** "highest" watches the Gemini group only; "highestAll" watches every model group. */
export type ThresholdMetric = "highest" | "highestAll" | "session" | "weekly";

/** Default hex colors matching the badge colors in the settings panel. */
export const DEFAULT_URGENCY_COLORS = {
  moderate: "#cca700",
  high:     "#f0643c",
  critical: "#e05555",
} as const;

/**
 * Maps each urgency level to the VS Code standard ThemeColor ID used as the
 * status bar item background.
 * IMPORTANT: VS Code's allowlist for StatusBarItem.backgroundColor contains only two IDs:
 *   "statusBarItem.warningBackground" and "statusBarItem.errorBackground".
 * Both "moderate" and "high" share warningBackground; the correct hex is written
 * dynamically by syncActiveColorToWorkbench() so each level still shows its own color.
 */
export const WORKBENCH_COLOR_KEYS = {
  moderate: "statusBarItem.warningBackground",
  high:     "statusBarItem.warningBackground",  // same key; hex updated per active urgency
  critical: "statusBarItem.errorBackground",
} as const;

export interface ThresholdConfig {
  moderate: number;
  high: number;
  critical: number;
}

export interface ColorConfig {
  moderate: ColorOption;
  high: ColorOption;
  critical: ColorOption;
}

/** A stored color: exactly `#rrggbb`. Anything else falls back to the default. */
export const HEX_COLOR = /^#[0-9a-fA-F]{6}$/;

/** A threshold as stored, or `fallback` unless it is a finite number from 1 to 99. */
export function validThreshold(raw: unknown, fallback: number): number {
  return typeof raw === "number" && Number.isFinite(raw) && raw >= 1 && raw <= 99 ? raw : fallback;
}

/** Read threshold settings from VS Code configuration, falling back to hardcoded defaults. */
export function getThresholdConfig(): ThresholdConfig {
  const c = vscode.workspace.getConfiguration("geminiUsage");
  return {
    moderate: validThreshold(c.get<unknown>("thresholds.moderate"), URGENCY_THRESHOLDS.moderate),
    high:     validThreshold(c.get<unknown>("thresholds.high"),     URGENCY_THRESHOLDS.high),
    critical: validThreshold(c.get<unknown>("thresholds.critical"), URGENCY_THRESHOLDS.critical),
  };
}

/** The refresh interval in minutes, clamped to the documented 1 to 120 (10 when unusable), so 0 cannot spin. */
export function getRefreshIntervalMinutes(): number {
  const raw = vscode.workspace.getConfiguration("geminiUsage").get<unknown>("refreshInterval");
  if (typeof raw !== "number" || !Number.isFinite(raw)) {
    return 10;
  }
  return Math.min(120, Math.max(1, raw));
}

/**
 * Migrate old enum values ("warning", "error") stored by previous versions to hex.
 * Returns the hex string, or "none" as-is, falling back to the provided default.
 */
function migrateColorValue(raw: unknown, defaultHex: string): string {
  // A workspace or a hand edit can store anything; only "none" and #rrggbb pass.
  return typeof raw === "string" && (raw === "none" || HEX_COLOR.test(raw)) ? raw : defaultHex;
}

/** Read color settings from VS Code configuration, migrating legacy enum values. */
export function getColorConfig(): ColorConfig {
  const c = vscode.workspace.getConfiguration("geminiUsage");
  return {
    moderate: migrateColorValue(c.get<unknown>("colors.moderate"), DEFAULT_URGENCY_COLORS.moderate),
    high:     migrateColorValue(c.get<unknown>("colors.high"),     DEFAULT_URGENCY_COLORS.high),
    critical: migrateColorValue(c.get<unknown>("colors.critical"), DEFAULT_URGENCY_COLORS.critical),
  };
}

/** Read which usage metric the thresholds should be evaluated against. */
export function getThresholdMetric(): ThresholdMetric {
  const raw = vscode.workspace
    .getConfiguration("geminiUsage")
    .get<string>("thresholdMetric", "highest");
  return raw === "session" || raw === "weekly" || raw === "highestAll" ? raw : "highest";
}

/**
 * Read the notification auto-dismiss timeout (in milliseconds), clamped to the
 * range advertised in package.json so a corrupt user setting never produces a
 * popup that stays on screen forever or one that disappears before it can be read.
 */
export function getNotificationTimeoutMs(): number {
  const seconds = vscode.workspace
    .getConfiguration("geminiUsage")
    .get<number>("notificationTimeoutSeconds", DEFAULT_NOTIFICATION_TIMEOUT_SECONDS);
  const clamped = Math.max(3, Math.min(60, seconds));
  return clamped * 1000;
}

/**
 * Write user-chosen hex colors into workbench.colorCustomizations for the three
 * standard VS Code status bar ThemeColor IDs, so they take effect immediately.
 * Only writes entries whose value has actually changed; removes entries for "none".
 * Old contributed-color entries (geminiUsageMonitor.*) from a previous build are
 * cleaned up automatically.
 */
export async function syncColorsToWorkbench(colors: ColorConfig): Promise<void> {
  const hexRegex = /^#[0-9a-fA-F]{6}$/i;
  const wbConfig = vscode.workspace.getConfiguration("workbench");
  const existing: Record<string, string> = {
    ...(wbConfig.get<Record<string, string>>("colorCustomizations") ?? {}),
  };

  let changed = false;

  // Remove any stale keys from the previous contributed-color implementation
  for (const stale of [
    "geminiUsageMonitor.moderateBackground",
    "geminiUsageMonitor.highBackground",
    "geminiUsageMonitor.criticalBackground",
  ]) {
    if (stale in existing) { delete existing[stale]; changed = true; }
  }

  const levels: Array<keyof typeof WORKBENCH_COLOR_KEYS> = ["moderate", "high", "critical"];
  for (const level of levels) {
    const key = WORKBENCH_COLOR_KEYS[level];
    const hex = colors[level];
    if (hex === "none") {
      if (key in existing) { delete existing[key]; changed = true; }
    } else if (hexRegex.test(hex) && existing[key] !== hex) {
      existing[key] = hex;
      changed = true;
    }
    // Non-hex legacy values ("warning"/"error") are already migrated by getColorConfig();
    // no workbench write needed for them — the theme's default colors will show.
  }

  if (changed) {
    await wbConfig.update(
      "colorCustomizations",
      existing,
      vscode.ConfigurationTarget.Global
    );
  }
}

/**
 * Called on every status bar update to ensure the warningBackground hex reflects the
 * current urgency level. Moderate and high both use statusBarItem.warningBackground,
 * so we swap the hex value whenever urgency toggles between those two levels. Low and
 * critical do not use warningBackground and must not overwrite a color another usage
 * monitor is actively displaying. Critical uses statusBarItem.errorBackground instead.
 */
export async function syncActiveColorToWorkbench(urgency: UrgencyLevel, colors: ColorConfig): Promise<void> {
  if (urgency !== "moderate" && urgency !== "high") {
    return;
  }

  const hexRegex = /^#[0-9a-fA-F]{6}$/i;
  const wbConfig = vscode.workspace.getConfiguration("workbench");
  const existing: Record<string, string> = {
    ...(wbConfig.get<Record<string, string>>("colorCustomizations") ?? {}),
  };

  const warnKey = "statusBarItem.warningBackground";
  let changed = false;
  const hex = colors[urgency];
  if (hex === "none") {
    if (warnKey in existing) { delete existing[warnKey]; changed = true; }
  } else if (hexRegex.test(hex) && existing[warnKey] !== hex) {
    existing[warnKey] = hex;
    changed = true;
  }

  if (changed) {
    await wbConfig.update("colorCustomizations", existing, vscode.ConfigurationTarget.Global);
  }
}

/* ------------------------------------------------------------------ */
/*  Suggestion state                                                   */
/* ------------------------------------------------------------------ */

/**
 * Persisted state tracking which threshold notifications have already been
 * shown to the user in the current usage cycle.
 */
export interface SuggestionState {
  /** Thresholds (50, 75, 90) for which a VS Code notification has been shown. */
  notifiedThresholds: number[];
}

export const DEFAULT_SUGGESTION_STATE: SuggestionState = {
  notifiedThresholds: [],
};
