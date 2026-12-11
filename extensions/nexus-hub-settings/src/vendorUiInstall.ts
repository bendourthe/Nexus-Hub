import * as fs from "node:fs/promises";
import * as path from "node:path";
import { randomUUID } from "node:crypto";
import { CODEX_MENU_RECIPE_ID, EXACT_RECIPE_IDS, UI_RECIPES, codexTabManifest, patchedUiSource, recipeForVersion, uiHash, type UiRecipe, type UiVendor } from "./vendorUiPatch";
import { listedMatch, qualifiedRecipes, recipeQualifiedForFile, type QualifiedBuild } from "./vendorQualification";
import { cursorProductManifest } from "./cursorEffort";
import { Script } from "node:vm";
import { patchNativeRecovery, RECOVERY_KEY, RECOVERY_RECIPE_ID, type RecoveryProvider } from "./nativeRecovery";
import { patchNativeEffortView, EFFORT_MARKER, EFFORT_RECIPE_ID } from "./nativeEffort";
import { execFile } from "node:child_process";
import { VENDOR_LABELS, describeRestore, discardUnusedReceipt, listReceipts, passLock, recordReceipt, restoreReceipts, restoreReceiptsUnlocked, samePath, withStorageLock, type RestoreHooks, type RestoreReport, type VendorReceipt } from "./vendorReceipts";

/** Test seam and call options shared by every adapter operation. */
export interface AdapterHooks {
  /** Runs after validation and immediately before each write, so a test can model a concurrent update. */
  beforeWrite?(file: string): Promise<void> | void;
  /** Runs after each exact-adapter write, so a test can model a failure between two files of one build. */
  afterWrite?(file: string): Promise<void> | void;
  /** Replaces the bundled qualified list in tests. The product never passes it. */
  qualified?: readonly QualifiedBuild[];
  /** Extensions folder of the running editor, recorded in receipts. Defaults to the folder that holds the vendor extension. */
  extensionsRoot?: string;
}

/** Which recipes the bundled qualified list allows on one installed build. A recipe that is not allowed is never written. */
export interface VendorBuildStatus { version: string; exact: boolean; menu: boolean; recovery: boolean; effort: boolean }
function manifestVersion(vendor: UiVendor, text: string): string {
  const manifest = JSON.parse(text);
  if (vendor === "cursor") {
    if (manifest.name !== "Cursor" || typeof manifest.version !== "string") { throw new Error("The Cursor application identity is not recognized."); }
    return manifest.version;
  }
  const identity = vendor === "claude" ? ["anthropic", "claude-code"] : ["openai", "chatgpt"];
  if (typeof manifest.publisher !== "string" || manifest.publisher.toLowerCase() !== identity[0] || manifest.name !== identity[1] || typeof manifest.version !== "string") { throw new Error(`The ${vendor} extension identity is not recognized.`); }
  return manifest.version;
}
function buildStatus(vendor: UiVendor, manifestText: string, hooks: AdapterHooks): VendorBuildStatus {
  const version = manifestVersion(vendor, manifestText);
  const recipes = qualifiedRecipes(vendor, version, hooks.qualified);
  return {
    version,
    exact: recipes.includes(EXACT_RECIPE_IDS[vendor]) && !!recipeForVersion(vendor, version),
    menu: vendor === "codex" && recipes.includes(CODEX_MENU_RECIPE_ID),
    recovery: vendor !== "cursor" && recipes.includes(RECOVERY_RECIPE_ID),
    effort: vendor !== "cursor" && recipes.includes(EFFORT_RECIPE_ID),
  };
}
export async function vendorBuildStatus(vendor: UiVendor, extension: string, hooks: AdapterHooks = {}): Promise<VendorBuildStatus> {
  return buildStatus(vendor, await fs.readFile(path.join(await fs.realpath(extension), "package.json"), "utf8"), hooks);
}
/** A qualified build whose anchor is missing or ambiguous is refused, and the message names the build that needs qualifying again. */
function onQualifiedBuild<T>(version: string, work: () => T): T {
  try { return work(); }
  catch (error) { throw new Error(`${error instanceof Error ? error.message : "The vendor build does not match its recipe."} Build ${version} needs to be qualified again; nothing was changed.`); }
}
const editorRoot = (root: string, hooks: AdapterHooks): string => hooks.extensionsRoot ?? path.dirname(root);
/**
 * A version on the list is trusted only with the listed files. A build whose files differ is not changed and is
 * reported: it is another build under the same version, or someone edited it. Returns the recipes of the entries
 * this build matches; a recipe listed only for other bytes under the same version is not among them.
 */
