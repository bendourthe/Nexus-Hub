/**
 * Receipts for every vendor file Nexus-Hub changes, and the restore that undoes them.
 *
 * A receipt is written BEFORE the vendor file, so a crash never leaves a change without one. The restore reads
 * only receipts, backups and the current file bytes: it looks up no recipe and checks no qualification, so it
 * still works after a build leaves the qualified list or its recipe is deleted from the extension.
 *
 * This module imports no editor API and no recipe code. `scripts/uninstall-restore.js` loads its compiled form.
 */
import { constants as fsConstants } from "node:fs";
import * as fs from "node:fs/promises";
import * as path from "node:path";
import { createHash, randomUUID } from "node:crypto";

export type ReceiptVendor = "claude" | "codex" | "cursor";
export const VENDOR_LABELS: Readonly<Record<ReceiptVendor, string>> = { claude: "Claude Code", codex: "Codex", cursor: "Cursor" };
const VENDORS = Object.keys(VENDOR_LABELS);
const HASH = /^[a-f0-9]{64}$/;

export interface VendorReceipt {
  schema: 2;
  vendor: ReceiptVendor;
  /** Extensions folder of the editor that owns the file. `~/.nexus-hub/native-ui` is shared by every editor, so a restore is scoped by this. */
  extensionsRoot: string;
  /** The vendor extension folder, or the application folder for Cursor's workbench. */
  root: string;
  /** Path of the file inside `root`, with forward slashes. */
  relative: string;
  /** SHA-256 of the vendor's own bytes. */
  original: string;
  /** SHA-256 of the bytes Nexus-Hub wrote last. */
  written: string;
  /** Outputs Nexus-Hub wrote to this file before `written`, for the same original. */
  earlier?: string[];
  /** Absolute path of the saved original, inside the native-ui storage folder. */
  backup: string;
  recipe: string;
  /** The vendor version the file belonged to when it was changed. */
  build: string;
  recordedAt: string;
}
export type ReceiptRequest = Omit<VendorReceipt, "schema" | "recordedAt" | "earlier"> & {
  /** SHA-256 of the file as it is now, before the write this receipt announces. */
  current: string;
};

export const sha256 = (value: Buffer | string): string => createHash("sha256").update(value).digest("hex");
const comparable = (value: string): string => { const resolved = path.resolve(value); return process.platform === "win32" ? resolved.toLowerCase() : resolved; };
export const samePath = (a: string, b: string): boolean => comparable(a) === comparable(b);
const inside = (parent: string, child: string): boolean => { const relative = path.relative(comparable(parent), comparable(child)); return relative !== "" && !relative.startsWith("..") && !path.isAbsolute(relative); };
const receiptsDirectory = (storage: string): string => path.join(storage, "receipts");
const receiptFile = (storage: string, root: string, relative: string): string => path.join(receiptsDirectory(storage), sha256(comparable(root) + "\n" + relative).slice(0, 40) + ".json");

const STALE_LOCK_MS = 60_000;
/**
 * One operation at a time per directory, across every window of every editor. The lock file holds a random token:
 * only its holder removes it, and the holder refreshes its write time while it works, so a lock older than a minute
 * belongs to a crashed operation. A waiter breaks such a lock by renaming it and checking the token it judged; a
 * waiting operation otherwise gives up without changing anything.
 */
