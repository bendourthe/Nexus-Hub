/**
 * Qualify the locally installed Cursor build and open a pull request when it passes.
 *
 * Cursor has no unattended install, so the daily workflow cannot fetch it. The maintainer runs this script on a
 * computer with the new Cursor build. It reads Cursor's application folder (read-only), runs the same generator the
 * workflow uses (`scripts/vendor_qualify.py`), and only when qualification passes it creates a branch, writes the
 * candidate into the repository, and opens the same kind of pull request with `gh`. When qualification fails it
 * reports the anchor and opens nothing.
 *
 * Usage (from the repository, after `npm ci` and `npm run compile` in this extension):
 *   node extensions/nexus-hub-settings/scripts/qualify-vendor-build.js [--app <Cursor resources/app folder>] [--base <branch>] [--dry-run]
 */
"use strict";
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const REPO = path.resolve(__dirname, "..", "..", "..");
const GENERATOR = path.join("scripts", "vendor_qualify.py");
const CHANGED = ["extensions/nexus-hub-settings/src/vendorUiPatch.ts", "extensions/nexus-hub-settings/qualified-builds.json"];
const EXIT = { ok: 0, notFound: 1, failed: 2, tool: 3 };

/** Where Cursor keeps its application folder on each system. Every path searched is reported when none exists. */
function cursorAppCandidates(platform, env, home) {
  if (platform === "win32") {
    return [env.LOCALAPPDATA && path.win32.join(env.LOCALAPPDATA, "Programs", "cursor", "resources", "app"), env.ProgramFiles && path.win32.join(env.ProgramFiles, "Cursor", "resources", "app")].filter(Boolean);
  }
  if (platform === "darwin") {
    return ["/Applications/Cursor.app/Contents/Resources/app", path.posix.join(home, "Applications", "Cursor.app", "Contents", "Resources", "app")];
  }
  return ["/opt/Cursor/resources/app", "/usr/share/cursor/resources/app", path.posix.join(home, ".local", "share", "cursor", "resources", "app")];
}

function parseArguments(argv) {
  const options = { app: undefined, base: "develop", dryRun: false };
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--dry-run") { options.dryRun = true; }
    else if ((value === "--app" || value === "--base") && argv[index + 1]) { options[value.slice(2)] = argv[index += 1]; }
    else { throw new Error(`Unknown or incomplete argument: ${value}`); }
  }
  return options;
}

const target = (platform, arch) => `${platform}-${arch === "arm64" ? "arm64" : "x64"}`;

/** The generator call. It reads the application folder and writes only its report and candidate into `out`. */
function qualifyCommand(app, out, platform, arch, python) {
  return [python, ["-B", GENERATOR, "--vendor", "cursor", "--bundle", app, "--target", target(platform, arch), "--out", out, "--json"]];
}

