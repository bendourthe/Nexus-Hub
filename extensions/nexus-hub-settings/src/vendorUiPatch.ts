import { CLAUDE_RECOVERY_NAMES_2_1_318, CODEX_RECOVERY_NAMES_26_1021, CODEX_TRACKER_NAMES_26_1021, CODEX_WEBVIEW_NAMES_26_1021, claudeRecoveryApi, codexRecoveryApi, codexSessionTracker, patchCodexRecovery, type ClaudeRecoveryNames, type CodexRecoveryNames, type CodexTrackerNames, type CodexWebviewNames } from "./vendorRecovery";
import { createHash } from "node:crypto";
import { catalogScope, startupBaseline, claudeFastAdopt, claudeFastApi, codexDefaultsApi, codexDefaultsHook } from "./vendorFastMode";
import { CURSOR_NAMES_3_29_9, CURSOR_WORKBENCH_HASH, CURSOR_WORKBENCH_PATH, CURSOR_WORKBENCH_VERSION, patchCursorWorkbench, type CursorNames } from "./cursorEffort";

export type UiVendor = "claude" | "codex" | "cursor";
export const uiHash = (value: string): string => createHash("sha256").update(value).digest("hex");
const levels = '["low","medium","high","xhigh","max","ultra"]';
const validate = `if(!${levels}.includes(e))throw Error("Invalid Nexus effort");`;

const claudeEffortApi = (comms: string): string => `return{nexusEffortBridgeVersion:2,async applyNexusEffort(e,revision=e){${validate}const level=e==="ultra"?"xhigh":e;let updated=0;this.nexusRevisions??=new WeakMap();for(const comm of ${comms}?.allComms??[]){const applied=comm.cachedClaudeSettings?.applied;if(this.nexusRevisions.get(comm)!==revision&&(applied?.effort!==level||Boolean(applied?.ultracode)!==(e==="ultra"))){for(const[id]of comm.channels){await comm.writeUserSettingsAndPush(id,{effortLevel:level,ultracode:e==="ultra"},true);updated++}}const actual=comm.cachedClaudeSettings?.applied;if(this.nexusRevisions.get(comm)!==revision&&comm.channels.size&&(actual?.effort!==level||Boolean(actual?.ultracode)!==(e==="ultra")))throw Error("Claude did not apply the requested effort");this.nexusRevisions.set(comm,revision);const config=await comm.config;if(config)comm.send({type:"request",channelId:"",requestId:"",request:{type:"update_state",state:{...comm.getCurrentState(),nexusEffort:{effort:e,revision}},config:{...config,nexusEffort:{effort:e,revision}}}})}return{updated}}}`;
// Claude deliberately seeds effort once. Adopt later verified host changes through its own signal owner.
export const claudeUiAdopt = (config: string): string => `const nexus=${config}?.nexusEffort;if(nexus&&${levels}.includes(nexus.effort)&&this.nexusEffortRevision!==nexus.revision){this.nexusEffortRevision=nexus.revision;this.adoptAppliedEffort({effort:nexus.effort==="ultra"?"xhigh":nexus.effort,ultracodeRequested:nexus.effort==="ultra"},{available:true})}`;
export const CLAUDE_UI_ADOPT = claudeUiAdopt("r");
const codexEffortApi = (host: string): string => `return{nexusEffortBridgeVersion:2,applyNexusEffort(e,revision=e){${validate}${host}.broadcastToAllViews({type:"nexus-effort-v1",effort:e,revision});return{queued:true}}}`;
const CODEX_ORIGINAL_PANEL = 'async createNewPanel(){let e=F1("/extension/panel/new"),r=Be.window.activeTextEditor?.viewColumn??Be.ViewColumn.Active;await Be.commands.executeCommand("vscode.openWith",e,t.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}';
export const CODEX_NEW_PANEL = CODEX_ORIGINAL_PANEL.replace('F1("/extension/panel/new")', 'F1("/extension/panel/new?nexus="+(0,w8e.randomUUID)())');

