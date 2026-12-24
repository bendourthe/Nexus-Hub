import { alertProvidersForEditor, ALERT_PROVIDERS, type AlertProvider, USAGE_ALERTS_FILE, readUsageAlerts, writeUsageAlert } from "./usageAlerts";
import { FeatureProbe, loadHostDescriptors } from "./featureProbe";
import { ANTIGRAVITY_RETURN_COMMAND, ANTIGRAVITY_TAB_COMMAND, CODEX_TAB_COMMAND, moveAntigravityTab, openCodexPanel as openCodexTabPanel, updateButtonKeys } from "./tabButtons";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import * as vscode from "vscode";
import { initializeInstallationDefaults, type InitializationResult } from "./installationDefaults";
import { createLiveControl, installLiveEffort, reconnectProviders, repointLaunchers, resetWrapperSettings, type LiveControl } from "./liveEffort";
import { BridgeError, CliBridge, installRoot } from "./cliBridge";
import { ConfirmRequest, SettingsController, UiLike } from "./controller";
import { profileNameFromStorage } from "./editorWrites";
import { syncEditorEffort } from "./editorEffort";
import { SettingsViewProvider } from "./settingsView";
import { COMPACT_COMMAND, EFFORT_LABELS, RESOLVE_COMMAND, SET_EFFORT_COMMAND, SettingsStatusBar } from "./statusBar";
import { ViewModel, attentionReport, readVendorMaps, type VendorMaps } from "./viewModel";
import { openCodexHistory } from "./codexHistory";
import { agentOptions } from "./agents";
import { requestEffortApply } from "./liveEffortProxy";
import { CONFIRMATIONS_KEY } from "./confirmations";
import { allowVendorChanges, installNativeUi, remainingVendorChanges, retryUndoVendorChanges, undoVendorChanges, vendorChangesOff, type NativeUiHandle } from "./vendorUi";
import { recoveryConnected, restartNativeProvider } from "./nativeRecovery";
import { installAgentSplit, vscodeSplitHost } from "./agentSplit";
import { readSessionDefaults, SESSION_DEFAULTS_FILE, writeSessionDefault } from "./sessionDefaults";

/** What the live check (and other extensions) can call: the panel's current model, freshly read. */
export interface ExtensionApi {
  getViewModel(): Promise<ViewModel>;
  /** Settles when the background vendor install pass and its first refresh have finished. */
  nativeUiReady: Promise<void>;
  setFastMode(value: boolean): Promise<ViewModel>;
  setCodexTabs(value: boolean): Promise<ViewModel>;
  setUsageAlert(provider: AlertProvider | "all", enabled: boolean): Promise<ViewModel>;
}

const REFRESH_DELAY_MS = 400;
export const OPEN_COMMAND = "nexusHubSettings.open";

/**
 * One notification per distinct set of issues, with one action, like the usage monitors' restart notice:
 * Resolve when the repair is known, otherwise Show steps, which opens the panel that lists them.
 * The text is the shared attention report the status bar, hover and panel read.
 */
export function attentionNotifier(): (model: ViewModel) => void {
  let shown = "";
  return (model) => {
    if (model.busy) { return; }
    const report = attentionReport(model);
    const key = report.issues.join("\n");
    if (key === shown) { return; }
    shown = key;
    if (!key) { return; }
    const more = report.issues.length > 1 ? ` (and ${report.issues.length - 1} more)` : "";
    const action = report.repair && !model.readOnly ? "Resolve" : "Show steps";
    void vscode.window.showWarningMessage(`Nexus Hub needs attention: ${report.issues[0]}${more}`, action).then((choice) => {
      if (choice === "Resolve") { void vscode.commands.executeCommand(RESOLVE_COMMAND); }
      else if (choice === "Show steps") { void vscode.commands.executeCommand(OPEN_COMMAND); }
    });
  };
}

/** Report what Resolve did; a failure or a remaining issue keeps a way back to the panel. */
export function reportResolution(model: ViewModel): void {
  const notice = model.notice;
  if (!notice) { return; }
  if (notice.level === "info") { void vscode.window.showInformationMessage(notice.text); return; }
  const show = notice.level === "error" ? vscode.window.showErrorMessage : vscode.window.showWarningMessage;
  void show(notice.text, "Open Nexus Hub").then((choice) => { if (choice) { void vscode.commands.executeCommand(OPEN_COMMAND); } });
}
export const UNDO_VENDOR_CHANGES_COMMAND = "nexusHubSettings.undoVendorChanges";
/**
 * The editor's own whole-window commands, used only behind a confirmation that names their effect when no qualified
 * adapter exists for the installed vendor build. Both ids are defined in the VS Code source (verified 2026-12-03 on
 * `main` and on `release/1.85`, this extension's minimum): `ReloadWebviewAction.ID` in
 * `src/vs/workbench/contrib/webviewPanel/browser/webviewCommands.ts` ("Developer: Reload Webviews", reloads every
 * webview) and `RestartExtensionHostAction` in `nativeExtensionService.ts` under `src/vs/workbench/services/extensions/` (`electron-browser` on main, `electron-sandbox` on 1.85)
 * ("Developer: Restart Extension Host", stops and starts every extension host).
 */