export async function withStorageLock<T>(directory: string, work: () => Promise<T>, waitMs = 10_000): Promise<T> {
  await fs.mkdir(directory, { recursive: true });
  const lock = path.join(directory, "adapter.lock");
  const token = randomUUID();
  const deadline = Date.now() + waitMs;
  for (;;) {
    try { await fs.writeFile(lock, token, { flag: "wx" }); break; }
    catch (error) {
      const code = (error as NodeJS.ErrnoException).code;
      // On Windows a lock file that its holder is deleting at this instant refuses creation with a permission error
      // instead of EEXIST. That is contention too: wait for it, and report the real error only if it lasts.
      const releasing = code === "EPERM" || code === "EACCES" || code === "EBUSY";
      if (code !== "EEXIST" && !(releasing && Date.now() < deadline)) { throw error; }
      if (await breakStaleLock(lock)) { continue; }
      if (Date.now() >= deadline) { throw new Error("Another native UI operation is in progress. Nothing was changed."); }
      await new Promise(resolve => setTimeout(resolve, 25));
    }
  }
  const refresh = setInterval(() => { const now = new Date(); void fs.utimes(lock, now, now).catch(() => undefined); }, STALE_LOCK_MS / 4);
  refresh.unref?.();
  try { return await work(); }
  finally {
    clearInterval(refresh);
    // Remove the lock only while it is still this operation's: after a stale break it belongs to someone else.
    // A read that fails for a moment (another program has the file open) is retried: giving up would leave this
    // operation's own lock in place for a minute.
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const held = await fs.readFile(lock, "utf8").catch((error: NodeJS.ErrnoException) => error.code === "ENOENT" ? null : undefined);
      if (held === token) { if (await fs.unlink(lock).then(() => true, (error: NodeJS.ErrnoException) => error.code === "ENOENT")) { break; } }
      else if (held !== undefined) { break; }
      await new Promise(resolve => setTimeout(resolve, 25));
    }
  }
}
/** True when a lock older than a minute was removed. The lock is renamed first, so two waiters cannot both break it, and a lock that changed hands in between is put back. */
async function breakStaleLock(lock: string): Promise<boolean> {
  const stale = async (): Promise<string | undefined> => {
    try {
      const handle = await fs.open(lock, fsConstants.O_RDONLY | (fsConstants.O_NOFOLLOW || 0) | (fsConstants.O_NONBLOCK || 0));
      try {
        const stat = await handle.stat();
        if (!stat.isFile() || Date.now() - stat.mtimeMs <= STALE_LOCK_MS) { return undefined; }
        return await handle.readFile("utf8");
      } finally { await handle.close(); }
    } catch { return undefined; }
  };
  const judged = await stale();
  if (judged === undefined || await stale() !== judged) { return false; }
  const moved = lock + ".stale-" + randomUUID();
  try { await fs.rename(lock, moved); } catch { return false; }
  if (await fs.readFile(moved, "utf8").catch(() => undefined) === judged) { await fs.unlink(moved).catch(() => undefined); return true; }
  // Another waiter broke the stale lock and took a new one between the check and the rename: give it back.
  try { await fs.link(moved, lock); } catch { /* A newer lock exists; the moved one is dropped. */ }
  await fs.unlink(moved).catch(() => undefined);
  return false;
}
/** The lock every install pass and every restore takes, so they never interleave. */
export const passLock = (storage: string): string => path.join(storage, "pass");

async function writeAtomic(file: string, text: string): Promise<void> {
  await fs.mkdir(path.dirname(file), { recursive: true });
  const temporary = file + "." + randomUUID();
  try { await fs.writeFile(temporary, text, { flag: "wx" }); await renameRetrying(temporary, file); }
  finally { await fs.unlink(temporary).catch(() => undefined); }
}

/**
 * On Windows a rename over a file that another window has open for reading fails with EPERM, EACCES or EBUSY for
 * as long as the read lasts, and an antivirus scan of the new copy can hold it for several seconds on a busy disk.
 * That is contention, not a fault: retry for up to 30 seconds before reporting it.
 */
export async function renameRetrying(from: string, to: string, waitMs = 30_000, rename: (from: string, to: string) => Promise<void> = fs.rename): Promise<void> {
  const deadline = Date.now() + waitMs;
  for (let delay = 10; ; delay = Math.min(delay * 2, 250)) {
    try { await rename(from, to); return; }
    catch (error) {
      const code = (error as NodeJS.ErrnoException).code;
      if (!(code === "EPERM" || code === "EACCES" || code === "EBUSY") || Date.now() >= deadline) { throw error; }
      await new Promise(resolve => setTimeout(resolve, delay));
    }
  }
}

function valid(storage: string, value: unknown): value is VendorReceipt {
  const receipt = value as Partial<VendorReceipt> | null;
  if (!receipt || typeof receipt !== "object" || receipt.schema !== 2 || !VENDORS.includes(receipt.vendor as string)) { return false; }
  for (const text of [receipt.extensionsRoot, receipt.root, receipt.backup]) { if (typeof text !== "string" || !path.isAbsolute(text)) { return false; } }
  if (typeof receipt.relative !== "string" || !receipt.relative || path.isAbsolute(receipt.relative) || receipt.relative.split(/[\\/]/).some(part => part === ".." || part === "")) { return false; }
  if (!HASH.test(String(receipt.original)) || !HASH.test(String(receipt.written)) || typeof receipt.recipe !== "string" || typeof receipt.build !== "string") { return false; }
  if (receipt.earlier !== undefined && (!Array.isArray(receipt.earlier) || receipt.earlier.some(hash => !HASH.test(String(hash))))) { return false; }
  // A backup is only ever read from the storage folder this module owns.
  return inside(storage, receipt.backup!);
}

