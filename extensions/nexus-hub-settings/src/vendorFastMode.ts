/** These adapters retain the vendor's model support, account, and billing checks. */
export const claudeFastApi = (comms: string): string => `async applyNexusFastMode(value,revision){if(typeof value!=="boolean"||typeof revision!=="string"||revision.length>512)throw Error("Invalid Nexus fast mode");this.nexusFastRevisions??=new WeakMap();let updated=0;for(const comm of ${comms}?.allComms??[]){let revisions=this.nexusFastRevisions.get(comm);if(!revisions){revisions=new Map();this.nexusFastRevisions.set(comm,revisions)}for(const[channelId]of comm.channels){if(revisions.get(channelId)===revision)continue;revisions.set(channelId,revision);await comm.withChannel(channelId,async channel=>{await channel.query.applyFlagSettings({fastMode:value});const actual=await channel.query.reinitialize();if(!["off","on","cooldown"].includes(actual.fast_mode_state))throw Error("Claude did not report its Fast state");comm.nexusFastStates??={};comm.nexusFastStates[channelId]={revision,state:actual.fast_mode_state};const config=await comm.config;comm.send({type:"request",channelId,requestId:"",request:{type:"update_state",state:{...comm.getCurrentState(),nexusFast:comm.nexusFastStates},config}});updated++})}if(comm.nexusFastStates){const config=await comm.config;comm.send({type:"request",channelId:"",requestId:"",request:{type:"update_state",state:{...comm.getCurrentState(),nexusFast:comm.nexusFastStates},config}})}}return{updated}},async applyNexusDefaults(settings){if(settings.effort)await this.applyNexusEffort(settings.effort,settings.effortRevision);if(typeof settings.fastMode==="boolean")await this.applyNexusFastMode(settings.fastMode,settings.fastRevision)}`;
export const CLAUDE_FAST_API = claudeFastApi("zre");

export const claudeFastAdopt = (config: string): string => `
const nexusFast=${config}?.nexusFast?.[this.claudeChannelId];
if(nexusFast&&["off","on","cooldown"].includes(nexusFast.state)&&typeof nexusFast.revision==="string"&&this.nexusFastRevision!==nexusFast.revision){
  this.nexusFastRevision=nexusFast.revision;
  this.fastModeState.value=nexusFast.state;
}
`;
export const CLAUDE_FAST_ADOPT = claudeFastAdopt("r");

export const codexDefaultsApi = (host: string): string => `applyNexusDefaults(settings){if(settings.effort!==undefined&&!["low","medium","high","xhigh","max","ultra"].includes(settings.effort)||settings.fastMode!==undefined&&typeof settings.fastMode!=="boolean")throw Error("Invalid Nexus defaults");for(const key of ["effortRevision","fastRevision"])if(settings[key]!==undefined&&(typeof settings[key]!=="string"||settings[key].length>512))throw Error("Invalid Nexus revision");${host}.broadcastToAllViews({type:"nexus-defaults-v2",...settings});return{queued:true}}`;
export const CODEX_DEFAULTS_API = codexDefaultsApi("$e");

/**
 * The rspack catalog hook (from 26.1201) keys its query by the conversation as well; the model settings hook passes
 * its own conversation id, so the bridge passes the same one and reads the vendor's own cached catalog instead of
 * starting a second query for the open conversation. Vite builds keep their exact text.
 */
export const RSPACK_CATALOG_QUERY = "nexusUseModelCatalog";
export const catalogScope = (query: string): string => query === RSPACK_CATALOG_QUERY ? ",conversationId:sessionId" : "";
/**
 * Rspack builds only: the first effort or defaults message a chat screen receives repeats the saved preference; it
 * is not a change. Applying it to a conversation that already exists writes while Codex is still reopening that
 * conversation, and Codex 26.1204 then never finishes the reopen. So the first message is the baseline: drafts take
 * it, existing conversations take only later changes. Vite builds keep their exact text.
 */
export const startupBaseline = (query: string, name: string, value: string): { declare: string; capture: string; skip: (key: string) => string } =>
  query === RSPACK_CATALOG_QUERY
    ? { declare: `let ${name};\n`, capture: `${name}??=${value};\n  `, skip: (key: string) => `if(sessionId!=null&&${key}===${name})return;` }
    : { declare: "", capture: "", skip: () => "" };

