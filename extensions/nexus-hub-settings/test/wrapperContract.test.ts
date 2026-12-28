import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { PassThrough } from "node:stream";
import { fileURLToPath } from "node:url";
import { isDeepStrictEqual } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EffortProtocol, INITIALIZE_HOLD_CAP_MS, WRAPPER_CONTRACT, relayLines, resolveVendorBinary, unknownProtocol, vendorBinaryPath, type LiveState, type Provider } from "../src/liveEffortProxy";

// The wrapper sits between each vendor's extension and its native process. It may change exactly what
// WRAPPER_CONTRACT lists; every other line must come out byte-identical, in both directions.
const here = path.dirname(fileURLToPath(import.meta.url));
interface Transcript { provider: Provider; lines: { from: "client" | "native"; line: string }[] }
const transcript = (name: string): Transcript => JSON.parse(fs.readFileSync(path.join(here, "fixtures", "transcripts", name), "utf8")) as Transcript;
type Json = Record<string, any>;
const parse = (line: string): Json | undefined => { try { const value: unknown = JSON.parse(line); return value && typeof value === "object" ? value as Json : undefined; } catch { return undefined; } };
const ending = (line: string): string => /\r?\n$/.exec(line)?.[0] ?? "";

/** Runs a transcript through the protocol and returns, per input line, what was written in each direction. */
function replay(source: Transcript, effort: "high" | null) {
  const native: string[] = [], client: string[] = [], states: LiveState[] = [];
  const protocol = new EffortProtocol(source.provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state));
  if (effort) { protocol.setEffort(effort); }
  const steps = source.lines.map((entry) => {
    const before = { native: native.length, client: client.length };
    if (entry.from === "client") { protocol.fromClient(entry.line); } else { protocol.fromNative(entry.line); }
    return { ...entry, toNative: native.slice(before.native), toClient: client.slice(before.client) };
  });
  return { steps, native, client, states, protocol };
}
const injected = (line: string, provider: Provider): boolean => {
  const packet = parse(line);
  if (!packet) { return false; }
  const id = provider === "claude" ? packet.request_id : packet.id;
  const method = provider === "claude" ? packet.request?.subtype : packet.method;
  return typeof id === "string" && id.startsWith("nexus-effort-") && (WRAPPER_CONTRACT[provider].injectedRequests as readonly string[]).includes(method) && line.endsWith("\n");
};

afterEach(() => vi.useRealTimers());

