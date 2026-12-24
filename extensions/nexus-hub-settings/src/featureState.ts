/**
 * One place that decides what each control can do on each host, from what the running build offers.
 * It lists every path that exists, each with its source and a plain reason, and derives the headline
 * from the fastest working one. It has no `vscode` import: the editor probe gathers the inputs.
 */
import type { ShowRecord } from "./types";

export type Control = "effort" | "fast" | "approvals" | "tab" | "refresh" | "restart" | "usage";
export type Host = "claude" | "codex" | "cursor" | "antigravity";
export type Timing = "live" | "next-session" | "pending-build" | "manual" | "unavailable";
export type Source = "documented" | "relay" | "adapter" | "undocumented" | "none";

export interface FeaturePath { source: Source; timing: Timing; reason: string }
export interface FeatureState { headline: Timing; paths: FeaturePath[] }
export type FeatureStates = Record<Control, Partial<Record<Host, FeatureState>>>;

export const CONTROLS: readonly Control[] = ["effort", "fast", "approvals", "tab", "refresh", "restart", "usage"];
export const HOSTS: readonly Host[] = ["claude", "codex", "cursor", "antigravity"];
/** The hosts each control can concern. */
const CONTROL_HOSTS: Record<Control, readonly Host[]> = {
  effort: HOSTS, fast: ["claude", "codex", "cursor"], approvals: HOSTS, tab: ["claude", "codex", "antigravity"],
  refresh: ["codex"], restart: ["claude", "codex"], usage: HOSTS,
};
/** Fastest working timing first. */
const ORDER: readonly Timing[] = ["live", "next-session", "manual", "pending-build", "unavailable"];
export const COULD_NOT_CHECK = "could not check";

/** What a path needs from one engine row: the control, the tool, its state, and (for the model row) its value. */
export type ShowFact = Pick<ShowRecord, "control" | "tool" | "state"> & { value?: string | null };
export interface ExtensionFacts { id: string; version: string; keys: string[]; commands: string[]; editors?: string[] }
export interface RelayFacts { installed: boolean; connected: number }
export interface BuildFacts { version: string; exact: boolean; menu: boolean }
export interface FeatureInputs {
  editor: string;
  commands: readonly string[];
  extensions: Partial<Record<Host, ExtensionFacts | null>>;
  relay?: Partial<Record<"claude" | "codex", RelayFacts>>;
  builds?: Partial<Record<"claude" | "codex" | "cursor", BuildFacts>>;
  show?: readonly ShowFact[];
  /** Hosts whose usage alerts this editor offers. */
  usageHosts?: readonly Host[];
  /** The Codex tabs preference. Off means the Nexus title-bar button is hidden and Codex opens in the side bar. Unknown counts as on. */
  codexTabs?: boolean;
}

export const RELOAD_WEBVIEWS = "workbench.action.webview.reloadWebviewAction";
export const RESTART_HOST = "workbench.action.restartExtensionHost";
const LABEL: Record<Host, string> = { claude: "Claude Code", codex: "Codex", cursor: "Cursor", antigravity: "Antigravity" };
export const hostLabel = (host: Host): string => LABEL[host];

export function headlineOf(paths: readonly FeaturePath[]): Timing {
  for (const timing of ORDER) { if (paths.some((path) => path.timing === timing)) { return timing; } }
  return "unavailable";
}
const state = (paths: FeaturePath[]): FeatureState => ({ headline: headlineOf(paths), paths });
const path = (source: Source, timing: Timing, reason: string): FeaturePath => ({ source, timing, reason });
const unavailable = (reason: string): FeatureState => state([path("none", "unavailable", reason)]);
const WORKING: readonly Timing[] = ["live", "next-session"];
/** True when at least one path changes something without the user doing the work (live or next session). */
export const isWorking = (value: FeatureState | undefined): boolean => !!value && value.paths.some((p) => WORKING.includes(p.timing));

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const list = (value: unknown): string[] => Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

/** Every control and relevant host reads "could not check" when the inputs are unusable. */
export function couldNotCheck(): FeatureStates {
  const result = {} as FeatureStates;
  for (const control of CONTROLS) { result[control] = Object.fromEntries(CONTROL_HOSTS[control].map((host) => [host, unavailable(COULD_NOT_CHECK)])); }
  return result;
}

