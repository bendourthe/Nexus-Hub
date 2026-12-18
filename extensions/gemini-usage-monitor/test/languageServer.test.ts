import * as fs from "fs";
import * as http from "http";
import type { AddressInfo } from "net";
import * as os from "os";
import * as path from "path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { describeProviderError } from "../src/providers/errors";
import * as vscodeStub from "./vscode-stub";
import {
  LANGUAGE_SERVER_SERVICE,
  QUOTA_SUMMARY_METHOD,
  discoverEndpoint,
  endpointFromHostApi,
  isAntigravityHost,
  isHubProcess,
  orderPorts,
  parseCsrfToken,
  parseHubPort,
  parseLsofPorts,
  parsePsOutput,
  parseWindowsProcessJson,
  postRpc,
  selectServers,
  type ServerProcess,
} from "../src/providers/languageServer";
import { AntigravityUsageProvider, antigravityExports, isHostApiNotReady } from "../src/providers/antigravity";

const APP_ROOT = process.platform === "win32" ? "C:\\Apps\\Antigravity IDE\\resources\\app" : "/opt/antigravity/resources/app";
const EXE = path.join(APP_ROOT, "extensions", "antigravity", "bin", "language_server_x64");
const HOME = process.platform === "win32" ? "C:\\Users\\me" : "/home/me";
const EXT = process.platform === "win32" ? ".exe" : "";
const AGY = path.join(HOME, ".gemini", "bin", "agy" + EXT);

function proc(pid: number, args: string, executable = EXE): ServerProcess {
  return { pid, executable, commandLine: `${executable} ${args}`, ports: [] };
}

describe("parseCsrfToken", () => {
  it("reads --csrf_token and never the extension-server token", () => {
    expect(parseCsrfToken("ls --extension_server_csrf_token other --csrf_token abc-123")).toBe("abc-123");
    expect(parseCsrfToken("ls --csrf_token=xyz")).toBe("xyz");
    expect(parseCsrfToken('ls --csrf_token "quoted"')).toBe("quoted");
    expect(parseCsrfToken("ls --extension_server_csrf_token only")).toBeNull();
  });
});

describe("selectServers", () => {
  it("keeps this install's servers only, main-process server first", () => {
    const other = path.join("/elsewhere", "Antigravity", "resources", "app", "extensions", "antigravity", "bin", "ls");
    const picked = selectServers(
      [
        proc(1, "--enable_lsp --csrf_token a"),
        proc(2, "--csrf_token b"),
        proc(3, "--csrf_token c", other),
        proc(4, "--no_token_here"),
      ],
      APP_ROOT,
    );
    expect(picked.map((p) => p.pid)).toEqual([2, 1]);
  });

  it("adds agy hubs after this install's servers, and only hubs with a token", () => {
    const picked = selectServers(
      [
        proc(5, "--hub --hub-port=59895 --app_data_dir=antigravity --csrf_token h", AGY),
        proc(6, "--hub --hub-port=1", AGY),
        proc(7, "chat --csrf_token x", AGY),
        proc(2, "--csrf_token b"),
      ],
      APP_ROOT,
      HOME,
    );
    expect(picked.map((p) => p.pid)).toEqual([2, 5]);
  });

  it("finds an agy hub on its own when the editor has no built-in server", () => {
    const hub = proc(9, "--hub --hub-port 40000 --csrf_token h", AGY);
    expect(selectServers([hub], APP_ROOT, HOME).map((p) => p.pid)).toEqual([9]);
  });

  it("never trusts an agy hub outside this user's ~/.gemini/bin", () => {
    const spoof = proc(10, "--hub --hub-port 40001 --csrf_token h", path.join(os.tmpdir(), "agy" + EXT));
    const otherUser = proc(11, "--hub --hub-port 40002 --csrf_token h", path.join(path.dirname(HOME), "someone", ".gemini", "bin", "agy" + EXT));
    expect(selectServers([spoof, otherUser], APP_ROOT, HOME)).toEqual([]);
  });
});

