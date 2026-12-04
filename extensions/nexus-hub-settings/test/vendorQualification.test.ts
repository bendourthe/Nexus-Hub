import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { bundledQualifiedBuilds, listedFileMismatch, listedMatch, qualifiedEntries, qualifiedRecipes, recipeQualifiedForFile, type QualifiedBuild } from "../src/vendorQualification";
import { installPortableEffort, installProviderRecovery, installVendorUi, restoreVendorChanges, restoreVendorUi } from "../src/vendorUiInstall";
import { UI_RECIPES, uiHash } from "../src/vendorUiPatch";
import { listReceipts } from "../src/vendorReceipts";

// The bundled list is the only qualification source. These tests cover what the extension does when a listed
// build is not what the list says, when a build leaves the list, and when the vendor replaces a patched folder.
const VERSION = "26.9999.1";
const CODEX_EXT = "class P{internalNotificationHandlers=new Set;initialized=false;startCodexProcess(){return{success:true}}async initializeWebview(a,b,c,d){}}";
const manifest = (version = VERSION) => JSON.stringify({ publisher: "openai", name: "chatgpt", version, contributes: { commands: [{ command: "chatgpt.openSidebar", title: "Open Codex", icon: "$(codex)" }, { command: "chatgpt.newCodexPanel", title: "New" }], menus: { "editor/title": [{ command: "chatgpt.openSidebar", group: "navigation" }] } } }, null, 2) + "\n";
const listed = (files: Record<string, string>, recipes = ["native-recovery-anchor"], target = "win32-x64"): QualifiedBuild => ({ vendor: "codex", version: VERSION, source: "marketplace", target, files, recipes });

let scratch: string, extensions: string, root: string, storage: string;
const folder = async (name: string, code = CODEX_EXT, version = VERSION): Promise<string> => {
  const target = path.join(extensions, name);
  await fs.mkdir(path.join(target, "out"), { recursive: true });
  await fs.writeFile(path.join(target, "package.json"), manifest(version)); await fs.writeFile(path.join(target, "out", "extension.js"), code);
  return target;
};
beforeEach(async () => {
  scratch = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), "nexus-qualification-")));
  extensions = path.join(scratch, "extensions"); storage = path.join(scratch, "native-ui");
  root = await folder("openai.chatgpt-" + VERSION);
});
afterEach(() => fs.rm(scratch, { recursive: true, force: true }));

describe("the shipped list", () => {
  it("is data only: every entry names its registry, platform target, file hashes and recipes that exist in the extension", () => {
    const known = ["claude-ui-exact", "codex-ui-exact", "cursor-workbench-exact", "codex-tab-menu", "native-recovery-anchor", "native-effort-anchor"];
    const builds = bundledQualifiedBuilds();
    expect(builds.length).toBeGreaterThanOrEqual(5);
    for (const build of builds) {
      expect(Object.keys(build).sort()).toEqual(["files", "recipes", "source", "target", "vendor", "version"]);
      expect(["marketplace", "open-vsx", "cursor-app"]).toContain(build.source);
      expect(build.target).toMatch(/^(win32|darwin|linux)-(x64|arm64)$/);
      expect(build.recipes.every((recipe) => known.includes(recipe))).toBe(true);
      // An exact adapter is listed only for a build whose profile is in the extension, with the same file hashes.
      const recipe = UI_RECIPES[build.vendor].find((candidate) => candidate.version === build.version);
      expect(recipe?.files).toEqual(build.files);
    }
  });

  it("answers for exactly one vendor version, across the registries and targets that were qualified", () => {
    const builds = [listed({}, ["codex-tab-menu"]), listed({}, ["native-recovery-anchor"], "darwin-arm64"), { ...listed({}, ["codex-ui-exact"]), version: "26.9999.2" }];
    expect(qualifiedEntries("codex", VERSION, builds)).toHaveLength(2);
    expect(qualifiedRecipes("codex", VERSION, builds)).toEqual(["codex-tab-menu", "native-recovery-anchor"]);
    expect(qualifiedRecipes("codex", "26.9999.3", builds)).toEqual([]);
    expect(qualifiedRecipes("claude", VERSION, builds)).toEqual([]);
  });

  it("accepts a version when one of its entries matches every listed file", async () => {
    const hashes: Record<string, string> = { "a.js": "1".repeat(64), "b.js": "2".repeat(64) };
    const original = async (relative: string) => hashes[relative];
    expect(await listedFileMismatch("codex", VERSION, original, [listed(hashes)])).toBeUndefined();
    expect(await listedFileMismatch("codex", VERSION, original, [listed({ ...hashes, "b.js": "3".repeat(64) })])).toBe("b.js");
    expect(await listedFileMismatch("codex", VERSION, original, [listed({ "a.js": "9".repeat(64) }), listed(hashes, [], "linux-x64")])).toBeUndefined();
    expect(await listedFileMismatch("codex", VERSION, original, [listed({ "missing.js": "1".repeat(64) })])).toBe("missing.js");
    expect(await listedFileMismatch("codex", VERSION, original, [])).toBeUndefined();
  });
});

