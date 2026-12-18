import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { adoptFieldPatches, installVendorUi, restoreVendorUi, installPortableEffort, installProviderRecovery, restoreVendorChanges, vendorBuildStatus } from "../src/vendorUiInstall";
import { UI_RECIPES, uiHash } from "../src/vendorUiPatch";
import { bundledQualifiedBuilds, parseQualifiedBuilds, qualifiedRecipes, type QualifiedBuild } from "../src/vendorQualification";
import { listReceipts } from "../src/vendorReceipts";

// A build the bundled list does not name. Tests qualify it through the `qualified` seam; the product never passes one.
const UNVERIFIED = "26.9999.1";
const MENU: QualifiedBuild[] = [{ vendor: "codex", version: UNVERIFIED, files: {}, recipes: ["codex-tab-menu"] }];
const ANCHORS: QualifiedBuild[] = [
  { vendor: "codex", version: UNVERIFIED, files: {}, recipes: ["codex-tab-menu", "native-recovery-anchor", "native-effort-anchor"] },
  { vendor: "claude", version: UNVERIFIED, files: {}, recipes: ["native-recovery-anchor", "native-effort-anchor"] },
];
const manifest = (overrides: Record<string, unknown> = {}) => JSON.stringify({
  publisher: "openai", name: "chatgpt", version: UNVERIFIED,
  contributes: {
    commands: [{ command: "chatgpt.openSidebar", title: "Open Codex", icon: "$(codex)" }, { command: "chatgpt.newCodexPanel", title: "New Codex Panel" }],
    menus: { "editor/title": [{ command: "chatgpt.openSidebar", group: "navigation" }] },
  },
  ...overrides,
}, null, 2) + "\n";
const CLAUDE_MANIFEST = JSON.stringify({ publisher: "anthropic", name: "claude-code", version: UNVERIFIED });
const CODEX_EXT = "class P{internalNotificationHandlers=new Set;initialized=false;startCodexProcess(){return{success:true}}async initializeWebview(a,b,c,d){}}";
const CODEX_WEB = 'function Other({listModelsData:unused}){}function Catalog(){let{data:x,isLoading:y}=query(z);return {listModelsData:x}}function Select(e,t){let session=e===void 0?null:e;let context=(0,React.use)(Context);let result;return result={...base,modelSettings:settings,setModelAndReasoningEffortForNextTurn:next,setModelAndReasoningEffort:draft},result}';
const CLAUDE_EXT = "class C{channels=new Map;restartSessionsWhenIdle(){}getCurrentState(){return{}}}";
const CLAUDE_WEB = "class Owner {adoptAppliedEffort(){} update(){let config=this.connection.value?.config.value,applied=config?.claudeSettings?.applied,next=applied.effort;}}";

let scratch: string, extensions: string, root: string, claude: string, storage: string;
const read = (relative: string, base = root) => fs.readFile(path.join(base, relative), "utf8");
async function tree(base: string, files: Record<string, string>): Promise<void> {
  for (const [relative, text] of Object.entries(files)) { await fs.mkdir(path.dirname(path.join(base, relative)), { recursive: true }); await fs.writeFile(path.join(base, relative), text); }
}
async function snapshot(base: string): Promise<Record<string, string>> {
  const out: Record<string, string> = {};
  for (const entry of await fs.readdir(base, { recursive: true, withFileTypes: true })) {
    if (!entry.isFile()) { continue; }
    const file = path.join(entry.parentPath, entry.name);
    out[path.relative(base, file)] = uiHash(await fs.readFile(file, "utf8"));
  }
  return out;
}
const scope = () => ({ extensionsRoots: [extensions] });
/** What an editor looked like before this release: patched files and their saved originals, but no receipt. */
const forgetReceipts = () => fs.rm(path.join(storage, "receipts"), { recursive: true, force: true });