describe("agy hub helpers", () => {
  it("recognizes the hub by its full path, executable name and --hub flag", () => {
    const base = { pid: 1, ports: [] };
    expect(isHubProcess({ ...base, executable: AGY, commandLine: `${AGY} --hub --csrf_token t` }, HOME)).toBe(true);
    expect(isHubProcess({ ...base, executable: "", commandLine: `${AGY} --hub --csrf_token t` }, HOME)).toBe(true);
    expect(isHubProcess({ ...base, executable: AGY, commandLine: `${AGY} chat` }, HOME)).toBe(false);
    expect(isHubProcess({ ...base, executable: "/usr/bin/legacy-agy-tool", commandLine: "legacy-agy-tool --hub" }, HOME)).toBe(false);
  });

  it("accepts a bare agy name only where the process list is limited to this user", () => {
    const bare = { pid: 1, ports: [], executable: "", commandLine: "agy --hub --csrf_token t" };
    expect(isHubProcess(bare, HOME)).toBe(process.platform !== "win32");
  });

  it("reads --hub-port and tries it first", () => {
    expect(parseHubPort("agy --hub --hub-port=59895 --csrf_token t")).toBe(59895);
    expect(parseHubPort("agy --hub --hub-port 40000")).toBe(40000);
    expect(parseHubPort("agy --hub")).toBeNull();
    expect(orderPorts([59898, 59895], "agy --hub --hub-port=59895")).toEqual([59895, 59898]);
    expect(orderPorts([59898], "agy --hub --hub-port=59895")).toEqual([59898]);
    expect(orderPorts([1, 2], "language_server --csrf_token t")).toEqual([1, 2]);
  });
});

// Fake fixture values; none is a real credential.
const FROM_IDE = "fixture-ide-value";
const UNSAFE = "fixture\r\nvalue";

describe("process and port parsers", () => {
  it("parses the Windows discovery JSON, single object or array, tolerating junk", () => {
    expect(parseWindowsProcessJson('{"pid":7,"exe":"C:\\\\x.exe","cmd":"x --csrf_token t","ports":51891}')).toEqual([
      { pid: 7, executable: "C:\\x.exe", commandLine: "x --csrf_token t", ports: [51891] },
    ]);
    expect(parseWindowsProcessJson('[{"pid":7,"cmd":"x","ports":[1,2]},{"pid":"bad"},null]')).toHaveLength(1);
    expect(parseWindowsProcessJson("")).toEqual([]);
    expect(parseWindowsProcessJson("not json")).toEqual([]);
  });

  it("parses ps output, keeping language servers only", () => {
    const out = parsePsOutput("  12  501 /a/language_server_macos_arm --csrf_token t\n 13 501 /bin/zsh\n");
    expect(out).toEqual([{ pid: 12, executable: "/a/language_server_macos_arm", commandLine: "/a/language_server_macos_arm --csrf_token t", ports: [] }]);
  });

  it("parses ps output, keeping this user's agy hubs and dropping other users' processes", () => {
    const hub = "/Users/me/.gemini/bin/agy";
    const stdout = [
      ` 21 501 ${hub} --hub --hub-port=40000 --csrf_token t`,
      ` 22 501 ${hub} chat`,
      ` 23 502 /a/language_server_macos_arm --csrf_token other-user`,
    ].join("\n");
    const out = parsePsOutput(stdout, 501, "/Users/me");
    expect(out.map((p) => p.pid)).toEqual([21]);
    expect(parsePsOutput(stdout).map((p) => p.pid)).toContain(23);
    expect(parsePsOutput(stdout, 501).map((p) => p.pid)).not.toContain(23);
  });

  it("parses lsof -Fn listen addresses", () => {
    expect(parseLsofPorts("p12\nf9\nn127.0.0.1:51891\nf10\nn*:51892\nn[::1]:51891\n").sort()).toEqual([51891, 51892]);
  });
});

