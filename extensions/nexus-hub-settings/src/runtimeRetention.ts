/**
 * Bounded retention for the folders this extension writes under `~/.nexus-hub` (v4.15.28).
 *
 * Every removal is limited to a path Nexus-Hub can prove it owns: a folder or file name this extension creates,
 * holding the marker file it writes there, that nothing still in use refers to, and (except for the editor state)
 * older than a day. Anything that does not match exactly is left alone. A dry run reports what would be removed.
 *
 * - Vendor backups (`native-ui/<vendor>-<hash>`): removed when the vendor build they back up is gone from disk and no
 *   live receipt names a backup inside them, so a restore can never need them again. An empty folder left by a lock
 *   is removed after a day.
 * - Editor state (`native-ui/wrapper-settings.json`): entries for extensions folders that no longer exist.
 * - Launch folders (`live-effort/<provider>-<hash>` with `bridge.json`): removed when no remaining editor's launch
 *   setting points into them. A launcher that is running cannot be deleted on Windows and is skipped.
 * - Compiled runtimes (`live-effort/runtime-<hash>`): removed when no kept launch folder uses them; the newest stays.
 * - Relay status files (`live-effort/sessions/<pid>-<uuid>.json`): removed when their process is gone.
 * - Pick records (`live-effort/picks`): removed after half a year; their leftover temporary files after a day.
 *
 * This module imports no editor API, so it can be tested and run without an editor.
 */
import * as fs from "node:fs/promises";
import * as path from "node:path";
import { listReceipts, pruneEditorState, readEditorStates, samePath } from "./vendorReceipts";

export const RETENTION_AGE_MS = 24 * 60 * 60 * 1000;
/**
 * Picks are kept far longer than anything else: a confirmation has no time limit, and a window writes each pick into the
 * stored confirmation (`except`) when it next reads it, so only a pick no window has read for half a year can be lost.
 */
export const PICK_RETENTION_MS = 180 * RETENTION_AGE_MS;
const PICK_RECORD = /^(claude|codex)-(fast|approval)-[A-Za-z0-9-]{1,40}\.json(\.\d+\.tmp)?$/;
const VENDOR_FOLDER = /^(claude|codex|cursor)-[a-f0-9]{20}$/;
const LAUNCH_FOLDER = /^(claude|codex)-[a-f0-9]{20}$/;
const RUNTIME_FOLDER = /^runtime-[a-f0-9]{20}$/;
const STATUS_FILE = /^(\d+)-[a-f0-9-]{36}\.json(\.tmp)?$/;

export interface RetentionReport {
  /** Paths removed, or that would be removed in a dry run. */
  removed: string[];
  /** Editor entries dropped from `wrapper-settings.json`. */
  editors: string[];
  /** Paths that matched but could not be removed (for example a launcher in use), with the reason. */
  skipped: { path: string; reason: string }[];
}
export interface RetentionOptions {
  dryRun?: boolean;
  now?: number;
  /** Test seam: whether a process id is running. */
  alive?(pid: number): boolean;
}

const exists = (file: string): Promise<boolean> => fs.lstat(file).then(() => true, () => false);
const age = async (file: string, now: number): Promise<number> => now - (await fs.stat(file)).mtimeMs;
function running(pid: number): boolean {
  try { process.kill(pid, 0); return true; }
  catch (error) { return (error as NodeJS.ErrnoException).code === "EPERM"; }
}

async function remove(target: string, report: RetentionReport, dryRun: boolean): Promise<void> {
  if (dryRun) { report.removed.push(target); return; }
  try { await fs.rm(target, { recursive: true, force: false }); report.removed.push(target); }
  catch (error) { report.skipped.push({ path: target, reason: (error as NodeJS.ErrnoException).code ?? "unknown error" }); }
}

async function vendorBackups(storage: string, report: RetentionReport, options: Required<Pick<RetentionOptions, "dryRun" | "now">>): Promise<void> {
  const receipts = (await listReceipts(storage)).flatMap(item => item.receipt ? [item.receipt] : []);
  for (const entry of await fs.readdir(storage, { withFileTypes: true }).catch(() => [])) {
    if (!entry.isDirectory() || !VENDOR_FOLDER.test(entry.name)) { continue; }
    const folder = path.join(storage, entry.name);
    const names = await fs.readdir(folder).catch(() => [] as string[]);
    if (names.length === 0) {
      if (await age(folder, options.now) > RETENTION_AGE_MS) { await remove(folder, report, options.dryRun); }
      continue;
    }
    let root: unknown;
    try { root = (JSON.parse(await fs.readFile(path.join(folder, "receipt.json"), "utf8")) as { root?: unknown }).root; } catch { continue; }
    if (typeof root !== "string" || !path.isAbsolute(root) || await exists(root)) { continue; }
    const inside = (file: string): boolean => { const relative = path.relative(folder, file); return !relative.startsWith("..") && !path.isAbsolute(relative); };
    if (receipts.some(receipt => inside(receipt.backup) || samePath(receipt.root, root as string))) { continue; }
    await remove(folder, report, options.dryRun);
  }
}

