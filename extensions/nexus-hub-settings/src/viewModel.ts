import type { AlertProvider, UsageAlerts } from "./usageAlerts";
import type { LiveEffortSummary } from "./liveEffort";
import type { UiEffortSummary } from "./vendorUi";
import { CONTROLS, COULD_NOT_CHECK, TIMING_WORDS, hostLabel, isWorking, type FeatureStates, type Host, type Timing } from "./featureState";
import type { SessionDefaults } from "./sessionDefaults";
import { isDeepStrictEqual } from "node:util";
import type { EditorLayers } from "./editorWrites";
import { EditorAgentReport, ExplainData, ExplainWrite, ModeChoice, ShowRecord, ShowReport, State, Surface } from "./types";
import { INSTALL_COMMAND } from "./cliBridge";
import type { AgentOptions, OwnAgent } from "./agents";

/**
 * Pure mapping from the engine's JSON to what the webview draws. Nothing here talks
 * to VS Code, the file system, or the command line, so the panel's states can be
 * checked against `nexus-hub settings show --json` row for row.
 */

/**
 * The vendor's own wording for the VS Code Copilot Chat auto-approve switch
 * (`chat.tools.global.autoApprove`), from the settings reference fetched 2026-10-30 and
 * recorded in docs/policy/settings-control-contract.md. The configuration API skips the
 * dialog VS Code shows when a person flips the switch, so the panel repeats the warning.
 */
export const VSCODE_AUTO_APPROVE_WARNING = "Automatically approve all tools - this setting disables critical security protections";

/** The only hosts the "Open source" action may open. Every host is a vendor documentation site. */
export const SOURCE_HOSTS: readonly string[] = [
  "code.claude.com",
  "platform.claude.com",
  "code.visualstudio.com",
  "docs.github.com",
  "developers.openai.com",
  "learn.chatgpt.com",
  "cursor.com",
  "antigravity.google",
  "www.antigravity.google",
];

export function isAllowedSource(url: string | undefined): url is string {
  if (!url) {
    return false;
  }
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && parsed.username === "" && parsed.password === "" && SOURCE_HOSTS.includes(parsed.hostname);
  } catch {
    return false;
  }
}

export type Tone = "ok" | "info" | "warn" | "muted" | "error";
export type Icon = "check" | "dot" | "warning" | "lock" | "info" | "x" | "question";

export interface Badge {
  text: string;
  icon: Icon;
  tone: Tone;
}

const BADGES: Record<State, { text: string; icon: Icon; tone: Tone }> = {
  "in-effect": { text: "In effect", icon: "check", tone: "ok" },
  "tool-default": { text: "Tool default", icon: "dot", tone: "info" },
  "overridden-by": { text: "Overridden by", icon: "warning", tone: "warn" },
  "not-settable": { text: "Not settable", icon: "lock", tone: "muted" },
  "not-covered": { text: "Not covered", icon: "warning", tone: "warn" },
  "unverified-for-version": { text: "Unverified for version", icon: "question", tone: "warn" },
  "tool-not-installed": { text: "Not installed", icon: "x", tone: "muted" },
  "cannot-detect": { text: "Cannot detect", icon: "question", tone: "warn" },
};

/** One state in, one badge out. The text names the state, so color is never the only signal. */
export function badgeFor(state: State, detail?: string | null, layer?: string | null): Badge {
  const base = BADGES[state];
  if (state === "overridden-by") {
    return { ...base, text: layer ? `${base.text} ${layer}` : base.text };
  }
  if ((state === "not-covered" || state === "unverified-for-version") && detail) {
    return { ...base, text: `${base.text} ${detail}` };
  }
  return { ...base };
}

export interface RowView {
  tool: string;
  installed?: boolean;
  toolLabel: string;
  surface: Surface;
  surfaceLabel: string;
  state: State;
  badge: Badge;
  value: string | null;
  layerValue: string | null;
  fix: string | null;
  detail: string | null;
  caveats: string[];
  /** The row's tool can be written for this control (set is allowed for it). */
  canSet: boolean;
  removable: { tool: string; weakens: boolean; reason: string } | null;
  matchesDefault?: boolean;
  mappedEffort?: string;
}

export interface SourceView {
  write: string;
  tool: string;
  surfaceLabel: string;
  file: string;
  key: string;
  takesEffect: string;
  admitted: boolean;
  reason: string | null;
  source: string;
  canOpen: boolean;
  weakens: boolean;
  notes: string | null;
  layers: { kind: string; locator: string; fix: string }[];
  /** What to call this write in a button or a list: its key, or the tool and surface when no key is documented. */
  name: string;
  /** The one-line description of where the write goes. */
  keyLine: string;
  /** The tool and surface that own the write, which tells apart two writes that share a key name. */
  owner: string;
}

export interface ControlView {
  id: string;
  label: string;
  kind: "choice" | "text";
  choices: string[];
  weakeningChoices: string[];
  suggestions: Record<string, string[]>;
  perTool: boolean;
  perToolOverride: boolean;
  neverWritten: string[];
  canApply: boolean;
  takesEffect: string;
  rows: RowView[];
  sources: SourceView[];
}

export interface OutcomeRow {
  tool: string;
  label: string;
  effort: string;
  posture: string;
}

export interface Notice {
  level: "info" | "warn" | "error";
  text: string;
  lines?: string[];
}

export interface ErrorCard {
  title: string;
  message: string;
  command: string;
  fix: string;
}

export interface ViewModel {
  approvals?: ApprovalsView | null;
  /** Present only while a person is asked to confirm a weaker approval mode inside the panel. */
  confirm?: ConfirmView;
  status: "ready" | "error";
  readOnly: boolean;
  readOnlyReason: string | null;
  header: { profile: string; platform: string; project: string | null; note: string };
  controls: ControlView[];
  outcome: { title: string; rows: OutcomeRow[]; notes: string[] };
  error: ErrorCard | null;
  notice: Notice | null;
  busy: boolean;
  preferences?: PreferencesSummary;
  codexAvailable?: boolean;
  /** The controls an agent in this editor takes; absent draws all of them. */
  agentOptions?: AgentOptions;
  liveEffort?: LiveEffortSummary;
  uiEffort?: UiEffortSummary;
  hubVersion?: string;
  sessionDefaults?: SessionDefaults;
  usageAlerts?: UsageAlerts;
  usageAlertProviders?: AlertProvider[];
  editorCapabilities?: EditorCapabilities;
  /** What each control can do on each host on the running build, from run-time probes. */
  features?: FeatureStates;
  /** Plain lines under the tab feature, built from which Nexus tab buttons show. */
  tabNotes?: string[];
  /** One group per control: the headline and each path with its source and reason, per host. */
  featureLines?: FeatureLineView[];
  /** Requested, acknowledged and in-effect effort, in words, built from the relay rows. */
  effortEffect?: string[];
  /** The same three states for Fast and the approval mode per provider, and the chats Nexus does not control. */
  liveLines?: string[];
  /** True when an open chat waits for a person to confirm Fast on. */
  fastPending?: boolean;
  /** Why Fast mode has no working path; null when it has one. */
  fastModeReason?: string | null;
  /** The Nexus Fast value beside each vendor's actual setting. */
  fast?: FastView;
  /** Why Restart has no path for a provider; absent when it has one. */
  restartReasons?: Partial<Record<"claude" | "codex", string>>;
  applicationIssues?: string[];
  /** The shared attention report, attached when the model is sent to the panel. */
  attention?: AttentionReport;
}

