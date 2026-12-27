import { readRegularFileSync } from "./safeRead";
import { startNativeStream } from "./nativeStreamProcess";
import { CHAT_ID, GrantReader, MAX_EXCEPT, controlDirectory, type Granted } from "./grants";
import { CODEX_MODE_NAMES, CodexModeLabel, type CodexModeName } from "./codexModeLabel";
import { randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

export const EFFORTS = ["low", "medium", "high", "xhigh", "max", "ultra"] as const;
export type Effort = typeof EFFORTS[number];
type Packet = Record<string, unknown>;
export type Provider = "claude" | "codex";
const object = (value: unknown): value is Packet => !!value && typeof value === "object" && !Array.isArray(value);
export const effort = (value: unknown): value is Effort => typeof value === "string" && (EFFORTS as readonly string[]).includes(value);

/**
 * Strictness order of the values the engine writes, strictest first. `test/approvalRank.test.ts` holds each list to
 * the engine's own catalog (`scripts/lib/settings_control/catalog.json`), so this is not a second table that can
 * drift. `untrusted` and `read-only` are the vendor's stricter values from the app-server schema; the engine never
 * writes them. A value outside a list has no known strictness.
 */
export const CLAUDE_MODE_RANK: readonly string[] = ["default", "acceptEdits", "auto", "bypassPermissions"];
export const CODEX_POLICY_RANK: readonly string[] = ["untrusted", "on-request", "never"];
export const CODEX_SANDBOX_RANK: readonly string[] = ["read-only", "workspace-write", "danger-full-access"];
/** True unless `desired` is provably as strict as `observed`: an unknown current value makes any change looser. */
export function looser(order: readonly string[], observed: string | null | undefined, desired: string): boolean {
  if (observed === desired) { return false; }
  const to = order.indexOf(desired), from = observed ? order.indexOf(observed) : -1;
  return to < 0 || from < 0 || to > from;
}
/** True when a client's value has a known strictness, so it can be compared. */
const stated = (order: readonly string[], value: string | null): value is string => value !== null && order.includes(value);
/** The Codex sandbox name for the policy object the app-server reports. */
export function sandboxName(policy: unknown): string | null {
  const type = object(policy) ? policy.type : undefined;
  return type === "readOnly" ? "read-only" : type === "workspaceWrite" ? "workspace-write" : type === "dangerFullAccess" ? "danger-full-access" : null;
}
/**
 * The built-in permission profiles the Codex client itself sends (observed in the installed client, 26.1215.40051:
 * `:read-only`, `:workspace`, `:danger-full-access`) and the sandbox each one means. Only these ids are ever read or
 * written; any other profile is left alone. A profile and a sandbox policy cannot be combined in one request.
 */
const PROFILE_SANDBOX: Record<string, string> = { ":read-only": "read-only", ":workspace": "workspace-write", ":danger-full-access": "danger-full-access" };
const PROFILE_FOR: Record<string, string> = Object.fromEntries(Object.entries(PROFILE_SANDBOX).map(([profile, sandbox]) => [sandbox, profile]));
/** The approval policy and sandbox a Codex client request names (null when it omits one); a value with no known strictness reads "granular" or "external". */
function clientApproval(method: string, request: Packet): { policy: string | null; sandbox: string | null } {
  const policy = request.approvalPolicy;
  const named = request.permissions !== undefined && request.permissions !== null;
  const turn = method === "turn/start";
  const sandbox = named ? (typeof request.permissions === "string" ? PROFILE_SANDBOX[request.permissions] ?? "external" : "external")
    : turn ? (request.sandboxPolicy === undefined || request.sandboxPolicy === null ? null : sandboxName(request.sandboxPolicy) ?? "external")
      : typeof request.sandbox === "string" ? request.sandbox : request.sandbox === undefined || request.sandbox === null ? null : "external";
  return { policy: typeof policy === "string" ? policy : policy === undefined || policy === null ? null : "granular", sandbox };
}
/**
 * True when what a request states is looser than `target` in some field and stricter in none. A mixed value, or one of
 * no known strictness, is not; an omitted field does not count.
 */
function onlyLooser(value: StatedApproval, target: CodexTarget): boolean {
  let found = false;
  for (const [order, said, wanted] of [[CODEX_POLICY_RANK, value.policy, target.approvalPolicy], [CODEX_SANDBOX_RANK, value.sandbox, target.sandbox]] as const) {
    if (said === null || said === wanted) { continue; }
    if (!order.includes(said) || !looser(order, wanted, said)) { return false; }
    found = true;
  }
  return found;
}
type StatedApproval = { policy: string | null; sandbox: string | null; reviewer?: "user" | "auto_review" | null };
type ApprovalField = keyof StatedApproval;
/** The values a chat chose itself, per field: only ones whose strictness is known. */
type ChosenApproval = Partial<Record<ApprovalField, string>>;
const APPROVAL_RANKS: Record<ApprovalField, readonly string[]> = { policy: CODEX_POLICY_RANK, sandbox: CODEX_SANDBOX_RANK, reviewer: ["user", "auto_review"] };
/** A chat's settings after the server accepted `sent`, for the message the relay writes itself. */
function follow(view: Packet, sent: Packet): Packet {
  const next: Packet = { ...view };
  // A null service tier is a value (standard speed); elsewhere it leaves the setting as it was.
  for (const key of ["model", "effort", "cwd", "serviceTier", "collaborationMode", "approvalPolicy", "approvalsReviewer"]) { if (sent[key] !== undefined && (sent[key] !== null || key === "serviceTier")) { next[key] = sent[key]; } }
  const profile = typeof sent.permissions === "string" ? sent.permissions : undefined, policy = profile ? SANDBOX_POLICY[PROFILE_SANDBOX[profile] ?? ""] : sent.sandboxPolicy;
  // The same sandbox stated again keeps the fuller policy the server reported, unless it lists folders of its own.
  // The webview filters a workspace policy's folder list, so one the relay states has it, also empty.
  if (object(policy) && (sandboxName(policy) !== sandboxName(view.sandboxPolicy) || (Array.isArray(policy.writableRoots) && policy.writableRoots.length > 0))) { next.sandboxPolicy = sandboxName(policy) === "workspace-write" ? { writableRoots: [], ...policy } : policy; }
  if (profile) { next.activePermissionProfile = { id: profile, extends: null }; } else if (object(policy)) { next.activePermissionProfile = null; }
  return next;
}
/** Methods that carry the same request as another one, and are read as it. */
const SAME_REQUEST: Record<string, string> = { "turn/addUserMessage": "turn/start", "thread/startAeon": "thread/start" };
/** What a client request states. */
const statedApproval = (method: string, request: Packet): StatedApproval => ({ ...clientApproval(method, request), reviewer: typeof request.approvalsReviewer === "string" ? reviewerKind(request.approvalsReviewer) : null });
/** True when a request states a value of known strictness that is stricter than `target`, in any field. */
const anyStricter = (said: StatedApproval, target: CodexTarget): boolean => {
  const fields = ([[said.policy, "policy", target.approvalPolicy], [said.sandbox, "sandbox", target.sandbox], [said.reviewer, "reviewer", target.reviewer]] as const)
    .map(([value, key, wanted]) => !value || !wanted || !APPROVAL_RANKS[key].includes(value) ? 0 : looser(APPROVAL_RANKS[key], value, wanted) ? 1 : looser(APPROVAL_RANKS[key], wanted, value) ? -1 : 0);
  // The reviewer counts only beside a policy and sandbox no looser than the panel: Full access states "you review" too.
  return fields[0] === 1 || fields[1] === 1 || (fields[2] === 1 && fields[0] === 0 && fields[1] === 0);
};
/** A chat's chosen values after the server accepted its own update. */
const choose = (chosen: ChosenApproval | undefined, said: StatedApproval): ChosenApproval => {
  const next: ChosenApproval = { ...chosen };
  for (const [key, value] of Object.entries(said) as [ApprovalField, string | null][]) {
    if (value !== null) { next[key] = APPROVAL_RANKS[key].includes(value) ? value : undefined; }
  }
  return next;
};
const SANDBOX_POLICY: Record<string, Packet> = { "read-only": { type: "readOnly" }, "workspace-write": { type: "workspaceWrite" }, "danger-full-access": { type: "dangerFullAccess" } };

/** The values Nexus wants for approvals, from the engine's own mapping (see `liveControl.ts`). */
/** What Nexus wants for Codex: the policy and sandbox, and who reviews a request (`auto_review` is the vendor's "Approve for me"). */
export interface CodexTarget { approvalPolicy: string; sandbox: string; reviewer?: "user" | "auto_review" }
export interface ApprovalDesired { claude?: string; codex?: CodexTarget; revision: string }
/** The one string a Codex grant signs and the relay compares: policy, sandbox and who reviews (the person by default). */
export const codexGrantValue = (target: { approvalPolicy: string; sandbox: string; reviewer?: "user" | "auto_review" }): string => `${target.approvalPolicy}|${target.sandbox}|${target.reviewer ?? "user"}`;
/** True when `granted` covers exactly this target. A grant of the older two-part form names no reviewer: it covers the person only. */
const codexGranted = (granted: string | undefined, target: CodexTarget): boolean => !!granted && (granted.split("|").length === 2 ? `${granted}|user` : granted) === codexGrantValue(target);
/** The vendor's own spelling on the wire (its permission menu sends `guardian_subagent` for "Approve for me"). */
const REVIEWER_WIRE: Record<"user" | "auto_review", string> = { user: "user", auto_review: "guardian_subagent" };
/** Either spelling of the automatic reviewer reads as `auto_review`; anything else, including none, is the person. */
const reviewerKind = (value: unknown): "user" | "auto_review" => value === "guardian_subagent" || value === "auto_review" ? "auto_review" : "user";
/** One live field of one session: what Nexus asked, whether the vendor accepted it, and what a read-back shows. */
export interface FieldEntry { requested: string | null; acknowledged: boolean; effective: string | null; note: string | null }

/** A new value or explicit Apply action is an event; ordinary polling is not. */
export function readEffortPreference(file: string): { value: Effort; revision: string } | null {
  try {
    const data: unknown = JSON.parse(fs.readFileSync(file, "utf8"));
    if (!object(data) || !effort(data.default_effort)) { return null; }
    let token = "";
    try { const event = JSON.parse(fs.readFileSync(path.join(path.dirname(file), "effort-apply.json"), "utf8")); if (event.effort === data.default_effort && typeof event.token === "string") { token = event.token; } } catch { /* No explicit reapply yet. */ }
    return { value: data.default_effort, revision: data.default_effort + ":" + token };
  } catch { return null; }
}
export function requestEffortApply(file: string): void {
  const preference = readEffortPreference(file);
  if (!preference) { throw new Error("Choose a default effort first."); }
  const target = path.join(path.dirname(file), "effort-apply.json"), temporary = target + "." + randomUUID();
  try { fs.writeFileSync(temporary, JSON.stringify({ effort: preference.value, token: randomUUID() }), { flag: "wx" }); fs.renameSync(temporary, target); }
  finally { try { fs.unlinkSync(temporary); } catch { /* The atomic move consumed it. */ } }
}

export function mappedEffort(provider: Provider, wanted: Effort, available: readonly string[] = EFFORTS.slice(0, 4)): string | null {
  if (provider === "claude") { return wanted === "ultra" ? "xhigh" : wanted; }
  return EFFORTS.slice(0, EFFORTS.indexOf(wanted) + 1).filter((level) => available.includes(level)).at(-1) ?? available.find(effort) ?? null;
}

/** Merge configured Nexus speed and effort while preserving every unrelated launch setting. */
export function claudeLaunchArgs(args: string[], saveSettings?: (content: string) => string, fastMode?: boolean, clearEffort = true): string[] {
  const result = [...args];
  let index = -1, inline = false;
  result.forEach((argument, at) => { if (argument === "--settings" || argument.startsWith("--settings=")) { index = at; inline = argument !== "--settings"; } });
  let settings: Packet = {};
  let fileBased = false;
  if (index >= 0) {
    const value = inline ? result[index]!.slice("--settings=".length) : result[index + 1];
    if (!value) { return result; }
    try {
      if (!value.trim().startsWith("{") && fs.statSync(value).size > 16000) { return result; }
      fileBased = !value.trim().startsWith("{");
      if (fileBased && !saveSettings) { return result; }
      const parsed: unknown = JSON.parse(fileBased ? fs.readFileSync(value, "utf8") : value);
      if (!object(parsed) || (parsed.env !== undefined && !object(parsed.env))) { return result; }
      settings = parsed;
    } catch { return result; }
  }
  const merged = JSON.stringify({ ...settings, ...(typeof fastMode === "boolean" ? {fastMode} : {}), ...(clearEffort ? {env: { ...(object(settings.env) ? settings.env : {}), CLAUDE_CODE_EFFORT_LEVEL: "" }} : {}) });
  if (merged.length > 16000) { return result; }
  const replacement = fileBased ? saveSettings!(merged) : merged;
  if (index < 0) { result.push("--settings", replacement); }
  else if (inline) { result[index] = "--settings=" + replacement; }
  else { result[index + 1] = replacement; }
  return result;
}

/**
 * What one session reports. `acknowledged` means the native client accepted the Nexus request; `effective` is the
 * value the session says it uses, which can differ after a pick made inside the session. A status record is a file a
 * process running as the user can write, so everything here is display data and never a security fact.
 */
export interface SessionEntry {
  requested: Effort | null;
  acknowledged: boolean;
  effective: string | null;
  manual: boolean;
  stale: boolean;
  at: number;
  /** Fast and the approval mode, with the same three states as effort. Absent when Nexus holds no value for them. */
  fast?: FieldEntry;
  approval?: FieldEntry;
}
export const MAX_SESSION_ENTRIES = 64;
/** Idle sessions are read at most this often. */
export const IDLE_CHECK_MS = 60_000;
const IDLE_QUIET_MS = 2000;
const entryKey = (id: string): string => id.replace(/[^A-Za-z0-9-]/g, "").slice(0, 40) || "session";
export interface LiveState {
  provider: Provider;
  requested: Effort | null;
  applied: boolean;
  mapped: string | null;
  sessions?: number;
  error?: string;
  /** One entry per session or thread, newest first; the older top-level fields stay for older readers. */
  entries?: Record<string, SessionEntry>;
  /** True when more sessions existed than the entry cap. */
  truncated?: boolean;
}
/** A chat in which a person picked a value themselves; a window leaves it out of its kept confirmation. */
export interface ChatPick { chat: string; kind: "fast" | "approval"; at: number }
/** True when a value is no looser than the approval mode's name. The engine catalog cannot widen what a click means. */
export function withinMode(choice: string, provider: Provider, value: string): boolean {
  if (choice === "full-auto") { return true; }
  if (choice !== "auto") { return false; }
  if (provider === "claude") { return !looser(CLAUDE_MODE_RANK, "auto", value); }
  const [policy, sandbox] = value.split("|");
  return !looser(CODEX_POLICY_RANK, "on-request", policy!) && !looser(CODEX_SANDBOX_RANK, "workspace-write", sandbox!);
}
/** Where relays leave their picks,beside their status records. Unlike those, a pick outlives the relay and the window. */
export const picksDirectory = (statusDirectory: string): string => path.join(path.dirname(statusDirectory), "picks");
export const PICK_FILE = /^(claude|codex)-(fast|approval)-([A-Za-z0-9-]{1,40})\.json$/;
/** Written at once, so a window that reloads right after the pick still finds it. A record can only restrict. */
export function recordPick(statusDirectory: string, provider: Provider, pick: ChatPick): void {
  const file = path.join(picksDirectory(statusDirectory), `${provider}-${pick.kind}-${pick.chat}.json`);
  if (!PICK_FILE.test(path.basename(file))) { return; }
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
    fs.writeFileSync(`${file}.${process.pid}.tmp`, JSON.stringify({ at: pick.at }), { mode: 0o600 });
    fs.renameSync(`${file}.${process.pid}.tmp`, file);
  } catch { /* The relay still leaves the chat out itself; only a later relay would not know. */ }
}
/** The kinds of looser value a chat can be left out of. */
type Reach = "fast" | "claude" | "codex";
/**
 * Everything the wrapper may change. Every other line, in both directions, passes through byte-identical, with its
 * own line ending; `test/wrapperContract.test.ts` holds the wrapper to this list.
 */
