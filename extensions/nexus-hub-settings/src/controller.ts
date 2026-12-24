import { randomBytes } from "node:crypto";
import type { AlertProvider, UsageAlerts } from "./usageAlerts";
import { ActionOutcome, ActionSpec, BridgeError, EditorState } from "./cliBridge";
import {
  EditorLayers,
  EditorWriteError,
  RestoreReport,
  applyEditorWrites,
  inspectKey,
  precheckEditorWrites,
  restoreEditorWrites,
} from "./editorWrites";
import type { GrantSpec, LiveControl, LiveEffortSummary } from "./liveEffort";
import { CLAUDE_MODE_RANK, CODEX_POLICY_RANK, CODEX_SANDBOX_RANK, codexGrantValue } from "./liveEffortProxy";
import type { UiEffortSummary } from "./vendorUi";
import type { FeatureStates } from "./featureState";
import type { SessionDefaults } from "./sessionDefaults";
import { Incoming } from "./messages";
import { ActionDoc, ActionResult, EditorRestore, EditorWrite, ExplainData, ShowRecord, ShowReport } from "./types";
import {
  ConfirmView,
  ErrorCard,
  Notice,
  VSCODE_AUTO_APPROVE_WARNING,
  ViewModel,
  buildModel,
  emptyModel,
  errorModel,
  isAllowedSource,
  summarizePreferences,
  effortApplicationIssues,
  attentionReport,
  approvalsConfirmText,
  approvalsConfirmView,
  FAST_RATINGS,
  editorStateFor,
  appliedLine,
  outcomeText,
  type HostOutcome,
  approvalRows,
  approvalTargets,
  appliedHosts,
  liveFieldLines,
  waitingForConfirmation,
  ownAgentView,
  type VendorMaps,
  tabNotesFor,
  capabilitiesFor,
  featureLines,
  effortEffectLines,
  fastModeReason,
  fastView,
  restartReasons,
  type ApprovalValue,
} from "./viewModel";
import { ownAgent, type AgentOptions, type OwnAgent } from "./agents";

/**
 * The panel's brain, independent of any webview. It asks the engine for the truth
 * (`show`, `explain`), asks it to plan each change (`--dry-run`), checks every VS Code
 * key before the engine writes a file, asks a person to confirm anything that lowers a
 * safety barrier, then writes, records, and re-reads. Operations are serialized.
 */

export interface BridgeLike {
  show(project?: string, editorState?: EditorState): Promise<ShowReport>;
  explain(control: string, project?: string): Promise<ExplainData>;
  action(spec: ActionSpec): Promise<ActionOutcome>;
  recordEditorWrite(payload: { write: string; previous: { present: boolean; value?: unknown }; new: unknown; removed?: boolean; profile?: string }): Promise<void>;
  describe(args?: string[]): string;
}

export interface ConfirmRequest {
  message: string;
  detail: string;
  confirmLabel: string;
  /** Compact structured form of the same question, drawn in the panel when it is open. */
  panel?: Omit<ConfirmView, "id">;
}

export interface UiLike {
  openCodex?(): Promise<void>;
  confirm(request: ConfirmRequest): Promise<boolean>;
  openExternal(url: string): Promise<boolean>;
}

export interface ControllerDeps {
  bridge: BridgeLike;
  ui: UiLike;
  inspect?: (key: string) => EditorLayers;
  /** True while the panel is visible and can show the approvals confirmation itself. */
  panelConfirm?: () => boolean;
  isTrusted: () => boolean;
  project: () => string | undefined;
  profile: () => string;
  platform: string;
  codexAvailable?: () => boolean;
  /** The controls the agents in this editor take; `offers` names the modes the engine can write for the editor's own agent. */
  agents?: (offers: (editor: OwnAgent) => readonly ApprovalValue[]) => AgentOptions;
  liveEffort?: () => Promise<LiveEffortSummary | undefined>;
  /** The extension host's grant signer and approval-target publisher; absent where no relay is installed. */
  liveControl?: () => LiveControl | undefined;
  /** The engine's own posture-to-vendor tables, read from its catalog. */
  vendorMaps?: () => VendorMaps;
  uiEffort?: () => UiEffortSummary | undefined;
  applyAll?: () => Promise<void>;
  upgrade?: () => Promise<void>;
  restartExtension?: (provider: "claude" | "codex") => Promise<void>;
  hubVersion?: () => string;
  sessionDefaults?: () => SessionDefaults;
  usageAlerts?: () => UsageAlerts;
  usageAlertProviders?: () => AlertProvider[];
  /** The feature states for the running build; called after the relay and adapter summaries are read. */
  /** Which Nexus tab buttons show right now (the context keys the last probe set). */
  tabButtons?: () => { codex: boolean; antigravity: boolean };
  features?: (context: { show: ShowRecord[]; liveEffort?: LiveEffortSummary; uiEffort?: UiEffortSummary }) => Promise<FeatureStates>;
  /** The editor product name (`vscode.env.appName`), for the one line about editors without a vendor setting. */
  editorAppName?: () => string;
  /** The editor's URI scheme (`vscode.env.uriScheme`): it still names the editor when the product name is rebranded. */
  editorScheme?: () => string;
  setUsageAlert?: (provider: AlertProvider | "all", enabled: boolean) => Promise<void>;
  setFastMode?: (value: boolean) => Promise<void>;
  setCodexTabs?: (value: boolean) => Promise<void>;
  syncEditorEffort?: (records: ShowRecord[]) => Promise<{ changed: string[]; issues: string[] }>;
}

const MAX_LINES = 14;
const APPROVAL_LABEL_TEXT: Record<ApprovalValue, string> = { manual: "Manual", auto: "Auto", "full-auto": "Fully automated" };
const SAVED_STATUSES = ["written", "unchanged", "removed", "deleted"];

const STATUS_TEXT: Record<string, string> = {
  written: "written",
  unchanged: "already set",
  "would-write": "would be written",
  "would-keep": "already set",
  removed: "removed",
  "would-remove": "would be removed",
  absent: "not present",
  restored: "restored",
  "editor-restore": "restored by the panel",
  deleted: "removed (the file was created by Nexus-Hub)",
  "not-settable": "not settable",
  "tool-not-installed": "not installed",
};

