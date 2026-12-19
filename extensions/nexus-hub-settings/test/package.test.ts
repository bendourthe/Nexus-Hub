import * as fs from "node:fs";
import { createRequire } from "node:module";
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { SettingsViewProvider } from "../src/settingsView";
import { SOURCE_HOSTS } from "../src/viewModel";

const here = path.dirname(fileURLToPath(import.meta.url));
const ext = path.resolve(here, "..");
const repo = path.resolve(ext, "..", "..");
const require = createRequire(import.meta.url);
const manifest = JSON.parse(fs.readFileSync(path.join(ext, "package.json"), "utf8")) as Record<string, any>;
const verify = require("../scripts/verify-package-contents.js") as {
  collectErrors(files: string[], required: string[]): string[];
  STATIC_REQUIRED: string[];
};

function sources(dir: string, suffix = ".ts"): string[] {
  return fs.readdirSync(dir).filter((name) => name.endsWith(suffix)).map((name) => path.join(dir, name));
}

describe("manifest", () => {
  it("matches the plan: publisher, engines, activation, command, and an activity-bar view", () => {
    expect(manifest.publisher).toBe("nexus-hub");
    expect(manifest.engines).toEqual({ vscode: "^1.85.0", node: ">=22.0.0" });
    expect(manifest.activationEvents).toEqual(["*", "onCommand:nexusHubSettings.openCodex"]);
    expect(manifest.contributes.commands).toEqual(expect.arrayContaining([{ command: "nexusHubSettings.newCodexAgent", title: "New Codex Agent", category: "Nexus Hub" }, { command: "nexusHubSettings.open", title: "Open Settings", category: "Nexus Hub" }]));
    expect(manifest.contributes.viewsContainers.activitybar).toHaveLength(1);
    const view = manifest.contributes.views[manifest.contributes.viewsContainers.activitybar[0].id][0];
    expect(view).toMatchObject({ id: SettingsViewProvider.viewType, type: "webview" });
  });

  it("contributes Nexus-Hub: Undo vendor changes and registers the uninstall restore as a plain Node script", () => {
    expect(manifest.contributes.commands).toEqual(expect.arrayContaining([{ command: "nexusHubSettings.undoVendorChanges", title: "Undo vendor changes", category: "Nexus-Hub" }]));
    expect(manifest.scripts["vscode:uninstall"]).toBe("node ./scripts/uninstall-restore.js");
    const script = fs.readFileSync(path.join(ext, "scripts", "uninstall-restore.js"), "utf8");
    expect(script).not.toMatch(/require\(["']vscode["']\)|from ["']vscode["']/);
    // The modules the script loads from out/ must not reach the editor API either.
    const reached = new Set<string>(), queue = ["vendorReceipts", "vendorUiInstall"];
    while (queue.length) {
      const name = queue.shift()!;
      if (reached.has(name)) { continue; }
      reached.add(name);
      const source = fs.readFileSync(path.join(ext, "src", name + ".ts"), "utf8");
      expect(source, name).not.toMatch(/from ["']vscode["']/);
      for (const [, local] of source.matchAll(/from "\.\/([\w.-]+)"/g)) { queue.push(local!); }
    }
    expect([...reached]).toEqual(expect.arrayContaining(["vendorReceipts", "vendorUiInstall", "vendorUiPatch", "nativeRecovery", "nativeEffort", "cursorEffort"]));
    // Exactly one script ships, because the uninstall hook runs it from the installed copy; every other script stays forbidden.
    expect(verify.STATIC_REQUIRED).toEqual(expect.arrayContaining(["scripts/uninstall-restore.js", "qualified-builds.json", "hosts.json"]));
    expect(verify.collectErrors([...verify.STATIC_REQUIRED], verify.STATIC_REQUIRED)).toEqual([]);
    expect(verify.collectErrors([...verify.STATIC_REQUIRED, "scripts/live-check.js", "scripts/uninstall-restore.js.map"], verify.STATIC_REQUIRED)).toHaveLength(2);
    expect(verify.collectErrors(verify.STATIC_REQUIRED.filter((file) => file !== "scripts/uninstall-restore.js"), verify.STATIC_REQUIRED)).toEqual(["missing required packaged file: scripts/uninstall-restore.js"]);
    expect(fs.readFileSync(path.join(ext, ".vscodeignore"), "utf8").split(/\r?\n/)).toEqual(expect.arrayContaining(["scripts/**", "!scripts/uninstall-restore.js"]));
    // The bundled qualified list is plain data that ships at the extension root.
    expect(JSON.parse(fs.readFileSync(path.join(ext, "qualified-builds.json"), "utf8")).schema).toBe(1);
  });

  it("supports untrusted workspaces only in a limited, read-only way, and runs on the UI side", () => {
    expect(manifest.capabilities.untrustedWorkspaces.supported).toBe("limited");
    expect(manifest.capabilities.untrustedWorkspaces.description).toMatch(/cannot change anything/);
    expect(manifest.capabilities.virtualWorkspaces.supported).toBe(false);
    expect(manifest.extensionKind).toEqual(["ui"]);
  });

  it("lets only the user choose the interpreter, never a workspace", () => {
    const setting = manifest.contributes.configuration.properties["nexusHubSettings.pythonPath"];
    expect(setting.scope).toBe("machine");
    expect(setting.default).toBe("");
  });

  it("offers the agent split restore only as an application-scoped opt-in", () => {
    const setting = manifest.contributes.configuration.properties["nexusHubSettings.restoreAgentSplit"];
    expect(setting).toMatchObject({ type: "boolean", scope: "application", default: false });
    expect(setting.markdownDescription).toMatch(/never closes or reopens/);
  });

  it("has the build scripts the stability gate runs and exact dependency versions", () => {
    for (const name of ["compile", "test", "test:coverage", "package", "verify:package"]) {
      expect(manifest.scripts[name]).toBeTruthy();
    }
    expect(manifest.scripts.package).toBe("vsce package --no-dependencies");
    for (const [name, version] of Object.entries(manifest.devDependencies as Record<string, string>)) {
      expect(version, name).toMatch(/^\d+\.\d+\.\d+$/);
    }
  });

  it("uses the original Nexus mark consistently on every Settings surface", () => {
    const logo = fs.readFileSync(path.join(repo, "assets", "nexus-hub-favicon", "android-chrome-512x512.png"));
    const settingsIcon = fs.readFileSync(path.join(ext, manifest.icon));
    expect(settingsIcon.equals(logo)).toBe(true);
    expect(fs.readFileSync(path.join(ext, "media", "logo.png")).equals(settingsIcon)).toBe(true);
    expect(settingsIcon.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
    expect(settingsIcon.readUInt32BE(16)).toBe(512);
    expect(settingsIcon.readUInt32BE(20)).toBe(512);
    expect(settingsIcon[25]).toBe(6); // RGBA supports a transparent background.
    const sidebar = fs.readFileSync(path.join(ext, "media", "icon.svg"), "utf8");
    const statusBar = fs.readFileSync(path.join(ext, "icons", "nexus-hub.svg"), "utf8");
    expect(statusBar).toBe(sidebar);
  });

  it("keeps developer files out of the package", () => {
    const ignore = fs.readFileSync(path.join(ext, ".vscodeignore"), "utf8").split(/\r?\n/);
    for (const entry of ["src/**", "test/**", "scripts/**", "node_modules/**", "**/*.map"]) {
      expect(ignore).toContain(entry);
    }
  });
});

describe("package content check", () => {
  it("requires the runtime files and rejects developer and credential files", () => {
    const required = [...verify.STATIC_REQUIRED, "out/extension.js"];
    expect(verify.collectErrors(required, required)).toEqual([]);
    expect(verify.collectErrors(["package.json"], required)[0]).toContain("missing required packaged file");
    for (const bad of ["src/cliBridge.ts", "test/x.test.ts", "coverage/index.html", "out/extension.js.map", "x.vsix", ".env", "auth.json", "a/secrets.txt", "id.pem", ".npmrc"]) {
      expect(verify.collectErrors([...required, bad], required).some((e) => e.includes("forbidden file")), bad).toBe(true);
    }
  });
});

describe("catalog sources", () => {
  it("only reports source links on hosts the panel is allowed to open", () => {
    const catalog = JSON.parse(fs.readFileSync(path.join(repo, "scripts", "lib", "settings_control", "catalog.json"), "utf8")) as unknown;
    const hosts = new Set<string>();
    const walk = (node: unknown): void => {
      if (Array.isArray(node)) {
        node.forEach(walk);
      } else if (node && typeof node === "object") {
        for (const [key, value] of Object.entries(node)) {
          if (key === "url" && typeof value === "string") {
            hosts.add(new URL(value).hostname);
          } else {
            walk(value);
          }
        }
      }
    };
    walk(catalog);
    expect(hosts.size).toBeGreaterThan(0);
    for (const host of hosts) {
      expect(SOURCE_HOSTS, host).toContain(host);
    }
  });
});

describe("process launches", () => {
  it("starts every child process windowless, without a shell, and never detached", () => {
    const files = [...sources(path.join(ext, "src")), ...sources(path.join(ext, "scripts"), ".js")];
    let launches = 0;
    for (const file of files) {
      const text = fs.readFileSync(file, "utf8");
      const streamingPolicy = path.basename(file) === "nativeStreamProcess.ts";
      if (streamingPolicy) {
        expect(text.match(/\bspawn\s*\(/g)).toHaveLength(1);
        expect(text).toContain("windowsHide: true");
        expect(text).toContain("shell: false");
        expect(text).toContain('stdio: ["pipe", "pipe", "pipe"]');
      } else { expect(text, file).not.toMatch(/(?<![.\w])(spawn|spawnSync|exec|execSync|fork)\s*\(/); }
      for (const imported of text.matchAll(/import\s*\{([^}]*)\}\s*from\s*["']node:child_process["']/g)) {
        const names = (imported[1] ?? "").split(",").map((n) => n.trim()).filter(Boolean);
        expect(names.every((n) => n === "execFile" || n === "execFileSync" || (streamingPolicy && n === "spawn")), `${file} imports ${names.join(",")}`).toBe(true);
      }
      expect(text, file).not.toMatch(/import\s+\*\s+as\s+\w+\s+from\s*["']node:child_process["']/);
      expect(text, file).not.toMatch(/shell:\s*true|detached:\s*true|DETACHED_PROCESS|CREATE_NEW_CONSOLE/);
      for (const match of text.matchAll(/\b(execFile|execFileSync)\s*\(/g)) {
        launches += 1;
        const call = text.slice(match.index, match.index + 600);
        expect(call, `${file}: ${match[0]}`).toContain("windowsHide: true");
      }
    }
    expect(launches).toBeGreaterThan(0);
  });

  it("offers History and Refresh on a Codex conversation tab, and Refresh only there", () => {
    const when = "activeCustomEditorId == chatgpt.conversationEditor";
    const title = manifest.contributes.menus["editor/title"] as { command: string; when: string }[];
    expect(title.filter((item) => item.when === when).map((item) => item.command)).toEqual(["nexusHubSettings.codexHistory", "nexusHubSettings.refreshCodexTab"]);
    const titles = Object.fromEntries((manifest.contributes.commands as { command: string; title: string }[]).map((item) => [item.command, item.title]));
    expect(titles["nexusHubSettings.codexHistory"]).toContain("this computer");
    expect(titles["nexusHubSettings.refreshCodexTab"]).toMatch(/keeps the conversation.*unsent text may be cleared/);
    expect((manifest.contributes.menus.commandPalette as { command: string; when: string }[]).filter((item) => item.when === when)).toEqual([{ command: "nexusHubSettings.refreshCodexTab", when }]);
  });

  it("contributes Nexus-owned tab buttons that name their own keys and differ from the vendor button", () => {
    const commands = manifest.contributes.commands as { command: string; title: string; icon?: string }[];
    const title = manifest.contributes.menus["editor/title"] as { command: string; when: string; group: string }[];
    const byId = Object.fromEntries(commands.map((item) => [item.command, item]));
    expect(byId["nexusHubSettings.openCodexTab"]).toMatchObject({ title: "Open Codex in a Tab (Nexus Hub)", icon: { light: "media/codex-tab-light.svg", dark: "media/codex-tab-dark.svg" } });
    // Both theme files ship, are real SVGs, and use opposite fills so the mark is visible on each theme.
    const light = fs.readFileSync(path.join(ext, "media", "codex-tab-light.svg"), "utf8"), dark = fs.readFileSync(path.join(ext, "media", "codex-tab-dark.svg"), "utf8");
    expect(light).toMatch(/^<svg /); expect(dark).toMatch(/^<svg /);
    expect(light).toContain('fill="#6357CC"'); expect(dark).toContain('fill="#7B72E5"');
    expect(verify.STATIC_REQUIRED).toEqual(expect.arrayContaining(["media/codex-tab-light.svg", "media/codex-tab-dark.svg"]));
    expect(title.find((item) => item.command === "nexusHubSettings.openCodexTab")).toMatchObject({ when: "nexusHubSettings.codexTabButton && isWorkspaceTrusted", group: "navigation@0" });
    // The owner wants history and refresh to the right of the tab button, so it sorts before them.
    for (const command of ["nexusHubSettings.codexHistory", "nexusHubSettings.refreshCodexTab"]) {
      expect(Number(title.find((item) => item.command === command)!.group.split("@")[1])).toBeGreaterThan(0);
    }
    // The vendor manifest edit contributes nexusHubSettings.openCodex on listed builds, so this manifest must not.
    expect(commands.map((item) => item.command)).not.toContain("nexusHubSettings.openCodex");
    expect(title.find((item) => item.command === "nexusHubSettings.antigravityTab")?.when).toBe("nexusHubSettings.antigravityTabButton && !isJetskiSidebarHidden && isWorkspaceTrusted");
    expect(title.find((item) => item.command === "nexusHubSettings.antigravityTabReturn")?.when).toBe("nexusHubSettings.antigravityTabButton && isJetskiSidebarHidden && isWorkspaceTrusted");
    expect(byId["nexusHubSettings.antigravityTab"]!.title).toBe("Open Antigravity in a Tab (Nexus Hub)");
    expect(byId["nexusHubSettings.antigravityTabReturn"]!.title).toBe("Return Antigravity to the Side Bar (Nexus Hub)");
    for (const id of ["antigravityTab", "antigravityTabReturn"]) { expect(byId[`nexusHubSettings.${id}`]!.icon).toMatch(/^\$\([a-z-]+\)$/); }
  });

  it("never reads the interpreter or the command line from PATH or a workspace", () => {
    const bridge = fs.readFileSync(path.join(ext, "src", "cliBridge.ts"), "utf8");
    expect(bridge).not.toMatch(/process\.env\.PATH|env\.PATH|which\(|workspaceFolders|process\.cwd\(/);
    expect(bridge).toContain("shell: false");
  });
});