export const WRAPPER_CONTRACT = {
  codex: {
    /** Client requests whose one named field is set to the shared effort. */
    rewrittenRequests: { "thread/start": "params.config.model_reasoning_effort", "thread/resume": "params.config.model_reasoning_effort", "thread/fork": "params.config.model_reasoning_effort" },
    /** Server responses whose named fields are set, so new conversations start from the shared effort. */
    rewrittenResponses: { "config/read": ["result.config.model_reasoning_effort", "result.config.profiles.<active>.model_reasoning_effort", "result.config.default_permissions", "result.config.permissions.<name>"], "configRequirements/read": ["result.requirements.models.newThread"], "permissionProfile/list": ["result.data[]"], "thread/start": ["result.activePermissionProfile"], "thread/resume": ["result.activePermissionProfile"], "thread/fork": ["result.activePermissionProfile"] },
    /** The same field of a server notification, set to the mode name; the wrapper also sends this notification itself to take a name back. */
    labelledNotifications: { "thread/settings/updated": ["params.threadSettings.activePermissionProfile"] },
    /**
     * Client requests whose named fields lose a Nexus mode name (`codexModeLabel.ts`). A request that selected one also
     * gets the built-in approval policy and reviewer; a `config/value/write` that only set one goes on as an empty batch.
     */
    labelledRequests: { "thread/start": ["permissions", "config"], "thread/resume": ["permissions", "config"], "thread/fork": ["permissions", "config"], "turn/start": ["permissions"], "thread/settings/update": ["permissions"], "command/exec": ["permissionProfile"], "config/value/write": ["keyPath"], "config/batchWrite": ["edits"] },
    /** Requests the wrapper sends itself; their responses are consumed and never reach the client. */
    injectedRequests: ["thread/settings/update"],
    /** The only fields of `thread/settings/update` the wrapper sends, besides `threadId`. */
    settingsUpdateFields: ["effort", "serviceTier", "approvalPolicy", "sandboxPolicy", "approvalsReviewer"],
    /** Client requests whose named fields are set from Nexus (approvals), under the precedence rule in `overlayApproval`. */
    overlaidRequests: { "thread/start": ["approvalPolicy", "approvalsReviewer", "sandbox", "serviceTier"], "thread/resume": ["approvalPolicy", "approvalsReviewer", "sandbox", "serviceTier"], "turn/start": ["approvalPolicy", "approvalsReviewer", "sandboxPolicy", "serviceTier", "effort", "collaborationMode.settings.reasoning_effort"] },
    /** `permissions` (a built-in profile id the client itself sent) is replaced, in the same field, by the profile for the Nexus sandbox. */
    overlaidProfiles: [":read-only", ":workspace", ":danger-full-access"],
  },
  claude: {
    /** Changed once, at launch, through the documented `--settings` flag. */
    launchSettings: ["env.CLAUDE_CODE_EFFORT_LEVEL", "fastMode"],
    /** `get_settings` is also sent as a read-only check after a turn result and at most once a minute while idle. */
    injectedRequests: ["apply_flag_settings", "get_settings", "set_permission_mode"],
    /** Lines written to the process (as a user message, the way the vendor's own "Toggle fast mode" does): the slash command `/fast on` and `/fast off`. */
    injectedSlashCommands: ["/fast on", "/fast off"],
    /** The only keys of `apply_flag_settings.settings` the wrapper sends. `set_permission_mode` carries one `mode`. */
    flagSettings: ["effortLevel", "ultracode", "fastMode"],
    /**
     * Lines written to the client (never to the process): `system/session_metadata` after an effort change was read back, so
     * the chat's own label redraws. Nothing else: the Fast mark is drawn from the process's own answer to `/fast`.
     */
    injectedClientLines: ["system/session_metadata"],
    /** The first `initialize` response is delayed, never altered, until the effort is read back or the cap passes. */
    heldResponses: ["initialize"],
  },
} as const;
/**
 * The relay generation this build writes into every status record (generation 4: Claude Code Fast through the vendor's own `/fast` command and the effort label redraw in a chat with no message yet; generation 3: Codex approvals reviewer and Claude Code Fast mark; generation 2: Codex Fast tier overlay, first-turn effort, Claude Code label redraw and pinned-effort report). A relay process keeps the code it started
 * with: a Codex app-server lives as long as its window, and a Claude Code chat as long as the chat. After an upgrade a
 * window can therefore still hold relays of the previous release until it reloads, and those never apply a newer
 * feature (observed 2026-12-19: every Codex app-server of the owner's windows ran the v4.16.7 relay, which has no Fast
 * or approval handling). A status record without this number, or with a lower one, comes from such a process. Raise it
 * whenever a release changes what a running relay can do.
 */
export const RELAY_GENERATION = 6;
/** The longest the first Claude `initialize` response is held, in total, before it is released untouched. */
export const INITIALIZE_HOLD_CAP_MS = 6000;
/**
 * Null when the `initialize` response is the protocol the wrapper knows; otherwise why not. Codex's documented
 * response carries a `userAgent`; Claude Code answers with a `control_response`. No version number is compared:
 * later messages are checked one by one, and a field of an unknown shape is left as the client sent it.
 */
export function unknownProtocol(provider: Provider, packet: Packet): string | null {
  if (provider === "claude") {
    const response = object(packet.response) ? packet.response : undefined;
    return packet.type === "control_response" && response && (response.subtype === "success" || response.subtype === "error") ? null : "its initialize response is not a control_response";
  }
  if (packet.error !== undefined) { return null; }
  const agent = object(packet.result) ? packet.result.userAgent : undefined;
  return typeof agent === "string" ? null : "its initialize response has no userAgent";
}
/**
 * The approval fields the relay knows, and the one other current field whose name sounds like them (checked against the
 * app-server schema and captured requests of client 26.1218). Nested `config` keys are not looked at: today's client
 * sends `features.request_permissions_tool` there.
 */
const KNOWN_MODE_KEYS = new Set(["approvalPolicy", "approvalsReviewer", "sandbox", "sandboxPolicy", "permissions", "cyberAccessProgram"]);
/** True when a request states something about approval, sandbox, permission or access in a field of its own that the relay cannot read. */
function statesUnknownMode(request: Packet): boolean {
  const settings = object(request.collaborationMode) && object(request.collaborationMode.settings) ? Object.keys(request.collaborationMode.settings) : [];
  return [...Object.keys(request), ...settings].some((key) => !KNOWN_MODE_KEYS.has(key) && /approv|sandbox|permission|access/i.test(key));
}
const fieldViews = (fast: FieldState | undefined, approval: FieldState | undefined): { fast?: FieldEntry; approval?: FieldEntry } => ({ ...fieldViews1("fast", fast), ...fieldViews1("approval", approval) });
function fieldViews1<K extends "fast" | "approval">(key: K, state: FieldState | undefined): Partial<Record<K, FieldEntry>> { const view = fieldView(state); return view ? { [key]: view } as Record<K, FieldEntry> : {}; }
const ending = (line: string): string => /\r?\n$/.exec(line)?.[0] ?? "";

/** One live field (Fast or approval) of one session, as the relay tracks it. `attempted` stops a refused request from repeating. */
interface FieldState { requested: string | null; acked: boolean; effective: string | null; note: string | null; manual: boolean; attempted: string; retried?: string }
const newField = (): FieldState => ({ requested: null, acked: false, effective: null, note: null, manual: false, attempted: "" });
const fieldView = (state: FieldState | undefined): FieldEntry | undefined => state && state.requested !== null ? { requested: state.requested, acknowledged: state.acked, effective: state.effective, note: state.note } : undefined;
const fastWord = (on: boolean): string => on ? "on" : "off";
const reasonText = (response: Packet): string => {
  const error = object(response.error) ? response.error : undefined;
  const text = typeof error?.message === "string" ? error.message : typeof response.error === "string" ? response.error : typeof response.message === "string" ? response.message : "the vendor refused it";
  return text.slice(0, 120);
};
/** `readback` is true only while `policy` and `sandbox` come from the vendor's own report, not from a request the relay or the client sent. */
interface ThreadState { lastClient?: { policy: string | null; sandbox: string | null } | null; view?: Packet; shown?: CodexModeName; opened?: readonly StatedApproval[]; turned?: boolean; blank?: boolean; chosen?: ChosenApproval; clientEffort?: string; model?: string; asked?: string; modelFast?: boolean; applied?: string; effective?: string; acked?: string; stale?: boolean; at?: number; fast?: FieldState; approval?: FieldState; policy?: string; sandbox?: string; reviewer?: "user" | "auto_review"; readback?: boolean; foreign?: boolean }
interface Pending {
  revision?: string;
  type: "claude-apply" | "claude-read" | "claude-check" | "codex-apply" | "claude-field" | "claude-field-read" | "codex-field";
  wanted: Effort | null; mapped: string | null; thread?: string;
  /** For the field requests: which live fields the request carries, and the values sent. */
  fields?: ("fast" | "approval")[]; fast?: boolean; claudeMode?: string; codex?: CodexTarget;
  /** What the vendor said in answer to `/fast`, kept for the note when the read-back disagrees. */
  said?: string;
  /** The `fast_mode_state` of the result that ended `/fast`, and whether `/fast` was already repeated once because it disagreed with the read-back. */
  state?: string; repeated?: boolean;
}
/**
 * `tightened`: the relay applies a stricter panel value to everything it serves, so a held looser grant stops applying.
 * `picked`: a person picked a value inside one chat.
 */
export interface ProtocolHooks { tightened?: (field: "fast" | "claude") => void; picked?: (pick: ChatPick) => void }

/** Owns only effort fields and its own request IDs. Vendor requests and permissions remain intact. */
export class EffortProtocol {
  private wanted: Effort | null = null;
  private ready = false;
  private revision = "";
  private readonly manual = new Set<string>();
  private serial = 0;
  private readonly prefix = `nexus-effort-${randomUUID()}-`;
  private readonly pending = new Map<string, Pending>();
  private readonly timers = new Map<string, ReturnType<typeof setTimeout>>();
  private readonly requests = new Map<string | number, { method: string; speedPick?: boolean; effortPick?: boolean; blank?: boolean; model?: string; ephemeral?: boolean; source?: string; foreign?: boolean; mode?: string; thread?: string; again?: boolean; menuPick?: boolean; run?: CodexModeName; earlier?: string[]; policy?: string; sandbox?: string; reviewer?: "user" | "auto_review"; sent?: Packet; chosen?: StatedApproval }>();
  private readonly threads = new Map<string, ThreadState>();
  /** Fast and approvals (v4.16.8). A looser value is held only while `granted` says a person confirmed it. */
  private fastDesired: boolean | null = null;
  private fastGranted = false;
  private fastRevision = "";
  /** Whether Codex's settings file says Fast, as last read by its client; undefined until seen. */
  private savedFast: boolean | undefined;
  /** The speed (true is Fast) a person picked in Codex's own menu since the panel's last choice: Codex saves it at once. */
  private menuFast: boolean | undefined;
  /** The speeds (true is Fast) this relay stated as the default of a new chat. An open view can hold the last one for minutes. */
  private readonly toldFast = new Set<boolean>();
  /** The efforts saved from Codex's own menu since the panel's last choice. The save names no chat; the chat itself states its effort. */
  private readonly menuEfforts = new Set<string>();
  private approvalDesired: ApprovalDesired | null = null;
  private approvalGranted: { claude?: string; codex?: string } = {};
  /** Chats the signed grants leave out, and when each held choice was made. */
  private except = { fast: new Set<string>(), claude: new Set<string>(), codex: new Set<string>() };
  private since: { fast?: number; claude?: number; codex?: number } = {};
  /** `kind|chat` to the time of the pick this process saw; "" is a Claude Code chat that has no id yet. */
  private readonly picks = new Map<string, number>();
  /** The chat a Claude Code process was started to resume; its id is known before the first message. */
  private resumed: string | null = null;
  /** True when the Codex client enabled the experimental API at `initialize`; without it `thread/settings/update` is refused. */
  private experimental = false;
  private readonly label = new CodexModeLabel({ approvalPolicy: APPROVAL_RANKS.policy, sandbox: APPROVAL_RANKS.sandbox, reviewer: APPROVAL_RANKS.reviewer });
  private claudeFast = newField();
  private claudeApproval = newField();
  /** The permission mode the stream last reported for the one Claude Code session; null until one was seen. */
  private claudeMode: string | null = null;
  /** True while `claudeMode` came from the stream or the initialize answer; false after the relay's own acknowledged request or a client request. */
  private claudeModeRead = false;
  /** The effort value a chat-level pin forces (an environment variable or a settings `env`), or null when nothing pins it. The relay sets it only when it could not blank the pin at launch. */
  private claudePin: string | null = null;
  private claudeSessionId: string | null = null;
  /** True from a user message until the result that answers it: no line is injected to the client while a turn runs. */
  private claudeTurnOpen = false;
  /** True when the person wrote while `/fast` ran: their turn is still open after the result that ends `/fast`. */
  private turnBehindFast = false;
  /**
   * True in a new chat until `/fast` or the person's first message is sent. The vendor's view draws a new chat's Fast sign
   * from settings it read once per window (seen on 2.1.358), so a chat that starts with Fast shows none until a result says so.
   */
  private signDue = false;
  /** The one Claude Code session behind this process. */
  private claude = { key: "session", effective: null as string | null, acked: false, manual: false, stale: false, at: 0, applied: false };
  /** An apply that arrived while a read-only check held the busy flag; it runs when the check ends. */
  private applyDeferred = false;
  private lastCheck = 0;
  private lastTraffic = 0;
  private readonly excludedThreads = new Set<string>();
  private readonly models = new Map<string, string[]>();
  private claudeBusy = false;
  /** The id of the pending `/fast` request, and what the process said in answer to it. */
  private slashFast: string | null = null;
  private slashSaid = "";
  private fallbackModel: string | undefined;
  private heldInitialize: string | undefined;
  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  /** Set when the vendor speaks a protocol the wrapper does not know: from then on nothing is read, changed or sent. */
  private unknown: string | undefined;

  constructor(private readonly provider: Provider, private readonly native: (line: string) => void, private readonly client: (line: string) => void, private readonly emitState: (state: LiveState) => void, private readonly now: () => number = Date.now, private readonly hooks: ProtocolHooks = {}) {}