/** One vendor's Fast setting as the engine read it, next to the Nexus switch. */
export interface FastRowView {
  host: string;
  label: string;
  /** The vendor's own setting; null when it could not be read. An unset key reads off, the tool default. */
  vendor: "on" | "off" | "other" | null;
  /** When it applies, in the words of the feature states ("Next session", "Manual"). */
  timing: string;
  /** True when the vendor setting is not what the Nexus switch says. The panel then offers an explicit apply action. */
  differs: boolean;
  /** True when Fast is on in the vendor file and Nexus holds no value, so it was set outside Nexus Hub. */
  outside: boolean;
  note: string;
}
export interface FastView { nexus: "on" | "off" | null; rows: FastRowView[] }

/** The Nexus Fast value (the engine's `fast` row for `internal`) and one row per vendor the engine reports. Never writes. */
export function fastView(report: ShowReport, features: FeatureStates | undefined): FastView {
  const records = report.records.filter((row) => row.control === "fast");
  const held = records.find((row) => row.tool === "internal")?.value;
  const nexus = held === "on" || held === "off" ? held : null;
  const rows = records.filter((row) => row.tool !== "internal" && row.surface === "cli" && row.state !== "tool-not-installed" && row.state !== "not-settable").map((row): FastRowView => {
    const label = report.tools[row.tool]?.label ?? row.tool;
    const readable = row.state !== "cannot-detect";
    const vendor = !readable ? null : row.value === "on" ? "on" : row.value === "off" || row.value === null ? "off" : "other";
    const outside = vendor === "on" && nexus === null && row.caveats.some((line) => line.includes("outside Nexus-Hub"));
    const differs = readable && nexus !== null && vendor !== nexus && !(vendor === "other" && nexus === "off");
    const state = features?.fast[row.tool as Host];
    const timing = state ? TIMING_WORDS[state.headline] : "Next session";
    const note = !readable ? `${label}: the settings file could not be read, so nothing is written.${row.detail ? " " + row.detail : ""}`
      : row.state === "overridden-by" ? `${label}: ${row.layer ?? "another setting"} overrides it.`
      : outside ? `${label}: Fast is on in its own setting; set outside Nexus Hub.`
      : vendor === "other" ? `${label}: its setting holds a value Nexus Hub does not write, so it is left as it is.`
      : differs ? `${label}: Fast is ${vendor} in its own setting; the Nexus switch is ${nexus}.`
      : `${label}: Fast is ${vendor} in its own setting.`;
    return { host: row.tool, label, vendor, timing, differs, outside, note };
  });
  return { nexus, rows };
}

export const APPROVAL_VALUES = ["manual", "auto", "full-auto"] as const;
export type ApprovalValue = (typeof APPROVAL_VALUES)[number];

export interface ApprovalOption {
  value: ApprovalValue;
  label: string;
  outcome: string;
  /** What the derived host posture does for each tool, and which tools cannot be set. */
  toolLines: string[];
  /** The same tools as structured rows, for the compact confirmation. */
  toolRows: PostureToolRow[];
  /** The engine's choice for each row in the same order, or null for an older engine. */
  toolChoices: (ModeChoice | null)[];
  /** The engine's own choice for every tool surface, in the report's order. */
  choices: ModeChoice[];
  weakens: boolean;
}

export interface PostureToolRow {
  label: string;
  settable: boolean;
  detail: string;
  tool: string;
  surface: string;
}

/** One rated row of the confirmation card: a 1 to 5 value and a few words that say what it means. */
export interface ConfirmRating {
  label: string;
  level: 1 | 2 | 3 | 4 | 5;
  /** Which end is good for the person: "high" for Speed and Automation, "low" for Risk and Cost. It only colors the dots. */
  better: "high" | "low";
  note: string;
}

/** What the panel's in-panel confirmation draws; the id ties the answer to this one question. */
export interface ConfirmView {
  id: string;
  /** The control that asked; the panel draws the card next to it. Absent means the approval mode. */
  origin?: "fast" | "approvals";
  /** The approval mode the card asks about; the panel draws the card under that option and shows it as chosen while the card is open. */
  value?: ApprovalValue;
  title: string;
  summary: string;
  confirmLabel: string;
  ratings: ConfirmRating[];
}

export interface ApprovalsView {
  value: ApprovalValue;
  requested: ApprovalValue | null;
  /** True when the sealed file is absent or invalid and the checker acts as Manual. */
  fallback: boolean;
  reason: string;
  text: string;
  hostToolsMatch: boolean;
  derivedPosture: string;
  /** The `full-auto` option runs as Auto where no guard hook is registered. */
  guardMissing: boolean;
  /** Host keys that differ from the mode, one plain line each; the apply button shows only when there are some. */
  mismatches: string[];
  /** One short line per installed host that has a step left for the user. */
  rows: ApprovalRowView[];
  /** The editors' own agents, as the engine read their files. */
  editors?: Record<string, EditorAgentReport>;
  /** Set inside Cursor or Antigravity when that editor's own agent can be controlled. */
  own?: OwnAgentView;
  /** True when an open chat waits for a person to confirm a looser mode; the panel then offers the confirmation. */
  pending?: boolean;
  /** A short success line after a mode was applied; the panel removes it after a few seconds. */
  applied: string | null;
  options: ApprovalOption[];
}

export interface OwnAgentView {
  /** Replaces the shared selection; "" selects nothing. Absent keeps the shared value. */
  selected?: ApprovalValue | "";
  /** True when no other agent is in this editor, so the choices describe only its own. */
  only: boolean;
  line: string | null;
}

/** What Cursor's or Antigravity's panel shows: the state comes from that editor's file, never from memory. */
export function ownAgentView(view: ApprovalsView, editor: OwnAgent, only: boolean): OwnAgentView | undefined {
  const state = view.editors?.[editor];
  if (!state) { return undefined; }
  // We run inside this editor, so a data folder the engine did not find means its mode is not known, never that it is absent.
  if (!state.installed) { return { only, line: `${state.label}'s own mode is not known.`, selected: "" }; }
  if (!state.offers.length) { return undefined; }
  const shared = view.fallback ? null : view.guardMissing ? view.requested : view.value;
  const autoInCursor = editor === "cursor" && shared === "auto" && state.selected === "manual";
  // Beside another agent the panel shows the shared value, so a file that says something else is named instead.
  const differs = only || autoInCursor || !shared ? null
    : state.selected ? (state.selected === shared ? null : `${state.label} is on ${APPROVAL_LABELS[state.selected]}.`)
    : state.custom ? `Custom (set in ${state.label}).` : null;
  // A chat the person set to Turbo stays there whatever the panel says, so Antigravity says so; the file wins.
  // No value in the editor's file, or a file that cannot be read: the editor follows a pick the panel cannot see.
  const unknown = !state.selected && !state.custom;
  const line = autoInCursor ? "Auto is on. Cursor uses Manual."
    : unknown ? `${state.label}'s own mode is not known.`
    : differs ?? (editor !== "antigravity" ? null
      : state.custom ? "Custom (set in Antigravity)." : "A chat where you picked a mode keeps it.");
  const selected = autoInCursor || unknown || differs || (editor === "antigravity" && state.custom) ? "" : only ? state.selected ?? "" : undefined;
  return { only, line, ...(selected === undefined ? {} : { selected }) };
}

const APPROVAL_LABELS: Record<ApprovalValue, string> = { manual: "Manual", auto: "Auto", "full-auto": "Fully automated" };
/** The plain success line after a mode was applied: the file keys and the editor key are both written. */
export function appliedLine(value: ApprovalValue, outcome?: HostOutcome, relayed = false): string {
  const tail = relayed
    ? `New conversations start in ${APPROVAL_LABELS[value]}. Open conversations that Nexus controls follow it on their next turn; the others keep their current mode.`
    : `New conversations start in ${APPROVAL_LABELS[value]}. Open conversations keep their current mode.`;
  return outcome ? `${outcomeText(outcome)} ${tail}` : `Applied. ${tail}`;
}
/** Which hosts a set wrote and which it did not, each with its reason. */
export interface HostOutcome { saved: string[]; notChanged: string[]; notes?: string[] }
/** "Saved for:" names only hosts that were written; "Not changed:" names every other host and why. A set that wrote nothing says so. */
export function outcomeText(outcome: HostOutcome): string {
  const saved = outcome.saved.length ? `Saved for: ${outcome.saved.join(", ")}.` : "Nothing was written.";
  const line = outcome.notChanged.length ? `${saved} Not changed: ${outcome.notChanged.join("; ")}.` : saved;
  return [line, ...(outcome.notes ?? [])].join(" ");
}