async function assertListedFiles(storage: string, vendor: UiVendor, version: string, root: string, hooks: AdapterHooks): Promise<readonly string[]> {
  const known = (await listReceipts(storage)).flatMap(item => item.receipt && samePath(item.receipt.root, root) ? [item.receipt] : []);
  const { recipes, mismatch } = await listedMatch(vendor, version, async (relative) => {
    const text = await fs.readFile(path.join(root, relative), "utf8").catch(() => undefined);
    if (text === undefined) { return undefined; }
    const hash = uiHash(text);
    // A file Nexus-Hub already changed is judged by the original its receipt recorded.
    const receipt = known.find(item => item.relative === relative && (item.written === hash || (item.earlier ?? []).includes(hash)));
    return receipt?.original ?? hash;
  }, hooks.qualified);
  if (mismatch) { throw new Error(`${VENDOR_LABELS[vendor]} ${version} is on the qualified list, but ${mismatch} does not match the listed build, so nothing was changed. This build needs to be qualified again.`); }
  return recipes;
}
/** Record the receipt, then write. A write that did not happen leaves no receipt behind. */
async function writeWithReceipt(storage: string, receipt: Parameters<typeof recordReceipt>[1], file: string, before: string, after: string): Promise<VendorReceipt> {
  const recorded = await recordReceipt(storage, receipt);
  try { await replaceChecked(file, before, after); }
  catch (error) { await discardUnusedReceipt(storage, recorded); throw error; }
  return recorded;
}

/** Back up and register native lifecycle owners independently of the optional composer adapters, on a build qualified for this recipe. */
export async function installProviderRecovery(vendor: RecoveryProvider, extension: string, storage: string, hooks: AdapterHooks = {}): Promise<boolean> {
  const root = await fs.realpath(extension);
  const manifestPath = path.join(root, "package.json");
  const manifestText = await fs.readFile(manifestPath, "utf8");
  const status = buildStatus(vendor, manifestText, hooks);
  // An unqualified build is never written.
  if (!status.recovery) { return false; }
  if (!(await assertListedFiles(storage, vendor, status.version, root, hooks)).includes(RECOVERY_RECIPE_ID)) { return false; }
  const relative = vendor === "codex" ? "out/extension.js" : "extension.js";
  const file = await target(root, relative);
  const before = await fs.readFile(file, "utf8");
  const after = onQualifiedBuild(status.version, () => patchNativeRecovery(vendor, before));
  if (after === before) { return false; }
  new Script(after, { filename: file });
  const directory = path.join(storage, "recovery", vendor + "-" + uiHash(root).slice(0, 20));
  await fs.mkdir(directory, { recursive: true });
  const backup = path.join(directory, uiHash(before) + ".js");
  await immutable(backup, before);
  await hooks.beforeWrite?.(file);
  await recheckIdentity(manifestPath, manifestText);
  await writeWithReceipt(storage, { vendor, extensionsRoot: editorRoot(root, hooks), root, relative, original: uiHash(before), written: uiHash(after), backup, recipe: RECOVERY_RECIPE_ID, build: status.version, current: uiHash(before) }, file, before, after);
  return true;
}

