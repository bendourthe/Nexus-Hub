/**
 * Runs as the `vscode:uninstall` script: after this extension is fully uninstalled and the editor restarts.
 * Plain Node, no editor API. It restores the vendor files this editor's receipts name (best effort), scoped to
 * the extensions folder this copy was installed in, and marks the editor as removed so the live-effort wrapper
 * passes everything through unchanged. The launch settings `chatgpt.cliExecutable` and
 * `claudeCode.claudeProcessWrapper` cannot be reset from here; their previous values are kept in
 * `~/.nexus-hub/native-ui/wrapper-settings.json`.
 *
 * When this script cannot finish, installing Nexus-Hub again and running "Nexus-Hub: Undo vendor changes" does.
 *
 * Usage: node scripts/uninstall-restore.js [extension-folder] [native-ui-folder]
 */
"use strict";
const os = require("node:os");
const path = require("node:path");

function storageFolder(env, home) {
  const override = typeof env.NEXUS_HUB_HOME === "string" ? env.NEXUS_HUB_HOME.trim() : "";
  return path.join(override && path.isAbsolute(override) ? override : path.join(home, ".nexus-hub"), "native-ui");
}

async function main(extensionFolder = path.resolve(__dirname, ".."), storage = storageFolder(process.env, os.homedir())) {
  const out = path.join(extensionFolder, "out");
  const receipts = require(path.join(out, "vendorReceipts.js"));
  // Earlier changes that have no receipt are recognized by the same code the extension uses; without it, receipts still restore.
  let adopt;
  try {
    const install = require(path.join(out, "vendorUiInstall.js"));
    adopt = async (extensionsRoot) => (await install.adoptFieldPatches(storage, { extensionsRoots: [extensionsRoot] })).unrecognized.map((item) => `Not restored ${item.relative} in ${path.basename(item.root)}: ${item.reason}`);
  } catch { adopt = undefined; }
  return receipts.uninstallRestore(extensionFolder, storage, adopt);
}

if (require.main === module) {
  main(process.argv[2] ? path.resolve(process.argv[2]) : undefined, process.argv[3] ? path.resolve(process.argv[3]) : undefined).then(
    (result) => { for (const line of result.lines) { console.log(line); } },
    (error) => { console.error(`Nexus-Hub uninstall restore did not run: ${error instanceof Error ? error.message : String(error)}`); process.exitCode = 1; },
  );
}

module.exports = { main, storageFolder };
