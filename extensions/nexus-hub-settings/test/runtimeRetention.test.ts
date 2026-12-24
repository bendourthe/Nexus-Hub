import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { pruneRuntime, RETENTION_AGE_MS } from "../src/runtimeRetention";

const OLD = Date.now() - 2 * RETENTION_AGE_MS;
let hub: string;
let storage: string;
let live: string;

async function write(file: string, text: string, mtime = OLD): Promise<void> {
  await fs.mkdir(path.dirname(file), { recursive: true });
  await fs.writeFile(file, text);
  await fs.utimes(file, mtime / 1000, mtime / 1000);
}
async function folder(directory: string, mtime = OLD): Promise<void> {
  await fs.mkdir(directory, { recursive: true });
  await fs.utimes(directory, mtime / 1000, mtime / 1000);
}
const present = (target: string): Promise<boolean> => fs.lstat(target).then(() => true, () => false);

beforeEach(async () => {
  hub = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-retention-"));
  storage = path.join(hub, "native-ui");
  live = path.join(hub, "live-effort");
});
afterEach(async () => { await fs.rm(hub, { recursive: true, force: true }); });

describe("pruneRuntime", () => {
  it("removes a vendor backup only when its build is gone and no receipt names it", async () => {
    const gone = path.join(storage, "claude-" + "a".repeat(20));
    await write(path.join(gone, "receipt.json"), JSON.stringify({ root: path.join(hub, "missing-build") }));
    await write(path.join(gone, "originals", "x"), "orig");
    const installed = path.join(hub, "installed-build");
    await fs.mkdir(installed);
    const kept = path.join(storage, "codex-" + "b".repeat(20));
    await write(path.join(kept, "receipt.json"), JSON.stringify({ root: installed }));
    const report = await pruneRuntime(hub);
    expect(await present(gone)).toBe(false);
    expect(await present(kept)).toBe(true);
    expect(report.removed).toContain(gone);
  });

  it("keeps a backup a live receipt still points into", async () => {
    const backups = path.join(storage, "cursor-" + "c".repeat(20));
    await write(path.join(backups, "receipt.json"), JSON.stringify({ root: path.join(hub, "missing-build") }));
    const backup = path.join(backups, "originals", "f".repeat(64));
    await write(backup, "orig");
    await write(path.join(storage, "receipts", "r.json"), JSON.stringify({
      schema: 2, vendor: "cursor", extensionsRoot: hub, root: path.join(hub, "other-root"), relative: "a.js",
      original: "f".repeat(64), written: "e".repeat(64), backup, recipe: "r", build: "1", recordedAt: "x" }));
    await pruneRuntime(hub);
    expect(await present(backup)).toBe(true);
  });

  it("drops editor entries whose extensions folder is gone and the launch folders only they used", async () => {
    const alive = path.join(hub, "editor", "extensions");
    await fs.mkdir(alive, { recursive: true });
    const usedLaunch = path.join(live, "claude-" + "1".repeat(20));
    const orphanLaunch = path.join(live, "codex-" + "2".repeat(20));
    await write(path.join(usedLaunch, "bridge.json"), JSON.stringify({ script: path.join(live, "runtime-" + "9".repeat(20), "proxy.js") }));
    await write(path.join(orphanLaunch, "bridge.json"), JSON.stringify({ script: "x" }));
    await write(path.join(storage, "wrapper-settings.json"), JSON.stringify({ schema: 1, editors: {
      [alive]: { settings: { "claudeCode.claudeProcessWrapper": { present: false, launcher: path.join(usedLaunch, "bridge") } } },
      [path.join(hub, "removed-worktree", "extensions")]: { settings: { "chatgpt.cliExecutable": { present: false, launcher: path.join(orphanLaunch, "bridge") } } },
    } }));
    const report = await pruneRuntime(hub);
    expect(report.editors).toEqual([path.join(hub, "removed-worktree", "extensions")]);
    const state = JSON.parse(await fs.readFile(path.join(storage, "wrapper-settings.json"), "utf8"));
    expect(Object.keys(state.editors)).toEqual([alive]);
    expect(await present(usedLaunch)).toBe(true);
    expect(await present(orphanLaunch)).toBe(false);
  });

  it("keeps the newest runtime and any runtime a kept launcher uses", async () => {
    const used = path.join(live, "runtime-" + "3".repeat(20));
    const stale = path.join(live, "runtime-" + "4".repeat(20));
    const newest = path.join(live, "runtime-" + "5".repeat(20));
    await write(path.join(used, "proxy.js"), "x"); await folder(used, OLD - 1000);
    await write(path.join(stale, "proxy.js"), "x"); await folder(stale, OLD - 2000);
    await write(path.join(newest, "proxy.js"), "x"); await folder(newest, OLD);
    await write(path.join(live, "claude-" + "6".repeat(20), "bridge.json"), JSON.stringify({ script: path.join(used, "proxy.js") }), Date.now());
    await pruneRuntime(hub);
    expect(await present(used)).toBe(true);
    expect(await present(newest)).toBe(true);
    expect(await present(stale)).toBe(false);
  });

  it("removes relay status files of processes that are gone, and keeps fresh or running ones", async () => {
    const sessions = path.join(live, "sessions");
    const dead = path.join(sessions, "111-" + "0".repeat(8) + "-0000-0000-0000-" + "0".repeat(12) + ".json");
    const running = path.join(sessions, "222-" + "1".repeat(8) + "-1111-1111-1111-" + "1".repeat(12) + ".json");
    const fresh = path.join(sessions, "333-" + "2".repeat(8) + "-2222-2222-2222-" + "2".repeat(12) + ".json");
    const foreign = path.join(sessions, "notes.json");
    await write(dead, "{}"); await write(running, "{}"); await write(fresh, "{}", Date.now()); await write(foreign, "{}");
    await pruneRuntime(hub, { alive: pid => pid === 222 });
    expect(await present(dead)).toBe(false);
    expect(await present(running)).toBe(true);
    expect(await present(fresh)).toBe(true);
    expect(await present(foreign)).toBe(true);
  });

  it("lists everything in a dry run and changes nothing", async () => {
    const empty = path.join(storage, "claude-" + "7".repeat(20));
    await folder(empty);
    const dead = path.join(live, "sessions", "444-" + "3".repeat(8) + "-3333-3333-3333-" + "3".repeat(12) + ".json");
    await write(dead, "{}");
    await write(path.join(storage, "wrapper-settings.json"), JSON.stringify({ schema: 1, editors: { [path.join(hub, "gone")]: {} } }));
    const before = await fs.readFile(path.join(storage, "wrapper-settings.json"), "utf8");
    const report = await pruneRuntime(hub, { dryRun: true, alive: () => false });
    expect(report.removed).toEqual(expect.arrayContaining([empty, dead]));
    expect(report.editors).toEqual([path.join(hub, "gone")]);
    expect(await present(empty)).toBe(true);
    expect(await present(dead)).toBe(true);
    expect(await fs.readFile(path.join(storage, "wrapper-settings.json"), "utf8")).toBe(before);
  });

  it("never touches names it does not own", async () => {
    const foreign = [path.join(storage, "claude-notes"), path.join(live, "my-folder"), path.join(storage, "recovery")];
    for (const item of foreign) { await folder(item); }
    await pruneRuntime(hub, { alive: () => false });
    for (const item of foreign) { expect(await present(item)).toBe(true); }
  });
});

describe("pick records", () => {
  const DAY = 24 * 60 * 60 * 1000;

  it("removes picks only after half a year, and leftover temporary files after a day", async () => {
    const picks = path.join(live, "picks");
    const old = path.join(picks, "codex-approval-old.json"), recent = path.join(picks, "claude-fast-recent.json");
    const stale = path.join(picks, "codex-approval-x.json.12.tmp"), fresh = path.join(picks, "codex-approval-y.json.13.tmp"), foreign = path.join(picks, "notes.txt");
    await write(old, "{}", Date.now() - 181 * DAY);
    await write(recent, "{}", Date.now() - 100 * DAY);
    await write(stale, "{}");
    await write(fresh, "{}", Date.now());
    await write(foreign, "x", Date.now() - 400 * DAY);
    await pruneRuntime(hub);
    expect([await present(old), await present(recent), await present(stale), await present(fresh), await present(foreign)]).toEqual([false, true, false, true, true]);
  });
});