/** Current native picker contracts are discovered from the build's own code, on a build qualified for this recipe. */
export async function installPortableEffort(vendor: RecoveryProvider, extension: string, storage: string, hooks: AdapterHooks = {}): Promise<boolean> {
  const root = await fs.realpath(extension);
  const manifestPath = path.join(root, "package.json");
  const manifestText = await fs.readFile(manifestPath, "utf8");
  const status = buildStatus(vendor, manifestText, hooks);
  // An unqualified build is never written.
  if (!status.effort) { return false; }
  if (!(await assertListedFiles(storage, vendor, status.version, root, hooks)).includes(EFFORT_RECIPE_ID)) { return false; }
  const candidates = vendor === "claude" ? ["webview/index.js"] : (await fs.readdir(await target(root, "webview/assets"))).filter(name => /^(app-initial|use-model-settings)-.*\.js$/.test(name)).map(name => "webview/assets/" + name);
  const plans: {relative: string; file: string; before: string; after: string}[] = [];
  for (const relative of candidates) {
    const file = await target(root, relative);
    const before = await fs.readFile(file, "utf8");
    if (vendor === "codex" && !before.includes("setModelAndReasoningEffortForNextTurn:") && !before.includes(EFFORT_MARKER)) { continue; }
    try { plans.push({relative, file, before, after: patchNativeEffortView(vendor, before)}); }
    catch (error) { if (vendor === "claude") { onQualifiedBuild(status.version, () => { throw error; }); } }
  }
  if (plans.length !== 1) { throw new Error(`The native effort picker contract is unavailable or ambiguous; provider files were preserved. Build ${status.version} needs to be qualified again; nothing was changed.`); }
  const plan = plans[0]!;
  if (plan.before === plan.after) { return false; }
  const directory = path.join(storage, "effort", vendor + "-" + uiHash(root).slice(0, 20));
  await fs.mkdir(directory, {recursive: true});
  const probe = path.join(directory, "syntax-" + randomUUID() + ".mjs");
  try {
    await fs.writeFile(probe, plan.after, {flag: "wx"});
    await new Promise<void>((resolve, reject) => { execFile(process.execPath, ["--check", probe], {env: {...process.env, ELECTRON_RUN_AS_NODE: "1"}, windowsHide: true, shell: false, timeout: 15000, maxBuffer: 1024 * 1024}, error => error ? reject(new Error("Native effort syntax validation failed; provider files were preserved.")) : resolve()); });
  } finally { await fs.unlink(probe).catch(() => undefined); }
  const backup = path.join(directory, uiHash(plan.before) + ".js");
  await immutable(backup, plan.before);
  await hooks.beforeWrite?.(plan.file);
  await recheckIdentity(manifestPath, manifestText);
  await writeWithReceipt(storage, { vendor, extensionsRoot: editorRoot(root, hooks), root, relative: plan.relative, original: uiHash(plan.before), written: uiHash(plan.after), backup, recipe: EFFORT_RECIPE_ID, build: status.version, current: uiHash(plan.before) }, plan.file, plan.before, plan.after);
  return true;
}

interface SavedFile { relative: string; original: string; written: string }
interface Receipt { schema: 1; vendor: UiVendor; version: string; root: string; files: SavedFile[] }
interface PlannedFile extends SavedFile { before: string; after: string; file: string; originalText: string }
/**
 * `menuOnly` means no composer adapter was installed. `pending` means the bundled qualified list allows nothing
 * on this build, so no file was read for patching or written.
 */
export interface UiInstallResult { changed: boolean; receipt: string; menuOnly: boolean; pending: boolean; version: string }

async function target(root: string, relative: string): Promise<string> {
  const file = path.join(root, relative);
  if ((await fs.lstat(file)).isSymbolicLink() || await fs.realpath(file) !== file) { throw new Error("A native UI target is redirected and was preserved."); }
  return file;
}

async function immutable(file: string, text: string): Promise<void> {
  try { await fs.writeFile(file, text, { flag: "wx" }); }
  catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") { throw error; }
    if (await fs.readFile(file, "utf8") !== text) { throw new Error("A native UI backup was changed and was preserved."); }
  }
}
async function replaceChecked(file: string, before: string, after: string): Promise<void> {
  const temporary = file + ".nexus-" + randomUUID();
  try {
    await fs.writeFile(temporary, after, { flag: "wx" });
    if (await fs.readFile(file, "utf8") !== before) { throw new Error("The native extension changed during installation and was preserved."); }
    await fs.rename(temporary, file);
  } finally { await fs.unlink(temporary).catch(() => undefined); }
}

/**
 * Every window of every editor runs this extension at startup and they all patch the same vendor files.
 * One pass at a time across all of them keeps the layers of one install from interleaving with another
 * window's, so the work finishes in one pass and the windows that arrive later find it done.
 */
export async function withNativeUiPass<T>(storage: string, work: () => Promise<T>, waitMs = 60_000): Promise<T> {
  return withStorageLock(passLock(storage), work, waitMs);
}

/** Newest write time of the vendor files this extension changes, so a window can tell whether its vendor loaded them before or after. */
export async function managedFileTimes(vendor: Exclude<UiVendor, "cursor">, root: string): Promise<{ code: number; manifest: number }> {
  const newest = async (relatives: string[]): Promise<number> => {
    let at = 0;
    for (const relative of relatives) { try { at = Math.max(at, (await fs.stat(path.join(root, relative))).mtimeMs); } catch { /* A file the build does not have. */ } }
    return at;
  };
  const vite = vendor === "codex" ? (await fs.readdir(path.join(root, "webview", "assets")).catch(() => [] as string[])).filter((name) => /^(app-initial|use-model-settings)-.*\.js$/.test(name)).map((name) => path.join("webview", "assets", name)) : [];
  // An rspack build (from 26.1201) numbers its chunks one folder deep; the qualified recipes name the one that is changed.
  const chunks = vendor === "codex" ? UI_RECIPES.codex.flatMap((recipe) => Object.keys(recipe.files)).filter((relative) => /^webview\/assets\/[^/]+\/[^/]+\.js$/.test(relative)) : [];
  const assets = [...vite, ...new Set(chunks)];
  const code = await newest(vendor === "claude" ? ["extension.js", "webview/index.js"] : ["out/extension.js", ...assets]);
  return { code, manifest: vendor === "codex" ? await newest(["package.json"]) : 0 };
}

