import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { CLAUDE_MODE_RANK, CODEX_POLICY_RANK, CODEX_SANDBOX_RANK } from "../src/liveEffortProxy";
import type { LiveEffortSummary, LiveSessionRow } from "../src/liveEffort";
import { approvalTargets, liveFieldLines, readVendorMaps, waitingForConfirmation } from "../src/viewModel";
import { approvalsReport, showReport } from "./fixtures";

// The relay classifies a change as looser from these lists. They are held to the engine's own catalog, so the strictness
// order is not a second table that can drift from `scripts/lib/settings_control/catalog.json`.
const here = path.dirname(fileURLToPath(import.meta.url));
const catalog = JSON.parse(fs.readFileSync(path.join(here, "..", "..", "..", "scripts", "lib", "settings_control", "catalog.json"), "utf8")) as unknown;
const maps = readVendorMaps(catalog);
const writes = (catalog as { writes: { kind: string; tool: string; surface: string; key_path: string[]; values: string[] }[] }).writes;
const valuesOf = (tool: string, key: string): string[] => writes.find((w) => w.kind === "vendor" && w.tool === tool && w.surface === "cli" && w.key_path.join(".") === key)!.values;
const inOrder = (rank: readonly string[], values: string[]): boolean => values.every((value, index) => index === 0 || rank.indexOf(value) > rank.indexOf(values[index - 1]!)) && values.every((value) => rank.includes(value));

describe("strictness lists follow the engine catalog", () => {
  it("lists each engine value in the catalog's own strictest-first order", () => {
    expect(inOrder(CLAUDE_MODE_RANK, valuesOf("claude", "permissions.defaultMode"))).toBe(true);
    expect(inOrder(CODEX_POLICY_RANK, valuesOf("codex", "approval_policy"))).toBe(true);
    expect(inOrder(CODEX_SANDBOX_RANK, valuesOf("codex", "sandbox_mode"))).toBe(true);
  });

  it("orders every Nexus mode's mapped values from the engine's posture order (ask, accept-edits, auto, full-auto)", () => {
    const postures = ["ask", "accept-edits", "auto", "full-auto"];
    const rank = (order: readonly string[], map: Record<string, string>): number[] => postures.map((posture) => order.indexOf(map[posture]!));
    for (const ranks of [rank(CLAUDE_MODE_RANK, maps.claude!), rank(CODEX_POLICY_RANK, maps.codexPolicy!), rank(CODEX_SANDBOX_RANK, maps.codexSandbox!)]) {
      expect(ranks.every((value) => value >= 0)).toBe(true);
      expect(ranks).toEqual([...ranks].sort((a, b) => a - b));
    }
  });
});

describe("approval targets", () => {
  const report = { ...showReport(), approvals: approvalsReport("auto") };
  it("maps each mode through the engine's tables, taking the editor surface for Claude Code and the fallback the engine chose", () => {
    expect(approvalTargets(report, "manual", maps)).toEqual({ claude: "default", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "user" } });
    expect(approvalTargets(report, "auto", maps)).toMatchObject({ claude: "auto", codex: { approvalPolicy: "on-request", sandbox: "workspace-write", reviewer: "auto_review" } });
    expect(approvalTargets(report, "full-auto", maps).codex).toEqual({ approvalPolicy: "never", sandbox: "danger-full-access", reviewer: "user" });
  });

  it("reports nothing when the engine's tables are unavailable", () => {
    expect(approvalTargets(report, "auto", {})).toEqual({});
    expect(approvalTargets(null, "auto", maps)).toEqual({});
  });
});

describe("live field lines", () => {
  const row = (over: Partial<LiveSessionRow>): LiveSessionRow => ({ provider: "claude", session: "s", requested: null, acknowledged: null, effective: null, manual: null, stale: null, ...over });
  const live = (sessions: LiveSessionRow[], missing: string[] = []): { liveEffort: LiveEffortSummary } => ({ liveEffort: { connected: sessions.length, applied: 0, reloadRequired: false, sessions, missing } });

  it("states requested, acknowledged and in effect for Fast, and never shows in effect without a read-back", () => {
    const lines = liveFieldLines(live([
      row({ fast: { requested: "on", acknowledged: true, effective: "on", note: null } }),
      row({ fast: { requested: "on", acknowledged: true, effective: null, note: "acknowledged; the vendor gave no read-back" } }),
      row({ fast: { requested: "on", acknowledged: false, effective: null, note: "waiting for confirmation" } }),
    ]));
    expect(lines).toEqual(["Claude Code Fast: requested on; 2 of 3 chats acknowledged it; in effect after read-back: 1 chat on, 1 chat not read back yet (acknowledged; the vendor gave no read-back), 1 chat not read back yet (waiting for confirmation). A change applies on the next turn."]);
    expect(waitingForConfirmation(live([row({ fast: { requested: "on", acknowledged: false, effective: null, note: "waiting for confirmation" } })]), "fast")).toBe(true);
    expect(waitingForConfirmation(live([row({})]), "approval")).toBe(false);
    expect(waitingForConfirmation(live([row({ approval: { requested: "never|danger-full-access", acknowledged: false, effective: null, note: "what this chat is set to is not known" } })]), "approval")).toBe(true);
  });

  it("words the Claude Code modes and keeps Codex values as the vendor names them", () => {
    const claude = liveFieldLines(live([row({ approval: { requested: "bypassPermissions", acknowledged: true, effective: "bypassPermissions", note: null } })]));
    expect(claude[0]).toContain("requested Bypass permissions");
    const codex = liveFieldLines(live([row({ provider: "codex", approval: { requested: "never|danger-full-access", acknowledged: true, effective: null, note: null } })]));
    expect(codex[0]).toContain("Codex Approval mode: requested never / danger-full-access");
  });

  it("names the chats Nexus does not control and never counts them as changed", () => {
    const lines = liveFieldLines(live([], ["Claude Code"]));
    expect(lines).toEqual(["Claude Code: some open chats are not controlled by Nexus (opened before the relay or before the window reload). Reload the window to connect them."]);
  });

  it("says nothing without relay rows", () => {
    expect(liveFieldLines({})).toEqual([]);
    expect(liveFieldLines(live([row({})]))).toEqual([]);
  });
});
