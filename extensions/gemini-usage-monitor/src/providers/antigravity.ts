import * as vscode from "vscode";
import { UsageMetric, UsageMetricRow, UNTRACKED_METRIC, isTracked } from "../types";
import { formatResetTime } from "../usageStore";
import { UsageProvider, UsageModel, ProviderFetchError, ProviderFetchErrorCode, ProviderFetchResult } from "./types";
import {
  ANTIGRAVITY_EXTENSION_ID,
  QUOTA_SUMMARY_METHOD,
  USER_STATUS_METHOD,
  ServerEndpoint,
  discoverEndpoint,
  isAntigravityHost,
  postRpc,
  readServerCa,
} from "./languageServer";

/* ------------------------------------------------------------------ */
/*  RetrieveUserQuotaSummary mapping                                   */
/*                                                                     */
/*  Shape recorded from a live Antigravity IDE 2.5.5 response          */
/*  (2026-10-14): response.groups[] of { displayName, description,     */
/*  buckets[] }, each bucket { window: "weekly" | "5h", displayName,   */
/*  remainingFraction (0..1, omitted when exhausted), resetTime (ISO), */
/*  disabled? }. Antigravity shows REMAINING; every Nexus-Hub monitor  */
/*  shows USED, so the fraction is inverted here.                      */
/* ------------------------------------------------------------------ */

