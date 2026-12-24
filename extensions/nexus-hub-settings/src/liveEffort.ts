import * as fs from "node:fs/promises";
import * as fsSync from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { createHash, randomUUID } from "node:crypto";
import * as vscode from "vscode";
import { installRoot } from "./cliBridge";
import { execFileToExit } from "./offThreadExec";
import { APPROVAL_TARGETS_FILE, PICK_FILE, RELAY_GENERATION, effort, resolveVendorBinary, withinMode, type Provider, type ProxyConfig } from "./liveEffortProxy";
import { GRANT_TTL_MS, GrantAuthority, GrantMirror, MAX_CLOCK_AHEAD_MS, MAX_EXCEPT, controlDirectory, type GrantKind, type GrantProvider } from "./grants";
import { CONFIRMATIONS_KEY, parseConfirmed, type Confirmed, type SecretStore } from "./confirmations";
import type { ApprovalTargets } from "./viewModel";
import { pruneRuntime } from "./runtimeRetention";
import { readEditorState, updateEditorState, type WrapperSetting } from "./vendorReceipts";
import { connectionCheckIssue } from "./viewModel";

const digest = (value: string | Buffer): string => createHash("sha256").update(value).digest("hex");
const owned = (root: string, file: unknown): file is string => typeof file === "string" && path.relative(root, file) !== "" && !path.relative(root, file).startsWith("..") && !path.isAbsolute(path.relative(root, file));
const exists = async (file: string): Promise<boolean> => { try { return (await fs.stat(file)).isFile(); } catch { return false; } };
/** Fast or the approval mode of one session: requested, acknowledged, in effect (read-back only), and why not. */
export interface LiveFieldRow { requested: string | null; acknowledged: boolean | null; effective: string | null; note: string | null }
/** One connected session or thread. A field the relay did not record, such as one from an older relay, is null. */
export interface LiveSessionRow {
  provider: Provider;
  session: string | null;
  requested: string | null;
  acknowledged: boolean | null;
  effective: string | null;
  manual: boolean | null;
  stale: boolean | null;
  fast?: LiveFieldRow | null;
  approval?: LiveFieldRow | null;
}
export interface LiveEffortSummary {
  connected: number;
  /** Connected sessions per provider, so one provider's sessions are never counted for the other. */
  byProvider?: Partial<Record<Provider, number>>;
  /** Providers whose launch setting could not be installed this window, so no relay reaches them. */
  failed?: Provider[];
  /** Providers whose relay is installed and configured in this window (it connects when a chat starts). */
  installed?: Provider[];
  applied: number;
  /** One row per connected session, from the relay status records. Display data only: a same-user process can write them. */
  sessions?: LiveSessionRow[];
  reloadRequired: boolean;
  missing?: string[];
  error?: string;
  /** When the saved effort takes effect. A live change is stated only for sessions that confirmed it by read-back. */
  timing?: string;
}
export const NEXT_SESSION = "Applies at the next session.";
/** Honest timing: without a read-back from a connected session, a saved default is a next-session change. */
export function effortTiming(connected: number, applied: number, _claudeConnected = 0): string {
  const sessions = `${connected} connected session${connected === 1 ? "" : "s"}`;
  // An acknowledgment says the session accepted the request; the value in effect is reported separately.
  if (connected > 0 && applied >= connected) { return `Acknowledged by read-back in ${sessions}. That is an acknowledgment, not the value in effect; each session's own value is listed beside it. New sessions start with the saved effort.`; }
  if (connected > 0) { return `${NEXT_SESSION} ${applied} of ${sessions} acknowledged it by read-back; an acknowledgment is not the value in effect.`; }
  return NEXT_SESSION;
}
const text = (value: unknown, max = 40): string | null => typeof value === "string" && value ? value.slice(0, max) : null;
const flag = (value: unknown): boolean | null => typeof value === "boolean" ? value : null;
const fieldRow = (value: unknown): LiveFieldRow | null => {
  if (!value || typeof value !== "object" || Array.isArray(value)) { return null; }
  const item = value as Record<string, unknown>;
  const requested = text(item.requested, 60);
  return requested ? { requested, acknowledged: flag(item.acknowledged), effective: text(item.effective, 60), note: text(item.note, 140) } : null;
};
/** The rows of one status record. Status records are display data: a process running as the user can write them, so nothing here is a security fact. */
export function sessionRows(state: { provider?: Provider; requested?: unknown; applied?: unknown; entries?: unknown }): LiveSessionRow[] {
  const provider = state.provider as Provider;
  const entries = state.entries && typeof state.entries === "object" && !Array.isArray(state.entries) ? Object.entries(state.entries as Record<string, unknown>) : [];
  const rows = entries.slice(0, 64).flatMap(([key, entry]): LiveSessionRow[] => {
    if (!/^[A-Za-z0-9-]{1,40}$/.test(key) || !entry || typeof entry !== "object") { return []; }
    const item = entry as Record<string, unknown>;
    return [{ provider, session: key.slice(0, 8), requested: text(item.requested), acknowledged: flag(item.acknowledged), effective: text(item.effective), manual: flag(item.manual), stale: flag(item.stale), ...(fieldRow(item.fast) ? { fast: fieldRow(item.fast) } : {}), ...(fieldRow(item.approval) ? { approval: fieldRow(item.approval) } : {}) }];
  });
  if (rows.length) { return rows; }
  return [{ provider, session: null, requested: text(state.requested), acknowledged: flag(state.applied), effective: null, manual: null, stale: null }];
}
/** The documented settings file that carries each vendor's effort default for new sessions (layer 1 of the capability matrix). */
export function nextSessionSettings(env: NodeJS.ProcessEnv, home: string): Record<Provider, { file: string; key: string; label: string }> {
  const folder = (name: string, fallback: string): string => { const value = env[name]?.trim(); return value && path.isAbsolute(value) ? value : path.join(home, fallback); };
  return {
    claude: { file: path.join(folder("CLAUDE_CONFIG_DIR", ".claude"), "settings.json"), key: "effortLevel", label: "Claude Code" },
    codex: { file: path.join(folder("CODEX_HOME", ".codex"), "config.toml"), key: "model_reasoning_effort", label: "Codex" },
  };
}
/** A line naming each settings file that cannot be written, so a default that was not saved is never passed off as saved. */
export async function unwritableSettings(providers: Provider[], env: NodeJS.ProcessEnv = process.env, home: string = os.homedir()): Promise<string[]> {
  const lines: string[] = [];
  const files = nextSessionSettings(env, home);
  for (const provider of providers) {
    const { file, key, label } = files[provider];
    let writable = true;
    try { await fs.access(file, fs.constants.W_OK); }
    catch (error) {
      // A file that does not exist yet is created on the first save, when its folder allows that.
      if ((error as NodeJS.ErrnoException).code === "ENOENT") {
        const parent = await fs.stat(path.dirname(file)).catch((missing: NodeJS.ErrnoException) => missing.code === "ENOENT" ? null : undefined);
        // No folder yet: the first save creates it. Anything that is not a writable folder cannot hold the file.
        writable = parent === null || (!!parent && parent.isDirectory() && await fs.access(path.dirname(file), fs.constants.W_OK).then(() => true, () => false));
      }
      else { writable = false; }
    }
    if (!writable) { lines.push(`${label}: the settings file ${file} cannot be written, so ${key} for new sessions was not saved there.`); }
  }
  return lines;
}
/**
 * `stalled` names providers that started from an incomplete runtime before this activation repaired their launcher.
 * `restartable` names providers that were already running when this activation wrote their launch setting: they read
 * the previous value once, so their process runs the previous launcher until it starts again. `reconnecting` holds the
 * providers being restarted for that reason right now, so the panel does not report them as unreachable meanwhile.
 */
