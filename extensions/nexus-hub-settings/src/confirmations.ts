import { MAX_CLOCK_AHEAD_MS, isChatList, type GrantKind, type GrantProvider } from "./grants";

/**
 * What a person confirmed in the panel, kept until the value changes, so one confirmation is enough across window
 * reloads, new windows and relays that start later. It lives in the editor's secret storage, not in a file under the
 * hub, so writing a hub file adds no confirmation. That storage is NOT a barrier against another process of the same
 * operating-system user: such a process can decrypt it or drive the editor, and nothing here claims to stop it.
 * A record only says which exact value may be signed again; the relay still accepts nothing but a signed, short grant.
 */
export const CONFIRMATIONS_KEY = "nexusHub.confirmedLive.v1";

export interface SecretStore {
  get(key: string): PromiseLike<string | undefined>;
  store(key: string, value: string): PromiseLike<void>;
  delete(key: string): PromiseLike<void>;
  onDidChange?(listener: (event: { key: string }) => unknown): { dispose(): unknown };
}
/** `at` is when the person confirmed: every later signature carries it, so a later stricter choice wins. */
export interface Confirmed { kind: GrantKind; provider: GrantProvider; value: string; choice: string; at: number; except?: string[] }

const shape = (item: unknown): item is Confirmed => {
  if (!item || typeof item !== "object") { return false; }
  const { kind, provider, value, choice, at, except } = item as Record<string, unknown>;
  if (except !== undefined && !isChatList(except)) { return false; }
  // Manual is the strictest mode: it needs no grant, and an earlier build's stored one is dropped.
  if (kind === "approval" && choice === "manual") { return false; }
  if (typeof value !== "string" || typeof choice !== "string" || value.length > 100 || choice.length > 40 || typeof at !== "number" || !Number.isFinite(at)) { return false; }
  return kind === "fast" ? provider === "all" && value === "on" : kind === "approval" && (provider === "claude" || provider === "codex");
};

/** The stored confirmations; anything unreadable, or dated more than a minute ahead, counts as none. */
export function parseConfirmed(text: string | undefined, now: number = Date.now()): Confirmed[] {
  try {
    const data: unknown = JSON.parse(text ?? "[]");
    return Array.isArray(data) ? data.filter(shape).filter((item) => item.at <= now + MAX_CLOCK_AHEAD_MS).slice(0, 8) : [];
  } catch { return []; }
}