  /** Adds the per-session entries to every state the relay publishes. */
  private report(state: LiveState): void { this.emitState({ ...state, ...this.snapshot() }); }
  setResumed(chat: string | null): void { this.resumed = chat && CHAT_ID.test(chat) ? chat : null; }
  /** Whether this Claude Code process is a new chat the person opened (see `startsNewChat`); only such a chat is asked to show its Fast sign. */
  setNewChat(isNew: boolean): void { this.signDue = isNew; }
  private claudeChats(): string[] { return [this.resumed, this.claudeSessionId].filter((id): id is string => !!id); }
  /**
   * True when the held looser value must not reach this chat: the signed grant names it, or a person picked something
   * in it after making that choice. Only the chat itself is affected; a later choice in the panel takes it over.
   */
  private leftOut(kind: Reach, chats: readonly (string | undefined)[]): boolean {
    const pickKind = kind === "fast" ? "fast" : "approval", since = this.since[kind] ?? 0;
    // A Claude Code process is one chat, so a pick made before it had an id is this chat's too.
    const all = this.provider === "claude" ? [...chats, ""] : chats;
    return all.some((id) => id !== undefined && (this.except[kind].has(id) || (this.picks.get(`${pickKind}|${id}`) ?? -1) >= since));
  }
  private picked(kind: ChatPick["kind"], chats: readonly string[]): void {
    for (const chat of chats.length ? chats : [""]) { this.keepPick(kind, chat, this.now()); }
  }
  private keepPick(kind: ChatPick["kind"], chat: string, at: number): void {
    this.picks.set(`${kind}|${chat}`, at);
    if (CHAT_ID.test(chat)) { this.hooks.picked?.({ chat, kind, at }); }
  }
  /** Keep `chat` out of whatever any of `sources` is out of, by a pick or by the signed grant. */
  private inherit(sources: readonly (string | null | undefined)[], chat: string): void {
    for (const [kind, reach] of [["approval", this.provider], ["fast", "fast"]] as const) {
      let at = -1;
      for (const source of sources) {
        if (source === undefined || source === null || source === chat) { continue; }
        at = Math.max(at, this.picks.get(`${kind}|${source}`) ?? -1, this.except[reach].has(source) ? this.since[reach] ?? this.now() : -1);
      }
      if (at >= 0 && at > (this.picks.get(`${kind}|${chat}`) ?? -1)) { this.keepPick(kind, chat, at); }
    }
  }
  private snapshot(): { entries?: Record<string, SessionEntry>; truncated?: boolean } {
    const all: [string, SessionEntry][] = [];
    if (this.provider === "claude") {
      if (this.ready) { all.push([this.claude.key, { requested: this.wanted, acknowledged: this.claude.acked, effective: this.claude.effective, manual: this.claude.manual, stale: this.claude.stale, at: this.claude.at, ...fieldViews(this.claudeFast, this.claudeApproval) }]); }
    } else {
      for (const [id, thread] of this.threads) {
        const mapped = this.wanted ? this.mapped(this.wanted, thread.model) : null;
        all.push([entryKey(id), { requested: this.wanted, acknowledged: mapped !== null && thread.acked === mapped, effective: thread.effective ?? thread.applied ?? null, manual: this.manual.has(id), stale: !!thread.stale, at: thread.at ?? 0, ...fieldViews(thread.fast, thread.approval) }]);
      }
    }
    if (!all.length) { return {}; }
    all.sort((a, b) => b[1].at - a[1].at);
    const kept = all.slice(0, MAX_SESSION_ENTRIES);
    return { entries: Object.fromEntries(kept), ...(all.length > kept.length ? { truncated: true } : {}) };
  }
  /** What failed when a pinned effort differs from the shared one; empty when nothing pins it or the pin equals the shared value. */
  private pinFailure(): { error?: string } {
    const mapped = this.wanted ? this.mapped(this.wanted) : null;
    if (this.claudePin === null || mapped === null || mapped === this.claudePin) { return {}; }
    return { error: `Claude Code keeps ${this.claudePin} in this chat: an effort level is set in its environment or settings. New chats follow the panel.` };
  }
  private publishClaude(): void { this.report({ provider: "claude", requested: this.wanted, applied: this.claude.applied, mapped: this.wanted ? this.mapped(this.wanted) : null, sessions: Number(this.ready), ...this.pinFailure() }); }

  /** Set once at launch: the effort a pin forces in this chat, when the relay could not blank it (see `claudeEffortPin`). */
  setClaudePin(pin: string | null): void { this.claudePin = pin; }
  setModels(model: string | undefined, models: Map<string, string[]>): void { this.fallbackModel = model; for (const [name, levels] of models) { this.models.set(name, levels); } }
  private mapped(wanted: Effort, model?: string): string | null { return mappedEffort(this.provider, wanted, this.models.get(model ?? this.fallbackModel ?? "")); }
  private codexState(): void {
    const states = [...this.threads.entries()].filter(([id]) => !this.manual.has(id)).map(([, state]) => state).filter((state) => !this.wanted || this.mapped(this.wanted, state.model) !== null);
    const applied = !!this.wanted && states.length > 0 && states.every((state) => state.applied === this.mapped(this.wanted!, state.model));
    const mappings = new Set(states.map((state) => this.wanted ? this.mapped(this.wanted, state.model) : null));
    this.report({ provider: this.provider, requested: this.wanted, mapped: mappings.size === 1 ? [...mappings][0]! : this.wanted ? this.mapped(this.wanted) : null, sessions: states.length, applied, ...!applied && states.length && !this.pending.size ? { error: "A native session has not acknowledged the selected effort." } : {} });
  }
  private releaseInitialize(): void {
    clearTimeout(this.holdTimer); this.holdTimer = undefined;
    if (this.heldInitialize) { this.client(this.heldInitialize); this.heldInitialize = undefined; }
  }
  private passThrough(reason: string): void {
    this.unknown = reason;
    for (const timer of this.timers.values()) { clearTimeout(timer); }
    this.timers.clear(); this.pending.clear(); this.claudeBusy = false;
    this.releaseInitialize();
    this.report({ provider: this.provider, requested: this.wanted, applied: false, mapped: null, error: `Live switching is unavailable: ${this.provider === "claude" ? "Claude Code" : "Codex"} uses a protocol Nexus-Hub does not know (${reason}). All traffic passes through unchanged.` });
  }
  private superseded(request: Pending): boolean { return request.type !== "claude-check" && request.revision !== this.revision || request.wanted !== this.wanted || (this.provider === "codex" && !!this.wanted && request.mapped !== this.mapped(this.wanted, request.thread ? this.threads.get(request.thread)?.model : undefined)); }
  setEffort(value: Effort | null, revision = value ?? ""): void {
    if (this.unknown) { return; }
    if (this.wanted === value && this.revision === revision) { return; }
    const reapply = this.wanted === value;
    this.revision = revision;
    for (const [id, state] of this.threads) { if (reapply || this.manual.has(id)) { state.applied = undefined; state.acked = undefined; } }
    this.manual.clear(); this.menuEfforts.clear();
    for (const waiting of this.requests.values()) { delete waiting.effortPick; }
    // A new Nexus choice or an explicit apply-to-all ends the user's own pick in a Claude Code session.
    this.claude.manual = false; this.claude.acked = false; this.claude.applied = false;
    this.wanted = value;
    if (!value) { this.releaseInitialize(); }
    this.report({ provider: this.provider, requested: value, applied: false, mapped: value ? this.mapped(value) : null, sessions: this.provider === "claude" ? Number(this.ready) : this.threads.size });
    this.apply();
    if (this.provider === "codex") { this.codexState(); }
  }
  private send(request: Pending): void {
    const id = this.prefix + ++this.serial;
    request = { ...request, revision: request.revision ?? this.revision };
    this.pending.set(id, request);
    // Fast is asked the way the vendor's own toggle asks: the `/fast on` slash command, a local command that costs no model call.
    const slash = this.provider === "claude" && request.type === "claude-field" && request.fields![0] === "fast";
    const timer = setTimeout(() => {
      if (!this.pending.delete(id)) { return; }
      if (this.slashFast === id) { this.slashFast = null; }
      this.timers.delete(id); this.claudeBusy = false; this.releaseInitialize();
      if (request.type === "claude-check") { this.claude.stale = true; this.publishClaude(); this.resumeApply(); return; }
      if (request.fields || request.type === "claude-field" || request.type === "claude-field-read") { this.fieldFailed(request, "the vendor did not answer"); return; }
      const thread = request.thread ? this.threads.get(request.thread) : undefined;
      if (thread) { thread.stale = true; }
      this.report({ provider: this.provider, requested: this.wanted, applied: false, mapped: request.mapped, sessions: this.provider === "claude" ? 1 : this.threads.size, error: "The native client did not acknowledge the live effort update." });
      if (this.superseded(request)) { this.apply(); } else if (request.thread) { this.applyFields(); }
    }, slash ? 9000 : 5000);
    timer.unref?.(); this.timers.set(id, timer);
    if (slash) { this.slashFast = id; this.slashSaid = ""; this.turnBehindFast = false; }
    const packet = slash ? { type: "user", message: { role: "user", content: request.fast ? "/fast on" : "/fast off" } }
      : this.provider === "claude"
      ? { type: "control_request", request_id: id, request: this.claudeRequest(request) }
      : { jsonrpc: "2.0", id, method: "thread/settings/update", params: this.codexParams(request) };
    this.native(JSON.stringify(packet) + "\n");
  }
  private claudeRequest(request: Pending): Packet {
    if (request.type === "claude-read" || request.type === "claude-check" || request.type === "claude-field-read") { return { subtype: "get_settings" }; }
    if (request.type === "claude-field") { return request.fields![0] === "fast" ? { subtype: "apply_flag_settings", settings: { fastMode: request.fast } } : { subtype: "set_permission_mode", mode: request.claudeMode }; }
    return { subtype: "apply_flag_settings", settings: { effortLevel: request.mapped, ultracode: request.wanted === "ultra" } };
  }
  private codexParams(request: Pending): Packet {
    if (request.type !== "codex-field") { return { threadId: request.thread, effort: request.mapped }; }
    return {
      threadId: request.thread,
      ...(request.fields!.includes("fast") ? { serviceTier: request.fast ? this.fastTier : null } : {}),
      ...(request.fields!.includes("approval") && request.codex ? { approvalPolicy: request.codex.approvalPolicy, sandboxPolicy: SANDBOX_POLICY[request.codex.sandbox], ...(request.codex.reviewer ? { approvalsReviewer: REVIEWER_WIRE[request.codex.reviewer] } : {}) } : {}),
    };
  }
  /** The service tier id that means Fast: the model catalog's own id when it offers one, else the value verified on 2026-12-18. */
  private fastTier = "priority";
  /** One test for "this service tier means Fast", used by the read-back and by a pick made in the chat. */
  private isFastTier(tier: unknown): boolean { return tier === this.fastTier || tier === "fast"; }

  /** What Nexus wants for Fast. A looser value (on) is sent only while `granted`; a stricter one (off) never needs a grant. */
  setFast(desired: boolean | null, granted: boolean, revision = "", except: readonly string[] = [], since?: number): void {
    if (this.unknown) { return; }
    const same = since === this.since.fast && except.length === this.except.fast.size && except.every((id) => this.except.fast.has(id));
    if (same && this.fastDesired === desired && this.fastGranted === granted && this.fastRevision === revision) { return; }
    this.except.fast = new Set(except); this.since.fast = since;
    if (this.fastRevision !== revision) { this.menuFast = undefined; for (const waiting of this.requests.values()) { delete waiting.speedPick; } this.claudeFast.manual = false; for (const thread of this.threads.values()) { if (thread.fast) { thread.fast.manual = false; } } }
    this.fastDesired = desired; this.fastGranted = granted; this.fastRevision = revision;
    if (desired === false) { this.hooks.tightened?.("fast"); }
    this.apply();
    this.publishFields();
  }
  /** What Nexus wants for the approval mode, and the exact looser values a person confirmed. */
  setApproval(desired: ApprovalDesired | null, granted: { claude?: string; codex?: string }, except: { claude?: readonly string[]; codex?: readonly string[] } = {}, since: { claude?: number; codex?: number } = {}): void {
    if (this.unknown) { return; }
    const unchanged = (["claude", "codex"] as const).every((key) => since[key] === this.since[key] && (except[key] ?? []).length === this.except[key].size && (except[key] ?? []).every((id) => this.except[key].has(id)));
    this.except.claude = new Set(except.claude ?? []); this.except.codex = new Set(except.codex ?? []);
    this.since.claude = since.claude; this.since.codex = since.codex;
    const same = unchanged && this.approvalDesired?.revision === desired?.revision && JSON.stringify(this.approvalDesired) === JSON.stringify(desired) && JSON.stringify(this.approvalGranted) === JSON.stringify(granted);
    if (same) { return; }
    if (this.approvalDesired?.revision !== desired?.revision) { this.claudeApproval.manual = false; for (const thread of this.threads.values()) { thread.chosen = undefined; thread.lastClient = null; thread.opened = undefined; if (thread.approval) { thread.approval.manual = false; } } for (const waiting of this.requests.values()) { delete waiting.chosen; delete waiting.menuPick; } }
    this.approvalDesired = desired; this.approvalGranted = { ...granted };
    this.apply();
    this.publishFields();
  }
  private publishFields(): void { if (this.provider === "claude") { this.publishClaude(); } else { this.codexState(); } }

  /** The next Fast request for the Claude Code session, or null (with the reason kept in the field's note). */
  private claudeFastNext(): Pending | null {
    const field = this.claudeFast;
    if (this.fastDesired === null) { field.requested = null; return null; }
    field.requested = fastWord(this.fastDesired);
    if (field.manual) { field.note = "set in the chat"; return null; }
    const key = `${this.fastDesired}|${this.fastRevision}`;
    // Fast is already on according to the vendor (the `initialize` answer or a read-back): no confirmation is needed.
    const granted = this.fastGranted && !this.leftOut("fast", this.claudeChats());
    if (this.fastDesired && !granted && field.effective === "on") { field.acked = true; field.note = null; field.attempted = key; return null; }
    // Already what the panel wants, by the vendor's own read-back: nothing to send, except once in a new chat with Fast on,
    // where `/fast on` changes no speed and ends with the result that makes the chat show its Fast sign (the owner's choice).
    if (field.effective === fastWord(this.fastDesired) && field.attempted !== key && !(this.fastDesired && this.signDue)) { field.acked = true; field.note = null; field.attempted = key; return null; }
    if (this.fastDesired && !granted) { field.note = this.fastGranted ? "set in the chat" : "waiting for confirmation"; field.acked = false; return null; }
    if (field.attempted === key) { return null; }
    // `/fast` is a user message: it waits while a turn runs, and runs when that turn's result arrives.
    if (this.claudeTurnOpen) { return null; }
    this.signDue = false;
    field.attempted = key; field.note = null; field.acked = false; field.effective = null;
    return { type: "claude-field", fields: ["fast"], fast: this.fastDesired, wanted: this.wanted, mapped: null };
  }
  private claudeApprovalNext(): Pending | null {
    const field = this.claudeApproval, target = this.approvalDesired?.claude;
    if (!target) { field.requested = null; return null; }
    field.requested = target;
    if (field.manual) { field.note = "set in the chat"; return null; }
    if (this.claudeMode === target) { field.acked = true; if (this.claudeModeRead) { field.effective = target; } field.note = null; field.attempted = `${target}|${this.approvalDesired!.revision}`; return null; }
    const loosening = looser(CLAUDE_MODE_RANK, this.claudeMode, target);
    if (loosening && this.approvalGranted.claude === target && this.leftOut("claude", this.claudeChats())) { field.note = "set in the chat"; field.acked = false; return null; }
    if (loosening && this.approvalGranted.claude !== target) { field.note = "waiting for confirmation"; field.acked = false; return null; }
    const key = `${target}|${this.approvalDesired!.revision}|${loosening ? "granted" : "stricter"}`;
    if (field.attempted === key) { return null; }
    field.attempted = key; field.note = null; field.acked = false; field.effective = null;
    if (!loosening) { this.hooks.tightened?.("claude"); }
    return { type: "claude-field", fields: ["approval"], claudeMode: target, wanted: this.wanted, mapped: null };
  }
  /** The next live-field request for one Codex thread, or null. Notes explain every skipped field. */
  private codexFieldsNext(thread: string, state: ThreadState): Pending | null {
    const fields: ("fast" | "approval")[] = [];
    let fast: boolean | undefined, codex: CodexTarget | undefined;
    const blocked = (field: FieldState, note: string): void => { field.note = note; field.acked = false; };
    if (this.fastDesired !== null) {
      const field = state.fast ??= newField();
      field.requested = fastWord(this.fastDesired);
      const key = `${this.fastDesired}|${this.fastRevision}`;
      const granted = this.fastGranted && !this.leftOut("fast", [thread]);
      if (field.manual) { field.note = "set in the chat"; }
      else if (this.fastDesired && !granted && field.effective === "on") { field.acked = true; field.note = null; field.attempted = key; }
      else if (this.fastDesired && !granted) { blocked(field, this.fastGranted ? "set in the chat" : "waiting for confirmation"); }
      else if (!this.experimental) { blocked(field, "the Codex client did not enable the experimental API"); }
      else if (field.attempted !== key) { field.attempted = key; field.note = null; field.acked = false; field.effective = null; fields.push("fast"); fast = this.fastDesired; }
    } else if (state.fast) { state.fast.requested = null; }
    const target = this.approvalDesired?.codex;
    if (target) {
      const field = state.approval ??= newField();
      field.requested = `${target.approvalPolicy}|${target.sandbox}`;
      // The reviewer is part of the target only when the targets file names one; "Approve for me" is looser than the person reviewing.
      const reviewer = state.reviewer ?? "user", reviewerSame = !target.reviewer || reviewer === target.reviewer;
      const loosening = looser(CODEX_POLICY_RANK, state.policy, target.approvalPolicy) || looser(CODEX_SANDBOX_RANK, state.sandbox, target.sandbox) || (target.reviewer === "auto_review" && reviewer !== "auto_review");
      const key = `${field.requested}|${this.approvalDesired!.revision}|${loosening ? "granted" : "stricter"}`;
      // A custom setting the vendor reports has no known strictness: nothing can be shown to be no looser than it.
      const custom = (state.policy !== undefined && !CODEX_POLICY_RANK.includes(state.policy)) || (state.sandbox !== undefined && !CODEX_SANDBOX_RANK.includes(state.sandbox));
      if (field.manual) { field.note = "set in the chat"; }
      else if (custom) { blocked(field, "a custom setting in this chat is left as it is"); }
      else if (loosening && (state.foreign || state.policy === undefined || state.sandbox === undefined)) { blocked(field, "what this chat is set to is not known"); }
      else if (loosening && codexGranted(this.approvalGranted.codex, target) && this.leftOut("codex", [thread])) { blocked(field, "set in the chat"); }
      else if (state.policy === target.approvalPolicy && state.sandbox === target.sandbox && reviewerSame) { field.acked = true; if (state.readback) { field.effective = field.requested; } field.note = null; field.attempted = field.attempted.replace(key, "") + key; }
      else if (loosening && !codexGranted(this.approvalGranted.codex, target)) {
        // Manual is never confirmed by a person, so under it nothing here waits for one.
        const above = looser(CODEX_POLICY_RANK, target.approvalPolicy, state.policy!) || looser(CODEX_SANDBOX_RANK, target.sandbox, state.sandbox!) || reviewer === "auto_review";
        blocked(field, codexGrantValue(target) !== codexGrantValue(CODEX_MODE_NAMES["Nexus Manual"]) ? "waiting for confirmation" : above ? "this chat runs a different setting" : "stricter than the panel");
      }
      else if (!this.experimental) { blocked(field, "the Codex client did not enable the experimental API"); }
      else if (!field.attempted.includes(key)) { field.attempted += key; field.note = null; field.acked = false; field.effective = null; fields.push("approval"); codex = target; }
      // The direction needed now is spent and the chat still differs from the panel: it does not count as set.
      else if (field.acked) { blocked(field, "this chat runs a different setting"); }
    } else if (state.approval) { state.approval.requested = null; }
    return fields.length ? { type: "codex-field", fields, fast, codex, thread, wanted: this.wanted, mapped: null } : null;
  }
  private applyFields(): void {
    if (this.provider === "claude") {
      if (this.claudeBusy) { this.applyDeferred = true; return; }
      // The approval mode goes first: `/fast` can take seconds, and a stricter mode must not wait for it.
      const next = this.claudeApprovalNext() ?? this.claudeFastNext();
      if (next) { this.applyDeferred = false; this.claudeBusy = true; this.send(next); }
    } else {
      for (const [thread, state] of this.threads) {
        if (this.excludedThreads.has(thread) || [...this.pending.values()].some((p) => p.thread === thread)) { continue; }
        const next = this.codexFieldsNext(thread, state);
        if (next) { this.send(next); }
      }
      this.relabel();
    }
    // The notes (waiting for confirmation, set in the chat, ...) change without any vendor answer: publish them.
    const key = JSON.stringify(this.provider === "claude" ? [this.claudeFast, this.claudeApproval] : [...this.threads].map(([id, state]) => [id, state.fast, state.approval]));
    if (key !== this.publishedFields) { this.publishedFields = key; this.publishFields(); }
  }
  private publishedFields = "";
  /** After a field request ends: run the next one, or the deferred apply. */
  private nextRequest(): void { if (this.applyDeferred) { this.applyDeferred = false; this.apply(); } else { this.applyFields(); } }
  /** A field request failed or timed out: say why in the field's note and move on to the next request. */
  private fieldFailed(request: Pending, reason: string): void {
    const targets: FieldState[] = [];
    const owner = request.thread ? this.threads.get(request.thread) : undefined;
    for (const field of request.fields ?? []) { const state = this.provider === "claude" ? (field === "fast" ? this.claudeFast : this.claudeApproval) : field === "fast" ? owner?.fast : owner?.approval; if (state) { targets.push(state); } }
    for (const state of targets) { state.acked = false; state.effective = null; state.note = `not changed: ${reason}`; }
    if (this.provider === "claude") { this.claudeBusy = false; this.releaseInitialize(); this.publishClaude(); this.nextRequest(); } else { this.codexState(); this.applyFields(); }
  }