const APPROVAL_OUTCOMES: Record<ApprovalValue, string> = {
  manual: "Asks for every decision in an implementation run.",
  auto: "Asks once at the start of a run, then only for a short fixed list of cases.",
  "full-auto": "Never asks. Stops with a plain message at a fixed limit or an unplanned high-risk action.",
};
const POSTURE_FOR: Record<ApprovalValue, string> = { manual: "ask", auto: "auto", "full-auto": "full-auto" };
/** Fixed limits that stay in every mode; shown before a weaker mode is confirmed. */
export const APPROVAL_STOPS: readonly string[] = [
  "The re-push bound (at most 3) and the deletion rule still stop a run.",
  "No mode changes the repository, remote, branch, tag, or version.",
  "Spend caps are shown, not measured: no mode raises one, and none is enforced by a stop.",
];
const GUARD_NOTE = "Runs as Auto in a tool without the guard hook (only Claude Code has it today).";

const BYPASS_TOGGLE_KEY = "claudeCode.allowDangerouslySkipPermissions";
const INITIAL_MODE_KEY = "claudeCode.initialPermissionMode";
const BYPASS_TOGGLE_NOTE =
  'Note: in Claude Code, bypass in new chats needs "Allow dangerously skip permissions". Nexus-Hub never sets that toggle.';

/** True when the user turned the bypass toggle on, false when it is off or unset, null when it cannot be read. */
export function bypassToggleState(inspect: (key: string) => EditorLayers): boolean | null {
  const layers = inspect(BYPASS_TOGGLE_KEY);
  if (!layers.registered) {
    return null;
  }
  return (layers.globalValue ?? layers.defaultValue) === true;
}

/** The editor values the engine cannot read, passed with a show or a set: the bypass toggle, when the extension that owns it is installed. */
export function editorStateFor(inspect: (key: string) => EditorLayers): Record<string, boolean | string | null> {
  const state: Record<string, boolean | string | null> = {};
  const toggle = bypassToggleState(inspect);
  if (toggle !== null) {
    state[BYPASS_TOGGLE_KEY] = toggle;
  }
  const initial = inspect(INITIAL_MODE_KEY);
  if (initial.registered) {
    // Only the user (Global) layer counts: the Claude Code extension ignores workspace values.
    state[INITIAL_MODE_KEY] = typeof initial.globalValue === "string" ? initial.globalValue : null;
  }
  return state;
}

/** Only controls backed by this editor's integrations are exposed; one module (`featureState.ts`) decides capability. */
export interface EditorCapabilities {
  extensionSettings: boolean;
  fastMode: boolean;
}
/** Undefined when the states are unknown, so a panel without a probe keeps every control as it was. */
export function capabilitiesFor(appName: string, features: FeatureStates | undefined): EditorCapabilities | undefined {
  if (!features) { return undefined; }
  const standalone = /antigravity|gemini|cursor/i.test(appName);
  const fastHosts = Object.values(features.fast);
  return { extensionSettings: !standalone && (!!features.restart.claude || !!features.restart.codex), fastMode: fastHosts.some((value) => isWorking(value)) };
}
/** One short line when Fast has no working path; the longer reasons stay in the feature states. */
export function fastModeReason(features: FeatureStates | undefined): string | null {
  if (!features || Object.values(features.fast).some((value) => isWorking(value))) { return null; }
  const paths = Object.values(features.fast).flatMap((value) => value.paths);
  return paths.length && paths.every((path) => path.reason === COULD_NOT_CHECK) ? COULD_NOT_CHECK : "Not available here.";
}

/** A provider whose Restart has no path at all, with the reason; the panel disables the button and states it. */
export function restartReasons(features: FeatureStates | undefined): Partial<Record<"claude" | "codex", string>> {
  const result: Partial<Record<"claude" | "codex", string>> = {};
  for (const provider of ["claude", "codex"] as const) {
    const state = features?.restart[provider];
    if (state && state.headline === "unavailable") { result[provider] = state.paths[0]?.reason || "could not check"; }
  }
  return result;
}

export interface FeatureLineView {
  control: string;
  label: string;
  hosts: { host: string; label: string; headline: Timing; words: string; paths: { source: string; timing: string; reason: string }[] }[];
  /** Set when the states are missing for this control: the line reads "could not check". */
  unchecked?: boolean;
}
const CONTROL_LABELS: Record<string, string> = { effort: "Effort", fast: "Fast mode", approvals: "Approval mode", tab: "Tab button", refresh: "Refresh Codex tab", restart: "Restart", usage: "Usage alerts" };
const SHOWN_CONTROLS = ["effort", "fast", "approvals", "tab", "refresh", "restart"];
/** Text states each timing in words; color is never the only signal. A missing state or reason reads "could not check". */
export function featureLines(features: FeatureStates | undefined): FeatureLineView[] {
  return SHOWN_CONTROLS.filter((id) => (CONTROLS as readonly string[]).includes(id)).flatMap((id): FeatureLineView[] => {
    const states = features?.[id as keyof FeatureStates];
    if (!features) { return [{ control: id, label: CONTROL_LABELS[id]!, hosts: [], unchecked: true }]; }
    const hosts = Object.entries(states ?? {}).map(([host, value]) => ({
      host, label: hostLabel(host as Host), headline: value.headline, words: TIMING_WORDS[value.headline],
      paths: value.paths.map((path) => ({ source: path.source, timing: TIMING_WORDS[path.timing], reason: path.reason || "could not check" })),
    }));
    return hosts.length ? [{ control: id, label: CONTROL_LABELS[id]!, hosts }] : [];
  });
}

const EFFORT_WORDS: Record<string, string> = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max", ultra: "Ultra" };
const effortWord = (value: string | null): string => value ? EFFORT_WORDS[value] ?? value : "not reported yet";
const plural = (count: number, noun: string): string => `${count} ${noun}${count === 1 ? "" : "s"}`;
/**
 * Requested, acknowledged and in effect, in three separate statements per provider. A manual pick is the user's
 * choice, not a fault, and the vendor's own label can lag. Every differing group is listed, never cut off.
 */
export function effortEffectLines(model: Pick<ViewModel, "controls" | "liveEffort">): string[] {
  const rows = model.liveEffort?.sessions ?? [];
  if (!rows.length) { return []; }
  const requested = summarizePreferences(model).effort;
  const lines: string[] = [];
  for (const provider of ["claude", "codex"] as const) {
    const own = rows.filter((row) => row.provider === provider);
    if (!own.length) { continue; }
    const label = provider === "claude" ? "Claude Code" : "Codex";
    const acknowledged = own.filter((row) => row.acknowledged === true).length;
    const groups = new Map<string, number>();
    for (const row of own) {
      const key = `${effortWord(row.effective)}${row.manual ? " (your choice in the session)" : ""}${row.stale ? " (last known)" : ""}`;
      groups.set(key, (groups.get(key) ?? 0) + 1);
    }
    lines.push(`${label}: requested ${requested ? effortWord(requested) : "no shared level"}; ${acknowledged} of ${plural(own.length, "session")} acknowledged it; in effect: ${[...groups].map(([value, count]) => `${plural(count, "session")} ${value}`).join(", ")}.`);
  }
  if (lines.length) { lines.push("An acknowledgment is not the value in effect. The vendor's own effort label is shown by the vendor; Nexus cannot change it."); }
  return lines;
}

