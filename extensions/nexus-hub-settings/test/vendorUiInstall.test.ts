import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { installVendorUi, restoreVendorUi, installPortableEffort } from "../src/vendorUiInstall";
import { UI_RECIPES } from "../src/vendorUiPatch";

const UNVERIFIED = "26.9999.1";
const manifest = (overrides: Record<string, unknown> = {}) => JSON.stringify({
  publisher: "openai", name: "chatgpt", version: UNVERIFIED,
  contributes: {
    commands: [{ command: "chatgpt.openSidebar", title: "Open Codex", icon: "$(codex)" }, { command: "chatgpt.newCodexPanel", title: "New Codex Panel" }],
    menus: { "editor/title": [{ command: "chatgpt.openSidebar", group: "navigation" }] },
  },
  ...overrides,
}, null, 2) + "\n";

let scratch: string, root: string, storage: string;
const read = (relative: string) => fs.readFile(path.join(root, relative), "utf8");
beforeEach(async () => {
  scratch = await fs.mkdtemp(path.join(os.tmpdir(), "nexus-codex-menu-"));
  root = await fs.realpath(scratch).then((real) => path.join(real, "openai.chatgpt-" + UNVERIFIED));
  storage = path.join(scratch, "native-ui");
  await fs.mkdir(path.join(root, "out"), { recursive: true });
  await fs.writeFile(path.join(root, "package.json"), manifest());
  await fs.writeFile(path.join(root, "out", "extension.js"), "/* vendor code */\n");
});
afterEach(() => fs.rm(scratch, { recursive: true, force: true }));

it("backs up, syntax-checks, and idempotently installs a Claude effort view regardless of version", async () => {
  await fs.mkdir(path.join(root, "webview"));
  const source = 'class Owner {adoptAppliedEffort(){} update(){let config=this.connection.value?.config.value,applied=config?.claudeSettings?.applied,next=applied.effort;}}';
  await fs.writeFile(path.join(root, "webview/index.js"), source);
  expect(await installPortableEffort("claude", root, storage)).toBe(true);
  const after = await read("webview/index.js"); expect(after).toContain("config?.nexusEffort");
  expect(await installPortableEffort("claude", root, storage)).toBe(false);
  const directories = await fs.readdir(path.join(storage, "effort"));
  const directory = path.join(storage, "effort", directories[0]!);
  const backups = await fs.readdir(directory); expect(backups).toHaveLength(1);
  expect(await fs.readFile(path.join(directory, backups[0]!), "utf8")).toBe(source);
});

it("preserves a malformed native effort source instead of installing invalid code", async () => {
  await fs.mkdir(path.join(root, "webview"));
  const source = 'adoptAppliedEffort(;let cfg=this.connection.value?.config.value,applied=cfg?.claudeSettings?.applied,next=1;';
  await fs.writeFile(path.join(root, "webview/index.js"), source);
  await expect(installPortableEffort("claude", root, storage)).rejects.toThrow("syntax");
  expect(await read("webview/index.js")).toBe(source);
});

describe("installVendorUi on an unverified Codex build", () => {
  it("routes the editor title button and leaves the pinned code files untouched", async () => {
    const result = await installVendorUi("codex", root, storage);
    expect(result).toMatchObject({ changed: true, menuOnly: true });
    const menu = JSON.parse(await read("package.json")).contributes.menus["editor/title"];
    expect(menu).toEqual([{ command: "chatgpt.openSidebar", group: "navigation", when: "!nexusHubSettings.enabled" }, { command: "nexusHubSettings.openCodex", group: "navigation", when: "nexusHubSettings.enabled" }]);
    expect(await read("out/extension.js")).toBe("/* vendor code */\n");
    expect(JSON.parse(await fs.readFile(result.receipt, "utf8"))).toMatchObject({ version: UNVERIFIED, files: [{ relative: "package.json" }] });
  });

  it("is idempotent and restores the exact original manifest", async () => {
    const first = await installVendorUi("codex", root, storage);
    expect((await installVendorUi("codex", root, storage)).changed).toBe(false);
    await restoreVendorUi(first.receipt);
    expect(await read("package.json")).toBe(manifest());
  });

  it("preserves a Codex menu whose structure changed", async () => {
    const changed = manifest({ contributes: { commands: [], menus: { "editor/title": [] } } });
    await fs.writeFile(path.join(root, "package.json"), changed);
    await expect(installVendorUi("codex", root, storage)).rejects.toThrow("The Codex editor menu");
    expect(await read("package.json")).toBe(changed);
  });

  it("rejects a manifest from another publisher", async () => {
    await fs.writeFile(path.join(root, "package.json"), manifest({ publisher: "someone-else" }));
    await expect(installVendorUi("codex", root, storage)).rejects.toThrow("identity is not recognized");
  });

  it("preserves a new Claude build without treating the optional composer adapter as a failure", async () => {
    await fs.writeFile(path.join(root, "package.json"), JSON.stringify({ publisher: "anthropic", name: "claude-code", version: UNVERIFIED }));
    expect(UI_RECIPES.claude.map((recipe) => recipe.version)).not.toContain(UNVERIFIED);
    const before = await read("package.json");
    await expect(installVendorUi("claude", root, storage)).resolves.toEqual({changed: false, receipt: "", menuOnly: true});
    expect(await read("package.json")).toBe(before);
    expect(await read("out/extension.js")).toBe("/* vendor code */\n");
  });
});