beforeEach(async () => {
  scratch = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), "nexus-codex-menu-")));
  extensions = path.join(scratch, "extensions");
  root = path.join(extensions, "openai.chatgpt-" + UNVERIFIED);
  claude = path.join(extensions, "anthropic.claude-code-" + UNVERIFIED);
  storage = path.join(scratch, "native-ui");
  await tree(root, { "package.json": manifest(), "out/extension.js": CODEX_EXT, "webview/assets/app-initial-x.js": CODEX_WEB });
  await tree(claude, { "package.json": CLAUDE_MANIFEST, "extension.js": CLAUDE_EXT, "webview/index.js": CLAUDE_WEB });
});
afterEach(() => fs.rm(scratch, { recursive: true, force: true }));

describe("the bundled qualified list", () => {
  it("holds exactly the exact-build recipes, with the same file hashes, and no anchor recipe", () => {
    const builds = bundledQualifiedBuilds();
    for (const vendor of ["claude", "codex", "cursor"] as const) {
      expect(builds.filter((build) => build.vendor === vendor).map((build) => [build.version, build.files])).toEqual(UI_RECIPES[vendor].map((recipe) => [recipe.version, recipe.files]));
    }
    expect(qualifiedRecipes("codex", "26.1120.50957")).toEqual(["codex-ui-exact", "codex-tab-menu"]);
    expect(qualifiedRecipes("claude", "2.1.332")).toEqual(["claude-ui-exact"]);
    expect(qualifiedRecipes("cursor", "3.29.9")).toEqual(["cursor-workbench-exact"]);
    expect(builds.flatMap((build) => build.recipes).filter((recipe) => recipe.startsWith("native-"))).toEqual([]);
    expect(qualifiedRecipes("codex", UNVERIFIED)).toEqual([]);
  });

  it("qualifies nothing for an empty entry and rejects a malformed list", () => {
    expect(qualifiedRecipes("codex", UNVERIFIED, [{ vendor: "codex", version: UNVERIFIED, files: {}, recipes: [] }])).toEqual([]);
    const entry = (fields: Record<string, unknown>) => JSON.stringify({ schema: 1, builds: [{ vendor: "codex", version: "1", source: "marketplace", target: "win32-x64", files: { "a.js": "a".repeat(64) }, recipes: [], ...fields }] });
    expect(parseQualifiedBuilds(entry({}))).toEqual([{ vendor: "codex", version: "1", source: "marketplace", target: "win32-x64", files: { "a.js": "a".repeat(64) }, recipes: [] }]);
    // Review fix P2-f: an entry without file hashes would qualify every build of that version, so the shipped list may not hold one.
    for (const text of ["{}", entry({ vendor: "other" }), entry({ files: {} }), entry({ files: [] }), entry({ files: { a: "nothex" } }), entry({ recipes: "all" }), entry({ source: undefined }), entry({ target: "" }), entry({ version: 1 })]) {
      expect(() => parseQualifiedBuilds(text)).toThrow("qualified build list is invalid");
    }
  });
});

describe("an unqualified build is never written", () => {
  it("reports pending and leaves every vendor file and the storage folder untouched", async () => {
    const before = { codex: await snapshot(root), claude: await snapshot(claude) };
    expect(await installVendorUi("codex", root, storage)).toEqual({ changed: false, receipt: "", menuOnly: true, pending: true, version: UNVERIFIED });
    expect(await installVendorUi("claude", claude, storage)).toMatchObject({ changed: false, pending: true, version: UNVERIFIED });
    for (const vendor of ["codex", "claude"] as const) {
      const base = vendor === "codex" ? root : claude;
      expect(await installProviderRecovery(vendor, base, storage)).toBe(false);
      expect(await installPortableEffort(vendor, base, storage)).toBe(false);
      expect(await vendorBuildStatus(vendor, base)).toEqual({ version: UNVERIFIED, exact: false, menu: false, recovery: false, effort: false });
    }
    expect({ codex: await snapshot(root), claude: await snapshot(claude) }).toEqual(before);
    expect(await listReceipts(storage)).toEqual([]);
    expect((await fs.readdir(storage, { recursive: true }).catch(() => [] as string[])).filter((name) => /receipt|originals|recovery|effort/.test(name))).toEqual([]);
  });

  it("does not treat a listed version as qualified when the extension has no recipe for it", async () => {
    const listed: QualifiedBuild[] = [{ vendor: "claude", version: UNVERIFIED, files: {}, recipes: ["claude-ui-exact"] }];
    expect(await vendorBuildStatus("claude", claude, { qualified: listed })).toMatchObject({ exact: false });
    expect(await installVendorUi("claude", claude, storage, { qualified: listed })).toMatchObject({ pending: true });
  });

  it("rejects a folder whose manifest belongs to another publisher", async () => {
    await fs.writeFile(path.join(root, "package.json"), manifest({ publisher: "someone-else" }));
    await expect(installVendorUi("codex", root, storage, { qualified: MENU })).rejects.toThrow("identity is not recognized");
    await expect(installProviderRecovery("codex", root, storage, { qualified: ANCHORS })).rejects.toThrow("identity is not recognized");
    await expect(vendorBuildStatus("cursor", root)).rejects.toThrow("Cursor application identity");
  });
});

