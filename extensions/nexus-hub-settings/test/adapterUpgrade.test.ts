import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";

/**
 * A corrected adapter for a build already on the qualified list must reach files the earlier adapter changed: the
 * earlier output carries Nexus-Hub's own receipt, so it is replaced in place. Any other content stays preserved.
 * The list lookup and the patch text are replaced here; the install, backup and receipt code is the real one.
 */
const ORIGINAL = "activate();\n";
const hash = (text: string): string => createHash("sha256").update(text).digest("hex");
const adapter = vi.hoisted(() => ({ output: "" }));
vi.mock("../src/vendorQualification", async (original) => ({ ...(await original<typeof import("../src/vendorQualification")>()), qualifiedRecipes: () => ["codex-ui-exact"], listedMatch: async () => ({ recipes: ["codex-ui-exact"] }), recipeQualifiedForFile: () => true }));
vi.mock("../src/vendorUiPatch", async (original) => {
  const real = await original<typeof import("../src/vendorUiPatch")>();
  return { ...real, recipeForVersion: () => ({ version: "9.9.9", files: { "out/extension.js": createHash("sha256").update("activate();\n").digest("hex") }, codex: {} }), patchedUiSource: () => adapter.output };
});
import { installVendorUi } from "../src/vendorUiInstall";

let root = "", storage = "";
beforeEach(() => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-adapter-upgrade-"));
  root = path.join(base, "extensions", "openai.chatgpt-9.9.9"); storage = path.join(base, "native-ui");
  fs.mkdirSync(path.join(root, "out"), { recursive: true });
  fs.writeFileSync(path.join(root, "package.json"), JSON.stringify({ name: "chatgpt", publisher: "openai", version: "9.9.9" }));
  fs.writeFileSync(path.join(root, "out", "extension.js"), ORIGINAL);
  root = fs.realpathSync(root);
});
afterEach(() => { fs.rmSync(path.dirname(path.dirname(root)), { recursive: true, force: true }); });

describe("a corrected adapter for a listed build", () => {
  it("replaces the earlier adapter's own output in place, and keeps the original backup", async () => {
    adapter.output = ORIGINAL + "// adapter 1\n";
    await installVendorUi("codex", root, storage);
    expect(fs.readFileSync(path.join(root, "out", "extension.js"), "utf8")).toBe(adapter.output);
    adapter.output = ORIGINAL + "// adapter 2\n";
    await installVendorUi("codex", root, storage);
    expect(fs.readFileSync(path.join(root, "out", "extension.js"), "utf8")).toBe(ORIGINAL + "// adapter 2\n");
    const backups = fs.readdirSync(storage, { recursive: true }).map(String).filter((name) => name.includes(hash(ORIGINAL)));
    expect(backups.length).toBeGreaterThan(0);
  });

  it("still preserves content Nexus-Hub never wrote", async () => {
    adapter.output = ORIGINAL + "// adapter 1\n";
    await installVendorUi("codex", root, storage);
    fs.writeFileSync(path.join(root, "out", "extension.js"), ORIGINAL + "// someone else's edit\n");
    adapter.output = ORIGINAL + "// adapter 2\n";
    await expect(installVendorUi("codex", root, storage)).rejects.toThrow("customized native extension file was preserved");
    expect(fs.readFileSync(path.join(root, "out", "extension.js"), "utf8")).toBe(ORIGINAL + "// someone else's edit\n");
  });
});