function statusLine(result: ActionResult, label: (tool: string) => string): string {
  const key = result.key_path ? result.key_path.join(".") : result.write;
  const text = STATUS_TEXT[result.status] ?? result.status;
  const detail = result.detail && !["written", "unchanged", "would-write", "would-keep"].includes(result.status) ? `: ${result.detail}` : "";
  return `${label(result.tool)}: ${key} - ${text}${detail}`;
}

function bridgeCard(error: unknown, command: string): ErrorCard {
  if (error instanceof BridgeError) {
    const title: Record<string, string> = {
      "no-install": "Nexus-Hub is not installed",
      "no-python": "Python 3 was not found",
      timeout: "The Nexus-Hub command timed out",
      spawn: "The Nexus-Hub command could not start",
      exit: "The Nexus-Hub command failed",
      json: "The Nexus-Hub command returned unexpected output",
      argument: "The request was not valid",
        dependency: "Codex settings support could not be prepared",
    };
    return { title: title[error.kind] ?? "The Nexus-Hub command failed", message: error.message, command: error.command || command, fix: error.fix };
  }
  return { title: "The Nexus-Hub command failed", message: error instanceof Error ? error.message : String(error), command, fix: "Reload the window and try again." };
}

const FAST_COST = "Costs more: a higher price per token, and on a subscription it uses usage credits.";

type EarlyCard = { id: string; promise: Promise<boolean>; used: boolean };

export class SettingsController {
  private model: ViewModel;
  private report: ShowReport | null = null;
  private explains: Record<string, ExplainData> = {};
  /** Waiting jobs. A person's choice runs before a waiting quiet refresh; a job that is running is never interrupted. */
  private readonly queue: { quiet: boolean; start: () => Promise<void> }[] = [];
  private draining = false;
  private readonly listeners: ((model: ViewModel) => void)[] = [];
  private readonly inspect: (key: string) => EditorLayers;
  private lastReconcile = "";
  private pendingConfirm: { id: string; resolve: (accepted: boolean) => void; view: ConfirmView } | null = null;

  constructor(private readonly deps: ControllerDeps) {
    this.inspect = deps.inspect ?? inspectKey;
    this.model = emptyModel(deps.profile(), deps.platform);
  }

  current(): ViewModel {
    return this.model;
  }

  onChange(listener: (model: ViewModel) => void): { dispose(): void } {
    this.listeners.push(listener);
    return {
      dispose: () => {
        const at = this.listeners.indexOf(listener);
        if (at >= 0) {
          this.listeners.splice(at, 1);
        }
      },
    };
  }

  private emit(): void {
    // A background re-read rebuilds the model: a question that is still open stays on it until it is answered.
    if (this.pendingConfirm && this.model.confirm?.id !== this.pendingConfirm.id) {
      this.model = { ...this.model, confirm: this.pendingConfirm.view };
    }
    for (const listener of this.listeners) {
      listener(this.model);
    }
  }

  /** A quiet job is a background re-read: it never marks the panel busy, so a click made meanwhile is not held back. */
  private enqueue<T>(work: () => Promise<T>, quiet = false): Promise<T> {
    const run = async (): Promise<T> => {
      if (!quiet) {
        const approvals = this.model.approvals?.applied ? { ...this.model.approvals, applied: null } : this.model.approvals;
        this.model = { ...this.model, busy: true, approvals };
        this.emit();
      }
      try {
        return await work();
      } finally {
        this.model = { ...this.model, busy: false };
        this.emit();
      }
    };
    const done = new Promise<T>((resolve, reject) => {
      this.queue.push({ quiet, start: () => run().then(resolve, reject) });
    });
    void this.drain();
    return done;
  }

  /** Runs one job at a time. The next job is the first person's choice that waits, or else the oldest quiet refresh. */
  private async drain(): Promise<void> {
    if (this.draining) { return; }
    this.draining = true;
    try {
      while (this.queue.length) {
        const at = this.queue.findIndex((job) => !job.quiet);
        const [job] = this.queue.splice(at < 0 ? 0 : at, 1);
        await job!.start();
      }
    } finally {
      this.draining = false;
    }
  }

  /** Re-read everything from the engine. `full` also re-reads the catalog descriptions. */
  refresh(full = false): Promise<ViewModel> {
    return this.enqueue(() => this.reload(null, full));
  }

  /** Reapply the saved default after native-file changes, once per distinct conflict. */
  synchronizeDefaults(): Promise<ViewModel> {
    return this.enqueue(() => this.synchronize(), true);
  }

  private async synchronize(force = false): Promise<ViewModel> {
      if (force) { this.lastReconcile = ""; }
      await this.reload(null, false);
      if (this.model.readOnly || this.model.error || !this.report) { return this.model; }
      const rows = this.report.records.filter((row) => row.control === "effort");
      const desired = rows.find((row) => row.tool === "internal")?.value;
      if (!desired) { return this.model; }
      const signature = JSON.stringify(rows.map((row) => [row.tool, row.surface, row.value, row.layer_value, row.state, row.mapped_effort, row.matches_default]));
      const drift = rows.some((row) => row.tool !== "internal" && row.matches_default === false && !["not-settable", "tool-not-installed", "cannot-detect", "unverified-for-version"].includes(row.state));
      if (drift && signature !== this.lastReconcile) {
        this.lastReconcile = signature;
        // Effort has no card (frontCard answers only for approvals and Fast on), so this background write never raises or declines a question.
        const applied = await this.doSet("effort", desired, null);
        if (applied.status === "error" || applied.notice?.level === "error") { this.lastReconcile = ""; }
        return applied;
      }
      const result = await this.deps.syncEditorEffort?.(rows);
      if (result?.changed.length) { await this.reload(null, false); }
      if (result?.issues.length) { this.model = { ...this.model, notice: { level: "warn", text: "Some editor defaults could not be synchronized.", lines: result.issues } }; }
      return this.model;
  }