/** The engine's own posture-to-vendor maps, read from its catalog (`scripts/lib/settings_control/catalog.json`); nothing is copied here. */
export interface VendorMaps { claude?: Record<string, string>; codexPolicy?: Record<string, string>; codexSandbox?: Record<string, string>; codexReviewer?: Record<string, string> }
export function readVendorMaps(catalog: unknown): VendorMaps {
  const maps: VendorMaps = {};
  const writes = catalog && typeof catalog === "object" ? (catalog as { writes?: unknown }).writes : undefined;
  for (const item of Array.isArray(writes) ? writes : []) {
    if (!item || typeof item !== "object") { continue; }
    const write = item as { kind?: unknown; tool?: unknown; surface?: unknown; key_path?: unknown; value_map?: unknown };
    if (write.kind !== "vendor" || write.surface !== "cli" || !write.value_map || typeof write.value_map !== "object" || !Array.isArray(write.key_path)) { continue; }
    const map = write.value_map as Record<string, string>, key = write.key_path.join(".");
    if (write.tool === "claude" && key === "permissions.defaultMode") { maps.claude = map; }
    if (write.tool === "codex" && key === "approval_policy") { maps.codexPolicy = map; }
    if (write.tool === "codex" && key === "sandbox_mode") { maps.codexSandbox = map; }
    if (write.tool === "codex" && key === "approvals_reviewer") { maps.codexReviewer = map; }
  }
  return maps;
}
/** The vendor values the relay should apply for one Nexus mode: each tool's effective posture value (with the fallbacks the engine chose), mapped by the engine's own tables. */
export interface ApprovalTargets { claude?: string; codex?: { approvalPolicy: string; sandbox: string; reviewer?: "user" | "auto_review" } }
export function approvalTargets(report: ShowReport | null, mode: ApprovalValue, maps: VendorMaps): ApprovalTargets {
  const choices = report?.approvals?.tools?.[mode] ?? [];
  const targets: ApprovalTargets = {};
  // Open chats in the editor belong to the editor surface; the command-line row is the fallback when the engine lists none.
  const claude = choices.find((choice) => choice.tool === "claude" && choice.surface === "vscode-host") ?? choices.find((choice) => choice.tool === "claude" && choice.surface === "cli");
  const claudeValue = claude ? maps.claude?.[claude.effective] : undefined;
  if (claudeValue) { targets.claude = claudeValue; }
  const codex = choices.find((choice) => choice.tool === "codex" && choice.surface === "cli");
  const policy = codex ? maps.codexPolicy?.[codex.effective] : undefined, sandbox = codex ? maps.codexSandbox?.[codex.effective] : undefined;
  const reviewer = codex ? maps.codexReviewer?.[codex.effective] : undefined;
  if (policy && sandbox) { targets.codex = { approvalPolicy: policy, sandbox, ...(reviewer === "user" || reviewer === "auto_review" ? { reviewer } : {}) }; }
  return targets;
}

const CLAUDE_MODE_WORDS: Record<string, string> = { default: "Manual", acceptEdits: "Edit automatically", auto: "Auto", bypassPermissions: "Bypass permissions", plan: "Plan", dontAsk: "Don't ask" };
const liveValue = (field: "fast" | "approval", value: string | null, provider: "claude" | "codex"): string => {
  if (!value) { return "not read back yet"; }
  if (field === "fast") { return value; }
  return provider === "claude" ? CLAUDE_MODE_WORDS[value] ?? value : value.split("|").join(" / ");
};
/**
 * Fast and the approval mode per provider, each as requested, acknowledged and in effect, where "in effect" is shown
 * only from a read-back. A chat that reports no row is not controlled by Nexus and is never counted as changed.
 */
export function liveFieldLines(model: Pick<ViewModel, "liveEffort">): string[] {
  const live = model.liveEffort;
  if (!live) { return []; }
  const lines: string[] = [];
  const names = { claude: "Claude Code", codex: "Codex" } as const;
  for (const provider of ["claude", "codex"] as const) {
    const rows = (live.sessions ?? []).filter((row) => row.provider === provider);
    for (const field of ["fast", "approval"] as const) {
      const own = rows.map((row) => row[field]).filter((entry): entry is NonNullable<typeof entry> => !!entry && !!entry.requested);
      if (!own.length) { continue; }
      const word = field === "fast" ? "Fast" : "Approval mode";
      const acknowledged = own.filter((entry) => entry.acknowledged === true).length;
      const groups = new Map<string, number>();
      for (const entry of own) {
        const key = `${entry.effective ? liveValue(field, entry.effective, provider) : "not read back yet"}${entry.note ? ` (${entry.note})` : ""}`;
        groups.set(key, (groups.get(key) ?? 0) + 1);
      }
      lines.push(`${names[provider]} ${word}: requested ${liveValue(field, own[0]!.requested, provider)}; ${acknowledged} of ${plural(own.length, "chat")} acknowledged it; in effect after read-back: ${[...groups].map(([value, count]) => `${plural(count, "chat")} ${value}`).join(", ")}. A change applies on the next turn.`);
    }
  }
  for (const label of live.missing ?? []) { lines.push(`${label}: some open chats are not controlled by Nexus (opened before the relay or before the window reload). Reload the window to connect them.`); }
  return lines;
}
/**
 * The hosts whose approval mode the relay applies, so their row says nothing: the relay is installed, the engine gave a
 * value for the host, no chat of that host is outside Nexus's control, and no connected chat reports a refusal, a
 * missing read-back or a wait for confirmation. Anything else keeps its line.
 */
export function appliedHosts(live: LiveEffortSummary | undefined, targets: ApprovalTargets): ("claude" | "codex")[] {
  if (!live || live.error) { return []; }
  const labels = { claude: "Claude Code", codex: "Codex" } as const;
  return (["claude", "codex"] as const).filter((provider) => {
    if (!live.installed?.includes(provider) || !targets[provider] || live.missing?.includes(labels[provider])) { return false; }
    const rows = (live.sessions ?? []).filter((row) => row.provider === provider);
    return rows.every((row) => row.approval?.acknowledged === true && !row.approval.note);
  });
}
/** True when a connected chat holds a looser value that only a person's confirmation can apply. */
export function waitingForConfirmation(model: Pick<ViewModel, "liveEffort">, field: "fast" | "approval"): boolean {
  const held = ["waiting for confirmation", "what this chat is set to is not known"];
  return (model.liveEffort?.sessions ?? []).some((row) => held.includes(row[field]?.note ?? ""));
}

/** The two sentences that go with the Nexus tab buttons; empty when no Nexus button shows. */
export function tabNotesFor(buttons: { codex: boolean; antigravity: boolean }): string[] {
  const notes: string[] = [];
  if (buttons.codex) { notes.push("Codex's own title-bar button still opens the side bar. The editor lets you hide it from the title bar's right-click menu where it offers Hide. The Nexus button opens Codex in a tab."); }
  if (buttons.antigravity) { notes.push("The Antigravity tab is not restored after a window reload."); }
  return notes;
}

/**
 * Dated observations a person recorded in the proof matrix (`docs/policy/settings-control-contract.md`), by host.
 * A row says "Observed" only for a host listed here; the panel never infers it from a run-time file. Empty until a
 * person records one with the date, the host build and the probe output.
 */
export const APPROVAL_OBSERVATIONS: Readonly<Partial<Record<Host, string>>> = {};

/** One approval row per installed host that has a step for the user: one short line, never a paragraph. */
export interface ApprovalRowView {
  host: string;
  label: string;
  /** The user's next step in at most 100 characters, naming the tool. */
  line: string;
  /** When it applies, in the words of the feature states ("Next session", "Manual"). */
  timing: string;
  /** The dated observation for this host, or null: the row never reads "observed" without one. */
  observed: string | null;
}

