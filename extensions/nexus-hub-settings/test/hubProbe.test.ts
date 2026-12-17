import { afterEach, beforeEach, describe, expect, it } from "vitest";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
// eslint-disable-next-line @typescript-eslint/no-require-imports
const probe = require("../scripts/hub-probe.js") as { collect(o: { home: string; platform?: string; env?: Record<string, string> }): any; render(r: unknown): string; userSettingsPath(home: string, folder: string, platform?: string): string };

let home: string;
const MARKER = "SECRET-MESSAGE-MARKER-9f3";
const write = (file: string, content: string) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, content); };
beforeEach(() => { home = fs.mkdtempSync(path.join(os.tmpdir(), "hub-probe-")); });
afterEach(() => { fs.rmSync(home, { recursive: true, force: true }); });
const collect = () => probe.collect({ home, platform: "win32", env: {} });

describe("hub probe", () => {
  it("prints not found for every row on a host with nothing installed", () => {
    const report = collect();
    expect(report.extensions.every((row: any) => row.status === "not found")).toBe(true);
    expect(report.relay.directory).toBe("not found");
    const text = probe.render(report);
    expect(text).toContain("not found");
    expect(text).toContain("internal vendor format, may change");
  });
  it("reports declared commands, contributed keys and the qualified state per extension", () => {
    write(path.join(home, ".vscode", "extensions", "openai.chatgpt-26.1209.21055-win32-x64", "package.json"), JSON.stringify({ version: "26.1209.21055", contributes: { commands: [{ command: "chatgpt.newCodexPanel" }] } }));
    write(path.join(home, ".vscode", "extensions", "anthropic.claude-code-2.1.351-win32-x64", "package.json"), JSON.stringify({ version: "2.1.351", contributes: { configuration: { properties: { "claudeCode.initialPermissionMode": {} } } } }));
    const rows = collect().extensions.filter((row: any) => row.version);
    const codex = rows.find((row: any) => row.host === "codex");
    expect(codex).toMatchObject({ editor: "VS Code", commandsDeclared: ["chatgpt.newCodexPanel"], commandsMissing: ["chatgpt.openSidebar"] });
    expect(typeof codex.qualified).toBe("boolean");
    expect(rows.find((row: any) => row.host === "claude")).toMatchObject({ keysContributed: ["claudeCode.initialPermissionMode"], qualified: false });
  });
  it("classifies launch settings as relay, other or not set", () => {
    write(probe.userSettingsPath(home, "Code", "win32"), JSON.stringify({ "claudeCode.claudeProcessWrapper": "C:/x/.nexus-hub/live-effort/runtime/launcher.exe", "chatgpt.cliExecutable": "C:/tools/codex.exe" }));
    const rows = collect().launchSettings.filter((row: any) => row.editor === "VS Code");
    expect(rows.map((row: any) => row.routing)).toEqual(["relay", "other"]);
  });
  it("prints not recorded for fields an older relay record lacks and the new fields when present", () => {
    const dir = path.join(home, ".nexus-hub", "live-effort", "sessions");
    write(path.join(dir, "old.json"), JSON.stringify({ provider: "claude", requested: "high", applied: true, sessions: 1 }));
    write(path.join(dir, "new.json"), JSON.stringify({ provider: "codex", requested: "high", applied: true, startedAt: 1700000000000, entries: { "abcdef123456789": { requested: "high", acknowledged: true, effective: "medium", manual: true, stale: false } } }));
    write(path.join(dir, "bad.json"), "{nope");
    const relay = collect().relay;
    expect(relay.skipped).toBe(1);
    const old = relay.rows.find((row: any) => row.provider === "claude");
    expect(old).toMatchObject({ effective: "not recorded", started: "not recorded" });
    const fresh = relay.rows.find((row: any) => row.provider === "codex");
    expect(fresh.entries[0]).toEqual({ session: "abcdef12", requested: "high", acknowledged: "true", effective: "medium", manual: "true", stale: "false" });
  });
  it("reads only the named fields from vendor session records and never prints message text", () => {
    const claude = [{ type: "user", permissionMode: "acceptEdits", message: { content: MARKER } }, "not json", { type: "assistant", effort: "xhigh", message: { content: MARKER, usage: { speed: "standard" } } }];
    write(path.join(home, ".claude", "projects", "p1", "0123456789abcdef.jsonl"), claude.map((l) => typeof l === "string" ? l : JSON.stringify(l)).join("\n"));
    const codex = [{ type: "turn_context", payload: { effort: "high", approval_policy: "on-request", text: MARKER } }, { type: "thread_settings_applied", payload: { service_tier: "priority" } }];
    write(path.join(home, ".codex", "sessions", "2026", "12", "17", "rollout-fedcba9876543210.jsonl"), codex.map((l) => JSON.stringify(l)).join("\n"));
    const report = probe.collect({ home, platform: "win32", env: {} });
    const rows = report.sessions.rows;
    expect(rows.find((r: any) => r.provider === "claude")).toMatchObject({ effort: "xhigh", speed: "standard", permissionMode: "acceptEdits", session: "01234567" });
    expect(rows.find((r: any) => r.provider === "codex")).toMatchObject({ effort: "high", approvalPolicy: "on-request", serviceTier: "priority" });
    expect(report.sessions.skipped).toBe(1);
    expect(JSON.stringify(report)).not.toContain(MARKER);
    expect(probe.render(report)).not.toContain(MARKER);
  });
  it("says not readable when a field is absent and reads a large file from its end", () => {
    const big = "x".repeat(400000) + "\n" + JSON.stringify({ effort: "low" });
    write(path.join(home, ".claude", "projects", "p", "aaaaaaaa1111.jsonl"), big);
    const row = collect().sessions.rows[0];
    expect(row.effort).toBe("low");
    expect(row.permissionMode).toBe("not recorded");
  });
  it("two probes share no state", () => {
    expect(collect()).toEqual(collect());
  });
});