export const claudeUiApi = (comms: string, recovery: ClaudeRecoveryNames): string => claudeEffortApi(comms).replace("nexusEffortBridgeVersion:2", "nexusEffortBridgeVersion:3").replace("async applyNexusEffort(", claudeRecoveryApi(recovery) + "," + claudeFastApi(comms) + ",async applyNexusEffort(");
export const codexUiApi = (host: string, recovery: CodexRecoveryNames): string => codexEffortApi(host).replace("nexusEffortBridgeVersion:2", "nexusEffortBridgeVersion:3").replace("applyNexusEffort(", codexRecoveryApi(recovery) + "," + codexDefaultsApi(host) + ",applyNexusEffort(");
export const CLAUDE_UI_API = claudeUiApi("zre", CLAUDE_RECOVERY_NAMES_2_1_318);
export const CODEX_UI_API = codexUiApi("$e", CODEX_RECOVERY_NAMES_26_1021);

// This hook calls the same setter as the native effort picker. It does not synthesize server notifications.
export const codexUiHook = ({ react, query }: { react: string; query: string }, base = startupBaseline(query, "nexusEffortBaseline", "message.revision??message.effort")): string => `
${base.declare}const nexusEffortObservers=new Set();
window.addEventListener("message",event=>{
  const message=event.data;
  if(message?.type!=="nexus-effort-v1")return;
  event.stopImmediatePropagation();
  if(!${levels}.includes(message.effort))return;
  ${base.capture}for(const observer of nexusEffortObservers)observer(message.effort,message.revision??message.effort);
},true);
function nexusUseEffortBridge(settings,select,hostId,sessionId){
  const catalog=${query}({hostId,enabled:hostId==="local"&&!settings.isLoading${catalogScope(query)}}).data;
  const pending=${react}.useRef(null);
  ${react}.useEffect(()=>{
    const observer=(wanted,revision)=>{
      const key=revision;${base.skip("key")}
      if(pending.current?.key===key&&pending.current.done)return;
      if(hostId!=="local"||settings.isLoading)return;
      const supported=catalog?.models?.find(model=>model.model===settings.model)?.supportedReasoningEfforts?.map(level=>level.reasoningEffort);
      if(!supported)return;
      const levels=${levels};
      const mapped=levels.slice(0,levels.indexOf(wanted)+1).filter(level=>supported.includes(level)).at(-1)??levels.find(level=>supported.includes(level));
      if(!mapped||pending.current?.key===key)return;
      if(settings.reasoningEffort===mapped){pending.current={key,done:true};return;}
      pending.current={key,done:false};
      Promise.resolve().then(()=>select(settings.model,mapped,{persistAsDefault:false})).then(()=>{pending.current={key,done:true}}).catch(()=>{pending.current=null});
    };
    nexusEffortObservers.add(observer);
    return()=>nexusEffortObservers.delete(observer);
  },[settings.model,settings.reasoningEffort,settings.isLoading,select,hostId,catalog,sessionId]);
}
`;
export const CODEX_UI_HOOK = codexUiHook({ react: "Rt", query: "it" });

/** Minified names and anchors of one qualified Claude build. A new build is qualified by adding an entry, never by loosening a match. */
export interface ClaudeProfile {
  /** The host singleton that owns the connections (`allComms`). */
  comms: string;
  recovery: ClaudeRecoveryNames;
  /** The statement that ends the activation function, and the text that follows it; the API is returned between them. */
  host: { before: string; after: string };
  /** The three variables of the webview's `config`, `applied`, `next` declaration. */
  webview: { config: string; applied: string; next: string };
}