export interface LiveEffortBridge { directory: string; stalled: string[]; restartable: Provider[]; reconnecting: Set<Provider>; summary(): Promise<LiveEffortSummary> }

export interface ReconnectDeps {
  /** The vendor's own restart of its process; it reads the launch setting again. */
  restart(provider: Provider): Promise<unknown>;
  /** True once the vendor lifecycle hook for the provider is loaded in this window. */
  ready(provider: Provider): boolean;
  /** Seconds since this extension host started. A restart is made only at window start, when no turn can be running. */
  windowAge(): number;
  log(line: string): void;
  wait(ms: number): Promise<void>;
}
export const RECONNECT_WINDOW_SECONDS = 180, RECONNECT_WAIT_MS = 60_000;
/**
 * After an upgrade or a first install the vendor process of a provider that was already running still uses the
 * launcher it read at window start. One restart at window start, through the vendor's own recovery path, makes it read
 * the new launcher, so a single window reload is enough. Nothing is restarted later in a session: a running turn
 * would be cut. A provider whose lifecycle hook never loads stays on the window-reload instruction.
 */
export async function reconnectProviders(bridge: Pick<LiveEffortBridge, "restartable" | "reconnecting">, deps: ReconnectDeps): Promise<Provider[]> {
  const done: Provider[] = [];
  if (deps.windowAge() > RECONNECT_WINDOW_SECONDS) { return done; }
  // Claude Code reads its process wrapper each time a chat starts a process, so only Codex needs this.
  const wanted = bridge.restartable.filter((provider) => provider === "codex");
  for (const provider of wanted) { bridge.reconnecting.add(provider); }
  try {
    for (const provider of wanted) {
      const end = Date.now() + RECONNECT_WAIT_MS;
      while (!deps.ready(provider) && Date.now() < end) { await deps.wait(500); }
      if (!deps.ready(provider)) { deps.log(`${provider}: its restart hook did not load; a window reload connects it.`); continue; }
      try { await deps.restart(provider); done.push(provider); deps.log(`${provider}: restarted once so it starts through the new launcher.`); }
      catch (error) { deps.log(`${provider}: could not restart (${error instanceof Error ? error.message : "unknown reason"}); a window reload connects it.`); }
    }
  } finally { for (const provider of wanted) { bridge.reconnecting.delete(provider); } }
  return done;
}

async function immutable(file: string, content: Buffer | string): Promise<void> {
  try { await fs.writeFile(file, content, { flag: "wx" }); }
  catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") { throw error; }
    if (digest(await fs.readFile(file)) !== digest(content)) { throw new Error("A Nexus live-effort runtime file was changed. Its current contents were preserved."); }
  }
}

/**
 * The proxy runs outside the extension folder, so it needs every local module it loads.
 * Following `require("./x")` in the compiled output keeps the copy complete when the proxy gains an import.
 */
async function proxyModules(out: string): Promise<Map<string, Buffer>> {
  const modules = new Map<string, Buffer>();
  const pending = ["liveEffortProxy.js"];
  while (pending.length) {
    const name = pending.shift()!;
    if (modules.has(name)) { continue; }
    const content = await fs.readFile(path.join(out, name));
    modules.set(name, content);
    for (const [, local] of content.toString("utf8").matchAll(/require\("\.\/([\w.-]+)"\)/g)) { pending.push(local!.endsWith(".js") ? local! : local + ".js"); }
  }
  return modules;
}

