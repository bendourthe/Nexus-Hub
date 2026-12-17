import { promises as fs } from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as vscode from "vscode";
import { installRoot } from "./cliBridge";
import { readEffortPreference } from "./liveEffortProxy";
import { installVendorUi, installProviderRecovery, installPortableEffort, managedFileTimes, refreshManifestScanCache, restoreVendorChanges, restoreVendorChangesUnlocked, vendorBuildStatus, withNativeUiPass, type EditorScope, type VendorBuildStatus, type VendorRestoreResult } from "./vendorUiInstall";
import { applyNativeEffort } from "./nativeEffort";
import type { UiVendor } from "./vendorUiPatch";
import { codexTabRouteDeclared } from "./tabButtons";
import { inScope, listReceipts, readEditorState, samePath, updateEditorState } from "./vendorReceipts";
import { CURSOR_EFFORT_COMMAND, CURSOR_FAST_COMMAND } from "./cursorEffort";
import { readSessionDefaults, SESSION_DEFAULTS_FILE } from "./sessionDefaults";

export interface UiEffortSummary {
  reloadRequired: boolean;
  /** Problems that need the user: a failed adapter, or a vendor file that could not be restored. */
  errors: string[];
  /** One line per installed build that is not on the qualified list. Nothing was written to such a build. */
  pending?: string[];
  /** Vendor files restored to their original in this session. */
  notes?: string[];
  /** Nexus-Hub: Undo vendor changes was used; nothing is written until the user turns vendor changes back on. */
  vendorChangesOff?: boolean;
  /** What the qualified list says about each running vendor build; read by the feature states. */
  builds?: Partial<Record<UiVendor, VendorBuildStatus>>;
}
/** The first start of this release gives every earlier vendor change a receipt and restores the unqualified ones. */
export const FIELD_RESTORE_ID = "v4.15.20";
interface NativeApi { nexusEffortBridgeVersion: number; applyNexusEffort(value: string, revision: string): unknown; applyNexusDefaults?(settings: {effort?: string; effortRevision?: string; fastMode?: boolean; fastRevision?: string}): unknown }
const providers: { vendor: Exclude<UiVendor, "cursor">; id: string; label: string }[] = [
  { vendor: "claude", id: "anthropic.claude-code", label: "Claude Code" },
  { vendor: "codex", id: "openai.chatgpt", label: "Codex" },
];

export interface NativeUiOptions {
  hostStart?: number;
  /** Where a staged-update failure is written (the Nexus Hub output). */
  log?: (line: string) => void;
  /** Tests: the debounce before a staged update is prepared. */
  stagedDelayMs?: number;
  /** Return before the install pass finishes; `ready` settles when it has. Activation uses this so the pass never blocks it. */
  background?: boolean;
  /** Interval between checks for a newer vendor build on disk. */
  rescanMs?: number;
  /** Wait after the editor reports an extension change, so a build that is still being unpacked is complete. */
  changeDelayMs?: number;
  /**
   * Called with lines the user has not been told yet: `pending` once per build on this computer, `restored` for
   * each restore. The caller shows them; the same lines stay in `summary()`.
   */
  announce?: (kind: "pending" | "restored", lines: string[]) => void;
}
export interface NativeUiHandle {
  summary(): UiEffortSummary;
  synchronize(): Promise<void>;
  ready: Promise<void>;
  /** Show the result of Nexus-Hub: Undo vendor changes, or of turning vendor changes back on, in this window's summary. */
  record(lines: string[], vendorChangesOff: boolean): void;
}
interface Target { item: { vendor: Exclude<UiVendor, "cursor">; id: string; label: string; extension: { extensionPath: string; isActive: boolean; exports?: unknown } }; root: string }

