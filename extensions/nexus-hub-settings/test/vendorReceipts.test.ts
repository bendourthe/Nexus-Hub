import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { execFile } from "node:child_process";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { describeRestore, discardUnusedReceipt, editorStateFile, renameRetrying, listReceipts, passLock, readEditorState, recordReceipt, restoreReceipts, sha256, uninstallRestore, updateEditorState, withStorageLock, type ReceiptRequest } from "../src/vendorReceipts";

const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ORIGINAL = "/* vendor code */\n";
const PATCHED = "/* vendor code */\n/* nexus */\n";

let scratch: string, storage: string, extensions: string, root: string, file: string, backup: string;
const read = () => fs.readFile(file, "utf8");
/** What every patch path does: save the original, record the receipt, then write. */
async function patch(overrides: Partial<ReceiptRequest> = {}, write = true): Promise<void> {
  await fs.mkdir(path.dirname(backup), { recursive: true });
  await fs.writeFile(backup, ORIGINAL);
  await recordReceipt(storage, { vendor: "codex", extensionsRoot: extensions, root, relative: "out/extension.js", original: sha256(ORIGINAL), written: sha256(PATCHED), backup, recipe: "native-recovery-anchor", build: "26.9999.1", current: sha256(ORIGINAL), ...overrides });
  if (write) { await fs.writeFile(file, PATCHED); }
}
const receiptFiles = async () => (await listReceipts(storage)).length;

beforeEach(async () => {
  scratch = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), "nexus-receipts-")));
  storage = path.join(scratch, "native-ui"); extensions = path.join(scratch, "extensions");
  root = path.join(extensions, "openai.chatgpt-26.9999.1"); file = path.join(root, "out", "extension.js");
  backup = path.join(storage, "recovery", "codex-fixture", sha256(ORIGINAL) + ".js");
  await fs.mkdir(path.dirname(file), { recursive: true });
  await fs.writeFile(file, ORIGINAL);
});
afterEach(() => fs.rm(scratch, { recursive: true, force: true }));

describe("receipts", () => {
  it("records vendor, extensions root, relative path, both hashes, backup path, recipe and build", async () => {
    await patch();
    const [entry] = await listReceipts(storage);
    expect(entry!.receipt).toMatchObject({ schema: 2, vendor: "codex", extensionsRoot: extensions, root, relative: "out/extension.js", original: sha256(ORIGINAL), written: sha256(PATCHED), backup, recipe: "native-recovery-anchor", build: "26.9999.1" });
    expect(Date.parse(entry!.receipt!.recordedAt)).not.toBeNaN();
  });

  it("keeps the first original and backup when a second change is layered on the first output", async () => {
    await patch();
    const second = PATCHED + "/* nexus 2 */\n";
    const receipt = await recordReceipt(storage, { vendor: "codex", extensionsRoot: extensions, root, relative: "out/extension.js", original: sha256(PATCHED), written: sha256(second), backup: path.join(storage, "other"), recipe: "codex-ui-exact", build: "26.9999.1", current: sha256(PATCHED) });
    expect(receipt).toMatchObject({ original: sha256(ORIGINAL), backup, earlier: [sha256(PATCHED)] });
    // A crash before the second write leaves the first output on disk: it is still restored.
    expect((await restoreReceipts(storage, { extensionsRoots: [extensions] })).restored).toHaveLength(1);
    expect(await read()).toBe(ORIGINAL);
  });

  it("refuses a receipt whose backup lies outside the storage folder or whose path escapes the vendor folder", async () => {
    await expect(patch({ backup: path.join(scratch, "elsewhere.js") })).rejects.toThrow("could not be recorded");
    await expect(patch({ relative: "../outside.js" })).rejects.toThrow("could not be recorded");
    expect(await receiptFiles()).toBe(0);
  });

  it("drops a receipt whose announced write never happened, and keeps one whose write did", async () => {
    await patch({}, false);
    const [unused] = await listReceipts(storage);
    await discardUnusedReceipt(storage, unused!.receipt!);
    expect(await receiptFiles()).toBe(0);
    await patch();
    const [used] = await listReceipts(storage);
    await discardUnusedReceipt(storage, used!.receipt!);
    expect(await receiptFiles()).toBe(1);
  });
});