  private apply(): void {
    if (!this.ready || this.unknown) { return; }
    const idle = this.provider !== "claude" || !this.claudeBusy;
    this.applyEffort();
    // A Claude Code effort request that just started owns the channel; the fields follow when it is answered.
    if (idle && this.provider === "claude" && this.claudeBusy) { this.applyDeferred = true; return; }
    this.applyFields();
  }
  private applyEffort(): void {
    if (!this.wanted) { return; }
    if (this.provider === "claude") {
      const mapped = this.mapped(this.wanted);
      if (this.claude.manual || this.claude.applied) { return; }
      if (this.claudePin !== null) {
        // The vendor accepts the request and reads it back, yet keeps the pinned value for every request: say so, never "in effect".
        const same = mapped === this.claudePin;
        this.claude.effective = this.claudePin; this.claude.acked = same; this.claude.applied = same; this.claude.at = this.now();
        this.publishClaude();
        this.releaseInitialize();
        return;
      }
      if (this.claudeBusy) { this.applyDeferred = true; return; }
      if (mapped) { this.applyDeferred = false; this.claudeBusy = true; this.send({ type: "claude-apply", wanted: this.wanted, mapped }); }
    } else {
      for (const [thread, state] of this.threads) {
        if (this.manual.has(thread)) { continue; }
        const mapped = this.mapped(this.wanted, state.model);
        if (mapped && state.applied !== mapped && ![...this.pending.values()].some((p) => p.thread === thread)) { this.send({ type: "codex-apply", wanted: this.wanted, mapped, thread }); }
      }
    }
  }
  private pickedInChat(state: ThreadState): void {
    const field = state.approval ??= newField();
    field.manual = true; field.acked = false; field.note = "set in the chat";
    for (const [id, thread] of this.threads) { if (thread === state) { this.picked("approval", [id]); } }
    this.codexState();
  }
  /** A looser Codex mode name counts only under a grant that covers this chat (a new one when it names none). */
  private nameAllowed(name: CodexModeName, chat: string | undefined): boolean {
    return name === "Nexus Manual" || (codexGranted(this.approvalGranted.codex, CODEX_MODE_NAMES[name]) && !this.leftOut("codex", [chat]));
  }
  /** The mode name that means the panel's values, or none. */
  private panelName(): CodexModeName | undefined {
    const target = this.approvalDesired?.codex;
    return target && (Object.keys(CODEX_MODE_NAMES) as CodexModeName[]).find((known) => codexGrantValue(CODEX_MODE_NAMES[known]) === codexGrantValue(target));
  }
  /** The mode name Codex's webview may be shown, for one chat or a new one: the panel's mode, or none. */
  private shownName(chat?: string): CodexModeName | undefined {
    const name = this.experimental ? this.panelName() : undefined;
    return name && this.nameAllowed(name, chat) ? name : undefined;
  }
  /**
   * The mode name this chat's settings, as reported and as on record, are exactly: the panel's mode, or the name the chat
   * already shows. A panel change alone takes no name off, so the chip does not fall back to the saved pick while the chat
   * still runs the old mode; a pick in the chat does.
   */
  private nameFor(chat: string, state: ThreadState, settings: Packet): CodexModeName | undefined {
    const profile = object(settings.activePermissionProfile) ? settings.activePermissionProfile.id : null;
    // A profile of the person's own is never renamed: only none, or one of Codex's built-in ones.
    if (typeof profile === "string" && !profile.startsWith(":")) { return undefined; }
    const reviewer = settings.approvalsReviewer, sandbox = sandboxName(settings.sandboxPolicy);
    return [this.shownName(chat), this.leftOut("codex", [chat]) || !this.approvalDesired?.codex ? undefined : state.shown].find((name): name is CodexModeName => {
      if (!name || !this.label.free(name)) { return false; }
      const mode = CODEX_MODE_NAMES[name];
      return (reviewer === mode.reviewer || reviewer === REVIEWER_WIRE[mode.reviewer]) && settings.approvalPolicy === mode.approvalPolicy && sandbox === mode.sandbox
        && state.policy === mode.approvalPolicy && state.sandbox === mode.sandbox;
    });
  }
  /**
   * One chat's settings as the webview gets them. With a name as the profile id, its saved pick from Codex's own menu no
   * longer overrides the chat. The server's own settings are kept, so the name can be taken back.
   */
  private named(chat: string, state: ThreadState, settings: Packet): Packet {
    state.view = settings; state.shown = this.nameFor(chat, state, settings);
    if (state.shown) { this.label.shown.add(state.shown); }
    return state.shown ? { ...settings, activePermissionProfile: { id: state.shown, extends: null } } : settings;
  }
  /**
   * Keeps each open chat's name in line with its values on record, with no answer of the server awaited. A chat without a
   * name gets one only when it holds no pick of its own; a panel choice clears that mark.
   */
  private relabel(): void {
    for (const [chat, state] of this.threads) {
      // A name is not given while an update of the relay's is unanswered: the values on record may be about to change.
      if (state.view && state.shown !== this.nameFor(chat, state, state.view) && (state.shown || (!state.approval?.manual && ![...this.pending.values()].some((p) => p.thread === chat && p.fields?.includes("approval"))))) {
        this.client(JSON.stringify({ method: "thread/settings/updated", params: { threadId: chat, threadSettings: this.named(chat, state, state.view) } }) + "\n");
      }
    }
  }
  /**
   * What one chat's request is held to, per field: the value the chat chose itself, otherwise the panel's. A chat on
   * record as picked with no chosen value (after a reload, or a new panel choice its grant has not caught up with) is held
   * to what the server reports where that is stricter than the panel.
   */
  private targetFor(panel: CodexTarget, chat: string | undefined): CodexTarget {
    const state = chat ? this.threads.get(chat) : undefined, recorded = this.leftOut("codex", [chat]);
    const held = (key: ApprovalField, reported: string | undefined, wanted: string): string =>
      state?.chosen?.[key] ?? (recorded && reported !== undefined && APPROVAL_RANKS[key].includes(reported) && looser(APPROVAL_RANKS[key], reported, wanted) ? reported : wanted);
    const reviewer = state?.chosen?.reviewer ?? (panel.reviewer && recorded && state?.reviewer === "user" ? "user" : panel.reviewer);
    return { approvalPolicy: held("policy", state?.policy, panel.approvalPolicy), sandbox: held("sandbox", state?.sandbox, panel.sandbox), ...(reviewer ? { reviewer: reviewer as "user" | "auto_review" } : {}) };
  }
  /**
   * A stricter value sent on a chat lowers what it chose, also in an update the server has not accepted yet. A value of
   * no known strictness in the chat's own update (a custom profile) ends what it chose for that field where that is
   * looser than the panel; a stricter one stays until the server accepts the update.
   */
  private lower(chat: string, sent: StatedApproval, update = false): void {
    const waiting = [...this.requests.values()].filter((request) => request.thread === chat).map((request) => request.chosen);
    const panel = this.approvalDesired?.codex, wanted: Partial<Record<ApprovalField, string>> = { policy: panel?.approvalPolicy, sandbox: panel?.sandbox };
    for (const chosen of [this.threads.get(chat)?.chosen, ...waiting]) {
      for (const key of Object.keys(APPROVAL_RANKS) as ApprovalField[]) {
        const own = chosen?.[key], value = sent[key];
        if (!own || !value) { continue; }
        if (!APPROVAL_RANKS[key].includes(value)) { if (update && looser(APPROVAL_RANKS[key], wanted[key], own)) { delete (chosen as ChosenApproval)[key]; } }
        else if (looser(APPROVAL_RANKS[key], value, own)) { chosen![key] = value; }
      }
    }
  }
  /**
   * Overlay Nexus's approval values on one Codex client request (`thread/start`, `thread/resume`, `turn/start`).
   * The client sends what its permission chip shows, so a value it states is never replaced by a looser one, with or
   * without a grant, and each field is held to the chat's own target (`targetFor`): the chip can show a saved pick from Codex's own menu, or a value read before the panel changed, and
   * a turn must not run with more access than the chip says (observed with the real client 26.1218.51550). Precedence,
   * per field: where the Nexus value is provably as strict as the client's, or stricter, it replaces the client's field;
   * where it is looser, the client's field stays; where the client's value has no known strictness (a granular policy, an
   * external sandbox) it stays too, grant or not; where the client omits the field, a new chat gets the Nexus value under
   * a grant, and a chat that exists gets it only when it is stricter than what the chat holds (`fills`). A
   * loosening reaches an open chat through `thread/settings/update` (`codexFieldsNext`), which the chip then follows. A
   * request that names one of the client's built-in permissions profiles gets the profile for the Nexus sandbox in the
   * same field, never a sandbox policy beside it; a profile the relay does not know is left alone. Returns true when the
   * request changed.
   */
  private overlayApproval(method: string, request: Packet): boolean {
    const panel = this.approvalDesired?.codex;
    if (!panel) { return false; }
    // A turn or a resume that names no thread may continue a chat that is left out: nothing is filled in on the strength
    // of a grant, and neither is anything when the request states a mode the relay cannot read.
    const chat = typeof request.threadId === "string" ? request.threadId : undefined;
    const granted = codexGranted(this.approvalGranted.codex, panel) && (method === "thread/start" || !!chat) && !statesUnknownMode(request) && !this.leftOut("codex", [chat]) && !(chat && this.threads.get(chat)?.approval?.manual);
    const target = this.targetFor(panel, chat);
    // What goes into an omitted field. A new chat holds nothing yet: the panel's value, under the grant. A chat that exists
    // is only ever tightened here, with or without a grant, and left alone where its value is not on record.
    const held = chat ? this.threads.get(chat) : undefined, unknown = statesUnknownMode(request);
    const fills = (order: readonly string[], recorded: string | undefined, wanted: string): boolean =>
      method === "thread/start" ? granted : !unknown && recorded !== undefined && order.includes(recorded) && looser(order, wanted, recorded);
    let changed = false;
    // Who reviews: "Approve for me" only under a held grant; handing review back to the person is stricter and needs none.
    // Under a confirmed panel that never asks, the reviewer says nothing about what the panel wants, so it is left as it
    // is. A chat that chose the person keeps that: by its own settings update, or as a picked chat whose reviewer on record
    // is not "Approve for me". `chosen` is empty after a pick in a blank chat, a fork or a reload.
    const own = held?.chosen?.reviewer;
    const reviewerFree = panel.approvalPolicy === "never" && codexGranted(this.approvalGranted.codex, panel) && (own ? own !== "user" : held?.reviewer === "auto_review" || !this.leftOut("codex", [chat]));
    if (target.reviewer && !reviewerFree) {
      const client = typeof request.approvalsReviewer === "string" ? reviewerKind(request.approvalsReviewer) : null;
      // The person reviewing is the stricter choice: it replaces a stated reviewer. "Approve for me" only fills an omission.
      const omitted = method === "thread/start" ? target.reviewer === "auto_review" && granted : target.reviewer === "user" && held?.reviewer === "auto_review";
      if (client !== target.reviewer && (client === null ? omitted : target.reviewer === "user")) { request.approvalsReviewer = REVIEWER_WIRE[target.reviewer]; changed = true; }
    }
    const clientPolicy = clientApproval(method, request).policy;
    if (clientPolicy !== target.approvalPolicy) {
      const replace = stated(CODEX_POLICY_RANK, clientPolicy) ? !looser(CODEX_POLICY_RANK, clientPolicy, target.approvalPolicy) : clientPolicy === null && fills(CODEX_POLICY_RANK, held?.policy, target.approvalPolicy);
      if (replace) { request.approvalPolicy = target.approvalPolicy; changed = true; }
    }
    // `thread/start` and `thread/resume` name a sandbox mode; `turn/start` carries a sandbox policy object.
    const turn = method === "turn/start";
    const byProfile = request.permissions !== undefined && request.permissions !== null;
    if (byProfile && (typeof request.permissions !== "string" || !(request.permissions in PROFILE_SANDBOX))) { return changed; }
    const clientSandbox = clientApproval(method, request).sandbox;
    if (clientSandbox !== target.sandbox) {
      const replace = stated(CODEX_SANDBOX_RANK, clientSandbox) ? !looser(CODEX_SANDBOX_RANK, clientSandbox, target.sandbox) : clientSandbox === null && fills(CODEX_SANDBOX_RANK, held?.sandbox, target.sandbox);
      if (replace) {
        if (byProfile) { request.permissions = PROFILE_FOR[target.sandbox] ?? request.permissions; }
        else if (turn) { request.sandboxPolicy = SANDBOX_POLICY[target.sandbox] ?? request.sandboxPolicy; }
        else { request.sandbox = target.sandbox; }
        changed = true;
      }
    }
    return changed;
  }
  /**
   * Fast for Codex. The client sends `serviceTier: null` on every `thread/start` and `turn/start` when its own speed
   * setting is standard (observed with the real client 26.1215.41732), which resets a tier set through
   * `thread/settings/update`. While a person's confirmation for Fast on is held, the tier is set on the request itself.
   * A tier the client names (a pick in the chat) and a thread whose Fast was picked in the chat are left alone, and with
   * Fast off or unset the client's own value passes unchanged, except the old copy `oldSpeed` names.
   */
  private overlayFast(method: string, request: Packet, state: ThreadState | undefined): boolean {
    if (this.unheldFast(method, request, state)) { request.serviceTier = null; return true; }
    if (method === "thread/start" && this.pickedSpeed(request)) { return false; }
    const old = this.oldSpeed(method, request, state);
    if (old && this.fastDesired === false && !state?.fast?.manual) { request.serviceTier = null; return true; }
    if (this.fastDesired !== true || !this.fastGranted || state?.fast?.manual || this.leftOut("fast", [typeof request.threadId === "string" ? request.threadId : undefined])) { return false; }
    if ((typeof request.serviceTier === "string" && !old) || (method === "thread/resume" && typeof request.threadId !== "string")) { return false; }
    request.serviceTier = this.fastTier;
    return true;
  }
  /**
   * A new chat states the speed its view read when it opened, which can be older than the panel's choice. While Codex's
   * settings file agrees with the panel and nobody picked otherwise since, another speed on a chat's start or first turn
   * is that old copy, not a pick.
   */
  private oldSpeed(method: string, request: Packet, state: ThreadState | undefined): boolean {
    if (this.fastDesired === null || typeof request.serviceTier !== "string" || this.isFastTier(request.serviceTier) === this.fastDesired) { return false; }
    if (method === "turn/start" && state?.modelFast === !this.fastDesired) { return true; }
    if (this.opening(method, state) && this.toldFast.has(!this.fastDesired) && this.menuFast !== !this.fastDesired) { return true; }
    if (this.savedFast !== this.fastDesired || this.menuFast === !this.fastDesired) { return false; }
    return this.opening(method, state);
  }
  /** A chat's start or its first turn: what the view then states can be a value it read before. */
  private opening(method: string, state: ThreadState | undefined): boolean { return method === "thread/start" || (method === "turn/start" && !!state && !state.turned); }
  /**
   * Fast on a new chat that only repeats what the relay told the view earlier, while Fast is no longer confirmed or the
   * person picked Standard in Codex's menu since. Fast picked in that menu is the person's own and stays.
   */
  private unheldFast(method: string, request: Packet, state: ThreadState | undefined): boolean {
    if (!this.toldFast.has(true) || this.menuFast === true || !this.isFastTier(request.serviceTier) || !this.opening(method, state)) { return false; }
    return this.menuFast === false || !(this.fastDesired === true && this.fastGranted);
  }
  /** A new chat that states the speed picked in Codex's menu against the panel. For Standard the client names no tier. */
  private pickedSpeed(request: Packet): boolean {
    return this.fastDesired !== null && this.menuFast === !this.fastDesired && (this.isFastTier(request.serviceTier) === this.menuFast || this.unheldFast("thread/start", request, undefined));
  }
  /**
   * Codex remembers the last speed picked for each model and sends it with a change of model (read in 26.1218.51550). That
   * is no pick for this chat: once the panel has a choice, a change of model never changes a chat's speed. A speed picked
   * in the chat's menu names the model the chat already uses. `modelFast` is a speed taken out that is not the panel's; a
   * later turn may repeat it.
   */
  private dropModelSpeed(request: Packet): boolean {
    const state = typeof request.threadId === "string" ? this.threads.get(request.threadId) : undefined;
    if (!state || typeof request.model !== "string") { return false; }
    const current = state.asked ?? state.model;
    state.asked = request.model === state.model ? undefined : request.model;
    if (current === undefined || request.model === current || request.serviceTier === undefined || this.fastDesired === null) { return false; }
    if (this.isFastTier(request.serviceTier) !== this.fastDesired) { state.modelFast = !this.fastDesired; }
    delete request.serviceTier;
    return true;
  }
  /**
   * The panel's effort and speed as the defaults of a new chat. A view that is already open reads its settings once, but it
   * reads these again whenever it gets the focus (read in 26.1218.51550), so a blank chat there shows the panel's choice.
   * The field is meant for a company's own defaults: one the server states is never replaced, no model is named, and Fast
   * is stated only under a held confirmation. Returns true when the answer changed.
   */
  private newThreadDefaults(result: Packet): boolean {
    const own = result.requirements, models = object(own) ? own.models : null;
    if ((own !== null && !object(own)) || (models !== null && models !== undefined && !object(models))) { return false; }
    if (object(models) && models.newThread !== null && models.newThread !== undefined) { return false; }
    const level = this.wanted ? this.mapped(this.wanted) : null;
    const tier = this.fastDesired === false || (this.fastDesired && this.menuFast === false) ? "default" : this.fastDesired && this.fastGranted ? this.fastTier : null;
    if (!level && !tier) { return false; }
    if (tier) { this.toldFast.add(tier === this.fastTier); }
    result.requirements = { ...(own ?? {}), models: { ...(models ?? {}), newThread: { ...(level ? { modelReasoningEffort: level } : {}), ...(tier ? { serviceTier: tier } : {}) } } };
    return true;
  }
  /** Helper chats name another source than the composer's. */
  private byPerson(request: Packet): boolean { return (request.threadSource ?? "user") === "user"; }
  /** An effort Codex can run: one Nexus knows, or one its model list names. */
  private offered(value: unknown): value is string { return effort(value) || (typeof value === "string" && [...this.models.values()].some((levels) => levels.includes(value))); }
  /** A new chat of the composer that states an effort picked in Codex's menu against the panel; another chat's pick states the panel's own. */
  private pickedEffort(request: Packet): boolean {
    const own = object(request.config) ? request.config.model_reasoning_effort : undefined;
    return !!this.wanted && typeof own === "string" && this.byPerson(request) && this.menuEfforts.has(own) && own !== this.mapped(this.wanted, typeof request.model === "string" ? request.model : undefined);
  }
  private speedInChat(state: ThreadState, chat: string): void {
    const field = state.fast ??= newField();
    field.manual = true; field.note = "set in the chat"; this.picked("fast", [chat]); this.codexState();
  }
  /** What a start response or a `thread/settings/updated` read-back says about speed and approvals; the only source of "in effect". */
  private observeCodexSettings(thread: ThreadState, source: Packet): void {
    if (typeof source.approvalPolicy === "string") { thread.policy = source.approvalPolicy; thread.readback = true; } else if (source.approvalPolicy !== undefined) { thread.policy = "granular"; thread.readback = true; }
    const sandbox = sandboxName(source.sandboxPolicy ?? source.sandbox);
    if (sandbox) { thread.sandbox = sandbox; } else if (object(source.sandboxPolicy ?? source.sandbox)) { thread.sandbox = "external"; }
    if ("approvalsReviewer" in source) { thread.reviewer = reviewerKind(source.approvalsReviewer); }
    if (thread.fast && thread.fast.requested !== null && "serviceTier" in source && source.serviceTier !== undefined) { thread.fast.effective = fastWord(this.isFastTier(source.serviceTier)); }
    if (thread.approval && thread.approval.requested !== null && thread.policy && thread.sandbox) { thread.approval.effective = `${thread.policy}|${thread.sandbox}`; }
  }
  /** A pick made inside a session, seen on the way to the native process. Nothing is changed or answered. */
  private observeClient(method: unknown, request: unknown): void {
    if (!object(request)) { return; }
    if (this.provider === "claude" && method === "apply_flag_settings" && object(request.settings) && typeof request.settings.effortLevel === "string") {
      const mapped = this.wanted ? this.mapped(this.wanted) : null;
      this.claude.effective = request.settings.effortLevel; this.claude.at = this.now(); this.claude.stale = false;
      if (this.wanted && request.settings.effortLevel !== mapped) { this.claude.manual = true; }
      this.publishClaude();
    }
    if (this.provider === "claude" && method === "apply_flag_settings" && object(request.settings) && typeof request.settings.fastMode === "boolean") {
      // Not yet read back by the vendor, so not "in effect".
      this.claudeFast.effective = null;
      if (this.fastDesired !== null && request.settings.fastMode !== this.fastDesired) { this.claudeFast.manual = true; this.claudeFast.note = "set in the chat"; this.picked("fast", this.claudeChats()); }
      this.publishClaude();
    }
    if (this.provider === "codex" && (method === "config/batchWrite" || method === "config/value/write")) {
      for (const edit of Array.isArray(request.edits) ? request.edits : [request]) { if (object(edit) && typeof edit.keyPath === "string" && /(^|\.)service_tier$/.test(edit.keyPath)) { this.menuFast = this.isFastTier(edit.value); }
        else if (object(edit) && typeof edit.keyPath === "string" && /(^|\.)model_reasoning_effort$/.test(edit.keyPath) && this.offered(edit.value)) { this.menuEfforts.add(edit.value); } }
    }
    if (this.provider === "codex" && method === "initialize") { this.experimental = object(request.capabilities) && request.capabilities.experimentalApi === true; }
    if (this.provider === "codex" && method === "turn/start" && typeof request.threadId === "string" && typeof request.serviceTier === "string") {
      const state = this.threads.get(request.threadId);
      if (state?.fast && this.fastDesired !== null && this.isFastTier(request.serviceTier) !== this.fastDesired && !this.oldSpeed(method, request, state)) { this.speedInChat(state, request.threadId); }
    }
    // A speed picked in a running chat comes as the client's own update for that chat; null is Standard.
    if (this.provider === "codex" && method === "thread/settings/update" && typeof request.threadId === "string" && request.serviceTier !== undefined) {
      const state = this.threads.get(request.threadId);
      if (state && this.fastDesired !== null && this.isFastTier(request.serviceTier) !== this.fastDesired) { this.speedInChat(state, request.threadId); }
    }
    // The documented source of a Codex thread's effort is the `effort` its client sends on its own `turn/start`, or the
    // reasoning effort of its collaboration mode. The first turn of a thread carries the vendor's own default and a later
    // turn repeats the previous value until the vendor adopts a `thread/settings/updated`; neither is the user's choice.
    // Only a value that differs from what the client sent on its previous turn, and from the shared value, counts.
    if (this.provider === "codex" && method === "turn/start" && typeof request.threadId === "string") {
      const thread = this.threads.get(request.threadId);
      const mode = object(request.collaborationMode) && object(request.collaborationMode.settings) ? request.collaborationMode.settings : undefined;
      const chosen = typeof request.effort === "string" ? request.effort : mode?.reasoning_effort;
      const model = typeof request.model === "string" ? request.model : mode && typeof mode.model === "string" ? mode.model : thread?.model;
      if (thread && typeof chosen === "string") {
        const previous = thread.clientEffort;
        thread.clientEffort = chosen;
        const wanted = this.wanted ? this.mapped(this.wanted, model) : null;
        // The first turn of a new chat is a pick when it states an effort saved from Codex's menu since the panel's choice.
        const pick = wanted !== null && chosen !== wanted && (previous !== undefined ? chosen !== previous : !!thread.blank && this.menuEfforts.has(chosen));
        if (pick) { this.manual.add(request.threadId); }
        // A value the relay replaces below is what the turn really uses.
        thread.effective = wanted !== null && chosen !== wanted && !this.manual.has(request.threadId) ? wanted : chosen;
        thread.at = this.now(); this.codexState();
      }
    }
  }
  /**
   * The Claude Code webview re-reads the session's applied settings when the process reports `session_metadata` with an
   * `effort_level` (observed in 2.1.353); the process itself says nothing after `apply_flag_settings`, so its effort label
   * stays on the old value. One line goes to the client only, never to the process, with the session id when the vendor has sent one.
   */
  private redrawClaudeLabel(level: string): void {
    // The vendor sends `system/init` (the session id) only with the first message, so a chat with no message yet has no id:
    // the line is then sent without one (the webview re-reads the applied settings whatever the id).
    this.client(JSON.stringify({ type: "system", subtype: "session_metadata", metadata: { effort_level: level }, ...this.claudeSessionId ? { session_id: this.claudeSessionId } : {}, uuid: randomUUID() }) + "\n");
  }
  private recordClaudeEffective(response: Packet, mapped: string | null): void {
    // The read-back also says whether Fast is on: a chat that already matches the panel is never sent `/fast` (it would print a line in the chat).
    const fastNow = object(response.response) && object(response.response.effective) ? response.response.effective.fastMode : undefined;
    if (typeof fastNow === "boolean" && !this.slashFast) { this.claudeFast.effective = fastWord(fastNow); }
    const settings = object(response.response) && object(response.response.applied) ? response.response.applied : {};
    if (typeof settings.effort !== "string") { return; }
    // A pinned effort wins over the control channel in the vendor and the read-back still reports the requested value.
    this.claude.effective = this.claudePin ?? settings.effort; this.claude.stale = false; this.claude.at = this.now();
    if (!this.wanted || settings.effort === mapped) { this.claude.manual = this.claude.manual && settings.effort !== mapped; }
    else if (this.claude.acked) { this.claude.manual = true; }
  }
  private resumeApply(): void { if (this.applyDeferred) { this.applyDeferred = false; this.apply(); } }
  /**
   * The permission mode the stream or the client reported. A mode the user picked inside the chat while Nexus had
   * already set its own is left alone and shown as "set in the chat".
   */
  private observeClaudeMode(mode: string, fromClient = false): void {
    this.claudeMode = mode; this.claudeModeRead = !fromClient;
    const field = this.claudeApproval, target = this.approvalDesired?.claude;
    if (!target) { return; }
    if (mode === target) { if (this.claudeModeRead) { field.effective = mode; } if (!fromClient) { field.acked = true; field.note = null; } return; }
    field.effective = mode;
    if (fromClient || (field.acked && !this.claudeBusy)) { field.manual = true; field.note = "set in the chat"; this.picked("approval", this.claudeChats()); }
    else if (!this.claudeBusy) { this.applyFields(); }
  }
  /** A read-only look at the session's own settings; it shares the busy flag with an apply. */
  private check(): void {
    if (this.provider !== "claude" || !this.ready || !this.wanted || this.unknown || this.claudeBusy || this.pending.size) { return; }
    this.lastCheck = this.now(); this.claudeBusy = true;
    this.send({ type: "claude-check", wanted: this.wanted, mapped: this.wanted ? this.mapped(this.wanted) : null });
  }
  /** Called on a timer by the process: an idle Claude Code session is read at most once a minute. */
  poll(): void { if (this.now() - this.lastCheck >= IDLE_CHECK_MS && this.now() - this.lastTraffic >= IDLE_QUIET_MS) { this.check(); } }