/** Minified names and anchors of one qualified Codex build. */
export interface CodexProfile {
  /** The webview provider (owns panels) and the app-server connection (owns the process), in the activation function. */
  host: string;
  conn: string;
  /** The end of the activation function, where the API is returned. */
  tail: string;
  panel: { original: string; unique: string };
  webviewNames: CodexWebviewNames;
  webview: {
    anchor: string;
    calls: string;
    hook: { react: string; query: string };
    tracker: CodexTrackerNames;
    /**
     * Vite builds (to 26.1120): text that must precede the module when the bridge functions are not already in scope.
     * Rspack builds: module-level code placed with the bridge functions right after `head`.
     */
    prelude: string;
    /**
     * Rspack builds only (from 26.1201): the header of the hook's module, `key(e,t,require){`. Code appended to a
     * chunk cannot see a module's names, so the bridge is placed at the start of this module instead.
     */
    head?: string;
  };
}

export interface UiRecipe { version: string; files: Record<string, string>; claude?: ClaudeProfile; codex?: CodexProfile; cursor?: CursorNames }

const CLAUDE_2_1_318: ClaudeProfile = {
  comms: "zre",
  recovery: CLAUDE_RECOVERY_NAMES_2_1_318,
  host: { before: "if(n)nre(e,t,n)", after: "}function Xbr(e,t)" },
  webview: { config: "r", applied: "s", next: "a" },
};
const CLAUDE_2_1_332: ClaudeProfile = {
  comms: "YF",
  recovery: { comms: "YF" },
  host: { before: "if(r)YQ(e,n,r)", after: "}function j6n(e,t)" },
  webview: { config: "i", applied: "s", next: "a" },
};
const CODEX_26_1021: CodexProfile = {
  host: "$e",
  conn: "v",
  tail: 'ie().warning("Desktop bridge init failed",{safe:{},sensitive:{error:Se}})}})()}',
  panel: { original: CODEX_ORIGINAL_PANEL, unique: CODEX_NEW_PANEL },
  webviewNames: CODEX_WEBVIEW_NAMES_26_1021,
  webview: {
    anchor: "let w;return n[19]!==y||n[20]!==S||n[21]!==h||n[22]!==C?",
    calls: "nexusUseEffortBridge(y,S,h.hostId,r);nexusUseDefaultsBridge(y,S,h.hostId,r,C,_);",
    hook: { react: "Rt", query: "it" },
    tracker: CODEX_TRACKER_NAMES_26_1021,
    prelude: 'import{c as nexusVscode,s as nexusInitVscode}from"./message-bus-4113ba7287d7.js";',
  },
};
const CODEX_26_1120_ORIGINAL_PANEL = 'async createNewPanel(){let t=Rq("/extension/panel/new"),r=yt.window.activeTextEditor?.viewColumn??yt.ViewColumn.Active;await yt.commands.executeCommand("vscode.openWith",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}';
const CODEX_26_1120: CodexProfile = {
  host: "H",
  conn: "m",
  tail: 'Ye().warning("Desktop bridge init failed",{safe:{},sensitive:{error:J}})}})()}',
  panel: { original: CODEX_26_1120_ORIGINAL_PANEL, unique: CODEX_26_1120_ORIGINAL_PANEL.replace('Rq("/extension/panel/new")', 'Rq("/extension/panel/new?nexus="+(0,Bdt.randomUUID)())') },
  webviewNames: { webview: "t", role: "r", dispose: "n", ready: "o", local: "i", message: "l", watchdog: "s", subscription: "a", html: "await $$(this.extensionUri,t,this.webviewMetaTags(t))" },
  webview: {
    anchor: "let re;return n[33]!==z||n[34]!==te||n[35]!==_||n[36]!==ne?",
    calls: "nexusUseEffortBridge(z,te,C,r);nexusUseDefaultsBridge(z,te,C,r,ne,h);",
    hook: { react: "hU", query: "eU" },
    // The vscode bridge lives in this same module: `pg` is the API object and `mg()` acquires it once.
    tracker: { react: "hU", init: "mg()", vscode: "pg" },
    prelude: "",
  },
};