describe("anchor recipes on a build qualified for them", () => {
  it("backs up, syntax-checks, records a receipt and idempotently installs the Claude effort view", async () => {
    expect(await installPortableEffort("claude", claude, storage, { qualified: ANCHORS })).toBe(true);
    const after = await read("webview/index.js", claude); expect(after).toContain("config?.nexusEffort");
    expect(await installPortableEffort("claude", claude, storage, { qualified: ANCHORS })).toBe(false);
    const directories = await fs.readdir(path.join(storage, "effort"));
    const directory = path.join(storage, "effort", directories[0]!);
    const backups = await fs.readdir(directory); expect(backups).toHaveLength(1);
    expect(await fs.readFile(path.join(directory, backups[0]!), "utf8")).toBe(CLAUDE_WEB);
    const [entry] = await listReceipts(storage);
    expect(entry!.receipt).toMatchObject({ vendor: "claude", extensionsRoot: extensions, root: claude, relative: "webview/index.js", original: uiHash(CLAUDE_WEB), written: uiHash(after), backup: path.join(directory, backups[0]!), recipe: "native-effort-anchor", build: UNVERIFIED });
  });

  it("restores every anchor change of both vendors to byte-identical originals from receipts alone", async () => {
    const before = { codex: await snapshot(root), claude: await snapshot(claude) };
    for (const [vendor, base] of [["codex", root], ["claude", claude]] as const) {
      expect(await installProviderRecovery(vendor, base, storage, { qualified: ANCHORS })).toBe(true);
      expect(await installProviderRecovery(vendor, base, storage, { qualified: ANCHORS })).toBe(false);
      expect(await installPortableEffort(vendor, base, storage, { qualified: ANCHORS })).toBe(true);
    }
    expect(await read("out/extension.js")).toContain("nexusHub.nativeRecovery.v1");
    expect(await listReceipts(storage)).toHaveLength(4);
    expect((await restoreVendorUi(storage, root)).restored.map((entry) => entry.relative).sort()).toEqual(["out/extension.js", "webview/assets/app-initial-x.js"]);
    expect((await restoreVendorUi(storage, claude)).restored).toHaveLength(2);
    expect({ codex: await snapshot(root), claude: await snapshot(claude) }).toEqual(before);
    expect(await listReceipts(storage)).toEqual([]);
  });

  it("refuses a missing or ambiguous anchor, names the build, and proposes qualification", async () => {
    await fs.writeFile(path.join(root, "out", "extension.js"), "class A{}");
    await expect(installProviderRecovery("codex", root, storage, { qualified: ANCHORS })).rejects.toThrow(`Build ${UNVERIFIED} needs to be qualified again; nothing was changed.`);
    await fs.writeFile(path.join(root, "webview", "assets", "app-initial-x.js"), "setModelAndReasoningEffortForNextTurn: changed");
    await expect(installPortableEffort("codex", root, storage, { qualified: ANCHORS })).rejects.toThrow(`Build ${UNVERIFIED} needs to be qualified again`);
    await fs.writeFile(path.join(claude, "webview", "index.js"), CLAUDE_WEB + CLAUDE_WEB);
    await expect(installPortableEffort("claude", claude, storage, { qualified: ANCHORS })).rejects.toThrow(`Build ${UNVERIFIED} needs to be qualified again`);
    expect(await read("out/extension.js")).toBe("class A{}");
    expect(await listReceipts(storage)).toEqual([]);
  });

  it("preserves a malformed native effort source instead of installing invalid code", async () => {
    const source = "adoptAppliedEffort(;let cfg=this.connection.value?.config.value,applied=cfg?.claudeSettings?.applied,next=1;";
    await fs.writeFile(path.join(claude, "webview/index.js"), source);
    await expect(installPortableEffort("claude", claude, storage, { qualified: ANCHORS })).rejects.toThrow("syntax");
    expect(await read("webview/index.js", claude)).toBe(source);
    expect(await listReceipts(storage)).toEqual([]);
  });

  it("aborts when the vendor folder changes during the write, and leaves no receipt", async () => {
    await expect(installProviderRecovery("codex", root, storage, { qualified: ANCHORS, beforeWrite: () => fs.writeFile(path.join(root, "package.json"), manifest({ version: "26.9999.2" })) })).rejects.toThrow(/changed during/);
    expect(await read("out/extension.js")).toBe(CODEX_EXT);
    expect(await listReceipts(storage)).toEqual([]);
  });
});