/** What is not active on a build the qualified list does not cover. Undefined when everything is qualified. */
/** `nexusTabButton` is true when the Nexus-owned Codex tab button is available, so the vendor-menu edit is not what the tab depends on. */
export function pendingLine(label: string, vendor: UiVendor, status: VendorBuildStatus, nexusTabButton = false): string | undefined {
  const parts: string[] = [];
  if (vendor === "cursor") { if (!status.exact) { parts.push("effort and Fast mode sync in Cursor's Agent"); } }
  else {
    if (!status.exact && !status.effort) { parts.push("the effort shown in open conversations"); }
    if (!status.exact) { parts.push("Fast mode sync in open conversations"); }
    if (!status.exact && vendor === "codex") { parts.push("single-tab Refresh"); }
    if (!status.exact && !status.recovery) { parts.push(`${label}-only Restart`); }
    if (vendor === "codex" && !status.menu && !nexusTabButton) { parts.push("the Open Codex tab button"); }
  }
  if (!parts.length) { return undefined; }
  // Codex and Claude Code builds are proposed by the daily qualification job; a Cursor build is qualified by the maintainer's local script.
  const when = vendor === "cursor" ? ": run the Cursor qualification script" : ", usually within a day of the vendor release";
  return `${label}: pending for ${status.version}${when}. Not active on this build: ${parts.join(", ")}. No ${label.replace(/ update$/, "")} file was changed.`;
}

/** The extensions folders and, in Cursor, the application folder of the running editor. `~/.nexus-hub/native-ui` is shared by every editor, so every restore is limited to these. */
export async function resolveEditorScope(context: { extensionUri?: { fsPath: string } }): Promise<{ scope: EditorScope; key: string }> {
  const candidates: string[] = [];
  if (context.extensionUri?.fsPath) { candidates.push(path.dirname(context.extensionUri.fsPath)); }
  for (const provider of providers) {
    const extension = vscode.extensions?.getExtension(provider.id);
    if (extension?.extensionPath) { candidates.push(path.dirname(extension.extensionPath)); }
  }
  const extensionsRoots: string[] = [];
  for (const candidate of candidates) {
    for (const root of [path.resolve(candidate), await fs.realpath(candidate).catch(() => undefined)]) {
      if (root && !extensionsRoots.some((known) => samePath(known, root))) { extensionsRoots.push(root); }
    }
  }
  let cursorRoot: string | undefined;
  if (vscode.env.appName === "Cursor" && vscode.env.appRoot) { cursorRoot = await fs.realpath(vscode.env.appRoot).catch(() => path.resolve(vscode.env.appRoot)); }
  return { scope: { extensionsRoots, cursorRoot }, key: extensionsRoots[0] ?? cursorRoot ?? "editor" };
}
const nativeStorage = (): string => path.join(installRoot(process.env, os.homedir()), "native-ui");

export async function vendorChangesOff(context: { extensionUri?: { fsPath: string } }): Promise<boolean> {
  const { key } = await resolveEditorScope(context);
  return !!(await readEditorState(nativeStorage(), key).catch(() => ({} as { vendorChangesOff?: string }))).vendorChangesOff;
}
/**
 * Nexus-Hub: Undo vendor changes. Vendor changes are turned off first, so no window writes again while the restore
 * runs; then every change of this editor is restored from its receipt, including earlier ones that had none.
 */
export async function undoVendorChanges(context: { extensionUri?: { fsPath: string } }): Promise<VendorRestoreResult> {
  const storage = nativeStorage();
  const { scope, key } = await resolveEditorScope(context);
  await updateEditorState(storage, key, (state) => ({ ...state, vendorChangesOff: new Date().toISOString() }));
  try { return await restoreVendorChanges(storage, scope, "all"); }
  catch (error) {
    // The restore did not run, so nothing is undone yet: the next run of the command must offer the undo again.
    await updateEditorState(storage, key, (state) => ({ ...state, vendorChangesOff: undefined })).catch(() => undefined);
    throw error;
  }
}
/** Receipts of this editor that an undo left behind, for example a file that was locked or had changed. */
export async function remainingVendorChanges(context: { extensionUri?: { fsPath: string } }): Promise<number> {
  const { scope } = await resolveEditorScope(context);
  const restore = { extensionsRoots: scope.extensionsRoots, roots: scope.cursorRoot ? [scope.cursorRoot] : [] };
  return (await listReceipts(nativeStorage())).filter((entry) => entry.receipt && inScope(entry.receipt, restore)).length;
}
/** Run the restore again while vendor changes stay off. */
export async function retryUndoVendorChanges(context: { extensionUri?: { fsPath: string } }): Promise<VendorRestoreResult> {
  const { scope } = await resolveEditorScope(context);
  return restoreVendorChanges(nativeStorage(), scope, "all");
}
export async function allowVendorChanges(context: { extensionUri?: { fsPath: string } }): Promise<void> {
  const { key } = await resolveEditorScope(context);
  await updateEditorState(nativeStorage(), key, (state) => ({ ...state, vendorChangesOff: undefined }));
}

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