describe("host detection", () => {
  it("recognizes an editor that ships the Antigravity extension", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "ag-host-"));
    expect(isAntigravityHost(root)).toBe(false);
    fs.mkdirSync(path.join(root, "extensions", "antigravity"), { recursive: true });
    fs.writeFileSync(path.join(root, "extensions", "antigravity", "package.json"), "{}");
    expect(isAntigravityHost(root)).toBe(true);
  });

  it("recognizes an Antigravity IDE without the built-in extension by its product.json", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "ag-product-"));
    fs.writeFileSync(path.join(root, "product.json"), JSON.stringify({ nameShort: "Code", applicationName: "code" }));
    expect(isAntigravityHost(root)).toBe(false);
    fs.writeFileSync(path.join(root, "product.json"), JSON.stringify({ nameShort: "Antigravity IDE", applicationName: "antigravity-ide" }));
    expect(isAntigravityHost(root)).toBe(true);
    fs.writeFileSync(path.join(root, "product.json"), "not json");
    expect(isAntigravityHost(root)).toBe(false);
  });

  it("discovery stops at not-antigravity without listing processes", async () => {
    expect(await discoverEndpoint(path.join(os.tmpdir(), "no-such-editor"))).toEqual({ ok: false, reason: "not-antigravity" });
  });
});

describe("postRpc", () => {
  let server: http.Server | undefined;
  afterEach(() => server?.close());

  async function listen(handler: http.RequestListener): Promise<number> {
    server = http.createServer(handler);
    await new Promise<void>((resolve) => server!.listen(0, "127.0.0.1", resolve));
    return (server!.address() as AddressInfo).port;
  }

  it("sends a Connect-JSON POST with the CSRF header to the loopback port", async () => {
    let seen: { path?: string; csrf?: string; proto?: string; body?: string } = {};
    const port = await listen((req, res) => {
      let body = "";
      req.on("data", (c) => (body += c));
      req.on("end", () => {
        seen = { path: req.url, csrf: req.headers["x-codeium-csrf-token"] as string, proto: req.headers["connect-protocol-version"] as string, body };
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end('{"response":{"groups":[]}}');
      });
    });

    const res = await postRpc({ port, scheme: "http", csrfToken: "tok" }, QUOTA_SUMMARY_METHOD, { forceRefresh: true });
    expect(res).toEqual({ status: 200, body: { response: { groups: [] } } });
    expect(seen).toEqual({ path: `/${LANGUAGE_SERVER_SERVICE}/${QUOTA_SUMMARY_METHOD}`, csrf: "tok", proto: "1", body: '{"forceRefresh":true}' });
  });

  it("returns the status with a null body for non-JSON, and null when nothing listens", async () => {
    const port = await listen((_req, res) => {
      res.writeHead(403);
      res.end("forbidden");
    });
    expect(await postRpc({ port, scheme: "http", csrfToken: "bad" }, QUOTA_SUMMARY_METHOD, {})).toEqual({ status: 403, body: null });
    server!.close();
    server = undefined;
    expect(await postRpc({ port, scheme: "http", csrfToken: "t" }, QUOTA_SUMMARY_METHOD, {})).toBeNull();
  });
});

