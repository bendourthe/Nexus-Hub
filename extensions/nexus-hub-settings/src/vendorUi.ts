import { promises as fs } from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as vscode from "vscode";
import { installRoot } from "./cliBridge";
import { readEffortPreference } from "./liveEffortProxy";
import { installVendorUi, installProviderRecovery, installPortableEffort, managedFileTimes, refreshManifestScanCache, withNativeUiPass } from "./vendorUiInstall";
import { applyNativeEffort } from "./nativeEffort";
import type { UiVendor } from "./vendorUiPatch";
import { CURSOR_EFFORT_COMMAND, CURSOR_FAST_COMMAND } from "./cursorEffort";
import { readSessionDefaults, SESSION_DEFAULTS_FILE } from "./sessionDefaults";

export interface UiEffortSummary { reloadRequired: boolean; errors: string[] }
interface NativeApi { nexusEffortBridgeVersion: number; applyNexusEffort(value: string, revision: string): unknown; applyNexusDefaults?(settings: {effort?: string; effortRevision?: string; fastMode?: boolean; fastRevision?: string}): unknown }
const providers: { vendor: Exclude<UiVendor, "cursor">; id: string; label: string }[] = [
  { vendor: "claude", id: "anthropic.claude-code", label: "Claude Code" },
  { vendor: "codex", id: "openai.chatgpt", label: "Codex" },
];

export interface NativeUiOptions {
  hostStart?: number;
  /** Return before the install pass finishes; `ready` settles when it has. Activation uses this so the pass never blocks it. */
  background?: boolean;
  /** Interval between checks for a newer vendor build on disk. */
  rescanMs?: number;
  /** Wait after the editor reports an extension change, so a build that is still being unpacked is complete. */
  changeDelayMs?: number;
  /** Called once per patch of a vendor build that was not running when it was patched. */
  onReloadRequired?: () => void;
}
export interface NativeUiHandle { summary(): UiEffortSummary; synchronize(): Promise<void>; ready: Promise<void> }
interface Target { item: { vendor: Exclude<UiVendor, "cursor">; id: string; label: string; extension: { extensionPath: string; isActive: boolean; exports?: unknown } }; root: string; running: boolean }

/** Splits an extension folder name into its version and platform suffix, e.g. `26.1123.91003` and `-win32-x64`. */
function versionOf(folder: string, id: string): { version: number[]; suffix: string } | undefined {
  if (!folder.toLowerCase().startsWith(id.toLowerCase() + "-")) { return undefined; }
  const match = /^(\d+(?:\.\d+)*)(.*)$/.exec(folder.slice(id.length + 1));
  return match ? { version: match[1]!.split(".").map(Number), suffix: match[2]! } : undefined;
}
function newer(a: number[], b: number[]): boolean {
  for (let index = 0; index < Math.max(a.length, b.length); index += 1) { const delta = (a[index] ?? 0) - (b[index] ?? 0); if (delta) { return delta > 0; } }
  return false;
}
/** The newest installed folder of this vendor that VS Code has not marked obsolete, or undefined when the running one is newest. */
export async function newestVendorFolder(runningPath: string, id: string): Promise<string | undefined> {
  const parent = path.dirname(runningPath);
  const current = versionOf(path.basename(runningPath), id);
  if (!current) { return undefined; }
  let obsolete: Record<string, unknown> = {};
  try { obsolete = JSON.parse(await fs.readFile(path.join(parent, ".obsolete"), "utf8")) as Record<string, unknown>; } catch { /* No marker file. */ }
  let best = { folder: undefined as string | undefined, version: current.version };
  for (const entry of await fs.readdir(parent, { withFileTypes: true }).catch(() => [])) {
    if (!entry.isDirectory() || obsolete[entry.name]) { continue; }
    const candidate = versionOf(entry.name, id);
    if (candidate && candidate.suffix === current.suffix && newer(candidate.version, best.version)) { best = { folder: entry.name, version: candidate.version }; }
  }
  return best.folder ? path.join(parent, best.folder) : undefined;
}

/** True the first time a patch write is reported, across every window and every restart. A failed record reports nothing. */
async function claimReloadPrompt(storage: string, keys: string[]): Promise<boolean> {
  if (!keys.length) { return false; }
  try {
    return await withNativeUiPass(storage, async () => {
      const file = path.join(storage, "reload-prompts.json");
      let seen: string[] = [];
      try { const parsed: unknown = JSON.parse(await fs.readFile(file, "utf8")); if (Array.isArray(parsed)) { seen = parsed.filter((entry): entry is string => typeof entry === "string"); } } catch { /* First prompt. */ }
      const fresh = keys.filter((key) => !seen.includes(key));
      if (!fresh.length) { return false; }
      await fs.mkdir(storage, { recursive: true });
      await fs.writeFile(file, JSON.stringify([...seen, ...fresh].slice(-64)));
      return true;
    });
  } catch { return false; }
}