describe("a listed build whose files do not match the listed hashes", () => {
  it("is not patched, and the report names the build and the file", async () => {
    const qualified = [listed({ "out/extension.js": uiHash("another build under the same version") })];
    await expect(installProviderRecovery("codex", root, storage, { qualified })).rejects.toThrow(`Codex ${VERSION} is on the qualified list, but out/extension.js does not match the listed build, so nothing was changed. This build needs to be qualified again.`);
    await expect(installVendorUi("codex", root, storage, { qualified: [listed({ "out/extension.js": "0".repeat(64) }, ["codex-tab-menu"])] })).rejects.toThrow("does not match the listed build");
    expect(await fs.readFile(path.join(root, "out", "extension.js"), "utf8")).toBe(CODEX_EXT);
    expect(await fs.readFile(path.join(root, "package.json"), "utf8")).toBe(manifest());
    expect(await listReceipts(storage)).toEqual([]);
  });

  it("is patched when the files match, and stays qualified after Nexus-Hub changed them", async () => {
    const qualified = [listed({ "out/extension.js": uiHash(CODEX_EXT) })];
    expect(await installProviderRecovery("codex", root, storage, { qualified })).toBe(true);
    // The file now holds Nexus-Hub's output; its receipt records the listed original, so a second pass is not a mismatch.
    expect(await installProviderRecovery("codex", root, storage, { qualified })).toBe(false);
    // An edit by someone else on top of it is a mismatch again.
    await fs.appendFile(path.join(root, "out", "extension.js"), "/* edited */");
    await expect(installProviderRecovery("codex", root, storage, { qualified })).rejects.toThrow("does not match the listed build");
  });
});

describe("review fix P2-f: only the entry whose hashes match decides the recipes", () => {
  const other = uiHash("the same version as another registry ships it");

  it("returns the recipes of the matching entries and none of an entry listed for other bytes", async () => {
    const hashes: Record<string, string> = { "a.js": "1".repeat(64) };
    const original = async (relative: string) => hashes[relative];
    const builds = [listed(hashes, ["native-recovery-anchor"]), listed({ "a.js": "9".repeat(64) }, ["native-recovery-anchor", "codex-tab-menu", "native-effort-anchor"], "linux-x64")];
    expect(qualifiedRecipes("codex", VERSION, builds)).toEqual(["native-recovery-anchor", "codex-tab-menu", "native-effort-anchor"]);
    expect(await listedMatch("codex", VERSION, original, builds)).toEqual({ recipes: ["native-recovery-anchor"] });
    // Two matching entries (the same bytes on two targets) add up; a version with no matching entry allows nothing.
    expect((await listedMatch("codex", VERSION, original, [...builds, listed(hashes, ["codex-tab-menu"], "darwin-arm64")])).recipes).toEqual(["native-recovery-anchor", "codex-tab-menu"]);
    expect(await listedMatch("codex", VERSION, original, [builds[1]!])).toEqual({ recipes: [], mismatch: "a.js" });
    expect(await listedMatch("codex", VERSION, original, [])).toEqual({ recipes: [] });
  });

  it("writes nothing for a recipe that is listed only for other bytes under the same version", async () => {
    const qualified = [listed({ "out/extension.js": uiHash(CODEX_EXT) }, ["native-recovery-anchor"]), listed({ "out/extension.js": other }, ["codex-tab-menu", "native-effort-anchor"], "linux-x64")];
    expect(await installVendorUi("codex", root, storage, { qualified })).toMatchObject({ changed: false, pending: true });
    expect(await installPortableEffort("codex", root, storage, { qualified })).toBe(false);
    expect(await fs.readFile(path.join(root, "package.json"), "utf8")).toBe(manifest());
    expect(await listReceipts(storage)).toEqual([]);
    // The recipe of the matching entry still runs.
    expect(await installProviderRecovery("codex", root, storage, { qualified })).toBe(true);
    expect((await listReceipts(storage)).map((item) => item.receipt?.recipe)).toEqual(["native-recovery-anchor"]);
  });

  it("restores a change whose recipe stays listed only for other bytes", async () => {
    const mine = { "out/extension.js": uiHash(CODEX_EXT) };
    await installProviderRecovery("codex", root, storage, { qualified: [listed(mine)] });
    // The next release keeps the recipe for this version, but only on the other registry's bytes.
    const next = [listed(mine, []), listed({ "out/extension.js": other }, ["native-recovery-anchor"], "linux-x64")];
    expect(recipeQualifiedForFile("codex", VERSION, "native-recovery-anchor", "out/extension.js", mine["out/extension.js"]!, next)).toBe(false);
    expect(recipeQualifiedForFile("codex", VERSION, "native-recovery-anchor", "out/extension.js", mine["out/extension.js"]!, [listed(mine)])).toBe(true);
    // A file the entry does not name (the manifest of the menu edit) is judged by the recipe alone.
    expect(recipeQualifiedForFile("codex", VERSION, "codex-tab-menu", "package.json", "5".repeat(64), [listed(mine, ["codex-tab-menu"])])).toBe(true);
    const result = await restoreVendorChanges(storage, { extensionsRoots: [extensions] }, "unqualified", { qualified: next, adopt: false });
    expect(result.report.restored.map((entry) => entry.relative)).toEqual(["out/extension.js"]);
    expect(await fs.readFile(path.join(root, "out", "extension.js"), "utf8")).toBe(CODEX_EXT);
  });
});

