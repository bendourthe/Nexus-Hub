import { describe, expect, it, vi } from "vitest";
import { patchCodex, type CodexProfile } from "../src/vendorUiPatch";

/**
 * A stand-in rspack chunk with the shape of Codex 26.1204's model settings module: the module reads React, the
 * catalog and the store through its `require`, and the hook returns its setters from one memoized object. The
 * profile below is what `scripts/vendor_qualify.py` derives from this text (see test_vendor_qualify_rspack.py).
 */
const CHUNK = [
  'export const __webpack_modules__={a1B2(e,t,n){var r=n("x")},',
  'qNMI(e,t,n){var r=n("QosV"),d=n("zd8w"),F=n("j44z"),j=n("v9ZH"),J=n("an0a"),R=n("e85W");',
  "function ea(e){let s={};let{data:eb,isLoading:ex}=(0,F.Ym)(s);return eb}",
  "n.d(t,{},{aU:function(e,t){let n,ey=(0,r.c)(125),eC=void 0===e?null:e;",
  "let o={enabled:!0};let{draftSettings:eL,isNewThreadDraft:eM,updateDraftSettings:eT}=(0,R.iW)(o),eA=(0,d.use)(J.Kc),eF=(0,J.K5)(eC),eU=eF.hostId;",
  "let th=j.settings,tm=e=>e,eI=j.store,tC=j.setDefault,ty=j.write,t_=j.set,ef;",
  "return ey[117]!==tm||ey[118]!==eC?(ef={modelSettings:th,setDefaultModelAndReasoningEffort:tC,async setModelAndReasoningEffortForNextTurn(e,t){let n=tm(e);(0,j.OS)(eI,eC,n),await ty({model:n,reasoningEffort:t})},setModelAndReasoningEffort:t_},ey[117]=tm,ey[118]=eC,ey[124]=ef):ef=ey[124],ef}})}};",
].join("");
const ANCHOR = "return ey[117]!==tm||ey[118]!==eC?(ef={modelSettings:th,setDefaultModelAndReasoningEffort:tC,async setModelAndReasoningEffortForNextTurn(e,t){let n=tm(e);(0,j.OS)(eI,eC,n),await ty({model:n,reasoningEffort:t})},setModelAndReasoningEffort:t_}";
const CALLS = "nexusUseEffortBridge(th,t_,eU,eC);nexusUseDefaultsBridge(th,t_,eU,eC,async(nexusModel,nexusLevel,nexusOptions)=>{if(nexusOptions?.threadSettings&&Object.keys(nexusOptions.threadSettings).length)return false;const nexusResolved=tm(nexusModel);(0,j.OS)(eI,eC,nexusResolved);await ty({model:nexusResolved,reasoningEffort:nexusLevel})},eM);";
const PRELUDE = 'let nexusVscode;function nexusInitVscode(){nexusVscode??=n("QxyQ").F}function nexusUseModelCatalog(options){return(0,F.Ym)(options)}';
const PROFILE = {
  webview: { anchor: ANCHOR, calls: CALLS, hook: { react: "d", query: "nexusUseModelCatalog" }, tracker: { react: "d", init: "nexusInitVscode()", vscode: "nexusVscode" }, prelude: PRELUDE, head: "qNMI(e,t,n){" },
} as unknown as CodexProfile;

const SESSION = "12345678-1234-1234-1234-123456789abc";