/** The wrapper's Node files, copied outside the extension folder so a running session survives an extension update. Used on macOS and Linux, where the launcher is a shell script written per launch setting. */
export async function preparePortableRuntime(extension: string, directory: string): Promise<{ script: string }> {
  const modules = await proxyModules(path.join(extension, "out"));
  const build = path.join(directory, "runtime-" + digest(Buffer.concat([...modules].flatMap(([name, content]) => [Buffer.from(name), content]))).slice(0, 20));
  await fs.mkdir(build, { recursive: true });
  const script = path.join(build, "proxy.js");
  for (const [name, content] of modules) { await immutable(name === "liveEffortProxy.js" ? script : path.join(build, name), content); }
  return { script };
}
const shellQuote = (value: string): string => "'" + value.replace(/'/g, "'\\''") + "'";
/**
 * The macOS and Linux launcher: starts the editor runtime as Node with the wrapper script and replaces itself with
 * it, so the vendor's streams reach the wrapper directly. `$PPID` is the editor process that started the vendor.
 */
export function shellLauncher(runtime: string, script: string, configuration: string): string {
  return ["#!/bin/sh", "# Nexus-Hub live-effort launcher. No shell expansion of arguments, no terminal, no credentials.", `NEXUS_EFFORT_CLIENT_PID="$PPID" ELECTRON_RUN_AS_NODE=1 exec ${shellQuote(runtime)} ${shellQuote(script)} ${shellQuote(configuration)} "$@"`, ""].join("\n");
}

export const INSPECT_FIRST_TIMEOUT_MS = 15000, INSPECT_TIMEOUT_MS = 5000, INSPECT_REPAIR_AFTER = 2, INSPECT_REPORT_AFTER = 3;

/** Why one connection check failed, in plain words. */
export function inspectionFailure(failure: unknown, limit: number): string {
  const detail = failure as { killed?: boolean; signal?: string | null; code?: string | number };
  if (detail?.killed || detail?.signal) { return `it did not answer within ${Math.round(limit / 1000)} seconds`; }
  if (detail?.code === "ENOENT") { return "its launcher program is missing"; }
  if (detail?.code === "EPERM" || detail?.code === "EACCES") { return "Windows refused to run its launcher program"; }
  if (typeof detail?.code === "number") { return `it stopped with exit code ${detail.code}`; }
  return "it could not be started";
}

/** The same proxy modules, read synchronously: the early re-point below must not wait for anything. */
function proxyModulesSync(out: string): Map<string, Buffer> {
  const modules = new Map<string, Buffer>();
  const pending = ["liveEffortProxy.js"];
  while (pending.length) {
    const name = pending.shift()!;
    if (modules.has(name)) { continue; }
    const content = fsSync.readFileSync(path.join(out, name));
    modules.set(name, content);
    for (const [, local] of content.toString("utf8").matchAll(/require\("\.\/([\w.-]+)"\)/g)) { pending.push(local!.endsWith(".js") ? local! : local + ".js"); }
  }
  return modules;
}
/** Writes this build's relay files into their content-addressed runtime folder (the one the async prepare functions use) and returns the relay script. */
function stageRuntimeSync(extension: string, directory: string, windows: boolean): string {
  const modules = proxyModulesSync(path.join(extension, "out"));
  const parts = [...modules].flatMap(([name, content]) => [Buffer.from(name), content]);
  const source = windows ? fsSync.readFileSync(path.join(extension, "media", "effort-launcher.cs")) : undefined;
  const build = path.join(directory, "runtime-" + digest(Buffer.concat(source ? [source, ...parts] : parts)).slice(0, 20));
  fsSync.mkdirSync(build, { recursive: true });
  const script = path.join(build, "proxy.js");
  for (const [name, content] of modules) {
    const file = name === "liveEffortProxy.js" ? script : path.join(build, name);
    try { fsSync.writeFileSync(file, content, { flag: "wx" }); }
    catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "EEXIST") { throw error; }
      if (digest(fsSync.readFileSync(file)) !== digest(content)) { throw new Error("A Nexus live-effort runtime file was changed. Its current contents were preserved."); }
    }
  }
  return script;
}
/**
 * A vendor extension reads its launch setting once, at window start, and may do so before this extension has written a new
 * one. So the launch folder the setting already names (an earlier release's) is pointed at this build's relay first, before
 * anything else runs: whichever of the two reads first, the process that starts runs this build's relay. Only a folder
 * this extension owns, whose configuration names a relay inside the runtime folder, is changed; the launcher program in it
 * is not touched. Returns the providers whose folder was changed.
 */
export function repointLaunchers(extension: string, directory: string, current: Partial<Record<Provider, unknown>>, windows: boolean = process.platform === "win32"): Provider[] {
  const changed: Provider[] = [];
  let script: string | undefined;
  for (const provider of ["claude", "codex"] as const) {
    const launcher = current[provider];
    if (!owned(directory, launcher)) { continue; }
    const configuration = path.join(path.dirname(launcher), "bridge.json");
    try {
      const old = JSON.parse(fsSync.readFileSync(configuration, "utf8")) as Record<string, unknown>;
      if (old.provider !== provider || !owned(directory, old.script)) { continue; }
      script ??= stageRuntimeSync(extension, directory, windows);
      if (old.script === script && old.runtime === process.execPath) { continue; }
      const temporary = `${configuration}.${randomUUID()}.tmp`;
      fsSync.writeFileSync(temporary, JSON.stringify({ ...old, script, runtime: process.execPath }), { flag: "wx" });
      fsSync.renameSync(temporary, configuration);
      if (!windows) {
        const shell = path.join(path.dirname(launcher), "bridge"), temporaryShell = `${shell}.${randomUUID()}.tmp`;
        fsSync.writeFileSync(temporaryShell, shellLauncher(process.execPath, script, configuration), { flag: "wx", mode: 0o755 });
        fsSync.renameSync(temporaryShell, shell);
      }
      changed.push(provider);
    } catch { /* Not ours, unreadable or half written: the normal install that follows handles it. */ }
  }
  return changed;
}

