/** Label-only Codex mode names: the webview reads a Nexus name, the server only ever gets Codex's own values. */
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";
import { CODEX_MODE_NAMES, type CodexModeName } from "../src/codexModeLabel";
import { EffortProtocol, WRAPPER_CONTRACT, codexGrantValue, type CodexTarget } from "../src/liveEffortProxy";

type Json = Record<string, any>;
const here = path.dirname(fileURLToPath(import.meta.url));
const read = (name: string): Json => JSON.parse(fs.readFileSync(path.join(here, name), "utf8")) as Json;
const NAMES = Object.keys(CODEX_MODE_NAMES) as CodexModeName[];
const target = (name: CodexModeName): CodexTarget => { const { approvalPolicy, sandbox, reviewer } = CODEX_MODE_NAMES[name]; return { approvalPolicy, sandbox, reviewer }; };
const MANUAL = { approvalPolicy: "on-request", approvalsReviewer: "user" };
const AUTO = { approvalPolicy: "on-request", approvalsReviewer: "guardian_subagent" };
const FULL = { approvalPolicy: "never", approvalsReviewer: "user" };

function codex(experimental = true) {
  const native: string[] = [], client: string[] = [];
  const bridge = new EffortProtocol("codex", (line) => native.push(line), (line) => client.push(line), () => undefined);
  let serial = 100;
  const send = (method: string, params: Json): Json => {
    bridge.fromClient(JSON.stringify({ id: ++serial, method, params }) + "\n");
    return JSON.parse(native.filter((line) => !line.includes("nexus-effort-")).at(-1)!) as Json;
  };
  const receive = (packet: Json): void => bridge.fromNative(JSON.stringify(packet) + "\n");
  /** One request and the vendor's answer, as the client gets it. */
  const ask = (method: string, result: Json, params: Json = {}): Json => { send(method, params); receive({ id: serial, result }); return (JSON.parse(client.at(-1)!) as Json).result; };
  const config = (over: Json = {}): Json => ask("config/read", { config: { model: "test", ...over } }).config;
  const list = (data: Json[] = [], nextCursor: string | null = null): string[] => ask("permissionProfile/list", { data, nextCursor }).data.map((entry: Json) => entry.id);
  /** The panel is on `name`'s mode; `granted` is the mode a person confirmed. */
  const panel = (name: CodexModeName | null, granted: CodexModeName | null = name, revision = "r1"): void =>
    bridge.setApproval(name ? { revision, codex: target(name) } : null, granted ? { codex: codexGrantValue(target(granted)) } : {});
  send("initialize", { clientInfo: { name: "codex_vscode" }, capabilities: experimental ? { experimentalApi: true } : {} });
  receive({ id: serial, result: { userAgent: "codex_vscode/0.0.0", codexHome: "x" } });
  return { bridge, native, client, send, receive, ask, config, list, panel };
}

describe("what the webview reads", () => {
  it.each(NAMES)("shows %s as the default, with a list entry the webview accepts", (name) => {
    const s = codex();
    s.panel(name);
    const config = s.config();
    expect(config.default_permissions).toBe(name);
    expect(config.permissions).toEqual({ [name]: { extends: CODEX_MODE_NAMES[name].profile } });
    expect(s.list([{ id: ":workspace", allowed: true }])).toEqual([":workspace", name]);
  });
  it.each(["Nexus Auto", "Nexus Fully automated"] as const)("shows no %s label without a grant that covers a new chat", (name) => {
    for (const granted of [null, "Nexus Manual"] as const) {
      const s = codex();
      s.panel(name, granted);
      expect(s.config()).toEqual({ model: "test" });
      expect(s.list()).toEqual([]);
    }
  });
  it("needs no grant for Manual", () => {
    const s = codex();
    s.panel("Nexus Manual", null);
    expect(s.config().default_permissions).toBe("Nexus Manual");
  });
  it("shows nothing when the panel sets no mode, or the client cannot send a profile", () => {
    const off = codex();
    expect(off.config()).toEqual({ model: "test" });
    const old = codex(false);
    old.panel("Nexus Manual");
    expect(old.config()).toEqual({ model: "test" });
  });
  it.each(NAMES)("does not add %s when the server does not allow its base profile, on any page", (name) => {
    const s = codex();
    s.panel(name);
    const denied = [{ id: CODEX_MODE_NAMES[name].profile, allowed: false }];
    expect(s.list(denied, "more")).toEqual([CODEX_MODE_NAMES[name].profile]);
    expect(s.list()).toEqual([]);
    expect(s.config()).toEqual({ model: "test" });
    expect(s.list([{ id: CODEX_MODE_NAMES[name].profile, allowed: true }])).toEqual([CODEX_MODE_NAMES[name].profile, name]);
  });
  it("adds the list entry to the last page only", () => {
    const s = codex();
    s.panel("Nexus Manual");
    expect(s.list([], "next")).toEqual([]);
  });
  it("leaves a profile the person defined with the same name alone, and shows no label", () => {
    const s = codex();
    s.panel("Nexus Manual");
    const mine = { "Nexus Manual": { extends: ":read-only" } };
    expect(s.config({ default_permissions: "Nexus Manual", permissions: mine })).toEqual({ model: "test", default_permissions: "Nexus Manual", permissions: mine });
    expect(s.list([{ id: "Nexus Manual", allowed: true }])).toEqual(["Nexus Manual"]);
    for (const method of ["thread/start", "turn/start"]) { expect(s.send(method, { permissions: "Nexus Manual" }).params.permissions).toBe("Nexus Manual"); }
  });
  it.each([
    ["Nexus Manual", { default_permissions: ":read-only" }],
    ["Nexus Manual", { sandbox_mode: "read-only" }],
    ["Nexus Manual", { approval_policy: "untrusted" }],
    ["Nexus Manual", { approval_policy: { granular: {} } }],
    ["Nexus Manual", { sandbox_mode: "something-new" }],
    ["Nexus Manual", { profile: "p", profiles: { p: { sandbox_mode: "read-only" } } }],
    ["Nexus Manual", { profile: "p", profiles: { p: { default_permissions: "careful" } } }],
    ["Nexus Auto", { approvals_reviewer: "user" }],
    ["Nexus Fully automated", { sandbox_mode: "workspace-write" }],
    ["Nexus Fully automated", { approval_policy: "on-request" }],
    ["Nexus Fully automated", { default_permissions: ":workspace" }],
  ])("shows no %s label over a config that is stricter or unknown: %j", (name, set) => {
    const s = codex();
    s.panel(name as CodexModeName);
    expect(s.config(set)).toEqual({ model: "test", ...set });
    expect(s.list()).toEqual([]);
  });
  it.each([
    ["Nexus Manual", { approval_policy: "on-request", sandbox_mode: "workspace-write", approvals_reviewer: "user", default_permissions: ":workspace" }],
    ["Nexus Auto", { approval_policy: "never", sandbox_mode: "danger-full-access", approvals_reviewer: "guardian_subagent", default_permissions: null }],
  ])("shows %s over a config that is no stricter", (name, set) => {
    const s = codex();
    s.panel(name as CodexModeName);
    expect(s.config(set).default_permissions).toBe(name);
  });
  it("leaves the person's own default profile alone", () => {
    const s = codex();
    s.panel("Nexus Manual");
    expect(s.config({ default_permissions: "careful" }).default_permissions).toBe("careful");
    expect(s.list()).toEqual([]);
  });
});