  /** Ask the person inside the panel. The answer arrives as a "confirm" message, never before a real click. */
  private askInPanel(view: Omit<ConfirmView, "id">): Promise<boolean> {
    return this.raiseCard(view).promise;
  }

  /** Opens a question. One question is open at a time: a new one answers the open one as declined. */
  private raiseCard(view: Omit<ConfirmView, "id">): { id: string; promise: Promise<boolean> } {
    this.settleConfirm(false);
    const id = randomBytes(8).toString("hex");
    let resolve!: (accepted: boolean) => void;
    const promise = new Promise<boolean>((done) => { resolve = done; });
    this.pendingConfirm = { id, resolve, view: { ...view, id } };
    this.model = { ...this.model, confirm: this.pendingConfirm.view };
    this.emit();
    return { id, promise };
  }

  /**
   * The card a click opens as soon as the message arrives, before the job waits its turn behind background work.
   * Only for a choice that needs a question and only when the person may change anything now. Nothing is written
   * here: the queued job still runs its own dry run and checks, and writes only after the answer.
   */
  private raiseEarly(control: string, value: string): EarlyCard | null {
    if (!this.deps.isTrusted() || this.model.readOnly) { return null; }
    if (control === "fast" && (this.model.fast?.nexus === "on" || this.model.editorCapabilities?.fastMode === false)) { return null; }
    const front = this.frontCard(control, value);
    return front ? { ...this.raiseCard(front), used: false } : null;
  }

  private settleConfirm(accepted: boolean, onlyId?: string): void {
    const pending = this.pendingConfirm;
    if (!pending || (onlyId !== undefined && pending.id !== onlyId)) {
      return;
    }
    this.pendingConfirm = null;
    const { confirm: _closed, ...rest } = this.model;
    this.model = rest;
    this.emit();
    pending.resolve(accepted);
  }

  /** The panel was hidden or closed: the question is withdrawn and nothing is written. */
  cancelConfirm(): void {
    this.settleConfirm(false);
  }

  handle(message: Incoming): Promise<ViewModel> {
    if (message.type === "confirm") {
      // Answered outside the queue: the set that asked is waiting inside it.
      if (this.pendingConfirm?.id === message.id) {
        this.settleConfirm(message.accepted);
      }
      return Promise.resolve(this.model);
    }
    const early = message.type === "set" ? this.raiseEarly(message.control, message.value)
      : message.type === "setFastMode" && message.value ? this.raiseEarly("fast", "on") : null;
    return this.enqueue(() => this.withEarly(early, async () => {
      switch (message.type) {
        case "ready":
          return this.model.controls.length > 0 || this.model.status === "error" ? this.model : this.reload(null, true);
        case "refresh":
          await this.reload(null, true);
          return this.synchronize(true);
        case "newCodex":
          if (this.deps.isTrusted() && this.deps.codexAvailable?.()) {
            await this.synchronize(true);
            if (this.model.error || this.report?.records.some((row) => row.control === "effort" && row.tool === "codex" && row.matches_default === false)) { return this.model; }
            try { await this.deps.ui.openCodex?.(); }
            catch { this.model = { ...this.model, notice: { level: "error", text: "Could not open a new Codex agent." } }; }
          }
          return this.model;
        case "applyAll":
          if (this.deps.isTrusted()) { await this.deps.applyAll?.(); }
          return this.reload({ level: "info", text: "Requested the default effort for all connected sessions." }, false);
        case "setUsageAlert":
          if (this.deps.isTrusted()) { await this.deps.setUsageAlert?.(message.provider, message.enabled); }
          return this.reload(null, false);
        case "setFastMode":
          // The engine owns the Nexus value; the session defaults are derived from it on the next reload.
          if (!this.deps.isTrusted()) { return this.reload(null, false); }
          if (this.model.editorCapabilities?.fastMode === false) { return this.reload({ level: "info", text: `Fast mode was not changed: ${this.model.fastModeReason ?? "no installed host offers it here"}` }, false); }
          // A request for the value already held (a queued second press) asks nothing and writes nothing.
          if (this.model.fast?.nexus === (message.value ? "on" : "off")) { return this.reload(null, false); }
          return this.doSet("fast", message.value ? "on" : "off", null, early);
        case "setCodexTabs":
          if (this.deps.isTrusted()) { await this.deps.setCodexTabs?.(message.value); }
          return this.reload(null, false);
        case "restartExtension":
          if (this.deps.isTrusted()) { await this.deps.restartExtension?.(message.provider); }
          return this.model;
        case "resolve":
          return this.resolve();
        case "upgrade":
          if (this.deps.isTrusted()) { await this.deps.upgrade?.(); }
          return this.model;
        case "set":
          return this.doSet(message.control, message.value, message.tool, early);
        case "reset":
          return this.doReset(message.control, message.tool);
        case "removeOverride":
          return this.doRemoveOverride(message.control, message.tool);
        case "openSource":
          return this.doOpenSource(message.control, message.write);
      }
    }));
  }

  /** A card raised early is withdrawn when the job ends without asking for it (nothing to ask, or a precondition failed). */
  private async withEarly(early: EarlyCard | null, job: () => Promise<ViewModel>): Promise<ViewModel> {
    try {
      return await job();
    } finally {
      if (early && !early.used) { this.settleConfirm(false, early.id); }
    }
  }

  private label(tool: string): string {
    return this.report?.tools[tool]?.label ?? this.report?.approvals?.editors?.[tool]?.label ?? (tool === "internal" ? "Nexus-Hub" : tool);
  }

