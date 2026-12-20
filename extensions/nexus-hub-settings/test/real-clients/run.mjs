// The real-client gate: build this checkout's VSIX, install it into the portable VS Code, and run the scenarios.
//   node test/real-clients/run.mjs [claude|codex|panel|all]      (npm run test:real-clients -- codex)
// Results: <cache>/results/*.json and *-requests.jsonl, screenshots in <cache>/shots, a summary in <cache>/results/summary.json.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { HERE, RIG, HUB, HOME, REPO, rigEnv, installHub } from "./lib.mjs";

const extension = path.resolve(HERE, "..", "..");
const scenario = process.argv[2] || "all";
const run = (command, args, options = {}) => {
  const result = spawnSync([command, ...args].join(" "), { windowsHide: true, encoding: "utf8", shell: true, ...options });
  if (result.status !== 0) { throw new Error(`${command} ${args.join(" ")} failed:\n${result.stdout}\n${result.stderr}`); }
  return result;
};
if (!fs.existsSync(path.join(RIG, "vscode", "Code.exe"))) { throw new Error(`No portable VS Code in ${RIG}. Run: npm run test:real-clients:setup`); }

const vsix = path.join(RIG, "nexus-hub-settings.vsix");
if (!process.env.RIG_SKIP_BUILD) {
  console.log("[run] building the VSIX from", extension);
  run("npm", ["run", "compile", "--silent"], { cwd: extension });
  run("npx", ["--no-install", "vsce", "package", "--no-dependencies", "-o", `"${vsix}"`], { cwd: extension });
}
console.log("[run] installing the VSIX into the portable VS Code");
run(`"${path.join(RIG, "vscode", "bin", "code.cmd")}"`, ["--install-extension", `"${vsix}"`, "--force"], { env: rigEnv() });
fs.rmSync(path.join(HUB, "scripts"), { recursive: true, force: true });
installHub();
console.log("[run] scenario:", scenario, "- repo:", REPO, "- cache:", RIG);
const child = spawnSync(process.execPath, [path.join(HERE, "go.mjs"), scenario], { windowsHide: true, stdio: "inherit", env: { ...process.env, NEXUS_REAL_CLIENTS_CACHE: RIG, RIG_REPO: REPO } });
process.exit(child.status ?? 1);