function asRecord(value: unknown): Record<string, unknown> | null {
  return value != null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function str(value: unknown): string | undefined {
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

/** Which window a bucket measures, by its `window` id first and its label second. */
export function bucketWindow(bucket: Record<string, unknown>): "session" | "weekly" | null {
  const id = (str(bucket.window) ?? "").toLowerCase();
  if (id === "5h" || id.includes("hour")) {
    return "session";
  }
  if (id.includes("week")) {
    return "weekly";
  }
  const label = (str(bucket.displayName) ?? "").toLowerCase();
  if (/five.?hour|5.?h/.test(label)) {
    return "session";
  }
  return /week/.test(label) ? "weekly" : null;
}

/**
 * Convert one bucket into a USED-percent metric. A disabled bucket is untracked
 * (the panel hides its figure). A missing `remainingFraction` is read as 0
 * remaining, which is how Antigravity's own panel renders it ("0%").
 */
export function readBucket(bucket: Record<string, unknown>): UsageMetric {
  if (bucket.disabled === true) {
    return UNTRACKED_METRIC;
  }
  const raw = bucket.remainingFraction;
  const remaining = typeof raw === "number" && Number.isFinite(raw) ? Math.min(1, Math.max(0, raw)) : 0;
  const parsed = typeof bucket.resetTime === "string" ? Date.parse(bucket.resetTime) : NaN;
  const resetsAt = Number.isNaN(parsed) ? null : parsed;
  return {
    percent: Math.round((1 - remaining) * 100),
    resetsIn: resetsAt != null ? formatResetTime(resetsAt) : "N/A",
    resetsAt,
  };
}

interface QuotaGroup {
  name: string;
  session: UsageMetric;
  weekly: UsageMetric;
  /** Buckets whose window could not be classified, kept under their own label. */
  other: UsageMetricRow[];
}

function hasFraction(bucket: Record<string, unknown>): boolean {
  return typeof bucket.remainingFraction === "number" && Number.isFinite(bucket.remainingFraction);
}

function readGroup(rec: Record<string, unknown>, buckets: unknown[]): QuotaGroup {
  const group: QuotaGroup = { name: str(rec.displayName) ?? "Models", session: UNTRACKED_METRIC, weekly: UNTRACKED_METRIC, other: [] };
  let sessionServed = false;
  for (const b of buckets) {
    const bucket = asRecord(b);
    if (!bucket) {
      continue;
    }
    const which = bucketWindow(bucket);
    if (which) {
      group[which] = readBucket(bucket);
      if (which === "session") {
        sessionServed = hasFraction(bucket);
      }
      continue;
    }
    const label = str(bucket.displayName);
    if (label && bucket.disabled !== true && hasFraction(bucket)) {
      group.other.push({ label, ...readBucket(bucket) });
    }
  }
  // Antigravity leaves the five-hour figure blank while the weekly limit is spent
  // ("the 5-hour limit does not currently apply"); that is not 100% used.
  if (!sessionServed && isTracked(group.session) && isTracked(group.weekly) && group.weekly.percent >= 100) {
    group.session = UNTRACKED_METRIC;
  }
  return group;
}

function readGroups(summary: unknown): QuotaGroup[] {
  const root = asRecord(summary);
  const response = asRecord(root?.response) ?? root;
  const groups = response?.groups;
  if (!Array.isArray(groups)) {
    return [];
  }
  const out: QuotaGroup[] = [];
  for (const g of groups) {
    const rec = asRecord(g);
    if (!rec || !Array.isArray(rec.buckets)) {
      continue;
    }
    const group = readGroup(rec, rec.buckets);
    if (isTracked(group.session) || isTracked(group.weekly) || group.other.length > 0) {
      out.push(group);
    }
  }
  return out;
}

/**
 * The headline group: the panel's own "Gemini Models" first, so a narrower
 * group such as "Gemini 4 Argon" never takes over the status bar by order alone.
 */
export function pickPrimaryGroup<T extends { name: string; session: UsageMetric; weekly: UsageMetric }>(groups: T[]): T {
  return (
    groups.find((g) => /^gemini models$/i.test(g.name.trim())) ??
    groups.find((g) => /gemini/i.test(g.name) && isTracked(g.session) && isTracked(g.weekly)) ??
    groups.find((g) => /gemini/i.test(g.name)) ??
    groups[0]
  );
}

/** "Claude and GPT models" -> "Claude and GPT Models", matching the panel's own "Gemini Models". */
function titleGroup(name: string): string {
  return name.replace(/\bmodels\b/, "Models");
}

/** Read the plan label ("Google AI Pro") from a GetUserStatus response, if present. */
export function readPlanLabel(userStatus: unknown): string | undefined {
  const status = asRecord(asRecord(userStatus)?.userStatus);
  return str(asRecord(status?.userTier)?.description);
}

/**
 * Map a quota summary (and optional user status) onto the shared usage model.
 * The Gemini group becomes the headline session/weekly pair; every other group
 * becomes extra rows, which the alert logic also evaluates. Returns null when no
 * group carries a usable window.
 */
export function mapQuotaSummary(summary: unknown, userStatus?: unknown, now = Date.now()): UsageModel | null {
  const groups = readGroups(summary);
  if (groups.length === 0) {
    return null;
  }
  const primary = pickPrimaryGroup(groups);
  const additionalLimits: UsageMetricRow[] = [];
  // Gemini groups first, so every Gemini limit sits directly under the headline
  // Gemini pair and the other groups (Claude and GPT) follow. The sort is stable,
  // so each block keeps the order Antigravity lists it in.
  const isGemini = (g: QuotaGroup): number => (/gemini/i.test(g.name) ? 0 : 1);
  const ordered = [...groups].sort((a, b) => isGemini(a) - isGemini(b));
  for (const g of ordered) {
    const name = titleGroup(g.name);
    if (g !== primary) {
      if (isTracked(g.session)) {
        additionalLimits.push({ label: `${name}: Current Session`, ...g.session });
      }
      if (isTracked(g.weekly)) {
        additionalLimits.push({ label: `${name}: Weekly`, ...g.weekly });
      }
    }
    for (const row of g.other) {
      additionalLimits.push({ ...row, label: `${name}: ${row.label}` });
    }
  }
  const planLabel = readPlanLabel(userStatus) ?? "Antigravity";
  return {
    session: primary.session,
    weeklyAllModels: primary.weekly,
    currentModel: titleGroup(primary.name),
    lastUpdated: now,
    dataSource: "api",
    planLabel,
    ...(additionalLimits.length > 0 ? { additionalLimits } : {}),
  };
}

type RawUsageResult =
  | { success: true; raw: { summary: unknown; userStatus: unknown } }
  | { success: false; error: ProviderFetchError };

/** How long to wait for the Antigravity extension to activate before reading its exports. */
export const ACTIVATE_WAIT_MS = 8_000;

/** Returned in place of the exports when the extension is installed but its exports cannot be read. */
export interface HostApiNotReady {
  readonly notReady: "not-active" | "failed" | "timeout";
}

export function isHostApiNotReady(value: unknown): value is HostApiNotReady {
  return value != null && typeof value === "object" && typeof (value as { notReady?: unknown }).notReady === "string";
}

/**
 * The exports of `google.google-antigravity`: undefined when it is not installed, a {@link HostApiNotReady} when it
 * is installed but its exports cannot be read. The exports hold the loopback port and CSRF token of its own backend;
 * they stay in memory only. Outside the Antigravity IDE the monitor never calls `activate()`, because that would
 * start the extension's backend, which the monitor does not start; it reads the exports only once the extension is
 * already active. Inside the IDE it activates the built-in extension and waits up to `wait` milliseconds.
 */
export async function antigravityExports(wait: number = ACTIVATE_WAIT_MS, appRoot?: string): Promise<unknown> {
  const ext = vscode.extensions.getExtension(ANTIGRAVITY_EXTENSION_ID);
  if (!ext) {
    return undefined;
  }
  if (!ext.isActive) {
    if (!isAntigravityHost(appRoot ?? vscode.env.appRoot)) {
      return { notReady: "not-active" } satisfies HostApiNotReady;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      await Promise.race([ext.activate(), new Promise<never>((_resolve, reject) => { timer = setTimeout(() => reject(new Error("timeout")), wait); })]);
    } catch (error) {
      return { notReady: error instanceof Error && error.message === "timeout" ? "timeout" : "failed" } satisfies HostApiNotReady;
    } finally {
      if (timer) { clearTimeout(timer); }
    }
  }
  return ext.isActive ? ext.exports : ({ notReady: "not-active" } satisfies HostApiNotReady);
}

/**
 * The Antigravity usage provider: asks the running Antigravity language server,
 * over loopback, for the same quota summary its Models & Usage panel shows. The
 * discovered endpoint is cached and rediscovered after any failure (the server
 * picks new random ports when it restarts). Fail-soft: never throws.
 */
export class AntigravityUsageProvider implements UsageProvider {
  readonly id = "antigravity" as const;
  readonly displayName = "Antigravity";
  private endpoint: ServerEndpoint | undefined;
  /** The one request in flight: two overlapping refreshes share it instead of sending two. */
  private pending: Promise<RawUsageResult> | undefined;
  /** Whether the request in flight asked the server to re-read Google's quota service. */
  private pendingForced = false;
  /** A forced refresh waiting for the request in flight, shared by every forced caller that arrives meanwhile. */
  private queued: Promise<RawUsageResult> | undefined;

  constructor(
    private readonly appRoot: string = vscode.env.appRoot,
    /** The Antigravity extension's exports, activating it first when needed; read on every discovery. */
    private readonly hostApi: () => unknown = () => antigravityExports(),
  ) {}

  /** Forget the cached endpoint so the next fetch discovers it again (an extension was installed, removed or restarted). */
  resetEndpoint(): void {
    this.endpoint = undefined;
  }

  private fail(code: ProviderFetchErrorCode, extra?: Partial<ProviderFetchError>): { success: false; error: ProviderFetchError } {
    return { success: false, error: { code, ...extra } };
  }

  async fetchUsage(forceRefresh = false): Promise<ProviderFetchResult> {
    const raw = await this.fetchRawUsage(forceRefresh);
    if (!raw.success) {
      return raw;
    }
    const model = mapQuotaSummary(raw.raw.summary, raw.raw.userStatus);
    return model ? { success: true, data: model } : this.fail("usage-unavailable");
  }

  /**
   * The quota summary plus the user status, unmapped. Shared by {@link fetchUsage}
   * and the opt-in "Save Raw Usage Response" command so both send the same calls.
   * `forceRefresh` asks the server to re-read Google's quota service, exactly as
   * the refresh arrow in Antigravity's own panel does.
   */
  fetchRawUsage(forceRefresh = false): Promise<RawUsageResult> {
    const running = this.pending;
    // A forced refresh is never answered from a request that did not force one: it waits for that one, then asks again.
    if (running && (this.pendingForced || !forceRefresh)) {
      return running;
    }
    if (this.queued && forceRefresh) {
      return this.queued;
    }
    const start = (): Promise<RawUsageResult> => {
      this.queued = undefined;
      const request: Promise<RawUsageResult> = this.fetchOnce(forceRefresh).finally(() => {
        if (this.pending === request) {
          this.pending = undefined;
          this.pendingForced = false;
        }
      });
      this.pending = request;
      this.pendingForced = forceRefresh;
      return request;
    };
    if (running) {
      this.queued = running.then(start, start);
      return this.queued;
    }
    return start();
  }

  private async fetchOnce(forceRefresh: boolean): Promise<RawUsageResult> {
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!this.endpoint) {
        const api = await this.hostApi();
        const notReady = isHostApiNotReady(api);
        const found = await discoverEndpoint(this.appRoot, notReady ? undefined : api);
        if (!found.ok) {
          // Outside the Antigravity IDE an installed but idle extension is a different problem from a missing one.
          return this.fail(notReady && found.reason === "not-antigravity" ? "extension-not-ready" : found.reason);
        }
        this.endpoint = found.endpoint;
      }
      const ca = this.endpoint.scheme === "https" ? readServerCa(this.appRoot) : undefined;
      const summary = await postRpc(this.endpoint, QUOTA_SUMMARY_METHOD, { forceRefresh }, ca);
      if (summary?.status === 200 && summary.body != null) {
        const status = await postRpc(this.endpoint, USER_STATUS_METHOD, {}, ca);
        return { success: true, raw: { summary: summary.body, userStatus: status?.status === 200 ? status.body : undefined } };
      }
      // The server restarted (new port/token) or rejected the call: rediscover once.
      this.endpoint = undefined;
      if (summary && summary.status !== 200 && attempt === 1) {
        return this.fail("api-error", { statusCode: summary.status });
      }
    }
    return this.fail("server-unreachable");
  }
}