  private async reload(notice: Notice | null, full: boolean): Promise<ViewModel> {
    const profile = this.deps.profile();
    const project = this.deps.project();
    try {
      const readAt = Date.now();
      const report = await this.deps.bridge.show(project, editorStateFor(this.inspect));
      const ids = [...new Set(report.records.map((record) => record.control))];
      if (full || ids.some((id) => !this.explains[id])) {
        const fetched = await Promise.all(ids.map(async (id) => [id, await this.deps.bridge.explain(id, project)] as const));
        this.explains = Object.fromEntries(fetched);
      }
      this.report = report;
      this.model = buildModel({ report, explains: this.explains, inspect: this.inspect, trusted: this.deps.isTrusted(), profile, notice });
      this.model.codexAvailable = this.deps.codexAvailable?.() ?? false;
      this.model.agentOptions = this.deps.agents?.((editor) => report.approvals?.editors?.[editor]?.offers ?? []);
      this.model.liveEffort = await this.deps.liveEffort?.();
      this.model.uiEffort = this.deps.uiEffort?.();
      this.model.features = await this.deps.features?.({ show: report.records, liveEffort: this.model.liveEffort, uiEffort: this.model.uiEffort });
      this.model.tabNotes = tabNotesFor(this.deps.tabButtons?.() ?? { codex: false, antigravity: false });
        this.model.applicationIssues = effortApplicationIssues(this.model);
      this.model.hubVersion = this.deps.hubVersion?.();
      this.model.sessionDefaults = this.deps.sessionDefaults?.();
      this.model.fast = fastView(report, this.model.features);
      await this.deriveFastDefault();
      this.model.usageAlerts = this.deps.usageAlerts?.();
      this.model.usageAlertProviders = this.deps.usageAlertProviders?.();
      this.model.editorCapabilities = capabilitiesFor(this.deps.editorAppName?.() ?? "", this.model.features);
      this.model.featureLines = featureLines(this.model.features);
      this.model.effortEffect = effortEffectLines(this.model);
      this.model.liveLines = liveFieldLines(this.model);
      this.model.fastPending = waitingForConfirmation(this.model, "fast");
      this.model.fastModeReason = fastModeReason(this.model.features);
      this.model.restartReasons = restartReasons(this.model.features);
      if (this.model.approvals) {
        const relayed = this.deps.liveControl?.() ? appliedHosts(this.model.liveEffort, approvalTargets(report, this.model.approvals.value, this.deps.vendorMaps?.() ?? {})) : [];
        this.model.approvals.rows = approvalRows(report, this.model.features, relayed);
        this.model.approvals.pending = waitingForConfirmation(this.model, "approval");
        const editor = this.ownEditor();
        // Effort is offered only by an agent extension, so without it the choices belong to the editor's own agent alone.
        if (editor) { this.model.approvals.own = ownAgentView(this.model.approvals, editor, !this.model.agentOptions?.effort); }
      }
      // What the person confirmed stands only while the value stays.
      const approvals = this.model.approvals;
      this.deps.liveControl?.()?.keep?.({
        readAt,
        // A read that holds no Fast value is "not set", which ends a confirmation of "on".
        fast: this.model.fast ? this.model.fast.nexus ?? "" : undefined,
        approval: !approvals ? undefined : approvals.fallback ? "" : approvals.guardMissing ? approvals.requested ?? undefined : approvals.value,
        ...(approvals ? { targets: approvalTargets(report, approvals.value, this.deps.vendorMaps?.() ?? {}) } : {}),
      });
    } catch (error) {
      this.report = null;
      this.model = errorModel(profile, this.deps.platform, bridgeCard(error, this.deps.bridge.describe()), notice);
      // What the editor offers does not depend on the engine: the tab buttons and the feature states stay correct without it.
      try {
        this.model.features = await this.deps.features?.({ show: [] });
        this.model.tabNotes = tabNotesFor(this.deps.tabButtons?.() ?? { codex: false, antigravity: false });
      } catch { /* The states stay absent; the panel then reads "could not check". */ }
    }
    return this.model;
  }

  /**
   * Repair step. The engine now keeps the session defaults in step whenever the fast control is set or reset, so this
   * only catches a file that fell behind (an older engine, or a failed write). The engine asks a person to confirm
   * turning Fast on, but an agent on a host with no guard can still write preferences.json directly; see the Fast section
   * of docs/policy/settings-control-contract.md for that documented limit.
   */
  private async deriveFastDefault(): Promise<void> {
    const nexus = this.model.fast?.nexus;
    const defaults = this.model.sessionDefaults;
    if (!nexus || !defaults || !this.deps.isTrusted() || defaults.fastMode === (nexus === "on")) { return; }
    try {
      await this.deps.setFastMode?.(nexus === "on");
      this.model.sessionDefaults = this.deps.sessionDefaults?.();
    } catch (error) {
      this.model.notice = { level: "warn", text: "The Fast setting was saved, but the session defaults could not follow it.", lines: [error instanceof Error ? error.message : String(error)] };
    }
  }

  private done(notice: Notice): Promise<ViewModel> {
    return this.reload(notice, false);
  }

  private fail(text: string, lines?: string[]): Promise<ViewModel> {
    return this.done({ level: "error", text, ...(lines ? { lines } : {}) });
  }

  private async attempt(spec: ActionSpec): Promise<{ outcome: ActionOutcome } | { error: Promise<ViewModel> }> {
    try {
      return { outcome: await this.deps.bridge.action({ ...spec, project: this.deps.project(), ...(spec.action === "set" ? { editorState: editorStateFor(this.inspect) } : {}) }) };
    } catch (error) {
      this.report = null;
      return { error: Promise.resolve((this.model = errorModel(this.deps.profile(), this.deps.platform, bridgeCard(error, this.deps.bridge.describe())))) };
    }
  }

