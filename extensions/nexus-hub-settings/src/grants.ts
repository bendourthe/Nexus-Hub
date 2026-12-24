import { createHash, createPublicKey, generateKeyPairSync, randomUUID, sign as signBytes, verify as verifyBytes, type KeyObject } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";

/**
 * Signed grants (v4.16.8). A person's confirmation in the extension host becomes a short signed record that the relay
 * can verify but not create. The private key exists only in the memory of the extension host that signs; the relay
 * reads only the public key. Nothing here imports the editor API: the relay runs outside the editor and loads this
 * file from its own runtime folder.
 *
 * What a grant is: permission to apply ONE looser value (Fast on, or one approval mode for one provider) to the open
 * and new sessions of the window that signed it, until it expires or a later revoke. A stricter value and Fast off
 * need no grant. Whoever can write the public-key file can substitute a key and sign grants; that residual risk is
 * recorded in `docs/decisions/proposed/policy/2026-12-18-live-relay-for-fast-and-approvals.md`.
 */

export type GrantKind = "fast" | "approval";
export type GrantProvider = "claude" | "codex" | "all";
export type GrantScope = "open" | "new" | "both";
export const GRANT_TTL_MS = 15 * 60_000;
export const REVOKE_TTL_MS = 24 * 60 * 60_000;
export const CONTROL_FOLDER = "control";
/** A record dated further ahead than this is refused: it would otherwise outrank every later choice and revoke. */
export const MAX_CLOCK_AHEAD_MS = 60_000;
/** A chat id as the vendors write it (a UUID); at most this many chats can be left out of one confirmation. */
export const CHAT_ID = /^[A-Za-z0-9-]{1,40}$/;
export const MAX_EXCEPT = 64;
export const isChatList = (value: unknown): value is string[] => Array.isArray(value) && value.length <= MAX_EXCEPT && value.every((id) => typeof id === "string" && CHAT_ID.test(id));
const MAX_FILE_BYTES = 4096;
const MAX_FILES = 64;

/** The signed fields, in the one order the signature covers. */
export interface GrantPayload {
  v: 1;
  kind: GrantKind | "revoke";
  provider: GrantProvider;
  scope: GrantScope;
  /** `on` for Fast; a Claude permission mode; or `<approvalPolicy>|<sandbox>|<reviewer>` for Codex. Empty for a revoke. */
  value: string;
  direction: "looser" | "revoke";
  /** Rises with every record the host signs; a revoke ends every grant with a lower or equal epoch. */
  epoch: number;
  nonce: string;
  issuedAt: number;
  expiry: number;
  keyId: string;
  /** Chats this grant does not reach: a person picked something in them after confirming. Signed, so it cannot be edited out. */
  except?: string[];
}
export interface GrantRecord { payload: GrantPayload; signature: string }
interface KeyFile { v: 1; pid: number; keyId: string; publicKey: string; startedAt: number }

const canonical = (p: GrantPayload): string => JSON.stringify([p.v, p.kind, p.provider, p.scope, p.value, p.direction, p.epoch, p.nonce, p.issuedAt, p.expiry, p.keyId, ...(p.except?.length ? [p.except] : [])]);
const idOf = (publicPem: string): string => createHash("sha256").update(publicPem).digest("hex").slice(0, 24);
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const keyFileName = (pid: number): string => `key-${pid}.json`;
export const controlDirectory = (liveEffortDirectory: string): string => path.join(liveEffortDirectory, CONTROL_FOLDER);

/**
 * A small regular file, read through one open descriptor: the size and kind are checked on the descriptor that is read,
 * so a swap between the check and the read cannot hand back another file, and a link as the last path part is refused.
 */
