import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { initializeInstallationDefaults, vendorFastState, type VendorFast } from "../src/installationDefaults";
import { initializationNotices } from "../src/extension";
import { readSessionDefaults } from "../src/sessionDefaults";

let root: string, hub: string, home: string;
const file = (name: string): string => path.join(hub, name);
const text = (name: string): string => fs.readFileSync(file(name), "utf8");
const off = (): VendorFast => "off";
beforeEach(() => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-install-defaults-"));
  hub = path.join(root, "hub"); home = path.join(root, "home");
  fs.mkdirSync(hub); fs.mkdirSync(home);
});
afterEach(() => fs.rmSync(root, {recursive: true, force: true}));

describe("factory-clean profile", () => {
  it("seeds Medium, Fast off and Codex tabs on exactly once", () => {
    expect(initializeInstallationDefaults(hub, off)).toEqual({seeded: ["preferences.json", "session-defaults.json"], invalid: [], unresolved: []});
    expect(JSON.parse(text("preferences.json"))).toEqual({default_effort: "medium"});
    const first = readSessionDefaults(file("session-defaults.json"));
    expect(first).toMatchObject({fastMode: false, codexTabs: true}); expect(first.fastRevision).not.toBe("");
    const bytes = [text("preferences.json"), text("session-defaults.json")];
    expect(initializeInstallationDefaults(hub, off).seeded).toEqual([]);
    expect([text("preferences.json"), text("session-defaults.json")]).toEqual(bytes);
  });
  it("does not manufacture a Fast-off choice when the provider already has Fast on", () => {
    const result = initializeInstallationDefaults(hub, () => "on");
    expect(result.seeded).toEqual(["preferences.json", "session-defaults.json"]);
    expect(readSessionDefaults(file("session-defaults.json"))).toMatchObject({fastMode: null, codexTabs: true});
    expect(JSON.parse(text("session-defaults.json"))).toEqual({codexTabs: true});
  });
  it("writes nothing and says so when the provider's choice cannot be read", () => {
    expect(initializeInstallationDefaults(hub, () => "unobservable")).toEqual({seeded: [], invalid: [], unresolved: ["Fast mode"]});
    expect(fs.readdirSync(hub)).toEqual([]);
  });
  it("never reads or writes provider settings", () => {
    const claude = path.join(home, ".claude"); fs.mkdirSync(claude);
    fs.writeFileSync(path.join(claude, "settings.json"), '{"fastMode":true}');
    const before = fs.readdirSync(home, {recursive: true}).join();
    initializeInstallationDefaults(hub, () => vendorFastState({}, home));
    expect(fs.readdirSync(home, {recursive: true}).join()).toBe(before);
    expect(fs.readFileSync(path.join(claude, "settings.json"), "utf8")).toBe('{"fastMode":true}');
    expect(JSON.parse(text("session-defaults.json")).fastMode).toBeUndefined();
  });
});

describe("existing and partial profiles", () => {
  it("keeps an explicit Fast-on upgrade: preferences exist, session defaults are absent", () => {
    const effort = '{"default_effort":"high"}';
    fs.writeFileSync(file("preferences.json"), effort);
    const claude = path.join(home, ".claude"); fs.mkdirSync(claude);
    fs.writeFileSync(path.join(claude, "settings.json"), '{"fastMode":true}');
    const result = initializeInstallationDefaults(hub, () => vendorFastState({}, home));
    expect(result).toEqual({seeded: [], invalid: [], unresolved: []});
    expect(text("preferences.json")).toBe(effort);
    expect(fs.existsSync(file("session-defaults.json"))).toBe(false);
    expect(readSessionDefaults(file("session-defaults.json")).fastMode).toBeNull();
  });
  it("does not treat a missing preferences file as a clean installation", () => {
    const speed = '{"fastMode":true,"codexTabs":false,"fastRevision":"manual"}';
    fs.writeFileSync(file("session-defaults.json"), speed);
    expect(initializeInstallationDefaults(hub, off).seeded).toEqual([]);
    expect(fs.existsSync(file("preferences.json"))).toBe(false);
    expect(text("session-defaults.json")).toBe(speed);
  });
  it("preserves explicit choices and unrelated keys byte for byte", () => {
    const effort = '{"default_effort":"ultra","future":42}', speed = '{"fastMode":true,"codexTabs":false,"fastRevision":"manual"}';
    fs.writeFileSync(file("preferences.json"), effort); fs.writeFileSync(file("session-defaults.json"), speed);
    expect(initializeInstallationDefaults(hub, off).seeded).toEqual([]);
    expect(text("preferences.json")).toBe(effort); expect(text("session-defaults.json")).toBe(speed);
  });
  it.each([["invalid user data"], ["[1,2]"], ["null"], ['{"unterminated":']])("reports and preserves malformed data %j", (data) => {
    for (const name of ["preferences.json", "session-defaults.json"]) { fs.writeFileSync(file(name), data); }
    expect(initializeInstallationDefaults(hub, off)).toEqual({seeded: [], invalid: ["preferences.json", "session-defaults.json"], unresolved: []});
    for (const name of ["preferences.json", "session-defaults.json"]) { expect(text(name)).toBe(data); }
  });
  it("reports one malformed file and does not seed the absent one", () => {
    fs.writeFileSync(file("preferences.json"), "garbage");
    expect(initializeInstallationDefaults(hub, off)).toEqual({seeded: [], invalid: ["preferences.json"], unresolved: []});
    expect(fs.existsSync(file("session-defaults.json"))).toBe(false); expect(text("preferences.json")).toBe("garbage");
  });
  it("reports an oversized file as invalid and preserves it", () => {
    const big = "{\"pad\":\"" + "x".repeat(20000) + "\"}";
    fs.writeFileSync(file("preferences.json"), big);
    expect(initializeInstallationDefaults(hub, off).invalid).toEqual(["preferences.json"]); expect(text("preferences.json")).toBe(big);
  });
});

