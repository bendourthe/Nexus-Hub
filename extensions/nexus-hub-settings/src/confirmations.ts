import type { GrantKind, GrantProvider } from "./grants";

/**
 * What a person confirmed in the panel, kept until the value changes, so one confirmation is enough across window
 * reloads, new windows and relays that start later. It lives in the editor's secret storage (encrypted by the
 * operating system's key store), never in a file under the hub: a file an agent writes cannot add a confirmation.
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
export interface Confirmed { kind: GrantKind; provider: GrantProvider; value: string; choice: string; at: number }

const shape = (item: unknown): item is Confirmed => {
  if (!item || typeof item !== "object") { return false; }
  const { kind, provider, value, choice, at } = item as Record<string, unknown>;
  if (typeof value !== "string" || typeof choice !== "string" || value.length > 100 || choice.length > 40 || typeof at !== "number" || !Number.isFinite(at)) { return false; }
  return kind === "fast" ? provider === "all" && value === "on" : kind === "approval" && (provider === "claude" || provider === "codex");
};

/** The stored confirmations; anything unreadable counts as none. */
export function parseConfirmed(text: string | undefined): Confirmed[] {
  try {
    const data: unknown = JSON.parse(text ?? "[]");
    return Array.isArray(data) ? data.filter(shape).slice(0, 8) : [];
  } catch { return []; }
}
