import * as fs from "fs";
import * as path from "path";
import * as os from "os";
import { execFileSync } from "child_process";
import { ScopedUsageMetric, UsageData, UsageMetric } from "../types";
import { formatResetTime } from "../usageStore";
import {
  UsageProvider,
  ProviderFetchError,
  ProviderFetchErrorCode,
  ProviderFetchResult,
  CredentialResult,
} from "./types";

/* ------------------------------------------------------------------ */
/*  Anthropic account API shapes (Claude-specific; not part of the    */
/*  normalized model)                                                  */
/* ------------------------------------------------------------------ */

/** Shape returned by https://api.anthropic.com/api/oauth/usage */
interface ApiUsageLimit {
  utilization: number;
  resets_at: string;
}

interface ApiExtraUsage {
  is_enabled: boolean;
  monthly_limit: number;
  used_credits: number;
  utilization: number | null;
}

/**
 * One entry of the self-describing `limits` array the usage endpoint returns
 * alongside the older per-window fields. This is the only stable way to read a
 * model-scoped weekly limit: the flat sibling keys that carry the same numbers
 * are rotating internal codenames (`nimbus_quill`, `tangelo`, `juniper_tide`,
 * ...), so binding to one of those would break the moment it is renamed.
 */
interface ApiLimitEntry {
  /** "session", "weekly_all", or "weekly_scoped". Unknown kinds are ignored. */
  kind: string;
  group?: string;
  percent: number;
  resets_at: string | null;
  scope?: {
    model?: { id: string | null; display_name: string | null } | null;
  } | null;
}

/**
 * Every field is optional because the endpoint is undocumented and has already
 * gained and dropped keys between Claude Code releases; each reader below
 * tolerates an absent value rather than assuming the shape.
 */
export interface ApiUsageResponse {
  five_hour?: ApiUsageLimit | null;
  seven_day?: ApiUsageLimit | null;
  seven_day_oauth_apps?: ApiUsageLimit | null;
  seven_day_opus?: ApiUsageLimit | null;
  seven_day_sonnet?: ApiUsageLimit | null;
  seven_day_cowork?: ApiUsageLimit | null;
  iguana_necktie?: unknown;
  extra_usage?: ApiExtraUsage | null;
  /** Absent on older responses; the flat fields above remain the fallback. */
  limits?: ApiLimitEntry[] | null;
}

interface OAuthCredentials {
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
  scopes: string[];
  subscriptionType: string | null;
  rateLimitTier: string | null;
}

interface CredentialsFile {
  claudeAiOauth?: OAuthCredentials;
  organizationUuid?: string;
}

const CREDENTIALS_PATH = path.join(os.homedir(), ".claude", ".credentials.json");
// On macOS, Claude Code stores its OAuth credentials in the login Keychain as a
// generic password, NOT in ~/.claude/.credentials.json. Reading the file alone
// therefore reports "credentials not found" on every Mac. The service name has
// been "Claude Code-credentials" across Claude Code releases; we try the bare
// "Claude Code" too as a defensive fallback in case a build differs.
const KEYCHAIN_SERVICES = ["Claude Code-credentials", "Claude Code"];
const IS_MACOS = process.platform === "darwin";
/** The usage read: the only request this extension sends. */
export const USAGE_API_URL = "https://api.anthropic.com/api/oauth/usage";
const ANTHROPIC_BETA_HEADER = "oauth-2025-04-20";
/**
 * Status for an expired access token. Claude Code owns its credentials: its refresh token is
 * single-use, so only Claude Code renews it. This extension waits and reads again at the next poll.
 */
export const WAITING_FOR_CLAUDE_CODE = "waiting for Claude Code";

class BodyTimeoutError extends Error {}

const SERVER_ERROR_CODES = new Set([500, 502, 503, 504]);
const RETRY_DELAYS_MS = [2_000, 5_000];
/** One budget for the request and for reading its body; a stalled body must not hang a fetch. */
export const REQUEST_TIMEOUT_MS = 30_000;

/**
 * The Claude usage provider: reads the Claude Code OAuth token (file on
 * Linux/Windows, login Keychain on macOS), fetches account usage from the
 * Anthropic OAuth usage endpoint, and maps it onto the normalized
 * {@link UsageData} model. Credential access is read-only: the token is never
 * refreshed and nothing is ever written to the credential file or the Keychain.
 */
export class ClaudeUsageProvider implements UsageProvider {
  readonly id = "claude" as const;
  readonly displayName = "Claude";

  /** Locate and validate the Claude credential without exposing the token. */
  readCredential(): CredentialResult {
    const credentials = this.readCredentials();
    if (!credentials) {
      return { ok: false, reason: "missing" };
    }
    if (this.isTokenExpired(credentials)) {
      return { ok: false, reason: "expired" };
    }
    return { ok: true };
  }

  private fail(code: ProviderFetchErrorCode, extra?: Partial<ProviderFetchError>): ProviderFetchResult {
    return { success: false, error: { code, ...extra } };
  }