interface Context {
  editor: string; commands: readonly string[]; extensions: Partial<Record<Host, ExtensionFacts | null>>;
  relay: Partial<Record<"claude" | "codex", RelayFacts>>; builds: Partial<Record<"claude" | "codex" | "cursor", BuildFacts>>;
  show: readonly ShowFact[]; usageHosts: readonly Host[]; codexTabs: boolean;
}

const toolInstalled = (c: Context, host: Host): boolean => c.show.some((row) => row.tool === host && row.state !== "tool-not-installed");
function relevant(c: Context, host: Host): boolean {
  if (host === "cursor") { return /cursor/i.test(c.editor); }
  if (host === "antigravity") { return /antigravity/i.test(c.editor) || !!c.extensions.antigravity; }
  return !!c.extensions[host] || toolInstalled(c, host);
}

function effort(c: Context, host: Host): FeatureState {
  const paths: FeaturePath[] = [];
  if (host === "claude" || host === "codex") {
    const label = LABEL[host];
    if (toolInstalled(c, host) && c.show.some((row) => row.control === "effort" && row.tool === host && row.state !== "not-settable")) {
      paths.push(path("documented", "next-session", `${label} reads the saved effort from its settings file when a session starts.`));
    }
    const relay = c.relay[host];
    if (relay?.installed && relay.connected > 0) { paths.push(path("relay", "live", `The Nexus relay changes ${relay.connected} connected ${label} session${relay.connected === 1 ? "" : "s"} now.`)); }
    else if (relay?.installed) { paths.push(path("relay", "next-session", `No ${label} session is connected to the Nexus relay yet; a session opened from now on will be.`)); }
    const build = c.builds[host];
    if (c.extensions[host]) {
      if (build?.exact) { paths.push(path("adapter", "live", `The effort label in open ${label} chats follows the saved effort on this listed build (${build.version}).`)); }
      else { paths.push(path("adapter", "pending-build", `The effort label in open ${label} chats is not updated on ${build?.version ?? "this build"}.`)); }
    }
  } else if (host === "cursor") {
    const build = c.builds.cursor;
    if (build?.exact) { paths.push(path("adapter", "live", `Cursor ${build.version} is a listed build with an adapter.`)); }
    else { paths.push(path("adapter", "pending-build", `Cursor documents no setting for effort; the adapter exists for listed builds only${build ? `, and ${build.version} is not listed` : ""}.`)); }
    paths.push(path("none", "manual", "Nexus Hub does not set the effort of Cursor's agent."));
  } else {
    paths.push(path("none", "manual", "Antigravity documents no setting for effort."));
  }
  return paths.length ? state(paths) : unavailable(`No path was found for effort in ${LABEL[host]}.`);
}

/** The vendor's fast-mode page: on Fable the fastMode setting alone has no effect until /fast is typed in the session. */
const FAST_NEEDS_SLASH = /fable/i;
const SETTING_ALONE = "On the configured model the fastMode setting alone has no effect.";
const fastRowUsable = (c: Context, host: Host): boolean => c.show.some((row) => row.control === "fast" && row.tool === host && !["tool-not-installed", "not-settable"].includes(row.state));

function fast(c: Context, host: Host): FeatureState {
  const paths: FeaturePath[] = [];
  const label = LABEL[host];
  const build = host === "antigravity" ? undefined : c.builds[host];
  const manualModel = host === "claude" && FAST_NEEDS_SLASH.test(c.show.find((row) => row.control === "model" && row.tool === "claude")?.value ?? "");
  if (host === "claude" && fastRowUsable(c, host)) {
    paths.push(manualModel ? path("documented", "manual", SETTING_ALONE) : path("documented", "next-session", "Claude Code reads fastMode from its settings file when a session starts. Documented, not yet observed."));
  }
  if (host === "codex" && fastRowUsable(c, host)) { paths.push(path("documented", "next-session", "Codex reads service_tier from config.toml when a session starts. Documented, not yet observed.")); }
  if (host === "claude" && c.relay.claude?.installed) { paths.push(path("relay", "next-session", manualModel ? "The Nexus relay sends /fast to Claude Code sessions on this model." : "The Nexus launch setting passes Fast mode to each new Claude Code session.")); }
  if (build?.exact) { paths.push(path("adapter", "live", `The ${label} adapter applies Fast mode on this listed build (${build.version}).`)); }
  else if (host !== "antigravity" && (c.extensions[host] || host === "cursor")) { paths.push(path("adapter", "pending-build", `Fast mode in open ${label} chats is not available${build ? ` on ${build.version}` : ""}.`)); }
  return paths.length ? state(paths) : unavailable(`${label} offers no Fast mode path here.`);
}