export const RELOAD_WEBVIEWS_COMMAND = "workbench.action.webview.reloadWebviewAction";
export const RESTART_EXTENSION_HOST_COMMAND = "workbench.action.restartExtensionHost";
const COMMAND_SINCE = "VS Code 1.85 and later provide it";

/** The user-level files the panel's state depends on. Project files are watched through the workspace. */
export function watchedFiles(env: NodeJS.ProcessEnv, home: string): string[] {
  const dir = (name: string, fallback: string): string => {
    const value = env[name]?.trim();
    return value ? value : path.join(home, fallback);
  };
  return [
    path.join(dir("CLAUDE_CONFIG_DIR", ".claude"), "settings.json"),
    path.join(dir("CODEX_HOME", ".codex"), "config.toml"),
    path.join(dir("COPILOT_HOME", ".copilot"), "settings.json"),
    path.join(home, ".nexus-hub", "guardrails.json"),
    path.join(home, ".nexus-hub", "preferences.json"),
    path.join(home, ".nexus-hub", "settings-control.json"),
  ];
}

export function vscodeUi(sessionFile: string): UiLike {
  return {
    // The title button's path: a new tab reads the current effort and Fast, where the vendor command only reveals an open one.
    async openCodex(): Promise<void> { await openCodexTabPanel(sessionFile); },
    async confirm(request: ConfirmRequest): Promise<boolean> {
      const choice = await vscode.window.showWarningMessage(request.message, { modal: true, detail: request.detail }, request.confirmLabel);
      return choice === request.confirmLabel;
    },
    async openExternal(url: string): Promise<boolean> {
      return vscode.env.openExternal(vscode.Uri.parse(url));
    },
  };
}

export function firstFolder(): string | undefined {
  const folder = vscode.workspace.workspaceFolders?.[0];
  return folder && folder.uri.scheme === "file" ? folder.uri.fsPath : undefined;
}

/** Only the user's own value counts: a workspace can never choose the interpreter. */
export function userPythonPath(): string | undefined {
  const value = vscode.workspace.getConfiguration("nexusHubSettings").inspect<string>("pythonPath")?.globalValue;
  return typeof value === "string" ? value : undefined;
}

/** The Claude extension includes its own CLI, even when the editor inherited no standalone CLI on PATH. */
export function providerDirectories(): string[] {
  const extension = vscode.extensions.getExtension("anthropic.claude-code");
  if (!extension) { return []; }
  const directory = path.join(extension.extensionPath, "resources", "native-binary");
  return fs.existsSync(path.join(directory, process.platform === "win32" ? "claude.exe" : "claude")) ? [directory] : [];
}

interface RecoveryApi { nexusRestartProvider?(): Promise<unknown>; nexusRefreshTab?(): Promise<unknown> }
/** A vendor build without the Nexus adapter exports nothing, so an empty API is the normal unadapted case. */
async function providerApi(provider: "claude" | "codex"): Promise<RecoveryApi> {
  const extension = vscode.extensions.getExtension(provider === "claude" ? "anthropic.claude-code" : "openai.chatgpt");
  if (!extension) { throw new Error("This extension is not installed in this editor."); }
  const exports = (extension.isActive ? extension.exports : await extension.activate()) as Partial<RecoveryApi> | undefined;
  return exports ?? {};
}
/** True only when the focused editor group's selected tab is a Codex conversation editor, the one Refresh may target. */
export function activeCodexEditor(): boolean {
  const input = vscode.window.tabGroups.all.find(group => group.isActive)?.activeTab?.input;
  return input instanceof vscode.TabInputCustom && input.viewType === "chatgpt.conversationEditor";
}
/** The installed vendor build, as its own manifest states it. */
function vendorBuild(provider: "claude" | "codex"): string {
  const version: unknown = (vscode.extensions.getExtension(provider === "claude" ? "anthropic.claude-code" : "openai.chatgpt") as { packageJSON?: { version?: unknown } } | undefined)?.packageJSON?.version;
  return typeof version === "string" && version ? version : "this build";
}
/**
 * Refresh always acts or says why not: the qualified adapter refreshes the one tab; without it the editor's own
 * command is offered behind a confirmation that names its whole-window effect; without that command the reason
 * and the pending build are shown.
 */
