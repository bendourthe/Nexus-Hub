// Owner acceptance in an installed VS Code based editor (Cursor, Antigravity), isolated in its own cache folder.
//   NEXUS_REAL_CLIENTS_CACHE=<folder> node test/real-clients/run-host.mjs cursor|antigravity
// Run through `node test/real-clients/run.mjs owner-cursor|owner-antigravity|owner-hosts`, which sets the cache per host.
import path from "node:path";
import { spawnSync } from "node:child_process";
import { HERE } from "./lib.mjs";

const host = process.argv[2];
const { HOSTS, hostExe, prepareHostCache, downloadVendorVsix, installVendors } = await import("./host-lib.mjs");
if (!HOSTS[host]) { throw new Error(`unknown host ${host}; use ${Object.keys(HOSTS).join(" or ")}`); }
prepareHostCache(host);
installVendors(await downloadVendorVsix());
const scenario = process.argv[3] || "owner-clean";
const child = spawnSync(process.execPath, [path.join(HERE, "go.mjs"), scenario], { windowsHide: true, stdio: "inherit", env: { ...process.env, NEXUS_REAL_CLIENTS_HOST_EXE: hostExe(host) } });
process.exit(child.status ?? 1);
