import * as fs from "node:fs";
import * as path from "node:path";
import * as vscode from "vscode";
import { HOSTS, couldNotCheck, markStale, resolveFeatureStates, type BuildFacts, type ExtensionFacts, type FeatureInputs, type FeatureStates, type Host } from "./featureState";
import type { LiveEffortSummary } from "./liveEffort";
import type { ShowRecord } from "./types";
import type { UiEffortSummary } from "./vendorUi";
import { alertProvidersForEditor } from "./usageAlerts";

/** The host descriptor shipped in the extension (`hosts.json`): ids, commands and keys, read by this probe and by `scripts/hub-probe.js`. */
export interface HostDescriptor { extension: string | null; commands: string[]; keys: string[]; customEditor: string | null; webviewTypeSuffix?: string }
export type HostDescriptors = Record<Host, HostDescriptor>;

export function loadHostDescriptors(root?: string): HostDescriptors {
  let hosts: Partial<HostDescriptors> = {};
  try {
    const parsed: unknown = JSON.parse(fs.readFileSync(path.join(root || path.join(__dirname, ".."), "hosts.json"), "utf8"));
    hosts = (parsed as { hosts?: Partial<HostDescriptors> }).hosts ?? {};
  } catch { /* A missing descriptor leaves every host without an id, so each reads "could not check" or not installed. */ }
  return Object.fromEntries(HOSTS.map((host) => [host, hosts[host] ?? { extension: null, commands: [], keys: [], customEditor: null }])) as HostDescriptors;
}

const RELAY_LABEL = { claude: "Claude Code", codex: "Codex" } as const;
/** The relay reaches a provider only when its extension is installed, its launch setting was installed and it is not reported missing; its sessions are counted by provider. */
export function relayFacts(provider: "claude" | "codex", summary: LiveEffortSummary, extension: ExtensionFacts | null | undefined): { installed: boolean; connected: number } {
  const installed = !!extension && !summary.failed?.includes(provider) && !summary.missing?.includes(RELAY_LABEL[provider]);
  const connected = summary.byProvider?.[provider] ?? summary.sessions?.filter((row) => row.provider === provider).length ?? 0;
  return { installed, connected: installed ? connected : 0 };
}
export interface ProbeContext { show: readonly ShowRecord[]; liveEffort?: LiveEffortSummary; uiEffort?: UiEffortSummary; codexTabs?: boolean }
export const REPROBE_DELAY_MS = 1500;
export const REPROBE_INTERVAL_MS = 10 * 60 * 1000;
export const PROBE_TIMEOUT_MS = 5000;

interface Manifest { version?: unknown; contributes?: { configuration?: unknown; commands?: unknown; customEditors?: unknown } }
function extensionFacts(id: string): ExtensionFacts | null {
  const extension = vscode.extensions.getExtension(id) as { packageJSON?: Manifest } | undefined;
  if (!extension) { return null; }
  const manifest = extension.packageJSON ?? {};
  const keys: string[] = [];
  const configuration = manifest.contributes?.configuration;
  for (const block of Array.isArray(configuration) ? configuration : configuration ? [configuration] : []) {
    const properties = (block as { properties?: unknown }).properties;
    if (properties && typeof properties === "object") { keys.push(...Object.keys(properties)); }
  }
  const commands = Array.isArray(manifest.contributes?.commands) ? (manifest.contributes.commands as { command?: unknown }[]).map((entry) => entry.command).filter((command): command is string => typeof command === "string") : [];
  const editors = Array.isArray(manifest.contributes?.customEditors) ? (manifest.contributes.customEditors as { viewType?: unknown }[]).map((entry) => entry.viewType).filter((type): type is string => typeof type === "string") : [];
  return { id, version: typeof manifest.version === "string" ? manifest.version : "unknown", keys, commands, editors };
}

/**
 * Collects what the running editor offers and keeps the last good answer. A probe that throws or is slow keeps the
 * previous states, marked stale; overlapping refreshes are serialized and the newest sequence number wins.
 */
export class FeatureProbe {
  /** Before the first good answer every control reads "could not check", never as if the editor offered nothing. */
  private states: FeatureStates = couldNotCheck();
  private chain: Promise<unknown> = Promise.resolve();
  private seq = 0;
  private applied = 0;
  private everGood = false;
  constructor(private readonly descriptors: HostDescriptors, private readonly log: (line: string) => void = () => undefined, private readonly timeoutMs = PROBE_TIMEOUT_MS) {}

  current(): FeatureStates { return this.states; }

  refresh(context: ProbeContext): Promise<FeatureStates> {
    const seq = ++this.seq;
    const run = this.chain.then(() => this.run(seq, context));
    this.chain = run.catch(() => undefined);
    return run;
  }

  private async run(seq: number, context: ProbeContext): Promise<FeatureStates> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const inputs = await Promise.race([this.collect(context), new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error("the editor did not answer in time")), this.timeoutMs); timer.unref?.(); })]);
      if (seq > this.applied) { this.applied = seq; this.states = resolveFeatureStates(inputs); this.everGood = true; }
    } catch (error) {
      this.log(`Feature probe kept the last result: ${error instanceof Error ? error.message : "unknown error"}`);
      if (this.everGood) { this.states = markStale(this.states); }
    } finally { clearTimeout(timer); }
    return this.states;
  }

  private async collect(context: ProbeContext): Promise<FeatureInputs> {
    const commands = await vscode.commands.getCommands(true);
    const extensions: Partial<Record<Host, ExtensionFacts | null>> = {};
    for (const host of HOSTS) { const id = this.descriptors[host].extension; extensions[host] = id ? extensionFacts(id) : null; }
    const builds: Partial<Record<"claude" | "codex" | "cursor", BuildFacts>> = {};
    for (const [vendor, status] of Object.entries(context.uiEffort?.builds ?? {})) { if (status) { builds[vendor as "claude" | "codex" | "cursor"] = { version: status.version, exact: status.exact, menu: status.menu }; } }
    const relay = context.liveEffort ? { claude: relayFacts("claude", context.liveEffort, extensions.claude), codex: relayFacts("codex", context.liveEffort, extensions.codex) } : undefined;
    return { editor: vscode.env.appName, commands, extensions, ...(relay ? { relay } : {}), builds, show: context.show, ...(context.codexTabs === undefined ? {} : { codexTabs: context.codexTabs }), usageHosts: alertProvidersForEditor(vscode.env.appName).map((provider) => provider === "gemini" ? "antigravity" : provider) as Host[] };
  }

  /** Re-probe after an extension installs or updates, and every ten minutes. Returns what to dispose. */
  watch(refresh: () => void): vscode.Disposable[] {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const soon = (): void => { clearTimeout(timer); timer = setTimeout(refresh, REPROBE_DELAY_MS); };
    const interval = setInterval(refresh, REPROBE_INTERVAL_MS);
    interval.unref?.();
    const change = vscode.extensions.onDidChange(soon);
    return [change, { dispose: () => { clearTimeout(timer); clearInterval(interval); } }];
  }
}