export async function refreshCodexTab(): Promise<void> {
  if (!vscode.workspace.isTrusted) { return; }
  if (!vscode.extensions.getExtension("openai.chatgpt")) { await vscode.window.showWarningMessage("Codex is not installed in this editor."); return; }
  if (!activeCodexEditor()) { await vscode.window.showInformationMessage("Refresh works on the focused Codex conversation tab. Select one and try again. No editor was changed."); return; }
  try {
    const api = await providerApi("codex");
    if (typeof api.nexusRefreshTab === "function") { await api.nexusRefreshTab(); return; }
    const build = vendorBuild("codex");
    const pending = `Single-tab Refresh is not active for Codex ${build} in this window: the build is pending qualification, vendor changes are turned off, or the window has not been reloaded since Nexus-Hub set it up.`;
    if (!(await vscode.commands.getCommands(true)).includes(RELOAD_WEBVIEWS_COMMAND)) {
      await vscode.window.showWarningMessage(`Refresh is not available. ${pending} This editor does not provide "Developer: Reload Webviews" (${RELOAD_WEBVIEWS_COMMAND}; ${COMMAND_SINCE}). No editor was changed.`);
      return;
    }
    const label = "Reload All Webviews";
    const detail = `${pending} The editor's own command "Developer: Reload Webviews" can be used instead. It reloads every webview in this window, not only this Codex tab: other Codex tabs, Claude Code panels, previews and the Nexus Hub panel reload too, and unsent text in any of them may be cleared. Conversations are kept.`;
    const choice = await vscode.window.showWarningMessage("Reload every webview in this window?", {modal: true, detail}, label);
    if (choice === label) { await vscode.commands.executeCommand(RELOAD_WEBVIEWS_COMMAND); }
  } catch (error) { await vscode.window.showWarningMessage(error instanceof Error ? error.message : "Codex could not refresh. Other extensions were not restarted."); }
}
/**
 * Restart always acts or says why not. With a qualified adapter only the selected provider restarts. Without one the
 * editor's own command is offered behind a confirmation that says it restarts every extension; it is never presented
 * as a provider-only restart.
 */
export async function restartProvider(provider: "claude" | "codex"): Promise<void> {
  if (!vscode.workspace.isTrusted) { return; }
  const name = provider === "claude" ? "Claude Code" : "Codex";
  if (!vscode.extensions.getExtension(provider === "claude" ? "anthropic.claude-code" : "openai.chatgpt")) { await vscode.window.showWarningMessage(`${name} is not installed in this editor.`); return; }
  try {
    const api = await providerApi(provider);
    if (typeof api.nexusRestartProvider === "function" || recoveryConnected(provider)) {
      const detail = provider === "codex" ? "Restarts Codex's app-server, then refreshes its open tabs with their saved sessions. Running Codex requests may be interrupted. Nexus-Hub restarts nothing else." : "Restarts Claude Code's session processes. Idle sessions restart now; busy sessions restart at their next idle turn boundary. Nexus-Hub restarts nothing else.";
      const choice = await vscode.window.showWarningMessage(`Restart ${name}?`, {modal: true, detail}, "Restart " + name);
      if (choice !== "Restart " + name) { return; }
      if (typeof api.nexusRestartProvider === "function") { await api.nexusRestartProvider(); }
      else { await restartNativeProvider(provider); }
      return;
    }
    const build = vendorBuild(provider);
    const pending = `${name}-only Restart is not active for ${name} ${build} in this window: the build is pending qualification, vendor changes are turned off, or the window has not been reloaded since Nexus-Hub set it up.`;
    if (!(await vscode.commands.getCommands(true)).includes(RESTART_EXTENSION_HOST_COMMAND)) {
      await vscode.window.showWarningMessage(`Restart is not available. ${pending} This editor does not provide "Developer: Restart Extension Host" (${RESTART_EXTENSION_HOST_COMMAND}; ${COMMAND_SINCE}). Nothing was restarted.`);
      return;
    }
    const label = "Restart All Extensions";
    const detail = `${pending} The editor's own command "Developer: Restart Extension Host" can be used instead. It restarts every extension in this window, not only ${name}: work in progress in Claude Code, Codex and every other extension is interrupted. Open files are kept.`;
    const choice = await vscode.window.showWarningMessage("Restart every extension in this window?", {modal: true, detail}, label);
    if (choice === label) { await vscode.commands.executeCommand(RESTART_EXTENSION_HOST_COMMAND); }
  } catch (error) { await vscode.window.showWarningMessage(error instanceof Error ? error.message : "The selected provider could not restart. Other extensions were not restarted."); }
}

type UndoContext = Pick<vscode.ExtensionContext, "extensionUri" | "globalState"> & Partial<Pick<vscode.ExtensionContext, "secrets">>;
/**
 * Nexus-Hub: Undo vendor changes. Restores every vendor file this editor's receipts name and resets the two launch
 * settings to their recorded previous values. Vendor changes then stay off for this editor until the same command
 * turns them back on; otherwise the next window reload would apply them again.
 */