  private confirmText(control: string, doc: ActionDoc, editor: EditorWrite[]): ConfirmRequest {
    const lines = (doc.results ?? [])
      .filter((r) => ["would-write", "would-keep", "would-remove"].includes(r.status))
      .map((r) => `${this.label(r.tool)}: ${r.file}  ${(r.key_path ?? []).join(".")}${r.new?.present ? ` = ${JSON.stringify(r.new.value)}` : " (removed)"}`);
    lines.push(...editor.map((w) => `${this.label(w.tool)}: VS Code user settings  ${w.key} ${w.remove ? "removed" : "= " + JSON.stringify(w.value)}`));
    const tools = [...new Set([...(doc.results ?? []).filter((r) => !["not-settable", "tool-not-installed", "refused", "skipped"].includes(r.status)).map((r) => r.tool), ...editor.map((w) => w.tool)])];
    if (control === "fast") {
      const detail = [FAST_COST, "", `Open chats: ${this.openNote("Fast mode", "its speed")}`].join("\n");
      return { message: "Turn on Fast mode?", detail, confirmLabel: "Turn on Fast mode", panel: this.fastCard() };
    }
    if (control === "approvals" && this.model.approvals) {
      const value = doc.value as ApprovalValue, open = this.openLine(value);
      return { message: "Lower a safety barrier?", detail: approvalsConfirmText(this.model.approvals, value) + (open ? "\n" + open : ""), confirmLabel: "Apply change", panel: approvalsConfirmView(value, this.model.approvals.editors) };
    }
    const parts = ["This change lowers a safety barrier for NEW sessions. Nexus-Hub will write:", ...lines.map((l) => `  - ${l}`)];
    if (control === "posture") {
      parts.push("", `VS Code's own warning for the auto-approve switch: "${VSCODE_AUTO_APPROVE_WARNING}".`);
    }
    for (const tool of tools) {
      const cannot = this.report?.tools[tool]?.cannot_remove ?? [];
      if (cannot.length > 0) {
        parts.push("", `Still prompts or blocks (${this.label(tool)}):`, ...cannot.map((item) => `  - ${item}`));
      }
    }
    parts.push("", "A session that is already running keeps its current mode.");
    return { message: "Lower a safety barrier?", detail: parts.join("\n"), confirmLabel: "Apply change" };
  }

  /** The Fast card: the short question and two rated rows. */
  private fastCard(): Omit<ConfirmView, "id"> {
    return { origin: "fast", title: "Turn on Fast mode", summary: "Faster replies, but it costs more.", confirmLabel: "Turn on", ratings: FAST_RATINGS };
  }

  /**
   * The card a click opens at once, before the engine is asked anything: it needs only the catalog the panel already
   * holds, so the dry run runs while the card is up. Only the in-panel card can come first.
   */
  private frontCard(control: string, value: string): Omit<ConfirmView, "id"> | undefined {
    if (this.deps.panelConfirm?.() !== true) { return undefined; }
    if (control === "approvals" && this.model.approvals?.options.some((option) => option.value === value)) {
      return approvalsConfirmView(value as ApprovalValue, this.model.approvals.editors);
    }
    return control === "fast" && value === "on" ? this.fastCard() : undefined;
  }

  /** One sentence on open chats, from what the relays report: only chats Nexus controls change, on their next turn. */
  private openNote(_what: string, keeps: string): string {
    const control = this.deps.liveControl?.() ? this.model.liveEffort?.connected ?? 0 : 0;
    if (!this.deps.liveControl?.()) { return `New chats only; open chats keep ${keeps}.`; }
    return `applies to new chats and, on their next turn, to ${control} open chat${control === 1 ? "" : "s"} Nexus controls. Chats opened before the last window reload keep ${keeps}.`;
  }
  /** The one "Open chats" line of an approval confirmation, or empty when no relay runs. */
  private openLine(value: string): string {
    if (!this.deps.liveControl?.()) { return ""; }
    const sent = this.liveValues(value);
    return `Open chats: ${this.openNote("The mode", "their mode")}${sent ? " " + sent : ""}`;
  }

  /**
   * The engine's catalog is a file an agent could edit, and a modal that names only "Manual" would then sign another
   * value. So a mode is signed only when every mapped value is one the relay knows and the three modes stay in
   * strictness order; the confirmation window names the exact values.
   */
  private targetsAgree(): { claude: boolean; codex: boolean } {
    const maps = this.deps.vendorMaps?.() ?? {};
    const order: ApprovalValue[] = ["manual", "auto", "full-auto"];
    const ranks = (pick: (mode: ApprovalValue) => number): number[] => order.map(pick);
    const claude = ranks((mode) => { const v = approvalTargets(this.report, mode, maps).claude; return v === undefined ? -1 : CLAUDE_MODE_RANK.indexOf(v); });
    const policy = ranks((mode) => { const v = approvalTargets(this.report, mode, maps).codex?.approvalPolicy; return v === undefined ? -1 : CODEX_POLICY_RANK.indexOf(v); });
    const sandbox = ranks((mode) => { const v = approvalTargets(this.report, mode, maps).codex?.sandbox; return v === undefined ? -1 : CODEX_SANDBOX_RANK.indexOf(v); });
    // A provider the engine lists no value for is absent; a listed one must be known and never looser for a stricter mode.
    const sorted = (values: number[]): boolean => values.every((value) => value === -1) || values.every((value, at) => value >= 0 && (at === 0 || value >= values[at - 1]!));
    return { claude: sorted(claude), codex: sorted(policy) && sorted(sandbox) };
  }
  /** What open chats will be sent, in the vendor's own words, for the confirmation window. */
  private liveValues(value: string): string {
    const specs = this.approvalGrants(value);
    if (!specs.length) { return ""; }
    return "Values sent: " + specs.map((spec) => spec.provider === "claude" ? `Claude Code ${spec.value}` : `Codex ${spec.value.split("|").slice(0, 2).join(", ")}`).join("; ") + ".";
  }

  /** The looser values a person is confirming, as signed grants. Empty when nothing needs one. */
  private grantsFor(control: string, value: string): GrantSpec[] {
    if (control === "fast" && value === "on") { return [{ kind: "fast", provider: "all", value: "on" }]; }
    // Manual is the strictest mode: nothing is ever granted for it, so no grant of it can be reused for a looser one.
    return control === "approvals" && value !== "manual" ? this.approvalGrants(value) : [];
  }

  private approvalGrants(value: string): GrantSpec[] {
    const agree = this.targetsAgree();
    const found = approvalTargets(this.report, value as ApprovalValue, this.deps.vendorMaps?.() ?? {});
    const targets = { ...(agree.claude ? { claude: found.claude } : {}), ...(agree.codex ? { codex: found.codex } : {}) };
    return [...targets.claude ? [{ kind: "approval" as const, provider: "claude" as const, value: targets.claude }] : [], ...targets.codex ? [{ kind: "approval" as const, provider: "codex" as const, value: codexGrantValue(targets.codex) }] : []];
  }