describe("receipt-only restore", () => {
  it("restores the byte-identical original from the receipt and backup alone, for a recipe id nothing knows", async () => {
    await patch({ recipe: "a-recipe-that-was-deleted" });
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report.restored).toEqual([{ vendor: "codex", root, relative: "out/extension.js", recipe: "a-recipe-that-was-deleted", build: "26.9999.1" }]);
    expect(await fs.readFile(file)).toEqual(Buffer.from(ORIGINAL));
    expect(await receiptFiles()).toBe(0);
    expect(describeRestore(report)).toEqual(["Restored Codex 26.9999.1: out/extension.js."]);
  });

  it("skips and lists a file that matches neither hash, and leaves it alone", async () => {
    await patch();
    await fs.writeFile(file, PATCHED + "/* vendor update */\n");
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report.restored).toEqual([]);
    expect(report.skipped[0]!.reason).toContain("changed after Nexus-Hub changed it");
    expect(report.skipped[0]!.reason).toContain("Reinstall Codex");
    expect(await read()).toBe(PATCHED + "/* vendor update */\n");
    expect(await receiptFiles()).toBe(1);
  });

  it("lists a missing backup and never guesses the original", async () => {
    await patch();
    await fs.unlink(backup);
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report.skipped[0]!.reason).toContain("saved original is missing");
    expect(await read()).toBe(PATCHED);
  });

  it("lists a backup whose content no longer matches the recorded original", async () => {
    await patch();
    await fs.writeFile(backup, "tampered");
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report.skipped[0]!.reason).toContain("saved original was changed");
    expect(await read()).toBe(PATCHED);
  });

  it("serializes two windows restoring at once: the second finds nothing left to restore", async () => {
    await patch();
    const [first, second] = await Promise.all([restoreReceipts(storage, { extensionsRoots: [extensions] }), restoreReceipts(storage, { extensionsRoots: [extensions] })]);
    expect([first.restored.length, second.restored.length].sort()).toEqual([0, 1]);
    expect([...first.skipped, ...second.skipped]).toEqual([]);
    expect(await read()).toBe(ORIGINAL);
    expect((await fs.readdir(passLock(storage))).includes("adapter.lock")).toBe(false);
  });

  it("gives up without changing anything while another operation holds the lock", async () => {
    await patch();
    await expect(withStorageLock(passLock(storage), () => withStorageLock(passLock(storage), async () => "inner", 100))).rejects.toThrow("Another native UI operation is in progress");
    expect(await read()).toBe(PATCHED);
  });

  it("preserves a vendor update that lands between validation and the restore write", async () => {
    await patch();
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] }, { beforeWrite: (target) => fs.writeFile(target, "late vendor update") });
    expect(report.skipped[0]!.reason).toContain("changed during the restore");
    expect(await read()).toBe("late vendor update");
    expect((await fs.readdir(path.dirname(file))).filter((name) => name.includes(".nexus-"))).toEqual([]);
  });

  it("preserves a replacement even when it starts with the same bytes", async () => {
    await patch();
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] }, {
      beforeWrite: async (target) => {
        const replacement = target + ".update";
        await fs.writeFile(replacement, PATCHED);
        await fs.rename(replacement, target);
      },
    });
    expect(report.skipped).toHaveLength(1);
    expect(report.skipped[0]!.reason).toContain("changed during the restore");
    expect(await read()).toBe(PATCHED);
  });

  it("settles a receipt whose file is already original or whose vendor folder is gone", async () => {
    await patch({}, false);
    expect((await restoreReceipts(storage, { extensionsRoots: [extensions] })).settled).toHaveLength(1);
    await patch();
    await fs.rm(root, { recursive: true });
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report.settled).toHaveLength(1); expect(report.skipped).toEqual([]);
    expect(await receiptFiles()).toBe(0);
  });

  it("touches only receipts of the editor that runs the restore", async () => {
    await patch();
    const other = await restoreReceipts(storage, { extensionsRoots: [path.join(scratch, "cursor-extensions")] });
    expect(other).toEqual({ restored: [], settled: [], skipped: [] });
    expect(await read()).toBe(PATCHED);
    expect((await restoreReceipts(storage, { roots: [root], only: (receipt) => receipt.recipe === "something-else" })).restored).toEqual([]);
    expect((await restoreReceipts(storage, { roots: [root] })).restored).toHaveLength(1);
  });

  it("ignores a receipt file that is not a valid receipt", async () => {
    await fs.mkdir(path.join(storage, "receipts"), { recursive: true });
    await fs.writeFile(path.join(storage, "receipts", "bad.json"), JSON.stringify({ schema: 2, vendor: "codex", root, extensionsRoot: extensions, relative: "out/extension.js", original: "x", written: "y", backup: "/etc/passwd", recipe: "r", build: "b" }));
    await fs.writeFile(path.join(storage, "receipts", "broken.json"), "{");
    expect((await listReceipts(storage)).every((entry) => entry.receipt === undefined)).toBe(true);
    expect(await restoreReceipts(storage, { extensionsRoots: [extensions] })).toEqual({ restored: [], settled: [], skipped: [] });
  });
});