export async function undoVendorChangesCommand(context: UndoContext, report: (lines: string[], show?: boolean) => void, nativeUi?: () => NativeUiHandle | undefined, revokeGrants?: () => void, restoreEditors: () => Promise<string[]> = async () => [], editorsPending: () => Promise<boolean> = async () => false): Promise<void> {
  if (!vscode.workspace.isTrusted) { await vscode.window.showWarningMessage("Trust this workspace to undo vendor changes. Nothing was changed."); return; }
  const reload = async (message: string): Promise<void> => {
    const choice = await vscode.window.showInformationMessage(message, "Reload Window", "Show Details");
    if (choice === "Reload Window") { await vscode.commands.executeCommand("workbench.action.reloadWindow"); }
    else if (choice === "Show Details") { report([], true); }
  };
  try {
    if (await vendorChangesOff(context)) {
      const label = "Turn Vendor Changes Back On", retry = "Retry Undo";
      // An undo that could not restore every file left receipts behind: the same command finishes it.
      const left = await remainingVendorChanges(context);
      // A mode picked after the undo wrote the editors' approval files again; the same command puts them back.
      const picked = await editorsPending();
      const detail = picked && !left
        ? "Vendor changes are off, but an approval mode was picked since. Retry the undo to put Cursor's and Antigravity's approval mode back."
        : left
        ? `Vendor changes are off, but ${left} vendor file${left === 1 ? " was" : "s were"} not restored by the last undo. Retry the undo to restore ${left === 1 ? "it" : "them"}, or turn vendor changes back on to let Nexus-Hub apply its qualified adapters and launch settings again at the next window reload.`
        : "Nexus-Hub restored the Codex, Claude Code and Cursor files it had changed and reset its launch settings. Turn vendor changes back on to let Nexus-Hub apply its qualified adapters and launch settings again at the next window reload.";
      const choice = await vscode.window.showWarningMessage("Vendor changes are off in this editor.", {modal: true, detail}, ...(left || picked ? [retry, label] : [label]));
      if (choice === retry) {
        if (picked) { revokeGrants?.(); await context.secrets?.delete(CONFIRMATIONS_KEY); }
        if (!left) {
          const lines = await restoreEditors();
          report(lines);
          const failed = lines.find((line) => line.startsWith("Not "));
          if (failed) { await vscode.window.showWarningMessage(failed); }
          else { await vscode.window.showInformationMessage("Nexus Hub put the approval mode back. Vendor changes stay off in this editor."); }
          return;
        }
        const result = await retryUndoVendorChanges(context);
        const settings = await resetWrapperSettings(context);
        const lines = [...result.lines, ...settings, ...(await restoreEditors())];
        report(lines.length ? lines : ["No vendor file or launch setting needed a change."]);
        nativeUi?.()?.record(result.lines, true);
        const still = result.report.skipped.length;
        if (still) { await vscode.window.showWarningMessage(`Nexus Hub restored ${result.report.restored.length} vendor file${result.report.restored.length === 1 ? "" : "s"}; ${still} could not be restored: Not restored ${result.report.skipped[0]!.relative}: ${result.report.skipped[0]!.reason}`); }
        else { await reload(`Nexus Hub restored ${result.report.restored.length} vendor file${result.report.restored.length === 1 ? "" : "s"}. Vendor changes stay off in this editor. Reload this window to load the original files.`); }
        return;
      }
      if (choice !== label) { return; }
      await allowVendorChanges(context);
      report(["Vendor changes are on again. They apply at the next window reload."]);
      nativeUi?.()?.record([], false);
      await reload("Nexus Hub: vendor changes are on again. Reload this window to apply them.");
      return;
    }
    const label = "Undo Vendor Changes";
    const detail = "Restores every Codex, Claude Code and Cursor file Nexus-Hub changed in this editor to the vendor's original, and resets chatgpt.cliExecutable and claudeCode.claudeProcessWrapper to their previous values. Nexus-Hub then changes nothing in these extensions until you run this command again and turn vendor changes back on. Live effort and Fast mode switching stop until then. Cursor's and Antigravity's approval mode go back too where Nexus-Hub set them, never looser than Manual; Antigravity keeps its ask rule for commands.";
    const choice = await vscode.window.showWarningMessage("Undo vendor changes?", {modal: true, detail}, label);
    if (choice !== label) { return; }
    // The undo ends the confirmation too: a later "on again" must not loosen anything without a new click.
    revokeGrants?.();
    await context.secrets?.delete(CONFIRMATIONS_KEY);
    const result = await undoVendorChanges(context);
    const settings = await resetWrapperSettings(context);
    const lines = [...result.lines, ...settings, ...(await restoreEditors())];
    report(lines.length ? lines : ["No vendor file or launch setting needed a change."]);
    nativeUi?.()?.record(result.lines, true);
    const failed = lines.filter((line) => line.startsWith("Not "));
    const resets = settings.filter((line) => line.startsWith("Reset ")).length, files = result.report.restored.length;
    const done = `Nexus Hub restored ${files} vendor file${files === 1 ? "" : "s"} and reset ${resets} launch setting${resets === 1 ? "" : "s"}.`;
    if (failed.length) { await vscode.window.showWarningMessage(`${done} ${failed.length} item${failed.length === 1 ? "" : "s"} could not be undone: ${failed[0]}${failed.length > 1 ? " The Nexus Hub output lists the rest." : ""}`); }
    await reload(`${done} Vendor changes are now off in this editor. Reload this window to load the original files.`);
  } catch (error) { await vscode.window.showWarningMessage(`Vendor changes could not be undone: ${error instanceof Error ? error.message : "unknown error"} Run Nexus-Hub: Undo vendor changes again.`); }
}