function readSmall(file: string): unknown {
  let descriptor: number | undefined;
  try {
    // Open first (non-blocking, so a FIFO cannot hang the read), then check the descriptor and the path name it was opened by.
    descriptor = fs.openSync(file, fs.constants.O_RDONLY | (fs.constants.O_NONBLOCK ?? 0));
    const opened = fs.fstatSync(descriptor);
    const named = fs.lstatSync(file);
    // A link as the last path part, a swapped file, or a second hard link would let another path stand in for the record.
    if (!named.isFile() || !opened.isFile() || opened.nlink > 1 || opened.size > MAX_FILE_BYTES || (named.ino !== 0 && opened.ino !== 0 && named.ino !== opened.ino)) { return undefined; }
    const buffer = Buffer.alloc(opened.size);
    let read = 0;
    while (read < buffer.length) { const count = fs.readSync(descriptor, buffer, read, buffer.length - read, read); if (count <= 0) { break; } read += count; }
    return JSON.parse(buffer.subarray(0, read).toString("utf8"));
  } catch { return undefined; } finally { if (descriptor !== undefined) { try { fs.closeSync(descriptor); } catch { /* Already closed. */ } } }
}
function writeAtomic(file: string, content: string): void {
  const temporary = `${file}.${randomUUID()}.tmp`;
  try { fs.writeFileSync(temporary, content, { flag: "wx", mode: 0o600 }); fs.renameSync(temporary, file); }
  finally { try { fs.unlinkSync(temporary); } catch { /* The atomic move consumed it. */ } }
}

/**
 * The extension host side. Holds the private key in memory only; `start` publishes the public key, `issue` signs a
 * grant, `revoke` ends every grant issued so far, `stop` removes the key and the records.
 */
export class GrantAuthority {
  private readonly privateKey: KeyObject;
  private readonly publicPem: string;
  private readonly keyId: string;
  private epoch = 0;
  /**
   * The epoch of a new record: the time of the choice it carries, and later than this window's last one. A last one that
   * now lies in the future (the clock was set back) is forgotten, or every later record would be refused.
   */
  private nextEpoch(): number {
    if (this.epoch > this.now() + MAX_CLOCK_AHEAD_MS) { this.epoch = 0; }
    this.epoch = Math.max(this.epoch + 1, this.now());
    return this.epoch;
  }