describe("editor state", () => {
  it("keeps each editor's state apart and removes a key set to undefined", async () => {
    await updateEditorState(storage, extensions, (state) => ({ ...state, vendorChangesOff: "2026-12-03T00:00:00.000Z", settings: { "chatgpt.cliExecutable": { present: false } } }));
    await updateEditorState(storage, path.join(scratch, "cursor"), (state) => ({ ...state, fieldRestore: "v4.15.20" }));
    expect(await readEditorState(storage, extensions)).toEqual({ vendorChangesOff: "2026-12-03T00:00:00.000Z", settings: { "chatgpt.cliExecutable": { present: false } } });
    await updateEditorState(storage, extensions, (state) => ({ ...state, vendorChangesOff: undefined }));
    expect(await readEditorState(storage, extensions)).toEqual({ settings: { "chatgpt.cliExecutable": { present: false } } });
    expect(await readEditorState(storage, path.join(scratch, "cursor"))).toEqual({ fieldRestore: "v4.15.20" });
    await fs.writeFile(editorStateFile(storage), "not json");
    expect(await readEditorState(storage, extensions)).toEqual({});
  });
});

describe("uninstall", () => {
  const self = () => path.join(extensions, "nexus-hub.nexus-hub-settings-0.0.0");

  it("restores this editor's receipts, marks the editor removed, and writes a log", async () => {
    await patch();
    const result = await uninstallRestore(self(), storage, async () => ["Not restored webview/index.js in anthropic.claude-code-9.9.9: left alone."]);
    expect(result.extensionsRoot).toBe(extensions);
    expect(result.report.restored).toHaveLength(1);
    expect(result.lines).toEqual(["Not restored webview/index.js in anthropic.claude-code-9.9.9: left alone.", "Restored Codex 26.9999.1: out/extension.js."]);
    expect(await read()).toBe(ORIGINAL);
    expect((await readEditorState(storage, extensions)).removed).toBe(true);
    expect(await fs.readFile(path.join(storage, "uninstall-restore.log"), "utf8")).toContain("Restored Codex 26.9999.1: out/extension.js.");
  });

  it("says so when nothing needed restoring, and reports a recognizer that failed without stopping", async () => {
    expect((await uninstallRestore(self(), storage)).lines).toEqual(["No vendor file needed restoring."]);
    await patch();
    const result = await uninstallRestore(self(), storage, async () => { throw new Error("recognizer failed"); });
    expect(result.lines[0]).toContain("recognizer failed");
    expect(await read()).toBe(ORIGINAL);
  });

  it("runs as a plain Node script with no editor API, scoped to the uninstalling editor's extensions root", async () => {
    await patch();
    // A second editor's change shares the storage folder and must stay.
    const cursorRoot = path.join(scratch, "cursor-extensions", "openai.chatgpt-26.9999.1"), cursorFile = path.join(cursorRoot, "out", "extension.js");
    await fs.mkdir(path.dirname(cursorFile), { recursive: true }); await fs.writeFile(cursorFile, PATCHED);
    await recordReceipt(storage, { vendor: "codex", extensionsRoot: path.dirname(cursorRoot), root: cursorRoot, relative: "out/extension.js", original: sha256(ORIGINAL), written: sha256(PATCHED), backup, recipe: "native-recovery-anchor", build: "26.9999.1", current: sha256(ORIGINAL) });
    // The script loads the compiled extension next to it, as it does in an installed copy.
    await fs.mkdir(path.join(self(), "scripts"), { recursive: true });
    await fs.cp(path.join(extension, "out"), path.join(self(), "out"), { recursive: true });
    await fs.copyFile(path.join(extension, "scripts", "uninstall-restore.js"), path.join(self(), "scripts", "uninstall-restore.js"));
    await fs.copyFile(path.join(extension, "qualified-builds.json"), path.join(self(), "qualified-builds.json"));
    const script = await fs.readFile(path.join(self(), "scripts", "uninstall-restore.js"), "utf8");
    expect(script).not.toMatch(/require\(["']vscode["']\)/);
    const run = await promisify(execFile)(process.execPath, [path.join(self(), "scripts", "uninstall-restore.js"), self(), storage], { windowsHide: true, timeout: 30000 });
    expect(run.stdout).toContain("Restored Codex 26.9999.1: out/extension.js.");
    expect(await read()).toBe(ORIGINAL);
    expect(await fs.readFile(cursorFile, "utf8")).toBe(PATCHED);
    expect((await readEditorState(storage, extensions)).removed).toBe(true);
    expect((await readEditorState(storage, path.dirname(cursorRoot))).removed).toBeUndefined();
    const { storageFolder } = await import("../scripts/uninstall-restore.js" as string) as { storageFolder(env: Record<string, string>, home: string): string };
    expect(storageFolder({ NEXUS_HUB_HOME: "relative" }, scratch)).toBe(path.join(scratch, ".nexus-hub", "native-ui"));
    expect(storageFolder({ NEXUS_HUB_HOME: scratch }, "unused")).toBe(path.join(scratch, "native-ui"));
  }, 60000);
});

describe("review fixes: lock ownership", () => {
  it("lets two waiters break one stale lock without ever running together", async () => {
    const directory = passLock(storage), lock = path.join(directory, "adapter.lock");
    await fs.mkdir(directory, { recursive: true });
    await fs.writeFile(lock, "token-of-a-crashed-operation");
    const old = new Date(Date.now() - 120_000); await fs.utimes(lock, old, old);
    let active = 0, peak = 0;
    const work = async (): Promise<string> => { active += 1; peak = Math.max(peak, active); await new Promise((resolve) => setTimeout(resolve, 60)); active -= 1; return "done"; };
    expect(await Promise.all([withStorageLock(directory, work), withStorageLock(directory, work), withStorageLock(directory, work)])).toEqual(["done", "done", "done"]);
    expect(peak).toBe(1);
    expect(await fs.readdir(directory)).toEqual([]);
  });

  it("never removes a lock that changed hands while it worked", async () => {
    const directory = passLock(storage), lock = path.join(directory, "adapter.lock");
    await withStorageLock(directory, async () => {
      expect(await fs.readFile(lock, "utf8")).toMatch(/^[0-9a-f-]{36}$/);
      // Another operation judged this one crashed and took the lock.
      await fs.writeFile(lock, "another-holder");
    });
    expect(await fs.readFile(lock, "utf8")).toBe("another-holder");
  });

  it("leaves a fresh lock alone and gives up at the deadline", async () => {
    const directory = passLock(storage), lock = path.join(directory, "adapter.lock");
    await fs.mkdir(directory, { recursive: true }); await fs.writeFile(lock, "live-holder");
    await expect(withStorageLock(directory, async () => "ran", 120)).rejects.toThrow("Another native UI operation is in progress");
    expect(await fs.readFile(lock, "utf8")).toBe("live-holder");
  });
});

describe("review fixes: restore and uninstall", () => {
  const self = () => path.join(extensions, "nexus-hub.nexus-hub-settings-0.0.0");

  it("settles a receipt after the vendor replaced the build inside the same folder", async () => {
    await fs.writeFile(path.join(root, "package.json"), JSON.stringify({ version: "26.9999.1" }));
    await patch();
    // Same build, changed file: still listed, because something of Nexus-Hub's may be in it.
    await fs.writeFile(file, "/* edited */");
    expect((await restoreReceipts(storage, { extensionsRoots: [extensions] })).skipped).toHaveLength(1);
    // The vendor updated in place (Cursor does): the file is the new build's own and the receipt has nothing to restore.
    await fs.writeFile(path.join(root, "package.json"), JSON.stringify({ version: "26.9999.2" }));
    const report = await restoreReceipts(storage, { extensionsRoots: [extensions] });
    expect(report).toMatchObject({ restored: [], skipped: [] }); expect(report.settled).toHaveLength(1);
    expect(await read()).toBe("/* edited */");
    expect(await receiptFiles()).toBe(0);
  });

  it("matches receipts stored under the real path when the extensions folder is reached through a link", async () => {
    await patch();
    const link = path.join(scratch, "linked-extensions");
    await fs.symlink(extensions, link, process.platform === "win32" ? "junction" : "dir");
    const result = await uninstallRestore(path.join(link, "nexus-hub.nexus-hub-settings-0.0.0"), storage);
    expect(result.report.restored).toHaveLength(1);
    expect(await read()).toBe(ORIGINAL);
  });

  it("restores nothing when another copy of the extension is still installed, as when an update removes an outdated version", async () => {
    await patch();
    await fs.mkdir(path.join(extensions, "nexus-hub.nexus-hub-settings-0.0.1"));
    const kept = await uninstallRestore(self(), storage);
    expect(kept).toMatchObject({ skipped: true, lines: ["Nexus-Hub Settings is still installed (nexus-hub.nexus-hub-settings-0.0.1); nothing was restored."] });
    expect(await read()).toBe(PATCHED);
    expect((await readEditorState(storage, extensions)).removed).toBeUndefined();
    // The other copy is itself marked for removal: this is a real uninstall.
    await fs.writeFile(path.join(extensions, ".obsolete"), JSON.stringify({ "nexus-hub.nexus-hub-settings-0.0.1": true }));
    expect((await uninstallRestore(self(), storage)).report.restored).toHaveLength(1);
    expect(await read()).toBe(ORIGINAL);
  });

  it("recognizes earlier changes inside the same lock as the restore", async () => {
    await patch();
    let held = false;
    await uninstallRestore(self(), storage, async (roots) => { held = (await fs.readdir(passLock(storage))).includes("adapter.lock"); expect(roots).toEqual([extensions]); return []; });
    expect(held).toBe(true);
  });
});

describe("renaming over a file another window is reading", () => {
  it("retries a refused rename until the reader lets go, and still reports a lasting refusal", async () => {
    const directory = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-rename-"));
    try {
      const target = path.join(directory, "wrapper-settings.json"), source = path.join(directory, "next.json");
      await fs.writeFile(target, "old"); await fs.writeFile(source, "new");
      let refusals = 3;
      const refusing = async (from: string, to: string): Promise<void> => { if (refusals-- > 0) { throw Object.assign(new Error("EPERM: operation not permitted"), { code: "EPERM" }); } await fs.rename(from, to); };
      await renameRetrying(source, target, 5_000, refusing);
      expect(await fs.readFile(target, "utf8")).toBe("new");
      refusals = Infinity;
      await fs.writeFile(source, "again");
      await expect(renameRetrying(source, target, 50, refusing)).rejects.toThrow("EPERM");
      await expect(renameRetrying(source, path.join(directory, "missing", "x.json"))).rejects.toThrow("ENOENT");
    } finally { await fs.rm(directory, { recursive: true, force: true }); }
  });
});