  /** `line` is one protocol line with its own line ending; an unchanged line is forwarded exactly as received. */
  fromClient(line: string): void {
    if (this.unknown) { this.native(line); return; }
    let packet: unknown;
    try { packet = JSON.parse(line); } catch { this.native(line); return; }
    if (!object(packet)) { this.native(line); return; }
    if (this.provider === "claude" && packet.type === "user") { this.claudeTurnOpen = true; this.signDue = false; this.turnBehindFast = !!this.slashFast; }
    // Before anything else reads the request: a Nexus mode name becomes Codex's own values, so none reaches the server.
    const label: { changed: boolean; run?: CodexModeName } = this.provider === "codex" ? this.label.request(packet, (name) => this.nameAllowed(name, object(packet.params) && typeof packet.params.threadId === "string" ? packet.params.threadId : undefined), REVIEWER_WIRE, this.panelName()) : { changed: false };
    const request = this.provider === "claude" ? packet.request : packet.params;
    const method = this.provider === "claude" ? object(request) ? request.subtype : undefined : SAME_REQUEST[packet.method as string] ?? packet.method;
    const id = this.provider === "claude" ? packet.request_id : packet.id;
    if ((typeof id === "string" || typeof id === "number") && typeof method === "string") {
      if (["initialize", "thread/start", "thread/resume", "thread/fork", "config/read", "configRequirements/read", "permissionProfile/list", "model/list"].includes(method)) { this.requests.set(id, { method, model: object(request) && typeof request.model === "string" ? request.model : undefined, ephemeral: object(request) && request.ephemeral === true, source: object(request) && typeof request.threadId === "string" ? request.threadId : undefined, foreign: this.provider === "codex" && object(request) && statesUnknownMode(request), run: label.run, speedPick: method === "thread/start" && object(request) && this.pickedSpeed(request), effortPick: method === "thread/start" && object(request) && this.pickedEffort(request), blank: method === "thread/start" && object(request) && this.byPerson(request) }); }
      // Stricter built-in values on a new chat that carries no mode name are a pick from Codex's menu. Helper chats
      // say so (`ephemeral`, or a thread source other than the composer's) and are left out.
      const target = this.approvalDesired?.codex;
      if (method === "thread/start" && !label.run && target && object(request) && this.byPerson(request) && anyStricter(statedApproval(method, request), target)) { this.requests.get(id)!.menuPick = true; }
      // A pick made inside the chat counts as the chat's value only once the vendor answered success (a refused request changes nothing).
      if (this.provider === "claude" && method === "set_permission_mode" && object(request) && typeof request.mode === "string") { this.requests.set(id, { method, mode: request.mode }); }
    }
    const dropped = this.provider === "codex" && method === "thread/settings/update" && object(request) && this.dropModelSpeed(request);
    this.observeClient(method, request);
    // Approvals (v4.16.8): the Codex client sends its own approval fields on every turn, which override a thread setting,
    // so Nexus's value is overlaid on the request itself, under the precedence rule in `overlayApproval`.
    let overlaid = label.changed || dropped, again = false;
    if (this.provider === "codex" && object(request) && typeof method === "string" && ["thread/start", "thread/resume", "turn/start"].includes(method) && request.ephemeral !== true && !(typeof request.threadId === "string" && this.excludedThreads.has(request.threadId))) {
      const state = typeof request.threadId === "string" ? this.threads.get(request.threadId) : undefined;
      if (state && statesUnknownMode(request)) { state.foreign = true; }
      // The client's own approval fields change between two requests of one thread when the person picked another
      // permission in the chat, and also when the client follows a change the relay itself made (it applies every
      // `thread/settings/updated` to its own state; observed with the real app-server on 2026-12-19). Only the first is a
      // pick, which is left alone and ends the held grant for Codex. A client that moved to the value the thread already has
      // is following the relay, so it is neither left alone nor does it end the grant.
      if (state && method === "turn/start") {
        const now = clientApproval(method, request);
        const before = state.lastClient;
        const following = now.policy === state.policy && now.sandbox === state.sandbox;
        // A turn that states neither changes nothing: it is no pick, and what was last stated stands. A named chat's turns are such.
        const silent = now.policy === null && now.sandbox === null;
        // The webview applies a pick made in one chat to the next turn of every open chat; only the chat it was made in also
        // sends `thread/settings/update`. So a value looser than the panel's, seen on a turn alone, is no pick. Neither is a
        // Nexus name: it means the panel's mode.
        const target = this.approvalDesired?.codex;
        if (before && !silent && (before.policy !== now.policy || before.sandbox !== now.sandbox) && !following && !label.run && target && !onlyLooser(now, target)) { this.pickedInChat(state); }
        // The first turn that states values in a chat started under a name may restate the mode that ran then; any other
        // value stricter than the panel was picked since. An older "Nexus Manual" and a pick of Ask look the same here.
        // So does a turn that restates what the chat started with: the client can state a stricter reviewer beside the name.
        const opened = silent ? undefined : state.opened, stated = statedApproval(method, request);
        const asOpened = !!opened?.some((ran) => (stated.policy ?? ran.policy) === ran.policy && (stated.sandbox ?? ran.sandbox) === ran.sandbox && (stated.reviewer ?? ran.reviewer) === ran.reviewer);
        if (opened && !asOpened && !label.run && target && anyStricter(stated, target)) { this.pickedInChat(state); }
        // The first turn after a new panel choice (`null`) may still carry the saved pick the webview applied before it
        // saw the chat's new settings. A real pick also sends its own update, so this one is none; the value stays for
        // this turn, and the panel's is sent once more when the turn is accepted.
        // A turn that carries a name may have run an older, stricter mode: the chat still follows the panel.
        again = !!label.run || !!opened || (before === null && !silent);
        if (!silent) { state.lastClient = label.run ? before || undefined : now; state.opened = undefined; }
      }
      if (this.overlayApproval(method, request)) { overlaid = true; }
      if (typeof request.threadId === "string") { this.lower(request.threadId, statedApproval(method, request)); }
      if (this.overlayFast(method, request, state)) { overlaid = true; }
    }
    if (this.provider === "codex" && method === "thread/settings/update" && object(request) && typeof request.threadId === "string" && (request.approvalPolicy !== undefined || request.sandboxPolicy !== undefined || request.permissions !== undefined || request.approvalsReviewer !== undefined)) {
      const state = this.threads.get(request.threadId);
      if (state && this.approvalDesired?.codex) { this.pickedInChat(state); }
      const picked = statedApproval("turn/start", request);
      this.lower(request.threadId, picked, true);
      if (typeof id === "string" || typeof id === "number") { this.requests.set(id, { method, thread: request.threadId, chosen: picked }); }
    }
    // A turn's or the chat's own update's approval fields count as the thread's value once the vendor answers success; record what is actually sent.
    if ((typeof id === "string" || typeof id === "number") && this.provider === "codex" && (method === "turn/start" || method === "thread/settings/update") && object(request) && typeof request.threadId === "string") {
      // "external" for a profile the relay does not know: the sandbox on record before no longer holds.
      const sandbox = clientApproval("turn/start", request).sandbox;
      const earlier = [...this.pending].filter(([, own]) => own.thread === request.threadId && own.fields?.includes("approval")).map(([own]) => own);
      this.requests.set(id, { ...this.requests.get(id), method, thread: request.threadId, again, sent: request, earlier, ...(typeof request.approvalsReviewer === "string" ? { reviewer: reviewerKind(request.approvalsReviewer) } : {}), ...(typeof request.approvalPolicy === "string" ? { policy: request.approvalPolicy } : request.approvalPolicy !== undefined && request.approvalPolicy !== null ? { policy: "granular" } : {}), ...(sandbox ? { sandbox } : {}) });
    }
    const forward = (): void => this.native(overlaid ? JSON.stringify(packet) + ending(line) : line);
    if (!this.wanted || !object(request)) { forward(); return; }
    if (request.ephemeral === true || (typeof request.threadId === "string" && this.excludedThreads.has(request.threadId))) { forward(); return; }
    const mode = object(request.collaborationMode) && object(request.collaborationMode.settings) ? request.collaborationMode.settings : undefined;
    const selected = typeof request.model === "string" ? request.model : mode && typeof mode.model === "string" ? mode.model : typeof request.threadId === "string" ? this.threads.get(request.threadId)?.model : undefined;
    const mapped = this.mapped(this.wanted, selected);
    if (!mapped) { forward(); return; }
    let changed = overlaid;
    // Native picker changes are session choices. Never rewrite their settings or turns.
    if (this.provider === "codex") {
      if (method === "thread/start" && this.pickedEffort(request)) { /* The chat keeps the effort picked for it. */ }
      else if (method === "thread/start" || method === "thread/resume" || method === "thread/fork") {
        request.config = { ...(object(request.config) ? request.config : {}), model_reasoning_effort: mapped }; changed = true;
      } else if (method === "turn/start" && typeof request.threadId === "string") {
        // The first turn and a repeated value are not picks (see `observeClient`): the turn carries the shared effort.
        if (!this.manual.has(request.threadId)) {
          if (typeof request.effort === "string" && request.effort !== mapped) { request.effort = mapped; changed = true; }
          if (mode && typeof mode.reasoning_effort === "string" && mode.reasoning_effort !== mapped) { mode.reasoning_effort = mapped; changed = true; }
        }
      } else if (method === "thread/settings/update" && typeof request.threadId === "string") {
        const chosen = typeof request.effort === "string" ? request.effort : mode?.reasoning_effort;
        if (typeof chosen === "string" && chosen !== mapped) { this.manual.add(request.threadId); }
      }
    }
    this.native(changed ? JSON.stringify(packet) + ending(line) : line);
  }
  fromNative(line: string): void {
    if (this.unknown) { this.client(line); return; }
    let packet: unknown;
    try { packet = JSON.parse(line); } catch { this.client(line); return; }
    if (!object(packet)) { this.client(line); return; }
    this.lastTraffic = this.now();
    if (this.provider === "claude" && packet.type === "assistant" && this.slashFast && object(packet.message) && Array.isArray(packet.message.content)) {
      for (const part of packet.message.content) { if (object(part) && typeof part.text === "string") { this.slashSaid = part.text.replace(/\s+/g, " ").trim().slice(0, 120); } }
    }
    if (this.provider === "claude" && packet.type === "result") {
      const wasOpen = this.claudeTurnOpen; this.claudeTurnOpen = false;
      const own = this.slashFast ? this.pending.get(this.slashFast) : undefined;
      if (own && this.slashFast) {
        // The process answered `/fast`: the read-back (`get_settings`) decides what is in effect, never this line alone.
        this.claudeTurnOpen = this.turnBehindFast; this.turnBehindFast = false;
        const id = this.slashFast; this.slashFast = null; this.pending.delete(id); clearTimeout(this.timers.get(id)); this.timers.delete(id);
        this.client(line);
        this.send({ ...own, type: "claude-field-read", said: this.slashSaid, state: typeof packet.fast_mode_state === "string" ? packet.fast_mode_state : undefined });
        return;
      }
      if (wasOpen && this.fastDesired !== null) { this.client(line); this.applyFields(); return; }
    }
    if (this.provider === "claude" && packet.type === "system" && packet.subtype === "init" && typeof packet.session_id === "string") {
      const previous = this.claudeSessionId;
      this.claude.key = entryKey(packet.session_id); this.claudeSessionId = packet.session_id;
      // A new id in the same process (`/clear`, or a resume that got a new one) keeps the process's permission mode and
      // Fast setting, so what a person picked there still stands: it moves to the new id. A chat started in another tab is
      // another process and inherits nothing. A pick made before the first id is moved once.
      this.inherit([this.resumed, previous, ""], packet.session_id);
      this.picks.delete("approval|"); this.picks.delete("fast|");
    }
    // `system` `init` documents `permissionMode`; build 2.1.353 also sends it in `system` `status` after a change.
    if (this.provider === "claude" && packet.type === "system" && (packet.subtype === "init" || packet.subtype === "status") && typeof packet.permissionMode === "string") { this.observeClaudeMode(packet.permissionMode); this.publishClaude(); }
    const response = this.provider === "claude" && object(packet.response) ? packet.response : packet;
    const id = this.provider === "claude" ? response.request_id : packet.id;
    const own = typeof id === "string" ? this.pending.get(id) : undefined;
    if (own && typeof id === "string") {
      this.pending.delete(id);
      clearTimeout(this.timers.get(id)); this.timers.delete(id);
      if (response.error || response.subtype === "error") {
        if (own.fields || own.type === "claude-field-read") { this.fieldFailed(own, reasonText(response)); return; }
        this.claudeBusy = false;
        if (own.type === "claude-check") { this.claude.stale = true; this.publishClaude(); this.resumeApply(); return; }
        const failedThread = own.thread ? this.threads.get(own.thread) : undefined;
        if (failedThread) { failedThread.stale = true; }
        this.report({ provider: this.provider, requested: this.wanted, applied: false, mapped: own.mapped, error: "The native client refused a live effort update." });
        this.releaseInitialize();
        if (this.superseded(own)) { this.apply(); } else if (own.thread) { this.applyFields(); }
        return;
      }
      if (own.type === "claude-field") {
        if (own.fields![0] === "fast") { this.send({ ...own, type: "claude-field-read" }); return; }
        this.claudeBusy = false;
        const echoed = object(response.response) ? response.response.mode : undefined;
        this.claudeApproval.acked = echoed === own.claudeMode;
        this.claudeApproval.note = echoed === own.claudeMode ? null : "the vendor did not echo the mode";
        // The vendor said it changed the mode: that is now the observed value, so a later plain file is judged against it.
        if (echoed === own.claudeMode && own.claudeMode && this.claudeMode !== own.claudeMode) { this.claudeMode = own.claudeMode; this.claudeModeRead = false; }
        this.publishClaude(); this.nextRequest();
        return;
      }
      if (own.type === "claude-field-read") {
        const effective = object(response.response) && object(response.response.effective) ? response.response.effective.fastMode : undefined;
        // Seen on 2.1.354: the first `/fast on` that also switches the model ends with a result that still says "off" while the
        // read-back says "on", so the chat's mark stays off. The vendor's own answer to the same command, once, settles it.
        // Only while the same choice still stands: a pick, a new panel choice, a lost confirmation or a turn since then ends it.
        const stands = !this.claudeFast.manual && !this.claudeTurnOpen && this.fastDesired === own.fast && (!own.fast || (this.fastGranted && !this.leftOut("fast", this.claudeChats())));
        if (own.said !== undefined && !own.repeated && stands && typeof effective === "boolean" && effective === own.fast && own.state !== undefined && own.state !== fastWord(effective)) {
          this.send({ ...own, type: "claude-field", repeated: true }); return;
        }
        this.claudeBusy = false;
        this.claudeFast.acked = true;
        this.claudeFast.effective = typeof effective === "boolean" ? fastWord(effective) : this.claudeFast.effective;
        const wanted = own.fast;
        this.claudeFast.note = typeof effective !== "boolean" ? "acknowledged; the vendor gave no read-back" : effective === wanted || own.said === undefined ? null : `not changed: ${own.said || "Claude Code did not turn it " + fastWord(!!wanted)}`;
        if (typeof effective === "boolean" && effective !== wanted) { this.claudeFast.acked = false; }
        this.publishClaude(); this.nextRequest();
        return;
      }
      if (own.type === "codex-field") {
        const owner = own.thread ? this.threads.get(own.thread) : undefined;
        if (owner) {
          for (const field of own.fields ?? []) { const state = field === "fast" ? owner.fast : owner.approval; if (state) { state.acked = true; state.note = null; } }
          // The vendor accepted the update: its values are now the observed ones, so a later plain file is judged against them.
          if (own.codex && (own.fields ?? []).includes("approval")) { owner.policy = own.codex.approvalPolicy; owner.sandbox = own.codex.sandbox; if (own.codex.reviewer) { owner.reviewer = own.codex.reviewer; } owner.readback = false;
            if (owner.view) { owner.view = follow(owner.view, { approvalPolicy: own.codex.approvalPolicy, sandboxPolicy: SANDBOX_POLICY[own.codex.sandbox], ...own.codex.reviewer ? { approvalsReviewer: REVIEWER_WIRE[own.codex.reviewer] } : {} }); }
          }
        }
        this.codexState(); this.applyFields();
        return;
      }
      if (own.type === "claude-apply") { this.send({ ...own, type: "claude-read" }); return; }
      if (own.type === "claude-check") {
        // A read-only check records the value in effect. It never raises an error: a different value is the user's own pick.
        this.claudeBusy = false;
        this.recordClaudeEffective(response, own.mapped);
        this.publishClaude(); this.resumeApply();
        return;
      }
      if (own.type === "claude-read") {
        this.claudeBusy = false;
        const settings = object(response.response) && object(response.response.applied) ? response.response.applied : {};
        const applied = settings.effort === own.mapped && settings.ultracode === (own.wanted === "ultra");
        if (!this.superseded(own)) { this.claude.acked = applied; this.claude.applied = applied; this.recordClaudeEffective(response, own.mapped); }
        if (!this.superseded(own)) { this.report({ provider: this.provider, requested: this.wanted, mapped: own.mapped, applied, sessions: 1, ...applied ? {} : { error: "The native effort did not match the saved preference." } }); this.releaseInitialize(); if (applied) { this.redrawClaudeLabel(settings.effort as string); } this.applyFields(); }
        else { this.apply(); }
      } else {
        const acked = own.thread ? this.threads.get(own.thread) : undefined;
        if (acked) { acked.acked = own.mapped ?? undefined; acked.stale = false; acked.at = this.now(); }
        this.codexState();
        if (this.superseded(own)) { this.apply(); } else { this.applyFields(); }
      }
      return;
    }
    if (typeof id === "string" && id.startsWith(this.prefix)) { return; }
    const original = typeof id === "string" || typeof id === "number" ? this.requests.get(id) : undefined;
    if (this.provider === "codex" && packet.method === "thread/settings/updated" && object(packet.params) && typeof packet.params.threadId === "string" && object(packet.params.threadSettings)) {
      const settings = packet.params.threadSettings;
      if (this.threads.has(packet.params.threadId) && !this.excludedThreads.has(packet.params.threadId)) {
        // The effort in `thread/settings/updated` is an undocumented source: it is accepted only when the field is present.
        const previous = this.threads.get(packet.params.threadId);
        const updated: ThreadState = { ...previous, ...(settings.model === previous?.asked ? { asked: undefined } : {}), model: typeof settings.model === "string" ? settings.model : previous?.model, applied: typeof settings.effort === "string" ? settings.effort : undefined, ...(typeof settings.effort === "string" ? { effective: settings.effort } : {}), stale: false, at: this.now() };
        this.observeCodexSettings(updated, settings);
        // A report looser than the panel (a pick that landed after a tighter choice) is worth one more attempt: one per
        // chat and panel choice, so a server that keeps reporting it is not asked in a loop. A resume or a reconnect
        // starts the chat's record, and so this limit, again. A report that arrives while the relay's own approval update
        // is unanswered does not spend it.
        const panel = this.approvalDesired?.codex, field = updated.approval, revision = this.approvalDesired?.revision, chat = packet.params.threadId;
        if (panel && field && field.retried !== revision && ![...this.pending.values()].some((p) => p.thread === chat && p.fields?.includes("approval")) && (looser(CODEX_POLICY_RANK, panel.approvalPolicy, updated.policy ?? "") || looser(CODEX_SANDBOX_RANK, panel.sandbox, updated.sandbox ?? "") || (panel.reviewer === "user" && updated.reviewer === "auto_review"))) { field.retried = revision; field.attempted = ""; }
        this.threads.set(packet.params.threadId, updated);
        // Only the copy for the webview carries a name, and only after the relay recorded the real values.
        const view = this.named(chat, updated, settings);
        if (updated.shown) { packet.params.threadSettings = view; line = JSON.stringify(packet) + ending(line); }
        this.codexState();
        this.applyFields();
      }
    }
    if (this.provider === "codex" && ["thread/closed", "thread/archived", "thread/deleted"].includes(String(packet.method)) && object(packet.params) && typeof packet.params.threadId === "string") {
      this.threads.delete(packet.params.threadId); this.excludedThreads.delete(packet.params.threadId);
      for (const [pendingId, pending] of this.pending) { if (pending.thread === packet.params.threadId) { this.pending.delete(pendingId); clearTimeout(this.timers.get(pendingId)); this.timers.delete(pendingId); } }
      this.codexState();
    }
    const firstInitialize = original?.method === "initialize" && !this.ready;
    if (firstInitialize) {
      const reason = unknownProtocol(this.provider, packet);
      if (reason) { this.client(line); this.passThrough(reason); return; }
    }
    if (original && (typeof id === "string" || typeof id === "number")) {
      const refused = !!response.error || response.subtype === "error";
      // A user message that joins a running turn, or repeats one, changes no setting.
      const took = !refused && !(object(packet.result) && ["steered", "duplicate"].includes(packet.result.admissionOutcome as string));
      // A later request's values stand over an earlier one's still unanswered, whatever order the answers come in.
      if (took && original.sent) {
        for (const other of this.requests.values()) {
          if (other === original) { break; }
          if (other.thread !== original.thread) { continue; }
          for (const key of ["policy", "sandbox", "reviewer"] as const) { if (original[key]) { delete other[key]; } }
          other.sent &&= {};
        }
      }
      this.requests.delete(id);
      const unchanged = refused && original.method === "thread/settings/update" && original.thread ? this.threads.get(original.thread) : undefined;
      if (unchanged) { unchanged.asked = undefined; }
      if (!refused && original.method === "set_permission_mode" && original.mode) { this.observeClaudeMode(original.mode, true); this.publishClaude(); }
      // A chat's own pick counts as chosen once the vendor accepted it.
      const picker = !refused && original.chosen && original.thread ? this.threads.get(original.thread) : undefined;
      if (picker) { picker.chosen = choose(picker.chosen, original.chosen as StatedApproval); }
      // An update of the relay's sent before this request must not write its values over these when it is answered later.
      if (took && original.policy && original.sandbox) { for (const update of original.earlier ?? []) { delete this.pending.get(update)?.codex; } }
      if (took && original.sent && original.thread) {
        const thread = this.threads.get(original.thread);
        if (thread && original.method === "turn/start") { thread.turned = true; }
        if (thread && (original.policy || original.sandbox || original.reviewer)) { if (original.policy) { thread.policy = original.policy; } if (original.sandbox) { thread.sandbox = original.sandbox; } if (original.reviewer) { thread.reviewer = original.reviewer; } thread.readback = false; }
        if (thread?.view) { thread.view = follow(thread.view, original.sent); this.relabel(); }
        if (original.again && thread?.approval) { thread.approval.attempted = ""; this.applyFields(); }
      }
      if (original.method === "initialize" && !response.error && response.subtype !== "error") {
        this.ready = true;
        // Observed on build 2.1.353: the initialize response carries `current_permission_mode` and `fast_mode_state`.
        const info = this.provider === "claude" && object(response.response) ? response.response : undefined;
        if (info && typeof info.current_permission_mode === "string") { this.claudeMode = info.current_permission_mode; this.claudeModeRead = true; }
        if (info && (info.fast_mode_state === "on" || info.fast_mode_state === "off")) { this.claudeFast.effective = info.fast_mode_state; }
      }
      if (this.provider === "codex" && object(packet.result)) {
        const result = packet.result;
        if (original.method === "config/read" && object(result.config)) {
          const config = result.config;
          const profile = typeof config.profile === "string" && object(config.profiles) && object(config.profiles[config.profile]) ? config.profiles[config.profile] : undefined;
          const model = object(profile) && typeof profile.model === "string" ? profile.model : typeof config.model === "string" ? config.model : undefined;
          this.fallbackModel = model;
          this.savedFast = this.isFastTier((object(profile) ? profile.service_tier : undefined) ?? config.service_tier);
          const mapped = this.wanted ? this.mapped(this.wanted, model) : null;
          if (mapped) { config.model_reasoning_effort = mapped; if (object(profile)) { profile.model_reasoning_effort = mapped; } }
          if (this.label.config(config, this.shownName()) || mapped) { line = JSON.stringify(packet) + ending(line); }
        }
        if (original.method === "configRequirements/read" && this.newThreadDefaults(result)) { line = JSON.stringify(packet) + ending(line); }
        if (original.method === "permissionProfile/list" && this.label.list(result, this.shownName())) { line = JSON.stringify(packet) + ending(line); }
        // Either may show a profile of the person's own with a mode's name: it then comes off the open chats.
        if (original.method === "config/read" || original.method === "permissionProfile/list") { this.relabel(); }
        if (["thread/start", "thread/resume", "thread/fork"].includes(original.method) && object(result.thread) && typeof result.thread.id === "string") {
          if (original.ephemeral) { this.threads.delete(result.thread.id); this.excludedThreads.add(result.thread.id); }
          else {
            const started: ThreadState = { model: typeof result.model === "string" ? result.model : original.model, applied: typeof result.reasoningEffort === "string" ? result.reasoningEffort : undefined, ...(typeof result.reasoningEffort === "string" ? { effective: result.reasoningEffort } : {}), at: this.now() };
            this.observeCodexSettings(started, result);
            // A resume of a chat that shows a name keeps it, as any other report of it does.
            // A new chat started under a name shows the mode it runs, also an older one, and keeps it for its first turn.
            const run = original.method === "thread/start" ? original.run : undefined;
            if (run) {
              const mode = CODEX_MODE_NAMES[run];
              started.opened = [{ policy: mode.approvalPolicy, sandbox: mode.sandbox, reviewer: mode.reviewer }, { policy: started.policy ?? null, sandbox: started.sandbox ?? null, reviewer: started.reviewer ?? null }];
            }
            started.shown = run ?? this.threads.get(result.thread.id)?.shown;
            const source = original.source;
            if (original.foreign || (source && this.threads.get(source)?.foreign)) { started.foreign = true; }
            // A fork, or a resume answered with another id, stays as left out as the chat it continues.
            if (source && source !== result.thread.id) { this.inherit([source], result.thread.id); }
            started.blank = original.blank;
            if (original.effortPick) { this.manual.add(result.thread.id); }
            this.threads.set(result.thread.id, started); this.codexState();
            // Recorded before `apply()` runs, so no update loosens it.
            if (original.menuPick) { this.pickedInChat(started); }
            if (original.speedPick) { this.speedInChat(started, result.thread.id); }
            this.named(result.thread.id, started, { cwd: result.cwd, model: result.model, modelProvider: result.modelProvider, effort: result.reasoningEffort, serviceTier: result.serviceTier, approvalPolicy: result.approvalPolicy, approvalsReviewer: result.approvalsReviewer, sandboxPolicy: result.sandbox, activePermissionProfile: result.activePermissionProfile ?? null });
            if (started.shown) { result.activePermissionProfile = { id: started.shown, extends: null }; line = JSON.stringify(packet) + ending(line); }
          }
        }
        if (original.method === "model/list" && Array.isArray(result.data)) {
          for (const model of result.data) {
            // The model catalog names the tier that means Fast (observed: id "priority", name "Fast").
            if (object(model) && Array.isArray(model.serviceTiers)) { const tier = model.serviceTiers.find((item) => object(item) && typeof item.id === "string" && (item.id === "priority" || item.id === "fast" || String(item.name).trim().toLowerCase() === "fast")); if (object(tier) && typeof tier.id === "string") { this.fastTier = tier.id; } }
            if (object(model) && typeof model.model === "string" && Array.isArray(model.supportedReasoningEfforts)) {
              this.models.set(model.model, model.supportedReasoningEfforts.filter(object).map((entry) => entry.reasoningEffort).filter((level): level is string => typeof level === "string"));
            }
          }
          this.apply(); this.codexState();
        }
      }
    }
    if (this.provider === "claude" && firstInitialize && this.wanted && this.ready) {
      this.heldInitialize = line;
      // One cap for the whole hold, however many requests it takes: the vendor's own response is never kept longer.
      this.holdTimer = setTimeout(() => this.releaseInitialize(), INITIALIZE_HOLD_CAP_MS);
      this.holdTimer.unref?.();
      this.apply(); return;
    }
    this.client(line);
    if (this.provider === "claude" && packet.type === "result") { this.check(); }
    if ((original?.method === "initialize" && (this.provider !== "claude" || firstInitialize)) || original?.method === "thread/start" || original?.method === "thread/resume" || original?.method === "thread/fork") { this.apply(); }
  }
}