describe.each(["codex-session.json", "claude-session.json"])("transcript %s", (name) => {
  const source = transcript(name);

  it("passes every line through byte-identical in both directions when no shared effort is set", () => {
    const { native, client } = replay(source, null);
    expect(Buffer.from(native.join(""))).toEqual(Buffer.from(source.lines.filter((entry) => entry.from === "client").map((entry) => entry.line).join("")));
    expect(Buffer.from(client.join(""))).toEqual(Buffer.from(source.lines.filter((entry) => entry.from === "native").map((entry) => entry.line).join("")));
  });

  it("changes only what the contract lists when a shared effort is set", () => {
    vi.useFakeTimers();
    const { steps, client } = replay(source, "high");
    const rewrittenRequests = source.provider === "codex" ? WRAPPER_CONTRACT.codex.rewrittenRequests as Record<string, string> : {};
    const changed: string[] = [];
    for (const step of steps) {
      if (step.from === "client") {
        // Nothing a client sends is ever answered by the wrapper.
        expect(step.toClient).toEqual([]);
        const forwarded = step.toNative.filter((line) => !injected(line, source.provider));
        expect(forwarded).toHaveLength(1);
        if (forwarded[0] === step.line) { continue; }
        const before = parse(step.line)!, after = parse(forwarded[0]!)!;
        expect(Object.keys(rewrittenRequests)).toContain(before.method);
        expect(rewrittenRequests[before.method]).toBe("params.config.model_reasoning_effort");
        expect(after.params.config.model_reasoning_effort).toBe("high");
        // Remove the one contract field from both sides: everything else, and the line ending, is unchanged.
        const strip = (packet: Json): Json => { const copy = structuredClone(packet); if (copy.params.config) { delete copy.params.config.model_reasoning_effort; if (!Object.keys(copy.params.config).length) { delete copy.params.config; } } return copy; };
        expect(isDeepStrictEqual(strip(after), strip(before))).toBe(true);
        expect(ending(forwarded[0]!)).toBe(ending(step.line));
        changed.push(before.method);
      } else {
        // The wrapper sends the vendor only its own listed requests.
        expect(step.toNative.every((line) => injected(line, source.provider))).toBe(true);
        for (const line of step.toClient) {
          if (line === step.line) { continue; }
          const before = parse(step.line)!, after = parse(line)!;
          expect(source.provider).toBe("codex");
          expect(before.result.config).toBeDefined();
          expect(after.result.config.model_reasoning_effort).toBe("high");
          expect(isDeepStrictEqual({ ...after, result: { ...after.result, config: { ...after.result.config, model_reasoning_effort: 0 } } }, { ...before, result: { ...before.result, config: { ...before.result.config, model_reasoning_effort: 0 } } })).toBe(true);
          expect(ending(line)).toBe(ending(step.line));
          changed.push("config/read");
        }
      }
    }
    // A held response is delayed, never altered or lost: after the cap every vendor line has reached the client.
    vi.advanceTimersByTime(INITIALIZE_HOLD_CAP_MS);
    const delivered = client.filter((line) => source.lines.some((entry) => entry.from === "native" && entry.line === line));
    const unchangedInputs = source.lines.filter((entry) => entry.from === "native" && !(source.provider === "codex" && parse(entry.line)?.result?.config));
    expect(delivered.slice().sort()).toEqual(unchangedInputs.map((entry) => entry.line).sort());
    expect(changed.sort()).toEqual(source.provider === "codex" ? ["config/read", "thread/start"] : []);
  });
});

describe.each(["codex-session.json", "claude-session.json"])("live Fast and approvals on transcript %s", (name) => {
  const source = transcript(name);
  const run = () => {
    const native: string[] = [], client: string[] = [];
    const protocol = new EffortProtocol(source.provider, (line) => native.push(line), (line) => client.push(line), () => undefined);
    // A stricter value and Fast off: the only values that need no grant. The codex transcript's client enables nothing experimental.
    protocol.setFast(false, false, "r1");
    protocol.setApproval({ revision: "a1", claude: "default", codex: { approvalPolicy: "on-request", sandbox: "read-only" } }, {});
    const steps = source.lines.map((entry) => {
      const before = { native: native.length, client: client.length };
      if (entry.from === "client") { protocol.fromClient(entry.line); } else { protocol.fromNative(entry.line); }
      return { ...entry, toNative: native.slice(before.native), toClient: client.slice(before.client) };
    });
    return { steps, native, client };
  };

  it("forwards every client line byte-identical and every vendor line untouched; only listed requests are injected", () => {
    const { steps } = run();
    for (const step of steps) {
      if (step.from === "client") {
        const forwarded = step.toNative.filter((line) => !injected(line, source.provider));
        expect(forwarded).toEqual([step.line]);
        expect(step.toClient).toEqual([]);
      } else {
        expect(step.toNative.every((line) => injected(line, source.provider))).toBe(true);
        expect(step.toClient).toEqual([step.line]);
      }
    }
  });

  it("sends only the fields the contract lists", () => {
    const { native } = run();
    for (const line of native.filter((entry) => injected(entry, source.provider))) {
      const packet = parse(line)!;
      if (source.provider === "claude") {
        const request = packet.request as Json;
        if (request.subtype === "apply_flag_settings") { for (const key of Object.keys(request.settings)) { expect(WRAPPER_CONTRACT.claude.flagSettings as readonly string[]).toContain(key); } }
        if (request.subtype === "set_permission_mode") { expect(Object.keys(request).sort()).toEqual(["mode", "subtype"]); }
      } else {
        for (const key of Object.keys(packet.params)) { expect(["threadId", ...WRAPPER_CONTRACT.codex.settingsUpdateFields]).toContain(key); }
      }
    }
  });
});