describe("built-in Antigravity extension exports (hub token not on the command line)", () => {
  let server: http.Server | undefined;
  let root = "";
  afterEach(() => {
    server?.close();
    server = undefined;
    if (root) {
      fs.rmSync(root, { recursive: true, force: true });
      root = "";
    }
  });

  it("accepts only a printable value and a valid port", () => {
    expect(endpointFromHostApi({ csrfToken: FROM_IDE, port: 54388, client: {} })).toEqual({ port: 54388, scheme: "http", csrfToken: FROM_IDE });
    expect(endpointFromHostApi(undefined)).toBeNull();
    expect(endpointFromHostApi({ csrfToken: FROM_IDE })).toBeNull();
    expect(endpointFromHostApi({ csrfToken: UNSAFE, port: 1 })).toBeNull();
    expect(endpointFromHostApi({ csrfToken: FROM_IDE, port: 70000 })).toBeNull();
    expect(endpointFromHostApi({ csrfToken: "", port: 1 })).toBeNull();
  });

  it("discovers the hub from the exports and sends their value as the CSRF header", async () => {
    root = fs.mkdtempSync(path.join(os.tmpdir(), "ag-product-"));
    fs.writeFileSync(path.join(root, "product.json"), JSON.stringify({ nameShort: "Antigravity IDE" }));
    let seen: string | undefined;
    server = http.createServer((req, res) => {
      seen = req.headers["x-codeium-csrf-token"] as string;
      res.writeHead(seen === FROM_IDE ? 200 : 401, { "Content-Type": "application/json" });
      res.end("{}");
    });
    await new Promise<void>((resolve) => server!.listen(0, "127.0.0.1", resolve));
    const port = (server.address() as AddressInfo).port;

    expect(await discoverEndpoint(root, { csrfToken: FROM_IDE, port })).toEqual({ ok: true, endpoint: { port, scheme: "http", csrfToken: FROM_IDE } });
    expect(seen).toBe(FROM_IDE);
  });
});

describe("VS Code host with the Google Antigravity extension", () => {
  let server: http.Server | undefined;
  let root = "";
  afterEach(() => {
    server?.close();
    server = undefined;
    if (root) {
      fs.rmSync(root, { recursive: true, force: true });
      root = "";
    }
  });

  function vscodeRoot(): string {
    root = fs.mkdtempSync(path.join(os.tmpdir(), "vscode-host-"));
    fs.writeFileSync(path.join(root, "product.json"), JSON.stringify({ nameShort: "Code", applicationName: "code" }));
    return root;
  }

  async function answering(status = 200): Promise<number> {
    server = http.createServer((_req, res) => {
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end("{}");
    });
    await new Promise<void>((resolve) => server!.listen(0, "127.0.0.1", resolve));
    return (server.address() as AddressInfo).port;
  }

  it("accepts an endpoint from the extension's exports that answers the user status call", async () => {
    const port = await answering();
    expect(await discoverEndpoint(vscodeRoot(), { csrfToken: FROM_IDE, port })).toEqual({ ok: true, endpoint: { port, scheme: "http", csrfToken: FROM_IDE } });
  });

  it("is unavailable, not-antigravity, when the exports are absent or of another shape", async () => {
    const dir = vscodeRoot();
    for (const exports of [undefined, null, {}, { csrfToken: FROM_IDE }, { csrfToken: UNSAFE, port: 5 }, { csrfToken: FROM_IDE, port: 70000 }]) {
      expect(await discoverEndpoint(dir, exports)).toEqual({ ok: false, reason: "not-antigravity" });
    }
  });

  it("is unavailable, server-unreachable, when the endpoint does not answer, and never lists processes", async () => {
    const port = await answering(401);
    expect(await discoverEndpoint(vscodeRoot(), { csrfToken: FROM_IDE, port })).toEqual({ ok: false, reason: "server-unreachable" });
    server?.close();
    server = undefined;
    expect(await discoverEndpoint(vscodeRoot(), { csrfToken: FROM_IDE, port })).toEqual({ ok: false, reason: "server-unreachable" });
  });

  it("sends requests to the loopback address only", async () => {
    let remote = "";
    const port = await answering();
    server!.on("request", (req) => { remote = req.socket.localAddress ?? ""; });
    await discoverEndpoint(vscodeRoot(), { csrfToken: FROM_IDE, port });
    expect(remote).toMatch(/127\.0\.0\.1/);
  });
});