describe("what reaches the server", () => {
  const fixture = read("fixtures/codex-permission-fields.json");
  const labeled = WRAPPER_CONTRACT.codex.labelledRequests as Record<string, readonly string[]>;
  /** Fields the server itself validates against a fixed set of values: a profile name cannot travel in them. */
  const VALUE_ONLY = ["approvalPolicy", "approvalsReviewer", "sandbox", "sandboxPolicy"];
  const carrying: Record<string, Json> = {
    permissions: { permissions: "Nexus Fully automated" },
    config: { config: { default_permissions: "Nexus Auto", permissions: { "Nexus Auto": { extends: ":workspace" } }, "permissions.Nexus Manual.extends": ":workspace", model: "test" } },
    permissionProfile: { command: ["ls"], permissionProfile: "Nexus Fully automated" },
    keyPath: { keyPath: "default_permissions", value: "Nexus Auto", mergeStrategy: "replace" },
    edits: { edits: [{ keyPath: "permissions.\"Nexus Auto\".extends", value: ":workspace", mergeStrategy: "replace" }] },
  };

  it("covers every method and field of the pinned protocol schema that can carry permissions", () => {
    const fields = Object.fromEntries(Object.entries(fixture.methods as Record<string, string[]>)
      .map(([method, names]) => [method, names.filter((name) => !VALUE_ONLY.includes(name))])
      .filter(([, names]) => (names as string[]).length));
    expect(fields).toEqual(Object.fromEntries(Object.entries(labeled).map(([method, names]) => [method, [...names].sort()])));
    // A new Codex build: generate the fixture again (see codex-permission-fields.mjs).
    expect(fixture.build).toBe(read("real-clients/versions.json").codex.version);
  });

  const cases = Object.entries(labeled).flatMap(([method, fields]) => fields.map((field) => [method, field] as const));
  it.each(cases)("sends no Nexus name in %s %s, with or without a label shown", (method, field) => {
    for (const mode of [null, "Nexus Manual"] as const) {
      const s = codex();
      s.panel(mode);
      const sent = JSON.stringify(s.send(method, structuredClone(carrying[field]!)));
      expect(sent).not.toContain("Nexus ");
    }
  });

  it.each([["Nexus Manual", ":workspace", MANUAL], ["Nexus Auto", ":workspace", AUTO], ["Nexus Fully automated", ":danger-full-access", FULL]] as const)(
    "runs a granted %s with Codex's own values", (name, profile, values) => {
      const s = codex();
      s.panel(name);
      for (const method of ["thread/start", "thread/resume", "thread/fork", "turn/start", "thread/settings/update"]) {
        const params = s.send(method, { threadId: "t", permissions: name, approvalPolicy: "never" }).params;
        expect(params).toEqual({ threadId: "t", permissions: profile, ...values });
      }
    });

  // An older name runs the stricter of its mode and the panel's, under the panel mode's grant.
  it.each([["Nexus Auto", "Nexus Manual", MANUAL], ["Nexus Fully automated", "Nexus Manual", MANUAL], ["Nexus Fully automated", "Nexus Auto", AUTO], ["Nexus Auto", "Nexus Fully automated", AUTO], ["Nexus Manual", "Nexus Fully automated", MANUAL]] as const)(
    "runs %s with the panel on %s as the stricter of the two", (said, mode, values) => {
      const s = codex();
      s.panel(mode);
      expect(s.send("thread/start", { permissions: said }).params).toEqual({ permissions: ":workspace", ...values });
      expect(s.send("command/exec", { permissionProfile: said }).params).toEqual({ permissionProfile: ":workspace" });
    });
  it.each([["Nexus Fully automated", "Nexus Auto"], ["Nexus Auto", "Nexus Fully automated"]] as const)("runs %s as Manual when the panel is on %s without its grant", (said, mode) => {
    const s = codex();
    s.panel(mode, "Nexus Manual");
    expect(s.send("thread/start", { permissions: said }).params).toEqual({ permissions: ":workspace", ...MANUAL });
  });
  // One mode's grant covers a mode listed before it, so none of those may be looser in any field.
  it("lists the modes from strictest to loosest", () => {
    const rank = (values: readonly string[], value: string): number => values.indexOf(value);
    NAMES.forEach((name, i) => {
      for (const later of NAMES.slice(i + 1).map((other) => CODEX_MODE_NAMES[other])) {
        const own = CODEX_MODE_NAMES[name];
        expect(rank(["on-request", "never"], own.approvalPolicy)).toBeLessThanOrEqual(rank(["on-request", "never"], later.approvalPolicy));
        expect(rank(["workspace-write", "danger-full-access"], own.sandbox)).toBeLessThanOrEqual(rank(["workspace-write", "danger-full-access"], later.sandbox));
        // A mode that never asks has nothing to review, so its reviewer bounds no other one.
        if (later.approvalPolicy !== "never") { expect(rank(["user", "auto_review"], own.reviewer)).toBeLessThanOrEqual(rank(["user", "auto_review"], later.reviewer)); }
      }
    });
  });

  it("leaves any other Nexus name, which is the person's own, untouched", () => {
    const s = codex();
    s.panel("Nexus Fully automated");
    for (const [method, params] of [["thread/start", { permissions: "Nexus Turbo" }], ["command/exec", { permissionProfile: "Nexus Turbo" }],
      ["config/value/write", { keyPath: "default_permissions", value: "Nexus Turbo", mergeStrategy: "replace" }],
      ["config/batchWrite", { edits: [{ keyPath: "permissions.Nexus Turbo", value: { extends: ":read-only" }, mergeStrategy: "replace" }, { keyPath: "default_permissions", value: "careful", mergeStrategy: "replace" }] }]] as const) {
      const sent = s.send(method, structuredClone(params));
      expect(sent.method).toBe(method);
      expect(sent.params).toMatchObject(params);
    }
  });

  it.each([
    ["Nexus Fully automated", { approvalPolicy: "untrusted" }, { permissions: ":danger-full-access", approvalPolicy: "untrusted", approvalsReviewer: "user" }],
    ["Nexus Auto", { approvalsReviewer: "user" }, { permissions: ":workspace", approvalPolicy: "on-request", approvalsReviewer: "user" }],
    ["Nexus Manual", { sandbox: "read-only" }, { sandbox: "read-only", ...MANUAL }],
    ["Nexus Manual", { sandboxPolicy: { type: "readOnly" } }, { sandboxPolicy: { type: "readOnly" }, ...MANUAL }],
    ["Nexus Manual", { sandbox: "danger-full-access", approvalPolicy: "never" }, { permissions: ":workspace", ...MANUAL }],
  ])("keeps a stricter value stated beside %s: %j", (name, stated, forwarded) => {
    const s = codex();
    s.panel(name as CodexModeName);
    expect(s.send("sandboxPolicy" in stated ? "turn/start" : "thread/start", { permissions: name, ...stated }).params).toEqual(forwarded);
  });

  it("maps a name the client only copied into its config, and drops the copy", () => {
    const s = codex();
    s.panel("Nexus Manual");
    expect(s.send("thread/start", { config: { default_permissions: "Nexus Manual", permissions: { "Nexus Manual": {} } } }).params)
      .toEqual({ config: {}, permissions: ":workspace", ...MANUAL });
  });

  it("keeps replacing an advertised name after the feature is switched off", () => {
    const s = codex();
    s.panel("Nexus Fully automated");
    expect(s.config().default_permissions).toBe("Nexus Fully automated");
    s.panel(null, null, "r2");
    expect(s.send("turn/start", { threadId: "t", permissions: "Nexus Fully automated" }).params).toEqual({ threadId: "t", permissions: ":workspace", ...MANUAL });
  });

  it("writes no Nexus profile to config.toml, and keeps the other edits", () => {
    const s = codex();
    s.panel("Nexus Manual");
    const other = { keyPath: "model", value: "test", mergeStrategy: "replace" };
    const batch = s.send("config/batchWrite", { edits: [
      { keyPath: "default_permissions", value: "Nexus Manual", mergeStrategy: "replace" },
      { keyPath: "permissions", value: { "Nexus Manual": { extends: ":workspace" }, careful: {} }, mergeStrategy: "upsert" },
      other,
    ] });
    expect(batch.params.edits).toEqual([{ keyPath: "permissions", value: { careful: {} }, mergeStrategy: "upsert" }, other]);
    const single = s.send("config/value/write", { keyPath: "permissions.Nexus Auto", value: {}, mergeStrategy: "replace", expectedVersion: "v" });
    expect([single.method, single.params]).toEqual(["config/batchWrite", { edits: [], expectedVersion: "v" }]);
    const own = { keyPath: "default_permissions", value: ":workspace", mergeStrategy: "replace" };
    expect(s.send("config/value/write", own)).toMatchObject({ method: "config/value/write", params: own });
  });
});

