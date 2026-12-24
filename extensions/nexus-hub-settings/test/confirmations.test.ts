import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CONFIRMATIONS_KEY, parseConfirmed, type SecretStore } from "../src/confirmations";
import { GRANT_TTL_MS, GrantAuthority, GrantMirror, GrantReader, controlDirectory } from "../src/grants";
import { createLiveControl, type LiveControl } from "../src/liveEffort";
import { APPROVAL_TARGETS_FILE } from "../src/liveEffortProxy";

// One confirmation is enough: it is signed again by every later window until the value changes.
const PID = process.pid;
type Listener = (event: { key: string }) => unknown;
const secrets = (): SecretStore & { data: Map<string, string> } => {
  const data = new Map<string, string>(), listeners: Listener[] = [];
  const changed = (key: string): void => { for (const listener of listeners) { listener({ key }); } };
  return {
    data,
    get: async (key) => data.get(key),
    store: async (key, value) => { data.set(key, value); changed(key); },
    delete: async (key) => { data.delete(key); changed(key); },
    onDidChange: (listener) => { listeners.push(listener); return { dispose: () => undefined }; },
  };
};

describe("kept confirmations", () => {
  let hub: string, store: ReturnType<typeof secrets>, open: LiveControl[];
  const window = (): LiveControl => { const control = createLiveControl(hub, PID, store); open.push(control); return control; };
  const granted = () => new GrantReader(controlDirectory(path.join(hub, "live-effort")), PID).refresh();
  const settle = async (): Promise<void> => { await vi.advanceTimersByTimeAsync(10); };
  const full = [{ kind: "approval" as const, provider: "codex" as const, value: "never|danger-full-access" }];
  beforeEach(() => { vi.useFakeTimers(); hub = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-confirm-")); store = secrets(); open = []; });
  afterEach(() => { for (const control of open) { control.dispose(); } vi.useRealTimers(); fs.rmSync(hub, { recursive: true, force: true }); });

  it("signs a confirmed value again after a window reload", async () => {
    const first = window();
    first.issue(full, "full-auto"); await settle();
    first.dispose();
    expect(granted().codex).toBeUndefined();
    const next = window(); await settle();
    expect(granted().codex).toBeUndefined(); // nothing is signed before the engine was read
    next.keep!({ approval: "full-auto" }); await settle();
    expect(granted().codex).toBe("never|danger-full-access");
  });

  it("renews the grant so a relay that starts after its lifetime still finds it", async () => {
    window().issue(full, "full-auto"); await settle();
    await vi.advanceTimersByTimeAsync(GRANT_TTL_MS * 3);
    expect(granted().codex).toBe("never|danger-full-access");
  });

  it("forgets it when a stricter value is chosen, and when the panel holds another value", async () => {
    const control = window();
    control.issue(full, "full-auto"); await settle();
    control.revoke("approval"); await settle();
    expect(store.data.has(CONFIRMATIONS_KEY)).toBe(false);
    control.issue(full, "full-auto"); await settle();
    control.keep!({ approval: "full-auto" }); await settle();
    expect(granted().codex).toBe("never|danger-full-access");
    control.keep!({ approval: "manual" }); await settle();
    expect(store.data.has(CONFIRMATIONS_KEY)).toBe(false);
    expect(granted().codex).toBeUndefined();
  });

  it("signs nothing without a confirmation, whatever the files under the hub say", async () => {
    fs.writeFileSync(path.join(hub, APPROVAL_TARGETS_FILE), JSON.stringify({ revision: "x", codex: { approvalPolicy: "never", sandbox: "danger-full-access" } }));
    window(); await settle();
    await vi.advanceTimersByTimeAsync(GRANT_TTL_MS);
    expect(granted()).toMatchObject({ fast: false, claude: undefined, codex: undefined });
  });

  it("keeps a confirmation made after another window's older revoke", async () => {
    const other = new GrantAuthority(controlDirectory(path.join(hub, "live-effort")), process.ppid);
    other.start();
    other.revoke("approval");
    await vi.advanceTimersByTimeAsync(1000);
    window().issue(full, "full-auto"); await settle();
    await vi.advanceTimersByTimeAsync(2000); // the mirror copies the older revoke into this window
    expect(store.data.has(CONFIRMATIONS_KEY)).toBe(true);
    expect(granted().codex).toBe("never|danger-full-access");
    other.stop();
  });

  it("takes a renewal again after the relay itself applied a stricter panel value", async () => {
    window().issue(full, "full-auto"); await settle();
    const reader = new GrantReader(controlDirectory(path.join(hub, "live-effort")), PID);
    reader.refresh(); reader.forgetApproval("codex");
    await vi.advanceTimersByTimeAsync(GRANT_TTL_MS);
    expect(reader.refresh().codex).toBe("never|danger-full-access");
  });

  it("lets a stricter choice made later in this window win over another window's renewal of an older one", async () => {
    const directory = controlDirectory(path.join(hub, "live-effort"));
    const other = new GrantAuthority(directory, process.ppid);
    other.start();
    const own = new GrantAuthority(directory, PID); own.start();
    const mirror = new GrantMirror(directory, own, PID);
    const first = other.issue("approval", "codex", "never|danger-full-access");
    await vi.advanceTimersByTimeAsync(1000);
    mirror.noteLocal(own.revoke("approval"), true);
    await vi.advanceTimersByTimeAsync(1000);
    other.issue("approval", "codex", "never|danger-full-access", "both", undefined, first.epoch); // signed again, later
    mirror.sync();
    expect(granted().codex).toBeUndefined();
    other.stop(); own.stop();
  });

  it("does not cancel a new confirmation when another window's store still holds the older one", async () => {
    const stale = secrets();
    const first = window();
    first.issue([{ kind: "approval", provider: "codex", value: "on-request|workspace-write" }], "manual"); await settle();
    stale.data.set(CONFIRMATIONS_KEY, store.data.get(CONFIRMATIONS_KEY)!);
    const second = createLiveControl(hub, process.ppid, stale); open.push(second); await settle();
    await vi.advanceTimersByTimeAsync(1000);
    first.issue(full, "full-auto"); await settle();
    await vi.advanceTimersByTimeAsync(1000);
    second.keep!({ approval: "full-auto" }); // it has read the new settings before the store reached it
    await vi.advanceTimersByTimeAsync(2000);
    expect(granted().codex).toBe("never|danger-full-access");
    expect(store.data.get(CONFIRMATIONS_KEY)).toContain("full-auto");
  });

  it("ignores a settings read that began before the confirmation", async () => {
    const control = window(), readAt = Date.now();
    await vi.advanceTimersByTimeAsync(1000);
    control.issue(full, "full-auto"); await settle();
    control.keep!({ approval: "manual", readAt }); await settle();
    expect(granted().codex).toBe("never|danger-full-access");
    expect(store.data.has(CONFIRMATIONS_KEY)).toBe(true);
  });

  it("reads only well-formed records", () => {
    expect(parseConfirmed("not json")).toEqual([]);
    expect(parseConfirmed(JSON.stringify([{ kind: "fast", provider: "all", value: "off", choice: "on", at: 1 }, { kind: "revoke", provider: "all", value: "x", choice: "y" }]))).toEqual([]);
  });
});

describe("secret storage that cannot be read", () => {
  let hub: string, open: LiveControl[];
  beforeEach(() => { vi.useFakeTimers(); hub = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-unread-")); open = []; });
  afterEach(() => { for (const control of open) { control.dispose(); } vi.useRealTimers(); fs.rmSync(hub, { recursive: true, force: true }); });

  it("still mirrors another window's confirmation without the picked chats, and reads again later", async () => {
    const data = secrets(); let broken = true;
    const store: SecretStore = { get: async (key) => { if (broken) { throw new Error("locked"); } return data.get(key); }, store: data.store, delete: data.delete };
    fs.mkdirSync(path.join(hub, "live-effort", "picks"), { recursive: true });
    fs.writeFileSync(path.join(hub, "live-effort", "picks", "codex-approval-thread-a.json"), JSON.stringify({ at: Date.now() + 5 }));
    const control = createLiveControl(hub, PID, store); open.push(control);
    const other = new GrantAuthority(controlDirectory(path.join(hub, "live-effort")), process.ppid); other.start();
    other.issue("approval", "codex", "never|danger-full-access");
    await vi.advanceTimersByTimeAsync(1000);
    const reader = new GrantReader(controlDirectory(path.join(hub, "live-effort")), PID);
    expect(reader.refresh()).toMatchObject({ codex: "never|danger-full-access", except: { codex: ["thread-a"] } });
    other.stop();
    await data.store(CONFIRMATIONS_KEY, JSON.stringify([{ kind: "fast", provider: "all", value: "on", choice: "on", at: Date.now() }]));
    control.keep!({ fast: "on" });
    broken = false;
    await vi.advanceTimersByTimeAsync(61_000);
    expect(new GrantReader(controlDirectory(path.join(hub, "live-effort")), PID).refresh().fast).toBe(true);
  });
});