  /**
   * Publish the approval targets, and end held grants of a kind when the value got stricter, whether or not the publish
   * succeeds. False when it failed, so open chats were not told.
   */
  private publishLive(control: string, value: string, loosened: boolean): boolean {
    const live = this.deps.liveControl?.();
    let told = true;
    if (!live) { return told; }
    if (control === "approvals") {
      try { live.publishApprovals(approvalTargets(this.report, value as ApprovalValue, this.deps.vendorMaps?.() ?? {})); } catch { told = false; }
      if (!loosened) { live.revoke("approval"); }
    }
    if (control === "fast" && value === "off") { live.revoke("fast"); }
    return told;
  }

  private confirmed(request: ConfirmRequest): Promise<boolean> {
    return request.panel && this.deps.panelConfirm?.() ? this.askInPanel(request.panel) : this.deps.ui.confirm(request);
  }

  /**
   * Run the known repair for the shared attention report: re-apply the saved effort
   * level, read every setting again, and clear the warning only when no issue remains.
   * A failed repair keeps the warning and names the action that failed.
   */
  private async resolve(): Promise<ViewModel> {
    const previous = this.model;
    const before = attentionReport(previous);
    if (!this.deps.isTrusted() || !before.repair) { return this.model; }
    const effort = before.repair.effort;
    let failed: string | null = null;
    let partial: string | null = null;
    try {
      const saved = await this.doSet("effort", effort, null);
      if (saved.error) { failed = saved.error.message || saved.error.title; }
      else if (saved.notice?.level === "error") { failed = saved.notice.text; }
      else if (saved.notice?.level === "warn") { partial = saved.notice.text; }
    } catch (error) {
      failed = error instanceof Error ? error.message : String(error);
    }
    if (failed) {
      // Nothing was repaired: keep the last reading, so the same warning stays, and name the failed action.
      this.model = { ...previous, notice: { level: "error", text: `Resolve could not re-apply the ${effort} effort level: ${failed.replace(/\.?\s*$/, ".")} The warning stays until this is fixed.` } };
      return this.model;
    }
    const checked = await this.reload(null, true);
    const after = attentionReport(checked);
    const notice: Notice = after.issues.length === 0
      ? { level: "info", text: `Resolved: the ${effort} effort level was re-applied and no issue remains.` }
      : { level: "warn", text: `Resolve re-applied the ${effort} effort level, but ${after.issues.length === 1 ? "one issue still needs" : `${after.issues.length} issues still need`} attention.`, lines: [...after.issues, ...(partial ? [partial] : [])] };
    this.model = { ...checked, notice };
    return this.model;
  }