/** The longest line a row may show. */
export const APPROVAL_LINE_MAX = 100;
const APPROVAL_STEP: Record<Host, { tool: string; step: string }> = {
  claude: { tool: "claude", step: "open chats keep their mode; start a new chat." },
  codex: { tool: "codex", step: "select Custom (config.toml) in Codex once." },
  cursor: { tool: "cursor-cli", step: "set the mode in Cursor itself." },
  antigravity: { tool: "antigravity-cli", step: "set the mode in Antigravity itself." },
};
const clip = (value: string): string => value.length <= APPROVAL_LINE_MAX ? value : value.slice(0, APPROVAL_LINE_MAX - 3).trimEnd() + "...";

/**
 * The rows for the hosts this editor has. A host with no step left for the user has no row, and the line never claims a
 * state the engine did not read back; an unknown manual step reads "Set it in the host."
 */
export function approvalRows(report: ShowReport, features: FeatureStates | undefined, applied: readonly string[] = []): ApprovalRowView[] {
  const states = features?.approvals ?? {};
  const rows: ApprovalRowView[] = [];
  for (const host of Object.keys(states) as Host[]) {
    const known = APPROVAL_STEP[host];
    if (!known || applied.includes(host)) { continue; }
    const label = hostLabel(host);
    const record = report.records.find((row) => row.control === "posture" && row.tool === known.tool && row.surface === "cli");
    const state = states[host]!;
    const mode = report.approvals?.tools?.[report.approvals.value]?.find((choice) => choice.tool === known.tool && choice.surface === "cli");
    let line = `${label}: ${known.step}`;
    if (state.headline === "unavailable") { line = `${label}: ${state.paths[0]?.reason || "Set it in the host."}`; }
    else if (record?.state === "tool-not-installed" || record?.state === "not-settable") { continue; }
    else if (record?.state === "overridden-by") { line = `${label}: overridden by ${record.layer ?? "another setting"}.`; }
    else if (record?.state === "cannot-detect") { line = `${label}: the file could not be read.`; }
    else if (mode && record && record.value != null && record.value !== mode.effective) { line = `${label}: the file holds ${record.value}, not ${mode.label}.`; }
    rows.push({ host, label, line: clip(line), timing: TIMING_WORDS[state.headline], observed: APPROVAL_OBSERVATIONS[host] ?? null });
  }
  return rows;
}

function surfaceLabel(tool: string, surface: string): string {
  if (surface !== "vscode-host") {
    return "";
  }
  return tool === "claude" ? " in VS Code and Cursor" : " in VS Code";
}

/** Tools whose derived posture the engine sets or cannot set, one row per tool and surface (from the show report). */
function postureToolRows(report: ShowReport): PostureToolRow[] {
  const rows = report.records.filter((record) => record.control === "posture" && record.tool !== "internal");
  const groups = [...new Set(rows.map((row) => `${row.tool}|${row.surface}`))];
  return groups.map((group) => {
    const [tool = "", surface = ""] = group.split("|");
    const mine = rows.filter((row) => row.tool === tool && row.surface === surface);
    return { label: `${report.tools[tool]?.label ?? tool}${surfaceLabel(tool, surface)}`, settable: mine.some((row) => row.state !== "not-settable"), detail: mine[0]?.detail || "", tool, surface, installed: !mine.every((row) => row.state === "tool-not-installed") };
  }).filter((row) => row.installed).map(({ installed: _installed, ...row }) => row);
}

/** The engine's choice for one tool surface and mode, when it reported one. */
function choiceFor(report: ShowReport, value: ApprovalValue, row: PostureToolRow): ModeChoice | undefined {
  return report.approvals?.tools?.[value]?.find((choice) => choice.tool === row.tool && choice.surface === row.surface);
}

/** The reason a preferred mode was skipped, cut at its first colon: "Bypass permissions not enabled". */
function fallbackWhy(choice: ModeChoice): string {
  return (choice.reason ?? "").split(":")[0]?.trim() ?? "";
}

/** The tool's own mode label, with the fallback in brackets: "Auto (Bypass permissions not enabled)". */
export function modeText(choice: ModeChoice): string {
  return choice.fallback && choice.reason ? `${choice.label} (${fallbackWhy(choice)})` : choice.label;
}

function bypassNoteApplies(report: ShowReport, value: ApprovalValue, toggle: boolean | null): boolean {
  return value === "full-auto" && toggle !== true && report.records.some((record) => record.control === "posture" && record.tool === "claude" && record.surface === "vscode-host");
}

function toolLine(row: PostureToolRow, choice: ModeChoice | undefined, value: ApprovalValue): string {
  if (!row.settable) {
    return `${row.label}: not set by Nexus Hub`;
  }
  return choice ? `${row.label}: ${modeText(choice)}` : `${row.label}: posture becomes ${POSTURE_FOR[value]}`;
}

function postureToolLines(report: ShowReport, rows: PostureToolRow[], value: ApprovalValue, noteApplies: boolean): string[] {
  const lines = rows.map((row) => toolLine(row, choiceFor(report, value, row), value));
  for (const row of rows) {
    const note = row.settable ? choiceFor(report, value, row)?.note : null;
    if (note) {
      lines.push(`Mode note: ${row.label}: ${note}`);
    }
  }
  if (noteApplies) {
    lines.push(BYPASS_TOGGLE_NOTE);
  }
  return lines;
}

export function approvalsView(report: ShowReport, toggle: boolean | null = null): ApprovalsView | null {
  const found = report.approvals;
  if (!found || !APPROVAL_VALUES.includes(found.value)) {
    return null;
  }
  const toolRows = postureToolRows(report);
  const options = APPROVAL_VALUES.map((value): ApprovalOption => ({
    value,
    label: APPROVAL_LABELS[value],
    outcome: value === "full-auto" ? `${APPROVAL_OUTCOMES[value]} ${GUARD_NOTE}` : APPROVAL_OUTCOMES[value],
    toolLines: postureToolLines(report, toolRows, value, bypassNoteApplies(report, value, toggle)),
    toolChoices: toolRows.map((row) => choiceFor(report, value, row) ?? null),
    choices: (report.approvals?.tools?.[value] ?? []).filter((choice) => !report.records.filter((row) => row.control === "posture" && row.tool === choice.tool && row.surface === choice.surface).every((row) => row.state === "tool-not-installed") || !report.records.some((row) => row.control === "posture" && row.tool === choice.tool && row.surface === choice.surface)),
    toolRows,
    weakens: value !== "manual",
  }));
  return {
    value: found.value,
    requested: found.requested,
    fallback: found.source === "fallback",
    reason: found.reason,
    text: found.text,
    hostToolsMatch: found.host_tools_match,
    derivedPosture: found.derived_posture,
    guardMissing: found.requested === "full-auto" && found.value === "auto" && found.reason === "no-guard",
    mismatches: found.mismatches ?? [],
    rows: [],
    editors: found.editors ?? {},
    applied: null,
    options,
  };
}

/** The confirmation shown before a weaker mode is written: every stop, every tool that cannot be set, the residual risk. */
export function approvalsConfirmText(view: ApprovalsView, value: ApprovalValue): string {
  // A few labeled lines only: the owner found the full list unreadable. The panel card keeps the detail behind "Why".
  const option = view.options.find((item) => item.value === value);
  const manual = (option?.toolRows ?? []).filter((row) => !row.settable).map((row) => row.label);
  const parts = [`${APPROVAL_LABELS[value]}: ${APPROVAL_OUTCOMES[value]}`, ...(value === "manual" ? [] : [cardLine(value, view.editors)]), "", `Still stops: ${STOPS_SHORT}`];
  if (manual.length > 0) { parts.push(`Not set by Nexus Hub: ${manual.join(", ")}.`); }
  if ((option?.toolLines ?? []).includes(BYPASS_TOGGLE_NOTE)) { parts.push(BYPASS_TOGGLE_SHORT); }
  return parts.join("\n");
}
const STOPS_SHORT = "the re-push limit (3), the deletion rule, and any change to the repository, branch, tag or version.";
const BYPASS_TOGGLE_SHORT = 'Claude Code: bypass needs "Allow dangerously skip permissions". Nexus-Hub never sets that toggle.';

