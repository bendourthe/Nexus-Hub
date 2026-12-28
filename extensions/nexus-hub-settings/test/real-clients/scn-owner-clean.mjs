// Owner acceptance on a clean install of this checkout's VSIX: one editor window, an ongoing Claude Code chat, an
// ongoing Codex chat and the Nexus panel; then the owner's four acceptance tests.
import path from "node:path";
import { RIG, REPO, killRigProcesses, seed, startFake } from "./lib.mjs";
import { resetState } from "./drive.mjs";
import { buildVsix, cleanInstall, mirrorOwnerBaseline } from "./owner-lib.mjs";
import { ownerSetup, ownerChecks } from "./scn-owner.mjs";
import { afterCancel } from "./scn-owner-upgrade.mjs";

/** Runs before the editor window of the scenario opens: builds and installs this checkout's VSIX into a state with no earlier Nexus. */
export async function ownerCleanPrepare(out) {
  const vsix = path.join(RIG, "build", "nexus-current.vsix");
  buildVsix(path.resolve(REPO), vsix);
  out.installed = await cleanInstall(vsix);
  killRigProcesses(); seed(); resetState(); mirrorOwnerBaseline(); startFake();
}
export async function ownerCleanScenario(page, out) {
  const ctx = await ownerSetup(page, out, "clean", {});
  // The side bar is open before every panel change and never gets a message (sends go to the Codex tab).
  await ownerChecks({ ...ctx, openBlankSideBar: true });
  await afterCancel(page, ctx, out).catch((error) => { out.afterCancelError = String(error?.stack || error); console.log("[after-cancel] information step did not finish:", String(error).slice(0, 300)); });
}
