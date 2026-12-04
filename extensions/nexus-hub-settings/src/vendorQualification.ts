/**
 * The qualified build list: the only source that decides which vendor builds Nexus-Hub may change.
 *
 * `qualified-builds.json` ships inside the extension, in the verified release. It is data only. Nothing is ever
 * downloaded to extend it: a new build is qualified by a reviewed pull request that adds an entry (and, for an
 * exact adapter, the profile in `vendorUiPatch.ts`), followed by a release.
 */
import * as fs from "node:fs";
import * as path from "node:path";

export type QualifiedVendor = "claude" | "codex" | "cursor";
/** One qualified build, as fetched from one registry for one platform target. */
export interface QualifiedBuild {
  vendor: QualifiedVendor;
  /** The version the build's own manifest states. Registries number the same code differently. */
  version: string;
  /** Where the qualified package came from: `marketplace`, `open-vsx`, or `cursor-app`. */
  source?: string;
  /** The editor platform target of the package, for example `win32-x64`. */
  target?: string;
  /** SHA-256 of each vendor file a recipe may change, as the vendor ships it. */
  files: Record<string, string>;
  /** Ids of recipes that exist in this extension and may run on this build. An empty list means none. */
  recipes: string[];
}
const VENDORS: readonly string[] = ["claude", "codex", "cursor"];
const HASH = /^[a-f0-9]{64}$/;

export function parseQualifiedBuilds(text: string): QualifiedBuild[] {
  const parsed = JSON.parse(text) as { schema?: unknown; builds?: unknown } | null;
  if (!parsed || parsed.schema !== 1 || !Array.isArray(parsed.builds)) { throw new Error("The qualified build list is invalid."); }
  return parsed.builds.map((entry: Partial<QualifiedBuild> | null) => {
    const files = entry?.files ?? {};
    const text = (value: unknown): value is string => typeof value === "string" && value.length > 0;
    if (!entry || !VENDORS.includes(entry.vendor as string) || !text(entry.version) || !text(entry.source) || !text(entry.target)
      || typeof files !== "object" || Array.isArray(files) || Object.values(files).some((hash) => typeof hash !== "string" || !HASH.test(hash))
      || !Array.isArray(entry.recipes) || entry.recipes.some((recipe) => typeof recipe !== "string")) { throw new Error("The qualified build list is invalid."); }
    return { vendor: entry.vendor as QualifiedVendor, version: entry.version, source: entry.source, target: entry.target, files: { ...files }, recipes: [...entry.recipes] };
  });
}

let bundled: readonly QualifiedBuild[] | undefined;
/** The list shipped inside the extension. An unreadable or invalid list qualifies nothing. */
export function bundledQualifiedBuilds(): readonly QualifiedBuild[] {
  if (!bundled) {
    try { bundled = parseQualifiedBuilds(fs.readFileSync(path.join(__dirname, "..", "qualified-builds.json"), "utf8")); }
    catch { bundled = []; }
  }
  return bundled;
}

/** Every entry for exactly this vendor version: one per registry and platform target that was qualified. */
export function qualifiedEntries(vendor: QualifiedVendor, version: string, builds: readonly QualifiedBuild[] = bundledQualifiedBuilds()): QualifiedBuild[] {
  return builds.filter((build) => build.vendor === vendor && build.version === version);
}
/** The recipe ids qualified for exactly this vendor version. An absent build or an empty entry means none. */
export function qualifiedRecipes(vendor: QualifiedVendor, version: string, builds: readonly QualifiedBuild[] = bundledQualifiedBuilds()): readonly string[] {
  return [...new Set(qualifiedEntries(vendor, version, builds).flatMap((build) => build.recipes))];
}

/**
 * A listed version is only qualified when its files are the listed ones. Returns the first file that matches no
 * entry for this version, or undefined when one entry matches completely. `originalHash` gives the hash of the
 * vendor's own bytes for a file: its current hash, or the recorded original when Nexus-Hub already changed it.
 */
export async function listedFileMismatch(vendor: QualifiedVendor, version: string, originalHash: (relative: string) => Promise<string | undefined>, builds: readonly QualifiedBuild[] = bundledQualifiedBuilds()): Promise<string | undefined> {
  let first: string | undefined;
  const known = new Map<string, string | undefined>();
  for (const entry of qualifiedEntries(vendor, version, builds)) {
    let mismatch: string | undefined;
    for (const [relative, listed] of Object.entries(entry.files)) {
      if (!known.has(relative)) { known.set(relative, await originalHash(relative)); }
      if (known.get(relative) !== listed) { mismatch = relative; break; }
    }
    if (!mismatch) { return undefined; }
    first ??= mismatch;
  }
  return first;
}