/** Every receipt in the storage folder. A file that is not a valid receipt is returned without one, so it can be listed. */
export async function listReceipts(storage: string): Promise<{ file: string; receipt?: VendorReceipt }[]> {
  const directory = receiptsDirectory(storage);
  const result: { file: string; receipt?: VendorReceipt }[] = [];
  for (const name of (await fs.readdir(directory).catch(() => [] as string[])).sort()) {
    if (!name.endsWith(".json")) { continue; }
    const file = path.join(directory, name);
    try { const parsed: unknown = JSON.parse(await fs.readFile(file, "utf8")); result.push(valid(storage, parsed) ? { file, receipt: parsed } : { file }); }
    catch { result.push({ file }); }
  }
  return result;
}

/**
 * Record the change about to be made to one vendor file. Call it before the write. A file that already carries
 * a Nexus-Hub output keeps its first original and backup, so layered changes always restore to the vendor's bytes.
 */
export async function recordReceipt(storage: string, request: ReceiptRequest): Promise<VendorReceipt> {
  const { current, ...fields } = request;
  const file = receiptFile(storage, fields.root, fields.relative);
  let previous: VendorReceipt | undefined;
  try { const parsed: unknown = JSON.parse(await fs.readFile(file, "utf8")); if (valid(storage, parsed)) { previous = parsed; } }
  catch { /* No receipt yet, or an unreadable one that this write replaces. */ }
  const receipt: VendorReceipt = { schema: 2, ...fields, relative: fields.relative.replace(/\\/g, "/"), recordedAt: new Date().toISOString() };
  if (previous) {
    const outputs = [previous.written, ...(previous.earlier ?? [])];
    // The same original, or a write on top of an output this receipt already covers: keep the first original.
    if (previous.original === receipt.original || outputs.includes(current)) {
      receipt.original = previous.original; receipt.backup = previous.backup;
      const earlier = [...new Set(outputs)].filter(hash => hash !== receipt.written && hash !== receipt.original);
      if (earlier.length) { receipt.earlier = earlier.slice(-16); }
    }
  }
  if (!valid(storage, receipt)) { throw new Error("The vendor change could not be recorded, so nothing was changed."); }
  await writeAtomic(file, JSON.stringify(receipt, null, 2) + "\n");
  return receipt;
}

/** Drop a receipt whose announced write never happened, so a file Nexus-Hub did not change is never listed as changed. */
export async function discardUnusedReceipt(storage: string, receipt: VendorReceipt): Promise<void> {
  try {
    const hash = sha256(await fs.readFile(path.join(receipt.root, receipt.relative)));
    if (hash === receipt.written || (receipt.earlier ?? []).includes(hash)) { return; }
  } catch { /* A file that cannot be read holds nothing of ours to restore. */ }
  await fs.unlink(receiptFile(storage, receipt.root, receipt.relative)).catch(() => undefined);
}

/** Which receipts a restore may touch. A receipt matches when its extensions root or its own root is listed. */
export interface RestoreScope {
  extensionsRoots?: string[];
  roots?: string[];
  /** A further filter on receipts already in scope. */
  only?(receipt: VendorReceipt): boolean;
}
export interface RestoreEntry { vendor: ReceiptVendor; root: string; relative: string; recipe: string; build: string }
export interface RestoreReport {
  /** Files written back to the vendor's original bytes. */
  restored: RestoreEntry[];
  /** Receipts with nothing left to do: the file is already original, or the vendor folder is gone. */
  settled: RestoreEntry[];
  /** Files left alone, each with the reason and what to do. */
  skipped: (RestoreEntry & { reason: string })[];
}
/** Test seam: runs immediately before each restore write, so a test can model a concurrent vendor update. */
export interface RestoreHooks { beforeWrite?(file: string): Promise<void> | void }

const inEditor = (receipt: VendorReceipt, scope: RestoreScope): boolean =>
  (scope.extensionsRoots ?? []).some(root => samePath(root, receipt.extensionsRoot)) || (scope.roots ?? []).some(root => samePath(root, receipt.root));
export const inScope = (receipt: VendorReceipt, scope: RestoreScope): boolean => inEditor(receipt, scope) && (scope.only?.(receipt) ?? true);