  constructor(private readonly directory: string, private readonly pid: number = process.pid, private readonly now: () => number = Date.now) {
    const pair = generateKeyPairSync("ed25519");
    this.privateKey = pair.privateKey;
    this.publicPem = pair.publicKey.export({ type: "spki", format: "pem" }).toString();
    this.keyId = idOf(this.publicPem);
  }
  get id(): string { return this.keyId; }
  /** Publish the public key and remove records left by an earlier run of this window. */
  start(): void {
    fs.mkdirSync(path.join(this.directory, "grants"), { recursive: true });
    this.purge();
    const body: KeyFile = { v: 1, pid: this.pid, keyId: this.keyId, publicKey: this.publicPem, startedAt: this.now() };
    writeAtomic(path.join(this.directory, keyFileName(this.pid)), JSON.stringify(body));
  }
  private record(kind: GrantPayload["kind"], provider: GrantProvider, value: string, scope: GrantScope, ttl: number, expiry?: number, chosenAt?: number, except: readonly string[] = []): GrantRecord {
    const issuedAt = this.now();
    const payload: GrantPayload = { v: 1, kind, provider, scope, value, direction: kind === "revoke" ? "revoke" : "looser", epoch: chosenAt ?? this.nextEpoch(), nonce: randomUUID(), issuedAt, expiry: expiry ?? issuedAt + ttl, keyId: this.keyId, ...(except.length ? { except: [...except] } : {}) };
    const signature = signBytes(null, Buffer.from(canonical(payload)), this.privateKey).toString("base64");
    return { payload, signature };
  }
  /**
   * Sign one grant after a person confirmed it. Never call this from a path that has not shown the confirmation.
   * `expiry` is for a grant another window of this user already signed after its own confirmation (see `GrantMirror`):
   * it can only shorten the grant, never extend it past the original.
   * `chosenAt` is for signing a choice made earlier again (a kept confirmation, a mirrored copy): the record keeps the
   * epoch of that choice, so a revoke or a pick made after it still wins.
   */
  issue(kind: GrantKind, provider: GrantProvider, value: string, scope: GrantScope = "both", expiry?: number, chosenAt?: number, except: readonly string[] = []): GrantPayload {
    this.purge();
    const record = this.record(kind, provider, value, scope, GRANT_TTL_MS, expiry === undefined ? undefined : Math.min(expiry, this.now() + GRANT_TTL_MS), chosenAt, except);
    const name = `${this.pid}-${record.payload.nonce}.json`;
    writeAtomic(path.join(this.directory, "grants", name), JSON.stringify(record));
    // Signing an earlier choice again replaces its older copies, which may leave out fewer chats.
    if (chosenAt !== undefined) { this.dropCopies(name, record.payload); }
    return record.payload;
  }
  private dropCopies(keep: string, latest: GrantPayload): void {
    const folder = path.join(this.directory, "grants");
    let names: string[] = [];
    try { names = fs.readdirSync(folder); } catch { return; }
    for (const name of names) {
      if (name === keep || !name.startsWith(`${this.pid}-`)) { continue; }
      const data = readSmall(path.join(folder, name));
      const payload = object(data) && object(data.payload) ? data.payload : undefined;
      if (payload?.kind === latest.kind && payload.provider === latest.provider && payload.value === latest.value && payload.epoch === latest.epoch) { try { fs.unlinkSync(path.join(folder, name)); } catch { /* Already removed. */ } }
    }
  }
  /** End every grant of one kind signed so far (the `value` of the record). Written when a stricter value is chosen. */
  revoke(kind: GrantKind, expiry?: number, chosenAt?: number): GrantPayload {
    const record = this.record("revoke", "all", kind, "both", REVOKE_TTL_MS, expiry === undefined ? undefined : Math.min(expiry, this.now() + REVOKE_TTL_MS), chosenAt);
    writeAtomic(path.join(this.directory, "grants", `${this.pid}-revoke-${record.payload.nonce}.json`), JSON.stringify(record));
    this.purge(kind, record.payload.epoch);
    return record.payload;
  }
  /**
   * Remove this window's expired records. After a revoke, also remove the grants of that kind (the revoke ends them)
   * and older revokes of that kind, so the newest revoke of each kind stays for a relay that starts late.
   */
  private purge(afterRevoke?: GrantKind, before = Infinity): void {
    const folder = path.join(this.directory, "grants");
    let names: string[] = [];
    try { names = fs.readdirSync(folder); } catch { return; }
    const revokes: { name: string; epoch: number }[] = [];
    for (const name of names) {
      if (!name.startsWith(`${this.pid}-`)) { continue; }
      // A folder or a link where a record should be is removed whole; a record is read through one descriptor.
      try { if (!fs.lstatSync(path.join(folder, name)).isFile()) { fs.rmSync(path.join(folder, name), { recursive: true, force: true }); continue; } } catch { continue; }
      const data = readSmall(path.join(folder, name));
      const payload = object(data) && object(data.payload) ? data.payload : undefined;
      const expired = typeof payload?.expiry !== "number" || payload.expiry <= this.now();
      // A record dated in the future comes from before the clock was set back: a revoke ends it, and it ranks last.
      const future = typeof payload?.epoch === "number" && payload.epoch > this.now() + MAX_CLOCK_AHEAD_MS;
      if (payload?.kind === "revoke" && !expired) { if (payload.value === afterRevoke) { revokes.push({ name, epoch: typeof payload.epoch === "number" && !future ? payload.epoch : 0 }); } continue; }
      if (expired || (afterRevoke !== undefined && payload?.kind === afterRevoke && (future || !(typeof payload.epoch === "number" && payload.epoch > before)))) { try { fs.unlinkSync(path.join(folder, name)); } catch { /* Already removed. */ } }
    }
    revokes.sort((a, b) => b.epoch - a.epoch);
    for (const old of revokes.slice(1)) { try { fs.unlinkSync(path.join(folder, old.name)); } catch { /* Already removed. */ } }
  }
  stop(): void {
    try { fs.unlinkSync(path.join(this.directory, keyFileName(this.pid))); } catch { /* Not published. */ }
    const folder = path.join(this.directory, "grants");
    try { for (const name of fs.readdirSync(folder)) { if (name.startsWith(`${this.pid}-`)) { try { fs.unlinkSync(path.join(folder, name)); } catch { /* Already removed. */ } } } } catch { /* No folder. */ }
  }
}

