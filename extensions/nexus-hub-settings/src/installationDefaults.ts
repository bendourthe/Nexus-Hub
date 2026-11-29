import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { randomUUID } from "node:crypto";
import { readRegularFileSync } from "./safeRead";

/** What the provider's own settings say about Fast mode. Only "on" and "unobservable" change what is seeded. */
export type VendorFast = "on" | "off" | "unobservable";
export interface InitializationResult {
  /** Files this call created. Empty for an upgrade, a partial profile, or an unresolved start. */
  seeded: string[];
  /** Existing files that are not valid JSON objects. They are reported and never rewritten. */
  invalid: string[];
  /** Choices that could not be read reliably, so nothing was written. */
  unresolved: string[];
}

const HUB_FILES = ["preferences.json", "session-defaults.json"] as const;
type FileState = "absent" | "valid" | "invalid";

function classify(file: string): FileState {
  try {
    const value: unknown = JSON.parse(readRegularFileSync(file, {maxBytes: 16384, refuseSymlink: true, refusal: "This preference file is redirected or too large."}));
    return value && typeof value === "object" && !Array.isArray(value) ? "valid" : "invalid";
  } catch (error) { return (error as NodeJS.ErrnoException).code === "ENOENT" ? "absent" : "invalid"; }
}

function readVendorFile(file: string): string | undefined {
  try { return readRegularFileSync(file, {maxBytes: 1_000_000, refusal: "The provider settings file is not a small regular file."}); }
  catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") { return undefined; } throw error; }
}

/**
 * Read-only. Claude Code stores `fastMode` in its user settings. Codex stores a top-level `service_tier`
 * of "fast" or "priority" in config.toml (the same two tier ids its composer adapter recognizes).
 * A missing file is no explicit choice; a file that cannot be read or parsed cannot be trusted.
 */
export function vendorFastState(env: NodeJS.ProcessEnv, home: string): VendorFast {
  const dir = (name: string, fallback: string): string => env[name]?.trim() || path.join(home, fallback);
  let on = false;
  try {
    const claude = readVendorFile(path.join(dir("CLAUDE_CONFIG_DIR", ".claude"), "settings.json"));
    if (claude !== undefined) {
      const data: unknown = JSON.parse(claude);
      if (!data || typeof data !== "object" || Array.isArray(data)) { return "unobservable"; }
      on ||= (data as Record<string, unknown>).fastMode === true;
    }
    const codex = readVendorFile(path.join(dir("CODEX_HOME", ".codex"), "config.toml"));
    for (const line of codex?.split(/\r?\n/) ?? []) {
      if (/^\s*\[/.test(line)) { break; }
      const tier = /^\s*service_tier\s*=\s*["']([^"']*)["']/.exec(line);
      if (tier) { on ||= ["fast", "priority"].includes(tier[1]!.toLowerCase()); }
    }
  } catch { return "unobservable"; }
  return on ? "on" : "off";
}

function createExclusive(file: string, value: unknown): boolean {
  try { fs.writeFileSync(file, JSON.stringify(value, null, 2) + "\n", {flag: "wx"}); return true; }
  catch (error) { if ((error as NodeJS.ErrnoException).code === "EEXIST") { return false; } throw error; }
}

/**
 * A factory-clean profile has neither Hub file and no explicit provider Fast choice. Only then are
 * Medium effort, Fast off and Codex tabs on written, each with exclusive creation so a concurrent
 * editor or a user edit always wins. Any existing file, valid or not, makes the profile an upgrade or a
 * partial profile: nothing is written, malformed data is reported, and Fast follows the provider's own
 * setting. Provider preferences are never written here.
 */
export function initializeInstallationDefaults(hub: string, vendorFast: () => VendorFast = () => vendorFastState(process.env, os.homedir())): InitializationResult {
  const result: InitializationResult = {seeded: [], invalid: [], unresolved: []};
  fs.mkdirSync(hub, {recursive: true});
  const states = HUB_FILES.map(name => classify(path.join(hub, name)));
  HUB_FILES.forEach((name, index) => { if (states[index] === "invalid") { result.invalid.push(name); } });
  if (states.some(state => state !== "absent")) { return result; }
  const fast = vendorFast();
  if (fast === "unobservable") { result.unresolved.push("Fast mode"); return result; }
  const session: Record<string, unknown> = fast === "off" ? {fastMode: false, fastRevision: randomUUID(), codexTabs: true} : {codexTabs: true};
  if (createExclusive(path.join(hub, "preferences.json"), {default_effort: "medium"})) { result.seeded.push("preferences.json"); }
  if (createExclusive(path.join(hub, "session-defaults.json"), session)) { result.seeded.push("session-defaults.json"); }
  return result;
}