describe("protocol version check", () => {
  it("knows the documented initialize responses and names why another one is unknown", () => {
    expect(unknownProtocol("codex", { id: 1, result: { userAgent: "codex_vscode/0.173.0-alpha.4.1 (Windows 11; x86_64)" } })).toBeNull();
    expect(unknownProtocol("codex", { id: 1, error: { code: -1 } })).toBeNull();
    expect(unknownProtocol("codex", { id: 1, result: {} })).toBe("its initialize response has no userAgent");
    // The shape decides, not the version number: a newer major that answers the same way stays controlled.
    expect(unknownProtocol("codex", { id: 1, result: { userAgent: "codex_vscode/1.0.0" } })).toBeNull();
    expect(unknownProtocol("codex", { id: 1, result: { userAgent: "codex" } })).toBeNull();
    expect(unknownProtocol("codex", { id: 1, result: "ready" })).toBe("its initialize response has no userAgent");
    expect(unknownProtocol("claude", { type: "control_response", response: { request_id: "i", subtype: "success" } })).toBeNull();
    expect(unknownProtocol("claude", { type: "control_response", response: { request_id: "i", subtype: "error" } })).toBeNull();
    expect(unknownProtocol("claude", { type: "result", response: { request_id: "i" } })).toBe("its initialize response is not a control_response");
  });

  it.each([
    ["codex", { id: 1, method: "initialize", params: {} }, { id: 1, result: { serverInfo: { version: "2.4.0" } } }, { id: 2, method: "thread/start", params: { model: "m" } }, "Codex"],
    ["claude", { type: "control_request", request_id: "i", request: { subtype: "initialize" } }, { type: "control_response", response: { request_id: "i" } }, { type: "control_request", request_id: "x", request: { subtype: "interrupt" } }, "Claude Code"],
  ] as const)("passes all %s traffic through unchanged on an unknown version and says live switching is unavailable", (provider, initialize, reply, next, label) => {
    vi.useFakeTimers();
    const native: string[] = [], client: string[] = [], states: LiveState[] = [];
    const protocol = new EffortProtocol(provider, (line) => native.push(line), (line) => client.push(line), (state) => states.push(state));
    protocol.setEffort("high");
    const lines = [JSON.stringify(initialize) + "\n", JSON.stringify(reply) + "\r\n", JSON.stringify(next) + "\n"];
    protocol.fromClient(lines[0]!); protocol.fromNative(lines[1]!); protocol.fromClient(lines[2]!);
    protocol.setEffort("low"); protocol.fromNative('{"id":2,"result":{"config":{"model_reasoning_effort":"medium"}}}\n');
    vi.advanceTimersByTime(60_000);
    expect(native).toEqual([lines[0], lines[2]]);
    expect(client).toEqual([lines[1], '{"id":2,"result":{"config":{"model_reasoning_effort":"medium"}}}\n']);
    expect(states.at(-1)).toMatchObject({ applied: false, error: expect.stringContaining(`Live switching is unavailable: ${label} uses a protocol Nexus-Hub does not know`) });
    expect(states.at(-1)!.error).toContain("All traffic passes through unchanged.");
  });
});