/** Where the vendor extension is installed. The binary is looked up there at every wrapper start, never remembered. */
export interface VendorLocation { extensionsRoot: string; id: string }
/** `target` is only the user's own executable, recorded as the launch setting's previous value; a vendor binary is never stored. */
export interface ProxyConfig { provider: Provider; target?: string; vendor?: VendorLocation; preferences: string; statusDirectory: string; modelsCache?: string }

/** Where each vendor keeps its native binary inside its extension folder, for one platform and architecture. */
export function vendorBinaryPath(provider: Provider, platform: NodeJS.Platform = process.platform, arch: string = process.arch): string {
  const exe = platform === "win32" ? ".exe" : "";
  if (provider === "claude") { return path.join("resources", "native-binary", "claude" + exe); }
  const system = platform === "win32" ? "windows" : platform === "darwin" ? "macos" : "linux";
  return path.join("bin", `${system}-${arch === "arm64" ? "aarch64" : "x86_64"}`, "codex" + exe);
}
const versionOf = (folder: string, id: string): { version: number[]; suffix: string } | undefined => {
  if (!folder.toLowerCase().startsWith(id.toLowerCase() + "-")) { return undefined; }
  const match = /^(\d+(?:\.\d+)*)(.*)$/.exec(folder.slice(id.length + 1));
  return match ? { version: match[1]!.split(".").map(Number), suffix: match[2]! } : undefined;
};
/**
 * The native binary of the newest installed vendor folder for this platform and architecture. A vendor update
 * replaces the folder, so this runs at every wrapper start. When the newest folder has no binary the expected path
 * is reported; an older folder is never used instead.
 */
