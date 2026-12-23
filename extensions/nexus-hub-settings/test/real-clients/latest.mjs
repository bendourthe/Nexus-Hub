// Vendor-version gate: runs the owner scenarios against (1) the vendor builds installed in the machine's own VS Code
// (their folder names are only read), (2) the newest marketplace builds, and (3) the pinned builds of versions.json.
// Each variant installs its Claude Code and Codex VSIX into the rig's portable VS Code (never the machine's), runs the
// scenarios, keeps the results under <cache>/results/variants/<label>/, and the pinned builds are put back at the end.
//   node test/real-clients/latest.mjs [owner|latest|pinned ...] [--scenarios owner-nomsg,owner-clean,owner-card] [--keep]
// `--keep` leaves the last variant installed (to probe it by hand); `--scenarios ""` only installs.
// The first Windows-only requirement and the cache layout are the same as for run.mjs (npm run test:real-clients:setup first).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { HERE, RIG, REPO, rigEnv } from "./lib.mjs";

const versions = JSON.parse(fs.readFileSync(path.join(HERE, "versions.json"), "utf8"));
const argv = process.argv.slice(2);
const sIndex = argv.indexOf("--scenarios");
const scenarios = (sIndex >= 0 ? argv[sIndex + 1] : "owner-nomsg,owner-clean,owner-card").split(",").filter(Boolean);
const keep = argv.includes("--keep");
const wanted = argv.filter((a, i) => !a.startsWith("--") && !(sIndex >= 0 && i === sIndex + 1));
const variants = wanted.length ? wanted : ["owner", "latest", "pinned"];
const log = (line) => console.log(`[latest] ${line}`);
const targets = { claude: "anthropic.claude-code", codex: "openai.chatgpt" };
const target = "win32-x64";

/** Versions of the two vendor extensions installed in the machine's own VS Code: read from folder names only. */
function ownerVersions() {
  const dir = path.join(os.homedir(), ".vscode", "extensions");
  const found = {};
  for (const name of fs.readdirSync(dir)) {
    for (const [key, id] of Object.entries(targets)) {
      const m = new RegExp(`^${id.replace(".", "\\.")}-(\\d+(?:\\.\\d+)+)(?:-${target})?$`, "i").exec(name);
      if (m && (!found[key] || cmp(m[1], found[key]) > 0)) { found[key] = m[1]; }
    }
  }
  return found;
}
const cmp = (a, b) => { const x = a.split(".").map(Number), y = b.split(".").map(Number); for (let i = 0; i < Math.max(x.length, y.length); i++) { const d = (x[i] ?? 0) - (y[i] ?? 0); if (d) { return d; } } return 0; };

/** The newest non-pre-release marketplace build of each extension for win32-x64. */
async function latestVersions() {
  const found = {};
  for (const [key, id] of Object.entries(targets)) {
    const response = await fetch("https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery", {
      method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json;api-version=7.1-preview.1" },
      body: JSON.stringify({ filters: [{ criteria: [{ filterType: 7, value: id }] }], flags: 0x1 | 0x2 | 0x10 | 0x80 }),
    });
    if (!response.ok) { throw new Error(`marketplace answered ${response.status} for ${id}`); }
    const list = (await response.json()).results?.[0]?.extensions?.[0]?.versions ?? [];
    const stable = list.filter((v) => (v.targetPlatform ?? target) === target && !(v.properties ?? []).some((p) => p.key === "Microsoft.VisualStudio.Code.PreRelease" && p.value === "true"));
    if (!stable.length) { throw new Error(`no stable ${target} build of ${id} in the marketplace answer`); }
    found[key] = stable.map((v) => v.version).sort(cmp).at(-1);
  }
  return found;
}