describe("initialize hold", () => {
  const start = () => {
    const native: string[] = [], client: string[] = [];
    const protocol = new EffortProtocol("claude", (line) => native.push(line), (line) => client.push(line), () => undefined);
    protocol.setEffort("high");
    protocol.fromClient('{"type":"control_request","request_id":"i","request":{"subtype":"initialize"}}\n');
    const reply = '{"type":"control_response","response":{"request_id":"i","subtype":"success","response":{"models":[]}}}\r\n';
    protocol.fromNative(reply);
    return { native, client, protocol, reply };
  };
  const answer = (protocol: EffortProtocol, request: string, response: unknown): void => protocol.fromNative(JSON.stringify({ type: "control_response", response: { request_id: (JSON.parse(request) as Json).request_id, subtype: "success", response } }) + "\n");

  it("releases the vendor's response untouched once the effort is read back", () => {
    vi.useFakeTimers();
    const { native, client, protocol, reply } = start();
    expect(client).toEqual([]);
    answer(protocol, native[1]!, {});
    answer(protocol, native[2]!, { applied: { effort: "high", ultracode: false } });
    // The vendor's response comes first, untouched; the one line after it is the label redraw (sent without a session id before a first message).
    expect(client[0]).toBe(reply); expect(client).toHaveLength(2); expect(JSON.parse(client[1]!)).toMatchObject({ subtype: "session_metadata" });
    vi.advanceTimersByTime(INITIALIZE_HOLD_CAP_MS * 2);
    expect(client).toHaveLength(2);
  });

  it("caps the whole hold: a vendor that keeps answering slowly cannot delay its own response longer", () => {
    vi.useFakeTimers();
    const { native, client, protocol, reply } = start();
    // The apply is acknowledged just before its own timeout, and the read-back never comes: two requests, one cap.
    vi.advanceTimersByTime(4900);
    answer(protocol, native[1]!, {});
    expect(client).toEqual([]);
    vi.advanceTimersByTime(INITIALIZE_HOLD_CAP_MS - 4900 - 1);
    expect(client).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(client).toEqual([reply]);
  });
});

describe("line relay", () => {
  it("delivers every byte once, with each line's own ending, across chunk boundaries and without a final newline", async () => {
    const source = new PassThrough();
    const out: Buffer[] = []; let ended = 0;
    relayLines(source, (line) => out.push(Buffer.from(line, "utf8")), (bytes) => out.push(Buffer.from(bytes)), () => { ended += 1; });
    const invalid = Buffer.from([0x7b, 0xff, 0xfe, 0x7d, 0x0a]);
    const input = Buffer.concat([Buffer.from('{"a":"café"}\r\n{"b":"日本語"}\n\n', "utf8"), invalid, Buffer.from('{"last":true}', "utf8")]);
    // Split inside a multi-byte character and inside the CRLF pair.
    for (const [from, to] of [[0, 9], [9, 14], [14, 15], [15, 22], [22, input.length]]) { source.write(input.subarray(from, to)); }
    source.end();
    await new Promise((resolve) => setImmediate(resolve));
    expect(Buffer.concat(out).equals(input)).toBe(true);
    expect(out.map((line) => line.toString("latin1").endsWith("\n"))).toEqual([true, true, true, true, false]);
    expect(out[3]!.equals(invalid)).toBe(true);
    expect(ended).toBe(1);
  });
});

