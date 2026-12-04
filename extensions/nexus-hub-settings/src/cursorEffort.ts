import { createHash } from "node:crypto";

export interface CursorParameter { id: string; value: string }
export interface CursorSelection { modelId: string; parameters?: CursorParameter[] }
export interface CursorModel {
  name: string;
  idAliases?: string[];
  parameterDefinitions?: {
    id: string;
    name?: string;
    parameterType?: { enumParameter?: { values: { value: string; displayName?: string }[] }; booleanParameter?: { values: {value: string}[] } };
  }[];
}

/** Self-contained because the exact-build workbench adapter embeds this function. */
export function mapCursorEffort(
  models: CursorModel[],
  selected: CursorSelection[],
  effort: string,
  compatible: (model: CursorModel, parameters: CursorParameter[]) => boolean = () => true,
): { selectedModels: CursorSelection[]; supported: number } {
  const ranks: Record<string, number> = { low: 0, minimal: 0, medium: 1, high: 2, xhigh: 3, extrahigh: 3, max: 4, maximum: 4, ultra: 5, ultracode: 5 };
  const normalize = (value: string): string => value.toLowerCase().replace(/[^a-z0-9]/g, "");
  const wanted = ranks[effort];
  if (wanted === undefined || !["low", "medium", "high", "xhigh", "max", "ultra"].includes(effort)) { throw new Error("Invalid Nexus effort"); }
  let supported = 0;
  const selectedModels = selected.map((entry) => {
    const model = models.find((item) => item.name === entry.modelId || item.idAliases?.includes(entry.modelId));
    if (!model) { return entry; }
    const definitions = (model.parameterDefinitions ?? []).filter((item) => {
      const names = [normalize(item.id), normalize(item.name ?? "")];
      return names.some((name) => name.includes("effort") || /^(reasoning|thinking)level$/.test(name)) && item.parameterType?.enumParameter;
    });
    if (definitions.length !== 1) { return entry; }
    const definition = definitions[0]!;
    const choices = (definition.parameterType!.enumParameter!.values ?? []).flatMap((item) => {
      const rank = ranks[normalize(item.value)] ?? ranks[normalize(item.displayName ?? "")];
      return rank === undefined ? [] : [{ value: item.value, rank }];
    }).sort((a, b) => {
      const lowerA = a.rank <= wanted, lowerB = b.rank <= wanted;
      return lowerA !== lowerB ? lowerA ? -1 : 1 : lowerA ? b.rank - a.rank : a.rank - b.rank;
    });
    for (const choice of choices) {
      const parameters = (entry.parameters ?? []).map((item) => ({ ...item }));
      const index = parameters.findIndex((item) => item.id === definition.id);
      const value = { id: definition.id, value: choice.value };
      if (index < 0) { parameters.push(value); } else { parameters[index] = value; }
      if (!compatible(model, parameters)) { continue; }
      supported++;
      return { ...entry, parameters };
    }
    return entry;
  });
  return { selectedModels, supported };
}

export const CURSOR_EFFORT_COMMAND = "nexusHubSettings.cursor.applyEffort";
export const CURSOR_FAST_COMMAND = "nexusHubSettings.cursor.applyFastMode";
export const CURSOR_WORKBENCH_PATH = "out/vs/workbench/workbench.desktop.main.js";
export const CURSOR_WORKBENCH_HASH = "5aec61924cced4345b0a5c67c741bf56aa6358f6b791cb71129be0de08e2800f";
export const CURSOR_WORKBENCH_VERSION = "3.29.9";
/**
 * Minified names of one qualified Cursor workbench: the action registration function and its base class, the model
 * and composer-data service tokens, and the model variant resolver. Each qualified build supplies its own.
 */
export interface CursorNames { register: string; base: string; modelService: string; dataService: string; variant: string }
export const CURSOR_NAMES_3_29_9: CursorNames = { register: "ut", base: "It", modelService: "zb", dataService: "to", variant: "g3i" };
export const cursorActionAnchor = (names: CursorNames): string => `${names.register}(class extends ${names.base}{constructor(){super({id:"cursorai.action.switchToModelSlug"`;
export const CURSOR_ACTION_ANCHOR = cursorActionAnchor(CURSOR_NAMES_3_29_9);