describe("installVendorUi on a Codex build qualified for the tab menu only", () => {
  it("routes the editor title button, records a receipt, and leaves the code files untouched", async () => {
    const result = await installVendorUi("codex", root, storage, { qualified: MENU });
    expect(result).toMatchObject({ changed: true, menuOnly: true, pending: false, version: UNVERIFIED });
    const menu = JSON.parse(await read("package.json")).contributes.menus["editor/title"];
    expect(menu).toEqual([{ command: "chatgpt.openSidebar", group: "navigation", when: "!nexusHubSettings.enabled" }, { command: "nexusHubSettings.openCodex", group: "navigation", when: "nexusHubSettings.enabled" }]);
    expect(await read("out/extension.js")).toBe(CODEX_EXT);
    expect(JSON.parse(await fs.readFile(result.receipt, "utf8"))).toMatchObject({ version: UNVERIFIED, files: [{ relative: "package.json" }] });
    const [entry] = await listReceipts(storage);
    expect(entry!.receipt).toMatchObject({ vendor: "codex", relative: "package.json", original: uiHash(manifest()), recipe: "codex-tab-menu", build: UNVERIFIED });
    expect(await fs.readFile(entry!.receipt!.backup, "utf8")).toBe(manifest());
  });

  it("is idempotent and restores the exact original manifest", async () => {
    await installVendorUi("codex", root, storage, { qualified: MENU });
    expect((await installVendorUi("codex", root, storage, { qualified: MENU })).changed).toBe(false);
    expect((await restoreVendorUi(storage, root)).restored).toHaveLength(1);
    expect(await read("package.json")).toBe(manifest());
  });

  it("preserves a Codex menu whose structure changed", async () => {
    const changed = manifest({ contributes: { commands: [], menus: { "editor/title": [] } } });
    await fs.writeFile(path.join(root, "package.json"), changed);
    await expect(installVendorUi("codex", root, storage, { qualified: MENU })).rejects.toThrow("The Codex editor menu");
    expect(await read("package.json")).toBe(changed);
  });
});