/**
 * The editor keeps the parsed manifests of installed extensions in a cache that is valid for as long as the
 * extension index file keeps its write time, so a manifest edited in place is not read again after a reload.
 * Touching the index (its content is untouched) makes the next window load read the edited manifest. Done once per edit.
 */
export async function refreshManifestScanCache(extensionRoot: string, storage: string, manifestWrittenAt: number): Promise<boolean> {
  const index = path.join(path.dirname(extensionRoot), "extensions.json");
  const stamp = path.join(storage, "manifest-scan-cache.json");
  let seen: Record<string, number> = {};
  try { const parsed: unknown = JSON.parse(await fs.readFile(stamp, "utf8")); if (parsed && typeof parsed === "object") { seen = parsed as Record<string, number>; } } catch { /* First time. */ }
  if (seen[extensionRoot] === manifestWrittenAt) { return false; }
  try {
    const status = await fs.lstat(index);
    if (!status.isFile()) { return false; }
    const now = new Date();
    await fs.utimes(index, now, now);
    seen[extensionRoot] = manifestWrittenAt;
    await fs.mkdir(storage, { recursive: true });
    await fs.writeFile(stamp, JSON.stringify(seen));
    return true;
  } catch { return false; }
}

/** The package identity validated at the start must still be the bytes on disk when a write is about to happen. */
async function recheckIdentity(manifestPath: string, manifestText: string): Promise<void> {
  if (await fs.readFile(manifestPath, "utf8") !== manifestText) { throw new Error("The native extension changed during the operation and was preserved."); }
}

/** Code adapters patch exact qualified builds only. All targets are validated and backed up before the first replacement. */
export async function installVendorUi(vendor: UiVendor, extension: string, storage: string, hooks: AdapterHooks = {}): Promise<UiInstallResult> {
  const root = await fs.realpath(extension);
  return withStorageLock(path.join(storage, vendor + "-" + uiHash(root).slice(0, 20)), () => installVendorUiLocked(vendor, root, storage, hooks));
}

/**
 * The pristine file for a qualified build. A build that was first handled by the provider-only
 * integrations has those backups instead of this adapter's, so they are accepted when their content hash matches.
 */
async function savedOriginal(storage: string, name: string, originalHash: string): Promise<string> {
  for (const file of [path.join(storage, name, "originals", originalHash), path.join(storage, "recovery", name, originalHash + ".js"), path.join(storage, "effort", name, originalHash + ".js")]) {
    let text: string;
    try { text = await fs.readFile(file, "utf8"); }
    catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") { continue; } throw error; }
    if (uiHash(text) === originalHash) { return text; }
  }
  throw new Error("A customized native extension file was preserved.");
}

/** What the provider-only integrations write for this file, so a build they already handled can be upgraded in place. */
function providerOnlyOutput(vendor: UiVendor, relative: string, original: string): string | undefined {
  if (vendor === "cursor") { return undefined; }
  try { return relative.endsWith("extension.js") ? patchNativeRecovery(vendor, original) : patchNativeEffortView(vendor, original); }
  catch { return undefined; }
}

