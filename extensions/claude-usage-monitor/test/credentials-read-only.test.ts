/**
 * The monitor reads Claude Code's credential and never changes it: no token
 * refresh, no write to `~/.claude/.credentials.json`, no Keychain write. Claude
 * Code's refresh token is single-use, so a refresh from here could sign the
 * user out of Claude Code.
 */
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const security = vi.hoisted(() => ({ calls: [] as string[][] }));
vi.mock("child_process", () => ({
  execFileSync: (_command: string, args: string[]) => {
    security.calls.push(args);
    throw new Error("no keychain in tests");
  },
}));

const SRC = path.join(__dirname, "..", "src", "providers", "claude.ts");
const saved = { HOME: process.env.HOME, USERPROFILE: process.env.USERPROFILE };
let home: string;
let file: string;

function writeCredential(expiresAt: number): string {
  const body = JSON.stringify({
    claudeAiOauth: { accessToken: "access-fixture", refreshToken: "refresh-fixture", expiresAt, scopes: [], subscriptionType: null, rateLimitTier: null },
    organizationUuid: "org-fixture",
  });
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, body);
  const old = new Date(Date.now() - 3_600_000);
  fs.utimesSync(file, old, old);
  return body;
}
const state = (): string => fs.readFileSync(file, "utf-8") + "@" + fs.statSync(file).mtimeMs;
async function provider() {
  vi.resetModules();
  const module = await import("../src/providers/claude");
  return { instance: new module.ClaudeUsageProvider(), waiting: module.WAITING_FOR_CLAUDE_CODE };
}

beforeEach(() => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "claude-readonly-"));
  process.env.HOME = home;
  process.env.USERPROFILE = home;
  file = path.join(home, ".claude", ".credentials.json");
  security.calls.length = 0;
});
afterEach(() => {
  vi.unstubAllGlobals();
  for (const [name, value] of Object.entries(saved)) {
    if (value === undefined) { delete process.env[name]; } else { process.env[name] = value; }
  }
  fs.rmSync(home, { recursive: true, force: true });
});

describe("Claude Code credentials are read-only", () => {
  it("waits for Claude Code on an expired token: no request, no write, and the waiting status", async () => {
    writeCredential(Date.now() - 60_000);
    const before = state();
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const { instance, waiting } = await provider();
    expect(instance.readCredential()).toEqual({ ok: false, reason: "expired" });
    const result = await instance.fetchUsage();
    expect(result).toEqual({ success: false, error: { code: "token-expired", statusText: "waiting for Claude Code" } });
    expect(waiting).toBe("waiting for Claude Code");
    // This is the text the status notification and the dashboard show.
    const { describeProviderError } = await import("../src/providers/errors");
    expect(result.success === false && describeProviderError(result.error)).toBe("waiting for Claude Code");
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(state()).toBe(before);
    expect(fs.readdirSync(path.dirname(file))).toEqual([".credentials.json"]);
  });

  it("reads again at the next poll once Claude Code has renewed the token", async () => {
    writeCredential(Date.now() - 60_000);
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ limits: [] }), { status: 200 }));
    const { instance } = await provider();
    expect((await instance.fetchUsage()).success).toBe(false);
    writeCredential(Date.now() + 3_600_000);
    const renewed = state();
    expect((await instance.fetchUsage()).success).toBe(true);
    expect(state()).toBe(renewed);
  });

  it("reports a rate limit with one GET and never refreshes or writes", async () => {
    writeCredential(Date.now() + 3_600_000);
    const before = state();
    const calls: Array<{ url: string; method: string }> = [];
    vi.stubGlobal("fetch", async (url: string, init: { method?: string }) => {
      calls.push({ url, method: init?.method ?? "GET" });
      return new Response("{}", { status: 429, statusText: "Too Many Requests" });
    });
    const { instance } = await provider();
    const result = await instance.fetchUsage();
    expect(result).toEqual({ success: false, error: { code: "rate-limited", statusCode: 429, statusText: "Too Many Requests" } });
    expect(calls).toEqual([{ url: "https://api.anthropic.com/api/oauth/usage", method: "GET" }]);
    expect(state()).toBe(before);
  });

  it("reports missing and unreadable credentials without writing anything", async () => {
    vi.stubGlobal("fetch", vi.fn());
    const { instance } = await provider();
    expect(await instance.fetchUsage()).toEqual({ success: false, error: { code: "no-credentials" } });
    expect(fs.existsSync(path.dirname(file))).toBe(false);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, "{not json");
    expect(await instance.fetchUsage()).toEqual({ success: false, error: { code: "no-credentials" } });
    expect(fs.readFileSync(file, "utf-8")).toBe("{not json");
    // The Keychain is only ever read (macOS), never written.
    expect(security.calls.every((args) => args[0] === "find-generic-password")).toBe(true);
  });

  it("has no refresh endpoint, client id, file write or Keychain write in its source", () => {
    const source = fs.readFileSync(SRC, "utf-8");
    for (const banned of ["oauth/token", "client_id", "refresh_token", "writeFile", "appendFile", "add-generic-password", "delete-generic-password", "renameSync", "unlinkSync"]) {
      expect(source.includes(banned), banned).toBe(false);
    }
  });
});