/**
 * How long a window's startup pass waits for another window's. The holder refreshes the lock while it works and a
 * lock left unrefreshed for a minute is broken, so a long wait only ever waits for live work: windows that start
 * together on a slow disk queue up instead of each reporting that another operation is in progress.
 */
const STARTUP_PASS_WAIT_MS = 15 * 60_000;

/** When this editor process started, read once: recomputing it per call drifts by a millisecond and would split one window's reload record in two. */
const PROCESS_START = Math.round(Date.now() - process.uptime() * 1000);

/** True the first time a patch write is reported, across every window and every restart. A failed record reports nothing. */
async function claimReloadPrompt(storage: string, keys: string[], name = "reload-prompts.json"): Promise<boolean> {
  if (!keys.length) { return false; }
  try {
    return await withNativeUiPass(storage, async () => {
      const file = path.join(storage, name);
      let seen: string[] = [];
      try { const parsed: unknown = JSON.parse(await fs.readFile(file, "utf8")); if (Array.isArray(parsed)) { seen = parsed.filter((entry): entry is string => typeof entry === "string"); } } catch { /* First prompt. */ }
      const fresh = keys.filter((key) => !seen.includes(key));
      if (!fresh.length) { return false; }
      await fs.mkdir(storage, { recursive: true });
      await fs.writeFile(file, JSON.stringify([...seen, ...fresh].slice(-64)));
      return true;
    }, STARTUP_PASS_WAIT_MS);
  } catch { return false; }
}

/**
 * Versions of a vendor extension that the editor installed while this window runs an older one. An update lands in
 * its own folder and is recorded in the extensions root's `extensions.json`; the running window keeps the old
 * folder until it restarts, so the new one is found on disk. Only a folder inside the extensions root is returned.
 */