async function installVendorUiLocked(vendor: UiVendor, root: string, storage: string, hooks: AdapterHooks): Promise<UiInstallResult> {
  const manifestPath = path.join(root, "package.json");
  const manifestText = await fs.readFile(manifestPath, "utf8");
  const status = buildStatus(vendor, manifestText, hooks);
  const version = status.version;
  // Nothing is qualified for this version: it stays untouched and the caller reports it as pending.
  if (!status.exact && !status.menu) { return { changed: false, receipt: "", menuOnly: true, pending: true, version }; }
  // Only the recipes of the list entries whose files are this build's files are allowed.
  const allowed = await assertListedFiles(storage, vendor, version, root, hooks);
  const recipe: UiRecipe | undefined = status.exact && allowed.includes(EXACT_RECIPE_IDS[vendor]) ? recipeForVersion(vendor, version) : undefined;
  const menuOnly = !recipe;
  // The Codex tab menu and Cursor's integrity entry are written only on a build the qualified list allows them on.
  const extra = vendor === "codex" ? status.menu && allowed.includes(CODEX_MENU_RECIPE_ID) : vendor === "cursor" && !!recipe;
  if (!recipe && !extra) { return { changed: false, receipt: "", menuOnly: true, pending: true, version }; }
  // Each vendor version installs into its own directory, so a menu-only receipt never shares a directory with a pinned one.
  const directory = path.join(storage, vendor + "-" + uiHash(root).slice(0, 20));
  const backups = path.join(directory, "originals");
  const receiptPath = path.join(directory, "receipt.json");
  let saved: Receipt | undefined;
  let savedText: string | undefined;
  try { savedText = await fs.readFile(receiptPath, "utf8"); saved = JSON.parse(savedText) as Receipt; }
  catch (error) { if ((error as NodeJS.ErrnoException).code !== "ENOENT") { throw error; } }
  if (saved && (saved.schema !== 1 || saved.vendor !== vendor || saved.version !== version || saved.root !== root || !Array.isArray(saved.files) || menuOnly && saved.files.some((file) => file.relative !== "package.json"))) { throw new Error("The native UI receipt is invalid and was preserved."); }
  const plan: PlannedFile[] = [];
  // An output Nexus-Hub itself recorded writing for this build's file is replaced in place by the current output: a
  // corrected adapter for an already listed build reaches files the earlier adapter changed. Nothing else is accepted.
  const receipts = (await listReceipts(storage)).flatMap(item => item.receipt && samePath(item.receipt.root, root) ? [item.receipt] : []);
  const ownOutputs = (relative: string, originalHash: string): Set<string> => new Set([
    ...(saved?.files ?? []).filter((file) => file.relative === relative && file.original === originalHash).map((file) => file.written),
    ...receipts.filter((item) => item.relative === relative && item.original === originalHash).flatMap((item) => [item.written, ...(item.earlier ?? [])]),
  ]);
  for (const [relative, originalHash] of recipe ? Object.entries(recipe.files) : []) {
    const file = await target(root, relative);
    const current = await fs.readFile(file, "utf8");
    const original = uiHash(current) === originalHash ? current : await savedOriginal(storage, path.basename(directory), originalHash);
    const after = patchedUiSource(vendor, relative, original);
    const prior = new Set(vendor === "cursor" ? ["e5f988de7ba83d5a5be0d5ec9885016e535ac93dad05f6928c27c4e3724e3e50"] : ["a29c00bd196f7f2e4722315494b40963830772e3deed5272060d3ee2433f87bb", "da1c020756ec0c801146cf83fc652e492290a810cba37a736f59c99f0475a3d3", "9c220641be2fb616d8bc0704f6b2b869f13b42f7bc307b2060525742fe2d8e4f", "2fdf764e6571fb94f0e60a59453ba05a72f12ec2f112e7c0d6539d8dd3b64c99", "c00182705e37d9252b38c2242b14e302c676d69edf3d7ca3559b53281378d51d", "0fb29035fa289e055929949d32079e20393ac27b8048873482e40a4e85223b5a", "335b71af876a09a7ed7f204ebda3d796a028183aa7caeae159d4611fd167d4fe", "a4ab33595b77c8940a2bbda7e8b4038d78e790570ca93317d1f42ef63ffe978a", "e67e98679c28e285ec0cd80817d43588c155fdaa9ab7bc5100060d13e68e570e", "6a3b6783ed1d802f65deb540202c71cdb9b845379b9ace60be6d4a34ac6ea4c3", "eb20cbb9b45ca16410ed52debb01dd06067ecc787b6150c6d8b60e0a716eb1ba", "f465a08dbe889b5e27f93a868d2da4c5827416b8cd1f6e47f4dc91b7a4f7c006", "1af5b79c4df2a2e8d424b843004aedea2d640ecdad583ef31471b349137ca10c"]);
    // Exact 0.7.0 adapter outputs allow an in-place upgrade without accepting independent edits.
    if (vendor !== "cursor") { prior.add("ce52559ad43214f51abffb5d8932ea919ec66c179cf2f40b707bdad429c2ace6"); prior.add("d8fc75945b467894b6edce71661b624a924969e94328d451097438cd0e00b9e9"); }
    if (current !== original && current !== after && !prior.has(uiHash(current)) && !ownOutputs(relative, originalHash).has(uiHash(current)) && current !== providerOnlyOutput(vendor, relative, original)) { throw new Error("A customized native extension file was preserved."); }
    plan.push({ relative, file, before: current, after, original: originalHash, written: uiHash(after), originalText: original });
  }
  if (extra) {
    const relative = vendor === "cursor" ? "product.json" : "package.json";
    const extraPath = await target(root, relative);
    const before = await fs.readFile(extraPath, "utf8");
    const previous = saved?.files.find((file) => file.relative === relative);
    const knownWritten = previous?.written === uiHash(before);
    const originalHash = knownWritten ? previous!.original : uiHash(before);
    if (!/^[a-f0-9]{64}$/.test(originalHash)) { throw new Error("The native menu backup reference is invalid."); }
    const original = knownWritten ? await fs.readFile(path.join(backups, originalHash), "utf8") : before;
    if (uiHash(original) !== originalHash) { throw new Error("The native menu backup was changed and was preserved."); }
    const after = vendor === "cursor" ? cursorProductManifest(original, plan[0]!.written, plan[0]!.original) : codexTabManifest(original);
    plan.push({ relative, file: extraPath, before, after, original: originalHash, written: uiHash(after), originalText: original });
  }
  await fs.mkdir(backups, { recursive: true });
  for (const item of plan) {
    if (uiHash(item.originalText) === item.original) { await immutable(path.join(backups, item.original), item.originalText); }
  }
  const written: (PlannedFile & { receipt: VendorReceipt })[] = [];
  try {
    for (const item of plan) {
      if (item.before === item.after) { continue; }
      await hooks.beforeWrite?.(item.file);
      await recheckIdentity(manifestPath, manifestText);
      const recipeId = vendor === "codex" && item.relative === "package.json" ? CODEX_MENU_RECIPE_ID : EXACT_RECIPE_IDS[vendor];
      const receipt = await writeWithReceipt(storage, { vendor, extensionsRoot: editorRoot(root, hooks), root, relative: item.relative, original: item.original, written: item.written, backup: path.join(backups, item.original), recipe: recipeId, build: version, current: uiHash(item.before) }, item.file, item.before, item.after);
      written.push({ ...item, receipt });
      await hooks.afterWrite?.(item.file);
    }
    const receipt: Receipt = { schema: 1, vendor, version, root, files: plan.map(({ relative, original, written }) => ({ relative, original, written })) };
    const text = JSON.stringify(receipt, null, 2) + "\n";
    if (savedText !== undefined) { if (savedText !== text) { await replaceChecked(receiptPath, savedText, text); } }
    else { await immutable(receiptPath, text); }
  } catch (error) {
    // Each file is rolled back on its own: a rollback that fails must not hide the error that caused it, and a file
    // that is back to what it was keeps no receipt for a write that no longer exists.
    for (const item of written.reverse()) {
      try {
        if (await fs.readFile(item.file, "utf8") === item.after) { await replaceChecked(item.file, item.after, item.before); }
        await discardUnusedReceipt(storage, item.receipt);
      } catch { /* The receipt stays, so the restore still covers this file. */ }
    }
    throw error;
  }
  return { changed: written.length > 0, receipt: receiptPath, menuOnly, pending: false, version };
}