describe("vendor binary resolution at every start", () => {
  let root: string;
  const make = (folder: string, relative?: string): void => {
    fs.mkdirSync(path.join(root, folder), { recursive: true });
    if (relative) { fs.mkdirSync(path.dirname(path.join(root, folder, relative)), { recursive: true }); fs.writeFileSync(path.join(root, folder, relative), "binary"); }
  };
  const vendor = (id: string) => ({ extensionsRoot: root, id });
  afterEach(() => fs.rmSync(root, { recursive: true, force: true }));
  const fresh = () => { root = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-binary-")); };

  it.each([
    ["win32", "x64", path.join("bin", "windows-x86_64", "codex.exe"), path.join("resources", "native-binary", "claude.exe")],
    ["darwin", "arm64", path.join("bin", "macos-aarch64", "codex"), path.join("resources", "native-binary", "claude")],
    ["darwin", "x64", path.join("bin", "macos-x86_64", "codex"), path.join("resources", "native-binary", "claude")],
    ["linux", "x64", path.join("bin", "linux-x86_64", "codex"), path.join("resources", "native-binary", "claude")],
    ["linux", "arm64", path.join("bin", "linux-aarch64", "codex"), path.join("resources", "native-binary", "claude")],
  ] as const)("finds the newest %s-%s folder of each vendor", (platform, arch, codex, claude) => {
    fresh();
    expect(vendorBinaryPath("codex", platform, arch)).toBe(codex);
    expect(vendorBinaryPath("claude", platform, arch)).toBe(claude);
    const suffix = `-${platform}-${arch}`;
    make("openai.chatgpt-26.1120.50957" + suffix, codex); make("openai.chatgpt-26.1123.101703" + suffix, codex); make("OpenAI.ChatGPT-26.9.1" + suffix, codex);
    // Another platform's package and an unrelated extension are never chosen.
    make("openai.chatgpt-99.0.0-other-arch", codex); make("openai.chatgpt-helper-99.0.0" + suffix, codex);
    make("anthropic.claude-code-2.1.335" + suffix, claude);
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), platform, arch)).toEqual({ binary: path.join(root, "openai.chatgpt-26.1123.101703" + suffix, codex) });
    expect(resolveVendorBinary("claude", vendor("anthropic.claude-code"), platform, arch)).toEqual({ binary: path.join(root, "anthropic.claude-code-2.1.335" + suffix, claude) });
  });

  it("follows a vendor update, skips a folder marked obsolete, and accepts a package without a platform suffix", () => {
    fresh();
    const codex = vendorBinaryPath("codex", "linux", "x64");
    make("openai.chatgpt-1.0.0-linux-x64", codex);
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "linux", "x64")).toEqual({ binary: path.join(root, "openai.chatgpt-1.0.0-linux-x64", codex) });
    make("openai.chatgpt-1.0.1-linux-x64", codex); fs.rmSync(path.join(root, "openai.chatgpt-1.0.0-linux-x64"), { recursive: true });
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "linux", "x64")).toEqual({ binary: path.join(root, "openai.chatgpt-1.0.1-linux-x64", codex) });
    make("openai.chatgpt-1.0.2-linux-x64", codex); fs.writeFileSync(path.join(root, ".obsolete"), JSON.stringify({ "openai.chatgpt-1.0.2-linux-x64": true }));
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "linux", "x64")).toEqual({ binary: path.join(root, "openai.chatgpt-1.0.1-linux-x64", codex) });
    make("openai.chatgpt-1.1.0", codex);
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "linux", "x64")).toEqual({ binary: path.join(root, "openai.chatgpt-1.1.0", codex) });
  });

  it("accepts the only binary folder of a platform package when the vendor names it differently", () => {
    fresh();
    make("openai.chatgpt-2.0.0-darwin-arm64", path.join("bin", "darwin-arm64", "codex"));
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "darwin", "arm64")).toEqual({ binary: path.join(root, "openai.chatgpt-2.0.0-darwin-arm64", "bin", "darwin-arm64", "codex") });
    make("openai.chatgpt-2.0.1-darwin-arm64", path.join("bin", "a", "codex")); make("openai.chatgpt-2.0.1-darwin-arm64", path.join("bin", "b", "codex"));
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "darwin", "arm64")).toEqual({ error: expect.stringContaining("was not found at") });
  });

  it("fails with the expected path and never falls back to an older folder", () => {
    fresh();
    const codex = vendorBinaryPath("codex", "win32", "x64");
    make("openai.chatgpt-1.0.0-win32-x64", codex); make("openai.chatgpt-1.0.1-win32-x64");
    expect(resolveVendorBinary("codex", vendor("openai.chatgpt"), "win32", "x64")).toEqual({ error: `the Codex native binary was not found at ${path.join(root, "openai.chatgpt-1.0.1-win32-x64", codex)}.` });
    expect(resolveVendorBinary("claude", vendor("anthropic.claude-code"), "win32", "x64")).toEqual({ error: `no Claude Code extension for win32-x64 is installed in ${root}.` });
    expect(resolveVendorBinary("codex", { extensionsRoot: path.join(root, "missing"), id: "openai.chatgpt" }, "linux", "arm64")).toEqual({ error: expect.stringContaining("no Codex extension for linux-arm64") });
  });
});