// Proposed by scripts/vendor_qualify.py from the marketplace package for win32-x64; reviewed before merge.
const CODEX_26_1204_51411: CodexProfile = {
  "host": "G",
  "conn": "m",
  "tail": ".registerCommand(\"chatgpt.resetNuxState\",async()=>{await u.reset(),await a.resetNuxState()}))}",
  "panel": {
    "original": "async createNewPanel(){let t=YU(\"/extension/panel/new\"),r=pt.window.activeTextEditor?.viewColumn??pt.ViewColumn.Active;await pt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}",
    "unique": "async createNewPanel(){let t=YU(\"/extension/panel/new?nexus=\"+(0,Jot.randomUUID)()),r=pt.window.activeTextEditor?.viewColumn??pt.ViewColumn.Active;await pt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}"
  },
  "webviewNames": {
    "webview": "r",
    "panel": "t",
    "sidebar": "o",
    "dispose": "n",
    "local": "i",
    "message": "l",
    "watchdog": "s",
    "subscription": "a",
    "html": "await iH(this.extensionUri,r,this.webviewMetaTags(r))"
  },
  "webview": {
    "anchor": "return ey[117]!==tm||ey[118]!==eC||ey[119]!==th||ey[120]!==eI||ey[121]!==tC||ey[122]!==t_||ey[123]!==ty?(ef={modelSettings:th,setDefaultModelAndReasoningEffort:tC,async setModelAndReasoningEffortForNextTurn(e,t){let n=tm(e);(0,j.OS)(eI,eC,n),await ty({model:n,reasoningEffort:t})},setModelAndReasoningEffort:t_}",
    "calls": "nexusUseEffortBridge(th,t_,eU,eC);nexusUseDefaultsBridge(th,t_,eU,eC,async(nexusModel,nexusLevel,nexusOptions)=>{if(nexusOptions?.threadSettings&&Object.keys(nexusOptions.threadSettings).length)return false;const nexusResolved=tm(nexusModel);(0,j.OS)(eI,eC,nexusResolved);await ty({model:nexusResolved,reasoningEffort:nexusLevel})},eM);",
    "hook": {
      "react": "d",
      "query": "nexusUseModelCatalog"
    },
    "tracker": {
      "react": "d",
      "init": "nexusInitVscode()",
      "vscode": "nexusVscode"
    },
    "prelude": "let nexusVscode;function nexusInitVscode(){nexusVscode??=n(\"QxyQ\").F}function nexusUseModelCatalog(options){return(0,F.Ym)(options)}",
    "head": "qNMI(e,t,n){"
  }
};
// Proposed by scripts/vendor_qualify.py from the marketplace package for win32-x64; reviewed before merge.
const CODEX_26_1209_21055: CodexProfile = {
  "host": "j",
  "conn": "m",
  "tail": ".registerCommand(\"chatgpt.resetNuxState\",async()=>{await u.reset(),await a.resetNuxState()}))}",
  "panel": {
    "original": "async createNewPanel(){let t=I1(\"/extension/panel/new\"),r=mt.window.activeTextEditor?.viewColumn??mt.ViewColumn.Active;await mt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}",
    "unique": "async createNewPanel(){let t=I1(\"/extension/panel/new?nexus=\"+(0,cst.randomUUID)()),r=mt.window.activeTextEditor?.viewColumn??mt.ViewColumn.Active;await mt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}"
  },
  "webviewNames": {
    "webview": "r",
    "panel": "t",
    "sidebar": "o",
    "dispose": "n",
    "local": "i",
    "message": "l",
    "watchdog": "s",
    "subscription": "a",
    "html": "await B2(this.extensionUri,r,this.webviewMetaTags(r))"
  },
  "webview": {
    "anchor": "return eb[127]!==t_||eb[128]!==ex||eb[129]!==tC||eb[130]!==eT||eb[131]!==tI||eb[132]!==tk||eb[133]!==tx?(ev={modelSettings:tC,setDefaultModelAndReasoningEffort:tI,async setModelAndReasoningEffortForNextTurn(e,t){let n=t_(e);(0,j.OS)(eT,ex,n),await tx({model:n,reasoningEffort:t})},setModelAndReasoningEffort:tk}",
    "calls": "nexusUseEffortBridge(tC,tk,eV,ex);nexusUseDefaultsBridge(tC,tk,eV,ex,async(nexusModel,nexusLevel,nexusOptions)=>{if(nexusOptions?.threadSettings&&Object.keys(nexusOptions.threadSettings).length)return false;const nexusResolved=t_(nexusModel);(0,j.OS)(eT,ex,nexusResolved);await tx({model:nexusResolved,reasoningEffort:nexusLevel})},ej);",
    "hook": {
      "react": "d",
      "query": "nexusUseModelCatalog"
    },
    "tracker": {
      "react": "d",
      "init": "nexusInitVscode()",
      "vscode": "nexusVscode"
    },
    "prelude": "let nexusVscode;function nexusInitVscode(){nexusVscode??=n(\"QxyQ\").F}function nexusUseModelCatalog(options){return(0,D.Ym)(options)}",
    "head": "eBus(e,t,n){"
  }
};
// Proposed by scripts/vendor_qualify.py from the marketplace package for darwin-arm64; reviewed before merge.
const CODEX_26_1209_22210: CodexProfile = {
  "host": "j",
  "conn": "m",
  "tail": ".registerCommand(\"chatgpt.resetNuxState\",async()=>{await u.reset(),await a.resetNuxState()}))}",
  "panel": {
    "original": "async createNewPanel(){let t=E1(\"/extension/panel/new\"),r=mt.window.activeTextEditor?.viewColumn??mt.ViewColumn.Active;await mt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}",
    "unique": "async createNewPanel(){let t=E1(\"/extension/panel/new?nexus=\"+(0,cst.randomUUID)()),r=mt.window.activeTextEditor?.viewColumn??mt.ViewColumn.Active;await mt.commands.executeCommand(\"vscode.openWith\",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}"
  },
  "webviewNames": {
    "webview": "r",
    "panel": "t",
    "sidebar": "o",
    "dispose": "n",
    "local": "i",
    "message": "l",
    "watchdog": "s",
    "subscription": "a",
    "html": "await B2(this.extensionUri,r,this.webviewMetaTags(r))"
  },
  "webview": {
    "anchor": "return eb[127]!==t_||eb[128]!==ex||eb[129]!==tC||eb[130]!==eT||eb[131]!==tI||eb[132]!==tk||eb[133]!==tx?(ev={modelSettings:tC,setDefaultModelAndReasoningEffort:tI,async setModelAndReasoningEffortForNextTurn(e,t){let n=t_(e);(0,j.OS)(eT,ex,n),await tx({model:n,reasoningEffort:t})},setModelAndReasoningEffort:tk}",
    "calls": "nexusUseEffortBridge(tC,tk,eV,ex);nexusUseDefaultsBridge(tC,tk,eV,ex,async(nexusModel,nexusLevel,nexusOptions)=>{if(nexusOptions?.threadSettings&&Object.keys(nexusOptions.threadSettings).length)return false;const nexusResolved=t_(nexusModel);(0,j.OS)(eT,ex,nexusResolved);await tx({model:nexusResolved,reasoningEffort:nexusLevel})},ej);",
    "hook": {
      "react": "d",
      "query": "nexusUseModelCatalog"
    },
    "tracker": {
      "react": "d",
      "init": "nexusInitVscode()",
      "vscode": "nexusVscode"
    },
    "prelude": "let nexusVscode;function nexusInitVscode(){nexusVscode??=n(\"QxyQ\").F}function nexusUseModelCatalog(options){return(0,D.Ym)(options)}",
    "head": "eBus(e,t,n){"
  }
};
// vendor-qualify:profiles