function approvals(c: Context, host: Host): FeatureState {
  const claude = c.extensions.claude;
  if (host === "claude") {
    return claude?.keys.includes("claudeCode.initialPermissionMode")
      ? state([path("documented", "next-session", "claudeCode.initialPermissionMode sets the mode new Claude Code conversations start in.")])
      : unavailable("The installed Claude Code does not declare claudeCode.initialPermissionMode.");
  }
  if (host === "codex") { return state([path("documented", "manual", "Codex reads approval_policy from config.toml only when Custom (config.toml) is chosen as its permission mode.")]); }
  return state([path("none", "manual", `${LABEL[host]}'s command-line file is written, but the editor agent keeps the mode chosen in its own interface.`)]);
}

function tab(c: Context, host: Host): FeatureState {
  const paths: FeaturePath[] = [];
  if (host === "codex") {
    const codex = c.extensions.codex;
    // Either route the button can take: the vendor editor type first, then the documented command.
    const declared = !!codex && (!!codex.editors?.includes("chatgpt.conversationEditor")
      || codex.commands.includes("chatgpt.newCodexPanel") && c.commands.includes("chatgpt.newCodexPanel"));
    const menu = !!c.builds.codex?.menu;
    if (declared) {
      if (!c.codexTabs) { paths.push(path("documented", "manual", "The Codex tabs preference is off, so the Nexus title-bar button is hidden and Codex opens in the side bar.")); }
      else if (menu) { paths.push(path("documented", "live", "The Nexus title-bar button is hidden on this listed build because Codex's own button opens the tab; no Codex file is changed by Nexus Hub beyond that listed-build route.")); }
      else { paths.push(path("documented", "live", "The Nexus title-bar button opens Codex in an editor tab; no Codex file is changed.")); }
    }
    if (menu) { paths.push(c.codexTabs ? path("adapter", "live", "Codex's own title-bar button is routed to a tab on this listed build.") : path("adapter", "manual", "Codex's own title-bar button is routed to Nexus Hub on this listed build, but the Codex tabs preference is off, so it opens the side bar.")); }
    if (!paths.length) { paths.push(path("none", "unavailable", "Codex does not declare the command that opens a new Codex panel.")); }
  } else if (host === "antigravity") {
    const facts = c.extensions.antigravity;
    if (facts && c.commands.includes("antigravity.moveBetweenEditorAndSidebar")) { paths.push(path("undocumented", "live", "The Nexus icon runs the Antigravity command that moves the chat between the side bar and a tab. The vendor does not document that command.")); }
    else { paths.push(path("none", "manual", "The vendor's command that moves the Antigravity view is not registered here.")); }
  } else if (host === "claude") {
    paths.push(c.extensions.claude?.keys.includes("claudeCode.preferredLocation")
      ? path("documented", "next-session", "claudeCode.preferredLocation chooses the side bar or an editor tab for new Claude Code conversations.")
      : path("none", "unavailable", "The installed Claude Code does not declare claudeCode.preferredLocation."));
  }
  return state(paths);
}