/** The version the folder's own manifest states now, or undefined when it cannot be read. */
async function installedBuild(root: string): Promise<string | undefined> {
  try { const version: unknown = (JSON.parse(await fs.readFile(path.join(root, "package.json"), "utf8")) as { version?: unknown }).version; return typeof version === "string" ? version : undefined; }
  catch { return undefined; }
}

/** Read regular bytes and identify the file through one handle. The path check also rejects links on Windows. */
async function readRestoreTarget(file: string): Promise<{ bytes: Buffer; dev: bigint; ino: bigint } | undefined> {
  const handle = await fs.open(file, fsConstants.O_RDONLY | (fsConstants.O_NOFOLLOW || 0) | (fsConstants.O_NONBLOCK || 0));
  try {
    const stat = await handle.stat({ bigint: true });
    const entry = await fs.lstat(file, { bigint: true });
    if (!stat.isFile() || !entry.isFile() || stat.dev !== entry.dev || stat.ino !== entry.ino) { return undefined; }
    return { bytes: await handle.readFile(), dev: stat.dev, ino: stat.ino };
  } finally { await handle.close(); }
}

async function restoreOne(receipt: VendorReceipt, hooks: RestoreHooks): Promise<"restored" | "settled" | string> {
  const label = VENDOR_LABELS[receipt.vendor];
  const file = path.join(receipt.root, receipt.relative);
  let current: Awaited<ReturnType<typeof readRestoreTarget>>;
  try {
    current = await readRestoreTarget(file);
    if (!current) { return "the file is a link, was replaced, or is not regular, and was left alone."; }
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === "ELOOP") { return "the file is a link and was left alone."; }
    // The vendor removed the folder or the file (an update): the change left with it.
    if (code === "ENOENT" || code === "ENOTDIR") { return "settled"; }
    return `the file could not be read (${code ?? "unknown error"}) and was left alone.`;
  }
  const hash = sha256(current.bytes);
  if (hash === receipt.original) { return "settled"; }
  if (hash !== receipt.written && !(receipt.earlier ?? []).includes(hash)) {
    // The vendor replaced the build inside the same folder (Cursor updates its application in place): the file is
    // the new build's own, nothing of Nexus-Hub's is left in it, and there is nothing to restore.
    const build = await installedBuild(receipt.root);
    if (build !== undefined && receipt.build !== "unknown" && build !== receipt.build) { return "settled"; }
    return `the file changed after Nexus-Hub changed it, so it was left alone. Reinstall ${label} to get a clean copy.`;
  }
  let backup: Buffer;
  try { backup = await fs.readFile(receipt.backup); }
  catch { return `its saved original is missing, so nothing was written. Reinstall ${label} to get a clean copy.`; }
  if (sha256(backup) !== receipt.original) { return `its saved original was changed, so nothing was written. Reinstall ${label} to get a clean copy.`; }
  const temporary = file + ".nexus-" + randomUUID();
  try {
    await fs.writeFile(temporary, backup, { flag: "wx" });
    await hooks.beforeWrite?.(file);
    const latest = await readRestoreTarget(file);
    if (!latest || latest.dev !== current.dev || latest.ino !== current.ino || !latest.bytes.equals(current.bytes)) {
      return "the file changed during the restore and was left alone.";
    }
    await fs.rename(temporary, file);
  } catch (error) {
    return `the original could not be written back (${(error as NodeJS.ErrnoException).code ?? "unknown error"}). Close the editor's other windows and run Nexus-Hub: Undo vendor changes again.`;
  } finally { await fs.unlink(temporary).catch(() => undefined); }
  return "restored";
}

/** Restore inside a lock the caller already holds. */
export async function restoreReceiptsUnlocked(storage: string, scope: RestoreScope, hooks: RestoreHooks = {}): Promise<RestoreReport> {
  const report: RestoreReport = { restored: [], settled: [], skipped: [] };
  for (const { file, receipt } of await listReceipts(storage)) {
    if (!receipt || !inEditor(receipt, scope)) { continue; }
    const entry: RestoreEntry = { vendor: receipt.vendor, root: receipt.root, relative: receipt.relative, recipe: receipt.recipe, build: receipt.build };
    if (!inScope(receipt, scope)) {
      // Not selected for restore, but a vendor update may have removed the folder: the change left with it, so the
      // receipt records nothing any more.
      const gone = await fs.lstat(path.join(receipt.root, receipt.relative)).then(() => false, (error: NodeJS.ErrnoException) => error.code === "ENOENT" || error.code === "ENOTDIR");
      if (gone) { report.settled.push(entry); await fs.unlink(file).catch(() => undefined); }
      continue;
    }
    const outcome = await restoreOne(receipt, hooks);
    if (outcome === "restored" || outcome === "settled") {
      report[outcome].push(entry);
      await fs.unlink(file).catch(() => undefined);
    } else { report.skipped.push({ ...entry, reason: outcome }); }
  }
  return report;
}

