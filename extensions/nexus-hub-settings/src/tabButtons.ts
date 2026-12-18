import * as vscode from "vscode";
import { readSessionDefaults } from "./sessionDefaults";
import { isWorking, type FeatureStates } from "./featureState";

/** Title-bar buttons owned by Nexus Hub. They open Codex and Antigravity in an editor tab without changing any vendor file. */
export const CODEX_TAB_COMMAND = "nexusHubSettings.openCodexTab";
export const ANTIGRAVITY_TAB_COMMAND = "nexusHubSettings.antigravityTab";
export const ANTIGRAVITY_RETURN_COMMAND = "nexusHubSettings.antigravityTabReturn";
export const CODEX_BUTTON_KEY = "nexusHubSettings.codexTabButton";
export const ANTIGRAVITY_BUTTON_KEY = "nexusHubSettings.antigravityTabButton";
export const CODEX_VIEW_TYPE = "chatgpt.conversationEditor";
export const CODEX_NEW_PANEL = "chatgpt.newCodexPanel";
export const CODEX_OPEN_SIDEBAR = "chatgpt.openSidebar";
export const CODEX_ROUTE_URI = "openai-codex://route/extension/panel/new";
export const ANTIGRAVITY_MOVE = "antigravity.moveBetweenEditorAndSidebar";
export const ANTIGRAVITY_EXTENSION = "google.google-antigravity";
export const ANTIGRAVITY_VIEW_SUFFIX = "jetski-web.editor";
export const ROUTE_TIMEOUT_MS = 3000;
export const ACTIVATE_TIMEOUT_MS = 5000;
const POLL_MS = 100;

export type CodexRoute = "command" | "editor";
/**
 * The declared custom editor with a unique query first, then the documented command. On Codex 26.1212 the documented
 * command returns to the first tab on a second call, while a unique query opens one new tab per call; see
 * `docs/releases/v4/v4.16/development/v4.16.6/tab-routes.md`.
 */
export const CODEX_ROUTE_ORDER: readonly CodexRoute[] = ["editor", "command"];
let tabSerial = 0;
const defaultQuery = (): string => `nexus-tab=${Date.now().toString(36)}${(++tabSerial).toString(36)}`;

export interface TabOutcome { route: CodexRoute | "sidebar" | "none"; opened: boolean }

interface Manifest { contributes?: { commands?: unknown; customEditors?: unknown; menus?: Record<string, unknown> } }
const manifestOf = (id: string): Manifest | undefined => (vscode.extensions.getExtension(id) as { packageJSON?: Manifest } | undefined)?.packageJSON;
const declaredCommands = (manifest: Manifest | undefined): string[] => Array.isArray(manifest?.contributes?.commands) ? (manifest!.contributes!.commands as { command?: unknown }[]).map((c) => c.command).filter((c): c is string => typeof c === "string") : [];
const declaredEditors = (manifest: Manifest | undefined): string[] => Array.isArray(manifest?.contributes?.customEditors) ? (manifest!.contributes!.customEditors as { viewType?: unknown }[]).map((e) => e.viewType).filter((v): v is string => typeof v === "string") : [];

/** True when the loaded Codex manifest declares a route this module can use. */
export function codexTabRouteDeclared(): boolean {
  const manifest = manifestOf("openai.chatgpt");
  return declaredCommands(manifest).includes(CODEX_NEW_PANEL) || declaredEditors(manifest).includes(CODEX_VIEW_TYPE);
}