function editorCommand(c: Context, command: string, what: string): FeaturePath | undefined {
  return c.commands.includes(command) ? path("documented", "live", `The editor's own command ${what} is available, and it affects the whole window.`) : undefined;
}
function refresh(c: Context): FeatureState {
  const paths: FeaturePath[] = [];
  if (c.builds.codex?.exact) { paths.push(path("adapter", "live", "Refresh reloads only the selected Codex tab on this listed build.")); }
  const fallback = editorCommand(c, RELOAD_WEBVIEWS, "Reload Webviews");
  if (fallback) { paths.push(fallback); }
  return paths.length ? state(paths) : unavailable(`This editor does not provide Developer: Reload Webviews (${RELOAD_WEBVIEWS}).`);
}
function restart(c: Context, host: Host): FeatureState {
  const paths: FeaturePath[] = [];
  const build = c.builds[host as "claude" | "codex"];
  if (build?.exact) { paths.push(path("adapter", "live", `Restart affects only ${LABEL[host]} on this listed build.`)); }
  const fallback = editorCommand(c, RESTART_HOST, "Restart Extension Host");
  if (fallback) { paths.push(fallback); }
  return paths.length ? state(paths) : unavailable(`This editor does not provide Developer: Restart Extension Host (${RESTART_HOST}).`);
}

function usage(c: Context, host: Host): FeatureState {
  return c.usageHosts.includes(host)
    ? state([path("none", "live", `Usage alerts are offered for ${LABEL[host]} in this editor.`)])
    : unavailable(`Usage alerts are not offered for ${LABEL[host]} in this editor.`);
}

function resolveOne(c: Context, control: Control, host: Host): FeatureState {
  switch (control) {
    case "effort": return effort(c, host);
    case "fast": return fast(c, host);
    case "approvals": return approvals(c, host);
    case "tab": return tab(c, host);
    case "refresh": return refresh(c);
    case "restart": return restart(c, host);
    case "usage": return usage(c, host);
  }
}

/** Each control and host with every path that exists on the running build. Unusable input reads "could not check". */
export function resolveFeatureStates(inputs: unknown): FeatureStates {
  if (!isObject(inputs) || typeof inputs.editor !== "string" || !Array.isArray(inputs.commands) || !isObject(inputs.extensions)) { return couldNotCheck(); }
  const extensions: Partial<Record<Host, ExtensionFacts | null>> = {};
  for (const host of HOSTS) {
    const raw = (inputs.extensions as Record<string, unknown>)[host];
    extensions[host] = isObject(raw) && typeof raw.id === "string" ? { id: raw.id, version: typeof raw.version === "string" ? raw.version : "unknown", keys: list(raw.keys), commands: list(raw.commands), editors: list(raw.editors) } : null;
  }
  const context: Context = {
    editor: inputs.editor, commands: list(inputs.commands), extensions,
    relay: isObject(inputs.relay) ? inputs.relay as Context["relay"] : {},
    builds: isObject(inputs.builds) ? inputs.builds as Context["builds"] : {},
    show: Array.isArray(inputs.show) ? (inputs.show as Context["show"]).filter((row) => isObject(row)) : [],
    usageHosts: list(inputs.usageHosts).filter((host): host is Host => (HOSTS as readonly string[]).includes(host)),
    codexTabs: inputs.codexTabs !== false,
  };
  const result = {} as FeatureStates;
  for (const control of CONTROLS) {
    result[control] = {};
    for (const host of CONTROL_HOSTS[control]) { if (relevant(context, host)) { result[control][host] = resolveOne(context, control, host); } }
  }
  return result;
}

/** The previous result kept after a failed or slow probe: every reason says so. */
export function markStale(states: FeatureStates): FeatureStates {
  const result = {} as FeatureStates;
  for (const control of CONTROLS) {
    result[control] = Object.fromEntries(Object.entries(states[control]).map(([host, value]) => [host, { headline: value.headline, paths: value.paths.map((p) => p.reason.endsWith("(last known result)") ? p : { ...p, reason: `${p.reason} (last known result)` }) }]));
  }
  return result;
}

export function emptyFeatureStates(): FeatureStates { return Object.fromEntries(CONTROLS.map((control) => [control, {}])) as unknown as FeatureStates; }

/** Plain words for a timing. */
export const TIMING_WORDS: Record<Timing, string> = { live: "Live", "next-session": "Next session", "pending-build": "Pending build", manual: "Manual", unavailable: "Unavailable" };