  private async doSet(control: string, value: string, tool: string | null, early: EarlyCard | null = null): Promise<ViewModel> {
    // The short card comes first: it is up while the dry run below runs, and no write happens before its answer.
    // A click made through handle() raised it already, before the job's turn; the dry run and checks below still run.
    if (early) { early.used = true; }
    const front = early ? undefined : this.frontCard(control, value);
    const raised = early ?? (front ? this.raiseCard(front) : null);
    const asked = raised ? raised.promise : null;
    const withdraw = (): void => { if (raised) { this.settleConfirm(false, raised.id); } };
    const planned = await this.attempt({ action: "set", control, value, tool, dryRun: true });
    if ("error" in planned) {
      withdraw();
      return planned.error;
    }
    const plan = planned.outcome;
    if (!plan.doc) {
      withdraw();
      return this.fail(plan.message);
    }
    const editor = plan.doc.editor_writes ?? [];
    const pre = precheckEditorWrites(editor, this.inspect);
    if (!pre.ok) {
      withdraw();
      return this.done({ level: "warn", text: pre.message });
    }
    const results = plan.doc.results ?? [];
    const writable = results.some((r) => r.status === "would-write" || r.status === "would-keep") || pre.apply.length > 0;
    if (!writable) {
      withdraw();
      return this.done({ level: "warn", text: "Nothing was written: nothing can be written for this choice.", lines: results.map((r) => statusLine(r, (t) => this.label(t))).slice(0, MAX_LINES) });
    }
    const required = plan.doc.confirmation?.required === true;
    // A question asked only because an editor's own file would loosen does not make the chosen mode a looser one.
    const loosens = required && plan.doc.confirmation?.editor_only !== true;
    // Fast asks only when the engine requires it: a card the engine did not ask for is closed again, never answered for the person.
    if (raised && control === "fast" && !required) { this.settleConfirm(true, raised.id); }
    // The approval mode always shows its summary window when the panel is open (a mode that is not weaker needs only one click);
    // the token is still sent only when the engine required a confirmation.
    const summary = control === "approvals" && !required && this.deps.panelConfirm?.() === true ? this.confirmText(control, plan.doc, pre.apply).panel : undefined;
    // A click on the card of this exact value is a confirmation, whether or not the engine needed one.
    const grants = (required || !!summary) && this.deps.liveControl?.() ? this.grantsFor(control, value) : [];
    if (asked && !(control === "fast" && !required)) {
      if (!(await asked)) {
        return this.done({ level: "info", text: "Cancelled. Nothing was written." });
      }
    } else if (summary) {
      if (!(await this.askInPanel(summary))) {
        return this.done({ level: "info", text: "Cancelled. Nothing was written." });
      }
    } else if (asked) {
      // Fast needed no question after all.
    } else if (required && grants.length) {
      // A looser value reaches open chats only through a grant, signed after a person's click and after the write. The
      // owner chose the panel card (2026-12-19): its answer must carry the one-time id the host issued for this question.
      if (!(await this.confirmed(this.confirmText(control, plan.doc, pre.apply)))) {
        return this.done({ level: "info", text: "Cancelled. Nothing was written." });
      }
    } else if (required && !(await this.confirmed(this.confirmText(control, plan.doc, pre.apply)))) {
      return this.done({ level: "info", text: "Cancelled. Nothing was written." });
    }
    // A stricter value needs no grant and no successful write to be right: tell the relays and end the held grants first.
    let told = loosens || this.publishLive(control, value, false);
    const written = await this.attempt({ action: "set", control, value, tool, token: required ? { action: "set", control, value, tool } : undefined });
    if ("error" in written) {
      return written.error;
    }
    const out = written.outcome;
    if (!out.doc) {
      return this.fail(out.message);
    }
    const lines = (out.doc.results ?? []).map((r) => statusLine(r, (t) => this.label(t)));
    try {
      await applyEditorWrites(pre.apply, (write, previous) =>
        this.deps.bridge.recordEditorWrite({ write: write.write, previous, new: write.value, ...(write.remove ? { removed: true } : {}), profile: this.deps.profile() }),
      this.inspect);
    } catch (error) {
      return this.rollback(control, tool, error);
    }
    lines.push(...pre.skipped.map((s) => `skipped: ${s.reason}`));
    // A looser value is signed and published only after the write succeeded (a partial write, exit 1, still changed files).
    if (out.exitCode === 0 || out.exitCode === 1) {
      if (loosens) { if (grants.length) { this.deps.liveControl!()!.issue(grants, value); } told = this.publishLive(control, value, true); }
      else if (grants.length) { this.deps.liveControl!()!.issue(grants, value); }
    }
    const outcome = this.outcome(out.doc.results ?? [], pre.apply, pre.skipped);
    // Set from inside an editor whose data folder the engine did not find: it wrote nothing there and lists no row for it.
    const own = control === "approvals" ? this.ownEditor() : null, unfound = own ? this.report?.approvals?.editors?.[own] : undefined;
    if (unfound && !unfound.installed) { outcome.notChanged.push(`${unfound.label} (data folder not found)`); }
    const label = control === "approvals" ? "Approval mode" : this.model.controls.find((item) => item.id === control)?.label ?? control;
    const exitNote = out.exitCode === 0 ? "" : " Some settings could not be applied.";
    const reported = control === "approvals" || control === "effort" || control === "fast" ? ` ${outcomeText(outcome)}` : "";
    const chats = told ? "" : " Open chats could not be updated and keep their earlier mode.";
    let refreshed = await this.done({ level: out.exitCode === 0 && told ? "info" : "warn", text: `${label} saved.${exitNote}${chats}${reported}`, lines: lines.slice(0, MAX_LINES) });
    if (control === "approvals" && out.exitCode === 0 && refreshed.approvals && !refreshed.error) {
      refreshed.approvals.applied = appliedLine(value as ApprovalValue, outcome, told && !!this.deps.liveControl?.());
    }
    if (control === "effort" && tool === null && !refreshed.error) {
      const editorSync = await this.deps.syncEditorEffort?.(this.report?.records.filter((row) => row.control === "effort") ?? []);
      if (editorSync?.changed.length) { refreshed = await this.reload(null, false); }
      if (refreshed.error) { return refreshed; }
      lines.push(...(editorSync?.changed ?? []), ...(editorSync?.issues ?? []));
      const issues = [...new Set([...effortApplicationIssues(refreshed), ...(editorSync?.issues ?? []), ...(out.doc.results ?? []).filter(result => ["failed", "refused"].includes(result.status)).map(result => statusLine(result, tool => this.label(tool)))])];
      lines.push(...issues);
      const summary = summarizePreferences(refreshed);
      const confirmed = summary.effort === value;
      this.model = { ...refreshed, applicationIssues: issues, notice: { level: !confirmed || issues.length || out.exitCode !== 0 ? "warn" : "info", text: confirmed ? `Default effort saved. ${outcomeText(outcome)}${issues.length ? " " + issues[0] : ""}` : "The saved effort could not be confirmed. Refresh and try again.", lines: [...issues, ...lines].slice(0, MAX_LINES) } };
    }
    return this.model;
  }

  /** The agent of the editor this panel runs in, if it has one of its own. */
  private ownEditor(): OwnAgent | null { return ownAgent(`${this.deps.editorAppName?.() ?? ""} ${this.deps.editorScheme?.() ?? ""}`); }

  /** The hosts a set wrote and the ones it did not. An unknown status is listed as not changed, with its own text. */
  private outcome(results: ActionResult[], applied: EditorWrite[], skipped: { write: EditorWrite; reason: string }[]): HostOutcome {
    const saved = new Set<string>(), notChanged: string[] = [];
    for (const r of results) {
      if (SAVED_STATUSES.includes(r.status)) { saved.add(this.label(r.tool)); continue; }
      const text = STATUS_TEXT[r.status] ?? r.status;
      const entry = `${this.label(r.tool)} (${text}${r.detail ? ": " + r.detail : ""})`;
      if (!notChanged.includes(entry)) { notChanged.push(entry); }
    }
    for (const w of applied) { saved.add(this.label(w.tool)); }
    for (const s of skipped) { const entry = `${this.label(s.write.tool)} (${s.reason})`; if (!notChanged.includes(entry)) { notChanged.push(entry); } }
    const notes = results.flatMap((r) => r.note ? [r.note] : []);
    return { saved: [...saved], notChanged, ...(notes.length ? { notes } : {}) };
  }

  /** A VS Code write failed after the engine wrote files: undo the control and say so. */
  private async rollback(control: string, tool: string | null, error: unknown): Promise<ViewModel> {
    const reason = error instanceof EditorWriteError || error instanceof Error ? error.message : String(error);
    // The panel undoes its own change a moment after the person approved it, so this reset carries its own confirmation.
    const reset = await this.attempt({ action: "reset", control, tool, token: { action: "reset", control, value: null, tool } });
    if ("error" in reset) {
      return reset.error;
    }
    const doc = reset.outcome.doc;
    const reports = await restoreEditorWrites(doc?.editor_restores ?? [], this.deps.profile(), this.inspect);
    const lines = [...(doc?.results ?? []).map((r) => statusLine(r, (t) => this.label(t))), ...reports.map((r) => r.detail)];
    return this.fail(`${reason} Nexus-Hub rolled back the changes it made for ${control}.`, lines.slice(0, MAX_LINES));
  }

