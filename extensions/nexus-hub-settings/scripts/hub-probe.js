#!/usr/bin/env node
/**
 * Read-only host probe: what each editor's vendor extensions offer, whether the installed build is on the qualified
 * list, how the launch settings are routed, what each relay status record holds, and the latest value in effect from
 * the vendors' own session records. It reads files only (no child process), takes the host ids, commands and keys from
 * `hosts.json`, never prints message text, a token, a path from a session, or more than eight characters of a session id.
 *
 *   node scripts/hub-probe.js [--json] [--home <dir>]
 */
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const TAIL_BYTES = 262144;
const NOT_FOUND = "not found";
const NOT_RECORDED = "not recorded";
const NOT_READABLE = "not readable";
const EDITORS = [
  { name: "VS Code", extensions: [".vscode", "extensions"], settings: "Code" },
  { name: "Cursor", extensions: [".cursor", "extensions"], settings: "Cursor" },
  { name: "Antigravity IDE", extensions: [".antigravity", "extensions"], settings: "Antigravity" },
];
const LAUNCH_KEYS = ["claudeCode.claudeProcessWrapper", "chatgpt.cliExecutable"];

function readJson(file) { try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return undefined; } }
/** The last `limit` bytes of a file as text, so a large session record is read from its end only. */
function readTail(file, limit = TAIL_BYTES) {
  let fd;
  try {
    fd = fs.openSync(file, "r");
    const size = fs.fstatSync(fd).size;
    const start = Math.max(0, size - limit);
    const buffer = Buffer.alloc(size - start);
    fs.readSync(fd, buffer, 0, buffer.length, start);
    const text = buffer.toString("utf8");
    return start > 0 ? text.slice(text.indexOf("\n") + 1) : text;
  } catch { return undefined; } finally { if (fd !== undefined) { try { fs.closeSync(fd); } catch { /* Nothing to close. */ } } }
}
const short = (value) => typeof value === "string" ? value.replace(/[^A-Za-z0-9-]/g, "").slice(0, 8) : NOT_RECORDED;
const field = (value) => value === undefined || value === null ? NOT_RECORDED : typeof value === "string" || typeof value === "number" || typeof value === "boolean" ? String(value).slice(0, 40) : NOT_READABLE;

function loadHosts() { return readJson(path.join(ROOT, "hosts.json"))?.hosts ?? {}; }

function manifestFacts(file) {
  const manifest = readJson(file);
  if (!manifest) { return undefined; }
  const keys = [];
  const configuration = manifest.contributes?.configuration;
  for (const block of Array.isArray(configuration) ? configuration : configuration ? [configuration] : []) { if (block?.properties) { keys.push(...Object.keys(block.properties)); } }
  const commands = Array.isArray(manifest.contributes?.commands) ? manifest.contributes.commands.map((entry) => entry?.command).filter((c) => typeof c === "string") : [];
  return { version: typeof manifest.version === "string" ? manifest.version : NOT_READABLE, keys, commands };
}

function extensionRows(home, hosts, qualified) {
  const rows = [];
  for (const editor of EDITORS) {
    const folder = path.join(home, ...editor.extensions);
    let names = [];
    try { names = fs.readdirSync(folder); } catch { /* The editor is absent. */ }
    for (const [host, descriptor] of Object.entries(hosts)) {
      if (!descriptor.extension) { continue; }
      const prefix = descriptor.extension.toLowerCase() + "-";
      const matches = names.filter((name) => name.toLowerCase().startsWith(prefix));
      if (!matches.length) { rows.push({ editor: editor.name, host, id: descriptor.extension, status: NOT_FOUND }); continue; }
      for (const name of matches) {
        const facts = manifestFacts(path.join(folder, name, "package.json"));
        if (!facts) { rows.push({ editor: editor.name, host, id: descriptor.extension, status: NOT_READABLE }); continue; }
        const vendor = host === "claude" || host === "codex" ? host : undefined;
        rows.push({
          editor: editor.name, host, id: descriptor.extension, version: facts.version,
          commandsDeclared: descriptor.commands.filter((c) => facts.commands.includes(c)),
          commandsMissing: descriptor.commands.filter((c) => !facts.commands.includes(c)),
          keysContributed: descriptor.keys.filter((k) => facts.keys.includes(k)),
          qualified: vendor ? qualified.some((b) => b.vendor === vendor && b.version === facts.version) : "not applicable",
        });
      }
    }
  }
  return rows;
}

