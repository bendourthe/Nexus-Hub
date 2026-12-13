/**
 * Every test file runs against a throwaway Nexus-Hub home (v4.15.28).
 *
 * `installRoot` falls back to `~/.nexus-hub` when NEXUS_HUB_HOME is unset, so a test that forgot to stub it wrote
 * into the developer's real install: editor entries for the checkout's own `extensions` folder, launch folders and,
 * once startup retention existed, real removals. This setup file sets a fresh temporary home first; a test that
 * stubs its own value is restored to this one, never to the real home.
 */
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterAll } from "vitest";

const home = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-hub-test-home-"));
process.env.NEXUS_HUB_HOME = home;
afterAll(() => { fs.rmSync(home, { recursive: true, force: true }); });
