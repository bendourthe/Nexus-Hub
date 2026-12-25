/**
 * Label-only Codex mode names. Codex's webview is shown "Nexus Manual", "Nexus Auto" or "Nexus Fully automated" as its
 * permissions profile; before a request reaches the server, the name is turned back into Codex's own built-in profile,
 * approval policy and reviewer. The server never sees one of those three names and config.toml is not written. Any other
 * name, and a profile the person defined with one of the three, is theirs and passes through. Nothing the person set
 * stricter, in the config or beside the name, is replaced.
 */
type Packet = Record<string, unknown>;
const object = (value: unknown): value is Packet => !!value && typeof value === "object" && !Array.isArray(value);

export const CODEX_MODE_NAMES = {
  "Nexus Manual": { profile: ":workspace", approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" },
  "Nexus Auto": { profile: ":workspace", approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" },
  "Nexus Fully automated": { profile: ":danger-full-access", approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" },
} as const;
export type CodexModeName = keyof typeof CODEX_MODE_NAMES;
const PROFILES: Record<string, string> = { ":read-only": "read-only", ":workspace": "workspace-write", ":danger-full-access": "danger-full-access" };
const SANDBOX_TYPES: Record<string, string> = { readOnly: "read-only", workspaceWrite: "workspace-write", dangerFullAccess: "danger-full-access" };
type Kind = "approvalPolicy" | "sandbox" | "reviewer";
const PERMISSIONS_KEY = /(?:^|\.)permissions\.(?:"([^"]*)"|'([^']*)'|([^.]*))/;

export class CodexModeLabel {
  /** Profiles with one of the three names that the server itself reported: the person's own. Only ever added to. */
  private readonly own = new Set<string>();
  /** Names the webview has been given. Each is translated from then on, also once a profile of that name appears. */
  readonly shown = new Set<string>();
  /** Base profiles the server's list reports as not allowed. */
  private readonly denied = new Set<string>();
  /** The last config read, and its active profile. */
  private layers: Packet[] = [];

  /** `order` lists each field's values from strictest to loosest. */
  constructor(private readonly order: Record<Kind, readonly string[]>) {}

  private ours(value: unknown): value is CodexModeName { return typeof value === "string" && Object.hasOwn(CODEX_MODE_NAMES, value) && (this.shown.has(value) || !this.own.has(value)); }
  /** True when `value` is stated and is stricter than the mode's, or of no known strictness. */
  private keeps(kind: Kind, value: unknown, mode: CodexModeName): boolean {
    if (value === undefined || value === null) { return false; }
    const word = value === "guardian_subagent" ? "auto_review" : value as string;
    return this.order[kind].indexOf(word) < this.order[kind].indexOf(CODEX_MODE_NAMES[mode][kind]);
  }
  private stricterConfig(name: CodexModeName): boolean {
    return this.layers.some((layer) => this.keeps("approvalPolicy", layer.approval_policy, name) || this.keeps("sandbox", layer.sandbox_mode, name) || this.keeps("reviewer", layer.approvals_reviewer, name)
      || (!this.ours(layer.default_permissions) && this.keeps("sandbox", layer.default_permissions === null || layer.default_permissions === undefined ? undefined : PROFILES[layer.default_permissions as string] ?? "unknown", name)));
  }

  /** True unless `name` is a profile of the person's own, or the server does not allow its base profile. All that an open
   * chat needs: its own settings say what it runs, and the config file read last may be an earlier mode's. */
  free(name: CodexModeName): boolean { return !this.own.has(name) && !this.denied.has(CODEX_MODE_NAMES[name].profile); }
  /** True when `name` may be a new chat's default: also nothing stricter is set in the config. */
  private allows(name: CodexModeName): boolean { return this.free(name) && !this.stricterConfig(name); }

  /** `config/read`: makes `name` the default profile. */
  config(config: Packet, name: CodexModeName | undefined): boolean {
    const profiles = object(config.permissions) ? config.permissions : {};
    for (const key of Object.keys(profiles)) { if (Object.hasOwn(CODEX_MODE_NAMES, key)) { this.own.add(key); } }
    const active = typeof config.profile === "string" && object(config.profiles) ? config.profiles[config.profile] : undefined;
    this.layers = [{ ...config }, ...(object(active) ? [active] : [])];
    if (!name || !this.allows(name)) { return false; }
    this.shown.add(name);
    config.default_permissions = name;
    config.permissions = { ...profiles, [name]: { extends: CODEX_MODE_NAMES[name].profile } };
    return true;
  }
  /** `permissionProfile/list`: the webview accepts a default only when the list has it. Added to the last page. */
  list(result: Packet, name: CodexModeName | undefined): boolean {
    if (!Array.isArray(result.data)) { return false; }
    for (const entry of result.data) {
      if (!object(entry) || typeof entry.id !== "string") { continue; }
      if (Object.hasOwn(CODEX_MODE_NAMES, entry.id)) { this.own.add(entry.id); }
      if (entry.allowed === false) { this.denied.add(entry.id); } else { this.denied.delete(entry.id); }
    }
    if (!name || !this.allows(name) || result.nextCursor) { return false; }
    this.shown.add(name);
    result.data.push({ id: name, description: null, allowed: true });
    return true;
  }
  /**
   * Replaces the three names in one client request, in place. `allowed` bounds a name by the grants: a name without one
   * runs as Manual, and no name runs looser than `current`, the panel's mode. `said` is the name the request selected
   * and `run` the mode it was given.
   */
  request(packet: Packet, allowed: (name: CodexModeName) => boolean, reviewerWire: Record<"user" | "auto_review", string>, current?: CodexModeName): { changed: boolean; said?: string; run?: CodexModeName } {
    const method = packet.method, params = packet.params;
    if (typeof method !== "string" || !object(params)) { return { changed: false }; }
    // The names are listed from strictest to loosest.
    const order = Object.keys(CODEX_MODE_NAMES);
    // An older name runs the stricter of its mode and the panel's. The panel mode's grant also covers a mode listed before
    // it: none is looser in policy or sandbox, and "Approve for me" is no looser than Full, which never asks at all.
    const bounded = (said: CodexModeName): CodexModeName => {
      const capped = current && order.indexOf(current) < order.indexOf(said) ? current : said;
      return allowed(capped) || (current && allowed(current)) ? capped : "Nexus Manual";
    };
    if (method === "config/value/write") {
      const verdict = this.scrubEdit(params);
      if (verdict !== "drop") { return { changed: verdict === "changed" }; }
      // The client waits for an answer, so the dropped write goes on as a batch with no edits.
      packet.method = "config/batchWrite";
      packet.params = { edits: [], ...(params.filePath !== undefined ? { filePath: params.filePath } : {}), ...(params.expectedVersion !== undefined ? { expectedVersion: params.expectedVersion } : {}) };
      return { changed: true };
    }
    if (method === "config/batchWrite") {
      if (!Array.isArray(params.edits)) { return { changed: false }; }
      let changed = false;
      params.edits = params.edits.filter((edit) => {
        const verdict = object(edit) ? this.scrubEdit(edit) : "same";
        changed ||= verdict !== "same";
        return verdict !== "drop";
      });
      return { changed };
    }
    if (method === "command/exec") {
      if (!this.ours(params.permissionProfile)) { return { changed: false }; }
      const theirs = this.own.has(params.permissionProfile), run = bounded(params.permissionProfile), policy = object(params.sandboxPolicy) ? SANDBOX_TYPES[params.sandboxPolicy.type as string] ?? "unknown" : undefined;
      if (this.keeps("sandbox", policy, run)) { delete params.permissionProfile; }
      else { params.permissionProfile = theirs ? ":read-only" : CODEX_MODE_NAMES[run].profile; delete params.sandboxPolicy; }
      return { changed: true };
    }
    if (!["thread/start", "thread/startAeon", "thread/resume", "thread/fork", "turn/start", "turn/addUserMessage", "thread/settings/update"].includes(method)) {
      // No name reaches the server in a request the relay does not know either: such a request runs read-only.
      return { changed: this.closeOff(params) };
    }
    const copied = object(params.config) ? params.config.default_permissions : undefined;
    let changed = object(params.config) && this.scrub(params.config, "");
    const unstated = [params.permissions, params.sandbox, params.sandboxPolicy].every((value) => value === undefined || value === null);
    const said = this.ours(params.permissions) ? params.permissions : unstated && this.ours(copied) ? copied : undefined;
    if (said === undefined) { return { changed }; }
    const run = bounded(said), chosen = CODEX_MODE_NAMES[run];
    // A stricter sandbox stated beside the name stays instead of the profile: a request cannot carry both.
    const sandbox = object(params.sandboxPolicy) ? SANDBOX_TYPES[params.sandboxPolicy.type as string] ?? "unknown" : params.sandbox;
    // A shown name that is also a profile of the person's own may allow less than the mode: it runs read-only.
    const theirs = this.own.has(said);
    if (!theirs && this.keeps("sandbox", sandbox, run)) { delete params.permissions; }
    else { params.permissions = theirs ? ":read-only" : chosen.profile; delete params.sandbox; delete params.sandboxPolicy; }
    if (!this.keeps("approvalPolicy", params.approvalPolicy, run)) { params.approvalPolicy = chosen.approvalPolicy; }
    if (!this.keeps("reviewer", params.approvalsReviewer, run)) { params.approvalsReviewer = reviewerWire[chosen.reviewer]; }
    return { changed: true, said, run };
  }
  /** Replaces a name, under any key that selects a profile, with Codex's read-only one. */
  private closeOff(node: Packet): boolean {
    let changed = false;
    for (const [key, value] of Object.entries(node)) {
      if (["permissions", "permissionProfile", "default_permissions"].includes(key) && this.ours(value)) { node[key] = ":read-only"; changed = true; }
      else if (value && typeof value === "object") {
        const inner = value as Packet;
        if (key === "activePermissionProfile" && this.ours(inner.id)) { inner.id = ":read-only"; changed = true; }
        changed = this.closeOff(inner) || changed;
      }
    }
    return changed;
  }
  /** True when the key at `path` selects or defines one of our names. */
  private names(path: string, value: unknown): boolean {
    if (/(?:^|\.)default_permissions$/.test(path)) { return this.ours(value); }
    const found = PERMISSIONS_KEY.exec(path);
    return !!found && this.ours(found[1] ?? found[2] ?? found[3]);
  }
  /** Removes, at any depth, every key that selects or defines one of our names. */
  private scrub(node: Packet, path: string): boolean {
    let changed = false;
    for (const [key, value] of Object.entries(node)) {
      const full = path ? `${path}.${key}` : key;
      if (this.names(full, value)) { delete node[key]; changed = true; continue; }
      if (object(value) && this.scrub(value, full)) { changed = true; if (!Object.keys(value).length) { delete node[key]; } }
    }
    return changed;
  }
  /** Whether a config edit is dropped, only loses some keys of its value, or passes. */
  private scrubEdit(edit: Packet): "drop" | "changed" | "same" {
    const path = typeof edit.keyPath === "string" ? edit.keyPath : "";
    if (this.names(path, edit.value)) { return "drop"; }
    if (!object(edit.value) || !this.scrub(edit.value, path)) { return "same"; }
    return Object.keys(edit.value).length ? "changed" : "drop";
  }
}