describe("adapter write safety", () => {
  const updated = () => manifest({ version: "26.9999.2", description: "a vendor update landed" });

  it("preserves a vendor update that lands between validation and patching, and leaves no receipt", async () => {
    let installedUpdate = "";
    await expect(installVendorUi("codex", root, storage, {
      qualified: MENU, beforeWrite: async (file) => { installedUpdate = updated(); await fs.writeFile(file, installedUpdate); },
    })).rejects.toThrow(/changed during/);
    expect(await read("package.json")).toBe(installedUpdate);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("receipt.json"))).toBe(false);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("adapter.lock"))).toBe(false);
    expect(await listReceipts(storage)).toEqual([]);
  });

  it("preserves a vendor update between patching and the restore, and restores nothing it does not own", async () => {
    await installVendorUi("codex", root, storage, { qualified: MENU });
    const vendorUpdate = (await read("package.json")).replace("Open Codex", "Open Codex (vendor edit)");
    await fs.writeFile(path.join(root, "package.json"), vendorUpdate);
    const report = await restoreVendorUi(storage, root);
    expect(report.restored).toEqual([]); expect(report.skipped[0]!.reason).toContain("left alone");
    expect(await read("package.json")).toBe(vendorUpdate);
  });

  it("preserves a vendor update that lands between restore validation and the restore write", async () => {
    await installVendorUi("codex", root, storage, { qualified: MENU });
    let landed = "";
    const report = await restoreVendorUi(storage, root, {
      beforeWrite: async (file) => { landed = (await fs.readFile(file, "utf8")).replace("Open Codex", "Open Codex (late edit)"); await fs.writeFile(file, landed); },
    });
    expect(report.skipped[0]!.reason).toContain("changed during the restore");
    expect(await read("package.json")).toBe(landed);
  });

  it("serializes concurrent installs so one manifest edit results and every call settles", async () => {
    const results = await Promise.all([1, 2, 3, 4].map(() => installVendorUi("codex", root, storage, { qualified: MENU })));
    expect(results.filter((result) => result.changed)).toHaveLength(1);
    const menu = JSON.parse(await read("package.json")).contributes.menus["editor/title"] as { command: string }[];
    expect(menu.filter((item) => item.command === "nexusHubSettings.openCodex")).toHaveLength(1);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("adapter.lock"))).toBe(false);
    expect(await listReceipts(storage)).toHaveLength(1);
  });

  it("gives up without changing anything while another operation holds the lock", async () => {
    const first = await installVendorUi("codex", root, storage, { qualified: MENU });
    const directory = path.dirname(first.receipt);
    await restoreVendorUi(storage, root);
    const before = await read("package.json");
    await fs.writeFile(path.join(directory, "adapter.lock"), "held");
    const pending = installVendorUi("codex", root, storage, { qualified: MENU });
    const settled = await Promise.race([pending.then(() => "done", () => "error"), new Promise((resolve) => setTimeout(() => resolve("waiting"), 300))]);
    expect(settled).toBe("waiting");
    expect(await read("package.json")).toBe(before);
    await fs.unlink(path.join(directory, "adapter.lock"));
    expect((await pending).changed).toBe(true);
  });

  it("removes a lock left behind by a crashed operation", async () => {
    const first = await installVendorUi("codex", root, storage, { qualified: MENU });
    const directory = path.dirname(first.receipt);
    await restoreVendorUi(storage, root);
    const lock = path.join(directory, "adapter.lock");
    await fs.writeFile(lock, "crashed");
    const old = new Date(Date.now() - 120_000);
    await fs.utimes(lock, old, old);
    expect((await installVendorUi("codex", root, storage, { qualified: MENU })).changed).toBe(true);
  });
});