describe("concurrent initialization", () => {
  it("keeps a file another editor or the user creates after the profile was judged clean", () => {
    const winner = '{"fastMode":true,"fastRevision":"other","codexTabs":false}';
    const result = initializeInstallationDefaults(hub, () => { fs.writeFileSync(file("session-defaults.json"), winner); return "off"; });
    expect(result.seeded).toEqual(["preferences.json"]);
    expect(text("session-defaults.json")).toBe(winner);
  });
  it("lets only one of two simultaneous starters seed each file", () => {
    let second: ReturnType<typeof initializeInstallationDefaults> | undefined;
    const first = initializeInstallationDefaults(hub, () => { second = initializeInstallationDefaults(hub, off); return "off"; });
    expect([...first.seeded, ...second!.seeded].sort()).toEqual(["preferences.json", "session-defaults.json"]);
    expect(JSON.parse(text("preferences.json"))).toEqual({default_effort: "medium"});
  });
});

describe("vendorFastState", () => {
  const write = (relative: string, data: string): void => { const target = path.join(home, relative); fs.mkdirSync(path.dirname(target), {recursive: true}); fs.writeFileSync(target, data); };
  it("is off when no provider has a choice", () => { expect(vendorFastState({}, home)).toBe("off"); });
  it("reads Claude's fastMode and Codex's top-level service tier", () => {
    write(".claude/settings.json", '{"fastMode":true}'); expect(vendorFastState({}, home)).toBe("on");
    fs.rmSync(path.join(home, ".claude"), {recursive: true});
    write(".codex/config.toml", 'model = "x"\nservice_tier = "priority"\n'); expect(vendorFastState({}, home)).toBe("on");
    write(".codex/config.toml", 'service_tier = "flex"\n'); expect(vendorFastState({}, home)).toBe("off");
  });
  it("ignores a service tier inside a table and honors the configured directories", () => {
    write(".codex/config.toml", '[profiles.work]\nservice_tier = "fast"\n'); expect(vendorFastState({}, home)).toBe("off");
    write("elsewhere/config.toml", 'service_tier = "fast"\n'); expect(vendorFastState({CODEX_HOME: path.join(home, "elsewhere")}, home)).toBe("on");
  });
  it("cannot be trusted when a provider settings file is malformed, not an object, or oversized", () => {
    write(".claude/settings.json", "{broken"); expect(vendorFastState({}, home)).toBe("unobservable");
    write(".claude/settings.json", "[]"); expect(vendorFastState({}, home)).toBe("unobservable");
    write(".claude/settings.json", "{\"pad\":\"" + "x".repeat(1_100_000) + "\"}"); expect(vendorFastState({}, home)).toBe("unobservable");
  });
});

describe("initializationNotices", () => {
  it("says nothing for a normal start and explains preserved or unresolved state", () => {
    expect(initializationNotices({seeded: [], invalid: [], unresolved: []})).toEqual([]);
    const text = initializationNotices({seeded: [], invalid: ["preferences.json", "session-defaults.json"], unresolved: ["Fast mode"]});
    expect(text).toHaveLength(2); expect(text[0]).toContain("preferences.json and session-defaults.json"); expect(text[1]).toContain("Nothing was written");
  });
});