describe("adapter write safety on an unverified Codex build", () => {
  const updated = () => manifest({ version: "26.9999.2", description: "a vendor update landed" });

  it("preserves a vendor update that lands between validation and patching, and leaves no receipt", async () => {
    let installedUpdate = "";
    await expect(installVendorUi("codex", root, storage, {
      beforeWrite: async (file) => { installedUpdate = updated(); await fs.writeFile(file, installedUpdate); },
    })).rejects.toThrow(/changed during/);
    expect(await read("package.json")).toBe(installedUpdate);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("receipt.json"))).toBe(false);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("adapter.lock"))).toBe(false);
  });

  it("preserves a vendor update between patching and recovery, and restores nothing it does not own", async () => {
    const first = await installVendorUi("codex", root, storage);
    const patched = await read("package.json");
    const vendorUpdate = patched.replace("Open Codex", "Open Codex (vendor edit)");
    await fs.writeFile(path.join(root, "package.json"), vendorUpdate);
    await expect(restoreVendorUi(first.receipt)).rejects.toThrow(/update or customization was preserved/);
    expect(await read("package.json")).toBe(vendorUpdate);
  });

  it("preserves a vendor update that lands between recovery validation and the restore write", async () => {
    const first = await installVendorUi("codex", root, storage);
    let landed = "";
    await expect(restoreVendorUi(first.receipt, {
      beforeWrite: async (file) => { landed = (await fs.readFile(file, "utf8")).replace("Open Codex", "Open Codex (late edit)"); await fs.writeFile(file, landed); },
    })).rejects.toThrow(/changed during/);
    expect(await read("package.json")).toBe(landed);
  });

  it("serializes concurrent installs so one manifest edit results and every call settles", async () => {
    const results = await Promise.all([1, 2, 3, 4].map(() => installVendorUi("codex", root, storage)));
    expect(results.filter((result) => result.changed)).toHaveLength(1);
    const menu = JSON.parse(await read("package.json")).contributes.menus["editor/title"] as { command: string }[];
    expect(menu.filter((item) => item.command === "nexusHubSettings.openCodex")).toHaveLength(1);
    expect((await fs.readdir(storage, { recursive: true })).some((name) => name.endsWith("adapter.lock"))).toBe(false);
  });

  it("gives up without changing anything while another operation holds the lock", async () => {
    const first = await installVendorUi("codex", root, storage);
    const directory = path.dirname(first.receipt);
    await restoreVendorUi(first.receipt);
    const before = await read("package.json");
    await fs.writeFile(path.join(directory, "adapter.lock"), "held");
    const pending = installVendorUi("codex", root, storage);
    const settled = await Promise.race([pending.then(() => "done", () => "error"), new Promise((resolve) => setTimeout(() => resolve("waiting"), 300))]);
    expect(settled).toBe("waiting");
    expect(await read("package.json")).toBe(before);
    await fs.unlink(path.join(directory, "adapter.lock"));
    expect((await pending).changed).toBe(true);
  });

  it("removes a lock left behind by a crashed operation", async () => {
    const first = await installVendorUi("codex", root, storage);
    const directory = path.dirname(first.receipt);
    await restoreVendorUi(first.receipt);
    const lock = path.join(directory, "adapter.lock");
    await fs.writeFile(lock, "crashed");
    const old = new Date(Date.now() - 120_000);
    await fs.utimes(lock, old, old);
    expect((await installVendorUi("codex", root, storage)).changed).toBe(true);
  });
});
