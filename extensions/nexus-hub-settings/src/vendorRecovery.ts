/** Exact-version native recovery uses provider-owned process and webview lifecycles. */

/** Minified names the Claude host exposes; each qualified build supplies its own. */
export interface ClaudeRecoveryNames { comms: string }
export const CLAUDE_RECOVERY_NAMES_2_1_318: ClaudeRecoveryNames = { comms: "zre" };
export const claudeRecoveryApi = (names: ClaudeRecoveryNames): string => `async nexusRestartProvider(){let sessions=0;for(const comm of ${names.comms}?.allComms??[]){sessions+=comm.channels.size;comm.restartSessionsWhenIdle()}return{sessions}}`;
export const CLAUDE_RECOVERY_API = claudeRecoveryApi(CLAUDE_RECOVERY_NAMES_2_1_318);

/** `host` is the webview provider (it owns panels); `conn` is the app-server connection (it owns the process). */
export interface CodexRecoveryNames { host: string; conn: string }
export const CODEX_RECOVERY_NAMES_26_1021: CodexRecoveryNames = { host: "$e", conn: "v" };
export const codexRecoveryApi = ({ host, conn }: CodexRecoveryNames): string => `async nexusRefreshTab(){return ${host}.nexusRefreshPanels(false)},async nexusRestartProvider(){if(this.nexusRestartPending)return this.nexusRestartPending;this.nexusRestartPending=(async()=>{const handlers=[...${conn}.internalNotificationHandlers];const result=${conn}.startCodexProcess();for(const handler of handlers)${conn}.internalNotificationHandlers.add(handler);if(!result.success)throw Error(result.errorMessage||"Codex could not restart");const deadline=Date.now()+15000;while(!${conn}.initialized){if(Date.now()>deadline)throw Error("Codex restart timed out");await new Promise(resolve=>setTimeout(resolve,100))}${host}.fatalError=null;return ${host}.nexusRefreshPanels(true)})();try{return await this.nexusRestartPending}finally{this.nexusRestartPending=null}}`;
export const CODEX_RECOVERY_API = codexRecoveryApi(CODEX_RECOVERY_NAMES_26_1021);
const codexRefreshMethod = (setup: string): string => `async nexusRefreshPanels(all){let refreshed=0;for(const[panel,state]of this.editorPanels){if(!this.isPanelAlive(panel)||!all&&!panel.active)continue;state.ready=false;state.pendingMessages=[];await this.initializeWebview(${setup});refreshed++}return{refreshed}}`;
export const CODEX_REFRESH_METHOD = codexRefreshMethod('panel.webview,"panel",panel.onDidDispose,()=>this.onPanelReady(panel)');
/** The panel form: the method reads the webview and the dispose event from the panel and marks it ready itself. */
export const CODEX_REFRESH_METHOD_PANEL = codexRefreshMethod("panel");

/** Names inside the webview bundle: the React namespace and the vscode bridge (`init` is a call expression). */
export interface CodexTrackerNames { react: string; init: string; vscode: string }
export const CODEX_TRACKER_NAMES_26_1021: CodexTrackerNames = { react: "Rt", init: "nexusInitVscode()", vscode: "nexusVscode" };
export const codexSessionTracker = ({ react, init, vscode }: CodexTrackerNames): string => `${react}.useEffect(()=>{if(hostId==="local"&&typeof sessionId==="string"&&/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(sessionId)){${init};${vscode}.postMessage({type:"nexus-panel-session",id:sessionId})}},[hostId,sessionId]);`;
export const CODEX_SESSION_TRACKER = codexSessionTracker(CODEX_TRACKER_NAMES_26_1021);

/**
 * Local names inside the host's `initializeWebview` method, and the expression that assigns the webview's HTML. The
 * anchors below are rebuilt from these. To 26.1120 the method takes `(webview, role, dispose, ready)`; from 26.1201 it
 * takes the panel or view object (`panel`), reads `{webview, onDidDispose}` from it, and sets `sidebar` to
 * `"onDidChangeVisibility" in panel` (true for the sidebar view). The panel form calls `onPanelReady` itself.
 */