async function liveEffort(directory: string, launchers: string[], report: RetentionReport, options: Required<RetentionOptions>): Promise<void> {
  const keptScripts: string[] = [];
  const runtimes: { folder: string; mtime: number }[] = [];
  for (const entry of await fs.readdir(directory, { withFileTypes: true }).catch(() => [])) {
    const folder = path.join(directory, entry.name);
    if (entry.isDirectory() && RUNTIME_FOLDER.test(entry.name) && await exists(path.join(folder, "proxy.js"))) {
      runtimes.push({ folder, mtime: (await fs.stat(folder)).mtimeMs });
      continue;
    }
    if (!entry.isDirectory() || !LAUNCH_FOLDER.test(entry.name)) { continue; }
    const marker = path.join(folder, "bridge.json");
    let script: unknown;
    try { script = (JSON.parse(await fs.readFile(marker, "utf8")) as { script?: unknown }).script; } catch { continue; }
    const used = launchers.some(launcher => samePath(path.dirname(launcher), folder));
    if (used || await age(marker, options.now) <= RETENTION_AGE_MS) {
      if (typeof script === "string") { keptScripts.push(script); }
      continue;
    }
    await remove(folder, report, options.dryRun);
  }
  const newest = runtimes.reduce<{ folder: string; mtime: number } | undefined>((best, item) => !best || item.mtime > best.mtime ? item : best, undefined);
  for (const runtime of runtimes) {
    const used = runtime === newest || keptScripts.some(script => samePath(path.dirname(script), runtime.folder));
    if (!used && options.now - runtime.mtime > RETENTION_AGE_MS) { await remove(runtime.folder, report, options.dryRun); }
  }
  const picks = path.join(directory, "picks");
  for (const name of await fs.readdir(picks).catch(() => [] as string[])) {
    const match = PICK_RECORD.exec(name);
    if (!match) { continue; }
    const file = path.join(picks, name);
    if (await age(file, options.now) <= (match[3] ? RETENTION_AGE_MS : PICK_RETENTION_MS)) { continue; }
    await remove(file, report, options.dryRun);
  }
  const sessions = path.join(directory, "sessions");
  for (const name of await fs.readdir(sessions).catch(() => [] as string[])) {
    const match = STATUS_FILE.exec(name);
    if (!match) { continue; }
    const file = path.join(sessions, name);
    if (options.alive(Number(match[1])) || await age(file, options.now) <= RETENTION_AGE_MS) { continue; }
    await remove(file, report, options.dryRun);
  }
}

/** Apply the retention rules above to `hub` (the `~/.nexus-hub` folder). Never throws; problems are reported as skipped. */
export async function pruneRuntime(hub: string, options: RetentionOptions = {}): Promise<RetentionReport> {
  const settled: Required<RetentionOptions> = { dryRun: options.dryRun ?? false, now: options.now ?? Date.now(), alive: options.alive ?? running };
  const report: RetentionReport = { removed: [], editors: [], skipped: [] };
  const storage = path.join(hub, "native-ui");
  try { report.editors = await pruneEditorState(storage, settled.dryRun); }
  catch (error) { report.skipped.push({ path: path.join(storage, "wrapper-settings.json"), reason: error instanceof Error ? error.message : "unreadable" }); }
  try {
    const states = await readEditorStates(storage);
    const launchers = Object.entries(states)
      .filter(([root]) => !report.editors.some(dropped => samePath(dropped, root)))
      .flatMap(([, state]) => Object.values(state.settings ?? {}).flatMap(setting => typeof setting?.launcher === "string" ? [setting.launcher] : []));
    await vendorBackups(storage, report, settled);
    await liveEffort(path.join(hub, "live-effort"), launchers, report, settled);
  } catch (error) { report.skipped.push({ path: hub, reason: error instanceof Error ? error.message : "unreadable" }); }
  return report;
}