  /** What the person is asked before a reset puts back a value that lowers a safety barrier. */
  private confirmResetText(doc: ActionDoc): ConfirmRequest {
    const prior = (state: { present: boolean; value?: unknown } | undefined): string => (state?.present ? JSON.stringify(state.value) : "(not set)");
    const lines = (doc.results ?? [])
      .filter((r) => r.status === "would-restore")
      .map((r) => `${this.label(r.tool)}: ${r.file}  ${(r.key_path ?? []).join(".")} -> ${prior(r.previous)}`);
    lines.push(...(doc.editor_restores ?? []).map((e) => `${this.label(e.tool)}: VS Code user settings  ${e.key} -> ${prior(e.restore)}`));
    const cost = doc.control === "fast";
    const parts = [cost ? "Putting these values back may increase usage or cost for NEW sessions. Nexus-Hub will write:" : "Putting these values back lowers a safety barrier for NEW sessions. Nexus-Hub will write:", ...lines.map((l) => `  - ${l}`)];
    const tools = [...new Set((doc.results ?? []).filter((r) => r.status === "would-restore").map((r) => r.tool))];
    for (const tool of tools) {
      const cannot = this.report?.tools[tool]?.cannot_remove ?? [];
      if (cannot.length > 0) {
        parts.push("", `Still prompts or blocks (${this.label(tool)}):`, ...cannot.map((item) => `  - ${item}`));
      }
    }
    parts.push("", "A session that is already running keeps its current mode.");
    return { message: cost ? "Put back Fast mode on?" : "Put back a lower safety barrier?", detail: parts.join("\n"), confirmLabel: "Reset" };
  }

  private async doReset(control: string, tool: string | null): Promise<ViewModel> {
    const planned = await this.attempt({ action: "reset", control, tool, dryRun: true });
    if ("error" in planned) {
      return planned.error;
    }
    if (!planned.outcome.doc) {
      return this.fail(planned.outcome.message);
    }
    if ((planned.outcome.doc.results ?? []).length === 0) {
      return this.done({ level: "info", text: `Nothing to reset: Nexus-Hub has no recorded change for ${control}.` });
    }
    const required = planned.outcome.doc.confirmation?.required === true;
    if (required && !(await this.deps.ui.confirm(this.confirmResetText(planned.outcome.doc)))) {
      return this.done({ level: "info", text: "Cancelled. Nothing was restored." });
    }
    const reset = await this.attempt({ action: "reset", control, tool, token: required ? { action: "reset", control, value: null, tool } : undefined });
    if ("error" in reset) {
      return reset.error;
    }
    const out = reset.outcome;
    if (!out.doc) {
      return this.fail(out.message);
    }
    const restores: EditorRestore[] = out.doc.editor_restores ?? [];
    const reports: RestoreReport[] = await restoreEditorWrites(restores, this.deps.profile(), this.inspect);
    if ((out.doc.results ?? []).length === 0) {
      return this.done({ level: "info", text: `Nothing to reset: Nexus-Hub has no recorded change for ${control}.` });
    }
    const lines = [...(out.doc.results ?? []).map((r) => statusLine(r, (t) => this.label(t))), ...reports.filter((r) => r.status !== "restored").map((r) => r.detail)];
    const clean = out.exitCode === 0 && reports.every((r) => r.status === "restored");
    return this.done({ level: clean ? "info" : "warn", text: clean ? `Reset ${control} to what was there before.` : `Reset ${control}: some keys were left as you have them.`, lines: lines.slice(0, MAX_LINES) });
  }

  private async doRemoveOverride(control: string, tool: string): Promise<ViewModel> {
    const row = this.model.controls.find((c) => c.id === control)?.rows.find((r) => r.tool === tool && r.removable !== null);
    if (!row?.removable) {
      return this.done({ level: "warn", text: "There is no override to remove for that tool." });
    }
    const planned = await this.attempt({ action: "remove-override", control, tool, dryRun: true });
    if ("error" in planned) {
      return planned.error;
    }
    if (!planned.outcome.doc) {
      return this.fail(planned.outcome.message);
    }
    const results = planned.outcome.doc.results ?? [];
    if (!results.some((r) => r.status === "would-remove")) {
      return this.done({ level: "warn", text: "Nothing was removed.", lines: results.map((r) => statusLine(r, (t) => this.label(t))).slice(0, MAX_LINES) });
    }
    const cannot = row.removable.weakens ? (this.report?.tools[tool]?.cannot_remove ?? []) : [];
    const detail = [
      `Nexus-Hub will remove this key. ${row.removable.reason}`,
      ...results.filter((r) => r.status === "would-remove").map((r) => `  - ${this.label(r.tool)}: ${r.file}  ${(r.key_path ?? []).join(".")}`),
      "Reset restores it exactly as it was.",
      ...(cannot.length > 0 ? ["", `This lowers a safety barrier. Still prompts or blocks (${this.label(tool)}):`, ...cannot.map((item) => `  - ${item}`)] : []),
    ].join("\n");
    if (!(await this.deps.ui.confirm({ message: "Remove this override?", detail, confirmLabel: "Remove override" }))) {
      return this.done({ level: "info", text: "Cancelled. Nothing was removed." });
    }
    const removed = await this.attempt({ action: "remove-override", control, tool, token: { action: "remove-override", control, value: null, tool } });
    if ("error" in removed) {
      return removed.error;
    }
    if (!removed.outcome.doc) {
      return this.fail(removed.outcome.message);
    }
    const lines = (removed.outcome.doc.results ?? []).map((r) => statusLine(r, (t) => this.label(t)));
    return this.done({ level: removed.outcome.exitCode === 0 ? "info" : "warn", text: `Removed the override for ${control}. New sessions only.`, lines: lines.slice(0, MAX_LINES) });
  }

  private async doOpenSource(control: string, write: string): Promise<ViewModel> {
    const url = this.explains[control]?.writes.find((w) => w.id === write)?.source.url;
    if (!isAllowedSource(url)) {
      return this.done({ level: "warn", text: "That source cannot be opened from the panel." });
    }
    await this.deps.ui.openExternal(url);
    return this.model;
  }
}
