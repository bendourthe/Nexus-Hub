import { describe, expect, it } from "vitest";
import { CONTROLS, HOSTS, RELOAD_WEBVIEWS, RESTART_HOST, headlineOf, isWorking, markStale, resolveFeatureStates, type FeatureInputs } from "../src/featureState";

const codexFacts = { id: "openai.chatgpt", version: "26.1212.42035", keys: [], commands: ["chatgpt.newCodexPanel", "chatgpt.openSidebar"] };
const claudeFacts = { id: "anthropic.claude-code", version: "2.1.351", keys: ["claudeCode.initialPermissionMode", "claudeCode.preferredLocation"], commands: [] };
const show = [{ control: "effort", tool: "claude", state: "in-effect" as const }, { control: "effort", tool: "codex", state: "in-effect" as const }];
function inputs(extra: Partial<FeatureInputs> = {}): FeatureInputs {
  return { editor: "Visual Studio Code", commands: ["chatgpt.newCodexPanel", RELOAD_WEBVIEWS, RESTART_HOST], extensions: { claude: claudeFacts, codex: codexFacts }, show, ...extra };
}

describe("feature states", () => {
  it("lists a documented file key as next-session and a connected relay as live at once", () => {
    const states = resolveFeatureStates(inputs({ relay: { claude: { installed: true, connected: 2 } } }));
    const claude = states.effort.claude!;
    expect(claude.paths.map((p) => `${p.source}:${p.timing}`)).toEqual(expect.arrayContaining(["documented:next-session", "relay:live", "adapter:pending-build"]));
    expect(claude.headline).toBe("live");
  });
  it("falls back to next-session when no session is connected and no build is listed", () => {
    const states = resolveFeatureStates(inputs());
    expect(states.effort.codex!.headline).toBe("next-session");
    expect(states.effort.codex!.paths.some((p) => p.timing === "pending-build")).toBe(true);
  });
  it("marks a listed build with its adapter live", () => {
    const states = resolveFeatureStates(inputs({ builds: { codex: { version: "26.1209.21055", exact: true, menu: true } } }));
    expect(states.tab.codex!.paths.map((p) => p.source)).toEqual(["documented", "adapter"]);
    expect(states.refresh.codex!.paths[0]!.source).toBe("adapter");
    expect(states.fast.codex!.headline).toBe("live");
  });
  it("gives a Codex tab path from the documented command without a listed build", () => {
    const states = resolveFeatureStates(inputs());
    expect(states.tab.codex).toMatchObject({ headline: "live" });
  });
  it("gives a Codex tab path from the vendor editor type alone, which the button uses first", () => {
    const states = resolveFeatureStates(inputs({ extensions: { claude: claudeFacts, codex: { ...codexFacts, commands: [], editors: ["chatgpt.conversationEditor"] } } }));
    expect(states.tab.codex).toMatchObject({ headline: "live" });
  });
  it("reports the Codex tab as unavailable when the manifest does not declare the command", () => {
    const states = resolveFeatureStates(inputs({ extensions: { claude: claudeFacts, codex: { ...codexFacts, commands: [] } } }));
    expect(states.tab.codex).toMatchObject({ headline: "unavailable" });
  });
  it("uses an undocumented Antigravity command only when it is registered", () => {
    const present = resolveFeatureStates(inputs({ editor: "Visual Studio Code", commands: ["antigravity.moveBetweenEditorAndSidebar"], extensions: { antigravity: { id: "google.google-antigravity", version: "1.14.0", keys: [], commands: [] } } }));
    expect(present.tab.antigravity!.paths[0]).toMatchObject({ source: "undocumented", timing: "live" });
    const absent = resolveFeatureStates(inputs({ extensions: { antigravity: { id: "google.google-antigravity", version: "1.14.0", keys: [], commands: [] } } }));
    expect(absent.tab.antigravity!.headline).toBe("manual");
  });
  it("covers Cursor as pending-build plus manual and the Antigravity IDE as manual", () => {
    const cursor = resolveFeatureStates(inputs({ editor: "Cursor", builds: { cursor: { version: "3.33.23", exact: false, menu: false } } }));
    expect(cursor.effort.cursor!.headline).toBe("manual");
    expect(cursor.fast.cursor!.headline).toBe("pending-build");
    const ide = resolveFeatureStates(inputs({ editor: "Antigravity IDE", extensions: {}, show: [] }));
    expect(ide.effort.antigravity!.headline).toBe("manual");
    expect(isWorking(ide.fast.antigravity)).toBe(false);
  });
  it("leaves out a host that is not installed", () => {
    const states = resolveFeatureStates(inputs({ extensions: { claude: claudeFacts }, show: [{ control: "effort", tool: "claude", state: "in-effect" }] }));
    expect(states.effort.codex).toBeUndefined();
    expect(states.restart.codex).toBeUndefined();
  });
  it("reports Refresh and Restart as unavailable with the reason when the editor lacks the command", () => {
    const states = resolveFeatureStates(inputs({ commands: [] }));
    expect(states.refresh.codex!.paths[0]!.reason).toContain(RELOAD_WEBVIEWS);
    expect(states.restart.claude!.headline).toBe("unavailable");
  });
  it("covers every control for installed hosts", () => {
    const states = resolveFeatureStates(inputs({ usageHosts: ["claude", "codex"] }));
    for (const control of CONTROLS) { expect(Object.keys(states[control]).length, control).toBeGreaterThan(0); for (const host of Object.keys(states[control])) { expect(HOSTS).toContain(host); } }
    expect(states.usage.claude!.headline).toBe("live");
  });
  it("never reports live for absent or malformed input", () => {
    for (const bad of [undefined, null, 7, {}, { editor: 1, commands: [], extensions: {} }, { editor: "x", commands: "no", extensions: {} }]) {
      const states = resolveFeatureStates(bad);
      for (const control of CONTROLS) { for (const value of Object.values(states[control])) { expect(value.headline).toBe("unavailable"); expect(value.paths).toHaveLength(1); expect(value.paths[0]!.reason).toBe("could not check"); } }
    }
  });
  it("marks a kept result stale once", () => {
    const states = markStale(markStale(resolveFeatureStates(inputs())));
    expect(states.effort.claude!.paths[0]!.reason.match(/last known result/g)).toHaveLength(1);
  });
  it("derives the headline in the documented order", () => {
    expect(headlineOf([{ source: "none", timing: "unavailable", reason: "a" }, { source: "none", timing: "pending-build", reason: "b" }])).toBe("pending-build");
    expect(headlineOf([{ source: "none", timing: "manual", reason: "a" }, { source: "none", timing: "next-session", reason: "b" }])).toBe("next-session");
    expect(headlineOf([])).toBe("unavailable");
  });
});

describe("Codex tab wording follows the button that is shown", () => {
  it("says the Nexus button opens a tab when it is shown", () => {
    expect(resolveFeatureStates(inputs()).tab.codex!.paths[0]!.reason).toContain("Nexus title-bar button opens Codex in an editor tab");
  });
  it("says the button is hidden and Codex opens in the side bar when the preference is off", () => {
    const states = resolveFeatureStates(inputs({ codexTabs: false, builds: { codex: { version: "26.1209.21055", exact: true, menu: true } } }));
    const reasons = states.tab.codex!.paths.map((p) => p.reason).join(" ");
    expect(reasons).toContain("preference is off");
    expect(reasons).not.toContain("opens Codex in an editor tab");
    expect(isWorking(states.tab.codex)).toBe(false);
  });
  it("says the Nexus button is hidden when the vendor menu is routed", () => {
    const states = resolveFeatureStates(inputs({ builds: { codex: { version: "26.1209.21055", exact: true, menu: true } } }));
    const first = states.tab.codex!.paths[0]!.reason;
    expect(first).toContain("hidden");
    expect(first).not.toContain("button opens Codex in an editor tab");
  });
});