/** Puts Cursor's and Antigravity's own approval mode back through the engine, only where the value is still ours. */
export async function restoreEditorApprovals(bridge: Pick<CliBridge, "action">): Promise<string[]> {
  try {
    const out = await bridge.action({ action: "reset", control: "editor_approvals", tool: null });
    // An engine older than this control never wrote these files.
    if (!out.doc) { return /unknown control/.test(out.message) ? [] : [`Not restored editor approval modes: ${out.message}`]; }
    return (out.doc.results ?? []).map((row) => {
      const name = row.tool === "cursor" ? "Cursor" : "Antigravity";
      return row.status === "restored" ? `Restored ${name} approval mode.`
        : row.status === "drifted" ? `Kept ${name} approval mode: it changed since Nexus Hub set it.`
        : `Not restored ${name} approval mode: ${row.detail}`;
    });
  } catch (error) {
    // Without an installed engine there is no record, so there is nothing of ours to put back.
    if (error instanceof BridgeError && error.kind === "no-install") { return []; }
    if (error instanceof BridgeError && error.kind === "no-python") { return ["Not restored editor approval modes: Python was not found."]; }
    return [`Not restored editor approval modes: ${error instanceof Error ? error.message : String(error)}`];
  }
}

/** True when a dry run says the engine still has an approval mode of ours to put back. */
export async function pendingEditorRestores(bridge: Pick<CliBridge, "action">): Promise<boolean> {
  try {
    const out = await bridge.action({ action: "reset", control: "editor_approvals", tool: null, dryRun: true });
    return (out.doc?.results ?? []).some((row) => row.status === "would-restore");
  } catch { return false; } // no engine, nothing of ours to offer
}

/** A provider whose process failed before its launcher was repaired stays disconnected until the window reloads. */
export async function announceStalledStart(providers: string[]): Promise<void> {
  if (!providers.length) { return; }
  const names = providers.join(" and ");
  const choice = await vscode.window.showWarningMessage(`${names} started before Nexus-Hub repaired ${providers.length > 1 ? "their launchers" : "its launcher"}, so ${providers.length > 1 ? "they cannot" : "it cannot"} connect until this window reloads.`, {}, "Reload Window");
  if (choice === "Reload Window") { await vscode.commands.executeCommand("workbench.action.reloadWindow"); }
}

/** Tell the user, once, what a restore or a pending build means. The same lines go to the output channel and the panel model. */
export function announceVendorState(kind: "pending" | "restored", lines: string[]): void {
  // A pending build raises no pop-up: it is in the output channel (the caller reports it), the status bar tooltip and the panel.
  if (kind === "pending") { return; }
  const restored = lines.filter((line) => line.startsWith("Restored ")), failed = lines.filter((line) => !line.startsWith("Restored "));
  if (restored.length) {
    void Promise.resolve(vscode.window.showInformationMessage(`Nexus Hub restored ${restored.length} vendor file${restored.length === 1 ? "" : "s"} to the vendor's original, because it now changes qualified builds only. Reload this window to load the original files.`, "Reload Window")).then(async (choice) => {
      if (choice === "Reload Window") { await vscode.commands.executeCommand("workbench.action.reloadWindow"); }
    });
  }
  if (failed.length) { void vscode.window.showWarningMessage(`Nexus Hub could not restore ${failed.length} vendor file${failed.length === 1 ? "" : "s"}. ${failed[0]}${failed.length > 1 ? " The Nexus Hub output lists the rest." : ""}`); }
}

/** One notice for the editor-integration change that only a reload applies. */
export function promptReloadWindow(): void {
  void vscode.window.showWarningMessage("Nexus Hub updated the editor integration. Reload this window to apply the Codex toolbar routing and native controls.", {}, "Reload Window").then(async (choice) => {
    if (choice === "Reload Window") { await vscode.commands.executeCommand("workbench.action.reloadWindow"); }
  });
}

/** Open Codex in an editor tab, confirmed through the tab API (see `tabButtons.ts`). */
export const openCodexPanel = openCodexTabPanel;

/** Plain-language feedback for initialization that preserved or could not read existing choices. */
export function initializationNotices(result: InitializationResult): string[] {
  const notices: string[] = [];
  if (result.invalid.length) { notices.push(`Nexus Hub left ${result.invalid.join(" and ")} unchanged because ${result.invalid.length > 1 ? "they do" : "it does"} not contain valid settings. Fix or remove ${result.invalid.length > 1 ? "them" : "it"} to use the panel's defaults.`); }
  if (result.unresolved.length) { notices.push(`Nexus Hub did not set first-install defaults because it could not read the provider's ${result.unresolved.join(" and ")} setting. Nothing was written; it will try again at the next start.`); }
  return notices;
}
function initializeDefaults(hub: string): void {
  for (const notice of initializationNotices(initializeInstallationDefaults(hub))) { void vscode.window.showWarningMessage(notice); }
}