export async function stagedVendorRoots(extensionsRoot: string, id: string, runningRoot: string): Promise<string[]> {
  let entries: unknown;
  try { entries = JSON.parse(await fs.readFile(path.join(extensionsRoot, "extensions.json"), "utf8")); } catch { return []; }
  if (!Array.isArray(entries)) { return []; }
  const roots: string[] = [];
  for (const entry of entries as { identifier?: { id?: unknown }; relativeLocation?: unknown }[]) {
    if (typeof entry?.identifier?.id !== "string" || entry.identifier.id.toLowerCase() !== id.toLowerCase() || typeof entry.relativeLocation !== "string") { continue; }
    if (!/^[\w.-]+$/.test(entry.relativeLocation) || entry.relativeLocation.startsWith(".")) { continue; }
    const root = path.join(extensionsRoot, entry.relativeLocation);
    if (samePath(root, runningRoot)) { continue; }
    try { if ((await fs.stat(path.join(root, "package.json"))).isFile()) { roots.push(root); } } catch { /* Not unpacked yet: the next change event finds it. */ }
  }
  return roots;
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
  /** Vendor folders some recipe is qualified for. Only these can carry a Nexus-Hub change, so only these can need a reload. */
  const managed = new Set<string>();
  const pending = new Map<string, string>();
  const builds: Partial<Record<UiVendor, VendorBuildStatus>> = {};
  /** Vendors with a change that could not be restored. Nothing more is written to them until that is resolved. */
  const blocked = new Set<UiVendor>();
  const notes: string[] = [];
  let off = false;
  let reloadStale = false;
  let cursorInstalled = false;
  const storage = path.join(hub, "native-ui");
  const hostStart = options.hostStart ?? PROCESS_START;
  const addError = (message: string): void => { if (!setupErrors.includes(message)) { setupErrors.push(message); } };
  const snapshot = (reloadRequired: boolean, errors: string[]): UiEffortSummary => ({
    reloadRequired, errors,
    ...(pending.size && !off ? { pending: [...pending.values()] } : {}),
    ...(notes.length ? { notes: [...notes] } : {}),
    ...(off ? { vendorChangesOff: true } : {}),
    ...(Object.keys(builds).length ? { builds: { ...builds } } : {}),
  });
  let current: UiEffortSummary = snapshot(false, setupErrors);
  /** A restored file is a note; a file that could not be restored needs the user and is an error. */
  const absorb = (lines: string[]): void => {
    const fresh = lines.filter((line) => !notes.includes(line) && !setupErrors.includes(line));
    for (const line of fresh) { if (line.startsWith("Restored ")) { notes.push(line); } else { addError(line); } }
    notes.splice(0, Math.max(0, notes.length - 40));
    if (fresh.length) { options.announce?.("restored", fresh); }
  };
  const setPending = (key: string, line: string | undefined): void => { if (line) { pending.set(key, line); } else { pending.delete(key); } };
  /** Each pending build is announced once per computer; the pass lock must not be held, because the record takes it. */
  const announcePending = async (): Promise<void> => {
    if (off || !options.announce) { return; }
    for (const line of pending.values()) { if (await claimReloadPrompt(storage, [line], "pending-notices.json")) { options.announce("pending", [line]); } }
  };
  const ownScope = (): Promise<{ scope: EditorScope; key: string }> => resolveEditorScope(context);
  /** The running build of each vendor. A newer build on disk is never written before it runs: it is only reported. */
  const discover = (): Target[] => available.map((item) => ({ item, root: item.extension.extensionPath }));
  /** One pass at a time across every window: all layers of an install finish together, and later windows find them done. */
  const installPass = async (targets: Target[], editorKey: string): Promise<void> => {
    if (cursor && blocked.has("cursor")) { addError("Cursor: not changed, because an earlier change could not be restored."); }
    else if (cursor) {
      try {
        const result = await installVendorUi("cursor", vscode.env.appRoot, storage, { extensionsRoot: editorKey });
        if (result?.pending) { builds.cursor = { version: result.version, exact: false, menu: false, recovery: false, effort: false }; setPending("cursor", pendingLine("Cursor", "cursor", { version: result.version, exact: false, menu: false, recovery: false, effort: false })); }
        else { cursorInstalled = true; if (result) { builds.cursor = { version: result.version, exact: true, menu: false, recovery: false, effort: false }; } }
      }
      catch (error) { addError(`Cursor: ${error instanceof Error ? error.message : "Native effort installation failed."}`); }
    }
    for (const { item, root } of targets) {
      if (blocked.has(item.vendor)) { addError(`${item.label}: not changed, because an earlier change could not be restored.`); continue; }
      try {
        const status = await vendorBuildStatus(item.vendor, root);
        builds[item.vendor] = status;
        setPending(item.id, pendingLine(item.label, item.vendor, status, item.vendor === "codex" && codexTabRouteDeclared()));
        const result = await installVendorUi(item.vendor, root, storage);
        if (!result.pending || status.recovery || status.effort) { managed.add(root); }
        // A menu-only build has no effort bridge, so it must not be polled as an outdated adapter.
        if (!result.menuOnly) { installed.add(item.id); continue; }
        // The anchor recipes run only on a build the qualified list names them for; otherwise the build stays untouched.
        if (status.recovery) { await installProviderRecovery(item.vendor, root, storage); }
        if (status.effort) { await installPortableEffort(item.vendor, root, storage); portable.add(item.id); }
      }
      catch (error) { addError(`${item.label}: ${error instanceof Error ? error.message : "Native UI installation failed."}`); }
    }
  };
  const initial = async (): Promise<void> => {
    const targets = discover();
    const { scope, key } = await ownScope();
    try {
      await withNativeUiPass(storage, async () => {
        // The editor state is read inside the pass: Nexus-Hub: Undo vendor changes sets it and then waits for this
        // same lock, so a window that starts during an undo sees vendor changes off before it could write anything.
        const state = await readEditorState(storage, key).catch(() => ({} as Awaited<ReturnType<typeof readEditorState>>));
        off = !!state.vendorChangesOff;
        // Restores come first. The first start of this release also gives earlier changes a receipt (the field restore);
        // every start restores changes whose recipe the qualified list does not allow on that build.
        try {
          const adopt = state.fieldRestore !== FIELD_RESTORE_ID;
          const result = await restoreVendorChangesUnlocked(storage, scope, "unqualified", { adopt });
          absorb(result.lines);
          // A failed restore blocks further changes to that vendor: a second change on top of an unknown state is never made.
          for (const entry of [...result.report.skipped, ...result.field.unrecognized]) { blocked.add(entry.vendor); }
          // The field restore is done only when every marked file was recognized; otherwise the next start lists the rest again.
          if (adopt && !result.field.unrecognized.length) { await updateEditorState(storage, key, (saved) => ({ ...saved, fieldRestore: FIELD_RESTORE_ID })); }
        } catch (error) { addError(`Vendor files were not checked for earlier changes: ${error instanceof Error ? error.message : "unknown error"}`); }
        if (!off) { await installPass(targets, key); }
      }, STARTUP_PASS_WAIT_MS);
    }
    catch (error) { addError(error instanceof Error ? error.message : "Native UI installation failed."); }
    await announcePending();
    // A reload is needed only when this editor process started before a file it loaded was written, and only
    // the first time that write is reported: later windows and restarts find it recorded.
    const keys: string[] = [];
    for (const { item, root } of targets.filter((target) => !off && managed.has(target.root))) {
      try {
        const times = await managedFileTimes(item.vendor, root);
        // Every window that loaded the files before this write needs its own reload: the record is per write AND per
        // window process, so the first window to see a write does not silence the others. A window started later
        // fails the time checks below and is never asked.
        const stamp = `${root}|${times.code}|${times.manifest}|${Math.round(hostStart)}`;
        if (times.code > hostStart && item.extension.isActive) { keys.push(stamp); }
        if (item.vendor === "codex" && times.manifest > hostStart) {
          keys.push(stamp);
          await withNativeUiPass(storage, () => refreshManifestScanCache(root, storage, times.manifest), STARTUP_PASS_WAIT_MS);
        }
      } catch { /* The reload hint is advisory; a file that cannot be inspected raises none. */ }
    }
    reloadStale = await claimReloadPrompt(storage, [...new Set(keys)]);
    current = snapshot(reloadStale, setupErrors);
  };
  const ready = initial();
  void ready.catch(() => undefined);
  if (!options.background) { await ready; }
  // A vendor update installs while this window runs the old version. Patching the new folder now, inside the same
  // cross-window pass, means the next start loads patched files and needs no reload. A failure is only logged: the
  // next start's own pass tries again and reports it there.
  let staging: Promise<void> = Promise.resolve();
  const prepareStaged = (): Promise<void> => (staging = staging.then(async () => {
    if (off) { return; }
    for (const item of available) {
      const running = item.extension.extensionPath;
      for (const root of await stagedVendorRoots(path.dirname(running), item.id, running)) {
        try {
          await withNativeUiPass(storage, async () => {
            const status = await vendorBuildStatus(item.vendor, root);
            if (status.exact || status.menu) { await installVendorUi(item.vendor, root, storage); }
            if (status.recovery) { await installProviderRecovery(item.vendor, root, storage); }
            if (status.effort) { await installPortableEffort(item.vendor, root, storage); }
            if (item.vendor === "codex") { await refreshManifestScanCache(root, storage, (await managedFileTimes("codex", root)).manifest); }
          }, STARTUP_PASS_WAIT_MS);
        } catch (error) { options.log?.(`${item.label} update ${path.basename(root)} was not prepared: ${error instanceof Error ? error.message : "unknown error"}. It is prepared at the next start.`); }
      }
    }
  }));
  let stagedTimer: ReturnType<typeof setTimeout> | undefined;
  const scheduleStaged = (): void => { clearTimeout(stagedTimer); stagedTimer = setTimeout(() => { void ready.then(prepareStaged); }, options.stagedDelayMs ?? 3000); };
  for (const extensionsRoot of new Set(available.map((item) => path.dirname(item.extension.extensionPath)))) {
    const watcher = vscode.workspace.createFileSystemWatcher?.(new vscode.RelativePattern(vscode.Uri.file(extensionsRoot), "extensions.json"));
    if (watcher) { context.subscriptions.push(watcher, watcher.onDidChange(scheduleStaged), watcher.onDidCreate(scheduleStaged)); }
  }
  const extensionEvents = vscode.extensions?.onDidChange?.(scheduleStaged);
  if (extensionEvents) { context.subscriptions.push(extensionEvents); }
  context.subscriptions.push({ dispose: () => clearTimeout(stagedTimer) });
  let running = false;
  const updates = new Map<string, Promise<unknown>>();
  const updateProvider = async (id: string, work: () => Promise<unknown>): Promise<void> => {
    let update = updates.get(id);
    if (!update) {
      update = Promise.resolve().then(work); updates.set(id, update);
      void update.then(() => updates.delete(id), () => updates.delete(id));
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
      if (!preference && session.fastMode === null) { current = snapshot(current.reloadRequired, [...setupErrors]); return; }
      const defaults = {effort: preference?.value, effortRevision: preference?.revision, fastMode: session.fastMode ?? undefined, fastRevision: session.fastMode === null ? undefined : String(session.fastMode) + ":" + session.fastRevision};
      const next: UiEffortSummary = snapshot(reloadStale, [...setupErrors]);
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
  // A build installed while the editor runs is never written before it runs. The rescan only detects it, reports
  // what is pending on it, and restores changes the qualified list no longer allows.
  let rescanning = false;
  const rescan = async (): Promise<void> => {
    if (rescanning || !vscode.workspace.isTrusted) { return; }
    rescanning = true;
    try {
      await ready.catch(() => undefined);
      const { scope } = await ownScope();
      absorb((await restoreVendorChanges(storage, scope, "unqualified", { adopt: false })).lines);
      for (const item of available) {
        let line: string | undefined;
        try {
          const newest = await newestVendorFolder(item.extension.extensionPath, item.id);
          if (newest) { line = pendingLine(`${item.label} update`, item.vendor, await vendorBuildStatus(item.vendor, newest)); }
        } catch { /* A folder that is still being unpacked is read at the next check. */ }
        setPending(item.id + ":update", line);
      }
      await announcePending();
      current = snapshot(current.reloadRequired, [...new Set([...current.errors, ...setupErrors])]);
    } catch { /* The next check tries again. */ }
    finally { rescanning = false; }
  };
  let changeTimer: ReturnType<typeof setTimeout> | undefined;
  const changeSubscription = vscode.extensions?.onDidChange?.(() => { clearTimeout(changeTimer); changeTimer = setTimeout(() => void rescan(), options.changeDelayMs ?? 1000); });
  const rescanTimer = setInterval(() => void rescan(), options.rescanMs ?? 600_000);
  context.subscriptions.push({ dispose: () => { clearInterval(rescanTimer); clearTimeout(changeTimer); changeSubscription?.dispose(); } });
  if (options.background) { void synchronize().catch(() => undefined); } else { await synchronize(); }
  const record = (lines: string[], vendorChangesOff: boolean): void => {
    off = vendorChangesOff;
    if (off) { installed.clear(); portable.clear(); cursorInstalled = false; }
    absorb(lines);
    current = snapshot(off ? false : current.reloadRequired, [...setupErrors]);
  };
  return { summary: () => ({ ...current, errors: [...current.errors] }), synchronize, ready, record };
}
