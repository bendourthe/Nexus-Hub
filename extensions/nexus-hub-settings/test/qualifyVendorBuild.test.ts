import { createRequire } from "node:module";
import * as path from "node:path";
import { describe, expect, it } from "vitest";

// The local Cursor qualification script. Every contact with the outside (file checks, process runs, printing) is
// replaced here: no test reads a Cursor install, runs the generator, changes a branch, or calls gh.
const require = createRequire(import.meta.url);
interface Deps { exists?: (file: string) => boolean; run?: (command: string, args: string[], cwd: string) => string; log?: (line: string) => void; platform?: string; arch?: string; python?: string; repo?: string; out?: string; env?: Record<string, string>; home?: string }
const script = require("../scripts/qualify-vendor-build.js") as {
  EXIT: { ok: number; notFound: number; failed: number; tool: number };
  cursorAppCandidates(platform: string, env: Record<string, string | undefined>, home: string): string[];
  main(argv: string[], deps?: Deps): number;
  parseArguments(argv: string[]): { app?: string; base: string; dryRun: boolean };
  plan(version: string, candidate: string, base: string, python: string): { branch: string; title: string; commands: [string, string[]][] };
  qualifyCommand(app: string, out: string, platform: string, arch: string, python: string): [string, string[]];
};

const APP = path.resolve("fixture-cursor", "resources", "app");
const QUALIFIED = { vendor: "cursor", source: "cursor-app", target: "win32-x64", version: "3.30.1", status: "qualified", checks: [{ name: "a", ok: true }, { name: "b", ok: true }] };
function harness(report: unknown, overrides: Deps = {}) {
  const lines: string[] = [], calls: [string, string[]][] = [];
  const deps: Deps = {
    exists: (file) => file.startsWith(APP), log: (line) => lines.push(line), platform: "win32", arch: "x64", python: "python", repo: "repo", out: "out",
    run: (command, args) => {
      calls.push([command, args]);
      if (args.includes("--vendor")) { if (report instanceof Error) { throw report; } return JSON.stringify(report); }
      return command === "git" && args[0] === "status" ? "" : "done";
    },
    ...overrides,
  };
  return { lines, calls, deps };
}

describe("finding Cursor", () => {
  it("knows where Cursor keeps its application folder on each system", () => {
    expect(script.cursorAppCandidates("win32", { LOCALAPPDATA: "C:\\Users\\u\\AppData\\Local", ProgramFiles: "C:\\Program Files" }, "C:\\Users\\u")).toEqual(["C:\\Users\\u\\AppData\\Local\\Programs\\cursor\\resources\\app", "C:\\Program Files\\Cursor\\resources\\app"]);
    expect(script.cursorAppCandidates("win32", {}, "C:\\Users\\u")).toEqual([]);
    expect(script.cursorAppCandidates("darwin", {}, "/Users/u")).toEqual(["/Applications/Cursor.app/Contents/Resources/app", "/Users/u/Applications/Cursor.app/Contents/Resources/app"]);
    expect(script.cursorAppCandidates("linux", {}, "/home/u")).toEqual(["/opt/Cursor/resources/app", "/usr/share/cursor/resources/app", "/home/u/.local/share/cursor/resources/app"]);
  });

  it("exits with every path it searched when Cursor is not installed, and runs nothing", () => {
    const { lines, calls, deps } = harness(QUALIFIED, { exists: () => false, platform: "linux", home: "/home/u", env: {} });
    expect(script.main([], deps)).toBe(script.EXIT.notFound);
    expect(lines).toEqual(["Cursor was not found. Searched:", "  /opt/Cursor/resources/app", "  /usr/share/cursor/resources/app", "  /home/u/.local/share/cursor/resources/app", "Pass --app with Cursor's resources/app folder. Nothing was changed."]);
    expect(calls).toEqual([]);
  });

  it("refuses an unknown argument without doing anything", () => {
    const { lines, calls, deps } = harness(QUALIFIED);
    expect(script.main(["--force"], deps)).toBe(script.EXIT.tool);
    expect(lines).toEqual(["Unknown or incomplete argument: --force"]);
    expect(calls).toEqual([]);
    expect(script.parseArguments(["--app", "x", "--base", "main", "--dry-run"])).toEqual({ app: "x", base: "main", dryRun: true });
  });
});