/**
 * Undo every recorded change in one vendor folder. It reads receipts, backups and current file hashes only:
 * no recipe is looked up and no qualification is checked, so it works for a build that left the qualified list.
 */
export async function restoreVendorUi(storage: string, extension: string, hooks: RestoreHooks = {}): Promise<RestoreReport> {
  const root = await fs.realpath(extension).catch(() => path.resolve(extension));
  return restoreReceipts(storage, { roots: [root] }, hooks);
}

/* ------------------------------------------------------------------ */
/*  Changes made before receipts existed                                */
/* ------------------------------------------------------------------ */

/** Where the running editor keeps its vendor code. */
export interface EditorScope { extensionsRoots: string[]; cursorRoot?: string }
export interface FieldReport {
  /** Earlier changes that now have a receipt. */
  adopted: { vendor: UiVendor; root: string; relative: string }[];
  /** Files that carry a Nexus-Hub marker but match no saved original; they are left alone. */
  unrecognized: { vendor: UiVendor; root: string; relative: string; reason: string }[];
}
const MARKERS = [RECOVERY_KEY, EFFORT_MARKER, "nexusEffortBridgeVersion", "nexusUseEffortBridge", "nexusHubSettings."];
const HEX = /^[a-f0-9]{64}$/;
const VENDOR_FOLDERS: { vendor: RecoveryProvider; prefix: string }[] = [{ vendor: "claude", prefix: "anthropic.claude-code-" }, { vendor: "codex", prefix: "openai.chatgpt-" }];
const readText = (file: string): Promise<string | undefined> => fs.readFile(file, "utf8").catch(() => undefined);
/** A file that already has a receipt belongs to the restore, which reports it once; the scan for earlier changes skips it. */
const covered = (root: string, relative: string, _hash: string, known: VendorReceipt[]): boolean =>
  known.some(receipt => samePath(receipt.root, root) && receipt.relative === relative);