  private readCredentials(): OAuthCredentials | null {
    // 1. The credentials file (Linux/Windows, and any macOS setup that still
    //    uses a file). Preferred when present so behavior is unchanged there.
    const fromFile = this.readCredentialsFromFile();
    if (fromFile) {
      return fromFile;
    }
    // 2. macOS Keychain fallback. This is the default location Claude Code uses
    //    on macOS, so without this the extension can never find credentials there.
    if (IS_MACOS) {
      const fromKeychain = this.readCredentialsFromKeychain();
      if (fromKeychain) {
        return fromKeychain;
      }
    }
    return null;
  }

  private parseCredentials(raw: string): OAuthCredentials | null {
    try {
      const parsed: CredentialsFile = JSON.parse(raw);
      if (!parsed.claudeAiOauth?.accessToken) {
        return null;
      }
      return parsed.claudeAiOauth;
    } catch {
      return null;
    }
  }

  private readCredentialsFromFile(): OAuthCredentials | null {
    try {
      if (!fs.existsSync(CREDENTIALS_PATH)) {
        return null;
      }
      return this.parseCredentials(fs.readFileSync(CREDENTIALS_PATH, "utf-8"));
    } catch {
      return null;
    }
  }

  private readCredentialsFromKeychain(): OAuthCredentials | null {
    for (const service of KEYCHAIN_SERVICES) {
      const raw = this.readKeychainItem(service);
      if (!raw) {
        continue;
      }
      const parsed = this.parseCredentials(raw);
      if (parsed) {
        return parsed;
      }
    }
    return null;
  }

  private readKeychainItem(service: string): string | null {
    try {
      // .toString() before .trim() keeps this valid regardless of which
      // execFileSync overload the resolved @types/node selects (string vs Buffer).
      const raw = execFileSync(
        "security",
        ["find-generic-password", "-s", service, "-w"],
        { encoding: "utf8", timeout: 5_000, windowsHide: true }
      )
        .toString()
        .trim();
      return raw || null;
    } catch {
      // No matching Keychain item, or the `security` tool is unavailable.
      return null;
    }
  }

  private isTokenExpired(credentials: OAuthCredentials): boolean {
    return Date.now() >= credentials.expiresAt;
  }

  /** The last decoded usage body, kept only for the opt-in raw save. */
  private lastRawResponse: unknown;

  /**
   * Run exactly the requests a refresh sends and return the decoded usage body
   * unmapped, for the opt-in "Save Raw Usage Response" command.
   */
  async fetchRawUsage(): Promise<{ success: true; raw: unknown } | { success: false; error: ProviderFetchError }> {
    this.lastRawResponse = undefined;
    const result = await this.fetchUsage();
    if (!result.success) {
      return result;
    }
    return { success: true, raw: this.lastRawResponse };
  }

  async fetchUsage(currentModel?: string): Promise<ProviderFetchResult> {
    const credentials = this.readCredentials();
    if (!credentials) {
      return this.fail("no-credentials");
    }

    // An expired token is never refreshed here: no request is sent and nothing is written.
    // Claude Code renews it the next time it runs, and the next poll reads the new one.
    if (this.isTokenExpired(credentials)) {
      return this.fail("token-expired", { statusText: WAITING_FOR_CLAUDE_CODE });
    }

    const headers = {
      Authorization: `Bearer ${credentials.accessToken}`,
      "anthropic-beta": ANTHROPIC_BETA_HEADER,
    };

    let response: Response;
    let release: () => void;
    let abort: () => void;
    try {
      ({ response, release, abort } = await this.fetchWithRetry(USAGE_API_URL, headers));
    } catch {
      return this.fail("network-error");
    }
    try {
      return await this.handleResponse(response, abort, currentModel);
    } finally {
      release();
    }
  }

  private async handleResponse(
    response: Response,
    abort: () => void,
    currentModel: string | undefined,
  ): Promise<ProviderFetchResult> {

    if (!response.ok) {
      if (response.status === 401) {
        return this.fail("token-invalid", {
          statusCode: response.status,
          statusText: response.statusText,
        });
      }
      if (response.status === 429) {
        return this.fail("rate-limited", {
          statusCode: response.status,
          statusText: response.statusText,
          retryAfterSeconds: parseRetryAfter(response.headers?.get?.("retry-after")),
        });
      }
      return this.fail("api-error", {
        statusCode: response.status,
        statusText: response.statusText,
      });
    }

    let apiData: ApiUsageResponse;
    let bodyTimer: ReturnType<typeof setTimeout> | undefined;
    try {
      const timedOut = new Promise<never>((_resolve, reject) => {
        bodyTimer = setTimeout(() => {
          abort();
          reject(new BodyTimeoutError());
        }, REQUEST_TIMEOUT_MS);
      });
      apiData = (await Promise.race([response.json(), timedOut])) as ApiUsageResponse;
    } catch (error) {
      return this.fail(error instanceof BodyTimeoutError ? "timeout" : "parse-error");
    } finally {
      clearTimeout(bodyTimer);
    }
    this.lastRawResponse = apiData;

    return {
      success: true,
      data: this.mapApiResponse(apiData, currentModel ?? "claude-opus-4-6[1m]"),
    };
  }

