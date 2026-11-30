import { beforeEach, describe, expect, it } from "vitest";
import { buildArgs } from "../src/cliBridge";
import { applyEditorWrites } from "../src/editorWrites";
import type { EditorWrite, ModeChoice, ShowReport } from "../src/types";
import { approvalsConfirmText, approvalsConfirmView, approvalsView, editorStateFor, modeText } from "../src/viewModel";
import { approvalsReport, layers, showReport } from "./fixtures";
import { stub } from "./vscode-stub";

const TOGGLE = "claudeCode.allowDangerouslySkipPermissions";
const KEY = "claudeCode.initialPermissionMode";

function report(): ShowReport {
  return { ...showReport(), approvals: approvalsReport("auto") };
}

function choice(over: Partial<ModeChoice>): ModeChoice {
  return { tool: "claude", surface: "cli", requested: "full-auto", effective: "full-auto", label: "Bypass permissions", preferred_label: "Bypass permissions", fallback: false, reason: null, note: null, ...over };
}

describe("per-tool mode lines", () => {
  it("shows each tool's own mode label for each Nexus mode", () => {
    const view = approvalsView(report(), false)!;
    const [manual, auto, full] = view.options;
    expect(manual!.toolLines).toContain("Claude Code: Manual");
    expect(manual!.toolLines).toContain("Codex: Ask for approval");
    expect(auto!.toolLines).toContain("Claude Code: Auto");
    expect(auto!.toolLines).toContain("Codex: Approve for me");
    expect(full!.toolLines).toContain("Claude Code: Bypass permissions");
    expect(full!.toolLines).toContain("Codex: Full access");
  });

  it("names the fallback and its short reason when the editor toggle is off", () => {
    const lines = approvalsView(report(), false)!.options[2]!.toolLines;
    expect(lines).toContain("Claude Code in VS Code and Cursor: Auto (Bypass permissions not enabled)");
  });

  it("keeps the full reason for the details link of the compact confirmation", () => {
    const view = approvalsView(report(), false)!;
    const confirm = approvalsConfirmView(view, "full-auto", []);
    expect(confirm.rows.find((row) => row.name === "Claude Code in VS Code and Cursor")!.mode).toBe("Auto");
    expect(confirm.rows.find((row) => row.name === "Claude Code CLI")!.mode).toBe("Bypass permissions");
    expect(confirm.why.join(" ")).toContain("Allow dangerously skip permissions");
    expect(approvalsConfirmText(view, "full-auto")).toContain("Allow dangerously skip permissions");
  });

  it("reads the Backup column from the engine's backup_label, with no copy of the chains", () => {
    const base = report();
    for (const mode of ["auto", "full-auto"] as const) {
      base.approvals!.tools![mode] = base.approvals!.tools![mode].map((entry) => ({ ...entry, backup_label: `engine says ${entry.tool}` }));
    }
    const view = approvalsView(base, true)!;
    for (const value of ["auto", "full-auto"] as const) {
      for (const row of approvalsConfirmView(view, value, []).rows.filter((item) => !item.fallback)) {
        expect(row.backup).toMatch(/^engine says /);
      }
    }
  });

  it("shows a dash when the engine reports no backup, and names the preferred mode after a fallback", () => {
    const base = report();
    base.approvals!.tools!["full-auto"] = base.approvals!.tools!["full-auto"].map((entry) => ({ ...entry, backup: null, backup_label: null }));
    const rows = approvalsConfirmView(approvalsView(base, true)!, "full-auto", []).rows;
    expect(rows.filter((row) => !row.fallback).every((row) => row.backup === "-")).toBe(true);
    for (const row of rows.filter((item) => item.fallback)) {
      expect(row.backup).toBe("Bypass permissions");
    }
  });

  it("gives Cursor CLI and Antigravity CLI their backups in Fully automated, from the engine fixture", () => {
    const rows = approvalsConfirmView(approvalsView(report(), true)!, "full-auto", []).rows;
    expect(rows.find((row) => row.name === "Cursor CLI")).toMatchObject({ mode: "Run Everything", backup: "Auto-review" });
    expect(rows.find((row) => row.name === "Antigravity CLI")).toMatchObject({ mode: "Always Proceed", backup: "Auto" });
  });

  it("says what VS Code does when the Auto mode leaves its key unset", () => {
    const lines = approvalsView(report(), false)!.options[1]!.toolLines;
    expect(lines.some((line) => line.startsWith("Mode note: Claude Code in VS Code and Cursor:") && line.includes("last"))).toBe(true);
  });

  it("writes a fallback as the vendor label with the short reason", () => {
    expect(modeText(choice({ fallback: true, label: "Auto", reason: "Bypass permissions is disabled: permissions.disableBypassPermissionsMode is set to disable in C:/x" }))).toBe("Auto (Bypass permissions is disabled)");
    expect(modeText(choice({}))).toBe("Bypass permissions");
  });

  it("falls back to the old wording for an engine that sends no per-tool choices", () => {
    const base = report();
    delete base.approvals!.tools;
    expect(approvalsView(base)!.options[1]!.toolLines.some((line) => line.endsWith("posture becomes auto"))).toBe(true);
  });
});

describe("editor state for the engine", () => {
  it("passes the bypass toggle only when the extension that owns it is installed", () => {
    expect(editorStateFor((key) => layers(key, { registered: false }))).toEqual({});
    expect(editorStateFor((key) => layers(key, { globalValue: key === TOGGLE ? true : undefined }))).toEqual({ [TOGGLE]: true, [KEY]: null });
    expect(editorStateFor((key) => layers(key))).toEqual({ [TOGGLE]: false, [KEY]: null });
  });

  it("reports the initial mode from the user layer only, null when unset", () => {
    expect(editorStateFor((key) => layers(key, key === KEY ? { globalValue: "default" } : {}))[KEY]).toBe("default");
    expect(editorStateFor((key) => layers(key, key === KEY ? { workspaceValue: "plan" } : {}))[KEY]).toBeNull();
  });

  it("goes to a set as one argument and never to a reset", () => {
    const state = { [TOGGLE]: true };
    expect(buildArgs({ action: "set", control: "approvals", value: "auto", editorState: state })).toEqual(["settings", "set", "approvals", "auto", "--json", `--editor-state=${JSON.stringify(state)}`]);
    expect(buildArgs({ action: "set", control: "approvals", value: "auto", editorState: {} })).toEqual(["settings", "set", "approvals", "auto", "--json"]);
    expect(buildArgs({ action: "reset", control: "posture", editorState: state })).toEqual(["settings", "reset", "posture", "--json"]);
  });
});

describe("removing an editor key", () => {
  beforeEach(() => {
    stub.reset();
    stub.defaults[KEY] = "default";
  });

  it("leaves the key unset instead of writing a value, and records what was there", async () => {
    stub.user[KEY] = "default";
    const write: EditorWrite = { tool: "claude", write: "claude-vscode.initial_permission_mode", key: KEY, key_path: [KEY], value: null, remove: true, weakens_safety: true, takes_effect: "New sessions only." };
    const seen: unknown[] = [];
    await applyEditorWrites([write], async (_write, previous) => { seen.push(previous); });
    expect(stub.user[KEY]).toBeUndefined();
    expect(seen).toEqual([{ present: true, value: "default" }]);
  });
});