export function resolveVendorBinary(provider: Provider, vendor: VendorLocation, platform: NodeJS.Platform = process.platform, arch: string = process.arch): { binary: string } | { error: string } {
  const label = provider === "claude" ? "Claude Code" : "Codex";
  let names: string[] = [];
  try { names = fs.readdirSync(vendor.extensionsRoot); } catch { /* Reported below. */ }
  let obsolete: Packet = {};
  try { const parsed: unknown = JSON.parse(fs.readFileSync(path.join(vendor.extensionsRoot, ".obsolete"), "utf8")); if (object(parsed)) { obsolete = parsed; } } catch { /* No extension is marked for removal. */ }
  // A platform-specific package is named for its target; a package without a target suffix serves every platform.
  const target = `-${platform}-${arch}`;
  const folders = names.flatMap((name) => { const parsed = versionOf(name, vendor.id); return parsed && !obsolete[name] && (parsed.suffix === "" || parsed.suffix === target) ? [{ name, version: parsed.version }] : []; });
  folders.sort((a, b) => { for (let index = 0; index < Math.max(a.version.length, b.version.length); index += 1) { const delta = (b.version[index] ?? 0) - (a.version[index] ?? 0); if (delta) { return delta; } } return 0; });
  const newest = folders[0];
  if (!newest) { return { error: `no ${label} extension for ${platform}-${arch} is installed in ${vendor.extensionsRoot}.` }; }
  const root = path.join(vendor.extensionsRoot, newest.name);
  const expected = path.join(root, vendorBinaryPath(provider, platform, arch));
  const isFile = (file: string): boolean => { try { return fs.statSync(file).isFile(); } catch { return false; } };
  if (isFile(expected)) { return { binary: expected }; }
  if (provider === "codex") {
    // A platform package holds one binary folder; its name is the vendor's to choose.
    let folderNames: string[] = [];
    try { folderNames = fs.readdirSync(path.join(root, "bin")); } catch { /* Reported below. */ }
    const found = folderNames.map((name) => path.join(root, "bin", name, path.basename(expected))).filter(isFile);
    if (found.length === 1) { return { binary: found[0]! }; }
  }
  return { error: `the ${label} native binary was not found at ${expected}.` };
}

/**
 * True when the Nexus-Hub extension that configured this wrapper is no longer installed in its editor, or the user
 * turned vendor changes off there ("Nexus-Hub: Undo vendor changes"). Only the editor API can reset the launch
 * setting that starts the wrapper, so an uninstall leaves it in place, and an undo can fail to reset it or reset it
 * in one editor profile only; from then on the wrapper changes nothing. The extension records its folder, its
 * launchers and the off state in `native-ui/wrapper-settings.json`. A wrapper that finds no record of itself keeps
 * working as before.
 */
