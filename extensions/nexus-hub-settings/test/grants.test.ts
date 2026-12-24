import { generateKeyPairSync, sign } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { GRANT_TTL_MS, GrantAuthority, GrantReader, publicKeyId, type GrantPayload } from "../src/grants";

let directory: string;
let clock: number;
const now = (): number => clock;
const PID = 4242;
const grantsFolder = (): string => path.join(directory, "grants");
const authority = (pid = PID): GrantAuthority => { const a = new GrantAuthority(directory, pid, now); a.start(); return a; };
const reader = (pid = PID): GrantReader => new GrantReader(directory, pid, now);

beforeEach(() => { directory = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-grants-")); clock = 1_800_000_000_000; });
afterEach(() => fs.rmSync(directory, { recursive: true, force: true }));

describe("signed grants", () => {
  it("accepts a valid Fast grant and a valid approval grant for one provider", () => {
    const host = authority();
    expect(reader().refresh()).toMatchObject({ fast: false });
    host.issue("fast", "all", "on");
    host.issue("approval", "claude", "bypassPermissions");
    host.issue("approval", "codex", "never|danger-full-access");
    expect(reader().refresh()).toMatchObject({ fast: true, claude: "bypassPermissions", codex: "never|danger-full-access" });
  });

  it("refuses a grant after it expires", () => {
    const host = authority(); host.issue("fast", "all", "on");
    const held = reader();
    clock += GRANT_TTL_MS + 1;
    expect(held.refresh().fast).toBe(false);
    expect(held.refusal()).toBe("a record has expired");
  });

  it("keeps an accepted grant in memory until a revoke, and drops it on a revoke", () => {
    const host = authority(); host.issue("approval", "claude", "auto");
    const held = reader();
    expect(held.refresh().claude).toBe("auto");
    clock += GRANT_TTL_MS + 1; // the record expired, the accepted value is still held by this relay process
    expect(held.refresh().claude).toBe("auto");
    host.revoke("approval");
    expect(held.refresh().claude).toBeUndefined();
  });

  it("ends only the kind it names: a Fast revoke leaves a held approval grant alone", () => {
    const host = authority(); host.issue("fast", "all", "on"); host.issue("approval", "claude", "auto");
    const held = reader();
    expect(held.refresh()).toMatchObject({ fast: true, claude: "auto" });
    host.revoke("fast");
    expect(held.refresh()).toMatchObject({ fast: false, claude: "auto" });
  });

  it("refuses a replayed nonce after the value was tightened by the relay itself", () => {
    const host = authority(); host.issue("fast", "all", "on");
    const held = reader();
    expect(held.refresh().fast).toBe(true);
    held.forgetFast();
    // The same record is still in the folder, but its nonce was used.
    expect(held.refresh().fast).toBe(false);
  });

  it("refuses a grant signed by another key", () => {
    authority();
    const other = generateKeyPairSync("ed25519");
    const payload: GrantPayload = { v: 1, kind: "fast", provider: "all", scope: "both", value: "on", direction: "looser", epoch: 1, nonce: "forged-1", issuedAt: clock, expiry: clock + 60_000, keyId: publicKeyId(other.publicKey.export({ type: "spki", format: "pem" }).toString()) };
    const canonical = JSON.stringify([payload.v, payload.kind, payload.provider, payload.scope, payload.value, payload.direction, payload.epoch, payload.nonce, payload.issuedAt, payload.expiry, payload.keyId]);
    fs.writeFileSync(path.join(grantsFolder(), `${PID}-00000000-0000-4000-8000-000000000001.json`), JSON.stringify({ payload, signature: sign(null, Buffer.from(canonical), other.privateKey).toString("base64") }));
    const held = reader();
    expect(held.refresh().fast).toBe(false);
    expect(held.refusal()).toBe("a record was signed with another key");
  });

  it("refuses a grant whose value was tampered with after signing", () => {
    const host = authority(); const issued = host.issue("approval", "claude", "default");
    const file = path.join(grantsFolder(), `${PID}-${issued.nonce}.json`);
    const record = JSON.parse(fs.readFileSync(file, "utf8")) as { payload: GrantPayload; signature: string };
    record.payload.value = "bypassPermissions";
    fs.writeFileSync(file, JSON.stringify(record));
    const held = reader();
    expect(held.refresh().claude).toBeUndefined();
    expect(held.refusal()).toBe("a record has a signature that does not verify");
  });

  it("refuses a record with no public key published, so a looser change without a grant is never accepted", () => {
    const host = authority(); host.issue("fast", "all", "on");
    fs.unlinkSync(path.join(directory, `key-${PID}.json`));
    expect(reader().refresh().fast).toBe(false);
  });

  it("never reads another window's grant: each window has its own key and record names", () => {
    const first = authority(1111), second = authority(2222);
    first.issue("fast", "all", "on");
    expect(reader(1111).refresh().fast).toBe(true);
    expect(reader(2222).refresh().fast).toBe(false);
    // Copying the first window's record under the second window's name still fails: another key signed it.
    const [name] = fs.readdirSync(grantsFolder()).filter((entry) => entry.startsWith("1111-"));
    fs.copyFileSync(path.join(grantsFolder(), name!), path.join(grantsFolder(), "2222-copy.json"));
    expect(reader(2222).refresh().fast).toBe(false);
    second.stop();
  });

  it("follows a key change after a window restart without reopening the chat", () => {
    const old = authority(); old.issue("fast", "all", "on");
    const held = reader();
    expect(held.refresh().fast).toBe(true);
    held.forgetFast();
    old.stop();
    const fresh = authority(); // a new key pair for the same window process id
    expect(held.refresh().fast).toBe(false);
    fresh.issue("fast", "all", "on");
    expect(held.refresh().fast).toBe(true);
  });

  it("ignores oversized, malformed and symlinked records", () => {
    authority();
    fs.writeFileSync(path.join(grantsFolder(), `${PID}-big.json`), "x".repeat(5000));
    fs.writeFileSync(path.join(grantsFolder(), `${PID}-bad.json`), "{not json");
    expect(reader().refresh()).toMatchObject({ fast: false });
  });

  it("still sees a revoke when junk files fill the folder (review finding)", () => {
    const host = authority(); host.issue("fast", "all", "on");
    const held = reader(); expect(held.refresh().fast).toBe(true);
    for (let at = 0; at < 100; at += 1) { fs.writeFileSync(path.join(grantsFolder(), `${PID}-zz${at}.json`), "{}"); }
    host.revoke("fast");
    const late = reader();
    expect(late.refresh().fast).toBe(false);
    // A copied grant dropped back after the revoke is refused by a relay that starts later.
    expect(held.refresh().fast).toBe(false);
  });

  it("is not blocked by junk entries or folders named like records (review finding)", () => {
    const host = authority(); host.issue("fast", "all", "on");
    for (let at = 0; at < 90; at += 1) { fs.mkdirSync(path.join(grantsFolder(), `${PID}-revoke-${at}.json`)); fs.mkdirSync(path.join(grantsFolder(), `${PID}-${at}.json`)); }
    expect(reader().refresh().fast).toBe(true);
    host.revoke("fast"); // the host removes the folders it finds under its own names and writes the revoke
    expect(fs.readdirSync(grantsFolder()).some((name) => /^\d+-(revoke-)?\d+\.json$/.test(name))).toBe(false);
    expect(reader().refresh().fast).toBe(false);
  });

  it("refuses a record that has a second hard link", () => {
    const host = authority(); host.issue("fast", "all", "on");
    const [name] = fs.readdirSync(grantsFolder());
    try { fs.linkSync(path.join(grantsFolder(), name!), path.join(directory, "second-name.json")); } catch { return; }
    expect(reader().refresh().fast).toBe(false);
  });

  it("refuses a link as a record and reads regular files through one descriptor", () => {
    const host = authority(); host.issue("fast", "all", "on");
    const [name] = fs.readdirSync(grantsFolder());
    const real = path.join(grantsFolder(), name!);
    const moved = path.join(directory, "moved.json");
    fs.renameSync(real, moved);
    try { fs.symlinkSync(moved, real); } catch { return; } // a link needs a privilege on some hosts; nothing to test there
    expect(reader().refresh().fast).toBe(false);
  });

  it("does nothing without a client process id", () => {
    authority().issue("fast", "all", "on");
    expect(new GrantReader(directory, Number.NaN, now).refresh().fast).toBe(false);
  });

  it("removes the key and the records when the window stops", () => {
    const host = authority(); host.issue("fast", "all", "on"); host.stop();
    expect(fs.existsSync(path.join(directory, `key-${PID}.json`))).toBe(false);
    expect(fs.readdirSync(grantsFolder())).toEqual([]);
  });

  it("never writes the private key to disk", () => {
    const host = authority(); host.issue("fast", "all", "on"); host.revoke("fast");
    const text = [path.join(directory, `key-${PID}.json`), ...fs.readdirSync(grantsFolder()).map((name) => path.join(grantsFolder(), name))].map((file) => fs.readFileSync(file, "utf8")).join("\n");
    expect(text).not.toContain("PRIVATE KEY");
    expect(text).toContain("PUBLIC KEY");
  });
});

describe("a clock set back by more than a minute", () => {
  const BACK = 10 * 60_000;

  it("still accepts a revoke, and a click made afterwards", () => {
    const host = authority(); host.issue("approval", "claude", "auto"); host.issue("approval", "codex", "never|danger-full-access");
    const held = reader();
    expect(held.refresh().claude).toBe("auto");
    clock -= BACK;
    host.revoke("approval");
    expect(held.refresh()).toMatchObject({ claude: undefined, codex: undefined });
    clock += 1000;
    host.issue("approval", "claude", "auto");
    expect(held.refresh().claude).toBe("auto");
  });

  it("does not bring the old grant back once the clock is right again, in a relay that starts then", () => {
    const host = authority(); host.issue("approval", "claude", "auto");
    clock -= BACK;
    host.revoke("approval");
    expect(reader().refresh().claude).toBeUndefined();
    clock += BACK;
    expect(reader().refresh().claude).toBeUndefined();
  });

  it("accepts a revoke signed before the clock was set back", () => {
    const host = authority(); host.revoke("approval");
    clock -= BACK;
    const held = reader();
    held.refresh();
    expect(held.refusal()).toBeUndefined();
  });
});