describe("changes made before receipts existed", () => {
  /** Every layer the earlier releases wrote to an unqualified build: both anchor patches and the Codex tab menu. */
  async function fieldPatch(): Promise<void> {
    await installVendorUi("codex", root, storage, { qualified: MENU });
    for (const [vendor, base] of [["codex", root], ["claude", claude]] as const) {
      await installProviderRecovery(vendor, base, storage, { qualified: ANCHORS });
      await installPortableEffort(vendor, base, storage, { qualified: ANCHORS });
    }
    await forgetReceipts();
  }

  it("recognizes version-agnostic recovery and effort patches and the menu edit, and restores byte-identical originals", async () => {
    const before = { codex: await snapshot(root), claude: await snapshot(claude) };
    await fieldPatch();
    expect({ codex: await snapshot(root), claude: await snapshot(claude) }).not.toEqual(before);
    // The bundled list does not name this build, so the field restore undoes all five files.
    const result = await restoreVendorChanges(storage, scope(), "unqualified");
    expect(result.field.adopted).toHaveLength(5); expect(result.field.unrecognized).toEqual([]);
    expect(result.report.restored).toHaveLength(5); expect(result.report.skipped).toEqual([]);
    expect(result.lines).toContain(`Restored Codex ${UNVERIFIED}: package.json.`);
    expect({ codex: await snapshot(root), claude: await snapshot(claude) }).toEqual(before);
    // A second run finds nothing: the restore is safe to repeat.
    expect((await restoreVendorChanges(storage, scope(), "unqualified")).lines).toEqual([]);
  });

  it("only gives receipts to changes of the editor that runs it, because the storage folder is shared", async () => {
    await fieldPatch();
    const patched = await snapshot(root);
    const other = await restoreVendorChanges(storage, { extensionsRoots: [path.join(scratch, "cursor-extensions")] }, "all");
    expect(other.field.adopted).toEqual([]); expect(other.report.restored).toEqual([]);
    expect(await snapshot(root)).toEqual(patched);
    expect(await adoptFieldPatches(storage, { extensionsRoots: [] })).toEqual({ adopted: [], unrecognized: [] });
  });

  it("leaves alone and lists a patched file that matches neither the original nor the adapter output", async () => {
    await fieldPatch();
    const edited = (await read("out/extension.js")) + "/* someone edited this */";
    await fs.writeFile(path.join(root, "out", "extension.js"), edited);
    const result = await restoreVendorChanges(storage, scope(), "unqualified");
    expect(result.field.unrecognized).toEqual([{ vendor: "codex", root, relative: "out/extension.js", reason: expect.stringContaining("matches neither the vendor original nor what Nexus-Hub wrote") }]);
    expect(result.lines.some((line) => line.startsWith("Not restored Codex: out/extension.js in openai.chatgpt-") && line.includes("Reinstall Codex"))).toBe(true);
    expect(await read("out/extension.js")).toBe(edited);
    expect(result.report.restored).toHaveLength(4);
  });

  it("lists a missing original with the instruction to reinstall that vendor extension", async () => {
    await fieldPatch();
    await fs.rm(path.join(storage, "recovery"), { recursive: true });
    const patched = await read("extension.js", claude);
    const result = await restoreVendorChanges(storage, scope(), "unqualified");
    expect(result.field.unrecognized.map((item) => item.reason)).toEqual([expect.stringContaining("saved original is missing"), expect.stringContaining("saved original is missing")]);
    expect(result.field.unrecognized.find((item) => item.vendor === "claude")!.reason).toContain("Reinstall Claude Code");
    expect(await read("extension.js", claude)).toBe(patched);
  });

  it("lists a legacy menu receipt whose saved original is gone instead of guessing it", async () => {
    await fieldPatch();
    for (const name of await fs.readdir(storage)) { if (name.startsWith("codex-")) { await fs.rm(path.join(storage, name, "originals"), { recursive: true }); } }
    const patched = await read("package.json");
    const result = await restoreVendorChanges(storage, scope(), "unqualified");
    expect(result.report.skipped).toEqual([expect.objectContaining({ relative: "package.json", reason: expect.stringContaining("saved original is missing") })]);
    expect(await read("package.json")).toBe(patched);
  });

  it("restores a Cursor workbench and its integrity checksum together, only for the Cursor that runs it", async () => {
    const app = path.join(scratch, "cursor-app");
    const originals = { "out/vs/workbench/workbench.desktop.main.js": "/* workbench */", "product.json": '{"checksums":{"vs/workbench/workbench.desktop.main.js":"original"}}' };
    const written = { "out/vs/workbench/workbench.desktop.main.js": "/* workbench */ /* nexusHubSettings.cursor.applyEffort */", "product.json": '{"checksums":{"vs/workbench/workbench.desktop.main.js":"patched"}}' };
    await tree(app, written);
    const directory = path.join(storage, "cursor-" + uiHash(app).slice(0, 20));
    await tree(directory, Object.fromEntries(Object.values(originals).map((text) => [path.join("originals", uiHash(text)), text])));
    await fs.writeFile(path.join(directory, "receipt.json"), JSON.stringify({ schema: 1, vendor: "cursor", version: "3.29.9", root: app, files: Object.keys(originals).map((relative) => ({ relative, original: uiHash(originals[relative as keyof typeof originals]), written: uiHash(written[relative as keyof typeof written]) })) }));
    // VS Code shares the storage folder but is not that Cursor: nothing is adopted or restored.
    expect((await restoreVendorChanges(storage, scope(), "all")).report.restored).toEqual([]);
    const result = await restoreVendorChanges(storage, { extensionsRoots: [extensions], cursorRoot: app }, "all");
    expect(result.report.restored.map((entry) => [entry.vendor, entry.relative, entry.recipe, entry.build]).sort()).toEqual([["cursor", "out/vs/workbench/workbench.desktop.main.js", "cursor-workbench-exact", "3.29.9"], ["cursor", "product.json", "cursor-workbench-exact", "3.29.9"]]);
    for (const [relative, text] of Object.entries(originals)) { expect(await read(relative, app)).toBe(text); }
  });
});