describe("a build that leaves the list in a newer release", () => {
  it("has its receipts restored at the next start, with no recipe or list entry needed for the restore", async () => {
    const qualified = [listed({ "out/extension.js": uiHash(CODEX_EXT) })];
    await installProviderRecovery("codex", root, storage, { qualified });
    expect(await fs.readFile(path.join(root, "out", "extension.js"), "utf8")).not.toBe(CODEX_EXT);
    // The newer release ships a list without this build.
    const result = await restoreVendorChanges(storage, { extensionsRoots: [extensions] }, "unqualified", { qualified: [], adopt: false });
    expect(result.report.restored.map((entry) => [entry.relative, entry.build, entry.recipe])).toEqual([["out/extension.js", VERSION, "native-recovery-anchor"]]);
    expect(await fs.readFile(path.join(root, "out", "extension.js"), "utf8")).toBe(CODEX_EXT);
    // And it is not patched again.
    expect(await installProviderRecovery("codex", root, storage, { qualified: [] })).toBe(false);
  });
});

describe("a vendor folder replaced while patched", () => {
  it("leaves nothing to restore for the old folder and patches the new folder only when it is qualified", async () => {
    const qualified = [listed({ "out/extension.js": uiHash(CODEX_EXT) })];
    await installProviderRecovery("codex", root, storage, { qualified });
    expect(await listReceipts(storage)).toHaveLength(1);
    // The editor has no pre-update hook: the update simply removes the patched folder and unpacks a new one.
    await fs.rm(root, { recursive: true });
    const next = await folder("openai.chatgpt-26.9999.2", CODEX_EXT + "/* next build */", "26.9999.2");
    const result = await restoreVendorChanges(storage, { extensionsRoots: [extensions] }, "unqualified", { qualified, adopt: false });
    expect(result.report).toMatchObject({ restored: [], skipped: [] });
    expect(await listReceipts(storage)).toEqual([]);
    // The new build is not on the list: untouched.
    expect(await installProviderRecovery("codex", next, storage, { qualified })).toBe(false);
    expect(await fs.readFile(path.join(next, "out", "extension.js"), "utf8")).toBe(CODEX_EXT + "/* next build */");
    // Once a release lists it, it is patched, with a receipt.
    const relisted = [...qualified, { ...listed({ "out/extension.js": uiHash(CODEX_EXT + "/* next build */") }), version: "26.9999.2" }];
    expect(await installProviderRecovery("codex", next, storage, { qualified: relisted })).toBe(true);
    expect((await restoreVendorUi(storage, next)).restored).toHaveLength(1);
  });
});