  /**
   * The abort timer of the returned response stays armed until the caller calls
   * `release`, so it also covers reading the body.
   */
  private async fetchWithRetry(
    url: string,
    headers: Record<string, string>
  ): Promise<{ response: Response; release: () => void; abort: () => void }> {
    let last: { response: Response; release: () => void; abort: () => void } | undefined;

    for (let attempt = 0; attempt <= RETRY_DELAYS_MS.length; attempt++) {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
      const release = (): void => clearTimeout(timeoutId);
      const abort = (): void => controller.abort();
      let response: Response;
      try {
        response = await fetch(url, { method: "GET", headers, signal: controller.signal });
      } catch (error) {
        release();
        throw error;
      }

      if (response.ok || !SERVER_ERROR_CODES.has(response.status)) {
        return { response, release, abort };
      }

      release();
      last = { response, release, abort };

      if (attempt < RETRY_DELAYS_MS.length) {
        await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS_MS[attempt]));
      }
    }

    return last!;
  }

  private mapApiResponse(
    apiData: ApiUsageResponse,
    currentModel: string
  ): UsageData {
    return mapClaudeUsageResponse(apiData, currentModel);
  }
}

/* ------------------------------------------------------------------ */
/*  Response mapping (pure, so it can be unit-tested without a host)   */
/* ------------------------------------------------------------------ */

/** The value shown when a window is absent from the payload entirely. */
function emptyMetric(): UsageMetric {
  return { percent: 0, resetsIn: "N/A", resetsAt: null };
}

/** Normalize one percentage plus its ISO reset timestamp into a UsageMetric. */
function toMetric(
  percent: number | null | undefined,
  resetsAtIso: string | null | undefined
): UsageMetric {
  if (typeof percent !== "number" || !Number.isFinite(percent)) {
    return emptyMetric();
  }
  const parsed = resetsAtIso ? new Date(resetsAtIso).getTime() : Number.NaN;
  const resetsAt = Number.isFinite(parsed) ? parsed : null;
  return {
    percent: Math.round(percent),
    resetsIn: resetsAt != null ? formatResetTime(resetsAt) : "N/A",
    resetsAt,
  };
}

/** The pre-`limits` per-window fields, kept as the fallback path. */
function mapLegacyLimit(limit: ApiUsageLimit | null | undefined): UsageMetric {
  return limit ? toMetric(limit.utilization, limit.resets_at) : emptyMetric();
}

function findLimit(limits: ApiLimitEntry[], kind: string): ApiLimitEntry | undefined {
  return limits.find((entry) => entry != null && entry.kind === kind);
}

/**
 * The first model-scoped weekly limit that carries a usable display name.
 * An entry without one is skipped rather than shown under an invented label:
 * the account page names this bar after the model, so an unnamed bar would be
 * a number with no stated meaning.
 */
function mapScopedWeekly(limits: ApiLimitEntry[]): ScopedUsageMetric | undefined {
  for (const entry of limits) {
    if (entry == null || entry.kind !== "weekly_scoped") {
      continue;
    }
    const label = entry.scope?.model?.display_name?.trim();
    if (!label) {
      continue;
    }
    return { ...toMetric(entry.percent, entry.resets_at), label };
  }
  return undefined;
}

/**
 * Map an account usage payload onto the normalized {@link UsageData} model.
 * Prefers the self-describing `limits` array and falls back to the older flat
 * `five_hour` / `seven_day` fields when a response does not carry it.
 */
export function mapClaudeUsageResponse(
  apiData: ApiUsageResponse,
  currentModel: string
): UsageData {
  const limits = Array.isArray(apiData.limits) ? apiData.limits : [];
  const session = findLimit(limits, "session");
  const weeklyAll = findLimit(limits, "weekly_all");
  const extra = apiData.extra_usage;

  return {
    session: session
      ? toMetric(session.percent, session.resets_at)
      : mapLegacyLimit(apiData.five_hour),
    weeklyAllModels: weeklyAll
      ? toMetric(weeklyAll.percent, weeklyAll.resets_at)
      : mapLegacyLimit(apiData.seven_day),
    weeklyScoped: mapScopedWeekly(limits),
    currentModel,
    lastUpdated: Date.now(),
    dataSource: "api",
    extraUsage: extra
      ? {
          isEnabled: extra.is_enabled,
          monthlyLimit: extra.monthly_limit / 100,
          usedCredits: extra.used_credits / 100,
          utilization: extra.utilization,
        }
      : undefined,
  };
}

/** Retry-After as whole seconds: a number of seconds or an HTTP date; undefined otherwise. */
export function parseRetryAfter(value: string | null | undefined): number | undefined {
  if (!value) {
    return undefined;
  }
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.ceil(seconds);
  }
  const at = Date.parse(value);
  return Number.isNaN(at) ? undefined : Math.max(0, Math.ceil((at - Date.now()) / 1000));
}