const countTabs = (match: (input: unknown) => boolean): number => vscode.window.tabGroups.all.reduce((sum, group) => sum + group.tabs.filter((tab) => match(tab.input)).length, 0);
const isCodexTab = (input: unknown): boolean => input instanceof vscode.TabInputCustom && input.viewType === CODEX_VIEW_TYPE;
const isAntigravityTab = (input: unknown): boolean => input instanceof vscode.TabInputWebview && input.viewType.endsWith(ANTIGRAVITY_VIEW_SUFFIX);
/** The group of an open Codex conversation, so repeated clicks keep Codex tabs together; beside the editor otherwise. */
const codexTargetColumn = (): vscode.ViewColumn => vscode.window.tabGroups.all.find((group) => group.tabs.some((tab) => isCodexTab(tab.input)))?.viewColumn ?? vscode.ViewColumn.Beside;
const sleep = (ms: number): Promise<void> => new Promise((resolve) => { const timer = setTimeout(resolve, ms); timer.unref?.(); });

/** Resolves true as soon as `changed` holds, false when the timeout passes. */
async function waitFor(changed: () => boolean, timeoutMs: number): Promise<boolean> {
  for (let waited = 0; ; waited += POLL_MS) {
    if (changed()) { return true; }
    if (waited >= timeoutMs) { return false; }
    await sleep(POLL_MS);
  }
}

export interface TabDeps { sessionFile: string; timeoutMs?: number; uniqueQuery?: () => string }
let codexChain: Promise<unknown> = Promise.resolve();

async function tryRoute(route: CodexRoute, deps: TabDeps, registered: readonly string[]): Promise<{ ok: boolean; reason?: string }> {
  const manifest = manifestOf("openai.chatgpt");
  const before = countTabs(isCodexTab);
  try {
    if (route === "command") {
      if (!declaredCommands(manifest).includes(CODEX_NEW_PANEL) || !registered.includes(CODEX_NEW_PANEL)) { return { ok: false, reason: `${CODEX_NEW_PANEL} is not declared by the installed Codex` }; }
      await vscode.commands.executeCommand(CODEX_NEW_PANEL);
    } else {
      if (!declaredEditors(manifest).includes(CODEX_VIEW_TYPE)) { return { ok: false, reason: `the installed Codex declares no ${CODEX_VIEW_TYPE} editor` }; }
      const query = (deps.uniqueQuery ?? defaultQuery)();
      await vscode.commands.executeCommand("vscode.openWith", vscode.Uri.parse(CODEX_ROUTE_URI + (query ? `?${query}` : "")), CODEX_VIEW_TYPE, { viewColumn: codexTargetColumn(), preserveFocus: false, preview: false });
    }
  } catch (error) { return { ok: false, reason: error instanceof Error ? error.message : "the command failed" }; }
  const shown = await waitFor(() => countTabs(isCodexTab) > before, deps.timeoutMs ?? ROUTE_TIMEOUT_MS);
  return shown ? { ok: true } : { ok: false, reason: "no Codex conversation editor appeared within three seconds" };
}

async function openCodexTabNow(deps: TabDeps): Promise<TabOutcome> {
  if (!vscode.workspace.isTrusted) { return { route: "none", opened: false }; }
  if (!readSessionDefaults(deps.sessionFile).codexTabs) { await vscode.commands.executeCommand(CODEX_OPEN_SIDEBAR); return { route: "sidebar", opened: false }; }
  const registered = await vscode.commands.getCommands(true);
  const failures: string[] = [];
  for (const route of CODEX_ROUTE_ORDER) {
    const result = await tryRoute(route, deps, registered);
    if (result.ok) { return { route, opened: true }; }
    failures.push(`${route === "command" ? CODEX_NEW_PANEL : "the Codex conversation editor"}: ${result.reason}`);
  }
  await vscode.commands.executeCommand(CODEX_OPEN_SIDEBAR);
  void vscode.window.showInformationMessage(`Nexus Hub could not open Codex in a tab (${failures.join("; ")}). It opened the Codex side bar instead. No Codex file was changed.`);
  return { route: "sidebar", opened: false };
}

/** Two clicks in quick succession run one after the other. */
export function openCodexTab(deps: TabDeps): Promise<TabOutcome> {
  const run = codexChain.then(() => openCodexTabNow(deps));
  codexChain = run.catch(() => undefined);
  return run;
}