// Only the qualified build's service tokens and variant resolver are referenced here.
export const cursorEffortAction = (names: CursorNames): string => `${names.register}(class extends ${names.base} {
  constructor() { super({id:"${CURSOR_EFFORT_COMMAND}",title:{value:"Nexus Hub Effort",original:"Nexus Hub Effort"},f1:false}); }
  run(accessor,args) {
    if(!args || !["low","medium","high","xhigh","max","ultra"].includes(args.effort) || typeof args.revision!=="string" || args.revision.length>512) throw Error("Invalid Nexus effort request");
    const modelService=accessor.get(${names.modelService}), dataService=accessor.get(${names.dataService});
    const mapper=${mapCursorEffort.toString()};
    const catalog=modelService.getAvailableDefaultModels();
    if(!catalog.some(model=>mapper([model],[{modelId:model.name}],args.effort).supported)) return {ready:false,updated:0,unsupported:0};
    const state=this.nexusState??={applied:new WeakMap(),manual:new Set(),reading:false};
    if(state.revision!==args.revision) { state.revision=args.revision; state.manual.clear(); }
    state.effort=args.effort;
    const map=(selected,maxMode)=>mapper(modelService.getAvailableDefaultModels(),selected.map(item=>({...item,parameters:modelService.resolveModelParametersForSubmission(item.modelId,item.parameters,maxMode)})),state.effort,(model,parameters)=>{
      if(!model.variants?.length) return true;
      const variant=${names.variant}(model,parameters,maxMode);
      const actual=variant?.parameterValues;
      return actual?.length===parameters.length && parameters.every(item=>actual.some(value=>value.id===item.id&&value.value===item.value));
    });
    if(!state.original) {
      state.original=modelService.getModelConfig;
      state.setOriginal=modelService.setModelConfigForComposer;
      modelService.setModelConfigForComposer=function(handle,change,surface,options) {
        if(options?.updateGlobalConfig===true && change.selectedModels) state.manual.add(handle.composerId??handle.data.composerId);
        return state.setOriginal.call(this,handle,change,surface,options);
      };
      modelService.getModelConfig=function(surface) {
        const config=state.original.call(this,surface);
        if(state.reading || !["composer","background-composer","plan-execution"].includes(surface)) return config;
        state.reading=true;
        try { const mapped=map(this.deriveSelectedModels(config),config.maxMode===true); return mapped.supported ? {...config,selectedModels:mapped.selectedModels} : config; }
        finally { state.reading=false; }
      };
    }
    let updated=0,unsupported=0;
    for(const id of dataService.selectedComposerIds) {
      if(state.manual.has(id)) continue;
      const handle=dataService.getHandleIfLoaded(id);
      if(!handle) continue;
      if(state.applied.get(handle)===args.revision) continue;
      const config=modelService.getEffectiveModelConfigForComposer(handle);
      const mapped=map(modelService.deriveSelectedModels(config),config.maxMode===true);
      if(mapped.supported) { modelService.setModelConfigForComposer(handle,{selectedModels:mapped.selectedModels},undefined,{updateGlobalConfig:false}); updated++; }
      else unsupported++;
      state.applied.set(handle,args.revision);
    }
    return {ready:true,updated,unsupported};
  }
}),`;

export function mapCursorFast(models: CursorModel[], selected: CursorSelection[], enabled: boolean, compatible: (model: CursorModel, parameters: CursorParameter[]) => boolean = () => true): {selectedModels: CursorSelection[]; supported: number} {
  if (typeof enabled !== "boolean") { throw new Error("Invalid Nexus fast mode"); }
  let supported = 0;
  const selectedModels = selected.map(entry => {
    const model = models.find(item => item.name === entry.modelId || item.idAliases?.includes(entry.modelId));
    if (!model) { return entry; }
    const definitions = (model.parameterDefinitions ?? []).filter(item => (item.id.toLowerCase() === "fast" || item.name?.toLowerCase() === "fast") && item.parameterType?.booleanParameter);
    if (definitions.length !== 1) { return entry; }
    const definition = definitions[0]!, value = String(enabled);
    if (!definition.parameterType!.booleanParameter!.values.some(item => item.value === value)) { return entry; }
    const parameters = (entry.parameters ?? []).filter(item => item.id !== definition.id).map(item => ({...item}));
    parameters.push({id: definition.id, value});
    if (!compatible(model, parameters)) { return entry; }
    supported++;
    return {...entry, parameters};
  });
  return {selectedModels, supported};
}

export const CURSOR_EFFORT_ACTION = cursorEffortAction(CURSOR_NAMES_3_29_9);