/** Immutable runtime files survive extension updates. Existing customized files are never overwritten. */
export async function prepareWindowsRuntime(extension: string, directory: string): Promise<{ launcher: string; script: string }> {
  const modules = await proxyModules(path.join(extension, "out"));
  const source = await fs.readFile(path.join(extension, "media", "effort-launcher.cs"));
  const build = path.join(directory, "runtime-" + digest(Buffer.concat([source, ...[...modules].flatMap(([name, content]) => [Buffer.from(name), content])])).slice(0, 20));
  await fs.mkdir(build, { recursive: true });
  const scriptPath = path.join(build, "proxy.js"), sourcePath = path.join(build, "launcher.cs"), launcher = path.join(build, "launcher.exe"), receipt = path.join(build, "launcher.sha256");
  await immutable(sourcePath, source);
  for (const [name, content] of modules) { await immutable(name === "liveEffortProxy.js" ? scriptPath : path.join(build, name), content); }
  if (!(await exists(launcher))) {
    const windows = process.env.SystemRoot ?? "C:\\Windows";
    const compiler = [path.join(windows, "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe"), path.join(windows, "Microsoft.NET", "Framework", "v4.0.30319", "csc.exe")];
    const command = (await Promise.all(compiler.map(async (candidate) => await exists(candidate) ? candidate : null))).find(Boolean);
    if (!command) { throw new Error("The Windows .NET launcher compiler is unavailable."); }
    const temporary = path.join(build, `launcher-${randomUUID()}.exe`);
    try {
      await execFileToExit(command, ["/nologo", "/target:exe", "/optimize+", "/r:System.Web.Extensions.dll", `/out:${temporary}`, sourcePath], { windowsHide: true, timeout: 30000, maxBuffer: 1_000_000 });
      try { await fs.copyFile(temporary, launcher, fs.constants.COPYFILE_EXCL); }
      catch (error) { if ((error as NodeJS.ErrnoException).code !== "EEXIST") { throw error; } }
      await immutable(receipt, digest(await fs.readFile(launcher)));
    } finally { await fs.unlink(temporary).catch(() => undefined); }
  }
  // Concurrent editor startup can reach the executable just before its receipt is published.
  for (let attempt = 0; !(await exists(receipt)) && attempt < 20; attempt++) { await new Promise((resolve) => setTimeout(resolve, 50)); }
  if ((await fs.readFile(receipt, "utf8")) !== digest(await fs.readFile(launcher))) { throw new Error("The Nexus live-effort launcher was changed. It was preserved."); }
  return { launcher, script: scriptPath };
}

/**
 * A provider that started before this activation used the launcher it was configured with then. When that
 * launcher's proxy requires a local module its runtime folder lacks, the provider's process already failed and
 * does not restart itself, so only a window reload connects it. Each runtime is judged by its own imports, so an
 * older build that never needed a newer module is not reported.
 */
export async function startedFromIncompleteRuntime(previousLauncher: unknown, directory: string): Promise<boolean> {
  if (!owned(directory, previousLauncher)) { return false; }
  let script: unknown;
  try { script = (JSON.parse(await fs.readFile(path.join(path.dirname(previousLauncher), "bridge.json"), "utf8")) as { script?: unknown }).script; }
  catch { return false; }
  if (!owned(directory, script)) { return false; }
  const runtime = path.dirname(script), seen = new Set<string>(), pending = [path.basename(script)];
  while (pending.length) {
    const name = pending.shift()!;
    if (seen.has(name)) { continue; }
    seen.add(name);
    let content: string;
    try { content = await fs.readFile(path.join(runtime, name), "utf8"); } catch { return true; }
    for (const [, local] of content.matchAll(/require\("\.\/([\w.-]+)"\)/g)) { pending.push(local!.endsWith(".js") ? local! : local + ".js"); }
  }
  return false;
}

const WRAPPER_PROVIDERS: { provider: Provider; extension: string; setting: string }[] = [
  { provider: "claude", extension: "anthropic.claude-code", setting: "claudeCode.claudeProcessWrapper" },
  { provider: "codex", extension: "openai.chatgpt", setting: "chatgpt.cliExecutable" },
];
type WrapperContext = Pick<vscode.ExtensionContext, "extensionUri" | "globalState">;
/** The editor's extensions folder: the key under which this editor's state is mirrored for the wrapper and the uninstall script. */
export const editorExtensionsRoot = (context: Pick<vscode.ExtensionContext, "extensionUri">): string => path.dirname(context.extensionUri.fsPath);

/**
 * Put each launch setting that points at a Nexus-Hub wrapper back to the value recorded before Nexus-Hub changed it.
 * A setting the user changed afterwards is not Nexus-Hub's and stays as it is.
 */
export async function resetWrapperSettings(context: WrapperContext): Promise<string[]> {
  const hub = installRoot(process.env, os.homedir());
  const directory = path.join(hub, "live-effort"), storage = path.join(hub, "native-ui");
  const mirrored = (await readEditorState(storage, editorExtensionsRoot(context)).catch(() => ({} as { settings?: Record<string, WrapperSetting> }))).settings ?? {};
  const lines: string[] = [];
  for (const { setting } of WRAPPER_PROVIDERS) {
    const config = vscode.workspace.getConfiguration();
    const current = config.inspect<unknown>(setting)?.globalValue;
    if (!owned(directory, current)) { continue; }
    const key = `live-effort-original:${setting}`;
    const saved = context.globalState.get<{ present: boolean; value?: unknown }>(key) ?? mirrored[setting];
    const previous = saved?.present && !owned(directory, saved.value) ? saved.value : undefined;
    try {
      await config.update(setting, previous, vscode.ConfigurationTarget.Global);
      await context.globalState.update(key, undefined);
      lines.push(`Reset ${setting} to ${previous === undefined ? "its default (not set)" : "its previous value"}.`);
    } catch (error) { lines.push(`Not reset ${setting}: ${error instanceof Error ? error.message : "the editor refused the change"}. Remove it in the editor's settings.`); }
  }
  await updateEditorState(storage, editorExtensionsRoot(context), (state) => ({ ...state, settings: undefined })).catch(() => undefined);
  return lines;
}