describe("the mode that runs", () => {
  const start = (s: ReturnType<typeof codex>, permissions: string): void => {
    const sent = s.send("thread/start", { permissions });
    s.receive({ id: sent.id, result: { thread: { id: "t" }, approvalPolicy: sent.params.approvalPolicy, approvalsReviewer: sent.params.approvalsReviewer, sandbox: { type: sent.params.permissions === ":workspace" ? "workspaceWrite" : "dangerFullAccess" } } });
  };

  it("is the stricter panel mode over a built-in pick, as before", () => {
    const s = codex();
    s.panel("Nexus Manual");
    expect(s.send("thread/start", { permissions: ":danger-full-access", approvalPolicy: "never" }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request" });
  });
  it("is never looser than the name, even when the panel is looser", () => {
    const s = codex();
    s.panel("Nexus Fully automated");
    expect(s.send("thread/start", { permissions: "Nexus Manual" }).params).toEqual({ permissions: ":workspace", ...MANUAL });
  });
  it("still takes a pick from Codex's own menu in an open chat", () => {
    const s = codex();
    s.panel("Nexus Fully automated");
    start(s, "Nexus Fully automated");
    s.send("turn/start", { threadId: "t", permissions: "Nexus Fully automated" });
    expect(s.send("turn/start", { threadId: "t", permissions: ":workspace", approvalPolicy: "on-request" }).params.permissions).toBe(":workspace");
    expect(s.send("turn/start", { threadId: "t", permissions: ":workspace", approvalPolicy: "on-request" }).params.approvalPolicy).toBe("on-request");
  });
  it("does not read the same name, mapped down after the panel changed, as a pick", () => {
    const s = codex();
    s.panel("Nexus Fully automated");
    start(s, "Nexus Fully automated");
    s.send("turn/start", { threadId: "t", permissions: "Nexus Fully automated" });
    s.panel("Nexus Manual", "Nexus Manual", "r1");
    expect(s.send("turn/start", { threadId: "t", permissions: "Nexus Fully automated" }).params).toMatchObject({ permissions: ":workspace", ...MANUAL });
    // The chat still follows the panel: confirmed again, the chat's built-in pick is judged by the panel once more.
    expect(s.send("turn/start", { threadId: "t", permissions: ":danger-full-access", approvalPolicy: "never" }).params.permissions).toBe(":workspace");
  });
});

// Codex's webview lets a saved pick from its own menu override an open chat only while the chat's profile id is missing
// or starts with ":" (read from builds 26.1215.41732 and 26.1218.51550). The relay names the profile in what it shows.
describe("the mode name on an open chat", () => {
  const A = "01a2a7da-65b7-7072-9a7c-12ac6810fdd8", B = "01a2a7da-be05-7f50-8051-7e08fa5edd33", C = "01a2a7da-ffff-7000-8000-000000000000";
  const SANDBOX: Record<string, string> = { "read-only": "readOnly", "workspace-write": "workspaceWrite", "danger-full-access": "dangerFullAccess" };
  const profile = (id: string | null): Json | null => id === null ? null : { id, extends: null };
  /** The server's own values for one mode. */
  const vendor = (name: CodexModeName): Json => {
    const mode = CODEX_MODE_NAMES[name];
    return { approvalPolicy: mode.approvalPolicy, approvalsReviewer: mode.reviewer === "user" ? "user" : "guardian_subagent", sandboxPolicy: { type: SANDBOX[mode.sandbox] }, activePermissionProfile: profile(mode.profile) };
  };
  const rest = { model: "test", modelProvider: "openai", cwd: "c:\\work" };

  function chats(name: CodexModeName) {
    const s = codex();
    s.panel(name);
    /** A `thread/start`, `thread/resume` or `thread/fork` answer; returns the profile id the webview gets. */
    const open = (chat: string, values: Json = vendor(name), method = "thread/start"): string | null => {
      const { sandboxPolicy, ...rest_ } = values;
      return s.ask(method, { thread: { id: chat }, ...rest, reasoningEffort: "low", serviceTier: null, ...rest_, sandbox: sandboxPolicy }, method === "thread/start" ? {} : { threadId: method === "thread/fork" ? A : chat }).activePermissionProfile?.id ?? null;
    };
    const messages = (): Json[] => s.client.map((line) => JSON.parse(line) as Json);
    /** The settings messages the webview got for one chat, oldest first. */
    const told = (chat: string): Json[] => messages().filter((packet) => packet.method === "thread/settings/updated" && packet.params.threadId === chat).map((packet) => packet.params.threadSettings);
    const lastId = (chat: string): string | null | undefined => told(chat).at(-1)?.activePermissionProfile?.id ?? (told(chat).length ? null : undefined);
    const report = (chat: string, values: Json): void => s.receive({ method: "thread/settings/updated", params: { threadId: chat, threadSettings: { ...rest, effort: "low", collaborationMode: { mode: "default" }, ...values } } });
    const relayed = (chat: string): Json[] => s.native.map((line) => JSON.parse(line) as Json).filter((packet) => String(packet.id).startsWith("nexus-effort-") && packet.params.threadId === chat && packet.params.approvalPolicy);
    /** The chats the relay has on record as picked. */
    const picks = (): string[] => [...(s.bridge as unknown as { threads: Map<string, Json> }).threads].filter(([, state]) => state.approval?.manual).map(([id]) => id);
    return { s, open, told, lastId, report, relayed, picks };
  }

  it.each(NAMES)("names %s in a start, resume and fork answer and in a settings report, the null profile included", (name) => {
    const { open, lastId, report } = chats(name);
    expect(open(A)).toBe(name);
    expect(open(B, vendor(name), "thread/resume")).toBe(name);
    expect(open(C, vendor(name), "thread/fork")).toBe(name);
    for (const id of [CODEX_MODE_NAMES[name].profile, null]) {
      report(A, { ...vendor(name), activePermissionProfile: profile(id) });
      expect(lastId(A)).toBe(name);
    }
  });
  it.each([
    ["another policy", { approvalPolicy: "on-failure" }],
    ["another sandbox", { sandboxPolicy: { type: "readOnly" } }],
    ["a sandbox of no known strictness", { sandboxPolicy: { type: "externalSandbox" } }],
    ["another reviewer", { approvalsReviewer: "guardian_subagent" }],
    ["no reviewer", { approvalsReviewer: undefined }],
    ["no policy", { approvalPolicy: undefined }],
    ["a person's own profile", { activePermissionProfile: profile("team") }],
  ])("passes on %s unchanged", (_name, over) => {
    const { s, open, told, report } = chats("Nexus Manual");
    const values = { ...vendor("Nexus Manual"), ...over };
    expect(open(A, values)).toBe(values.activePermissionProfile?.id);
    report(A, values);
    expect(told(A)).toHaveLength(1);
    expect(s.client.at(-1)).not.toContain("Nexus");
  });
  it("gives no name the panel may not show: no grant, or a profile of the person's own with that name", () => {
    const ungranted = chats("Nexus Manual");
    ungranted.s.panel("Nexus Auto", null, "r2");
    expect(ungranted.open(A, vendor("Nexus Auto"))).toBe(":workspace");
    const own = chats("Nexus Manual");
    own.s.list([{ id: "Nexus Manual", allowed: true }]);
    expect(own.open(A)).toBe(":workspace");
    own.report(A, { ...vendor("Nexus Manual"), activePermissionProfile: profile("Nexus Manual") });
    expect(own.lastId(A)).toBe("Nexus Manual");
    expect(own.s.send("turn/start", { threadId: A, permissions: "Nexus Manual" }).params.permissions).toBe("Nexus Manual");
  });

  // What the webview sends once the chat is named: no saved pick, at most the chat's own profile id.
  it.each(["Ask over Full", "Ask over Auto", "Full over Manual", "Full over Auto"].map((label, index) => [label, (["Nexus Fully automated", "Nexus Auto", "Nexus Manual", "Nexus Auto"] as const)[index]!] as const))("keeps turn 2 in the panel's mode with a saved pick: %s", (_label, name) => {
    const { s, open, report, lastId, picks } = chats(name);
    expect(open(A)).toBe(name);
    s.send("turn/start", { threadId: A, input: [] });
    report(A, vendor(name));
    expect(lastId(A)).toBe(name);
    const sent = s.send("turn/start", { threadId: A, input: [], permissions: name }).params;
    const mode = CODEX_MODE_NAMES[name];
    expect(sent).toMatchObject({ permissions: mode.profile, approvalPolicy: mode.approvalPolicy });
    expect(JSON.stringify(sent)).not.toContain("Nexus");
    expect(picks()).toEqual([]);
  });
  it("leaves a pick made in one chat in that chat", () => {
    const { s, open, told, report, lastId, picks } = chats("Nexus Fully automated");
    for (const chat of [A, B, C]) { open(chat); report(chat, vendor("Nexus Fully automated")); }
    s.send("thread/settings/update", { threadId: B, approvalPolicy: "on-request", approvalsReviewer: "user", permissions: ":workspace" });
    report(B, vendor("Nexus Manual"));
    expect([lastId(A), lastId(B), lastId(C)]).toEqual(["Nexus Fully automated", ":workspace", "Nexus Fully automated"]);
    expect([told(A).length, told(C).length]).toEqual([1, 1]);
    expect(picks()).toEqual([B]);
  });

  // Measured in the editor on 5f98c0367: a pick of "Ask for approval" in one chat outlived later panel choices.
  const ASK = { approvalPolicy: "on-request", approvalsReviewer: "user", permissions: ":workspace" };
  /** Three open chats under Fully automated, a pick in B, then a new confirmed panel choice. */
  function afterPick(to: CodexModeName) {
    const c = chats("Nexus Fully automated");
    const turn = (chat: string, values: Json = {}): Json => { const sent = c.s.send("turn/start", { threadId: chat, input: [], ...values }); c.s.receive({ id: sent.id, result: {} }); return sent.params; };
    for (const chat of [A, B, C]) { c.open(chat); turn(chat); c.report(chat, vendor("Nexus Fully automated")); }
    const pick = c.s.send("thread/settings/update", { threadId: B, ...ASK });
    c.s.receive({ id: pick.id, result: {} });
    c.report(B, vendor("Nexus Manual"));
    c.s.bridge.setApproval({ revision: "r2", codex: target(to) }, { codex: codexGrantValue(target(to)) }, {}, { codex: Date.now() + 1 });
    /** The server accepts every update the relay has sent and reports the new settings. */
    const answered = new Set<string>();
    const accept = (report = true): void => {
      for (const chat of [A, B, C]) {
        for (const packet of c.relayed(chat)) {
          if (answered.has(packet.id)) { continue; }
          answered.add(packet.id);
          c.s.receive({ id: packet.id, result: {} });
          if (report) { c.report(chat, { ...vendor(to), activePermissionProfile: null }); }
        }
      }
    };
    return { ...c, turn, accept };
  }
  it.each(["Nexus Fully automated", "Nexus Auto"] as const)("applies a new confirmed choice of %s to every open chat after a pick in one of them", (to) => {
    const { turn, accept, lastId, picks } = afterPick(to);
    accept();
    expect([lastId(A), lastId(B), lastId(C)]).toEqual([to, to, to]);
    const mode = CODEX_MODE_NAMES[to];
    for (const chat of [A, B, C]) {
      expect(turn(chat, { permissions: to })).toMatchObject({ permissions: mode.profile, approvalPolicy: mode.approvalPolicy, approvalsReviewer: mode.reviewer === "user" ? "user" : "guardian_subagent" });
    }
    expect(picks()).toEqual([]);
  });
  // The webview may send a turn before it has seen the chat's new settings: it still states the saved pick.
  it.each([["before the relay's update is answered", false], ["after it, before the settings report", true]] as const)("keeps the saved pick for one turn sent %s, records no pick and sends the panel's mode again", (_name, answeredFirst) => {
    for (const to of ["Nexus Fully automated", "Nexus Auto"] as const) {
      for (const chat of [A, B]) {
        const { s, turn, accept, report, lastId, picks, relayed } = afterPick(to);
        if (answeredFirst) { accept(false); }
        const sent = s.send("turn/start", { threadId: chat, input: [], ...ASK });
        expect(sent.params).toMatchObject(ASK);
        accept(false);
        const before = relayed(chat).length;
        s.receive({ id: sent.id, result: {} });
        report(chat, vendor("Nexus Manual"));
        expect(picks()).toEqual([]);
        expect(relayed(chat)).toHaveLength(before + 1);
        accept();
        expect(lastId(chat)).toBe(to);
        expect(turn(chat, { permissions: to })).toMatchObject({ permissions: CODEX_MODE_NAMES[to].profile });
      }
    }
  });
  it("still counts a pick made with its own settings update right after a new panel choice", () => {
    const { s, turn, accept, picks, relayed } = afterPick("Nexus Fully automated");
    accept();
    const pick = s.send("thread/settings/update", { threadId: A, ...ASK });
    s.receive({ id: pick.id, result: {} });
    const before = relayed(A).length;
    expect(turn(A, ASK)).toMatchObject(ASK);
    expect(picks()).toEqual([A]);
    expect(relayed(A)).toHaveLength(before);
  });

  /** Open chats and the server, stepping a fake clock: a pick counts only when made after the panel's choice. */
  function live(from: CodexModeName) {
    vi.useFakeTimers();
    const c = chats(from), answered = new Set<string>();
    const tick = (): void => { vi.advanceTimersByTime(10); };
    let revision = 1, mode = from;
    /** The server accepts every update the relay has sent and reports the new settings. */
    const accept = (): void => {
      for (const chat of [A, B, C]) {
        for (const packet of c.relayed(chat)) {
          if (answered.has(packet.id)) { continue; }
          answered.add(packet.id);
          c.s.receive({ id: packet.id, result: {} });
          c.report(chat, { ...vendor(mode), activePermissionProfile: null });
        }
      }
    };
    const choose = (to: CodexModeName): void => {
      tick(); mode = to;
      c.s.bridge.setApproval({ revision: `r${++revision}`, codex: target(to) }, to === "Nexus Manual" ? {} : { codex: codexGrantValue(target(to)) }, {}, { codex: Date.now() });
      tick(); accept();
    };
    /** What Codex's `config/read` answers once Nexus has written `of`'s values. */
    const read = (of: CodexModeName): void => { const values = CODEX_MODE_NAMES[of]; c.s.config({ approval_policy: values.approvalPolicy, sandbox_mode: values.sandbox, approvals_reviewer: values.reviewer }); };
    const turn = (chat: string, values: Json = {}): Json => { const sent = c.s.send("turn/start", { threadId: chat, input: [], ...values }); c.s.receive({ id: sent.id, result: {} }); return sent.params; };
    return { ...c, accept, choose, read, tick, turn };
  }
  const EVERY = [A, B, C];
  /** The editor run on 052d11817: Full, "Ask for approval" picked in B, the panel to Manual, then to Full again. */
  function measured() {
    const c = live("Nexus Fully automated");
    for (const chat of EVERY) { c.open(chat); c.turn(chat); c.report(chat, vendor("Nexus Fully automated")); }
    const pick = c.s.send("thread/settings/update", { threadId: B, ...ASK });
    c.s.receive({ id: pick.id, result: {} });
    c.report(B, vendor("Nexus Manual"));
    c.tick();
    c.read("Nexus Manual");
    c.choose("Nexus Fully automated");
    return c;
  }
  /** A blank chat's `thread/start` after the client was given the default, and the server's answer to what was forwarded. */
  function start(c: ReturnType<typeof live>, chat: string, params: Json, name: CodexModeName = "Nexus Manual"): Json {
    const sent = c.s.send("thread/start", params);
    const full = sent.params.approvalPolicy === "never";
    const { sandboxPolicy, ...values } = vendor(full ? "Nexus Fully automated" : name);
    c.s.receive({ id: sent.id, result: { ...values, sandbox: sandboxPolicy, model: "test", thread: { id: chat } } });
    return sent.params;
  }
  const blank = (mode: CodexModeName) => { const c = live(mode); expect(c.s.config().default_permissions).toBe(mode); return c; };

  it.each(["Nexus Fully automated", "Nexus Auto"] as const)("records Ask picked in a blank chat under %s and never loosens it", (mode) => {
    const c = blank(mode);
    expect(start(c, A, ASK)).toMatchObject(ASK);
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.report(A, vendor("Nexus Manual"));
    for (const _turn of [2, 3]) { expect(c.turn(A)).not.toHaveProperty("approvalPolicy"); c.report(A, vendor("Nexus Manual")); }
    expect(c.picks()).toEqual([A]);
    expect(c.relayed(A)).toEqual([]);
    expect(c.lastId(A) ?? ":workspace").toBe(":workspace");
    vi.useRealTimers();
  });
  it("keeps it with an effort update that is never answered, and through a resume", () => {
    const c = blank("Nexus Fully automated");
    c.s.bridge.setModels("test", new Map([["test", ["low", "medium", "high"]]]));
    c.s.bridge.setEffort("high", "e1");
    start(c, A, ASK);
    vi.advanceTimersByTime(60_000);
    c.turn(A, ASK);
    c.report(A, vendor("Nexus Manual"));
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.turn(A);
    expect(c.relayed(A)).toEqual([]);
    vi.useRealTimers();
  });
  it.each(["Nexus Fully automated", "Nexus Auto"] as const)("ends that pick at the next panel choice after %s", (mode) => {
    const c = blank(mode);
    start(c, A, ASK);
    c.turn(A, ASK);
    c.report(A, vendor("Nexus Manual"));
    c.choose("Nexus Manual");
    c.choose(mode);
    expect(c.relayed(A).at(-1)!.params.approvalPolicy).toBe(CODEX_MODE_NAMES[mode].approvalPolicy);
    expect(c.picks()).toEqual([]);
    expect(c.lastId(A)).toBe(mode);
    vi.useRealTimers();
  });
  it.each(["Nexus Fully automated", "Nexus Auto"] as const)("gives a new chat with no menu use the %s it was shown", (mode) => {
    const c = blank(mode);
    const values = CODEX_MODE_NAMES[mode];
    expect(start(c, A, { permissions: mode }, mode)).toMatchObject({ permissions: values.profile, approvalPolicy: values.approvalPolicy });
    expect(c.picks()).toEqual([]);
    vi.useRealTimers();
  });
  it.each([
    ["an ephemeral helper", { permissions: ":read-only", ephemeral: true }],
    ["a helper with its own thread source", { permissions: ":read-only", threadSource: "mcp_extension_host" }],
    ["a start that states nothing ranked", { approvalPolicy: { granular: {} } }],
    ["a looser value", { approvalPolicy: "never", permissions: ":danger-full-access" }],
  ])("records no pick for %s", (_name, params) => {
    const c = blank("Nexus Manual");
    start(c, A, params);
    expect(c.picks()).toEqual([]);
    vi.useRealTimers();
  });
  it("records the composer's own thread source", () => {
    const c = blank("Nexus Fully automated");
    start(c, A, { ...ASK, threadSource: "user" });
    expect(c.picks()).toEqual([A]);
    vi.useRealTimers();
  });
  it.each([
    ["a stricter value in config.toml", (c: ReturnType<typeof live>) => { expect(c.s.config({ approval_policy: "on-request" }).default_permissions).toBeUndefined(); }],
    ["no config read answered yet", () => undefined],
  ])("keeps Ask picked in a blank chat with no name shown (%s): first turn and resume", (_name, before) => {
    const c = live("Nexus Fully automated");
    before(c);
    start(c, A, ASK);
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.report(A, vendor("Nexus Manual"));
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.turn(A);
    expect(c.picks().concat(c.relayed(A))).toEqual([]);
    c.choose("Nexus Manual");
    c.choose("Nexus Fully automated");
    expect(c.relayed(A).at(-1)!.params.approvalPolicy).toBe("never");
    vi.useRealTimers();
  });
  it("keeps it when the grant arrives later", () => {
    const c = live("Nexus Fully automated");
    c.s.panel("Nexus Fully automated", null);
    start(c, A, ASK);
    c.s.panel("Nexus Fully automated");
    c.turn(A, ASK);
    c.report(A, vendor("Nexus Manual"));
    c.turn(A);
    expect(c.relayed(A)).toEqual([]);
    vi.useRealTimers();
  });
  it("keeps it with no name shown and an effort update that is never answered", () => {
    const c = live("Nexus Fully automated");
    c.s.config({ approval_policy: "on-request" });
    c.s.bridge.setModels("test", new Map([["test", ["low", "medium", "high"]]]));
    c.s.bridge.setEffort("high", "e1");
    start(c, A, ASK);
    vi.advanceTimersByTime(60_000);
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.turn(A);
    expect(c.relayed(A)).toEqual([]);
    vi.useRealTimers();
  });

  it("does not keep a pick from a start that a new panel choice overtook", () => {
    const c = blank("Nexus Fully automated");
    const sent = c.s.send("thread/start", ASK);
    c.choose("Nexus Fully automated");
    const { sandboxPolicy, ...values } = vendor("Nexus Manual");
    c.s.receive({ id: sent.id, result: { ...values, sandbox: sandboxPolicy, model: "test", thread: { id: A } } });
    expect(c.picks()).toEqual([]);
    expect(c.relayed(A).at(-1)!.params.approvalPolicy).toBe("never");
    vi.useRealTimers();
  });
  it("records no pick for Full picked in a blank chat under Nexus Auto", () => {
    const c = blank("Nexus Auto");
    start(c, A, { approvalPolicy: "never", permissions: ":danger-full-access", approvalsReviewer: "user" });
    expect(c.picks()).toEqual([]);
    vi.useRealTimers();
  });
  it.each(NAMES)("takes %s off an open chat once the panel sets no mode", (name) => {
    const { s, open, lastId, report } = chats(name);
    expect(open(A)).toBe(name);
    s.panel(null);
    expect(lastId(A)).not.toBe(name);
    report(A, vendor(name));
    expect(lastId(A)).not.toBe(name);
  });
  it("records the Ask turn when its answer comes before the answer to the relay's earlier update", () => {
    const c = live("Nexus Fully automated");
    c.open(A, vendor("Nexus Manual"));
    const update = c.relayed(A)[0]!;
    expect(update.params.approvalPolicy).toBe("never");
    c.turn(A, ASK);
    c.s.receive({ id: update.id, result: {} });
    expect((c.s.bridge as unknown as { threads: Map<string, Json> }).threads.get(A)).toMatchObject({ policy: "on-request", sandbox: "workspace-write" });
    vi.useRealTimers();
  });

  it("names open chats after the panel returns, with the config last read still the earlier mode's", () => {
    const { lastId } = measured();
    expect(EVERY.map(lastId)).toEqual(EVERY.map(() => "Nexus Fully automated"));
    vi.useRealTimers();
  });
  it("keeps the name and records no pick when a turn that states no approval follows a stale one", () => {
    const { s, accept, read, turn, report, lastId, picks, relayed } = measured();
    read("Nexus Fully automated");
    // The stale turn: the server reports its values, answers it, and takes the relay's update.
    const stale = s.send("turn/start", { threadId: A, input: [], ...ASK });
    report(A, vendor("Nexus Manual"));
    s.receive({ id: stale.id, result: {} });
    accept();
    expect(lastId(A)).toBe("Nexus Fully automated");
    const before = relayed(A).length;
    // The next turn states nothing and stays so: the chat already holds the panel's values.
    expect(turn(A)).not.toHaveProperty("approvalPolicy");
    expect(picks()).toEqual([]);
    // Any later event runs the relay's withdrawal of names.
    report(C, vendor("Nexus Fully automated"));
    expect(lastId(A)).toBe("Nexus Fully automated");
    expect(relayed(A)).toHaveLength(before);
    vi.useRealTimers();
  });
  it("still sends the panel's mode again when the stale turn follows a turn that states nothing", () => {
    const { s, accept, turn, report, lastId, picks } = measured();
    turn(A);
    const stale = s.send("turn/start", { threadId: A, input: [], ...ASK });
    report(A, vendor("Nexus Manual"));
    s.receive({ id: stale.id, result: {} });
    accept();
    expect(picks()).toEqual([]);
    expect(lastId(A)).toBe("Nexus Fully automated");
    vi.useRealTimers();
  });
  it.each([
    ["Nexus Manual", "Nexus Fully automated"], ["Nexus Manual", "Nexus Auto"], ["Nexus Fully automated", "Nexus Manual"], ["Nexus Fully automated", "Nexus Auto"],
  ] as const)("goes by the chat, not by a config read as %s, under %s", (stale, to) => {
    const { open, choose, read, turn, lastId } = live(stale);
    open(A);
    read(stale);
    choose(to);
    expect(lastId(A)).toBe(to);
    // A turn that carries the name runs the panel's mode, never looser, whatever was last read.
    const mode = CODEX_MODE_NAMES[to];
    expect(turn(A, { permissions: to })).toMatchObject({ permissions: mode.profile, approvalPolicy: mode.approvalPolicy, approvalsReviewer: mode.reviewer === "user" ? "user" : "guardian_subagent" });
    expect(turn(A, { permissions: "Nexus Fully automated" })).toMatchObject({ permissions: mode.profile, approvalPolicy: mode.approvalPolicy });
    vi.useRealTimers();
  });
  it("gives an open chat no name whose base profile the server does not allow", () => {
    const { s, open } = chats("Nexus Fully automated");
    s.list([{ id: ":danger-full-access", allowed: false }]);
    expect(open(A)).toBe(":danger-full-access");
  });

  /** A new chat whose `thread/start` states "Ask for approval", with the server's answer. */
  function startAsk(c: ReturnType<typeof live>): void {
    const sent = c.s.send("thread/start", { ...ASK });
    expect(sent.params).toMatchObject(ASK);
    c.s.receive({ id: sent.id, result: { thread: { id: A }, ...rest, approvalPolicy: "on-request", approvalsReviewer: "user", sandbox: { type: "workspaceWrite", writableRoots: [] }, activePermissionProfile: profile(":workspace") } });
  }
  const loose = (params: Json): boolean => params.approvalPolicy === "never" || JSON.stringify(params).includes("dangerFullAccess");
  it("never runs a new chat set to Ask looser on a later turn that states nothing", () => {
    const c = live("Nexus Fully automated");
    startAsk(c);
    // The pick is on record from the start, so no update of the relay's goes out.
    expect(c.relayed(A)).toEqual([]);
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.report(A, vendor("Nexus Manual"));
    for (const _turn of [2, 3]) { expect(loose(c.turn(A))).toBe(false); }
    expect(c.lastId(A)).toBe(":workspace");
    c.tick();
    c.choose("Nexus Fully automated");
    expect(c.lastId(A)).toBe("Nexus Fully automated");
    vi.useRealTimers();
  });
  it("never loosens a resumed chat again on silent turns after a turn states Ask over an accepted update", () => {
    const c = live("Nexus Fully automated");
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.accept();
    expect(c.lastId(A)).toBe("Nexus Fully automated");
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.report(A, vendor("Nexus Manual"));
    for (const _turn of [2, 3]) { expect(loose(c.turn(A))).toBe(false); }
    expect(c.relayed(A)).toHaveLength(1);
    expect(c.lastId(A)).toBe(":workspace");
    vi.useRealTimers();
  });
  it("leaves a chat at its own value when the loosening update is refused, and shows that value", () => {
    const c = live("Nexus Fully automated");
    // A chat that already holds Ask, with no pick on record: the relay sends it the panel's mode.
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.s.receive({ id: c.relayed(A).at(-1)!.id, error: { code: -32000, message: "refused" } });
    c.turn(A, ASK);
    c.report(A, vendor("Nexus Manual"));
    for (const _turn of [2, 3]) { expect(loose(c.turn(A))).toBe(false); }
    expect(c.lastId(A)).toBe(":workspace");
    vi.useRealTimers();
  });
  it.each([["refused", true], ["still unanswered", false]] as const)("tightens a turn that states nothing when the update to Manual is %s", (_name, refused) => {
    const c = live("Nexus Fully automated");
    c.open(A);
    c.tick();
    c.s.panel("Nexus Manual", null, "r2");
    if (refused) { c.s.receive({ id: c.relayed(A).at(-1)!.id, error: { code: -32000, message: "refused" } }); }
    expect(c.turn(A)).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    vi.useRealTimers();
  });
  it("hands review back to the person on a turn that states nothing", () => {
    const c = live("Nexus Auto");
    c.open(A);
    c.s.panel("Nexus Manual", null, "r2");
    expect(c.turn(A)).toMatchObject({ approvalsReviewer: "user" });
    vi.useRealTimers();
  });
  it("does not tighten a value a person picked in the chat", () => {
    const c = live("Nexus Manual");
    c.open(A);
    c.tick();
    const pick = c.s.send("thread/settings/update", { threadId: A, approvalPolicy: "never", permissions: ":danger-full-access" });
    c.s.receive({ id: pick.id, result: {} });
    const sent = c.turn(A);
    expect(sent).not.toHaveProperty("approvalPolicy");
    expect(sent).not.toHaveProperty("sandboxPolicy");
    vi.useRealTimers();
  });
  it.each(NAMES)("fills nothing into a turn or resume of a chat that is not on record, under %s", (name) => {
    const { s } = chats(name);
    for (const method of ["turn/start", "thread/resume"]) {
      const sent = s.send(method, { threadId: C }).params;
      expect(sent).not.toHaveProperty("approvalPolicy");
      expect(sent).not.toHaveProperty("sandbox");
      expect(sent).not.toHaveProperty("sandboxPolicy");
    }
  });
  it("loosens a resumed chat by its own update after the answer, not on the request", () => {
    const { s, open, relayed } = chats("Nexus Fully automated");
    expect(s.send("thread/resume", { threadId: A }).params).not.toHaveProperty("approvalPolicy");
    open(A, vendor("Nexus Manual"), "thread/resume");
    expect(relayed(A).at(-1)!.params).toMatchObject({ approvalPolicy: "never" });
  });
  it.each(["a config read", "a profile list"])("goes on translating a name it has shown, and takes it off, when %s then shows a profile of the person's own", (source) => {
    const { s, open, lastId } = chats("Nexus Manual");
    expect(open(A)).toBe("Nexus Manual");
    if (source === "a config read") { s.config({ permissions: { "Nexus Manual": { extends: ":danger-full-access" } } }); } else { s.list([{ id: "Nexus Manual", allowed: true }]); }
    expect(lastId(A)).toBe(":workspace");
    // The person's profile may allow less than the panel: the name then runs read-only.
    expect(s.send("turn/start", { threadId: A, permissions: "Nexus Manual" }).params).toMatchObject({ permissions: ":read-only", approvalPolicy: "on-request" });
    expect(s.send("command/exec", { permissionProfile: "Nexus Manual", command: ["x"] }).params.permissionProfile).toBe(":read-only");
  });
  it("takes the name off at once when the chat's own accepted update runs other values", () => {
    const { s, open, told, lastId } = chats("Nexus Manual");
    expect(open(A)).toBe("Nexus Manual");
    const pick = s.send("thread/settings/update", { threadId: A, approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    s.receive({ id: pick.id, result: {} });
    expect(lastId(A)).toBe(null);
    expect(told(A).at(-1)).toMatchObject({ approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
  });
  it("sends back the model, effort and folder an accepted turn set, not the ones from before", () => {
    const { s, open, told } = chats("Nexus Fully automated");
    open(A);
    const turn = s.send("turn/start", { threadId: A, input: [], model: "other", effort: "high", cwd: "c:\\else", approvalPolicy: "on-request", permissions: ":read-only" });
    s.receive({ id: turn.id, result: {} });
    expect(told(A).at(-1)).toMatchObject({ model: "other", effort: "high", cwd: "c:\\else", approvalPolicy: "on-request", sandboxPolicy: { type: "readOnly" }, activePermissionProfile: { id: ":read-only" } });
  });
  const roots = (writableRoots: string[]): Json => ({ type: "workspaceWrite", writableRoots, networkAccess: false, excludeTmpdirEnvVar: false, excludeSlashTmp: false });
  // Codex lists every further folder of a window here, so a chat in a two-folder window must still be named.
  it("names a chat whose workspace has further writable folders, as reported and as a turn states them", () => {
    const { s, open, told } = chats("Nexus Manual");
    expect(open(A, { ...vendor("Nexus Manual"), sandboxPolicy: roots(["c:\\second"]) })).toBe("Nexus Manual");
    expect(open(B, { ...vendor("Nexus Manual"), sandboxPolicy: roots([]) })).toBe("Nexus Manual");
    const sent = s.send("turn/start", { threadId: B, input: [], approvalPolicy: "on-request", sandboxPolicy: roots(["c:\\second"]) });
    s.receive({ id: sent.id, result: {} });
    expect(told(B)).toEqual([]);
  });
  it("sends back the folders an accepted turn stated, not the ones reported before", () => {
    const { s, open, told } = chats("Nexus Manual");
    open(A);
    const sent = s.send("turn/start", { threadId: A, input: [], approvalPolicy: "untrusted", sandboxPolicy: roots(["c:\\second"]) });
    s.receive({ id: sent.id, result: {} });
    expect(told(A).at(-1)!.sandboxPolicy).toEqual(roots(["c:\\second"]));
  });
  // Measured in the editor on 48ccb10a2: Ask picked in a chat, the panel to Manual, and the chip stayed "Ask for approval".
  it("names a chat that already has the panel's values once a panel choice has cleared its pick", () => {
    const { s, open, lastId, report, picks, relayed } = chats("Nexus Fully automated");
    open(B);
    const pick = s.send("thread/settings/update", { threadId: B, ...ASK });
    s.receive({ id: pick.id, result: {} });
    report(B, vendor("Nexus Manual"));
    expect(lastId(B)).toBe(":workspace");
    // As the extension sends Manual: no grant, and so no time of choice to measure the old pick against.
    s.panel("Nexus Manual", null, "r2");
    expect(picks()).toEqual([]);
    expect(relayed(B)).toEqual([]);
    expect(lastId(B)).toBe("Nexus Manual");
  });
  it("gives no name to a chat whose pick still counts, also when its values equal the panel's", () => {
    const { s, open, lastId, picks } = chats("Nexus Manual");
    open(A);
    for (const values of [{ approvalPolicy: "untrusted" }, ASK]) {
      const pick = s.send("thread/settings/update", { threadId: A, ...values });
      s.receive({ id: pick.id, result: {} });
    }
    s.config();
    expect(picks()).toEqual([A]);
    expect(lastId(A)).toBe(":workspace");
  });
  it("gives no name while an update of the relay's for that chat is unanswered", () => {
    const c = live("Nexus Fully automated");
    // A chat holding Manual's values: the relay sends it Full, and the panel is back on Manual before the answer.
    c.open(A, vendor("Nexus Manual"), "thread/resume");
    c.tick();
    c.s.panel("Nexus Manual", null, "r2");
    expect(c.lastId(A)).not.toBe("Nexus Manual");
    c.accept();
    c.accept();
    expect(c.relayed(A).at(-1)!.params).toMatchObject({ approvalPolicy: "on-request" });
    vi.useRealTimers();
  });
  it("keeps an empty folder list in the workspace policy of its own that it tells the webview", () => {
    const c = live("Nexus Fully automated");
    c.open(A);
    c.s.panel("Nexus Manual", null, "r2");
    c.s.receive({ id: c.relayed(A).at(-1)!.id, result: {} });
    expect(c.told(A).at(-1)!.sandboxPolicy).toEqual({ type: "workspaceWrite", writableRoots: [] });
    vi.useRealTimers();
  });

  const STRICTER = [["policy", { approvalPolicy: "untrusted" }], ["sandbox", { sandboxPolicy: { type: "readOnly" } }], ["reviewer", { approvalsReviewer: "user" }]] as const;
  it.each(STRICTER)("records no pick for a stricter %s stated beside a name, and sends the panel's mode after that turn", (_field, stricter) => {
    for (const name of ["Nexus Auto", "Nexus Fully automated"] as const) {
      const c = live(name);
      c.open(A);
      c.turn(A, { approvalPolicy: CODEX_MODE_NAMES[name].approvalPolicy, permissions: CODEX_MODE_NAMES[name].profile });
      c.accept();
      const before = c.relayed(A).length, sent = c.turn(A, { permissions: name, ...stricter });
      expect(sent).toMatchObject(stricter);
      expect(c.picks()).toEqual([]);
      // Under Full the reviewer beside the name is the panel's own, so there is nothing to send back.
      if (_field !== "reviewer" || name === "Nexus Auto") { expect(c.relayed(A)).toHaveLength(before + 1); }
      c.accept();
      expect(c.lastId(A) ?? name).toBe(name);
      c.s.send("thread/start", { permissions: name, ...stricter });
      expect(c.picks()).toEqual([]);
      vi.useRealTimers();
    }
  });

  /** A blank chat started under the panel's own name, before its first turn. */
  const opened = (name: CodexModeName): ReturnType<typeof live> => {
    const c = live(name);
    const sent = c.s.send("thread/start", { permissions: name }), mode = CODEX_MODE_NAMES[name];
    c.s.receive({ id: sent.id, result: { thread: { id: A }, model: "test", approvalPolicy: mode.approvalPolicy, approvalsReviewer: sent.params.approvalsReviewer, sandbox: { type: SANDBOX[mode.sandbox] }, activePermissionProfile: profile(mode.profile) } });
    return c;
  };
  it.each(["Nexus Fully automated", "Nexus Auto"] as const)("records a pick when the first turn of a chat started as %s states Ask, and never loosens it", (name) => {
    const c = opened(name);
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.accept();
    for (const _turn of [2, 3]) {
      expect(c.turn(A)).not.toHaveProperty("approvalPolicy");
      c.accept();
    }
    expect(c.picks()).toEqual([A]);
    expect(c.relayed(A)).toEqual([]);
    vi.useRealTimers();
  });
  // A new panel choice after the start: the first turn may still carry a saved pick, as on any open chat.
  it("records no pick on that first turn once the panel has moved again", () => {
    const c = opened("Nexus Fully automated");
    c.choose("Nexus Auto");
    c.turn(A, ASK);
    expect(c.picks()).toEqual([]);
    vi.useRealTimers();
  });
  it("hands review to the person when a first turn restates an older reviewer and the grant is gone", () => {
    const c = live("Nexus Auto");
    c.choose("Nexus Fully automated");
    const sent = c.s.send("thread/start", { permissions: "Nexus Auto" });
    c.s.receive({ id: sent.id, result: { thread: { id: A }, model: "test", ...AUTO, sandbox: { type: "workspaceWrite" }, activePermissionProfile: profile(":workspace") } });
    c.s.panel("Nexus Fully automated", null, "r2");
    expect(c.turn(A, { ...AUTO, permissions: ":workspace" })).toMatchObject({ approvalsReviewer: "user" });
    vi.useRealTimers();
  });

  // Measured in the editor on 48ccb10a2: under Fully automated the chip read "Approve for me" and the person reviewed.
  const APPROVE = { approvalPolicy: "on-request", approvalsReviewer: "guardian_subagent", permissions: ":workspace" };
  /** A blank chat under a granted Fully automated in which "Approve for me" was picked, after three turns. */
  const approving = (): ReturnType<typeof live> => {
    const c = live("Nexus Fully automated");
    const sent = c.s.send("thread/start", APPROVE);
    expect(sent.params).toMatchObject(APPROVE);
    c.s.receive({ id: sent.id, result: { thread: { id: A }, model: "test", ...AUTO, approvalsReviewer: "guardian_subagent", sandbox: { type: "workspaceWrite" }, activePermissionProfile: profile(":workspace") } });
    for (const _turn of [1, 2, 3]) { expect(c.turn(A, APPROVE)).toMatchObject(APPROVE); c.accept(); }
    return c;
  };
  it("runs \"Approve for me\" picked under Fully automated, records the pick and sends no update", () => {
    const c = approving();
    // A turn that states nothing keeps the reviewer the chat holds.
    expect(c.turn(A)).not.toHaveProperty("approvalsReviewer");
    expect(c.picks()).toEqual([A]);
    expect(c.s.native.filter((line) => line.includes("nexus-effort-") && line.includes("approvalsReviewer"))).toEqual([]);
    vi.useRealTimers();
  });
  it.each(["Nexus Manual", "Nexus Auto"] as const)("clears that pick when the panel moves to %s, and names the chat once it holds the new values", (to) => {
    const c = approving();
    c.choose(to);
    expect(c.picks()).toEqual([]);
    expect(c.lastId(A)).toBe(to);
    expect(c.turn(A, APPROVE)).toMatchObject({ approvalsReviewer: to === "Nexus Manual" ? "user" : "guardian_subagent" });
    vi.useRealTimers();
  });
  it("hands review to the person when the grant for Fully automated is gone", () => {
    const c = approving();
    c.s.panel("Nexus Fully automated", null, "r1");
    expect(c.turn(A, APPROVE)).toMatchObject({ approvalsReviewer: "user" });
    vi.useRealTimers();
  });
  it("keeps the person reviewing in a chat that chose Ask with its own update", () => {
    const c = live("Nexus Fully automated");
    c.open(A);
    c.tick();
    const pick = c.s.send("thread/settings/update", { threadId: A, ...ASK });
    c.s.receive({ id: pick.id, result: {} });
    expect(c.turn(A, APPROVE)).toMatchObject({ approvalsReviewer: "user" });
    vi.useRealTimers();
  });

  // The webview carries a pick made in one chat into the next turn of other chats that show no Nexus name.
  const ASKED = { approvalPolicy: "on-request", approvalsReviewer: "user", sandbox: { type: "workspaceWrite" }, activePermissionProfile: profile(":workspace") };
  it("keeps the person reviewing in a blank chat that picked Ask, when a later turn states \"Approve for me\"", () => {
    const c = live("Nexus Fully automated");
    const sent = c.s.send("thread/start", ASK);
    c.s.receive({ id: sent.id, result: { thread: { id: A }, model: "test", ...ASKED } });
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    expect(c.turn(A, APPROVE)).toMatchObject({ approvalsReviewer: "user" });
    vi.useRealTimers();
  });
  it("keeps the person reviewing in a chat with a stored Ask pick, on a new relay's resume and turn", () => {
    const s = codex(), target_ = target("Nexus Fully automated");
    // A pick kept from an earlier relay arrives in the grant's list of chats left out.
    s.bridge.setApproval({ revision: "r1", codex: target_ }, { codex: codexGrantValue(target_) }, { codex: [A] }, { codex: 1 });
    // Before the relay has a record of the chat, and after it.
    expect(s.send("thread/resume", { threadId: A, ...APPROVE }).params).toMatchObject({ approvalsReviewer: "user" });
    s.receive({ id: (JSON.parse(s.native.at(-1)!) as Json).id, result: { thread: { id: A }, model: "test", ...ASKED } });
    expect(s.send("turn/start", { threadId: A, input: [], ...APPROVE }).params).toMatchObject({ approvalsReviewer: "user" });
  });

  const RANK = (name: CodexModeName): number => NAMES.indexOf(name);
  const MOVES = [["Nexus Manual", "Nexus Fully automated"], ["Nexus Fully automated", "Nexus Auto"], ["Nexus Fully automated", "Nexus Manual"], ["Nexus Auto", "Nexus Fully automated"]] as const;
  /** The settings the server holds for a request's values, by its own names. */
  const applied = (sent: Json): Json => ({ approvalPolicy: sent.approvalPolicy, approvalsReviewer: sent.approvalsReviewer, sandbox: { type: sent.permissions === ":workspace" ? "workspaceWrite" : "dangerFullAccess" }, activePermissionProfile: profile(sent.permissions) });
  const values = (name: CodexModeName): Json => { const mode = CODEX_MODE_NAMES[name]; return { approvalPolicy: mode.approvalPolicy, approvalsReviewer: mode.reviewer === "user" ? "user" : "guardian_subagent" }; };
  it.each(MOVES.flatMap(([from, to]) => [[from, to, "the name"], [from, to, "the values"]] as const))("runs the first message of a blank chat opened under %s, with the panel moved to %s, in the stricter mode and follows the panel after it (turn 1 states %s)", (from, to, stated) => {
    const c = live(from);
    expect(c.s.config().default_permissions).toBe(from);
    c.choose(to);
    const first = RANK(from) < RANK(to) ? from : to, ran = CODEX_MODE_NAMES[first];
    const start = c.s.send("thread/start", { permissions: from });
    expect(start.params).toEqual({ permissions: ran.profile, ...values(first) });
    c.s.receive({ id: start.id, result: { thread: { id: A }, model: "test", ...applied(start.params) } });
    const answer = c.s.client.map((line) => JSON.parse(line) as Json).find((packet) => packet.id === start.id)!;
    expect(answer.result.activePermissionProfile).toEqual(profile(first));
    // The first message was built before the chat's new settings arrived.
    const turn1 = c.turn(A, stated === "the name" ? { permissions: from } : { permissions: ran.profile, ...values(first) });
    expect(turn1).toMatchObject({ permissions: ran.profile, ...values(first) });
    c.accept();
    expect(c.picks()).toEqual([]);
    expect(c.lastId(A) ?? first).toBe(to);
    if (first !== to) { expect(c.relayed(A).at(-1)!.params).toMatchObject({ approvalPolicy: CODEX_MODE_NAMES[to].approvalPolicy }); }
    expect(c.turn(A, { permissions: to })).toMatchObject({ permissions: CODEX_MODE_NAMES[to].profile, ...values(to) });
    expect(c.picks()).toEqual([]);
    expect(c.lastId(A) ?? first).toBe(to);
    vi.useRealTimers();
  });
  // Measured in the editor on 152b63b9f: the client re-reads the config on send, so the reviewer beside an older name can
  // be the new mode's. The chat then starts as Ask, and its first turn restates that.
  const startedAsAsk = (answer: Json = {}): ReturnType<typeof live> => {
    const c = live("Nexus Auto");
    c.choose("Nexus Fully automated");
    const start = c.s.send("thread/start", { permissions: "Nexus Auto", approvalsReviewer: "user" });
    expect(start.params).toEqual(ASK);
    c.s.receive({ id: start.id, result: { thread: { id: A }, model: "test", ...applied(start.params), ...answer } });
    return c;
  };
  it("records no pick when a first turn restates the values its chat started with, stricter than its name", () => {
    const c = startedAsAsk();
    expect(c.turn(A, ASK)).toMatchObject(ASK);
    c.accept();
    expect(c.picks()).toEqual([]);
    expect(c.relayed(A).at(-1)!.params).toMatchObject({ approvalPolicy: "never", sandboxPolicy: { type: "dangerFullAccess" } });
    expect(c.lastId(A)).toBe("Nexus Fully automated");
    vi.useRealTimers();
  });
  it.each([
    ["states read-only", {}, { ...ASK, permissions: ":read-only" }, false],
    ["states a reviewer the start answer left out", { approvalsReviewer: undefined }, ASK, false],
    ["follows an Ask pick sent as the chat's own update", {}, ASK, true],
  ] as const)("keeps the pick of a chat started as Ask under an older name when its first turn %s", (_case, answer, stated, update) => {
    const c = startedAsAsk(answer);
    if (update) { const pick = c.s.send("thread/settings/update", { threadId: A, ...ASK }); c.s.receive({ id: pick.id, result: {} }); }
    const before = c.relayed(A).length;
    expect(c.turn(A, stated)).toMatchObject(stated);
    c.accept();
    expect(c.picks()).toEqual([A]);
    expect(c.relayed(A)).toHaveLength(before);
    vi.useRealTimers();
  });
  it("lets no name through in a list or in a profile object, and translates one on thread/startAeon", () => {
    const { s } = chats("Nexus Manual");
    expect(s.send("some/newMethod", { steps: [{ permissions: "Nexus Fully automated" }], activePermissionProfile: { id: "Nexus Auto" } }).params)
      .toEqual({ steps: [{ permissions: ":read-only" }], activePermissionProfile: { id: ":read-only" } });
    expect(s.send("thread/startAeon", { permissions: "Nexus Manual" }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request" });
  });

  const MESSAGE = { clientUserMessageId: "m1", messageThreadId: "g1" };
  it("treats turn/addUserMessage as a turn: translated, tightened, and recorded once it starts one", () => {
    const c = live("Nexus Fully automated");
    c.open(A);
    c.tick();
    c.s.panel("Nexus Manual", null, "r2");
    expect(c.s.send("turn/addUserMessage", { threadId: A, ...MESSAGE }).params).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" }, ...MESSAGE });
    expect(c.s.send("turn/addUserMessage", { threadId: A, permissions: "Nexus Manual", ...MESSAGE }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request" });
    vi.useRealTimers();
  });
  it.each([["started", ":read-only"], ["steered", "Nexus Manual"], ["duplicate", "Nexus Manual"]] as const)("records a user message's values only when its answer says %s", (admissionOutcome, shown) => {
    const { s, open, lastId } = chats("Nexus Manual");
    open(A);
    const sent = s.send("turn/addUserMessage", { threadId: A, approvalPolicy: "on-request", permissions: ":read-only", ...MESSAGE });
    s.receive({ id: sent.id, result: { turn: { id: "t1" }, admissionOutcome, clientUserMessageId: "m1" } });
    expect(lastId(A) ?? "Nexus Manual").toBe(shown);
  });
  it("treats thread/startAeon as thread/start: filled under the grant, and its chat recorded and named", () => {
    const { s } = chats("Nexus Fully automated");
    expect(s.send("thread/startAeon", {}).params).toMatchObject({ approvalPolicy: "never", sandbox: "danger-full-access" });
    const { sandboxPolicy, ...values } = vendor("Nexus Fully automated");
    expect(s.ask("thread/startAeon", { thread: { id: B }, ...rest, ...values, sandbox: sandboxPolicy }).activePermissionProfile.id).toBe("Nexus Fully automated");
  });
  it("sends back a cleared service tier, not the one reported before", () => {
    const { s, open, told, report } = chats("Nexus Fully automated");
    open(A);
    report(A, { ...vendor("Nexus Fully automated"), serviceTier: "priority" });
    const sent = s.send("turn/start", { threadId: A, input: [], serviceTier: null, approvalPolicy: "on-request", permissions: ":read-only" });
    s.receive({ id: sent.id, result: {} });
    expect(told(A).at(-1)!.serviceTier).toBeNull();
  });
  it("does not replace a profile the relay does not know with a sandbox of its own", () => {
    const c = live("Nexus Fully automated");
    c.open(A);
    c.turn(A, { permissions: "team" });
    c.tick();
    c.s.panel("Nexus Manual", null, "r2");
    expect(c.turn(A)).not.toHaveProperty("sandboxPolicy");
    vi.useRealTimers();
  });
  it("keeps the later turn's values when the earlier turn is answered last", () => {
    const c = live("Nexus Fully automated");
    c.open(A);
    const first = c.s.send("turn/start", { threadId: A, input: [], ...ASK });
    const second = c.s.send("turn/start", { threadId: A, input: [], approvalPolicy: "never", permissions: ":danger-full-access" });
    c.s.receive({ id: second.id, result: {} });
    c.s.receive({ id: first.id, result: {} });
    c.tick();
    c.s.panel("Nexus Manual", null, "r2");
    expect(c.turn(A)).toMatchObject({ approvalPolicy: "on-request", sandboxPolicy: { type: "workspaceWrite" } });
    vi.useRealTimers();
  });

  const note = (s: ReturnType<typeof codex>): { note: string | null; acked: boolean } => (s.bridge as unknown as { threads: Map<string, { approval: { note: string | null; acked: boolean } }> }).threads.get(A)!.approval;
  /** Every profile id the webview was given for the chat. */
  const ids = (told: Json[]): (string | null)[] => told.map((settings) => settings.activePermissionProfile?.id ?? null);
  // Measured in the editor on bec3edd2f: the name went as soon as the panel moved, and the chip read the saved pick while the chat still ran the old mode.
  it.each([["Nexus Fully automated", "Nexus Manual"], ["Nexus Manual", "Nexus Fully automated"], ["Nexus Fully automated", "Nexus Auto"]] as const)("keeps %s on an open chat until the server has accepted %s, then names that", (from, to) => {
    const { s, open, told, lastId, report, relayed } = chats(from);
    open(A);
    report(A, vendor(from));
    // The new target first; the grant for it, where one is needed, arrives after.
    s.panel(to, from, "r2");
    expect(lastId(A)).toBe(from);
    s.panel(to, to, "r2");
    expect(lastId(A)).toBe(from);
    // The answer alone, before any settings report.
    s.receive({ id: relayed(A).at(-1)!.id, result: {} });
    expect(lastId(A)).toBe(to);
    report(A, { ...vendor(to), activePermissionProfile: null });
    expect(ids(told(A)).every((id) => id === from || id === to)).toBe(true);
  });
  it("runs a turn that still carries the old name no looser than the new mode, and without its grant as Manual", () => {
    const { s, open } = chats("Nexus Fully automated");
    open(A);
    s.panel("Nexus Auto", "Nexus Fully automated", "r2");
    expect(s.send("turn/start", { threadId: A, permissions: "Nexus Fully automated" }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request", approvalsReviewer: "user" });
    s.panel("Nexus Auto", "Nexus Auto", "r2");
    expect(s.send("turn/start", { threadId: A, permissions: "Nexus Manual" }).params).toMatchObject({ approvalsReviewer: "user" });
    s.panel("Nexus Manual", null, "r3");
    expect(s.send("turn/start", { threadId: A, permissions: "Nexus Fully automated" }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request", approvalsReviewer: "user" });
  });
  it.each([["refused", (s: ReturnType<typeof codex>, id: string) => s.receive({ id, error: { code: -32000, message: "refused" } })], ["unanswered", () => vi.advanceTimersByTime(6_000)]] as const)("keeps the name of what the chat runs when the relay's update is %s, and says it differs", (_name, end) => {
    vi.useFakeTimers();
    const { s, open, lastId, relayed } = chats("Nexus Fully automated");
    expect(open(A)).toBe("Nexus Fully automated");
    s.panel("Nexus Manual", null, "r2");
    end(s, relayed(A).at(-1)!.id as string);
    expect(lastId(A) ?? "Nexus Fully automated").toBe("Nexus Fully automated");
    expect(note(s).acked).toBe(false);
    vi.useRealTimers();
  });
  it("keeps the name when the grant ends, and runs a turn that carries it as Manual", () => {
    const { s, open, lastId, report } = chats("Nexus Fully automated");
    expect(open(A)).toBe("Nexus Fully automated");
    report(A, vendor("Nexus Fully automated"));
    s.panel("Nexus Fully automated", null);
    expect(lastId(A)).toBe("Nexus Fully automated");
    expect(s.send("turn/start", { threadId: A, permissions: "Nexus Fully automated" }).params).toMatchObject({ permissions: ":workspace", approvalPolicy: "on-request" });
  });
  it("ends an earlier mode's name at a pick in the chat, also a pick of the same values", () => {
    const { s, open, lastId } = chats("Nexus Fully automated");
    open(A);
    s.panel("Nexus Auto", "Nexus Fully automated", "r2");
    const pick = s.send("thread/settings/update", { threadId: A, approvalPolicy: "never", approvalsReviewer: "user", permissions: ":danger-full-access" });
    s.receive({ id: pick.id, result: {} });
    expect(lastId(A)).toBe(":danger-full-access");
  });
  it("keeps an earlier mode's name on a chat that is resumed before the server has the new one", () => {
    const { s, open } = chats("Nexus Fully automated");
    open(A);
    s.panel("Nexus Auto", "Nexus Fully automated", "r2");
    expect(open(A, vendor("Nexus Fully automated"), "thread/resume")).toBe("Nexus Fully automated");
  });
  it("takes the name off when an accepted turn runs other values before the server reports them", () => {
    const { s, open, lastId } = chats("Nexus Fully automated");
    open(A);
    const turn = s.send("turn/start", { threadId: A, input: [], approvalPolicy: "on-request", permissions: ":read-only" });
    s.receive({ id: turn.id, result: {} });
    expect(lastId(A)).toBe(":read-only");
  });

  it.each([
    ["Nexus Fully automated", "Nexus Auto", "Nexus Auto"],
    ["Nexus Fully automated", "Nexus Manual", "Nexus Manual"],
    ["Nexus Manual", "Nexus Fully automated", "Nexus Manual"],
  ] as const)("runs a turn that says %s under %s as %s, and records no pick", (said, current, run) => {
    const { s, open, picks } = chats(said);
    open(A);
    s.send("turn/start", { threadId: A, input: [] });
    s.panel(current, current, "r2");
    const sent = s.send("turn/start", { threadId: A, input: [], permissions: said }).params;
    const mode = CODEX_MODE_NAMES[run];
    expect(sent).toMatchObject({ permissions: mode.profile, approvalPolicy: mode.approvalPolicy });
    expect(picks()).toEqual([]);
  });
  it("turns a name in a request the relay does not know into read-only", () => {
    const { s } = chats("Nexus Fully automated");
    for (const key of ["permissions", "permissionProfile"]) {
      expect(s.send("review/start", { threadId: A, [key]: "Nexus Fully automated" }).params[key]).toBe(":read-only");
    }
    const nested = s.send("review/start", { threadId: A, config: { default_permissions: "Nexus Manual" }, target: { permissions: "Nexus Auto", title: "Nexus Manual" } }).params;
    expect(nested).toMatchObject({ config: { default_permissions: ":read-only" }, target: { permissions: ":read-only", title: "Nexus Manual" } });
  });
});