/** A vendor can have several qualified builds. An unknown file hash is always refused (see `patchedUiSource`). */
export const UI_RECIPES: Readonly<Record<UiVendor, readonly UiRecipe[]>> = {
  cursor: [
    { version: CURSOR_WORKBENCH_VERSION, files: { [CURSOR_WORKBENCH_PATH]: CURSOR_WORKBENCH_HASH }, cursor: CURSOR_NAMES_3_29_9 },
    // vendor-qualify:cursor-recipes
  ],
  claude: [
    { version: "2.1.318", files: { "extension.js": "62ba16d87adcd747d2112cb31e37eec753844d17455d6b410eb849e909128fa0", "webview/index.js": "82b65ed1b5537cee1d08016717e5cbd00cf8696dffa164e2cfadff77524dbfde" }, claude: CLAUDE_2_1_318 },
    { version: "2.1.332", files: { "extension.js": "29af37a51d50eb222d35ee7dd1485aec2508d30eb1dcd71b30c8cf488d4481d9", "webview/index.js": "1f9884c4943be26ff4c3ca16b6d46db6879df5d203111a8bf07fc64f51df9420" }, claude: CLAUDE_2_1_332 },
    // vendor-qualify:claude-recipes
  ],
  codex: [
    { version: "26.1021.22027", files: { "out/extension.js": "a9cc6736cd2c2d22f6cf43fc5763d5f8a873e4f741f522b44a600b1926f4e627", "webview/assets/use-model-settings-aafcff4b111c.js": "23d2322fe24ae6d151e2fef55108942be50ca8b38aacd52e5102143bb2d1b47e" }, codex: CODEX_26_1021 },
    { version: "26.1120.50957", files: { "out/extension.js": "0d442f72231e0e93e3479d74a7e8b9f3dccb0f4054762be3a57b14fc9aea1590", "webview/assets/app-initial-31f2b6f9e90d.js": "9b993c01370f5d79edebb956d0debc9ef35eeee65185ae847e9e1917ea965e51" }, codex: CODEX_26_1120 },
    { version: "26.1204.51411", files: {"out/extension.js": "d2214bfcfe5f313cc175500079e67f7d0b930d5b41d74c48779c3dcbc5fd28bb", "webview/assets/async/273440.26237b1fdd.js": "f72919d7cc3b56a42c39584e9438ae4a404935fe2753258286180d6f117a9ed8"}, codex: CODEX_26_1204_51411 },
    { version: "26.1209.21055", files: {"out/extension.js": "c4607e3a50df4415635b71e3cc1ea4a4e05cde03d1afd7a332b670fdc1e9aca8", "webview/assets/async/786525.a28be8ce6a.js": "d420f3890e072f136f2bed8c781507aef9a183268897b101275acbe462e3e353"}, codex: CODEX_26_1209_21055 },
    { version: "26.1209.22210", files: {"out/extension.js": "1026aacdd1aec244de7df1f9905670cb18db5cb05a67ebf57d54829f3fa5e973", "webview/assets/async/271542.d54789ed68.js": "c764baa34eae5df805aaf94c7f478d1fbd31e0d6b8382b1b67103341538e4506"}, codex: CODEX_26_1209_22210 },
    // vendor-qualify:codex-recipes
  ],
};