/**
 * Restore every receipt in scope to the vendor's original bytes. Two windows restoring at once are serialized by
 * the pass lock; the second finds nothing left to restore.
 */
export async function restoreReceipts(storage: string, scope: RestoreScope, hooks: RestoreHooks = {}): Promise<RestoreReport> {
  return withStorageLock(passLock(storage), () => restoreReceiptsUnlocked(storage, scope, hooks), 60_000);
}

/** Plain lines for the panel, the output channel and the uninstall log. */
export function describeRestore(report: RestoreReport): string[] {
  const where = (entry: RestoreEntry): string => `${VENDOR_LABELS[entry.vendor]} ${entry.build}: ${entry.relative}`;
  return [
    ...report.restored.map(entry => `Restored ${where(entry)}.`),
    ...report.skipped.map(entry => `Not restored ${where(entry)}: ${entry.reason}`),
  ];
}

/* ------------------------------------------------------------------ */
/*  Editor state shared with the wrapper process and the uninstall script */
/* ------------------------------------------------------------------ */

export const SETTINGS_EXTENSION_PREFIX = "nexus-hub.nexus-hub-settings-";
export interface WrapperSetting { present: boolean; value?: unknown; launcher?: string }
export interface EditorState {
  /** Folder this extension ran from, so the wrapper can tell whether it is still installed. */
  extensionPath?: string;
  /** Previous value of each launch setting Nexus-Hub replaced, and the launcher it wrote there. */
  settings?: Record<string, WrapperSetting>;
  /** Set by the uninstall script: the wrapper passes everything through unchanged. */
  removed?: boolean;
  /** Set by Nexus-Hub: Undo vendor changes. While set, Nexus-Hub changes no vendor file and no launch setting in this editor. */
  vendorChangesOff?: string;
  /** Extension version whose one-time field restore has completed for this editor. */
  fieldRestore?: string;
}
interface EditorStateFile { schema: 1; editors: Record<string, EditorState> }
export const editorStateFile = (storage: string): string => path.join(storage, "wrapper-settings.json");

async function readStateFile(storage: string): Promise<EditorStateFile> {
  try {
    const parsed = JSON.parse(await fs.readFile(editorStateFile(storage), "utf8")) as Partial<EditorStateFile> | null;
    if (parsed && parsed.schema === 1 && parsed.editors && typeof parsed.editors === "object" && !Array.isArray(parsed.editors)) { return { schema: 1, editors: parsed.editors }; }
  } catch { /* No state yet. */ }
  return { schema: 1, editors: {} };
}
const stateKey = (file: EditorStateFile, extensionsRoot: string): string => Object.keys(file.editors).find(key => samePath(key, extensionsRoot)) ?? path.resolve(extensionsRoot);

/** Every editor's state, keyed by its extensions folder. */
export async function readEditorStates(storage: string): Promise<Record<string, EditorState>> {
  return (await readStateFile(storage)).editors;
}

export async function readEditorState(storage: string, extensionsRoot: string): Promise<EditorState> {
  const file = await readStateFile(storage);
  const state = file.editors[stateKey(file, extensionsRoot)];
  return state && typeof state === "object" ? state : {};
}
/** Merge a change into one editor's state. `undefined` removes a key. Serialized so concurrent windows do not lose each other's change. */
export async function updateEditorState(storage: string, extensionsRoot: string, change: (state: EditorState) => EditorState): Promise<EditorState> {
  // Windows that start together all record their state at once; each write is short, so they queue instead of failing.
  return withStorageLock(path.join(storage, "state"), async () => {
    const file = await readStateFile(storage);
    const key = stateKey(file, extensionsRoot);
    const current = file.editors[key];
    const next = change(current && typeof current === "object" ? { ...current } : {});
    file.editors[key] = JSON.parse(JSON.stringify(next)) as EditorState;
    await writeAtomic(editorStateFile(storage), JSON.stringify(file, null, 2) + "\n");
    return file.editors[key]!;
  }, 60_000);
}