export async function installLiveEffort(context: vscode.ExtensionContext): Promise<LiveEffortBridge | undefined> {
  const providers = WRAPPER_PROVIDERS;
  const available = providers.map((item) => ({ ...item, installed: vscode.extensions?.getExtension(item.extension) })).filter((item) => item.installed);
  if (!available.length || !vscode.workspace.isTrusted || vscode.env.remoteName) { return undefined; }
  const windows = process.platform === "win32";
  const hub = installRoot(process.env, os.homedir());
  const directory = path.join(hub, "live-effort");
  const storage = path.join(hub, "native-ui");
  // After Nexus-Hub: Undo vendor changes, no launch setting is written until the user turns vendor changes back on.
  if ((await readEditorState(storage, editorExtensionsRoot(context)).catch(() => ({} as { vendorChangesOff?: string }))).vendorChangesOff) { return undefined; }
  const mirror: Record<string, WrapperSetting> = {};
  const statuses = path.join(directory, "sessions");
  let reloadRequired = false, setupError: string | undefined;
  const failedProviders = new Set<Provider>();
  let inspector: string | undefined, inspectedAt = 0, unbridged: Provider[] = [];
  // The connection check is retried before it is reported: a just-compiled launcher is often slow on its first run
  // (antivirus scans it), so one slow answer is not a fault. A run of failures rebuilds a missing launcher once.
  let inspections = 0, inspectFailures = 0, inspectFailure = "", inspectRepaired = false;
  const stalled: string[] = [];
  const restartable: Provider[] = [];
  const reconnecting = new Set<Provider>();
  // Bounded retention (v4.15.28): old vendor backups, launch folders, runtimes and relay status files that nothing
  // uses any more are removed before this window writes its own. It never throws and touches only owned paths.
  await pruneRuntime(hub).catch(() => undefined);
  try {
    await fs.mkdir(statuses, { recursive: true });
    // Windows needs a native executable in the launch setting; macOS and Linux run a shell script.
    const runtime: { launcher?: string; script: string } = windows ? await prepareWindowsRuntime(context.extensionUri.fsPath, directory) : await preparePortableRuntime(context.extensionUri.fsPath, directory);
    inspector = runtime.launcher;
    for (const item of available) {
      try {
      const config = vscode.workspace.getConfiguration();
      const layers = config.inspect<unknown>(item.setting);
      if (layers?.workspaceValue !== undefined || layers?.workspaceFolderValue !== undefined) { throw new Error(`A workspace overrides ${item.setting}; its launch setting was preserved.`); }
      const previous = layers?.globalValue;
      if (previous !== undefined && previous !== "" && !owned(directory, previous)) {
        const saved = context.globalState.get<{ present: boolean; value?: unknown }>(`live-effort-original:${item.setting}`);
        if (saved !== undefined) { throw new Error(`A custom ${item.provider} launch setting is configured; it was preserved.`); }
      }
      const backup = `live-effort-original:${item.setting}`;
      if (context.globalState.get(backup) === undefined && !owned(directory, previous)) { await context.globalState.update(backup, { present: previous !== undefined, value: previous }); }
      const original = context.globalState.get<{ present: boolean; value?: unknown }>(backup);
      if (item.provider === "claude" && typeof original?.value === "string" && original.value.trim()) { throw new Error("A custom Claude process wrapper is already configured; it was preserved."); }
      // The user's own Codex executable stays the target. A vendor binary is never stored: the wrapper finds the
      // newest installed vendor folder at every start, so a vendor update cannot leave a path to a removed folder.
      const custom = item.provider === "codex" && typeof original?.value === "string" && original.value.trim() ? original.value : undefined;
      const vendor = { extensionsRoot: path.dirname(item.installed!.extensionPath), id: item.extension };
      if (custom !== undefined) { if (!path.isAbsolute(custom) || !(await exists(custom))) { throw new Error(`The ${item.provider} native executable is unavailable.`); } }
      else { const found = resolveVendorBinary(item.provider, vendor); if ("error" in found) { throw new Error(`The ${item.provider} native executable is unavailable: ${found.error}`); } }
      const configuration: ProxyConfig & { runtime: string; script: string } = { provider: item.provider, ...(custom !== undefined ? { target: custom } : { vendor }), preferences: path.join(hub, "preferences.json"), statusDirectory: statuses, modelsCache: path.join(process.env.CODEX_HOME || path.join(os.homedir(), ".codex"), "models_cache.json"), runtime: process.execPath, script: runtime.script };
      const serialized = JSON.stringify(configuration);
      const profile = digest(context.globalStorageUri.fsPath + serialized).slice(0, 20);
      const launchDirectory = path.join(directory, `${item.provider}-${profile}`);
      await fs.mkdir(launchDirectory, { recursive: true });
      const executable = path.join(launchDirectory, windows ? "bridge.exe" : "bridge");
      await immutable(path.join(launchDirectory, "bridge.json"), serialized);
      if (runtime.launcher) { await immutable(executable, await fs.readFile(runtime.launcher)); }
      else { await immutable(executable, shellLauncher(process.execPath, runtime.script, path.join(launchDirectory, "bridge.json"))); await fs.chmod(executable, 0o755); }
      // The uninstall script has no editor API: the previous value is mirrored to a file before the setting changes.
      mirror[item.setting] = { present: !!original?.present, value: original?.value, launcher: executable };
      await updateEditorState(storage, editorExtensionsRoot(context), (state) => ({ ...state, extensionPath: context.extensionUri.fsPath, removed: undefined, settings: { ...state.settings, ...mirror } }));
      if (previous !== executable) {
        if (item.installed!.isActive && await startedFromIncompleteRuntime(previous, directory)) { stalled.push(item.provider === "claude" ? "Claude Code" : "Codex"); }
        await config.update(item.setting, executable, vscode.ConfigurationTarget.Global); reloadRequired ||= !!item.installed!.isActive;
        if (item.installed!.isActive) { restartable.push(item.provider); }
      }
      } catch (error) { failedProviders.add(item.provider); setupError ??= error instanceof Error ? error.message : "A native live-effort connection could not be installed."; }
    }
  } catch (error) { for (const item of available) { failedProviders.add(item.provider); } setupError = error instanceof Error ? error.message : "The live effort bridge could not be installed."; }
  return {
    directory: statuses,
    stalled,
    restartable,
    reconnecting,
    async summary(): Promise<LiveEffortSummary> {
      let connected = 0, applied = 0, error = setupError;
      const sessions: LiveSessionRow[] = [];
      const seen = new Set<Provider>();
      const outdated = new Set<Provider>();
      const byProvider: Partial<Record<Provider, number>> = {};
      let requested: unknown;
      try { requested = (JSON.parse(await fs.readFile(path.join(hub, "preferences.json"), "utf8")) as { default_effort?: unknown }).default_effort; } catch { /* The settings engine reports an unreadable preference. */ }
      for (const file of await fs.readdir(statuses).catch(() => [])) {
        if (!/^\d+-[a-f0-9-]+\.json$/.test(file)) { continue; }
        try {
          const metadata = await fs.stat(path.join(statuses, file));
          if (!metadata.isFile() || metadata.size > 65536) { continue; }
          const state = JSON.parse(await fs.readFile(path.join(statuses, file), "utf8")) as { pid?: number; childPid?: number; clientPid?: number; provider?: Provider; requested?: unknown; applied?: boolean; sessions?: number; error?: string; entries?: unknown; relay?: unknown };
          if (state.clientPid !== process.pid || !available.some((item) => item.provider === state.provider)) { continue; }
          if (!Number.isInteger(state.pid) || !Number.isInteger(state.childPid) || state.pid! <= 0 || state.childPid! <= 0) { continue; }
          process.kill(state.pid!, 0); process.kill(state.childPid!, 0);
          seen.add(state.provider!);
          // A relay of an earlier release keeps its old code until its window reloads: it is not a connection this build controls.
          if (!(typeof state.relay === "number" && state.relay >= RELAY_GENERATION)) { outdated.add(state.provider!); }
          const count = Number.isInteger(state.sessions) && state.sessions! > 0 && state.sessions! <= 10000 ? state.sessions! : 0;
          connected += count;
          byProvider[state.provider!] = (byProvider[state.provider!] ?? 0) + count;
          if (count > 0) { sessions.push(...sessionRows(state)); }
          if (effort(requested) && state.requested === requested && state.applied) { applied += count; }
          if (typeof state.error === "string" && state.error) { error = state.error.slice(0, 500); }
        } catch { /* Stale, partial or unreadable status records do not represent connected sessions. */ }
      }
      if (inspector && Date.now() - inspectedAt > 1000) {
        inspectedAt = Date.now();
        try {
          const limit = inspections++ === 0 ? INSPECT_FIRST_TIMEOUT_MS : INSPECT_TIMEOUT_MS;
          const result = await execFileToExit(inspector, ["--nexus-editor-connections", String(process.pid)], { windowsHide: true, timeout: limit, maxBuffer: 4096 }).catch((failure: unknown) => { throw new Error(inspectionFailure(failure, limit)); });
          let clients: unknown;
          try { clients = JSON.parse(result.stdout); } catch { clients = undefined; }
          if (!Array.isArray(clients)) { throw new Error("it returned an answer Nexus Hub could not read"); }
          unbridged = clients.filter((client): client is Provider => client === "claude" || client === "codex");
          inspectFailures = 0;
        } catch (failure) {
          inspectFailures++;
          inspectFailure = failure instanceof Error ? failure.message : "it failed";
          if (inspectFailures === INSPECT_REPAIR_AFTER && !inspectRepaired && windows) {
            inspectRepaired = true;
            // A launcher removed after startup (for example by antivirus) is compiled again; a changed one is preserved.
            inspector = await prepareWindowsRuntime(context.extensionUri.fsPath, directory).then((runtime) => runtime.launcher, () => inspector);
          }
        }
      }
      if (inspectFailures >= INSPECT_REPORT_AFTER) { error ??= connectionCheckIssue(inspectFailure); }
      // A provider is also missing while one of its relays is older than this build: the panel then asks for a window reload.
      const missing = available.filter((item) => !reconnecting.has(item.provider) && (unbridged.includes(item.provider) || outdated.has(item.provider))).map((item) => item.provider === "claude" ? "Claude Code" : "Codex");
      // A settings file that cannot be written is named: the default for new sessions was not saved there.
      error ??= (await unwritableSettings(available.map((item) => item.provider)))[0];
      return { connected, byProvider, failed: [...failedProviders], installed: available.map((item) => item.provider).filter((provider) => !failedProviders.has(provider)), applied, ...(sessions.length ? { sessions } : {}), reloadRequired: missing.length > 0 || (reloadRequired && !seen.size && reconnecting.size === 0), missing, timing: effortTiming(connected, applied, byProvider.claude ?? 0), ...error ? { error } : {} };
    },
  };
}