/** What the relay may rely on right now. Held in memory only. */
export interface Granted { fast: boolean; claude?: string; codex?: string; epoch: number; except: GrantedExcept; since: GrantedSince }
/** When the person made each held choice: a pick in a chat made before it is taken over by it. */
export interface GrantedSince { fast?: number; claude?: number; codex?: number }
/** The chats each granted value does not reach. */
export interface GrantedExcept { fast: string[]; claude: string[]; codex: string[] }
interface Held { epoch: number; except: Set<string> }

/** Why the last read refused something; shown in the panel so a refusal is never silent. */
export interface GrantRefusal { reason: string }

/**
 * The relay side. Reads the window's public key at every refresh (a window restart re-keys without reopening chats,
 * see `channel-design.md`), verifies each record's signature, expiry, key id and nonce, and keeps an accepted looser
 * value in memory until a revoke, the process ends, or the relay applies a stricter value itself.
 */
export class GrantReader {
  private readonly used = new Set<string>();
  private readonly revokedUpTo: Record<GrantKind, number> = { fast: 0, approval: 0 };
  private fast: Held | undefined;
  private readonly approvals = new Map<"claude" | "codex", Held & { value: string }>();
  private lastRefusal: string | undefined;
  constructor(private readonly directory: string, private readonly clientPid: number, private readonly now: () => number = Date.now) {}

  private publicKey(): { key: KeyObject; id: string } | undefined {
    if (!Number.isInteger(this.clientPid) || this.clientPid <= 0) { return undefined; }
    const data = readSmall(path.join(this.directory, keyFileName(this.clientPid)));
    if (!object(data) || data.v !== 1 || data.pid !== this.clientPid || typeof data.publicKey !== "string" || data.publicKey.length > 1000) { return undefined; }
    try {
      const key = createPublicKey(data.publicKey);
      if (key.asymmetricKeyType !== "ed25519") { return undefined; }
      return { key, id: idOf(data.publicKey) };
    } catch { return undefined; }
  }
  private check(data: unknown, key: { key: KeyObject; id: string }): GrantPayload | undefined {
    if (!object(data) || !object(data.payload) || typeof data.signature !== "string" || data.signature.length > 200) { return undefined; }
    const p = data.payload;
    const text = (name: string, max = 200): string | undefined => typeof p[name] === "string" && (p[name] as string).length <= max ? p[name] as string : undefined;
    const number = (name: string): number | undefined => typeof p[name] === "number" && Number.isFinite(p[name]) ? p[name] as number : undefined;
    const payload: Partial<GrantPayload> = { v: p.v as 1, kind: text("kind") as GrantPayload["kind"], provider: text("provider") as GrantProvider, scope: text("scope") as GrantScope, value: text("value"), direction: text("direction") as GrantPayload["direction"], epoch: number("epoch"), nonce: text("nonce", 64), issuedAt: number("issuedAt"), expiry: number("expiry"), keyId: text("keyId", 64) };
    if (payload.v !== 1 || !["fast", "approval", "revoke"].includes(payload.kind ?? "") || !["claude", "codex", "all"].includes(payload.provider ?? "") || !["open", "new", "both"].includes(payload.scope ?? "") || payload.value === undefined || !["looser", "revoke"].includes(payload.direction ?? "") || payload.epoch === undefined || !payload.nonce || payload.issuedAt === undefined || payload.expiry === undefined || !payload.keyId) { this.lastRefusal = "a record has the wrong shape"; return undefined; }
    const full = payload as GrantPayload;
    if (p.except !== undefined) {
      if (!isChatList(p.except)) { this.lastRefusal = "a record has the wrong shape"; return undefined; }
      full.except = p.except;
    }
    // A revoke only restricts, so a validly signed one is taken whatever its date.
    if (full.kind !== "revoke" && full.epoch > this.now() + MAX_CLOCK_AHEAD_MS) { this.lastRefusal = "a record is dated in the future"; return undefined; }
    if (full.keyId !== key.id) { this.lastRefusal = "a record was signed with another key"; return undefined; }
    let valid = false;
    try { valid = verifyBytes(null, Buffer.from(canonical(full)), key.key, Buffer.from(data.signature, "base64")); } catch { valid = false; }
    if (!valid) { this.lastRefusal = "a record has a signature that does not verify"; return undefined; }
    if (full.expiry <= this.now()) { this.lastRefusal = "a record has expired"; return undefined; }
    if (full.expiry - full.issuedAt > REVOKE_TTL_MS) { this.lastRefusal = "a record lasts longer than any record may"; return undefined; }
    if ((full.kind === "revoke") !== (full.direction === "revoke") || (full.kind === "revoke" && full.provider !== "all")) { this.lastRefusal = "a record's kind and direction disagree"; return undefined; }
    return full;
  }