const leftAlone = (vendor: UiVendor): string => `it matches neither the vendor original nor what Nexus-Hub wrote, so it was left alone. Reinstall ${VENDOR_LABELS[vendor]} to get a clean copy.`;

/** Exact-build and menu changes: the earlier per-folder `receipt.json` names the file, its original and its output. */
async function adoptLegacyReceipts(storage: string, scope: EditorScope, known: VendorReceipt[], report: FieldReport): Promise<void> {
  for (const name of await fs.readdir(storage).catch(() => [] as string[])) {
    const match = /^(claude|codex|cursor)-[a-f0-9]{20}$/.exec(name);
    if (!match) { continue; }
    const vendor = match[1] as UiVendor;
    let legacy: Partial<Receipt>;
    try { legacy = JSON.parse(await fs.readFile(path.join(storage, name, "receipt.json"), "utf8")) as Partial<Receipt>; } catch { continue; }
    if (!legacy || legacy.schema !== 1 || legacy.vendor !== vendor || typeof legacy.root !== "string" || !path.isAbsolute(legacy.root) || !Array.isArray(legacy.files) || name !== vendor + "-" + uiHash(legacy.root).slice(0, 20)) { continue; }
    const root = legacy.root;
    // `native-ui` is shared by every editor: only folders of the running editor are touched.
    const extensionsRoot = vendor === "cursor" ? (scope.cursorRoot && samePath(scope.cursorRoot, root) ? scope.extensionsRoots[0] : undefined) : scope.extensionsRoots.find(candidate => samePath(candidate, path.dirname(root)));
    if (!extensionsRoot) { continue; }
    for (const entry of legacy.files) {
      if (!entry || typeof entry.relative !== "string" || !HEX.test(String(entry.original)) || !HEX.test(String(entry.written)) || entry.relative.split(/[\\/]/).includes("..") || path.isAbsolute(entry.relative)) { continue; }
      const text = await readText(path.join(root, entry.relative));
      if (text === undefined) { continue; }
      const hash = uiHash(text);
      if (hash === entry.original || covered(root, entry.relative, hash, known)) { continue; }
      if (hash !== entry.written) {
        if (MARKERS.some(marker => text.includes(marker))) { report.unrecognized.push({ vendor, root, relative: entry.relative, reason: leftAlone(vendor) }); }
        continue;
      }
      const recipe = vendor === "codex" && entry.relative === "package.json" ? CODEX_MENU_RECIPE_ID : EXACT_RECIPE_IDS[vendor];
      known.push(await recordReceipt(storage, { vendor, extensionsRoot, root, relative: entry.relative, original: entry.original, written: entry.written, backup: path.join(storage, name, "originals", entry.original), recipe, build: typeof legacy.version === "string" ? legacy.version : "unknown", current: hash }));
      report.adopted.push({ vendor, root, relative: entry.relative });
    }
  }
}

/**
 * Version-agnostic changes were stored as `<kind>/<vendor>-<hash(root)>/<hash(original)>.js` with no path. A file
 * that carries the marker is matched to the saved original whose re-patch equals the file's current bytes.
 */