/** The handler for the runtime id `nexusHubSettings.openCodex` (contributed by the Codex manifest edit on listed builds). */
export const openCodexPanel = (sessionFile: string): Promise<TabOutcome> => openCodexTab({ sessionFile });

export interface ButtonInputs { states?: FeatureStates; codexTabs: boolean; manifest?: Manifest }
/**
 * The Nexus Codex button shows where a tab route exists, the preference is on, and the loaded Codex manifest does
 * not already route its own button to `nexusHubSettings.openCodex`. An unreadable manifest counts as not routed.
 */
export function codexButtonVisible(inputs: ButtonInputs): boolean {
  if (!inputs.codexTabs || !isWorking(inputs.states?.tab.codex)) { return false; }
  const titleMenu = inputs.manifest?.contributes?.menus?.["editor/title"];
  const routed = Array.isArray(titleMenu) && titleMenu.some((entry) => (entry as { command?: unknown })?.command === "nexusHubSettings.openCodex");
  return !routed;
}
export function antigravityButtonVisible(states: FeatureStates | undefined): boolean {
  return !!states?.tab.antigravity?.paths.some((p) => p.source === "undocumented" && p.timing === "live");
}

async function setKey(key: string, value: boolean): Promise<void> {
  try { await vscode.commands.executeCommand("setContext", key, value); } catch { /* A failed context key leaves the button hidden. */ }
}
/** Recomputed at activation and on every re-probe. Each window computes its own keys from its own loaded manifest. */
export async function updateButtonKeys(states: FeatureStates | undefined, sessionFile: string): Promise<{ codex: boolean; antigravity: boolean }> {
  const codex = codexButtonVisible({ states, codexTabs: readSessionDefaults(sessionFile).codexTabs, manifest: manifestOf("openai.chatgpt") });
  const antigravity = antigravityButtonVisible(states);
  await setKey(CODEX_BUTTON_KEY, codex);
  await setKey(ANTIGRAVITY_BUTTON_KEY, antigravity);
  return { codex, antigravity };
}

let antigravityBusy = false;
/** Moves the Antigravity chat between the side bar and an editor tab, then confirms through the tab API. */
export async function moveAntigravityTab(): Promise<{ moved: boolean; reason?: string }> {
  if (!vscode.workspace.isTrusted) { return { moved: false, reason: "untrusted workspace" }; }
  if (antigravityBusy) { return { moved: false, reason: "a move is already running" }; }
  antigravityBusy = true;
  try {
    const extension = vscode.extensions.getExtension(ANTIGRAVITY_EXTENSION);
    if (!extension) { return { moved: false, reason: "the Antigravity extension is not installed" }; }
    if (!(await vscode.commands.getCommands(true)).includes(ANTIGRAVITY_MOVE)) { return { moved: false, reason: `${ANTIGRAVITY_MOVE} is not registered` }; }
    if (!extension.isActive) {
      const active = await Promise.race([Promise.resolve(extension.activate()).then(() => true, () => false), sleep(ACTIVATE_TIMEOUT_MS).then(() => false)]);
      if (!active) { void vscode.window.showWarningMessage("Antigravity did not finish starting in five seconds, so its chat was not moved."); return { moved: false, reason: "the extension did not activate" }; }
    }
    const before = countTabs(isAntigravityTab);
    try { await vscode.commands.executeCommand(ANTIGRAVITY_MOVE); }
    catch (error) { void vscode.window.showWarningMessage(`Antigravity could not move its chat: ${error instanceof Error ? error.message : "the command failed"}. Nothing was changed.`); return { moved: false, reason: "the command failed" }; }
    const moved = await waitFor(() => countTabs(isAntigravityTab) !== before, ROUTE_TIMEOUT_MS);
    if (!moved) { void vscode.window.showInformationMessage("Antigravity accepted the command but no chat tab appeared or went away. If the chat moved, ignore this notice."); }
    return moved ? { moved: true } : { moved: false, reason: "no tab change was seen" };
  } finally { antigravityBusy = false; }
}