  /** The signed records of this window that verify now, oldest first. Nothing is remembered between calls. */
  verified(): GrantPayload[] {
    const key = this.publicKey();
    if (!key) { return []; }
    return this.readRecords(key).sort((a, b) => a.epoch - b.epoch);
  }
  private readRecords(key: { key: KeyObject; id: string }): GrantPayload[] {
    let names: string[] = [];
    // Revokes are listed first and capped on their own, so junk files named like grants cannot push a revoke out of view.
    try {
      // Only the two names the host writes count, so junk entries (and folders) cannot use up the caps.
      const shape = new RegExp(`^${this.clientPid}-(revoke-)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\\.json$`);
      const own = fs.readdirSync(path.join(this.directory, "grants")).filter((name) => shape.test(name));
      names = [...own.filter((name) => name.includes("-revoke-")).slice(0, 16), ...own.filter((name) => !name.includes("-revoke-")).slice(0, MAX_FILES)];
    } catch { names = []; }
    const records: GrantPayload[] = [];
    for (const name of names) {
      const payload = this.check(readSmall(path.join(this.directory, "grants", name)), key);
      if (payload) { records.push(payload); }
    }
    return records;
  }

  /** Read every record once. Returns what is granted now. */
  refresh(): Granted {
    const key = this.publicKey();
    if (!key) { this.clear(); return this.granted(); }
    const records = this.readRecords(key);
    records.sort((a, b) => a.epoch - b.epoch);
    // After the clock is set back, what is dated in the future no longer stands: a held value is dropped, and an earlier
    // revoke stops refusing new clicks (the records it ended are remembered by their nonce).
    const limit = this.now() + MAX_CLOCK_AHEAD_MS;
    if ((this.fast?.epoch ?? 0) > limit) { this.fast = undefined; }
    for (const [provider, held] of this.approvals) { if (held.epoch > limit) { this.approvals.delete(provider); } }
    for (const kind of ["fast", "approval"] as const) { if (this.revokedUpTo[kind] > limit) { this.revokedUpTo[kind] = 0; } }
    for (const payload of records) {
      if (payload.kind !== "revoke" || (payload.value !== "fast" && payload.value !== "approval")) { continue; }
      let upTo = payload.epoch;
      if (upTo > limit) {
        if (this.used.has(payload.nonce)) { continue; }
        this.used.add(payload.nonce);
        if (payload.value === "fast") { this.fast = undefined; } else { this.approvals.clear(); }
        upTo = this.now() - MAX_CLOCK_AHEAD_MS;
      }
      this.revokedUpTo[payload.value] = Math.max(this.revokedUpTo[payload.value], upTo);
    }
    for (const payload of records) {
      if (payload.kind === "revoke" || this.used.has(payload.nonce)) { continue; }
      this.used.add(payload.nonce);
      if (payload.epoch <= this.revokedUpTo[payload.kind]) { this.lastRefusal = "a record was revoked"; continue; }
      // Two records of one choice (a window's own and a copy of another window's) leave out every chat either names.
      const except = (held: Held | undefined): Set<string> => new Set([...(held?.epoch === payload.epoch ? held.except : []), ...(payload.except ?? [])]);
      if (payload.kind === "fast" && payload.value === "on" && payload.epoch >= (this.fast?.epoch ?? 0)) { this.fast = { epoch: payload.epoch, except: except(this.fast) }; }
      if (payload.kind === "approval" && (payload.provider === "claude" || payload.provider === "codex") && payload.epoch >= (this.approvals.get(payload.provider)?.epoch ?? 0)) { this.approvals.set(payload.provider, { value: payload.value, epoch: payload.epoch, except: except(this.approvals.get(payload.provider)) }); }
    }
    this.dropRevoked();
    return this.granted();
  }
  private dropRevoked(): void {
    if (this.fast && this.fast.epoch <= this.revokedUpTo.fast) { this.fast = undefined; }
    for (const [provider, held] of this.approvals) { if (held.epoch <= this.revokedUpTo.approval) { this.approvals.delete(provider); } }
  }
  private clear(): void { this.fast = undefined; this.approvals.clear(); }
  granted(): Granted {
    const except = { fast: [...this.fast?.except ?? []], claude: [...this.approvals.get("claude")?.except ?? []], codex: [...this.approvals.get("codex")?.except ?? []] };
    const since = { fast: this.fast?.epoch, claude: this.approvals.get("claude")?.epoch, codex: this.approvals.get("codex")?.epoch };
    return { fast: !!this.fast, claude: this.approvals.get("claude")?.value, codex: this.approvals.get("codex")?.value, epoch: Math.max(this.revokedUpTo.fast, this.revokedUpTo.approval), except, since };
  }
  /**
   * The relay applied a stricter panel value to everything it serves (Fast off, or its one Claude Code chat), so the
   * held looser value no longer applies. A pick inside one chat never comes here: the relay leaves only that chat out.
   */
  forgetFast(): void { this.fast = undefined; }
  forgetApproval(provider: "claude" | "codex"): void { this.approvals.delete(provider); }
  refusal(): string | undefined { return this.lastRefusal; }
}


