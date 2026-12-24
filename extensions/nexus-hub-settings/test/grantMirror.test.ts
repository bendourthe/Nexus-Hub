import { generateKeyPairSync, sign } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { GRANT_TTL_MS, GrantAuthority, GrantMirror, GrantReader, publicKeyId } from "../src/grants";

// One person, two windows: a confirmation signed in window A is carried by window B with B's own key, so B's relays
// (which read only B's key) accept it. Nothing is signed that no window signed after a person's click.
let directory: string;
let clock: number;
const now = (): number => clock;
const A = 1111, B = 2222;
const alive = new Set<number>([A, B]);
const host = (pid: number): GrantAuthority => { const a = new GrantAuthority(directory, pid, now); a.start(); return a; };
const mirrorFor = (authority: GrantAuthority, pid: number): GrantMirror => new GrantMirror(directory, authority, pid, now, (other) => alive.has(other));
const relay = (pid: number): GrantReader => new GrantReader(directory, pid, now);

beforeEach(() => { directory = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-mirror-")); clock = 1_800_000_000_000; alive.clear(); alive.add(A); alive.add(B); });
afterEach(() => fs.rmSync(directory, { recursive: true, force: true }));

describe("a confirmation made in one window reaches the other", () => {
  it("carries a Fast and an approval grant to the other window's own key, and nothing before the click", () => {
    const a = host(A), b = host(B);
    const mirrorB = mirrorFor(b, B);
    expect(mirrorB.sync()).toBe(0);
    expect(relay(B).refresh()).toMatchObject({ fast: false });
    a.issue("fast", "all", "on"); a.issue("approval", "codex", "never|danger-full-access");
    expect(relay(B).refresh()).toMatchObject({ fast: false });
    expect(mirrorB.sync()).toBe(2);
    expect(relay(B).refresh()).toMatchObject({ fast: true, codex: "never|danger-full-access" });
    // A relay still reads only its own window's key: B's copy is signed by B.
    expect(relay(A).refresh()).toMatchObject({ fast: true });
  });

  it("copies a record once, and two windows never copy each other's copies back and forth", () => {
    const a = host(A), b = host(B);
    const mirrorA = mirrorFor(a, A), mirrorB = mirrorFor(b, B);
    mirrorA.noteLocal(a.issue("fast", "all", "on"), true);
    expect(mirrorB.sync()).toBe(1);
    expect(mirrorB.sync()).toBe(0);
    expect(mirrorA.sync()).toBe(0);
    expect(mirrorB.sync()).toBe(0);
    expect(fs.readdirSync(path.join(directory, "grants")).filter((name) => name.startsWith(`${B}-`))).toHaveLength(1);
  });

  it("never lets a copy outlive its source", () => {
    const a = host(A), b = host(B);
    const payload = a.issue("fast", "all", "on");
    clock += GRANT_TTL_MS - 60_000;
    mirrorFor(b, B).sync();
    const copy = JSON.parse(fs.readFileSync(path.join(directory, "grants", fs.readdirSync(path.join(directory, "grants")).find((name) => name.startsWith(`${B}-`))!), "utf8")) as { payload: { expiry: number } };
    expect(copy.payload.expiry).toBe(payload.expiry);
    // A record that has already expired is not copied at all.
    clock += 120_000;
    const late = mirrorFor(b, B);
    expect(late.sync()).toBe(0);
  });

  it("never signs a copy that lasts longer than a grant may, and lists only records that verify", () => {
    const b = host(B);
    const long = b.issue("fast", "all", "on", "both", clock + 10 * GRANT_TTL_MS);
    expect(long.expiry).toBe(clock + GRANT_TTL_MS);
    expect(relay(B).verified().map((record) => record.kind)).toEqual(["fast"]);
    clock += GRANT_TTL_MS + 1;
    expect(relay(B).verified()).toEqual([]);
  });

  it("copies a stricter choice too: a revoke in one window ends the copies in the other", () => {
    const a = host(A), b = host(B);
    const mirrorB = mirrorFor(b, B);
    clock += 5; a.issue("fast", "all", "on"); mirrorB.sync();
    expect(relay(B).refresh().fast).toBe(true);
    clock += 5; a.revoke("fast");
    expect(mirrorB.sync()).toBe(1);
    expect(relay(B).refresh().fast).toBe(false);
  });

  it("does not copy a grant that its own window already revoked", () => {
    const a = host(A), b = host(B);
    clock += 5; a.issue("approval", "claude", "bypassPermissions");
    clock += 5; a.revoke("approval");
    expect(mirrorFor(b, B).sync()).toBe(1); // only the revoke
    expect(relay(B).refresh().claude).toBeUndefined();
  });

  it("keeps a value a person chose later in this window over an older record from the other", () => {
    const a = host(A), b = host(B);
    const mirrorB = mirrorFor(b, B);
    clock += 5; a.issue("approval", "claude", "auto");
    clock += 5; mirrorB.noteLocal(b.issue("approval", "claude", "bypassPermissions"), true);
    expect(mirrorB.sync()).toBe(0);
    expect(relay(B).refresh().claude).toBe("bypassPermissions");
  });

  it("ignores a window that is not running, a record signed by another key, and its own records", () => {
    const a = host(A), b = host(B);
    a.issue("fast", "all", "on");
    alive.delete(A);
    expect(mirrorFor(b, B).sync()).toBe(0);
    alive.add(A);
    // A forged record in A's name: valid shape, signed with a key that is not the one A published.
    const forger = generateKeyPairSync("ed25519");
    const payload = { v: 1 as const, kind: "approval" as const, provider: "claude" as const, scope: "both" as const, value: "bypassPermissions", direction: "looser" as const, epoch: clock + 99, nonce: "00000000-0000-4000-8000-000000000001", issuedAt: clock, expiry: clock + 60_000, keyId: publicKeyId(forger.publicKey.export({ type: "spki", format: "pem" }).toString()) };
    const text = JSON.stringify([payload.v, payload.kind, payload.provider, payload.scope, payload.value, payload.direction, payload.epoch, payload.nonce, payload.issuedAt, payload.expiry, payload.keyId]);
    fs.writeFileSync(path.join(directory, "grants", `${A}-${payload.nonce}.json`), JSON.stringify({ payload, signature: sign(null, Buffer.from(text), forger.privateKey).toString("base64") }));
    const mirrorB = mirrorFor(b, B);
    mirrorB.sync();
    expect(relay(B).refresh().claude).toBeUndefined();
    // The only thing copied is A's real Fast grant.
    expect(relay(B).refresh().fast).toBe(true);
  });
});

describe("the live control of each window", () => {
  it("carries a person's confirmation to the other window within a second, and a stricter choice too", async () => {
    // Two windows of one user share the hub; the other one only has to be a running process.
    const { createLiveControl, MIRROR_INTERVAL_MS } = await import("../src/liveEffort");
    const hub = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-hub-two-"));
    const one = createLiveControl(hub, process.pid), other = createLiveControl(hub, process.ppid);
    try {
      const shared = path.join(hub, "live-effort", "control");
      const reader = (pid: number): GrantReader => new GrantReader(shared, pid);
      one.issue([{ kind: "fast", provider: "all", value: "on" }]);
      expect(reader(process.ppid).refresh().fast).toBe(false);
      await new Promise((resolve) => setTimeout(resolve, MIRROR_INTERVAL_MS * 3));
      expect(reader(process.ppid).refresh().fast).toBe(true);
      one.revoke("fast");
      await new Promise((resolve) => setTimeout(resolve, MIRROR_INTERVAL_MS * 3));
      expect(reader(process.ppid).refresh().fast).toBe(false);
    } finally { one.dispose(); other.dispose(); fs.rmSync(hub, { recursive: true, force: true }); }
  });
});

describe("more picked chats than a grant can name", () => {
  it("skips the copy instead of cutting the list", () => {
    const a = host(A), b = host(B);
    const chats = Array.from({ length: 64 }, (_, index) => `chat-${index}`);
    a.issue("approval", "codex", "never|danger-full-access", "both", undefined, clock, chats);
    const mirror = new GrantMirror(directory, b, B, now, (other) => alive.has(other), undefined, () => ["one-more"]);
    expect(mirror.sync()).toBe(0);
    expect(relay(B).refresh().codex).toBeUndefined();
  });
});