/** Recipe ids as they appear in receipts and in the bundled qualified list. */
export const EXACT_RECIPE_IDS: Readonly<Record<UiVendor, string>> = { claude: "claude-ui-exact", codex: "codex-ui-exact", cursor: "cursor-workbench-exact" };
export const CODEX_MENU_RECIPE_ID = "codex-tab-menu";

/** The recipe qualified for exactly this vendor version, if any. */
export function recipeForVersion(vendor: UiVendor, version: string): UiRecipe | undefined {
  return UI_RECIPES[vendor].find((recipe) => recipe.version === version);
}

function replaceOnce(source: string, before: string, after: string): string {
  const index = source.indexOf(before);
  if (index < 0 || source.indexOf(before, index + before.length) >= 0) { throw new Error("The native UI adapter does not match this vendor build."); }
  return source.slice(0, index) + after + source.slice(index + before.length);
}

export function patchClaude(profile: ClaudeProfile, relative: string, original: string): string {
  if (relative === "extension.js") {
    const { before, after } = profile.host;
    return replaceOnce(original, before + after, `${before};${claudeUiApi(profile.comms, profile.recovery)}${after}`);
  }
  const { config, applied, next } = profile.webview;
  const head = `let ${config}=this.connection.value?.config.value`;
  const tail = `let ${applied}=${config}?.claudeSettings?.applied,${next}=`;
  return replaceOnce(original, `${head},${tail.slice(4)}`, `${head};` + claudeUiAdopt(config) + claudeFastAdopt(config) + tail);
}