describe("a build that leaves the qualified list", () => {
  it("keeps its changes while listed, restores them once unlisted, and undo restores them either way", async () => {
    await installVendorUi("codex", root, storage, { qualified: ANCHORS });
    await installProviderRecovery("codex", root, storage, { qualified: ANCHORS });
    const patched = await snapshot(root);
    expect((await restoreVendorChanges(storage, scope(), "unqualified", { qualified: ANCHORS })).report.restored).toEqual([]);
    expect(await snapshot(root)).toEqual(patched);
    // The recovery recipe is revoked for this build; the menu stays qualified.
    const revoked = await restoreVendorChanges(storage, scope(), "unqualified", { qualified: MENU });
    expect(revoked.report.restored.map((entry) => entry.relative)).toEqual(["out/extension.js"]);
    expect(await read("out/extension.js")).toBe(CODEX_EXT);
    expect(await read("package.json")).not.toBe(manifest());
    // Undo needs no list at all.
    expect((await restoreVendorChanges(storage, scope(), "all", { qualified: MENU, adopt: false })).report.restored.map((entry) => entry.relative)).toEqual(["package.json"]);
    expect(await read("package.json")).toBe(manifest());
  });
});

describe("an entry that lists only the menu recipe and the manifest hash", () => {
  const entry = (hash: string): QualifiedBuild[] => [{ vendor: "codex", version: UNVERIFIED, source: "marketplace", target: "win32-x64", files: { "package.json": hash }, recipes: ["codex-tab-menu"] }];

  it("installs the menu edit and nothing else, with no change to install code", async () => {
    const before = { host: await read("out/extension.js"), web: await read("webview/assets/use-model-settings-1.js").catch(() => "") };
    const result = await installVendorUi("codex", root, storage, { qualified: entry(uiHash(manifest())) });
    expect(result).toMatchObject({ changed: true, menuOnly: true, pending: false });
    const receipts = await listReceipts(storage);
    expect(receipts.map((item) => item.receipt?.relative)).toEqual(["package.json"]);
    expect(receipts[0]!.receipt).toMatchObject({ recipe: "codex-tab-menu" });
    expect(await read("out/extension.js")).toBe(before.host);
    expect(JSON.parse(await read("package.json")).contributes.menus["editor/title"]).toHaveLength(2);
  });

  it("stays qualified after its own edit, judged by the original the receipt recorded", async () => {
    const qualified = entry(uiHash(manifest()));
    await installVendorUi("codex", root, storage, { qualified });
    expect((await installVendorUi("codex", root, storage, { qualified })).changed).toBe(false);
  });

  it("refuses a manifest whose hash differs from the listed one and changes nothing", async () => {
    await expect(installVendorUi("codex", root, storage, { qualified: entry("0".repeat(64)) })).rejects.toThrow("does not match the listed build");
    expect(await read("package.json")).toBe(manifest());
    expect(await listReceipts(storage)).toEqual([]);
  });
});