const recordKey = (p: GrantPayload): string => `${p.kind}|${p.provider}|${p.value}|${p.expiry}|${p.except?.join(",") ?? ""}`;
const alivePid = (pid: number): boolean => { try { process.kill(pid, 0); return true; } catch (error) { return (error as NodeJS.ErrnoException).code === "EPERM"; } };

/**
 * One person, several windows (v4.16.11). A grant is signed by the window whose panel the person clicked in, and a
 * relay accepts only its own window's key, so a confirmed looser value would reach that window's chats alone. The
 * mirror lets every other window of the same user carry the same confirmation: it reads the signed records of the other
 * live windows (verified with each window's published public key, exactly as a relay verifies), and signs the same
 * value again with its OWN key for its own relays. Nothing is signed that no window signed after a person's click.
 *
 * What it keeps from the grant design: a copy never outlives its source (it takes the source's expiry), a stricter
 * choice in any window ends the copies (the source's revoke is mirrored), and a value a person chose later in this
 * window is never overridden by an older record from another one.
 * What it accepts: whoever can already write another window's key file and grants folder can sign for that window,
 * so such a process can now also reach the other windows. That is the residual risk the grant design already records
 * (the control folder is the trust boundary); it is not widened to a process that cannot write there.
 */
export class GrantMirror {
  private readonly held = new Set<string>();
  private readonly lastLocal: Record<GrantKind, number> = { fast: 0, approval: 0 };
  constructor(
    private readonly directory: string,
    private readonly authority: GrantAuthority,
    private readonly ownPid: number = process.pid,
    private readonly now: () => number = Date.now,
    private readonly alive: (pid: number) => boolean = alivePid,
    /** Another window chose a stricter value: a confirmation kept for this kind no longer stands. */
    private readonly onRevoke: (kind: GrantKind, chosenAt: number) => void = () => undefined,
    /** Chats this window knows to be left out of a choice another window's record carries without them. */
    private readonly exceptFor: (record: GrantPayload) => readonly string[] = () => [],
  ) {}
  /** A record this window signed after its own person's click (or a mirrored copy): never mirrored back. */
  noteLocal(payload: GrantPayload, byPerson: boolean): void {
    this.held.add(recordKey(payload));
    if (byPerson) { const kind: GrantKind | undefined = payload.kind === "revoke" ? (payload.value === "fast" || payload.value === "approval" ? payload.value : undefined) : payload.kind; if (kind) { this.lastLocal[kind] = Math.max(this.lastLocal[kind], payload.epoch); } }
  }
  /** Copy every new, valid record of the other live windows. Returns how many were signed here. */
  sync(): number {
    let names: string[] = [];
    try { names = fs.readdirSync(this.directory); } catch { return 0; }
    const records: GrantPayload[] = [];
    for (const name of names) {
      const match = /^key-(\d+)\.json$/.exec(name);
      const pid = match ? Number(match[1]) : 0;
      if (!pid || pid === this.ownPid || !this.alive(pid)) { continue; }
      const all = new GrantReader(this.directory, pid, this.now).verified();
      const revoked: Record<GrantKind, number> = { fast: 0, approval: 0 };
      const limit = this.now() + MAX_CLOCK_AHEAD_MS;
      for (const record of all) { if (record.kind === "revoke" && (record.value === "fast" || record.value === "approval")) { revoked[record.value] = Math.max(revoked[record.value], record.epoch > limit ? this.now() - MAX_CLOCK_AHEAD_MS : record.epoch); } }
      for (const record of all) { if (record.kind === "revoke" || record.epoch > revoked[record.kind]) { records.push(record); } }
    }
    records.sort((a, b) => a.issuedAt - b.issuedAt || a.epoch - b.epoch);
    let signed = 0;
    for (const record of records) {
      const key = recordKey(record);
      if (this.held.has(key) || record.expiry <= this.now()) { continue; }
      this.held.add(key);
      const kind = (record.kind === "revoke" ? record.value : record.kind) as GrantKind;
      if (kind !== "fast" && kind !== "approval") { continue; }
      // A choice made later in this window wins over an older record from another one.
      const limit = this.now() + MAX_CLOCK_AHEAD_MS;
      if (this.lastLocal[kind] > limit) { this.lastLocal[kind] = 0; }
      if (record.epoch < this.lastLocal[kind]) { continue; }
      const except = record.kind === "revoke" ? [] : [...new Set([...record.except ?? [], ...this.exceptFor(record)])];
      // F: a list cut to fit would loosen the chats cut off, so such a record is not copied.
      if (except.length > MAX_EXCEPT) { continue; }
      const copy = record.kind === "revoke" ? this.authority.revoke(kind, record.expiry, record.epoch > limit ? undefined : record.epoch) : this.authority.issue(record.kind, record.provider, record.value, record.scope, record.expiry, record.epoch, except);
      this.held.add(recordKey(copy));
      if (record.kind === "revoke") { this.onRevoke(kind, record.epoch); }
      signed++;
    }
    return signed;
  }
}

/** For tests: the key id of a PEM, so a record can be built by hand. */
export const publicKeyId = idOf;