/** Native controls own their displayed state. The stdio bridge alone cannot update composers. */
export async function installNativeUi(context: vscode.ExtensionContext, options: NativeUiOptions = {}): Promise<NativeUiHandle | undefined> {
  if (!vscode.workspace.isTrusted || process.platform !== "win32" || vscode.env.remoteName) { return undefined; }
  const available = providers.flatMap((provider) => {
    const extension = vscode.extensions?.getExtension(provider.id);
    return extension ? [{ ...provider, extension }] : [];
  });
  const cursor = vscode.env.appName === "Cursor";
  if (!available.length && !cursor) { return undefined; }
  const hub = installRoot(process.env, os.homedir());
  const setupErrors: string[] = [];
  const installed = new Set<string>();
  const portable = new Set<string>();
  let reloadStale = false;
  let cursorInstalled = false;
  let current: UiEffortSummary = { reloadRequired: false, errors: setupErrors };
  const storage = path.join(hub, "native-ui");
  const hostStart = options.hostStart ?? Date.now() - process.uptime() * 1000;
  const addError = (message: string): void => { if (!setupErrors.includes(message)) { setupErrors.push(message); } };
  /** The running build of each vendor, plus a newer build already on disk, which loads patched on its first start. */
  const discover = async (includeRunning: boolean): Promise<Target[]> => {
    const targets: Target[] = [];
    for (const item of available) {
      if (includeRunning) { targets.push({ item, root: item.extension.extensionPath, running: true }); }
      try {
        const newest = await newestVendorFolder(item.extension.extensionPath, item.id);
        if (newest) { targets.push({ item, root: newest, running: false }); }
      } catch { /* A folder that cannot be listed is left alone. */ }
    }
    return targets;
  };
  /** One pass at a time across every window: all layers of an install finish together, and later windows find them done. Returns the roots it wrote. */
  const installPass = async (targets: Target[], withCursor: boolean): Promise<string[]> => {
    const wrote: string[] = [];
    if (withCursor && cursor) {
      try { await installVendorUi("cursor", vscode.env.appRoot, storage); cursorInstalled = true; }
      catch (error) { addError(`Cursor: ${error instanceof Error ? error.message : "Native effort installation failed."}`); }
    }
    for (const { item, root, running } of targets) {
      try {
        const result = await installVendorUi(item.vendor, root, storage);
        let changed = result.changed;
        // A menu-only build has no effort bridge, so it must not be polled as an outdated adapter.
        if (!result.menuOnly) { if (running) { installed.add(item.id); } }
        else {
          changed = await installProviderRecovery(item.vendor, root, storage) || changed;
          changed = await installPortableEffort(item.vendor, root, storage) || changed;
          if (running) { portable.add(item.id); }
        }
        if (changed) { wrote.push(root); }
      }
      catch (error) { addError(`${item.label}${running ? "" : " update"}: ${error instanceof Error ? error.message : "Native UI installation failed."}`); }
    }
    return wrote;
  };
  /** A build that was not running gets its Codex manifest cache refreshed so its first start reads the edited manifest. */
  const refreshCaches = async (targets: Target[]): Promise<void> => {
    for (const { item, root } of targets) {
      if (item.vendor !== "codex") { continue; }
      try { await refreshManifestScanCache(root, storage, (await managedFileTimes("codex", root)).manifest); } catch { /* Advisory. */ }
    }
  };
  const initial = async (): Promise<void> => {
    const targets = await discover(true);
    try { await withNativeUiPass(storage, async () => { await installPass(targets, true); await refreshCaches(targets.filter((target) => !target.running)); }); }
    catch (error) { addError(error instanceof Error ? error.message : "Native UI installation failed."); }
    // A reload is needed only when this editor process started before a file it loaded was written, and only
    // the first time that write is reported: later windows and restarts find it recorded.
    const keys: string[] = [];
    for (const { item, root } of targets.filter((target) => target.running)) {
      try {
        const times = await managedFileTimes(item.vendor, root);
        const stamp = `${root}|${times.code}|${times.manifest}`;
        if (times.code > hostStart && item.extension.isActive) { keys.push(stamp); }
        if (item.vendor === "codex" && times.manifest > hostStart) {
          keys.push(stamp);
          await withNativeUiPass(storage, () => refreshManifestScanCache(root, storage, times.manifest));
        }
      } catch { /* The reload hint is advisory; a file that cannot be inspected raises none. */ }
    }
    reloadStale = await claimReloadPrompt(storage, [...new Set(keys)]);
    current = { reloadRequired: reloadStale, errors: setupErrors };
  };
  const ready = initial();
  void ready.catch(() => undefined);
  if (!options.background) { await ready; }
  let running = false;
  const pending = new Map<string, Promise<unknown>>();
  const updateProvider = async (id: string, work: () => Promise<unknown>): Promise<void> => {
    let update = pending.get(id);
    if (!update) {
      update = Promise.resolve().then(work); pending.set(id, update);
      void update.then(() => pending.delete(id), () => pending.delete(id));
    }
    let timeout: ReturnType<typeof setTimeout> | undefined;
    try { await Promise.race([update, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error("The native update timed out.")), 5000); })]); }
    finally { if (timeout) { clearTimeout(timeout); } }
  };
  const synchronize = async (): Promise<void> => {
    if (running || !vscode.workspace.isTrusted) { return; }
    running = true;
    try {
      await ready.catch(() => undefined);
      const preference = readEffortPreference(path.join(hub, "preferences.json"));
      const session = readSessionDefaults(path.join(hub, SESSION_DEFAULTS_FILE));
      if (!preference && session.fastMode === null) { return; }
      const defaults = {effort: preference?.value, effortRevision: preference?.revision, fastMode: session.fastMode ?? undefined, fastRevision: session.fastMode === null ? undefined : String(session.fastMode) + ":" + session.fastRevision};
      const next: UiEffortSummary = { reloadRequired: reloadStale, errors: [...setupErrors] };
      if (cursorInstalled) {
        const commands = await vscode.commands.getCommands(true);
        if (!commands.includes(CURSOR_EFFORT_COMMAND)) { next.reloadRequired = true; }
        else {
          try { if (preference) { await vscode.commands.executeCommand(CURSOR_EFFORT_COMMAND, {effort: preference.value, revision: preference.revision}); } }
          catch { next.errors.push("Cursor: The native effort update failed."); }
        }
        if (session.fastMode !== null) {
          if (!commands.includes(CURSOR_FAST_COMMAND)) { next.reloadRequired = true; }
          else { try { await vscode.commands.executeCommand(CURSOR_FAST_COMMAND, {value: session.fastMode, revision: defaults.fastRevision}); } catch { next.errors.push("Cursor: The native speed update failed."); } }
        }
      }
      await Promise.all(available.map(async (item) => {
        if (portable.has(item.id)) {
          if (!item.extension.isActive || !preference) { return; }
          try { await updateProvider(item.id, () => applyNativeEffort(item.vendor, preference.value, preference.revision)); }
          catch (error) { next.errors.push(`${item.label}: ${error instanceof Error ? error.message : "The native effort update failed."}`); }
          return;
        }
        if (!installed.has(item.id)) { return; }
        if (!item.extension.isActive) { return; }
        const api = item.extension.exports as Partial<NativeApi> | undefined;
        if (![2, 3].includes(api?.nexusEffortBridgeVersion ?? 0) || typeof api?.applyNexusEffort !== "function") { next.reloadRequired = true; return; }
        try {
          await updateProvider(item.id, async () => {
            if (api.nexusEffortBridgeVersion === 3 && api.applyNexusDefaults) { await api.applyNexusDefaults(defaults); }
            else { if (preference) { await api.applyNexusEffort!(preference.value, preference.revision); } if (session.fastMode !== null) { next.reloadRequired = true; } }
          });
        }
        catch { next.errors.push(`${item.label}: The native effort update failed.`); }
      }));
      current = next;
    } finally { running = false; }
  };
  // Revision-aware messages initialize new composers without resetting manual choices. Unopened vendors are not activated.
  const timer = setInterval(() => void synchronize().catch(() => undefined), 1000);
  context.subscriptions.push({ dispose: () => clearInterval(timer) });
  // A build installed while the editor runs is patched before its first start, and its reload is reported once.
  let rescanning = false;
  const rescan = async (): Promise<void> => {
    if (rescanning || !vscode.workspace.isTrusted) { return; }
    rescanning = true;
    try {
      await ready.catch(() => undefined);
      const targets = await discover(false);
      if (!targets.length) { return; }
      const wrote = await withNativeUiPass(storage, async () => { const written = await installPass(targets, false); await refreshCaches(targets.filter((target) => written.includes(target.root))); return written; });
      const keys: string[] = [];
      for (const root of wrote) { keys.push(`${root}|patched|${(await managedFileTimes(targets.find((target) => target.root === root)!.item.vendor, root)).code}`); }
      if (await claimReloadPrompt(storage, keys)) { options.onReloadRequired?.(); }
    } catch { /* The next check tries again. */ }
    finally { rescanning = false; }
  };
  let changeTimer: ReturnType<typeof setTimeout> | undefined;
  const changeSubscription = vscode.extensions?.onDidChange?.(() => { clearTimeout(changeTimer); changeTimer = setTimeout(() => void rescan(), options.changeDelayMs ?? 1000); });
  const rescanTimer = setInterval(() => void rescan(), options.rescanMs ?? 600_000);
  context.subscriptions.push({ dispose: () => { clearInterval(rescanTimer); clearTimeout(changeTimer); changeSubscription?.dispose(); } });
  if (options.background) { void synchronize().catch(() => undefined); } else { await synchronize(); }
  return { summary: () => ({ ...current, errors: [...current.errors] }), synchronize, ready };
}