function load(source: string, session: string | undefined, tiers?: { id: string }[]) {
  const listeners = new Set<(event: unknown) => void>();
  const window = { addEventListener: (_: string, cb: (event: unknown) => void) => listeners.add(cb) };
  const effects: (() => void)[] = [];
  const react = { use: () => null, useRef: (value: unknown) => ({ current: value }), useEffect: (run: () => void) => { effects.push(run); } };
  const store = {
    settings: { model: "m", reasoningEffort: "low", isLoading: false }, store: {}, setDefault: vi.fn(),
    write: vi.fn(async () => undefined), set: vi.fn(async () => true), OS: vi.fn(),
  };
  const vscode = { postMessage: vi.fn() };
  const catalogOptions: unknown[] = [];
  const catalog = { models: [{ model: "m", supportedReasoningEfforts: [{ reasoningEffort: "low" }, { reasoningEffort: "high" }], ...tiers ? { serviceTiers: tiers } : {} }] };
  const modules: Record<string, unknown> = {
    QosV: { c: (size: number) => new Array(size) }, zd8w: react, j44z: { Ym: (options: unknown) => { catalogOptions.push(options); return { data: catalog }; } }, v9ZH: store,
    an0a: { Kc: {}, K5: () => ({ hostId: "local" }) }, e85W: { iW: () => ({ draftSettings: {}, isNewThreadDraft: session === undefined, updateDraftSettings: () => undefined }) },
    QxyQ: { F: vscode }, x: {},
  };
  const require = Object.assign((id: string) => modules[id], { d: (target: object, _: object, values: object) => Object.assign(target, values) });
  const table = new Function("window", source.replace("export const __webpack_modules__=", "return "))(window);
  const exports: { aU?: (conversation?: string) => unknown } = {};
  table.qNMI({}, exports, require);
  exports.aU!(session);
  for (const run of effects) { run(); }
  const send = (data: unknown) => { for (const listener of listeners) { listener({ data, stopImmediatePropagation: () => undefined }); } };
  return { store, vscode, send, catalogOptions };
}

describe("rspack Codex webview", () => {
  it("places the bridge at the start of the hook's module and the calls before its return", () => {
    const patched = patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK);
    expect(patched.split(CALLS + ANCHOR).length - 1).toBe(1);
    expect(patched.split("qNMI(e,t,n){" + PRELUDE).length - 1).toBe(1);
    expect(patched.indexOf("function nexusUseEffortBridge(")).toBeLessThan(patched.indexOf('var r=n("QosV")'));
    expect(() => patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK.replace("qNMI(e,t,n){", "qNMJ(e,t,n){"))).toThrow("does not match");
  });

  it("never writes the startup preference into an open conversation, then applies a live change through the vendor's own setter", async () => {
    const { store, vscode, send, catalogOptions } = load(patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK), SESSION);
    expect(vscode.postMessage).toHaveBeenCalledWith({ type: "nexus-panel-session", id: SESSION });
    // The vendor's catalog is keyed by conversation too: the bridge reads the one the hook itself reads.
    expect(catalogOptions).toContainEqual({ hostId: "local", enabled: true, conversationId: SESSION });
    // The first message repeats the saved preference while Codex may still be reopening the conversation: no write.
    send({ type: "nexus-effort-v1", effort: "xhigh", revision: "r0" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(store.set).not.toHaveBeenCalled();
    // A change made afterwards in the panel applies live.
    send({ type: "nexus-effort-v1", effort: "xhigh", revision: "r1" });
    await vi.waitFor(() => expect(store.set).toHaveBeenCalledWith("m", "high", { persistAsDefault: false }));
  });

  it("applies a later default to the open conversation exactly as the vendor's next-turn method does", async () => {
    const { store, send } = load(patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK), SESSION);
    send({ type: "nexus-defaults-v2", effort: "high", effortRevision: "r1" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(store.write).not.toHaveBeenCalled();
    send({ type: "nexus-defaults-v2", effort: "high", effortRevision: "r2" });
    await vi.waitFor(() => expect(store.write).toHaveBeenCalledTimes(1));
    expect(store.OS).toHaveBeenCalledWith(store.store, SESSION, "m");
    expect(store.write).toHaveBeenCalledWith({ model: "m", reasoningEffort: "high" });
    expect(store.set).not.toHaveBeenCalled();
  });

  it("refuses a Fast change for an open conversation instead of sending thread settings the vendor no longer takes", async () => {
    const { store, send } = load(patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK), SESSION, [{ id: "priority" }]);
    send({ type: "nexus-defaults-v2", fastMode: false, fastRevision: "f0" });
    send({ type: "nexus-defaults-v2", fastMode: true, fastRevision: "f1" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(store.write).not.toHaveBeenCalled(); expect(store.OS).not.toHaveBeenCalled();
  });

  it("gives a new-thread draft the startup default through the main setter", async () => {
    const { store, send } = load(patchCodex(PROFILE, "webview/assets/async/1.abcdef.js", CHUNK), undefined);
    send({ type: "nexus-defaults-v2", effort: "high", effortRevision: "r3" });
    await vi.waitFor(() => expect(store.set).toHaveBeenCalledTimes(1));
    expect(store.set).toHaveBeenCalledWith("m", "high", { persistAsDefault: false });
    expect(store.write).not.toHaveBeenCalled();
  });
});