export const cursorFastAction = (names: CursorNames): string => `${names.register}(class extends ${names.base} {
  constructor(){super({id:"${CURSOR_FAST_COMMAND}",title:{value:"Nexus Hub Fast Mode",original:"Nexus Hub Fast Mode"},f1:false})}
  run(accessor,args){
    if(!args||typeof args.value!=="boolean"||typeof args.revision!=="string"||args.revision.length>512)throw Error("Invalid Nexus fast mode request");
    const models=accessor.get(${names.modelService}),data=accessor.get(${names.dataService}),mapper=${mapCursorFast.toString()};
    if(!models.getAvailableDefaultModels().some(model=>mapper([model],[{modelId:model.name}],args.value).supported))return{ready:false,updated:0};
    const state=this.nexusFast??={applied:new WeakMap(),manual:new Set(),reading:false};
    if(state.revision!==args.revision){state.revision=args.revision;state.manual.clear()}
    state.value=args.value;
    const map=(selected,maxMode)=>mapper(models.getAvailableDefaultModels(),selected.map(item=>({...item,parameters:models.resolveModelParametersForSubmission(item.modelId,item.parameters,maxMode)})),state.value,(model,parameters)=>{
      if(!model.variants?.length)return true;
      const actual=${names.variant}(model,parameters,maxMode)?.parameterValues;
      return actual?.length===parameters.length&&parameters.every(item=>actual.some(value=>value.id===item.id&&value.value===item.value));
    });
    if(!state.original){
      state.original=models.getModelConfig;
      state.setOriginal=models.setModelConfigForComposer;
      models.getModelConfig=function(surface){
        const config=state.original.call(this,surface);
        if(state.reading||!["composer","background-composer","plan-execution"].includes(surface))return config;
        state.reading=true;
        try{const mapped=map(this.deriveSelectedModels(config),config.maxMode===true);return mapped.supported?{...config,selectedModels:mapped.selectedModels}:config}
        finally{state.reading=false}
      };
      models.setModelConfigForComposer=function(handle,change,surface,options){
        if(options?.updateGlobalConfig===true&&change.selectedModels){
          const before=this.deriveSelectedModels(this.getEffectiveModelConfigForComposer(handle));
          const catalog=this.getAvailableDefaultModels();
          const changed=change.selectedModels.some(item=>{
            const definition=catalog.find(model=>model.name===item.modelId)?.parameterDefinitions?.find(parameter=>(parameter.id.toLowerCase()==="fast"||parameter.name?.toLowerCase()==="fast")&&parameter.parameterType?.booleanParameter);
            if(!definition)return false;
            const old=before.find(prior=>prior.modelId===item.modelId)?.parameters?.find(parameter=>parameter.id===definition.id)?.value;
            return item.parameters?.find(parameter=>parameter.id===definition.id)?.value!==old;
          });
          if(changed)state.manual.add(handle.composerId??handle.data.composerId);
        }
        return state.setOriginal.call(this,handle,change,surface,options);
      };
    }
    let updated=0;
    for(const id of data.selectedComposerIds){
      if(state.manual.has(id))continue;
      const handle=data.getHandleIfLoaded(id);
      if(!handle||state.applied.get(handle)===args.revision)continue;
      const config=models.getEffectiveModelConfigForComposer(handle),mapped=map(models.deriveSelectedModels(config),config.maxMode===true);
      if(!mapped.supported)continue;
      models.setModelConfigForComposer(handle,{selectedModels:mapped.selectedModels},undefined,{updateGlobalConfig:false});
      state.applied.set(handle,args.revision);updated++;
    }
    return{ready:true,updated};
  }
}),`;

export const CURSOR_FAST_ACTION = cursorFastAction(CURSOR_NAMES_3_29_9);

/** `hash` is the workbench hash of the qualified build the names belong to; any other workbench is preserved. */
export function patchCursorWorkbench(original: string, names: CursorNames = CURSOR_NAMES_3_29_9, hash: string = CURSOR_WORKBENCH_HASH): string {
  if (createHash("sha256").update(original).digest("hex") !== hash) { throw new Error("This Cursor build has not been qualified; its workbench was preserved."); }
  const anchor = cursorActionAnchor(names);
  const index = original.indexOf(anchor);
  if (index < 0 || original.indexOf(anchor, index + anchor.length) >= 0) { throw new Error("Cursor's model action registration changed and was preserved."); }
  return original.slice(0, index) + cursorEffortAction(names) + cursorFastAction(names) + original.slice(index);
}

/** Retain every integrity entry; update only the digest for our exact workbench output. */
export function cursorProductManifest(original: string, writtenHash: string, workbenchHash: string = CURSOR_WORKBENCH_HASH): string {
  const checksum = Buffer.from(workbenchHash, "hex").toString("base64").replace(/=+$/, "");
  const manifest = JSON.parse(original);
  const key = CURSOR_WORKBENCH_PATH.slice(4);
  if (manifest.applicationName !== "cursor" || manifest.checksums?.[key] !== checksum || !/^[a-f0-9]{64}$/.test(writtenHash)) { throw new Error("Cursor's integrity manifest changed and was preserved."); }
  const token = JSON.stringify(checksum), index = original.indexOf(token);
  if (index < 0 || original.indexOf(token, index + token.length) >= 0) { throw new Error("Cursor's integrity entry is ambiguous and was preserved."); }
  return original.slice(0, index) + JSON.stringify(Buffer.from(writtenHash, "hex").toString("base64").replace(/=+$/, "")) + original.slice(index + token.length);
}