describe("provider requests", () => {
  it("shares one request between two overlapping refreshes and rediscovers after resetEndpoint", async () => {
    let calls = 0;
    const provider = new AntigravityUsageProvider("/nonexistent/app", () => { calls++; return new Promise((resolve) => setTimeout(() => resolve(undefined), 20)); });
    const [a, b] = await Promise.all([provider.fetchRawUsage(), provider.fetchRawUsage()]);
    expect(calls).toBe(1);
    expect(a).toEqual(b);
    expect(a).toEqual({ success: false, error: { code: "not-antigravity" } });
    provider.resetEndpoint();
    await provider.fetchRawUsage();
    expect(calls).toBe(2);
  });

  it("reads no exports when the extension is not installed", async () => {
    expect(await antigravityExports(50)).toBeUndefined();
  });

  it("does not answer a forced refresh from a running request that did not force one", async () => {
    const forced: boolean[] = [];
    const provider = new AntigravityUsageProvider("/nonexistent/app", () => undefined);
    vi.spyOn(provider as unknown as { fetchOnce(f: boolean): Promise<unknown> }, "fetchOnce").mockImplementation(async (f) => {
      forced.push(f);
      await new Promise((resolve) => setTimeout(resolve, 20));
      return { success: false, error: { code: "server-unreachable" } };
    });
    const first = provider.fetchRawUsage(false);
    const second = provider.fetchRawUsage(true);
    const third = provider.fetchRawUsage(true);
    const plain = provider.fetchRawUsage(false);
    expect(plain).toBe(first);
    expect(third).toBe(second);
    await Promise.all([first, second, third]);
    expect(forced).toEqual([false, true]);
  });
});

describe("the Google Antigravity extension in another editor", () => {
  const original = vscodeStub.extensions.getExtension;
  const stubExtension = (extension: unknown): void => { (vscodeStub.extensions as { getExtension: unknown }).getExtension = () => extension; };
  afterEach(() => { (vscodeStub.extensions as { getExtension: unknown }).getExtension = original; });

  it("does not activate an installed extension that is not active, and says it is not ready", async () => {
    const activate = vi.fn();
    stubExtension({ isActive: false, activate, exports: {} });
    const result = await antigravityExports(50, path.join(os.tmpdir(), "no-such-editor"));
    expect(activate).not.toHaveBeenCalled();
    expect(isHostApiNotReady(result) && result.notReady).toBe("not-active");
  });

  it("reads the exports of an extension that is already active", async () => {
    stubExtension({ isActive: true, activate: vi.fn(), exports: { csrfToken: "t", port: 1234 } });
    expect(await antigravityExports(50, path.join(os.tmpdir(), "no-such-editor"))).toEqual({ csrfToken: "t", port: 1234 });
  });

  it("reports extension-not-ready, not a missing extension, for an installed idle extension", async () => {
    const provider = new AntigravityUsageProvider(path.join(os.tmpdir(), "no-such-editor"), () => ({ notReady: "not-active" }));
    expect(await provider.fetchRawUsage()).toEqual({ success: false, error: { code: "extension-not-ready" } });
  });

  it("describes the not-ready state with the step to take", () => {
    expect(describeProviderError({ code: "extension-not-ready" })).toBe("The Google Antigravity extension is installed but not running yet. Open the Google Antigravity extension, then refresh.");
  });

  describe("inside the Antigravity IDE", () => {
    let root: string;
    beforeEach(() => {
      root = fs.mkdtempSync(path.join(os.tmpdir(), "agy-root-"));
      fs.mkdirSync(path.join(root, "extensions", "antigravity"), { recursive: true });
      fs.writeFileSync(path.join(root, "extensions", "antigravity", "package.json"), "{}");
    });
    afterEach(() => { fs.rmSync(root, { recursive: true, force: true }); });

    it("reports a rejected activation as failed", async () => {
      stubExtension({ isActive: false, activate: () => Promise.reject(new Error("boom")), exports: {} });
      const result = await antigravityExports(50, root);
      expect(isHostApiNotReady(result) && result.notReady).toBe("failed");
    });

    it("reports a slow activation as a timeout", async () => {
      stubExtension({ isActive: false, activate: () => new Promise(() => {}), exports: {} });
      const result = await antigravityExports(20, root);
      expect(isHostApiNotReady(result) && result.notReady).toBe("timeout");
    });
  });
});