export function patchCodex(profile: CodexProfile, relative: string, original: string): string {
  if (relative === "out/extension.js") {
    const host = replaceOnce(original, profile.tail, profile.tail.slice(0, -1) + ";" + codexUiApi(profile.host, { host: profile.host, conn: profile.conn }) + "}");
    return patchCodexRecovery(replaceOnce(host, profile.panel.original, profile.panel.unique), profile.webviewNames);
  }
  const { anchor, calls, hook, tracker, prelude, head } = profile.webview;
  const patched = replaceOnce(original, anchor, calls + anchor);
  const bridge = codexUiHook(hook) + codexDefaultsHook(hook).replace("function nexusUseDefaultsBridge(settings,select,hostId,sessionId,selectNextTurn,isDraft){", "function nexusUseDefaultsBridge(settings,select,hostId,sessionId,selectNextTurn,isDraft){" + codexSessionTracker(tracker));
  if (head) { return replaceOnce(patched, head, head + prelude + bridge); }
  return prelude + (patched.includes("//# sourceMappingURL=") ? patched.replace("//# sourceMappingURL=", bridge + "\n//# sourceMappingURL=") : patched + "\n" + bridge);
}

export function patchedUiSource(vendor: UiVendor, relative: string, original: string): string {
  const hash = uiHash(original);
  const recipe = UI_RECIPES[vendor].find((candidate) => candidate.files[relative] === hash);
  if (!recipe) { throw new Error("The native extension was changed; its current file was preserved."); }
  if (vendor === "cursor") { return patchCursorWorkbench(original, recipe.cursor ?? CURSOR_NAMES_3_29_9, hash); }
  if (vendor === "claude") { return patchClaude(recipe.claude!, relative, original); }
  return patchCodex(recipe.codex!, relative, original);
}

export function codexTabManifest(original: string): string {
  const manifest = JSON.parse(original);
  const commands = manifest.contributes?.commands;
  const menu = manifest.contributes?.menus?.["editor/title"];
  if (!Array.isArray(commands) || !Array.isArray(menu)) { throw new Error("The Codex editor menu is unavailable."); }
  const sidebar = commands.find((entry: { command?: string }) => entry.command === "chatgpt.openSidebar");
  const panel = commands.find((entry: { command?: string }) => entry.command === "chatgpt.newCodexPanel");
  if (!sidebar?.icon || !panel || !menu.some((entry: { command?: string }) => entry.command === "chatgpt.openSidebar")) { throw new Error("The Codex editor menu changed and was preserved."); }
  panel.icon = sidebar.icon;
  panel.title = "Open Codex in New Tab";
  commands.push({command: "nexusHubSettings.openCodex", title: "Open Codex", icon: sidebar.icon});
  for (const entry of [...menu]) {
    if (entry.command !== "chatgpt.openSidebar") { continue; }
    const originalWhen = typeof entry.when === "string" && entry.when ? " && (" + entry.when + ")" : "";
    menu.push({...entry, command: "nexusHubSettings.openCodex", when: "nexusHubSettings.enabled" + originalWhen});
    entry.when = "!nexusHubSettings.enabled" + originalWhen;
  }
  manifest.contributes.menus.commandPalette ??= [];
  manifest.contributes.menus.commandPalette.push({command: "nexusHubSettings.openCodex", when: "nexusHubSettings.enabled"});
  return JSON.stringify(manifest, null, 2) + "\n";
}
