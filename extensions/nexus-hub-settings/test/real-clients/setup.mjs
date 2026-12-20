// One-time download of everything the real-client gate drives, into the cache folder outside the repository:
// a portable VS Code, the two vendor extensions at the pinned versions, and Playwright. Nothing is installed into
// the machine's own VS Code, user profile or Python. Windows only (the rig drives Code.exe and compiles a C# tap).
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { HERE, RIG, rigEnv, HOME } from "./lib.mjs";

const versions = JSON.parse(fs.readFileSync(path.join(HERE, "versions.json"), "utf8"));
// A shell is needed only for the .cmd launchers (npm, code.cmd); those get one command string, as Node requires.
const quote = (value) => (/[\s"]/.test(value) ? `"${value}"` : value);
const run = (command, args, options = {}) => options.shell
  ? spawnSync([quote(command), ...args.map(quote)].join(" "), { windowsHide: true, encoding: "utf8", ...options })
  : spawnSync(command, args, { windowsHide: true, encoding: "utf8", ...options });
// The tar that ships with Windows; the one on PATH may be GNU tar, which reads "C:" as a host name.
const windowsTar = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe");
const log = (line) => console.log(`[setup] ${line}`);

async function download(url, file) {
  if (fs.existsSync(file) && fs.statSync(file).size > 1_000_000) { log(`reusing ${path.basename(file)}`); return; }
  log(`downloading ${url.split("?")[0]}`);
  const response = await fetch(url, { redirect: "follow" });
  if (!response.ok) { throw new Error(`${url} answered ${response.status}`); }
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, Buffer.from(await response.arrayBuffer()));
}

if (process.platform !== "win32") { throw new Error("The real-client gate runs on Windows only."); }
fs.mkdirSync(RIG, { recursive: true });
log(`cache folder: ${RIG}`);

// 1. Playwright, inside the cache.
if (!fs.existsSync(path.join(RIG, "node_modules", "playwright"))) {
  fs.writeFileSync(path.join(RIG, "package.json"), JSON.stringify({ name: "nexus-real-clients-cache", private: true }));
  const installed = run("npm", ["install", "--no-audit", "--no-fund", "--silent", `playwright@${versions.playwright}`], { cwd: RIG, shell: true });
  if (installed.status !== 0) { throw new Error(`npm install playwright failed: ${installed.stderr}`); }
}

// 2. Portable VS Code at the pinned commit.
const code = path.join(RIG, "vscode", "Code.exe");
if (!fs.existsSync(code)) {
  const zip = path.join(RIG, "dl", "vscode.zip");
  await download(`https://update.code.visualstudio.com/commit:${versions.vscode.commit}/win32-x64-archive/stable`, zip);
  fs.mkdirSync(path.join(RIG, "vscode"), { recursive: true });
  const extracted = run(windowsTar, ["-xf", zip, "-C", path.join(RIG, "vscode")]);
  if (extracted.status !== 0 || !fs.existsSync(code)) { throw new Error(`could not extract VS Code: ${extracted.stderr}`); }
}
fs.mkdirSync(path.join(RIG, "vscode", "data"), { recursive: true });

// 3. The vendor extensions, installed with the portable copy's own CLI and a rig-only profile.
fs.mkdirSync(HOME, { recursive: true });
for (const key of ["claude", "codex"]) {
  const { id, version, target } = versions[key];
  const [publisher, name] = id.split(".");
  // The marketplace package installs as "<id>-<version>" and a locally built one as "<id>-<version>-<target>"; both are found.
  const installedFolder = () => fs.readdirSync(path.join(RIG, "vscode", "data", "extensions"), { withFileTypes: true }).some((entry) => entry.isDirectory() && entry.name.toLowerCase().startsWith(`${id}-${version}`.toLowerCase()));
  fs.mkdirSync(path.join(RIG, "vscode", "data", "extensions"), { recursive: true });
  if (installedFolder()) { log(`${id} ${version} is installed`); continue; }
  const vsix = path.join(RIG, "dl", `${id}-${version}.vsix`);
  await download(`https://marketplace.visualstudio.com/_apis/public/gallery/publishers/${publisher}/vsextensions/${name}/${version}/vspackage?targetPlatform=${target}`, vsix);
  const result = run(path.join(RIG, "vscode", "bin", "code.cmd"), ["--install-extension", vsix, "--force"], { shell: true, env: rigEnv() });
  if (result.status !== 0 || !installedFolder()) { throw new Error(`could not install ${id}: ${result.stdout}${result.stderr}`); }
  log(`installed ${id} ${version}`);
}

// 4. The settings engine needs tomlkit in the Python that is on PATH; the gate never installs packages for you.
const python = run("python", ["-c", "import tomlkit"]);
if (python.status !== 0) { log("WARNING: the Python on PATH has no tomlkit module. Run: python -m pip install tomlkit"); }
log("done. Run: npm run test:real-clients");