/** Every command that runs after a build qualified, in order. Nothing here reads or runs Cursor's files. */
function plan(version, candidate, base, python) {
  if (!/^[\w.+-]{1,64}$/.test(version)) { throw new Error("The Cursor version is not a plain version string."); }
  const branch = `qualify/cursor-${version}`;
  const title = `feat(settings): qualify cursor ${version}`;
  const body = [
    `Proposed by the local Cursor qualification script for Cursor ${version}.`,
    "The profile was derived from the installed workbench, applied to a copy with the extension's compiled patch code, syntax-checked, and passed the recipe checks.",
    "Review the profile constant and the list entry before merging. A merged qualification ships through a patch release (`/update release`).",
  ].join("\n\n");
  return {
    branch, title,
    commands: [
      ["git", ["checkout", "-b", branch, base]],
      [python, ["-B", GENERATOR, "--apply", candidate]],
      ["git", ["add", "--", ...CHANGED]],
      ["git", ["commit", "-m", title]],
      ["git", ["push", "--set-upstream", "origin", branch]],
      ["gh", ["pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body]],
    ],
  };
}

const show = ([command, args]) => [command, ...args.map((value) => /[\s"]/.test(value) ? JSON.stringify(value) : value)].join(" ");

function defaultRun(command, args, cwd) {
  // No shell and no console window: the arguments are passed as they are.
  return execFileSync(command, args, { cwd, encoding: "utf8", windowsHide: true, stdio: ["ignore", "pipe", "pipe"], maxBuffer: 16 * 1024 * 1024 });
}

/**
 * `deps` are the script's only contacts with the outside: file existence, process runs, and printing. Tests replace
 * them, so no test reads a Cursor install, changes a branch, or calls `gh`.
 */
function main(argv, deps = {}) {
  const exists = deps.exists ?? ((file) => fs.existsSync(file));
  const run = deps.run ?? defaultRun;
  const log = deps.log ?? ((line) => console.log(line));
  const platform = deps.platform ?? process.platform, arch = deps.arch ?? process.arch;
  const python = deps.python ?? process.env.NEXUS_PYTHON ?? "python";
  const repo = deps.repo ?? REPO;
  let options;
  try { options = parseArguments(argv); } catch (error) { log(error.message); return EXIT.tool; }
  const candidates = options.app ? [path.resolve(options.app)] : cursorAppCandidates(platform, deps.env ?? process.env, deps.home ?? os.homedir());
  const app = candidates.find((folder) => exists(path.join(folder, "package.json")) && exists(path.join(folder, "out", "vs", "workbench", "workbench.desktop.main.js")));
  if (!app) {
    log("Cursor was not found. Searched:");
    for (const folder of candidates) { log(`  ${folder}`); }
    log("Pass --app with Cursor's resources/app folder. Nothing was changed.");
    return EXIT.notFound;
  }
  const out = deps.out ?? fs.mkdtempSync(path.join(os.tmpdir(), "nexus-cursor-qualify-"));
  let report;
  try {
    let printed;
    // The generator exits 2 for a build that did not qualify and still prints its report.
    try { printed = run(...qualifyCommand(app, out, platform, arch, python), repo); }
    catch (error) { if (typeof error.stdout !== "string" || !error.stdout.trim()) { throw error; } printed = error.stdout; }
    report = JSON.parse(printed);
  } catch (error) {
    log(`The generator could not run: ${error.message}`);
    log("Run `npm ci` and `npm run compile` in extensions/nexus-hub-settings, and check that Python 3.11 or later is on PATH. Nothing was changed.");
    return EXIT.tool;
  }
  if (report.status === "failed") {
    log(`Cursor ${report.version ?? "(unknown version)"} did not qualify. Anchor ${report.anchor}: ${report.detail}.`);
    log("No candidate was written and no pull request was opened.");
    return EXIT.failed;
  }
  if (report.status === "already-qualified") { log(`Cursor ${report.version} is already qualified. Nothing was changed.`); return EXIT.ok; }
  const passed = report.checks.filter((check) => check.ok).length;
  log(`Cursor ${report.version} qualified: ${passed} of ${report.checks.length} checks passed on a patched copy.`);
  const steps = plan(report.version, path.join(out, `cursor-cursor-app-${target(platform, arch)}.json`), options.base, python);
  if (options.dryRun) {
    log("Dry run. These commands would run, in this order:");
    for (const step of steps.commands) { log(`  ${show(step)}`); }
    return EXIT.ok;
  }
  try {
    if (run("git", ["status", "--porcelain"], repo).trim()) { log("The repository has uncommitted changes. Commit or stash them first. Nothing was changed."); return EXIT.tool; }
    for (const [command, args] of steps.commands) { log(run(command, args, repo).trim()); }
  } catch (error) {
    log(`A step failed: ${error.message}`);
    log(`Finish by hand from the branch ${steps.branch}; the commands are listed by --dry-run.`);
    return EXIT.tool;
  }
  return EXIT.ok;
}

if (require.main === module) { process.exitCode = main(process.argv.slice(2)); }

module.exports = { EXIT, cursorAppCandidates, main, parseArguments, plan, qualifyCommand };