/** One looser value a person is about to confirm. `value` is `on` for Fast, a Claude mode, or `<policy>|<sandbox>` for Codex. */
export interface GrantSpec { kind: GrantKind; provider: GrantProvider; value: string }
/**
 * The extension host's side of the live channel. `issue` signs grants and must be called only after the host's own
 * confirmation modal returned a click; nothing the panel page sends reaches it. The private key lives in this
 * object's memory and is never written.
 */
export interface LiveControl {
  /** `choice` is the panel value the person confirmed (`on`, or an approval mode); it stays confirmed until it changes. */
  issue(grants: GrantSpec[], choice?: string): void;
  /** End every grant of one kind: a stricter value was chosen. */
  revoke(kind: GrantKind): void;
  /**
   * The values a successful engine read holds now (`""`: not set). A kept confirmation is signed only while it matches;
   * one of any other value is forgotten and `targets` is published so loosened chats tighten. `undefined` means not known.
   */
  keep?(current: { fast?: string; approval?: string; readAt?: number; targets?: ApprovalTargets }): void;
  /** Tell the relays which approval values Nexus wants (a plain file; a looser value still needs a grant). */
  publishApprovals(targets: ApprovalTargets | null): void;
  dispose(): void;
}
/** How often this window looks for a confirmation another window signed; the relays poll every 500 ms. */
export const MIRROR_INTERVAL_MS = 500;
interface LeftPick { provider: Provider; chat: string; kind: GrantKind; at: number; file: string }
/** The picks any relay left, whichever window it served and whether it still runs. A record can only restrict. */
function readPicks(directory: string): LeftPick[] {
  const picks: LeftPick[] = [];
  let names: string[] = [];
  try { names = fsSync.readdirSync(directory); } catch { return picks; }
  for (const name of names) {
    const match = PICK_FILE.exec(name);
    if (!match) { continue; }
    try {
      const file = path.join(directory, name), metadata = fsSync.lstatSync(file);
      if (!metadata.isFile() || metadata.size > 200) { continue; }
      const { at } = JSON.parse(fsSync.readFileSync(file, "utf8")) as { at?: unknown };
      if (typeof at === "number" && at <= Date.now() + MAX_CLOCK_AHEAD_MS) { picks.push({ provider: match[1] as Provider, kind: match[2] as GrantKind, chat: match[3]!, at, file }); }
    } catch { /* A record that cannot be read is read again on the next pass. */ }
  }
  return picks;
}
const covers = (item: Confirmed, pick: LeftPick): boolean => item.kind === pick.kind && (item.provider === "all" || item.provider === pick.provider);
/** The chats a confirmation leaves out: those it already names, and those where a person picked something since. */
const chatsOf = (item: Confirmed, picks: LeftPick[]): string[] => [...new Set([...item.except ?? [], ...picks.filter((pick) => covers(item, pick) && pick.at >= item.at).map((pick) => pick.chat)])];
/** An approval value may be signed only if it is no looser than the mode the person clicked. */
const inMode = (grant: { kind: GrantKind; provider: GrantProvider; value: string }, choice: string): boolean => grant.kind !== "approval" || withinMode(choice, grant.provider as Provider, grant.value);
/** A kept confirmation is signed again well before the previous grant ends, so a relay that starts late finds one. */
export const RENEW_AFTER_MS = GRANT_TTL_MS / 3;
export function createLiveControl(hub: string, pid: number = process.pid, store?: SecretStore): LiveControl {
  const directory = controlDirectory(path.join(hub, "live-effort"));
  const authority = new GrantAuthority(directory, pid);
  authority.start();
  // A looser value another window of this user confirmed also reaches this window's chats (see GrantMirror).
  // What the person confirmed, and when this window last signed it. Writes to the store run one after another.
  let confirmed: Confirmed[] = [], signedAt = 0, disposed = false, unreadable = false, loaded = !store, queue: Promise<unknown> = Promise.resolve();
  // The value each kind holds, by this window's latest successful engine read or a click in it, and when that was.
  const shown: Partial<Record<GrantKind, { choice: string; at: number }>> = {};
  const signed = new Set<string>();
  const stamp = (item: Confirmed): string => `${item.kind}|${item.provider}|${item.value}|${item.at}|${item.except?.join(",") ?? ""}`;
  const later = (step: () => unknown): void => { queue = queue.then(step).catch(() => undefined); };
  /** Sign only what this window has read as the current choice: a stored item alone is never enough. */
  const sign = (list: Confirmed[]): void => {
    for (const item of list) {
      if (disposed || shown[item.kind]?.choice !== item.choice || !inMode(item, item.choice)) { continue; }
      signedAt = Date.now();
      signed.add(stamp(item));
      // Not the person's click of this moment: an older stricter choice made in another window must still win.
      mirror.noteLocal(authority.issue(item.kind, item.provider, item.value, "both", undefined, item.at, item.except), false);
    }
  };
  const unsigned = (list: Confirmed[]): Confirmed[] => list.filter((item) => !signed.has(stamp(item)));
  const picked = path.join(hub, "live-effort", "picks");
  /** Applied to everything read from the store, so nothing is signed for a chat a person has picked in since. */
  const absorb = (list: Confirmed[]): Confirmed[] => {
    const picks = readPicks(picked);
    return list.flatMap((item) => {
      const chats = chatsOf(item, picks);
      if (chats.length === (item.except?.length ?? 0)) { return [item]; }
      // More chats than a grant can name: the confirmation ends, and the person chooses again.
      if (chats.length > MAX_EXCEPT) { mirror.noteLocal(authority.revoke(item.kind, undefined, item.at), true); return []; }
      return [{ ...item, except: chats }];
    });
  };
  /** A pick older than every confirmation it could restrict has been taken over by a later click. */
  const prune = (list: Confirmed[]): void => {
    for (const pick of readPicks(picked)) {
      const over = list.filter((item) => covers(item, pick));
      if (over.length && over.every((item) => item.at > pick.at)) { fsSync.rmSync(pick.file, { force: true }); }
    }
  };
  const save = (change: (list: Confirmed[]) => Confirmed[]): void => later(async () => {
    if (!store) { return; }
    const before = parseConfirmed(await store.get(CONFIRMATIONS_KEY));
    const changed = change(before);
    prune(changed);
    confirmed = absorb(changed);
    if (JSON.stringify(confirmed) === JSON.stringify(before)) { return; }
    if (confirmed.length) { await store.store(CONFIRMATIONS_KEY, JSON.stringify(confirmed)); } else { await store.delete(CONFIRMATIONS_KEY); }
    sign(unsigned(confirmed));
  });
  /** `before`: a revoke ends the confirmations made up to its own epoch, never a later one. */
  const forget = (kind: GrantKind, before = Infinity): void => save((list) => list.filter((item) => item.kind !== kind || item.at > before));
  const mirror = new GrantMirror(directory, authority, pid, undefined, undefined, forget,
    // The picks are read here too: a copy leaves them out even when nothing is stored or the store cannot be read.
    (record) => chatsOf({ kind: record.kind as GrantKind, provider: record.provider, value: record.value, choice: "", at: record.epoch, except: confirmed.find((item) => item.kind === record.kind && item.provider === record.provider && item.value === record.value && item.at === record.epoch)?.except }, readPicks(picked)));
  /** Read what is stored now and sign it: at start, when another window changed it, and on a timer. */
  const restore = (renew: boolean): void => {
    later(async () => {
      if (!store) { return; }
      // A failed read signs nothing from the store; other windows' records are still carried, as with nothing stored.
      let text: string | undefined;
      try { text = await store.get(CONFIRMATIONS_KEY); }
      catch (error) { unreadable = true; loaded = true; throw error; }
      unreadable = false;
      loaded = true;
      confirmed = absorb(parseConfirmed(text));
      sign(renew ? confirmed : unsigned(confirmed));
    });
    // Writes the chats left out back into the store.
    save((list) => list);
  };
  /** A new pick is taken into the store, and signed again, without waiting for the next renewal. */
  const excludePicked = (): void => {
    if (!confirmed.length) { return; }
    const picks = readPicks(picked);
    if (confirmed.some((item) => chatsOf(item, picks).length > (item.except?.length ?? 0))) { save((list) => list); }
  };
  restore(true);
  const watch = store?.onDidChange?.((event) => { if (event.key === CONFIRMATIONS_KEY) { restore(false); } });
  const renewTimer = setInterval(() => { if (unreadable || (confirmed.length && Date.now() - signedAt >= RENEW_AFTER_MS)) { restore(true); } }, 30_000);
  renewTimer.unref();
  const mirrorTimer = setInterval(() => {
    // The mirror waits for the stored items, so a copy of another window's record leaves out the same chats.
    try { excludePicked(); if (loaded) { mirror.sync(); } } catch { /* A record that cannot be read is skipped. */ }
  }, MIRROR_INTERVAL_MS);
  mirrorTimer.unref();
  const file = path.join(hub, APPROVAL_TARGETS_FILE);
  const publishApprovals = (targets: ApprovalTargets | null): void => {
    const temporary = `${file}.${randomUUID()}.tmp`;
    try {
      if (!targets || (!targets.claude && !targets.codex)) { fsSync.rmSync(file, { force: true }); return; }
      fsSync.writeFileSync(temporary, JSON.stringify({ revision: randomUUID(), ...(targets.claude ? { claude: targets.claude } : {}), ...(targets.codex ? { codex: targets.codex } : {}) }), { flag: "wx" });
      // Windows refuses the move while another process has the target open. Waiting here, 100 ms at most, leaves no
      // retry pending that could later overwrite a newer publish.
      for (let left = 4; ; left--) {
        try { fsSync.renameSync(temporary, file); return; }
        catch (error) { if (!left) { throw error; } Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25); }
      }
    } finally { try { fsSync.unlinkSync(temporary); } catch { /* The atomic move consumed it. */ } }
  };
  return {
    issue(grants, choice): void {
      // Manual is the strictest mode: it is never granted or stored.
      if (choice === "manual" && grants.some((grant) => grant.kind === "approval")) { return; }
      // A value looser than the clicked mode's name is never signed, and the click then ends any older looser one.
      const allowed = choice === undefined ? grants : grants.filter((grant) => inMode(grant, choice));
      if (allowed.length < grants.length) { this.revoke("approval"); }
      const items = allowed.map((grant) => { const payload = authority.issue(grant.kind, grant.provider, grant.value); mirror.noteLocal(payload, true); return { ...grant, choice: choice ?? "", at: payload.epoch }; });
      if (!choice || !items.length) { return; }
      signedAt = Date.now();
      for (const item of items) { shown[item.kind] = { choice, at: signedAt }; signed.add(stamp(item)); }
      save((list) => [...list.filter((item) => !allowed.some((grant) => grant.kind === item.kind)), ...items]);
    },
    revoke(kind): void { delete shown[kind]; mirror.noteLocal(authority.revoke(kind), true); forget(kind); },
    keep(current): void {
      const readAt = current.readAt ?? Date.now();
      later(async () => {
        if (!store) { return; }
        // Noted before the store is read, so a later retry can sign by it. A time left in the future by a clock that was
        // set back does not block a newer read.
        for (const kind of ["fast", "approval"] as const) {
          const now = current[kind], at = shown[kind]?.at ?? 0;
          if (now !== undefined && (readAt >= at || at > Date.now() + MAX_CLOCK_AHEAD_MS)) { shown[kind] = { choice: now, at: readAt }; }
        }
        const stored = parseConfirmed(await store.get(CONFIRMATIONS_KEY));
        for (const kind of ["fast", "approval"] as const) {
          const now = current[kind];
          if (now === undefined) { continue; }
          // Only a confirmation older than this read, and the revoke carries that confirmation's own time: a window
          // that has not seen a newer click yet must not cancel it.
          const stale = stored.filter((item) => item.kind === kind && item.choice !== now && item.at < (current.readAt ?? Infinity));
          if (!stale.length) { continue; }
          const upTo = Math.max(...stale.map((item) => item.at));
          mirror.noteLocal(authority.revoke(kind, undefined, upTo), true); forget(kind, upTo);
          // A chat that was already loosened is not tightened by a revoke: tell the relays what is wanted now.
          if (kind === "approval" && current.targets !== undefined) { publishApprovals(current.targets); }
        }
        confirmed = absorb(stored);
        sign(unsigned(confirmed));
      });
      save((list) => list);
    },
    publishApprovals,
    dispose(): void { disposed = true; watch?.dispose(); clearInterval(renewTimer); clearInterval(mirrorTimer); authority.stop(); },
  };
}