function userSettingsPath(home, settingsFolder, platform = process.platform) {
  if (platform === "win32") { return path.join(home, "AppData", "Roaming", settingsFolder, "User", "settings.json"); }
  if (platform === "darwin") { return path.join(home, "Library", "Application Support", settingsFolder, "User", "settings.json"); }
  return path.join(home, ".config", settingsFolder, "User", "settings.json");
}
function launchRows(home, platform) {
  const rows = [];
  for (const editor of EDITORS) {
    const settings = readJson(userSettingsPath(home, editor.settings, platform));
    for (const key of LAUNCH_KEYS) {
      const value = settings?.[key];
      rows.push({ editor: editor.name, key, routing: typeof value !== "string" || !value ? "not set" : /live-effort/i.test(value) ? "relay" : "other" });
    }
  }
  return rows;
}

/** Fast or approval of one session, as three separate statements; `effective` is "not recorded" until a read-back set it. */
const liveField = (value) => value && typeof value === "object" ? `requested ${field(value.requested)}, acknowledged ${field(value.acknowledged)}, effective ${field(value.effective)}${value.note ? `, note ${field(value.note)}` : ""}` : undefined;
function relayRows(home) {
  const directory = path.join(home, ".nexus-hub", "live-effort", "sessions");
  let names = [];
  try { names = fs.readdirSync(directory).filter((name) => name.endsWith(".json")); } catch { return { directory: NOT_FOUND, rows: [], skipped: 0 }; }
  const rows = []; let skipped = 0;
  for (const name of names) {
    const record = readJson(path.join(directory, name));
    if (!record || typeof record !== "object") { skipped += 1; continue; }
    const entries = record.entries && typeof record.entries === "object" ? Object.entries(record.entries) : [];
    rows.push({
      provider: field(record.provider), requested: field(record.requested), acknowledged: record.applied === undefined ? NOT_RECORDED : String(record.applied === true),
      effective: entries.length ? NOT_RECORDED : field(record.effective), manual: field(record.manual), stale: field(record.stale),
      sessions: field(record.sessions), started: record.startedAt ? new Date(Number(record.startedAt)).toISOString() : NOT_RECORDED,
      entries: entries.slice(0, 20).map(([key, entry]) => ({ session: short(key), requested: field(entry?.requested), acknowledged: field(entry?.acknowledged), effective: field(entry?.effective), manual: field(entry?.manual), stale: field(entry?.stale), ...(liveField(entry?.fast) ? { fast: liveField(entry.fast) } : {}), ...(liveField(entry?.approval) ? { approval: liveField(entry.approval) } : {}) })),
    });
  }
  return { directory: "found", rows, skipped };
}

function newestFiles(root, suffix, depth, limit) {
  const found = [];
  const walk = (folder, level) => {
    let entries = [];
    try { entries = fs.readdirSync(folder, { withFileTypes: true }); } catch { return; }
    for (const entry of entries) {
      const full = path.join(folder, entry.name);
      if (entry.isDirectory() && level < depth) { walk(full, level + 1); }
      else if (entry.isFile() && entry.name.endsWith(suffix)) { try { found.push({ full, time: fs.statSync(full).mtimeMs }); } catch { /* Skip it. */ } }
    }
  };
  walk(root, 0);
  return found.sort((a, b) => b.time - a.time).slice(0, limit);
}
const lastOf = (lines, pick) => { for (let i = lines.length - 1; i >= 0; i -= 1) { const value = pick(lines[i]); if (value !== undefined) { return value; } } return undefined; };
function parseLines(text) {
  const lines = []; let skipped = 0;
  for (const raw of (text ?? "").split(/\r?\n/)) { if (!raw.trim()) { continue; } try { lines.push(JSON.parse(raw)); } catch { skipped += 1; } }
  return { lines, skipped };
}
/** Internal vendor formats, read by field name only; no message text is ever copied. */
function sessionRows(home, env) {
  const claudeRoot = path.join(env.CLAUDE_CONFIG_DIR || path.join(home, ".claude"), "projects");
  const codexRoot = path.join(env.CODEX_HOME || path.join(home, ".codex"), "sessions");
  const rows = []; let skipped = 0;
  for (const file of newestFiles(claudeRoot, ".jsonl", 2, 3)) {
    const parsed = parseLines(readTail(file.full)); skipped += parsed.skipped;
    rows.push({ provider: "claude", session: short(path.basename(file.full)),
      effort: field(lastOf(parsed.lines, (l) => l?.effort ?? l?.message?.effort)), speed: field(lastOf(parsed.lines, (l) => l?.usage?.speed ?? l?.message?.usage?.speed)), permissionMode: field(lastOf(parsed.lines, (l) => l?.permissionMode)) });
  }
  for (const file of newestFiles(codexRoot, ".jsonl", 4, 3)) {
    const parsed = parseLines(readTail(file.full)); skipped += parsed.skipped;
    const turn = (l) => l?.turn_context ?? (l?.type === "turn_context" ? l.payload : undefined);
    const applied = (l) => l?.thread_settings_applied ?? (l?.type === "thread_settings_applied" ? l.payload : undefined);
    rows.push({ provider: "codex", session: short(path.basename(file.full)),
      effort: field(lastOf(parsed.lines, (l) => turn(l)?.effort)), approvalPolicy: field(lastOf(parsed.lines, (l) => turn(l)?.approval_policy)), serviceTier: field(lastOf(parsed.lines, (l) => applied(l)?.service_tier)) });
  }
  return { rows, skipped };
}