async function adoptAnchorPatches(storage: string, scope: EditorScope, known: VendorReceipt[], report: FieldReport): Promise<void> {
  for (const extensionsRoot of scope.extensionsRoots) {
    for (const entry of await fs.readdir(extensionsRoot, { withFileTypes: true }).catch(() => [])) {
      const folder = VENDOR_FOLDERS.find(item => entry.name.toLowerCase().startsWith(item.prefix));
      if (!folder || !entry.isDirectory()) { continue; }
      const vendor = folder.vendor;
      let root: string;
      try { root = await fs.realpath(path.join(extensionsRoot, entry.name)); } catch { continue; }
      let build = "unknown";
      try { build = manifestVersion(vendor, await fs.readFile(path.join(root, "package.json"), "utf8")); } catch { /* The folder name still identifies it in the report. */ }
      const assets = vendor === "codex" ? (await fs.readdir(path.join(root, "webview", "assets")).catch(() => [] as string[])).filter(name => /^(app-initial|use-model-settings)-.*\.js$/.test(name)).map(name => "webview/assets/" + name) : ["webview/index.js"];
      const kinds = [
        { kind: "recovery", marker: RECOVERY_KEY, recipe: RECOVERY_RECIPE_ID, files: [vendor === "codex" ? "out/extension.js" : "extension.js"], patch: (text: string) => patchNativeRecovery(vendor, text) },
        { kind: "effort", marker: EFFORT_MARKER, recipe: EFFORT_RECIPE_ID, files: assets, patch: (text: string) => patchNativeEffortView(vendor, text) },
      ];
      for (const { kind, marker, recipe, files, patch } of kinds) {
        for (const relative of files) {
          const text = await readText(path.join(root, relative));
          if (text === undefined || !text.includes(marker)) { continue; }
          const hash = uiHash(text);
          if (covered(root, relative, hash, known)) { continue; }
          const directory = path.join(storage, kind, vendor + "-" + uiHash(root).slice(0, 20));
          const saved = (await fs.readdir(directory).catch(() => [] as string[])).filter(name => /^[a-f0-9]{64}\.js$/.test(name));
          let found: { original: string; backup: string } | undefined;
          for (const name of saved) {
            const backup = path.join(directory, name);
            const original = await readText(backup);
            if (original === undefined || uiHash(original) !== name.slice(0, 64)) { continue; }
            let output: string | undefined;
            try { output = patch(original); } catch { /* This original belongs to another file. */ }
            if (output === text) { found = { original: name.slice(0, 64), backup }; break; }
          }
          if (!found) {
            report.unrecognized.push({ vendor, root, relative, reason: saved.length ? leftAlone(vendor) : `its saved original is missing, so nothing was written. Reinstall ${VENDOR_LABELS[vendor]} to get a clean copy.` });
            continue;
          }
          known.push(await recordReceipt(storage, { vendor, extensionsRoot, root, relative, original: found.original, written: hash, backup: found.backup, recipe, build, current: hash }));
          report.adopted.push({ vendor, root, relative });
        }
      }
    }
  }
}

/** Give every earlier change in the running editor's folders a receipt, so the receipt-only restore can undo it. Runs inside the pass lock. */
export async function adoptFieldPatches(storage: string, scope: EditorScope): Promise<FieldReport> {
  const report: FieldReport = { adopted: [], unrecognized: [] };
  if (!scope.extensionsRoots.length) { return report; }
  const known = (await listReceipts(storage)).flatMap(item => item.receipt ? [item.receipt] : []);
  await adoptLegacyReceipts(storage, scope, known, report);
  await adoptAnchorPatches(storage, scope, known, report);
  return report;
}

export interface VendorRestoreResult { report: RestoreReport; field: FieldReport; lines: string[] }
/** `adopt: false` skips the scan for earlier changes that have no receipt; receipts are still restored. */
export type VendorRestoreOptions = AdapterHooks & RestoreHooks & { adopt?: boolean };
/**
 * Adopt earlier changes, then restore. `unqualified` restores only changes whose recipe the bundled list does not
 * allow on that build (the one-time field restore and every later start); `all` is Nexus-Hub: Undo vendor changes.
 * The choice of what to restore reads the list; the restore itself reads receipts only. Runs inside the pass lock.
 */
export async function restoreVendorChangesUnlocked(storage: string, scope: EditorScope, mode: "unqualified" | "all", hooks: VendorRestoreOptions = {}): Promise<VendorRestoreResult> {
  const field = hooks.adopt === false ? { adopted: [], unrecognized: [] } : await adoptFieldPatches(storage, scope);
  const report = await restoreReceiptsUnlocked(storage, {
    extensionsRoots: scope.extensionsRoots,
    roots: scope.cursorRoot ? [scope.cursorRoot] : [],
    only: mode === "all" ? undefined : receipt => !recipeQualifiedForFile(receipt.vendor, receipt.build, receipt.recipe, receipt.relative, receipt.original, hooks.qualified),
  }, hooks);
  // The editor caches parsed manifests; a restored Codex manifest is read again only after its index is touched.
  for (const entry of report.restored) {
    if (entry.vendor !== "codex" || entry.relative !== "package.json") { continue; }
    try { await refreshManifestScanCache(entry.root, storage, (await fs.stat(path.join(entry.root, "package.json"))).mtimeMs); } catch { /* Advisory. */ }
  }
  const lines = [...describeRestore(report), ...field.unrecognized.map(item => `Not restored ${VENDOR_LABELS[item.vendor]}: ${item.relative} in ${path.basename(item.root)}: ${item.reason}`)];
  return { report, field, lines };
}
export async function restoreVendorChanges(storage: string, scope: EditorScope, mode: "unqualified" | "all", hooks: VendorRestoreOptions = {}): Promise<VendorRestoreResult> {
  return withNativeUiPass(storage, () => restoreVendorChangesUnlocked(storage, scope, mode, hooks));
}
