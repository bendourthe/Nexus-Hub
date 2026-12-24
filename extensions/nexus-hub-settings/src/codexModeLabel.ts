/**
 * Label-only Codex mode names. Codex's webview is shown "Nexus Manual", "Nexus Auto" or "Nexus Fully automated" as its
 * permissions profile; before a request reaches the server, the name is turned back into Codex's own built-in profile,
 * approval policy and reviewer. The server never sees a Nexus name and config.toml is not written. A profile the person
 * defined with a `Nexus ...` name is theirs and passes through.
 */
type Packet = Record<string, unknown>;
const object = (value: unknown): value is Packet => !!value && typeof value === "object" && !Array.isArray(value);

export const CODEX_MODE_NAMES = {
  "Nexus Manual": { profile: ":workspace", approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" },
  "Nexus Auto": { profile: ":workspace", approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" },
  "Nexus Fully automated": { profile: ":danger-full-access", approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" },
} as const;
export type CodexModeName = keyof typeof CODEX_MODE_NAMES;
const PREFIX = "Nexus ";
const BUILT_IN = [":read-only", ":workspace", ":danger-full-access"];
const PERMISSIONS_KEY = /(?:^|\.)permissions\.(?:"([^"]*)"|'([^']*)'|([^.]*))/;

export class CodexModeLabel {
  /** `Nexus ...` profiles the server itself reported: the person's own. Only ever added to. */
  private readonly own = new Set<string>();
  /** True while the person's config selects a profile of their own as the default: it is left alone, without a label. */
  private ownDefault = false;

  private ours(value: unknown): value is string { return typeof value === "string" && value.startsWith(PREFIX) && !this.own.has(value); }

  /** `config/read`: makes `name` the default profile. */
  config(config: Packet, name: CodexModeName | undefined): boolean {
    const profiles = object(config.permissions) ? config.permissions : {};
    for (const key of Object.keys(profiles)) { if (key.startsWith(PREFIX)) { this.own.add(key); } }
    const chosen = config.default_permissions;
    this.ownDefault = typeof chosen === "string" && !BUILT_IN.includes(chosen) && !this.ours(chosen);
    if (!name || this.own.has(name) || this.ownDefault) { return false; }
    config.default_permissions = name;
    config.permissions = { ...profiles, [name]: { extends: CODEX_MODE_NAMES[name].profile } };
    return true;
  }
  /** `permissionProfile/list`: the webview accepts a default only when the list has it. Added to the last page. */
  list(result: Packet, name: CodexModeName | undefined): boolean {
    if (!Array.isArray(result.data)) { return false; }
    for (const entry of result.data) { if (object(entry) && typeof entry.id === "string" && entry.id.startsWith(PREFIX)) { this.own.add(entry.id); } }
    if (!name || this.own.has(name) || this.ownDefault || result.nextCursor) { return false; }
    result.data.push({ id: name, description: null, allowed: true });
    return true;
  }
  /**
   * Replaces every Nexus name in one client request, in place. `allowed` bounds a name by the grants: a name without
   * one, and a `Nexus ...` name the relay does not know, run as Manual. `said` is the name the request selected.
   */
  request(packet: Packet, allowed: (name: CodexModeName) => boolean, reviewerWire: Record<"user" | "auto_review", string>): { changed: boolean; said?: string } {
    const method = packet.method, params = packet.params;
    if (typeof method !== "string" || !object(params)) { return { changed: false }; }
    const mode = (said: string) => CODEX_MODE_NAMES[Object.hasOwn(CODEX_MODE_NAMES, said) && allowed(said as CodexModeName) ? said as CodexModeName : "Nexus Manual"];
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
      params.permissionProfile = mode(params.permissionProfile).profile;
      return { changed: true };
    }
    if (!["thread/start", "thread/resume", "thread/fork", "turn/start", "thread/settings/update"].includes(method)) { return { changed: false }; }
    const copied = object(params.config) ? params.config.default_permissions : undefined;
    let changed = object(params.config) && this.scrub(params.config, "");
    const unstated = [params.permissions, params.sandbox, params.sandboxPolicy].every((value) => value === undefined || value === null);
    const said = this.ours(params.permissions) ? params.permissions : unstated && this.ours(copied) ? copied : undefined;
    if (said === undefined) { return { changed }; }
    const chosen = mode(said);
    params.permissions = chosen.profile;
    params.approvalPolicy = chosen.approvalPolicy;
    params.approvalsReviewer = reviewerWire[chosen.reviewer];
    return { changed: true, said };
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