describe("planning", () => {
  it("runs the same generator the workflow uses, on the application folder, for this platform", () => {
    expect(script.qualifyCommand(APP, "out", "darwin", "arm64", "python3")).toEqual(["python3", ["-B", path.join("scripts", "vendor_qualify.py"), "--vendor", "cursor", "--bundle", APP, "--target", "darwin-arm64", "--out", "out", "--json"]]);
  });

  it("branches, applies the candidate, commits only the two qualification files, pushes, and opens the pull request, in that order", () => {
    const steps = script.plan("3.30.1", "out/cursor.json", "develop", "python");
    expect(steps.branch).toBe("qualify/cursor-3.30.1");
    expect(steps.commands.map(([command, args]) => [command, ...args.slice(0, 2)].join(" "))).toEqual([
      "git checkout -b", `python -B ${path.join("scripts", "vendor_qualify.py")}`, "git add --", "git commit -m", "git push --set-upstream", "gh pr create",
    ]);
    expect(steps.commands[1]![1]).toEqual(["-B", path.join("scripts", "vendor_qualify.py"), "--apply", "out/cursor.json"]);
    expect(steps.commands[2]![1]).toEqual(["add", "--", "extensions/nexus-hub-settings/src/vendorUiPatch.ts", "extensions/nexus-hub-settings/qualified-builds.json"]);
    expect(steps.commands[5]![1].slice(0, 8)).toEqual(["pr", "create", "--base", "develop", "--head", "qualify/cursor-3.30.1", "--title", "feat(settings): qualify cursor 3.30.1"]);
    expect(() => script.plan("3.30.1; rm -rf .", "c", "develop", "python")).toThrow("not a plain version string");
  });
});

describe("running", () => {
  it("reports the anchor and opens nothing when qualification fails", () => {
    const { lines, calls, deps } = harness({ ...QUALIFIED, status: "failed", anchor: "cursor.workbench.model-service", detail: "not found", checks: undefined });
    expect(script.main(["--app", APP], deps)).toBe(script.EXIT.failed);
    expect(lines).toEqual(["Cursor 3.30.1 did not qualify. Anchor cursor.workbench.model-service: not found.", "No candidate was written and no pull request was opened."]);
    expect(calls).toHaveLength(1);
    expect(calls.some(([command]) => command === "git" || command === "gh")).toBe(false);
  });

  it("reads the report of a generator that exits with its not-qualified code", () => {
    const failure = Object.assign(new Error("Command failed"), { stdout: JSON.stringify({ ...QUALIFIED, status: "failed", anchor: "cursor.workbench.model-action", detail: "ambiguous (2 matches)" }) });
    const { lines, deps } = harness(failure);
    expect(script.main(["--app", APP], deps)).toBe(script.EXIT.failed);
    expect(lines[0]).toBe("Cursor 3.30.1 did not qualify. Anchor cursor.workbench.model-action: ambiguous (2 matches).");
  });

  it("changes nothing for a build that is already qualified", () => {
    const { lines, calls, deps } = harness({ ...QUALIFIED, version: "3.29.9", status: "already-qualified" });
    expect(script.main(["--app", APP], deps)).toBe(script.EXIT.ok);
    expect(lines).toEqual(["Cursor 3.29.9 is already qualified. Nothing was changed."]);
    expect(calls).toHaveLength(1);
  });

  it("prints the plan and runs none of it on a dry run", () => {
    const { lines, calls, deps } = harness(QUALIFIED);
    expect(script.main(["--app", APP, "--dry-run", "--base", "main"], deps)).toBe(script.EXIT.ok);
    expect(lines[0]).toBe("Cursor 3.30.1 qualified: 2 of 2 checks passed on a patched copy.");
    expect(lines[1]).toBe("Dry run. These commands would run, in this order:");
    expect(lines[2]).toBe("  git checkout -b qualify/cursor-3.30.1 main");
    expect(lines.at(-1)).toContain("  gh pr create --base main --head qualify/cursor-3.30.1 --title \"feat(settings): qualify cursor 3.30.1\"");
    expect(calls).toHaveLength(1);
  });

  it("opens the pull request only after qualification passed and the repository is clean", () => {
    const { calls, deps } = harness(QUALIFIED);
    expect(script.main(["--app", APP], deps)).toBe(script.EXIT.ok);
    expect(calls.map(([command, args]) => `${command} ${args[0] === "-B" ? args[2] : args[0]}`)).toEqual(["python --vendor", "git status", "git checkout", "python --apply", "git add", "git commit", "git push", "gh pr"]);
    const dirty = harness(QUALIFIED);
    dirty.deps.run = (command, args) => { dirty.calls.push([command, args]); return args.includes("--vendor") ? JSON.stringify(QUALIFIED) : " M file"; };
    expect(script.main(["--app", APP], dirty.deps)).toBe(script.EXIT.tool);
    expect(dirty.lines.at(-1)).toBe("The repository has uncommitted changes. Commit or stash them first. Nothing was changed.");
    expect(dirty.calls.map(([command]) => command)).toEqual(["python", "git"]);
  });

  it("says how to finish when a step fails, and says so when the generator cannot run", () => {
    const failing = harness(QUALIFIED);
    failing.deps.run = (command, args) => { if (command === "gh") { throw new Error("gh: not found"); } return args.includes("--vendor") ? JSON.stringify(QUALIFIED) : ""; };
    expect(script.main(["--app", APP], failing.deps)).toBe(script.EXIT.tool);
    expect(failing.lines.slice(-2)).toEqual(["A step failed: gh: not found", "Finish by hand from the branch qualify/cursor-3.30.1; the commands are listed by --dry-run."]);
    const broken = harness(new Error("spawn python ENOENT"));
    expect(script.main(["--app", APP], broken.deps)).toBe(script.EXIT.tool);
    expect(broken.lines[0]).toBe("The generator could not run: spawn python ENOENT");
  });
});
