import { readRegularFileSync } from "./safeRead";
import { startNativeStream } from "./nativeStreamProcess";
import { randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";

export const EFFORTS = ["low", "medium", "high", "xhigh", "max", "ultra"] as const;
export type Effort = typeof EFFORTS[number];
type Packet = Record<string, unknown>;
export type Provider = "claude" | "codex";
const object = (value: unknown): value is Packet => !!value && typeof value === "object" && !Array.isArray(value);
export const effort = (value: unknown): value is Effort => typeof value === "string" && (EFFORTS as readonly string[]).includes(value);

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
/**
 * Everything the wrapper may change. Every other line, in both directions, passes through byte-identical, with its
 * own line ending; `test/wrapperContract.test.ts` holds the wrapper to this list.
 */
export const WRAPPER_CONTRACT = {
  codex: {
    /** Client requests whose one named field is set to the shared effort. */
    rewrittenRequests: { "thread/start": "params.config.model_reasoning_effort", "thread/resume": "params.config.model_reasoning_effort", "thread/fork": "params.config.model_reasoning_effort" },
    /** Server responses whose named fields are set, so new conversations start from the shared effort. */
    rewrittenResponses: { "config/read": ["result.config.model_reasoning_effort", "result.config.profiles.<active>.model_reasoning_effort"] },
    /** Requests the wrapper sends itself; their responses are consumed and never reach the client. */
    injectedRequests: ["thread/settings/update"],
  },
  claude: {
    /** Changed once, at launch, through the documented `--settings` flag. */
    launchSettings: ["env.CLAUDE_CODE_EFFORT_LEVEL", "fastMode"],
    /** `get_settings` is also sent as a read-only check after a turn result and at most once a minute while idle. */
    injectedRequests: ["apply_flag_settings", "get_settings"],
    /** The first `initialize` response is delayed, never altered, until the effort is read back or the cap passes. */
    heldResponses: ["initialize"],
  },
} as const;
/** The longest the first Claude `initialize` response is held, in total, before it is released untouched. */
export const INITIALIZE_HOLD_CAP_MS = 6000;
/** Codex app-server versions whose protocol the wrapper knows. Another major version passes through unchanged. */
export const KNOWN_CODEX_MAJORS: readonly number[] = [0];

/**
 * Null when the `initialize` response is the protocol the wrapper knows; otherwise why not. Codex's documented
 * response carries a `userAgent` with the server version; Claude Code answers with a `control_response`.
 */
export function unknownProtocol(provider: Provider, packet: Packet): string | null {
  if (provider === "claude") {
    const response = object(packet.response) ? packet.response : undefined;
    return packet.type === "control_response" && response && (response.subtype === "success" || response.subtype === "error") ? null : "its initialize response is not a control_response";
  }
  if (packet.error !== undefined) { return null; }
  const agent = object(packet.result) ? packet.result.userAgent : undefined;
  if (typeof agent !== "string") { return "its initialize response has no userAgent"; }
  const version = /(\d+)\.\d+\.\d+/.exec(agent);
  if (!version) { return `its userAgent states no version (${agent.slice(0, 80)})`; }
  return KNOWN_CODEX_MAJORS.includes(Number(version[1])) ? null : `app-server ${version[0]} is newer than the versions Nexus-Hub knows`;
}
const ending = (line: string): string => /\r?\n$/.exec(line)?.[0] ?? "";

interface Pending { revision?: string; type: "claude-apply" | "claude-read" | "claude-check" | "codex-apply"; wanted: Effort | null; mapped: string | null; thread?: string }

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
  private readonly requests = new Map<string | number, { method: string; model?: string; ephemeral?: boolean }>();
  private readonly threads = new Map<string, { model?: string; applied?: string; effective?: string; acked?: string; stale?: boolean; at?: number }>();
  /** The one Claude Code session behind this process. */
  private claude = { key: "session", effective: null as string | null, acked: false, manual: false, stale: false, at: 0, applied: false };
  /** An apply that arrived while a read-only check held the busy flag; it runs when the check ends. */
  private applyDeferred = false;
  private lastCheck = 0;
  private lastTraffic = 0;
  private readonly excludedThreads = new Set<string>();
  private readonly models = new Map<string, string[]>();
  private claudeBusy = false;
  private fallbackModel: string | undefined;
  private heldInitialize: string | undefined;
  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  /** Set when the vendor speaks a protocol the wrapper does not know: from then on nothing is read, changed or sent. */
  private unknown: string | undefined;

  constructor(private readonly provider: Provider, private readonly native: (line: string) => void, private readonly client: (line: string) => void, private readonly emitState: (state: LiveState) => void, private readonly now: () => number = Date.now) {}

  /** Adds the per-session entries to every state the relay publishes. */
  private report(state: LiveState): void { this.emitState({ ...state, ...this.snapshot() }); }
  private snapshot(): { entries?: Record<string, SessionEntry>; truncated?: boolean } {
    const all: [string, SessionEntry][] = [];
    if (this.provider === "claude") {
      if (this.ready) { all.push([this.claude.key, { requested: this.wanted, acknowledged: this.claude.acked, effective: this.claude.effective, manual: this.claude.manual, stale: this.claude.stale, at: this.claude.at }]); }
    } else {
      for (const [id, thread] of this.threads) {
        const mapped = this.wanted ? this.mapped(this.wanted, thread.model) : null;
        all.push([entryKey(id), { requested: this.wanted, acknowledged: mapped !== null && thread.acked === mapped, effective: thread.effective ?? thread.applied ?? null, manual: this.manual.has(id), stale: !!thread.stale, at: thread.at ?? 0 }]);
      }
    }
    if (!all.length) { return {}; }
    all.sort((a, b) => b[1].at - a[1].at);
    const kept = all.slice(0, MAX_SESSION_ENTRIES);
    return { entries: Object.fromEntries(kept), ...(all.length > kept.length ? { truncated: true } : {}) };
  }
  private publishClaude(): void { this.report({ provider: "claude", requested: this.wanted, applied: this.claude.applied, mapped: this.wanted ? this.mapped(this.wanted) : null, sessions: Number(this.ready) }); }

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
    this.manual.clear();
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
    const timer = setTimeout(() => {
      if (!this.pending.delete(id)) { return; }
      this.timers.delete(id); this.claudeBusy = false; this.releaseInitialize();
      if (request.type === "claude-check") { this.claude.stale = true; this.publishClaude(); this.resumeApply(); return; }
      const thread = request.thread ? this.threads.get(request.thread) : undefined;
      if (thread) { thread.stale = true; }
      this.report({ provider: this.provider, requested: this.wanted, applied: false, mapped: request.mapped, sessions: this.provider === "claude" ? 1 : this.threads.size, error: "The native client did not acknowledge the live effort update." });
      if (this.superseded(request)) { this.apply(); }
    }, 5000);
    timer.unref?.(); this.timers.set(id, timer);
    const packet = this.provider === "claude"
      ? { type: "control_request", request_id: id, request: request.type === "claude-read" || request.type === "claude-check" ? { subtype: "get_settings" } : { subtype: "apply_flag_settings", settings: { effortLevel: request.mapped, ultracode: request.wanted === "ultra" } } }
      : { jsonrpc: "2.0", id, method: "thread/settings/update", params: { threadId: request.thread, effort: request.mapped } };
    this.native(JSON.stringify(packet) + "\n");
  }
  private apply(): void {
    if (!this.ready || !this.wanted || this.unknown) { return; }
    if (this.provider === "claude") {
      const mapped = this.mapped(this.wanted);
      if (this.claude.manual) { return; }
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
  /** A pick made inside a session, seen on the way to the native process. Nothing is changed or answered. */
  private observeClient(method: unknown, request: unknown): void {
    if (!object(request)) { return; }
    if (this.provider === "claude" && method === "apply_flag_settings" && object(request.settings) && typeof request.settings.effortLevel === "string") {
      const mapped = this.wanted ? this.mapped(this.wanted) : null;
      this.claude.effective = request.settings.effortLevel; this.claude.at = this.now(); this.claude.stale = false;
      if (this.wanted && request.settings.effortLevel !== mapped) { this.claude.manual = true; }
      this.publishClaude();
    }
    // The documented source of a Codex thread's effort is the `effort` its client sends on its own `turn/start`, or the
    // reasoning effort of its collaboration mode. `fromClient` reads both as the user's choice, so this records both.
    if (this.provider === "codex" && method === "turn/start" && typeof request.threadId === "string") {
      const thread = this.threads.get(request.threadId);
      const mode = object(request.collaborationMode) && object(request.collaborationMode.settings) ? request.collaborationMode.settings : undefined;
      const chosen = typeof request.effort === "string" ? request.effort : mode?.reasoning_effort;
      const model = typeof request.model === "string" ? request.model : mode && typeof mode.model === "string" ? mode.model : thread?.model;
      if (thread && typeof chosen === "string") { thread.effective = chosen; thread.at = this.now(); if (this.wanted && chosen !== this.mapped(this.wanted, model)) { this.manual.add(request.threadId); } this.codexState(); }
    }
  }
  private recordClaudeEffective(response: Packet, mapped: string | null): void {
    const settings = object(response.response) && object(response.response.applied) ? response.response.applied : {};
    if (typeof settings.effort !== "string") { return; }
    this.claude.effective = settings.effort; this.claude.stale = false; this.claude.at = this.now();
    if (!this.wanted || settings.effort === mapped) { this.claude.manual = this.claude.manual && settings.effort !== mapped; }
    else if (this.claude.acked) { this.claude.manual = true; }
  }
  private resumeApply(): void { if (this.applyDeferred) { this.applyDeferred = false; this.apply(); } }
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
    const request = this.provider === "claude" ? packet.request : packet.params;
    const method = this.provider === "claude" ? object(request) ? request.subtype : undefined : packet.method;
    const id = this.provider === "claude" ? packet.request_id : packet.id;
    if ((typeof id === "string" || typeof id === "number") && typeof method === "string") {
      if (["initialize", "thread/start", "thread/resume", "thread/fork", "config/read", "model/list"].includes(method)) { this.requests.set(id, { method, model: object(request) && typeof request.model === "string" ? request.model : undefined, ephemeral: object(request) && request.ephemeral === true }); }
    }
    this.observeClient(method, request);
    if (!this.wanted || !object(request)) { this.native(line); return; }
    if (request.ephemeral === true || (typeof request.threadId === "string" && this.excludedThreads.has(request.threadId))) { this.native(line); return; }
    const mode = object(request.collaborationMode) && object(request.collaborationMode.settings) ? request.collaborationMode.settings : undefined;
    const selected = typeof request.model === "string" ? request.model : mode && typeof mode.model === "string" ? mode.model : typeof request.threadId === "string" ? this.threads.get(request.threadId)?.model : undefined;
    const mapped = this.mapped(this.wanted, selected);
    if (!mapped) { this.native(line); return; }
    let changed = false;
    // Native picker changes are session choices. Never rewrite their settings or turns.
    if (this.provider === "codex") {
      if (method === "thread/start" || method === "thread/resume" || method === "thread/fork") {
        request.config = { ...(object(request.config) ? request.config : {}), model_reasoning_effort: mapped }; changed = true;
      } else if ((method === "thread/settings/update" || method === "turn/start") && typeof request.threadId === "string") {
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
    if (this.provider === "claude" && packet.type === "system" && packet.subtype === "init" && typeof packet.session_id === "string") { this.claude.key = entryKey(packet.session_id); }
    const response = this.provider === "claude" && object(packet.response) ? packet.response : packet;
    const id = this.provider === "claude" ? response.request_id : packet.id;
    const own = typeof id === "string" ? this.pending.get(id) : undefined;
    if (own && typeof id === "string") {
      this.pending.delete(id);
      clearTimeout(this.timers.get(id)); this.timers.delete(id);
      if (response.error || response.subtype === "error") {
        this.claudeBusy = false;
        if (own.type === "claude-check") { this.claude.stale = true; this.publishClaude(); this.resumeApply(); return; }
        const failedThread = own.thread ? this.threads.get(own.thread) : undefined;
        if (failedThread) { failedThread.stale = true; }
        this.report({ provider: this.provider, requested: this.wanted, applied: false, mapped: own.mapped, error: "The native client refused a live effort update." });
        this.releaseInitialize();
        if (this.superseded(own)) { this.apply(); }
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
        if (!this.superseded(own)) { this.report({ provider: this.provider, requested: this.wanted, mapped: own.mapped, applied, sessions: 1, ...applied ? {} : { error: "The native effort did not match the saved preference." } }); this.releaseInitialize(); }
        else { this.apply(); }
      } else {
        const acked = own.thread ? this.threads.get(own.thread) : undefined;
        if (acked) { acked.acked = own.mapped ?? undefined; acked.stale = false; acked.at = this.now(); }
        this.codexState();
        if (this.superseded(own)) { this.apply(); }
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
        this.threads.set(packet.params.threadId, { ...previous, model: typeof settings.model === "string" ? settings.model : previous?.model, applied: typeof settings.effort === "string" ? settings.effort : undefined, ...(typeof settings.effort === "string" ? { effective: settings.effort } : {}), stale: false, at: this.now() });
        this.codexState();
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
      this.requests.delete(id);
      if (original.method === "initialize" && !response.error && response.subtype !== "error") { this.ready = true; }
      if (this.provider === "codex" && object(packet.result)) {
        const result = packet.result;
        if (original.method === "config/read" && object(result.config)) {
          const config = result.config;
          const profile = typeof config.profile === "string" && object(config.profiles) && object(config.profiles[config.profile]) ? config.profiles[config.profile] : undefined;
          const model = object(profile) && typeof profile.model === "string" ? profile.model : typeof config.model === "string" ? config.model : undefined;
          this.fallbackModel = model;
          const mapped = this.wanted ? this.mapped(this.wanted, model) : null;
          if (mapped) { config.model_reasoning_effort = mapped; if (object(profile)) { profile.model_reasoning_effort = mapped; } line = JSON.stringify(packet) + ending(line); }
        }
        if (["thread/start", "thread/resume", "thread/fork"].includes(original.method) && object(result.thread) && typeof result.thread.id === "string") {
          if (original.ephemeral) { this.threads.delete(result.thread.id); this.excludedThreads.add(result.thread.id); }
          else { this.threads.set(result.thread.id, { model: typeof result.model === "string" ? result.model : original.model, applied: typeof result.reasoningEffort === "string" ? result.reasoningEffort : undefined, ...(typeof result.reasoningEffort === "string" ? { effective: result.reasoningEffort } : {}), at: this.now() }); this.codexState(); }
        }
        if (original.method === "model/list" && Array.isArray(result.data)) {
          for (const model of result.data) {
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
  if (!passThrough && config.provider === "claude" && args.includes("stream-json")) {
    try {
      const preference = readEffortPreference(config.preferences);
      let fastMode: boolean | undefined;
      try { const value: unknown = JSON.parse(fs.readFileSync(path.join(path.dirname(config.preferences), "session-defaults.json"), "utf8")); if (object(value) && typeof value.fastMode === "boolean") { fastMode = value.fastMode; } } catch { /* Unset speed preserves native launch settings. */ }
      if (preference || fastMode !== undefined) {
        if (preference) { env.CLAUDE_CODE_EFFORT_LEVEL = ""; }
        args = claudeLaunchArgs(args, (content) => {
          privateSettings = fs.mkdtempSync(path.join(path.dirname(config.preferences), "live-effort-settings-"));
          const file = path.join(privateSettings, "settings.json"); fs.writeFileSync(file, content, { flag: "wx", mode: 0o600 }); return file;
        }, fastMode, !!preference);
      }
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
      status = JSON.stringify({ ...state, pid: process.pid, childPid: child.pid, clientPid: Number.isInteger(clientPid) && clientPid > 0 ? clientPid : undefined, startedAt, updatedAt: Date.now() }); retries = 40;
      clearTimeout(statusTimer); publishStatus();
    });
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
    reread();
    const poller = setInterval(() => protocol.poll(), 15000); poller.unref();
    child.once("exit", () => clearInterval(poller));
    for (const file of [config.preferences, eventFile]) { fs.watchFile(file, { interval: 250, persistent: false }, reread); }
    relayLines(process.stdin, (line) => protocol.fromClient(line), (bytes) => child.stdin.write(bytes), () => { fs.unwatchFile(config.preferences, reread); fs.unwatchFile(eventFile, reread); child.stdin.end(); });
    relayLines(child.stdout, (line) => protocol.fromNative(line), (bytes) => process.stdout.write(bytes), () => undefined);
    child.once("exit", () => {
      fs.unwatchFile(config.preferences, reread); fs.unwatchFile(eventFile, reread); clearTimeout(statusTimer);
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