export function extensionGone(configFile: string, hub: string): boolean {
  try {
    const state: unknown = JSON.parse(fs.readFileSync(path.join(hub, "native-ui", "wrapper-settings.json"), "utf8"));
    if (!object(state) || !object(state.editors)) { return false; }
    const fold = (value: string): string => process.platform === "win32" ? path.resolve(value).toLowerCase() : path.resolve(value);
    const directory = fold(path.dirname(configFile));
    for (const [root, editor] of Object.entries(state.editors)) {
      if (!object(editor) || !object(editor.settings)) { continue; }
      if (!Object.values(editor.settings).some((setting) => object(setting) && typeof setting.launcher === "string" && fold(path.dirname(setting.launcher)) === directory)) { continue; }
      if (editor.removed === true || (typeof editor.vendorChangesOff === "string" && editor.vendorChangesOff !== "")) { return true; }
      let obsolete: Packet = {};
      try { const parsed: unknown = JSON.parse(fs.readFileSync(path.join(root, ".obsolete"), "utf8")); if (object(parsed)) { obsolete = parsed; } } catch { /* No extension is marked for removal. */ }
      if (typeof editor.extensionPath === "string" && fs.existsSync(editor.extensionPath) && !(fold(path.dirname(editor.extensionPath)) === fold(root) && obsolete[path.basename(editor.extensionPath)])) { return false; }
      let names: string[] = [];
      try { names = fs.readdirSync(root); } catch { /* A missing extensions folder holds no extension. */ }
      return !names.some((name) => name.toLowerCase().startsWith("nexus-hub.nexus-hub-settings-") && !obsolete[name]);
    }
  } catch { /* No record: the wrapper keeps working as configured. */ }
  return false;
}

/**
 * Split a byte stream into protocol lines without changing a byte. Each line keeps its own ending (`\n` or `\r\n`),
 * the last bytes are delivered as they are when the stream ends without one, and a line that is not valid UTF-8
 * goes to `onBytes` so it is never decoded and re-encoded.
 */
export function relayLines(source: NodeJS.ReadableStream, onLine: (line: string) => void, onBytes: (bytes: Buffer) => void, onEnd: () => void): void {
  let rest: Buffer = Buffer.alloc(0);
  const deliver = (bytes: Buffer): void => {
    const text = bytes.toString("utf8");
    if (Buffer.from(text, "utf8").equals(bytes)) { onLine(text); } else { onBytes(bytes); }
  };
  source.on("data", (chunk: Buffer | string) => {
    rest = Buffer.concat([rest, typeof chunk === "string" ? Buffer.from(chunk, "utf8") : chunk]);
    for (let end = rest.indexOf(0x0a); end >= 0; end = rest.indexOf(0x0a)) { deliver(rest.subarray(0, end + 1)); rest = rest.subarray(end + 1); }
  });
  let ended = false;
  const finish = (): void => { if (ended) { return; } ended = true; if (rest.length) { deliver(rest); rest = Buffer.alloc(0); } onEnd(); };
  source.on("end", finish); source.on("close", finish);
}

/** The Fast value and revision the extension host keeps in the session defaults file; null when none is set. */
export function readFastDefault(file: string): { value: boolean; revision: string } | null {
  try {
    const data: unknown = JSON.parse(readRegularFileSync(file, { maxBytes: 16384, refuseSymlink: true, refusal: "The session defaults file is redirected or too large." }));
    return object(data) && typeof data.fastMode === "boolean" ? { value: data.fastMode, revision: typeof data.fastRevision === "string" ? data.fastRevision.slice(0, 80) : "" } : null;
  } catch { return null; }
}
const approvalWord = (value: unknown): value is string => typeof value === "string" && /^[A-Za-z-]{1,40}$/.test(value);
/** The approval values the extension host derived from the engine after a person chose a mode; null when absent or malformed. */
export function readApprovalTargets(file: string): ApprovalDesired | null {
  try {
    const data: unknown = JSON.parse(readRegularFileSync(file, { maxBytes: 4096, refuseSymlink: true, refusal: "The approval targets file is redirected or too large." }));
    if (!object(data) || typeof data.revision !== "string" || data.revision.length > 80) { return null; }
    const codex: CodexTarget | undefined = object(data.codex) && approvalWord(data.codex.approvalPolicy) && approvalWord(data.codex.sandbox) ? { approvalPolicy: data.codex.approvalPolicy, sandbox: data.codex.sandbox, ...(data.codex.reviewer === "user" || data.codex.reviewer === "auto_review" ? { reviewer: data.codex.reviewer } : {}) } : undefined;
    const claude = approvalWord(data.claude) ? data.claude : undefined;
    return claude || codex ? { revision: data.revision, ...(claude ? { claude } : {}), ...(codex ? { codex } : {}) } : null;
  } catch { return null; }
}
export const APPROVAL_TARGETS_FILE = "live-approvals.json";
const SESSION_DEFAULTS_NAME = ["session", "defaults.json"].join("-");

/**
 * The effort a settings file pins for a Claude Code chat through `env.CLAUDE_CODE_EFFORT_LEVEL`, or null. Read from the
 * highest layer that sets it (project local, project, user); a file that cannot be read or parsed pins nothing.
 */
export function settingsEffortPin(env: NodeJS.ProcessEnv, cwd: string, home: string = os.homedir()): string | null {
  const configured = env.CLAUDE_CONFIG_DIR?.trim();
  const user = path.join(configured && path.isAbsolute(configured) ? configured : path.join(home, ".claude"), "settings.json");
  for (const file of [path.join(cwd, ".claude", "settings.local.json"), path.join(cwd, ".claude", "settings.json"), user]) {
    try {
      const data: unknown = JSON.parse(readRegularFileSync(file, { maxBytes: 1_000_000, refusal: "The Claude settings file is too large." }));
      const value = object(data) && object(data.env) ? data.env.CLAUDE_CODE_EFFORT_LEVEL : undefined;
      if (typeof value === "string" && value.trim()) { return value.trim().slice(0, 20); }
    } catch { /* No such layer. */ }
  }
  return null;
}

/** The chat id of `--resume <id>` (or `-r`, or `--resume=<id>`) in a Claude Code launch, or null. */
export function resumedChat(args: readonly string[]): string | null {
  const at = args.findIndex((arg) => arg === "--resume" || arg === "-r" || arg.startsWith("--resume="));
  if (at < 0) { return null; }
  const id = args[at]!.startsWith("--resume=") ? args[at]!.slice("--resume=".length) : args[at + 1];
  return id && CHAT_ID.test(id) ? id : null;
}

/** What Claude Code (2.1.358) sets on a process that is no chat (a settings read, a sign-in) or that it starts before anyone opened the chat. */
const NOT_AN_OPENED_CHAT = ["CLAUDE_CODE_CONFIG_PROBE", "CLAUDE_CODE_HOST_STARTED_TO_SIGN_IN", "CLAUDE_CODE_HOST_STARTED_AHEAD"];
/** True when a Claude Code launch is a new chat a person opened: `/fast` prints a line and saves the chat, so nothing else may get it. */
export function startsNewChat(args: readonly string[], env: NodeJS.ProcessEnv): boolean {
  return !args.some((arg) => ["--resume", "-r", "--continue", "-c", "--no-session-persistence"].includes(arg) || arg.startsWith("--resume=")) && !NOT_AN_OPENED_CHAT.some((name) => env[name]);
}

/** With `passThrough`, the native client receives its original arguments and both streams are piped unchanged. */
export function runProxy(config: ProxyConfig, originalArgs: string[], passThrough = false): void {
  let args = [...originalArgs];
  let target: string | undefined;
  // Claude Code passes its bundled binary as the first argument; otherwise the user's own executable, or the newest vendor folder.
  if (config.provider === "claude" && args[0] && path.isAbsolute(args[0])) { target = args.shift()!; }
  else if (config.target) { target = config.target; }
  else if (config.vendor) {
    const resolved = resolveVendorBinary(config.provider, config.vendor);
    if ("error" in resolved) { process.stderr.write(`Nexus live effort: ${resolved.error}\n`); process.exitCode = 1; return; }
    target = resolved.binary;
  }
  if (!target) { process.stderr.write("Nexus live effort: invalid local bridge configuration.\n"); process.exitCode = 1; return; }
  const env = { ...process.env }; delete env.ELECTRON_RUN_AS_NODE;
  const clientPid = Number(env.NEXUS_EFFORT_CLIENT_PID); delete env.NEXUS_EFFORT_CLIENT_PID;
  let privateSettings: string | undefined;
  let claudePin: string | null = null;
  const grants = new GrantReader(controlDirectory(path.dirname(config.statusDirectory)), clientPid);
  const resumed = config.provider === "claude" ? resumedChat(args) : null;
  if (!passThrough && config.provider === "claude" && args.includes("stream-json")) {
    try {
      const preference = readEffortPreference(config.preferences);
      let fastMode: boolean | undefined;
      // Fast off is a stricter value and always passes; Fast on passes only with a grant a person confirmed (a plain file is not enough).
      const fileFast = readFastDefault(path.join(path.dirname(config.preferences), SESSION_DEFAULTS_NAME));
      const launch = fileFast?.value ? grants.refresh() : undefined;
      if (fileFast && (!fileFast.value || (launch?.fast && !(resumed && launch.except.fast.includes(resumed))))) { fastMode = fileFast.value; }
      const processPin = (env.CLAUDE_CODE_EFFORT_LEVEL ?? "").trim() || null;
      let blanked = false;
      if (preference || fastMode !== undefined) {
        if (preference) { env.CLAUDE_CODE_EFFORT_LEVEL = ""; }
        const launched = claudeLaunchArgs(args, (content) => {
          privateSettings = fs.mkdtempSync(path.join(path.dirname(config.preferences), "live-effort-settings-"));
          const file = path.join(privateSettings, "settings.json"); fs.writeFileSync(file, content, { flag: "wx", mode: 0o600 }); return file;
        }, fastMode, !!preference);
        blanked = !!preference && launched.join("\n") !== args.join("\n");
        args = launched;
      }
      // A pin that the launch did not blank wins over every live change; the relay says so instead of claiming it applied.
      claudePin = blanked ? null : settingsEffortPin(env, process.cwd()) ?? (preference ? null : processPin);
    } catch { /* With no shared preference the original native environment is preserved. */ }
  }
  const child = startNativeStream(target, args, env);
  const cleanup = (): void => { if (privateSettings) { try { fs.unlinkSync(path.join(privateSettings, "settings.json")); fs.rmdirSync(privateSettings); } catch { /* Preserve any unexpected added contents. */ } } };
  child.once("exit", cleanup); child.once("error", cleanup);
  child.stderr.pipe(process.stderr);
  const streamed = !passThrough && (config.provider === "codex" ? args.includes("app-server") : args.includes("stream-json"));
  if (!streamed) { process.stdin.pipe(child.stdin); child.stdout.pipe(process.stdout); }
  else {
    try { fs.mkdirSync(config.statusDirectory, { recursive: true }); } catch { /* Telemetry must not prevent native stream forwarding. */ }
    const statusFile = path.join(config.statusDirectory, `${process.pid}-${randomUUID()}.json`);
    const startedAt = Date.now();
    let status = "", retries = 0, statusTimer: ReturnType<typeof setTimeout> | undefined;
    const publishStatus = (): void => {
      statusTimer = undefined;
      try { fs.writeFileSync(statusFile + ".tmp", status); fs.renameSync(statusFile + ".tmp", statusFile); }
      catch {
        // Windows readers can briefly lock the destination during an atomic replace.
        if (retries-- > 0) { statusTimer = setTimeout(publishStatus, 25); statusTimer.unref(); }
      }
    };
    const protocol = new EffortProtocol(config.provider, (line) => child.stdin.write(line), (line) => process.stdout.write(line), (state) => {
      status = JSON.stringify({ ...state, relay: RELAY_GENERATION, pid: process.pid, childPid: child.pid, clientPid: Number.isInteger(clientPid) && clientPid > 0 ? clientPid : undefined, startedAt, updatedAt: Date.now() }); retries = 40;
      clearTimeout(statusTimer); publishStatus();
    }, Date.now, {
      tightened: (field) => { if (field === "fast") { grants.forgetFast(); } else { grants.forgetApproval(field); } },
      picked: (pick) => recordPick(config.statusDirectory, config.provider, pick),
    });
    protocol.setClaudePin(claudePin);
    protocol.setResumed(resumed);
    protocol.setNewChat(config.provider === "claude" && startsNewChat(args, env));
    try {
      if (config.modelsCache) {
        const data: unknown = JSON.parse(readRegularFileSync(config.modelsCache, { maxBytes: 4_000_000, refusal: "The model metadata is unavailable or too large." })); const models = new Map<string, string[]>();
        if (object(data) && Array.isArray(data.models)) {
          for (const model of data.models) { if (object(model) && typeof model.slug === "string" && Array.isArray(model.supported_reasoning_levels)) { models.set(model.slug, model.supported_reasoning_levels.filter(object).map((entry) => entry.effort).filter((level): level is string => typeof level === "string")); } }
        }
        protocol.setModels(undefined, models);
      }
    } catch { /* Missing model metadata uses the compatible effort scale. */ }
    const reread = (): void => {
      const preference = readEffortPreference(config.preferences);
      protocol.setEffort(preference?.value ?? null, preference?.revision);
    };
    const eventFile = path.join(path.dirname(config.preferences), "effort-apply.json");
    const sessionFile = path.join(path.dirname(config.preferences), SESSION_DEFAULTS_NAME), approvalFile = path.join(path.dirname(config.preferences), APPROVAL_TARGETS_FILE);
    // Fast and approvals: the plain files say what Nexus wants; only a verified grant lets a looser value through.
    const syncLive = (): void => {
      const granted: Granted = grants.refresh();
      const fast = readFastDefault(sessionFile);
      protocol.setFast(fast?.value ?? null, granted.fast, fast?.revision ?? "", granted.except.fast, granted.since.fast);
      protocol.setApproval(readApprovalTargets(approvalFile), { claude: granted.claude, codex: granted.codex }, granted.except, granted.since);
    };
    reread(); syncLive();
    const poller = setInterval(() => protocol.poll(), 15000); poller.unref();
    const liveTimer = setInterval(syncLive, 500); liveTimer.unref();
    // A published choice is picked up sooner than the poll, which stays for the grant and for a watch that fails.
    fs.watchFile(approvalFile, { interval: 150, persistent: false }, syncLive);
    child.once("exit", () => { clearInterval(poller); clearInterval(liveTimer); });
    for (const file of [config.preferences, eventFile]) { fs.watchFile(file, { interval: 250, persistent: false }, reread); }
    relayLines(process.stdin, (line) => protocol.fromClient(line), (bytes) => child.stdin.write(bytes), () => { fs.unwatchFile(config.preferences, reread); fs.unwatchFile(eventFile, reread); fs.unwatchFile(approvalFile, syncLive); child.stdin.end(); });
    relayLines(child.stdout, (line) => protocol.fromNative(line), (bytes) => process.stdout.write(bytes), () => undefined);
    child.once("exit", () => {
      fs.unwatchFile(config.preferences, reread); fs.unwatchFile(eventFile, reread); fs.unwatchFile(approvalFile, syncLive); clearTimeout(statusTimer);
      for (const file of [statusFile, statusFile + ".tmp"]) { try { fs.unlinkSync(file); } catch { /* Only this process's unique status files are removed. */ } }
    });
  }
  child.stdin.on("error", () => undefined);
  child.once("error", () => { process.stderr.write("Nexus live effort: the configured native client could not start.\n"); process.exitCode = 1; process.stdin.destroy(); });
  child.once("exit", (code) => { process.exitCode = code ?? 1; process.stdin.destroy(); });
}

if (require.main === module) {
  try {
    const config: ProxyConfig = JSON.parse(fs.readFileSync(process.argv[2]!, "utf8"));
    const absolute = (value: unknown): boolean => typeof value === "string" && path.isAbsolute(value);
    const vendor: unknown = config.vendor;
    if (!["claude", "codex"].includes(config.provider) || !absolute(config.preferences) || !absolute(config.statusDirectory)) { throw new Error("Invalid bridge configuration"); }
    if (config.target !== undefined && !absolute(config.target)) { throw new Error("Invalid bridge configuration"); }
    if (vendor !== undefined && !(object(vendor) && absolute(vendor.extensionsRoot) && typeof vendor.id === "string" && /^[\w.-]+$/.test(vendor.id))) { throw new Error("Invalid bridge configuration"); }
    if (config.target === undefined && vendor === undefined) { throw new Error("Invalid bridge configuration"); }
    runProxy(config, process.argv.slice(3), extensionGone(process.argv[2]!, path.dirname(config.preferences)));
  } catch { process.stderr.write("Nexus live effort: invalid local bridge configuration.\n"); process.exitCode = 1; }
}