/** The one line a confirmation card shows under its title; the longer outcome text stays on the choice itself. */
const CARD_LINES: Record<ApprovalValue, string> = {
  manual: "Strictest mode: asks you most often.",
  auto: "Asks only when risky, in every editor.",
  "full-auto": "Any command runs unasked, in every editor.",
};
/** The one sentence on a card. It names what differs for an installed editor, and nothing more. */
function cardLine(value: ApprovalValue, editors: ApprovalsView["editors"]): string {
  if (value === "auto" && editors?.cursor?.offers.length) { return "Every editor; Cursor has no Auto."; }
  if (value === "full-auto" && editors?.antigravity?.offers.includes("full-auto")) { return "Every editor and Antigravity app; no sandbox."; }
  return CARD_LINES[value];
}
const CARD_RATINGS: Record<ApprovalValue, ConfirmRating[]> = {
  manual: [
    { label: "Speed", level: 2, better: "high", note: "Waits for you." },
    { label: "Automation", level: 1, better: "high", note: "You decide." },
    { label: "Risk", level: 1, better: "low", note: "Asks first." },
  ],
  auto: [
    { label: "Speed", level: 4, better: "high", note: "Few pauses." },
    { label: "Automation", level: 3, better: "high", note: "Routine alone." },
    { label: "Risk", level: 3, better: "low", note: "Tool decides." },
  ],
  "full-auto": [
    { label: "Speed", level: 5, better: "high", note: "No pauses." },
    { label: "Automation", level: 5, better: "high", note: "Unattended." },
    { label: "Risk", level: 5, better: "low", note: "Runs unasked." },
  ],
};
export const FAST_RATINGS: ConfirmRating[] = [
  { label: "Speed", level: 5, better: "high", note: "Replies sooner." },
  { label: "Cost", level: 5, better: "low", note: "Uses credits." },
];

/** The in-panel confirmation: a title, one line and rated rows. Nothing else is drawn. */
export function approvalsConfirmView(value: ApprovalValue, editors?: ApprovalsView["editors"]): Omit<ConfirmView, "id"> {
  return { value, title: `Switch to ${APPROVAL_LABELS[value]}`, summary: cardLine(value, editors), confirmLabel: "Apply", ratings: CARD_RATINGS[value] };
}

export interface PreferencesSummary {
  effort: string;
  effortStatus: string;
  needsAttention: boolean;
  guardsEnabled: number;
  guardsAvailable: number;
}

export const GUARDRAIL_IDS = ["git_safety", "secret_scan", "edit_preservation", "large_file_warning", "git_guardrails"] as const;

const UNVERIFIED: readonly State[] = ["cannot-detect", "unverified-for-version", "not-covered"];

/** Each issue, and whether re-applying the saved effort level is the known repair for it. */
function classifiedIssues(model: ViewModel): { text: string; repairable: boolean }[] {
  if (model.error) { return [{ text: model.error.message || model.error.title, repairable: false }]; }
  const summary = summarizePreferences(model);
  const issues: { text: string; repairable: boolean }[] = [];
  const effort = model.controls.find(control => control.id === "effort");
  const shared = effort?.rows.find(row => row.tool === "internal");
  // The shared row raises attention whenever it cannot be verified, settable or not,
  // so it must also carry a written reason (see summarizePreferences).
  if (shared && UNVERIFIED.includes(shared.state) && (shared.installed === false || !shared.canSet || shared.state === "tool-not-installed")) {
    issues.push({ text: `${shared.toolLabel}: ${shared.detail || "the saved effort could not be verified"}.`, repairable: false });
  }
  for (const row of effort?.rows ?? []) {
    if (row.installed === false || !row.canSet || row.state === "tool-not-installed") { continue; }
    if (UNVERIFIED.includes(row.state)) {
      issues.push({ text: `${row.toolLabel}: ${row.detail || "the effort setting could not be verified"}.`, repairable: false });
    } else if (summary.effort && (row.matchesDefault === false || row.matchesDefault === undefined && (row.state === "overridden-by" ? row.layerValue : row.value) !== summary.effort)) {
      const actual = row.state === "overridden-by" ? row.layerValue : row.value;
      issues.push({ text: `${row.toolLabel}: expected ${row.mappedEffort || summary.effort}, read ${actual || "the tool default"}${row.state === "overridden-by" && row.fix ? ". " + row.fix : "."}`, repairable: true });
    }
  }
  for (const control of model.controls.filter(control => (GUARDRAIL_IDS as readonly string[]).includes(control.id))) {
    if (!control.canApply || control.rows.every(row => ["cannot-detect", "unverified-for-version"].includes(row.state))) { issues.push({ text: `${control.label}: the guardrail setting is unavailable.`, repairable: false }); }
  }
  if (model.liveEffort?.error) { issues.push({ text: model.liveEffort.error, repairable: false }); }
  issues.push(...(model.uiEffort?.errors ?? []).map(text => ({ text, repairable: false })));
  return issues;
}

/** Explain actual readback failures with provider names, rather than a generic failed-default message. */
export function effortApplicationIssues(model: ViewModel): string[] {
  return [...new Set(classifiedIssues(model).map(issue => issue.text))];
}

export interface AttentionReport {
  /** Every issue, in display order; the status bar warns exactly when this is non-empty. */
  issues: string[];
  /** The effort level Resolve re-applies, when re-applying it is the known repair for at least one issue. */
  repair: { effort: string } | null;
  /** Numbered manual steps for the issues Resolve does not repair; empty when Resolve covers them all. */
  steps: string[];
}

export const CONNECTION_CHECK_PREFIX = "Nexus Hub could not check which Claude Code and Codex sessions in this window use its live-effort bridge";

/** The attention text for a connection check that keeps failing; `attentionReport` pairs it with its own steps. */
export function connectionCheckIssue(reason: string): string {
  return `${CONNECTION_CHECK_PREFIX}: ${reason}, three times in a row. Effort changes may not reach sessions that are already open.`;
}

/** Steps for a connection check that kept failing after Nexus Hub retried it and rebuilt a missing launcher. */
export const CONNECTION_CHECK_STEPS = [
  "Reload the window: press Ctrl+Shift+P (Cmd+Shift+P on macOS), type Developer: Reload Window, and press Enter.",
  "If the message comes back, check whether your antivirus blocked launcher.exe in the live-effort folder of your Nexus-Hub install, and allow it.",
  "Press Refresh in the Nexus Hub panel.",
];

/** Numbered steps built from the repair guidance the command-line bridge already gives for a missing or broken install. */
export function manualSteps(platform: string): string[] {
  const windows = platform === "windows" || platform === "win32";
  return [`Install or repair Nexus-Hub. In a ${windows ? "PowerShell " : ""}terminal: ${INSTALL_COMMAND[windows ? "win32" : "posix"]}`,
    "Reload the window.", "Press Refresh in the Nexus Hub panel."];
}

/**
 * The one attention report the status bar, its hover, the panel and the
 * notification all read, so they can never disagree. An unavailable model keeps
 * its own error state and raises no attention report.
 */