export const codexDefaultsHook = ({ react, query }: { react: string; query: string }, base = startupBaseline(query, "nexusDefaultsBaseline", "JSON.stringify([data.effortRevision,data.fastRevision])")): string => `
${base.declare}const nexusDefaultsObservers=new Set();
window.addEventListener("message",event=>{
  const data=event.data;
  if(data?.type!=="nexus-defaults-v2")return;
  event.stopImmediatePropagation();
  if(data.effort!==undefined&&!["low","medium","high","xhigh","max","ultra"].includes(data.effort))return;
  if(data.fastMode!==undefined&&typeof data.fastMode!=="boolean")return;
  if([data.effortRevision,data.fastRevision].some(value=>value!==undefined&&(typeof value!=="string"||value.length>512)))return;
  ${base.capture}for(const observer of nexusDefaultsObservers)observer(data);
},true);
function nexusUseDefaultsBridge(settings,select,hostId,sessionId,selectNextTurn,isDraft){
  const catalog=${query}({hostId,enabled:hostId==="local"&&!settings.isLoading${catalogScope(query)}}).data;
  const ref=${react}.useRef(null);
  ref.current??={applied:new Map(),pending:new Map(),failed:new Map(),queue:Promise.resolve()};
  ${react}.useEffect(()=>{
    const state=ref.current;
    const observer=message=>{${base.skip("JSON.stringify([message.effortRevision,message.fastRevision])")}
      if(hostId!=="local"||settings.isLoading||sessionId==null&&!isDraft)return;
      const model=catalog?.models?.find(item=>item.model===settings.model);
      if(!model)return;
      const session=sessionId??"draft", prior=state.applied.get(session)??{};
      const levels=["low","medium","high","xhigh","max","ultra"];
      const available=model.supportedReasoningEfforts?.map(item=>item.reasoningEffort)??[];
      const effort=message.effort===undefined?undefined:levels.slice(0,levels.indexOf(message.effort)+1).filter(item=>available.includes(item)).at(-1)??available.find(item=>levels.includes(item));
      const changeEffort=effort!==undefined&&typeof message.effortRevision==="string"&&prior.effort!==message.effortRevision;
      const fastTier=model.serviceTiers?.find(item=>["priority","fast"].includes(item.id)||["fast","priority"].includes(item.name?.trim().toLowerCase()));
      const changeFast=typeof message.fastMode==="boolean"&&typeof message.fastRevision==="string"&&prior.fast!==message.fastRevision&&(!message.fastMode||fastTier);
      if(!changeEffort&&!changeFast)return;
      const key=JSON.stringify([message.effortRevision,message.fastRevision]);
      if(state.failed.get(session)===key||sessionId!=null&&typeof selectNextTurn!=="function")return;
      if(state.pending.get(session)?.key===key)return;
      const entry={key};state.pending.set(session,entry);
      state.queue=state.queue.catch(()=>{}).then(async()=>{
        if(state.pending.get(session)!==entry)return;
        if(changeFast||changeEffort&&settings.reasoningEffort!==effort){
          const speed=changeFast?{serviceTier:message.fastMode?fastTier.id:"default"}:{};
          const level=changeEffort?effort:settings.reasoningEffort;
          const result=sessionId==null?await select(settings.model,level,{persistAsDefault:false,...speed}):await selectNextTurn(settings.model,level,{threadSettings:speed});
          if(result===false)throw Error("Native default update was refused");
        }
        if(state.pending.get(session)===entry){state.applied.set(session,{...prior,...changeEffort?{effort:message.effortRevision}:{},...changeFast?{fast:message.fastRevision}:{}});state.pending.delete(session)}
      }).catch(()=>{if(state.pending.get(session)===entry){state.failed.set(session,key);state.pending.delete(session)}});
    };
    nexusDefaultsObservers.add(observer);
    return()=>nexusDefaultsObservers.delete(observer);
  },[settings.model,settings.reasoningEffort,settings.isLoading,select,selectNextTurn,hostId,sessionId,isDraft,catalog]);
}
`;
export const CODEX_DEFAULTS_HOOK = codexDefaultsHook({ react: "Rt", query: "it" });
