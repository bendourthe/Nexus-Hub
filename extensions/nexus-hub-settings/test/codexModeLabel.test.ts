/** Label-only Codex mode names: the webview reads a Nexus name, the server only ever gets Codex's own values. */
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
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
  const labelled = WRAPPER_CONTRACT.codex.labelledRequests as Record<string, readonly string[]>;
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
    expect(fields).toEqual(Object.fromEntries(Object.entries(labelled).map(([method, names]) => [method, [...names].sort()])));
    // A new Codex build: generate the fixture again (see codex-permission-fields.mjs).
    expect(fixture.build).toBe(read("real-clients/versions.json").codex.version);
  });

  const cases = Object.entries(labelled).flatMap(([method, fields]) => fields.map((field) => [method, field] as const));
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

  it.each([["Nexus Auto", "Nexus Manual"], ["Nexus Fully automated", "Nexus Manual"], ["Nexus Fully automated", "Nexus Auto"]])(
    "runs %s as Manual when the panel is on %s", (said, mode) => {
      const s = codex();
      s.panel(mode as CodexModeName);
      expect(s.send("thread/start", { permissions: said }).params).toEqual({ permissions: ":workspace", ...MANUAL });
      expect(s.send("command/exec", { permissionProfile: said }).params).toEqual({ permissionProfile: ":workspace" });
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
