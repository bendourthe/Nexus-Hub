import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const host = vi.hoisted(() => ({
  trusted: true,
  codex: true as boolean,
  pick: vi.fn(),
  info: vi.fn(),
  execute: vi.fn(),
}));
vi.mock("vscode", () => ({
  workspace: { get isTrusted() { return host.trusted; } },
  extensions: { getExtension: (id: string) => (id === "openai.chatgpt" && host.codex ? {} : undefined) },
  window: { showQuickPick: host.pick, showInformationMessage: host.info },
  commands: { executeCommand: host.execute },
  Uri: { from: (parts: Record<string, string>) => parts },
}));
import { codexProfile, displayText, historyEntries, openCodexHistory } from "../src/codexHistory";

const ID_A = "0123abcd-0123-4567-89ab-0123456789ab";
const ID_B = "ffffffff-0000-1111-2222-333333333333";
const row = (id: string, name: unknown, updated: unknown) => JSON.stringify({ id, thread_name: name, updated_at: updated });

describe("historyEntries", () => {
  it("keeps the newest row per session, newest first, and ignores malformed rows", () => {
    const index = [row(ID_A, "First", "2026-11-01T10:00:00Z"), "{not json", row("not-a-uuid", "Bad id", "2026-11-02"), row(ID_B, 7, "2026-11-02"), row(ID_B, "Second", "2026-11-03T09:00:00Z"), row(ID_A, "First\trenamed", "2026-11-04T08:00:00Z")].join("\n");
    expect(historyEntries(index)).toEqual([
      { id: ID_B, label: "Second", description: "2026-11-03" },
      { id: ID_A, label: "First renamed", description: "2026-11-04" },
    ]);
  });
});

describe("openCodexHistory", () => {
  let home: string; let previous: string | undefined;
  beforeEach(async () => {
    host.trusted = true; host.codex = true; host.pick.mockReset(); host.info.mockReset(); host.execute.mockReset();
    previous = process.env.CODEX_HOME; home = await fs.mkdtemp(path.join(os.tmpdir(), "codex-history-")); process.env.CODEX_HOME = home;
  });
  afterEach(async () => {
    await fs.rm(home, { recursive: true, force: true });
    if (previous === undefined) { delete process.env.CODEX_HOME; } else { process.env.CODEX_HOME = previous; }
  });

  it("does nothing in an untrusted workspace or without Codex", async () => {
    host.trusted = false; await openCodexHistory();
    host.trusted = true; host.codex = false; await openCodexHistory();
    expect(host.info).not.toHaveBeenCalled(); expect(host.pick).not.toHaveBeenCalled();
  });
  it("explains that history is unavailable when the index is missing or too large", async () => {
    await openCodexHistory();
    const file = path.join(home, "session_index.jsonl");
    await fs.writeFile(file, ""); await fs.truncate(file, 8_000_001); await openCodexHistory();
    expect(host.info).toHaveBeenCalledTimes(2); expect(host.pick).not.toHaveBeenCalled();
  });
  it("opens the chosen session in a Codex editor tab and nothing when the pick is dismissed", async () => {
    await fs.writeFile(path.join(home, "session_index.jsonl"), row(ID_A, "Fix damage", "2026-11-04T08:00:00Z"));
    host.pick.mockResolvedValueOnce(undefined); await openCodexHistory();
    expect(host.execute).not.toHaveBeenCalled();
    host.pick.mockImplementationOnce(async (items: unknown[]) => items[0]); await openCodexHistory();
    expect(host.execute).toHaveBeenCalledWith("vscode.openWith", { scheme: "openai-codex", authority: "route", path: "/local/" + ID_A }, "chatgpt.conversationEditor", { preview: false });
  });
});

const BIDI = String.fromCharCode(0x202e), ZERO_WIDTH = String.fromCharCode(0x200b), LINE_SEPARATOR = String.fromCharCode(0x2028);
const BACKSLASH = String.fromCharCode(92);

describe("untrusted titles", () => {
  it("keeps hostile labels literal: codicon syntax is escaped and invisible or control characters are removed", () => {
    expect(displayText("$(trash) delete all", 160)).toBe(BACKSLASH + "$(trash) delete all");
    expect(displayText("a" + BIDI + "b" + ZERO_WIDTH + "c" + LINE_SEPARATOR + "d\r\ne", 160)).toBe("a b c d e");
    expect(displayText("x".repeat(500), 160)).toHaveLength(160);
    expect(historyEntries(row(ID_A, " \t ", "2026-11-04"))[0]?.label).toBe("Untitled conversation");
    expect(historyEntries(row(ID_A, "ok", "$(alert)2026-11-04"))[0]?.description).toBe("");
  });
  it("rejects identifiers that are not vendor conversation ids, so a title or path never becomes a target", () => {
    const hostile = ["../../etc/passwd", ID_A + "/../x", ID_A + "?x=1", "../" + ID_A, ""];
    expect(historyEntries(hostile.map(id => row(id, "t", "2026-11-04")).join("\n"))).toEqual([]);
  });
});