const quote = (v) => (/[\s"]/.test(v) ? `"${v}"` : v);
const codeCmd = path.join(RIG, "vscode", "bin", "code.cmd");
async function download(url, file) {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(url, { redirect: "follow" });
      if (!response.ok) { throw new Error(`answered ${response.status}`); }
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, Buffer.from(await response.arrayBuffer()));
      return;
    } catch (error) { if (attempt >= 4) { throw new Error(`${url.split("?")[0]}: ${error.message}`); } await new Promise((r) => setTimeout(r, 3000 * attempt)); }
  }
}
async function install(key, version) {
  // A version reaches a URL, a file name and a command line: accept only digits and dots, whatever its source.
  if (!/^\d+(?:\.\d+){1,3}$/.test(version)) { throw new Error(`refusing the version ${JSON.stringify(version)} for ${key}`); }
  const id = targets[key], [publisher, name] = id.split(".");
  const vsix = path.join(RIG, "dl", `${id}-${version}.vsix`);
  // Download first: the folder in use is removed only when the new package is on disk.
  if (!fs.existsSync(vsix) || fs.statSync(vsix).size < 1_000_000) { await download(`https://marketplace.visualstudio.com/_apis/public/gallery/publishers/${publisher}/vsextensions/${name}/${version}/vspackage?targetPlatform=${target}`, vsix); }
  const extDir = path.join(RIG, "vscode", "data", "extensions");
  const have = (entry) => entry.toLowerCase().startsWith(`${id}-${version}`.toLowerCase());
  // The wanted version is already there: keep it (the editor's CLI refuses to reinstall a version it still lists).
  if (fs.readdirSync(extDir).some(have)) { for (const entry of fs.readdirSync(extDir)) { if (entry.toLowerCase().startsWith(`${id}-`) && !have(entry)) { fs.rmSync(path.join(extDir, entry), { recursive: true, force: true }); } } return; }
  for (const entry of fs.readdirSync(extDir)) { if (entry.toLowerCase().startsWith(`${id}-`)) { fs.rmSync(path.join(extDir, entry), { recursive: true, force: true }); } }
  const result = spawnSync([quote(codeCmd), "--install-extension", quote(vsix), "--force"].join(" "), { shell: true, windowsHide: true, encoding: "utf8", env: rigEnv() });
  if (!fs.readdirSync(extDir).some((e) => e.toLowerCase().startsWith(`${id}-${version}`.toLowerCase()))) { throw new Error(`could not install ${id} ${version}: ${result.stdout}${result.stderr}`); }
}
const summary = [];
async function runVariant(label, set) {
  log(`variant ${label}: Claude Code ${set.claude}, Codex ${set.codex}`);
  await install("claude", set.claude); await install("codex", set.codex);
  const dest = path.join(RIG, "results", "variants", label); fs.mkdirSync(dest, { recursive: true });
  for (const scenario of scenarios) {
    const child = spawnSync(process.execPath, [path.join(HERE, "run.mjs"), scenario], { windowsHide: true, stdio: "inherit", env: { ...process.env, NEXUS_REAL_CLIENTS_CACHE: RIG, RIG_REPO: REPO, ...(summary.length ? { RIG_SKIP_BUILD: "1" } : {}) } });
    let checks = [];
    try { const r = JSON.parse(fs.readFileSync(path.join(RIG, "results", `${scenario}.json`), "utf8")); checks = r.checks ?? []; if (r.error) { checks.push({ id: "scenario.completed", ok: false, detail: r.error.split("\n")[0] }); } fs.copyFileSync(path.join(RIG, "results", `${scenario}.json`), path.join(dest, `${scenario}.json`)); } catch (e) { checks.push({ id: "scenario.result", ok: false, detail: String(e) }); }
    summary.push({ variant: label, claude: set.claude, codex: set.codex, scenario, exit: child.status, passed: checks.filter((c) => c.ok).length, total: checks.length, failed: checks.filter((c) => !c.ok).map((c) => c.id) });
  }
}
try {
  for (const v of variants) {
    const set = v === "owner" ? ownerVersions() : v === "latest" ? await latestVersions() : { claude: versions.claude.version, codex: versions.codex.version };
    if (!set.claude || !set.codex) { throw new Error(`variant ${v}: a version is missing (${JSON.stringify(set)})`); }
    await runVariant(v, set);
  }
} finally {
  if (!keep) { await install("claude", versions.claude.version).catch((e) => log(`could not put the pinned Claude Code back: ${e.message}`)); }
  if (!keep) { await install("codex", versions.codex.version).catch((e) => log(`could not put the pinned Codex back: ${e.message}`)); }
  fs.writeFileSync(path.join(RIG, "results", "variants", "summary.json"), JSON.stringify(summary, null, 2));
  for (const row of summary) { log(`${row.variant} (claude ${row.claude}, codex ${row.codex}) ${row.scenario}: ${row.passed}/${row.total}${row.failed.length ? " FAIL " + row.failed.join(",") : ""}`); }
}
process.exit(summary.some((r) => r.failed.length || r.exit) ? 1 : 0);