export function attentionReport(input: ViewModel): AttentionReport {
  if (input.error) { return { issues: [], repair: null, steps: [] }; }
  const model: ViewModel = { ...input, controls: input.controls ?? [] };
  const classified = classifiedIssues(model);
  const issues = [...new Set(model.applicationIssues ?? classified.map(issue => issue.text))];
  const repairable = new Set(classified.filter(issue => issue.repairable).map(issue => issue.text));
  const effort = summarizePreferences(model).effort;
  const repair = effort && issues.some(issue => repairable.has(issue)) ? { effort } : null;
  const manual = issues.some(issue => !repair || !repairable.has(issue));
  if (!manual) { return { issues, repair, steps: [] }; }
  // A connection check that keeps failing is not an install problem: its own steps replace the reinstall steps.
  const onlyConnection = issues.every(issue => repairable.has(issue) || issue.startsWith(CONNECTION_CHECK_PREFIX));
  return { issues, repair, steps: onlyConnection ? CONNECTION_CHECK_STEPS : manualSteps(model.header?.platform ?? "") };
}

/** A preference is distinct from a platform's effective value. Never hide an override behind a saved choice. */
export function summarizePreferences(model: Pick<ViewModel, "controls">): PreferencesSummary {
  const control = model.controls.find((item) => item.id === "effort");
  const shared = control?.rows.find((row) => row.tool === "internal");
  const native = control?.rows.filter((row) => row.tool !== "internal" && row.installed !== false && row.state !== "tool-not-installed") ?? [];
  const effective = (row: RowView): string | null => row.state === "overridden-by" ? row.layerValue : row.value;
  const values = [...new Set(native.filter((row) => row.canSet).map(effective).filter((value): value is string => !!value))];
  const effort = shared?.value && control?.choices.includes(shared.value) ? shared.value : values.length === 1 && control?.choices.includes(values[0]!) ? values[0]! : "";
  const conflict = !!(shared && ["cannot-detect", "unverified-for-version", "not-covered"].includes(shared.state)) || native.some((row) => row.canSet && (["cannot-detect", "unverified-for-version", "not-covered"].includes(row.state) || (effort !== "" && (row.matchesDefault === false || (row.matchesDefault === undefined && effective(row) !== effort)))));
  const guards = model.controls.filter((item) => (GUARDRAIL_IDS as readonly string[]).includes(item.id));
  const available = guards.filter((item) => item.canApply && item.rows.some((row) => !["cannot-detect", "unverified-for-version"].includes(row.state)));
  const enabled = available.filter((item) => {
    const row = item.rows.find((value) => value.tool === "internal") ?? item.rows[0];
    const value = row ? effective(row) : null;
    return value === "on" || value === "true" || (row?.state === "tool-default" && item.id !== "git_guardrails");
  }).length;
  return {
    effort,
    effortStatus: conflict ? "Some defaults need synchronization. Choose an effort level to apply it again." : effort ? "Mapped to native defaults for new sessions." : "Choose the default for new sessions.",
    needsAttention: conflict || available.length !== guards.length,
    guardsEnabled: enabled,
    guardsAvailable: available.length,
  };
}

export const NEW_SESSIONS_NOTE = "Every default applies to new sessions only. A session that is already running keeps the value it started with.";
const OUTCOME_TITLE = "If you choose High effort and Full auto, a new session starts as:";
const PER_TOOL_OVERRIDE = new Set(["effort"]);
const TOOL_FALLBACK_LABEL: Record<string, string> = { internal: "Nexus-Hub (all tools)" };
const SURFACE_LABEL: Record<Surface, string> = { cli: "command line", "vscode-host": "VS Code", desktop: "desktop app" };
const ECHO_LIMIT = 80;
const POLICY_CAVEAT =
  "An organization policy can lock this VS Code setting and VS Code does not report policies to extensions. If the setting shows a lock icon in the Settings editor, your organization controls it.";

export function emptyModel(profile: string, platform: string): ViewModel {
  const model: ViewModel = {
    status: "ready",
    readOnly: false,
    readOnlyReason: null,
    header: { profile, platform, project: null, note: NEW_SESSIONS_NOTE },
    controls: [],
    outcome: { title: OUTCOME_TITLE, rows: [], notes: [] },
    error: null,
    notice: null,
    busy: false,
  };
  return model;
}

/** The panel's error state: one card, no controls, and no cached or default values shown as current. */
export function errorModel(profile: string, platform: string, error: ErrorCard, notice: Notice | null = null): ViewModel {
  return { ...emptyModel(profile, platform), status: "error", readOnly: true, readOnlyReason: "The Nexus-Hub command line could not be read.", error, notice };
}

export function joinKey(write: ExplainWrite): string {
  return write.key_path.join(".");
}

function echo(value: unknown): string {
  const text = typeof value === "string" ? value : JSON.stringify(value);
  const printable = [...text].map((char) => (char >= " " && char <= "~" ? char : "?")).join("");
  return printable.length <= ECHO_LIMIT ? printable : `${printable.slice(0, ECHO_LIMIT - 3)}...`;
}

function toolLabel(report: ShowReport, tool: string): string {
  return report.tools[tool]?.label ?? TOOL_FALLBACK_LABEL[tool] ?? tool;
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return "unknown host";
  }
}

function sourceText(write: ExplainWrite): string {
  if (write.source.url) {
    return `${hostOf(write.source.url)}${write.source.fetched ? `, fetched ${write.source.fetched}` : ""}`;
  }
  return write.source.decision ?? "no source recorded";
}

/** The catalog's placeholder for a write that has no documented key. It is never shown as if it were a key. */
const NO_KEY = "<none documented>";

function sourcesFor(explain: ExplainData, report: ShowReport): SourceView[] {
  return explain.writes.map((write) => {
    const key = joinKey(write);
    const surface = SURFACE_LABEL[write.surface];
    const hasKey = key !== NO_KEY && key !== "";
    const where = `${toolLabel(report, write.tool)} (${surface})`;
    return {
      write: write.id,
      tool: write.tool,
      surfaceLabel: surface,
      file: write.file,
      key,
      takesEffect: write.takes_effect,
      admitted: write.admission === "admitted",
      reason: write.admission === "admitted" ? null : (write.not_settable_reason ?? null),
      source: sourceText(write),
      canOpen: isAllowedSource(write.source.url),
      weakens: write.weakens_safety,
      notes: write.notes ?? null,
      layers: write.override_layers.map((layer) => ({ kind: layer.kind, locator: layer.locator, fix: layer.fix })),
      owner: where,
      name: hasKey ? key : where,
      keyLine: hasKey ? `${key} in ${write.file} (${write.tool}, ${surface})` : `No documented key for ${where}`,
    };
  });
}

interface RowFields {
  state: State;
  value: string | null;
  layer: string | null;
  layerValue: string | null;
  fix: string | null;
  detail: string | null;
  caveats: string[];
}

/**
 * The engine cannot read VS Code settings, so it reports an installed, admitted
 * VS Code row as `cannot-detect` and leaves the reading to the panel. The panel reads
 * the key's layers and picks exactly one state. A workspace value wins over the user
 * value, so it is `overridden-by`. An organization policy is not exposed to
 * extensions, so it goes in the caveats with the lock-icon instruction.
 */