interface CodexWebviewCommon { webview: string; dispose: string; local: string; message: string; watchdog: string; subscription: string; html: string }
export interface CodexWebviewArgsNames extends CodexWebviewCommon { role: string; ready: string }
export interface CodexWebviewPanelNames extends CodexWebviewCommon { panel: string; sidebar: string }
export type CodexWebviewNames = CodexWebviewArgsNames | CodexWebviewPanelNames;
export const CODEX_WEBVIEW_NAMES_26_1021: CodexWebviewArgsNames = {
  webview: "e", role: "r", dispose: "n", ready: "o", local: "i",
  message: "u", watchdog: "s", subscription: "a", html: "await this.getWebviewContent(e)",
};

function once(source: string, before: string, after: string): string {
  const at = source.indexOf(before);
  if (at < 0 || source.indexOf(before, at + before.length) >= 0) { throw new Error("The native recovery adapter does not match this vendor build."); }
  return source.slice(0, at) + after + source.slice(at + before.length);
}
export function patchCodexRecovery(source: string, names: CodexWebviewNames = CODEX_WEBVIEW_NAMES_26_1021): string {
  const { webview: w, dispose: n, local: i, message: u, watchdog: s, subscription: a, html } = names;
  const cleanupInit = `if(!this.nexusWebviewCleanup){this.nexusWebviewCleanup=new Map;this.subscriptions.push({dispose:()=>{for(const dispose of [...this.nexusWebviewCleanup.values()])dispose()}})}this.nexusWebviewCleanup.get(${w})?.();let visibility;`;
  let signature: string, isPanel: string, refresh: string, result: string;
  if ("panel" in names) {
    const { panel: p, sidebar: b } = names;
    signature = `async initializeWebview(${p}){`;
    const head = `${signature}let{webview:${w},onDidDispose:${n}}=${p},${b}="onDidChangeVisibility"in ${p}`;
    result = once(source, `${head},${i}=`, `${head};${cleanupInit}let ${i}=`);
    isPanel = `!${b}`;
    refresh = CODEX_REFRESH_METHOD_PANEL;
  } else {
    const { role: r, ready: o } = names;
    signature = `async initializeWebview(${w},${r},${n},${o}){`;
    result = once(source, `${signature}let ${i}=`, `${signature}${cleanupInit}let ${i}=`);
    isPanel = `${r}==="panel"`;
    refresh = CODEX_REFRESH_METHOD;
  }
  result = once(result, `let ${a}=${w}.onDidReceiveMessage(${u}=>{if(${s}.markMessageReceived()`, `let ${a}=${w}.onDidReceiveMessage(${u}=>{if(${u}.type==="nexus-panel-session"){if(typeof ${u}.id==="string"&&/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(${u}.id)){const panel=this.findPanelByWebview(${w}),state=this.editorPanels.get(panel);if(state)state.initialRoute="/local/"+${u}.id}return}if(${s}.markMessageReceived()`);
  result = once(result, `this.subscriptions.push(${a},${n}(()=>{${s}.dispose(),this.chunkedMessageSender.dispose(${w})})),${w}.html=${html},${s}.start()`, `const cleanup=()=>{${a}.dispose();${s}.dispose();visibility?.dispose();disposal.dispose();this.clearPendingRequestsForWebview(${w});this.disposeClientCoordinationForWebview(${w});this.workerBusMessageHandler.unregisterWebview(${w});this.chunkedMessageSender.dispose(${w});this.nexusWebviewCleanup.delete(${w})};const disposal=${n}(cleanup);this.nexusWebviewCleanup.set(${w},cleanup);${w}.html="";${w}.html=${html};const panel=this.findPanelByWebview(${w});if(${isPanel}&&panel&&!panel.visible){visibility=panel.onDidChangeViewState(()=>{if(panel.visible)${s}.start()})}else ${s}.start()`);
  return once(result, signature, refresh + signature);
}