describe("profile boundary", () => {
  it("accepts only the default profile or an absolute CODEX_HOME", () => {
    expect(codexProfile({}, "/home/u")).toBe(path.join("/home/u", ".codex"));
    expect(codexProfile({ CODEX_HOME: "  " }, "/home/u")).toBe(path.join("/home/u", ".codex"));
    expect(codexProfile({ CODEX_HOME: path.resolve("profile-a") }, "/home/u")).toBe(path.resolve("profile-a"));
    expect(codexProfile({ CODEX_HOME: "relative/dir" }, "/home/u")).toBeUndefined();
  });
  describe("through the real index file", () => {
    let own: string; let other: string; let previous: string | undefined;
    beforeEach(async () => {
      host.trusted = true; host.codex = true; host.pick.mockReset(); host.info.mockReset(); host.execute.mockReset();
      previous = process.env.CODEX_HOME;
      own = await fs.mkdtemp(path.join(os.tmpdir(), "codex-own-")); other = await fs.mkdtemp(path.join(os.tmpdir(), "codex-other-"));
      await fs.writeFile(path.join(own, "session_index.jsonl"), row(ID_A, "Own conversation", "2026-11-04"));
      await fs.writeFile(path.join(other, "session_index.jsonl"), row(ID_B, "Other profile conversation", "2026-11-05"));
      process.env.CODEX_HOME = own;
    });
    afterEach(async () => {
      await fs.rm(own, { recursive: true, force: true }); await fs.rm(other, { recursive: true, force: true });
      if (previous === undefined) { delete process.env.CODEX_HOME; } else { process.env.CODEX_HOME = previous; }
    });
    it("lists only the intended profile and never another profile's conversations", async () => {
      host.pick.mockResolvedValueOnce(undefined); await openCodexHistory();
      expect((host.pick.mock.calls[0]![0] as { id: string }[]).map(item => item.id)).toEqual([ID_A]);
      expect((host.pick.mock.calls[0]![1] as { title: string; placeHolder: string })).toMatchObject({ title: expect.stringContaining("on this computer"), placeHolder: expect.stringContaining("local conversation") });
      process.env.CODEX_HOME = other; host.pick.mockResolvedValueOnce(undefined); await openCodexHistory();
      expect((host.pick.mock.calls[1]![0] as { id: string }[]).map(item => item.id)).toEqual([ID_B]);
    });
    it("is unavailable for a relative CODEX_HOME instead of reading from the working directory", async () => {
      process.env.CODEX_HOME = path.relative(process.cwd(), own);
      await openCodexHistory();
      expect(host.pick).not.toHaveBeenCalled(); expect(host.info).toHaveBeenCalledTimes(1);
    });
    it("is unavailable when the index is a link to another file", async () => {
      const target = path.join(other, "session_index.jsonl"), link = path.join(own, "session_index.jsonl");
      await fs.rm(link);
      try { await fs.symlink(target, link); } catch { return; /* Creating links needs a privilege some hosts withhold. */ }
      await openCodexHistory();
      expect(host.pick).not.toHaveBeenCalled(); expect(host.info).toHaveBeenCalledTimes(1);
    });
    it("opens each chosen conversation in its own editor and never replaces the earlier one", async () => {
      await fs.writeFile(path.join(own, "session_index.jsonl"), [row(ID_A, "First", "2026-11-04"), row(ID_B, "Second", "2026-11-05")].join("\n"));
      host.pick.mockImplementationOnce(async (items: { id: string }[]) => items.find(item => item.id === ID_A));
      host.pick.mockImplementationOnce(async (items: { id: string }[]) => items.find(item => item.id === ID_B));
      await openCodexHistory(); await openCodexHistory();
      const opens = host.execute.mock.calls.filter(call => call[0] === "vscode.openWith");
      expect(opens.map(call => (call[1] as { path: string }).path)).toEqual(["/local/" + ID_A, "/local/" + ID_B]);
      expect(opens.every(call => call[2] === "chatgpt.conversationEditor" && (call[3] as { preview: boolean }).preview === false)).toBe(true);
      expect(opens.some(call => "viewColumn" in (call[3] as object))).toBe(false);
    });
  });
});