/**
 * Drop the state of editors whose extensions folder no longer exists (v4.15.28): an editor folder that is gone, such as
 * a removed worktree, runs no wrapper and restores nothing, so its entry only keeps its launchers alive. Returns the
 * extensions folders that were dropped, or would be with `dryRun`. Every other entry stays byte for byte.
 */
export async function pruneEditorState(storage: string, dryRun = false, gone: (folder: string) => Promise<boolean> = folderGone): Promise<string[]> {
  return withStorageLock(path.join(storage, "state"), async () => {
    const file = await readStateFile(storage);
    const dropped: string[] = [];
    for (const key of Object.keys(file.editors)) { if (await gone(key)) { dropped.push(key); } }
    if (dropped.length && !dryRun) {
      for (const key of dropped) { delete file.editors[key]; }
      await writeAtomic(editorStateFile(storage), JSON.stringify(file, null, 2) + "\n");
    }
    return dropped;
  }, 60_000);
}
const folderGone = (folder: string): Promise<boolean> =>
  fs.stat(folder).then(() => false, (error: NodeJS.ErrnoException) => error.code === "ENOENT" || error.code === "ENOTDIR");

/* ------------------------------------------------------------------ */
/*  Uninstall                                                           */
/* ------------------------------------------------------------------ */

export interface UninstallResult { extensionsRoot: string; storage: string; report: RestoreReport; lines: string[]; skipped?: boolean }
/**
 * What `scripts/uninstall-restore.js` runs after this extension is fully uninstalled. It has no editor API, so it
 * restores vendor files from receipts and marks the editor as removed; the launch settings stay as they are and
 * the wrapper they point to passes everything through unchanged from then on. When another copy of the extension
 * is still installed in the same folder (an update removed an outdated version), nothing is restored.
 */
export async function uninstallRestore(extensionDirectory: string, storage: string, adopt?: (extensionsRoots: string[]) => Promise<string[]>): Promise<UninstallResult> {
  const own = path.resolve(extensionDirectory);
  const extensionsRoot = path.dirname(own);
  // Receipts store the real path of the vendor folder, so a linked extensions folder is matched under both names.
  const real = await fs.realpath(extensionsRoot).catch(() => extensionsRoot);
  const extensionsRoots = samePath(real, extensionsRoot) ? [extensionsRoot] : [extensionsRoot, real];
  const none: RestoreReport = { restored: [], settled: [], skipped: [] };
  let obsolete: Record<string, unknown> = {};
  try { const parsed: unknown = JSON.parse(await fs.readFile(path.join(extensionsRoot, ".obsolete"), "utf8")); if (parsed && typeof parsed === "object") { obsolete = parsed as Record<string, unknown>; } } catch { /* Nothing is marked for removal. */ }
  const others = (await fs.readdir(extensionsRoot).catch(() => [] as string[])).filter(name => name.toLowerCase().startsWith(SETTINGS_EXTENSION_PREFIX) && !samePath(path.join(extensionsRoot, name), own) && !obsolete[name]);
  if (others.length) { return { extensionsRoot, storage, report: none, lines: [`Nexus-Hub Settings is still installed (${others[0]}); nothing was restored.`], skipped: true }; }
  const lines: string[] = [];
  try { await updateEditorState(storage, extensionsRoot, state => ({ ...state, removed: true })); }
  catch (error) { lines.push(`The removal could not be recorded: ${error instanceof Error ? error.message : "unknown error"}`); }
  let report = none;
  try {
    // Recognizing earlier changes writes receipts, so it runs inside the same lock as the restore.
    report = await withStorageLock(passLock(storage), async () => {
      if (adopt) { try { lines.push(...await adopt(extensionsRoots)); } catch (error) { lines.push(`Earlier changes could not be listed: ${error instanceof Error ? error.message : "unknown error"}`); } }
      return restoreReceiptsUnlocked(storage, { extensionsRoots });
    }, 60_000);
    lines.push(...describeRestore(report));
  }
  catch (error) { lines.push(`Vendor files were not restored: ${error instanceof Error ? error.message : "unknown error"} Install Nexus-Hub again and run Nexus-Hub: Undo vendor changes to finish.`); }
  if (!lines.length) { lines.push("No vendor file needed restoring."); }
  const stamp = new Date().toISOString();
  await fs.mkdir(storage, { recursive: true }).then(() => fs.appendFile(path.join(storage, "uninstall-restore.log"), lines.map(line => `${stamp} ${extensionsRoot}: ${line}\n`).join(""))).catch(() => undefined);
  return { extensionsRoot, storage, report, lines };
}