function collect(options = {}) {
  const home = options.home || os.homedir();
  const hosts = loadHosts();
  const qualified = readJson(path.join(ROOT, "qualified-builds.json"))?.builds ?? [];
  return {
    home: options.home ? "given" : "user home",
    extensions: extensionRows(home, hosts, qualified),
    launchSettings: launchRows(home, options.platform),
    relay: relayRows(home),
    sessions: { note: "internal vendor format, may change", ...sessionRows(home, options.env ?? {}) },
  };
}

function render(report) {
  const out = [];
  out.push("Vendor extensions");
  for (const row of report.extensions) {
    out.push(row.version ? `  ${row.editor} | ${row.id} ${row.version} | commands: ${row.commandsDeclared.join(", ") || "none"} | missing: ${row.commandsMissing.join(", ") || "none"} | keys: ${row.keysContributed.join(", ") || "none"} | qualified: ${row.qualified}` : `  ${row.editor} | ${row.id} | ${row.status}`);
  }
  out.push("", "Launch settings");
  for (const row of report.launchSettings) { out.push(`  ${row.editor} | ${row.key} | ${row.routing}`); }
  out.push("", `Relay status records (${report.relay.directory}${report.relay.skipped ? `, ${report.relay.skipped} malformed skipped` : ""})`);
  for (const row of report.relay.rows) {
    out.push(`  ${row.provider} | requested ${row.requested} | acknowledged ${row.acknowledged} | effective ${row.effective} | manual ${row.manual} | stale ${row.stale} | sessions ${row.sessions} | started ${row.started}`);
    for (const entry of row.entries) { out.push(`    ${entry.session} | requested ${entry.requested} | acknowledged ${entry.acknowledged} | effective ${entry.effective} | manual ${entry.manual} | stale ${entry.stale}`); if (entry.fast) { out.push(`      fast | ${entry.fast}`); } if (entry.approval) { out.push(`      approval | ${entry.approval}`); } }
  }
  out.push("", `Latest value in effect from vendor session records (${report.sessions.note}${report.sessions.skipped ? `, ${report.sessions.skipped} malformed lines skipped` : ""})`);
  if (!report.sessions.rows.length) { out.push(`  ${NOT_FOUND}`); }
  for (const row of report.sessions.rows) { out.push("  " + Object.entries(row).map(([k, v]) => `${k} ${v}`).join(" | ")); }
  return out.join("\n");
}

function main(argv) {
  const index = argv.indexOf("--home");
  const home = index >= 0 ? argv[index + 1] : undefined;
  if (index >= 0 && (!home || home.startsWith("--"))) { process.stderr.write("--home needs a folder\n"); return 2; }
  const report = collect({ home, env: home ? {} : process.env });
  process.stdout.write((argv.includes("--json") ? JSON.stringify(report, null, 2) : render(report)) + "\n");
  return 0;
}

module.exports = { collect, render, userSettingsPath, NOT_FOUND, NOT_RECORDED, NOT_READABLE };
if (require.main === module) { process.exitCode = main(process.argv.slice(2)); }