/** Before anything else: the vendor reads its launch setting at window start, so an earlier release's launch folder is pointed at this build's relay at once. */
function repointEarly(context: vscode.ExtensionContext, hub: string): void {
  try {
    if (!vscode.workspace.isTrusted || vscode.env.remoteName) { return; }
    const globalValue = (setting: string): unknown => vscode.workspace.getConfiguration().inspect<unknown>(setting)?.globalValue;
    repointLaunchers(context.extensionUri.fsPath, path.join(hub, "live-effort"), { claude: globalValue("claudeCode.claudeProcessWrapper"), codex: globalValue("chatgpt.cliExecutable") });
  } catch { /* The normal install after this reports its own problems. */ }
}

export async function activate(context: vscode.ExtensionContext): Promise<ExtensionApi> {
  const hub = installRoot(process.env, os.homedir());
  repointEarly(context, hub);
  if (vscode.workspace.isTrusted && fs.existsSync(path.join(hub, "VERSION"))) { initializeDefaults(hub); }
  const sessionFile = path.join(hub, SESSION_DEFAULTS_FILE);
  let liveEffort: Awaited<ReturnType<typeof installLiveEffort>>;
  // The signer for live Fast and approval changes: it exists only while a relay is installed, and its key lives in this window's memory.
  let liveControl: LiveControl | undefined;
  const ensureLiveControl = (): void => { if (liveEffort && !liveControl) { try { liveControl = createLiveControl(hub, process.pid, context.secrets); } catch { liveControl = undefined; } } };
  context.subscriptions.push({ dispose: () => { liveControl?.dispose(); liveControl = undefined; } });
  const vendorMaps = (): VendorMaps => { try { return readVendorMaps(JSON.parse(fs.readFileSync(path.join(hub, "scripts", "lib", "settings_control", "catalog.json"), "utf8")) as unknown); } catch { return {}; } };
  let nativeUi: Awaited<ReturnType<typeof installNativeUi>>;
  // Vendor restores and pending builds are written here as well as shown; the channel is created on first use.
  let channel: vscode.OutputChannel | undefined;
  const report = (lines: string[], show = false): void => {
    channel ??= vscode.window.createOutputChannel("Nexus Hub");
    for (const line of lines) { channel.appendLine(`${new Date().toISOString()} ${line}`); }
    if (show) { channel.show(true); }
  };
  context.subscriptions.push({ dispose: () => channel?.dispose() });
  let refreshPanel = (): void => undefined;
  const announce = (kind: "pending" | "restored", lines: string[]): void => { report(lines); announceVendorState(kind, lines); refreshPanel(); };
  context.subscriptions.push(
    vscode.commands.registerCommand(UNDO_VENDOR_CHANGES_COMMAND, async () => { await undoVendorChangesCommand(context, report, () => nativeUi, () => { liveControl?.revoke("fast"); liveControl?.revoke("approval"); }, () => restoreEditorApprovals(bridge), () => pendingEditorRestores(bridge)); refreshPanel(); }),
    vscode.commands.registerCommand(OPEN_COMMAND, async () => {
      await vscode.commands.executeCommand("workbench.view.extension.nexusHubSettings");
      await vscode.commands.executeCommand(`${SettingsViewProvider.viewType}.focus`);
    }),
    vscode.commands.registerCommand("nexusHubSettings.codexHistory", openCodexHistory),
    vscode.commands.registerCommand("nexusHubSettings.refreshCodexTab", refreshCodexTab),
    vscode.commands.registerCommand("nexusHubSettings.openCodex", () => openCodexPanel(sessionFile)),
    vscode.commands.registerCommand(CODEX_TAB_COMMAND, () => openCodexPanel(sessionFile)),
    vscode.commands.registerCommand(ANTIGRAVITY_TAB_COMMAND, () => moveAntigravityTab()),
    vscode.commands.registerCommand(ANTIGRAVITY_RETURN_COMMAND, () => moveAntigravityTab()),
  );
  context.subscriptions.push(installAgentSplit(vscodeSplitHost(context.workspaceState)));
  const bridge = new CliBridge({ pythonPath: userPythonPath, providerDirectories });
  let settingsView: SettingsViewProvider | undefined;
  let lastButtons = { codex: false, antigravity: false };
  const featureProbe = new FeatureProbe(loadHostDescriptors(context.extensionPath), (line) => report([line]));
  const controller = new SettingsController({
    panelConfirm: () => settingsView?.visible() === true,
    restartExtension: restartProvider,
    editorAppName: () => vscode.env.appName,
    editorScheme: () => vscode.env.uriScheme,
    usageAlertProviders: () => alertProvidersForEditor(vscode.env.appName),
    usageAlerts: () => readUsageAlerts(path.join(hub, USAGE_ALERTS_FILE)),
    setUsageAlert: async (provider, enabled) => { writeUsageAlert(path.join(hub, USAGE_ALERTS_FILE), provider, enabled, alertProvidersForEditor(vscode.env.appName)); },
    sessionDefaults: () => readSessionDefaults(sessionFile),
    setFastMode: async (value) => { writeSessionDefault(sessionFile, "fastMode", value); await nativeUi?.synchronize(); },
    setCodexTabs: async (value) => { writeSessionDefault(sessionFile, "codexTabs", value); },
    hubVersion: () => { try { return fs.readFileSync(path.join(hub, "VERSION"), "utf8").trim().slice(0, 40); } catch { return "Unknown"; } },
    applyAll: async () => { requestEffortApply(path.join(hub, "preferences.json")); writeSessionDefault(sessionFile, "applyAll"); await nativeUi?.synchronize(); },
    upgrade: async () => {
      const interpreter = bridge.interpreter();
      const args = [...interpreter.args, path.join(hub, "scripts", "nexus_hub_cli.py"), "upgrade"];
      const quote = (part: string): string => "'" + part.replace(/'/g, "''") + "'";
      const windows = process.platform === "win32";
      const terminal = vscode.window.createTerminal({
        name: "Nexus Hub Upgrade", cwd: hub,
        shellPath: windows ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe") : interpreter.command,
        shellArgs: windows ? ["-NoLogo", "-NoProfile", "-NoExit", "-Command", "& " + [interpreter.command, ...args].map(quote).join(" ")] : args,
      });
      terminal.show();
    },
    bridge,
    liveEffort: async () => liveEffort?.summary(),
    liveControl: () => liveControl,
    vendorMaps,
    tabButtons: () => lastButtons,
    features: async (probeContext) => {
      const states = await featureProbe.refresh({ ...probeContext, codexTabs: readSessionDefaults(sessionFile).codexTabs });
      lastButtons = await updateButtonKeys(states, sessionFile);
      return states;
    },
    uiEffort: () => nativeUi?.summary(),
    ui: vscodeUi(sessionFile),
    isTrusted: () => vscode.workspace.isTrusted,
    project: firstFolder,
    profile: () => profileNameFromStorage(context.globalStorageUri.fsPath),
    platform: process.platform === "win32" ? "windows" : process.platform === "darwin" ? "macos" : "linux",
    codexAvailable: () => !!vscode.extensions?.getExtension("openai.chatgpt"),
    agents: (offers) => agentOptions({ hasExtension: (id) => !!vscode.extensions?.getExtension(id), appName: `${vscode.env.appName} ${vscode.env.uriScheme}`, offers }),
    syncEditorEffort: (records) => syncEditorEffort(records, async (key, previous) => {
      const storageKey = `effort-backup:${key}`;
      if (context.globalState.get(storageKey) === undefined) { await context.globalState.update(storageKey, previous); }
    }),
  });

  let timer: ReturnType<typeof setTimeout> | undefined;
  let disposed = false;
  context.subscriptions.push({dispose: () => { disposed = true; }});
  const schedule = (): void => {
    if (disposed) { return; }
    if (timer) {
      clearTimeout(timer);
    }
    timer = setTimeout(() => void controller.synchronizeDefaults().catch((error: unknown) => console.error("Nexus Settings synchronization failed", error)), REFRESH_DELAY_MS);
  };
  context.subscriptions.push({ dispose: () => timer && clearTimeout(timer) });
  refreshPanel = schedule;
  context.subscriptions.push(...featureProbe.watch(schedule));

  const watch = (pattern: vscode.GlobPattern): void => {
    const watcher = vscode.workspace.createFileSystemWatcher(pattern);
    context.subscriptions.push(watcher, watcher.onDidChange(schedule), watcher.onDidCreate(schedule), watcher.onDidDelete(schedule));
  };
  watch(new vscode.RelativePattern(vscode.Uri.file(hub), SESSION_DEFAULTS_FILE));
  watch(new vscode.RelativePattern(vscode.Uri.file(hub), USAGE_ALERTS_FILE));
  for (const file of watchedFiles(process.env, os.homedir())) {
    watch(new vscode.RelativePattern(vscode.Uri.file(path.dirname(file)), path.basename(file)));
  }
  for (const glob of ["**/.claude/settings*.json", "**/.codex/config.toml", "**/.github/copilot/settings*.json"]) {
    watch(glob);
  }

  // The status bar shows the same model the panel draws. Reading it once at startup fills the
  // status bar before the panel is ever opened; every later refresh reaches it through onChange.
  const statusBar = new SettingsStatusBar(OPEN_COMMAND);
  const notifyAttention = attentionNotifier();
  const statusUpdates = controller.onChange((model) => { statusBar.update(model); void nativeUi?.synchronize(); notifyAttention(model); });
  context.subscriptions.push(statusBar, statusUpdates);
  void controller.synchronizeDefaults().catch((error: unknown) => console.error("Nexus Settings synchronization failed", error));

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(SettingsViewProvider.viewType, (settingsView = new SettingsViewProvider(context.extensionUri, controller)), {
      webviewOptions: { retainContextWhenHidden: true },
    }),
    vscode.commands.registerCommand("nexusHubSettings.newCodexAgent", () => controller.handle({ type: "newCodex" })),
    vscode.commands.registerCommand("nexusHubSettings.applyAll", () => controller.handle({ type: "applyAll" })),
    vscode.commands.registerCommand(RESOLVE_COMMAND, async () => {
      if (!vscode.workspace.isTrusted) { return; }
      const model = await controller.handle({ type: "resolve" });
      reportResolution(model);
      return model;
    }),
    vscode.commands.registerCommand("nexusHubSettings.upgrade", () => controller.handle({ type: "upgrade" })),
    vscode.commands.registerCommand(SET_EFFORT_COMMAND, async (value: unknown) => {
      if (!vscode.workspace.isTrusted || typeof value !== "string" || !Object.hasOwn(EFFORT_LABELS, value)) { return; }
      statusBar.previewEffort(value);
      try {
        const model = await controller.handle({ type: "set", control: "effort", value, tool: null });
        await nativeUi?.synchronize();
        if (model.error || attentionReport(model).issues.length || model.notice?.level === "error") { await vscode.commands.executeCommand(OPEN_COMMAND); }
        return model;
      } finally { statusBar.previewEffort(); }
    }),
    vscode.commands.registerCommand(COMPACT_COMMAND, async () => {
      const config = vscode.workspace.getConfiguration("nexusHubSettings");
      await config.update("compactStatusBar", !config.get<boolean>("compactStatusBar", true), vscode.ConfigurationTarget.Global);
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (["claudeCode", "chat", "nexusHubSettings"].some((section) => event.affectsConfiguration(section))) {
        schedule();
      }
    }),
    vscode.workspace.onDidGrantWorkspaceTrust(async () => {
      if (fs.existsSync(path.join(hub, "VERSION"))) { initializeDefaults(hub); }
      schedule();
      const firstSubscription = context.subscriptions.length;
      if (!liveEffort) {
        liveEffort = await installLiveEffort(context);
        ensureLiveControl();
        if (liveEffort) { watch(new vscode.RelativePattern(vscode.Uri.file(liveEffort.directory), "*.json")); }
      }
      if (disposed) { context.subscriptions.slice(firstSubscription).forEach(item => item.dispose()); return; }
      nativeUi ??= await installNativeUi(context, { background: true, announce, log: (line) => report([line]) });
      if (disposed) { context.subscriptions.slice(firstSubscription).forEach(item => item.dispose()); return; }
      schedule();
    }),
  );

  // The routing context is set before any install work, so no vendor pass can delay it.
  await vscode.commands.executeCommand("setContext", "nexusHubSettings.enabled", true);
  context.subscriptions.push({dispose: () => { void Promise.resolve(vscode.commands.executeCommand("setContext", "nexusHubSettings.enabled", false)).catch(() => undefined); }});
  liveEffort = await installLiveEffort(context);
  ensureLiveControl();
  if (liveEffort) { watch(new vscode.RelativePattern(vscode.Uri.file(liveEffort.directory), "*.json")); }
  nativeUi = await installNativeUi(context, { background: true, announce: (kind, lines) => { if (!disposed) { announce(kind, lines); } }, log: (line) => { if (!disposed) { report([line]); } } });
  if (!disposed) {
    void announceStalledStart(liveEffort?.stalled ?? []);
    if (liveEffort) {
      void reconnectProviders(liveEffort, { restart: (provider) => restartNativeProvider(provider), ready: (provider) => recoveryConnected(provider), windowAge: () => process.uptime(), log: (line) => report([line]), wait: (ms) => new Promise((resolve) => setTimeout(resolve, ms)) }).then((done) => { if (done.length && !disposed) { schedule(); } }).catch(() => undefined);
    }
    // The vendor install pass runs in the background; its reload prompt and the first refresh wait for it.
    void nativeUi?.ready.then(() => {
      if (disposed) { return; }
      if (!liveEffort?.stalled.length && nativeUi?.summary().reloadRequired) { promptReloadWindow(); }
      schedule();
    }).catch(() => undefined);
    schedule();
  }
  return {
    nativeUiReady: Promise.resolve(nativeUi?.ready).then(() => undefined, () => undefined),
    getViewModel: () => controller.refresh(true),
    setFastMode: (value) => { if (typeof value !== "boolean") { throw new Error("Fast mode must be a boolean."); } return controller.handle({type: "setFastMode", value}); },
    setUsageAlert: (provider, enabled) => { if ((provider !== "all" && !ALERT_PROVIDERS.includes(provider)) || typeof enabled !== "boolean") { throw new Error("Invalid usage-alert preference."); } return controller.handle({type: "setUsageAlert", provider, enabled}); },
    setCodexTabs: (value) => { if (typeof value !== "boolean") { throw new Error("Codex tabs must be a boolean."); } return controller.handle({type: "setCodexTabs", value}); },
  };
}

export function deactivate(): void {
  // Everything registered in `activate` is disposed through context.subscriptions.
}