export function overlayEditorRow(record: ShowRecord, writes: ExplainWrite[], inspect: (key: string) => EditorLayers): RowFields {
  const primary = writes[0];
  const keep = { caveats: [...record.caveats, POLICY_CAVEAT] };
  if (!primary) {
    return { state: record.state, value: record.value, layer: record.layer, layerValue: record.layer_value, fix: record.fix, detail: record.detail, ...keep };
  }
  const key = joinKey(primary);
  const layers = inspect(key);
  if (!layers.registered) {
    return { state: "tool-not-installed", value: null, layer: null, layerValue: null, fix: null, detail: `${key} is not registered in this VS Code: install or enable the extension that provides it.`, caveats: record.caveats };
  }
  const shadow = layers.workspaceFolderValue !== undefined ? layers.workspaceFolderValue : layers.workspaceValue;
  if (shadow !== undefined) {
    return {
      state: "overridden-by",
      value: null,
      layer: `VS Code workspace setting ${key}`,
      layerValue: echo(shadow),
      fix: `Remove ${key} from the workspace settings (.vscode/settings.json or the .code-workspace file).`,
      detail: null,
      ...keep,
    };
  }
  if (layers.globalValue === undefined) {
    return { state: "tool-default", value: null, layer: null, layerValue: null, fix: null, detail: null, ...keep };
  }
  const chosen = Object.entries(primary.value_map)
    .filter(([, native]) => isDeepStrictEqual(native, layers.globalValue))
    .map(([name]) => name);
  const caveats = chosen.length === 0 ? [...keep.caveats, `${key} holds ${echo(layers.globalValue)}, which is not a value Nexus-Hub writes.`] : keep.caveats;
  return { state: "in-effect", value: chosen.length > 0 ? chosen.join("/") : echo(layers.globalValue), layer: null, layerValue: null, fix: null, detail: null, caveats };
}

function rowFor(record: ShowRecord, report: ShowReport, fields: RowFields): RowView {
  const settable = fields.state !== "not-settable" && fields.state !== "tool-not-installed";
  const badge = badgeFor(fields.state, fields.state === "overridden-by" ? null : fields.detail, fields.layer);
  return {
    tool: record.tool,
    installed: report.tools[record.tool]?.installed,
    toolLabel: toolLabel(report, record.tool),
    surface: record.surface,
    surfaceLabel: SURFACE_LABEL[record.surface],
    state: fields.state,
    badge,
    value: fields.value,
    layerValue: fields.layerValue,
    fix: fields.fix,
    detail: fields.detail,
    caveats: fields.caveats,
    canSet: settable,
    removable: record.removable_override
      ? { tool: record.tool, weakens: record.removable_override.weakens_safety, reason: record.removable_override.reason }
      : null,
    matchesDefault: record.matches_default,
    mappedEffort: record.mapped_effort,
  };
}

function valueMapText(write: ExplainWrite, choice: string): string | null {
  return choice in write.value_map ? JSON.stringify(write.value_map[choice]).replace(/^"|"$/g, "") : null;
}

/** A cell says only "Not settable"; the reason is written once under the table (`outcomeNotes`), not in every cell. */
function outcomeCell(writes: ExplainWrite[], choice: string): string {
  const admitted = writes.filter((w) => w.admission === "admitted");
  if (admitted.length === 0) {
    return "Not settable";
  }
  const parts = admitted.flatMap((w) => {
    const mapped = valueMapText(w, choice);
    return mapped === null ? [] : [`${joinKey(w)} = ${mapped}`];
  });
  return parts.length > 0 ? parts.join("; ") : "Not written for this choice";
}

/** The per-tool table of what a new session starts with, built from the catalog (never typed by hand). */
export function outcomeRows(explains: Record<string, ExplainData>, report: ShowReport): OutcomeRow[] {
  const effort = explains.effort?.writes ?? [];
  const posture = explains.posture?.writes ?? [];
  const keys: { tool: string; surface: Surface }[] = [];
  for (const write of [...effort, ...posture]) {
    if (!keys.some((k) => k.tool === write.tool && k.surface === write.surface)) {
      keys.push({ tool: write.tool, surface: write.surface });
    }
  }
  return keys.map(({ tool, surface }) => {
    const mine = (writes: ExplainWrite[]): ExplainWrite[] => writes.filter((w) => w.tool === tool && w.surface === surface);
    const suffix = surface === "cli" ? "" : ` (${SURFACE_LABEL[surface]})`;
    return {
      tool: `${tool}:${surface}`,
      label: `${toolLabel(report, tool)}${suffix}`,
      effort: mine(effort).length > 0 ? outcomeCell(mine(effort), "high") : "Not part of this tool",
      posture: mine(posture).length > 0 ? outcomeCell(mine(posture), "full-auto") : "Not part of this tool",
    };
  });
}

/** Why each tool is not settable, grouped by reason so a reason that applies to several tools is written once. */
export function outcomeNotes(explains: Record<string, ExplainData>, report: ShowReport): string[] {
  const byReason = new Map<string, string[]>();
  for (const write of [...(explains.effort?.writes ?? []), ...(explains.posture?.writes ?? [])]) {
    if (write.admission === "admitted" || !write.not_settable_reason) {
      continue;
    }
    const suffix = write.surface === "cli" ? "" : ` (${SURFACE_LABEL[write.surface]})`;
    const label = `${toolLabel(report, write.tool)}${suffix}`;
    const labels = byReason.get(write.not_settable_reason) ?? [];
    if (!labels.includes(label)) {
      labels.push(label);
    }
    byReason.set(write.not_settable_reason, labels);
  }
  return [...byReason.entries()].map(([reason, labels]) => `Not settable for ${labels.join(", ")}: ${reason}`);
}

function controlView(
  id: string,
  explain: ExplainData,
  report: ShowReport,
  records: ShowRecord[],
  inspect: (key: string) => EditorLayers,
): ControlView {
  const byId = new Map(explain.writes.map((w) => [w.id, w]));
  const rows = records.map((record) => {
    const writes = record.writes.flatMap((wid) => {
      const found = byId.get(wid);
      return found && found.admission === "admitted" ? [found] : [];
    });
    const overlay = record.surface === "vscode-host" && record.state === "cannot-detect" && writes.length > 0;
    const fields: RowFields = overlay
      ? overlayEditorRow(record, writes, inspect)
      : { state: record.state, value: record.value, layer: record.layer, layerValue: record.layer_value, fix: record.fix, detail: record.detail, caveats: record.caveats };
    return rowFor(record, report, fields);
  });
  const values = explain.control.values;
  const choices = Array.isArray(values) ? values : [];
  const weakening = new Set(explain.writes.filter((w) => w.admission === "admitted").flatMap((w) => w.weakening_values));
  return {
    id,
    label: explain.control.label,
    kind: Array.isArray(values) ? "choice" : "text",
    choices,
    weakeningChoices: choices.filter((choice) => weakening.has(choice)),
    suggestions: { claude: explain.claude_model_ids },
    perTool: explain.control.per_tool,
    perToolOverride: PER_TOOL_OVERRIDE.has(id),
    neverWritten: explain.control.never_written,
    canApply: rows.some((row) => row.canSet),
    takesEffect: "New sessions only.",
    rows,
    sources: sourcesFor(explain, report),
  };
}

export interface BuildInput {
  report: ShowReport;
  explains: Record<string, ExplainData>;
  inspect: (key: string) => EditorLayers;
  trusted: boolean;
  profile: string;
  notice?: Notice | null;
}

export function buildModel(input: BuildInput): ViewModel {
  const { report, explains, inspect } = input;
  const order: string[] = [];
  for (const record of report.records) {
    if (!order.includes(record.control)) {
      order.push(record.control);
    }
  }
  const controls = order.flatMap((id) => {
    const explain = explains[id];
    return explain ? [controlView(id, explain, report, report.records.filter((r) => r.control === id), inspect)] : [];
  });
  const model: ViewModel = {
    status: "ready",
    readOnly: !input.trusted,
    readOnlyReason: input.trusted ? null : "This workspace is not trusted, so the panel shows the current state and cannot change anything. Trust the workspace to change a default.",
    header: { profile: input.profile, platform: report.platform, project: report.project, note: NEW_SESSIONS_NOTE },
    controls,
    outcome: { title: OUTCOME_TITLE, rows: outcomeRows(explains, report), notes: outcomeNotes(explains, report) },
    error: null,
    notice: input.notice ?? null,
    busy: false,
  };
  model.preferences = summarizePreferences(model);
  model.approvals = approvalsView(report, bypassToggleState(inspect));
  return model;
}
