// Portable, versioned generation settings. Only allowlisted form controls can
// cross this boundary. Media/paths, provider credentials, permission flags,
// runtime identities and previous job receipts are never part of a preset.
window.stargatePreset=(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const map={
    h3:"prompt clipSelect vaeVideo vaeAudio width height duration steps sampler seed loraSelect loraStrength macExport xaCurve xaAudio xaRefine xaAmount xaRelay xaCFG xaGuide xaMount xaSlg xaLayers xaSkipStrength xaFrom xaTo xaNegative xaCtrl xaEdge xaStrength xaStart xaEnd lvOn lvSecs lvWin lvOverlap lvFollow lvChain lvStyle lvFace lvLoop woCrf woMetal woResident woSteps woSpark woDNA woSpectral woPlato woJoin woReduce woReuse woLive woCount woFace sgAudio sgSize",
    diffusers:"prompt vmRes vmAspect vmSec vmSteps vmSeed vmQuality",
    ltx25:"prompt vmRes vmAspect vmSec vmSteps vmSeed vmQuality vmLtxOffload vmLtxStrength",
    vace:"prompt vmRes vmAspect vmSec vmSteps vmSeed vmQuality vmCfg vmControl vmNegative",
    magi:"prompt miAspect miRes miSec miFps miSteps miSeed miPower miSecond miAudio",
    swap:"prompt swEngine swGoal swStart swEnd swAudio swSeed swAudioStart swAudioEnd swPreset swWindow swWeight swExtra swStrength swRefSize swDepth swMask swX swY swW swH swCrop swFeather swGrow swInvert swFaceOptions swFaces swBlend swBlur swScale swRise swPins swExpand swTarget swModel woCrf woMetal woLive",
    qwen:"imPrompt imSheetSize imSheetAutoFit imFormat imWidth imHeight imSteps imSeed imBatchCount imBatchSeeds imQuantize imPrecision imGuidance imNegative imLowRam imRatio imKV imStepCache imInfluence imStrength imResolution imMask imMaskInvert imMaskFeather",
    h3image:"imPrompt imSheetSize imSheetAutoFit imFormat imWidth imHeight imSteps imSeed imBatchCount imBatchSeeds imInfluence imMaskInvert imMaskFeather",
    ideogram:"imPrompt imFormat imWidth imHeight imSteps imSeed imBatchCount imBatchSeeds",
    moss:"imPrompt imFormat imWidth imHeight imSteps imSeed imBatchCount imBatchSeeds imGuidance imNegative"
  };
  const includes=(list,item)=>list.split(" ").includes(item);
  const modes=["t2v","i2v","flf2v","ref2v","viggle"],imageModes=["auto","generate","edit","sheet"];
  const providers=["local","hyperstack","deepinfra_ssh","colab","runpod","modal","deepinfra"];
  const obj=x=>x&&typeof x==="object"&&!Array.isArray(x);
  const exact=(x,keys)=>obj(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
  const id=x=>typeof x==="string"&&x.length>0&&x.length<=256&&!/[\\/\0\r\n]/.test(x);
  const scalar=(name,x)=>{
    const e=$(name);
    if(!e||!["INPUT","SELECT","TEXTAREA"].includes(e.tagName)||e.type==="file")return false;
    if(e.type==="checkbox")return typeof x==="boolean";
    if(["number","range"].includes(e.type))return typeof x==="string"&&x.length<=32&&x.trim()!==""&&Number.isFinite(Number(x));
    if(typeof x!=="string"||x.includes("\0")||x.length>(name==="prompt"?100000:name==="imPrompt"?5000:8000))return false;
    if(e.tagName==="SELECT")return x===""||id(x);
    return true;
  };
  function parse(x){
    if(!exact(x,["stargate_preset","version","kind","family","model","mode","controls","compute","extensions"])||x.stargate_preset!=="generation"||x.version!==2||
       !["video","image"].includes(x.kind)||!Object.hasOwn(map,x.family)||!id(x.model)||!obj(x.controls)||
       !exact(x.compute,["provider","gpu","standard","cache"])||!providers.includes(x.compute.provider)||
       !(x.compute.gpu===""||id(x.compute.gpu))||typeof x.compute.standard!=="boolean"||typeof x.compute.cache!=="boolean"||
       !exact(x.extensions,["adapters","dials","short_edge"]))return null;
    const image=x.kind==="image";
    if(image?(!imageModes.includes(x.mode)||!["qwen","h3image","ideogram","moss"].includes(x.family)):
      (!modes.includes(x.mode)||!["h3","diffusers","vace","ltx25","magi","swap"].includes(x.family)))return null;
    if(image&&x.model!==(x.family==="h3image"?"h3":x.family))return null;
    if(image&&x.mode==="sheet"&&["ideogram","moss"].includes(x.family))return null;
    if(!image&&(x.mode==="viggle")!==(x.family==="swap"))return null;
    if(!Object.keys(x.controls).length||Object.entries(x.controls).some(([k,v])=>!includes(map[x.family],k)||!scalar(k,v)))return null;
    const list=(a,key)=>Array.isArray(a)&&a.length<=32&&a.every(v=>obj(v)&&Object.keys(v).every(k=>[key,"strength",...(key==="id"?["hold"]:[])].includes(k))&&id(v[key])&&
       typeof v.strength==="number"&&Number.isFinite(v.strength)&&Math.abs(v.strength)<=5&&(v.hold===undefined||typeof v.hold==="boolean"));
    const z=x.extensions;
    if(!list(z.adapters,"name")||!list(z.dials,"id")||
       !(z.short_edge===null||[480,576,736].includes(z.short_edge))||
       (x.family!=="h3"&&(z.adapters.length||z.dials.length))||(x.family!=="swap"&&z.short_edge!==null))return null;
    return JSON.parse(JSON.stringify(x));
  }
  const value=e=>e.type==="checkbox"?e.checked:e.value;
  function fields(family){
    const result={};
    for(const k of map[family].split(" ")){
      const e=$(k);
      if(!e||!["INPUT","SELECT","TEXTAREA"].includes(e.tagName)||e.type==="file")continue;
      const v=value(e);
      // An empty numeric control is not a valid value; disabled and unrelated
      // numeric fields need not prevent exporting a valid active draft.
      if(scalar(k,v)&&(e.tagName!=="SELECT"||[...e.options].some(o=>o.value===v)))result[k]=v;
    }
    return result;
  }
  function familyFor(model,mode){
    if(mode==="viggle")return "swap";
    if(window.magiStudio?.isModel(model))return "magi";
    const m=state.models.find(row=>row.name===model);
    if(m?.family==="video-diffusers")return model==="wan_vace_14b"?"vace":model==="ltx25_distilled_22b"?"ltx25":"diffusers";
    if(m&&["minimax-h3","hyperflow"].includes(m.family))return "h3";
    return "";
  }
  function capture(kind){
    const image=kind==="image",model=image?$("imBackend").value:$("modelSelect").value,
      mode=image?document.querySelector('input[name=imMode]:checked')?.value:state.mode;
    const family=image?(model==="h3"?"h3image":model):familyFor(model,mode);
    if(!Object.hasOwn(map,family))throw Error(tr("请先选择模型。","Select a model first."));
    const c=image?imComputeConfig():videoCloud.publicTarget();
    const provider=image?imProvider():c.provider;
    const a=family==="h3"?studioTools.adapters():[],d=family==="h3"?extraVideo.presetDials():[];
    const preset={stargate_preset:"generation",version:2,kind,family,model,mode,controls:fields(family),
      compute:{provider,gpu:provider==="local"?"":c?.gpu||"",standard:provider==="local"||!(c?.tela||c?.standard===false),cache:!!c?.cache},
      extensions:{adapters:a,dials:d,short_edge:family==="swap"?Number($("vgQuality").querySelector(".vq.active")?.dataset.se)||576:null}};
    const checked=parse(preset);if(!checked)throw Error(tr("当前参数不能安全导出。","Current settings cannot be safely exported."));
    return checked;
  }
  function validateFields(p,options=true){
    for(const [k,v] of Object.entries(p.controls)){
      const e=$(k);
      if(!scalar(k,v))throw Error("Invalid field: "+k);
      if(e.tagName==="SELECT"){
        // The model switch may populate adapter/encoder options. Their
        // catalog identities are checked after the exact model is selected.
        if(options&&![...e.options].some(o=>o.value===v))throw Error(tr("参数选项不可用：","Unavailable option: ")+k);
      }else if(["number","range"].includes(e.type)){
        const n=Number(v),min=e.min===""?-Infinity:Number(e.min),max=e.max===""?Infinity:Number(e.max);
        if(!Number.isFinite(n)||n<min||n>max)throw Error(tr("参数超出范围：","Setting out of range: ")+k);
        if(e.step&&e.step!=="any"&&Number(e.step)>0){
          const step=Number(e.step),origin=Number.isFinite(min)?min:0;
          if(Math.abs((n-origin)/step-Math.round((n-origin)/step))>1e-5)throw Error(tr("参数步长不符：","Setting step mismatch: ")+k);
        }
      }
    }
  }
  function checkModel(p){
    if(p.kind==="image"){
      if(![...$("imBackend").options].some(o=>o.value===p.model&&!o.disabled))throw Error(tr("图片模型不存在。","Image model not present."));
      return;
    }
    const m=state.models.find(x=>x.name===p.model);
    if(p.family==="magi"){
      if(!window.magiStudio?.isModel(p.model)||!window.magiStudio.supports(p.mode)||![...$("modelSelect").options].some(x=>x.value===p.model))
        throw Error(tr("MAGI 模型或模式不可用。","MAGI model or mode unavailable."));
    }else if(!m||familyFor(p.model,p.mode)!==p.family||
       (m.family==="video-diffusers"&&!m.modes?.includes(p.mode))||
       (p.family==="h3"&&m.variant!==variantForMode(p.mode))||
       (p.family==="swap"&&m.variant!=="ref2va"))throw Error(tr("模型或模式不存在或不兼容，未套用。","Model or mode is missing/incompatible; not applied."));
    for(const row of p.extensions.adapters)if(!state.loras.some(l=>l.name===row.name&&l.available!==false))
      throw Error(tr("附加 LoRA 不可用：","Additional LoRA unavailable: ")+row.name);
    for(const row of p.extensions.dials)if(!state.paths?.models?.dials?.some(d=>d.id===row.id))
      throw Error(tr("Dial 不可用：","Dial unavailable: ")+row.id);
  }
  function choose(p){
    if(p.kind==="image"){
      $("imBackend").value=p.model;$("imBackend").dispatchEvent(new Event("change",{bubbles:true}));
      const radio=document.querySelector('input[name=imMode][value="'+p.mode+'"]');
      radio.checked=true;radio.dispatchEvent(new Event("change",{bubbles:true}));
      if($("imBackend").value!==p.model||!radio.checked)throw Error(tr("图片模式不可用。","Image mode unavailable."));
    }else{
      state.expertMode=true;applyExpertMode();
      state.mode=p.mode;
      document.querySelectorAll("#modeGroup .seg").forEach(t=>t.classList.toggle("active",t.dataset.mode===p.mode));
      updateModeUI();
      if(p.mode==="viggle"&&Object.hasOwn(p.controls,"swEngine")){
        $("swEngine").value=p.controls.swEngine;$("swEngine").dispatchEvent(new Event("change",{bubbles:true}));
      }
      selectModelForMode(false,p.model,true);updateModelMeta();
      if($("modelSelect").value!==p.model||state.mode!==p.mode)throw Error(tr("无法选择确切模型；没有切换到替代模型。","Could not select exact model; no substitute may be used."));
    }
  }
  function setValues(p){
    validateFields(p,true);
    // Mode/model-dependent controls first, dependent numerical values last.
    const order=Object.keys(p.controls);
    order.sort((a,b)=>(["loraSelect","swEngine","imFormat","vmRes","lvOn","miSteps","swPreset"].includes(a)?0:1)-
      (["loraSelect","swEngine","imFormat","vmRes","lvOn","miSteps","swPreset"].includes(b)?0:1));
    for(const k of order){
      const e=$(k),v=p.controls[k];
      if(e.type==="checkbox")e.checked=v;else e.value=v;
      e.dispatchEvent(new Event("input",{bubbles:true}));e.dispatchEvent(new Event("change",{bubbles:true}));
    }
    // Some paired options dynamically update on change. Restore values once
    // again without triggering another mode change, then recompute readiness.
    for(const k of order){const e=$(k),v=p.controls[k];if(e.type==="checkbox")e.checked=v;else e.value=v;}
    if(p.family==="h3"){studioTools.setAdapters(p.extensions.adapters);extraVideo.setPresetDials(p.extensions.dials);}
    if(p.family==="swap"&&p.extensions.short_edge)$("vgQuality").querySelector('[data-se="'+p.extensions.short_edge+'"]')?.click();
    if(p.kind==="image"){imState.resume=null;imH3LicenseClear();imControls();}
    else{
      window.videoModelStudio?.clearLicense();window.magiStudio?.refresh();updateAdapters();updateMPLabel();modelCheckup();syncGenerateButton();
    }
    for(const [k,v] of Object.entries(p.controls)){
      if(value($(k))!==v)throw Error(tr("参数无法原样恢复：","Setting could not be restored exactly: ")+k);
    }
  }
  function validate(p){
    const parsed=parse(p);if(!parsed)throw Error(tr("无效的完整参数文件。","Invalid full preset."));
    if(state.submitting||state.catalogLoading||imState.job||imState.batch||imState.loading)throw Error(tr("请先完成当前表单操作。","Finish current form operation."));
    checkModel(parsed);validateFields(parsed,false);return parsed;
  }
  function apply(p){
    const parsed=validate(p);
    // Take an in-memory, non-media snapshot for rollback on model-specific
    // control mismatch. No files or remote settings change.
    let before;
    try{before=capture(parsed.kind)}catch{}
    try{choose(parsed);setValues(parsed);}
    catch(e){if(before)try{choose(before);setValues(before)}catch{}throw e;}
    const c=parsed.compute;
    return tr("已应用完整参数。按需选择参考素材，核对运行环境：","Full settings applied. Select media as needed; review runtime: ")+
      c.provider+(c.gpu?" · "+c.gpu:"")+
      tr("。未改变云端连接，未提交任务。",". Cloud connection unchanged; no job submitted.");
  }
  const summaryFields=p=>Object.entries(p.controls).filter(([k])=>!["prompt","imPrompt","xaNegative","imNegative","vmNegative"].includes(k));
  const summary=p=>[p.kind,p.model,p.mode,p.compute.provider,p.compute.gpu,...summaryFields(p).map(([k,v])=>k+"="+v)].filter(Boolean).join(" · ");
  async function exportPreset(kind){
    try{
      const p=capture(kind),text=JSON.stringify(p,null,2)+"\n";
      const h=window.webkit?.messageHandlers?.videoPresetExport;
      if(h){if(!await h.postMessage(text))return false;}
      else{const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([text],{type:"application/json"}));a.download="Stargate-Generation-Preset.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)}
      toast(tr("已导出完整参数；不含参考素材、节点地址与密钥。","Full preset exported; no media, node address or keys."),"success");return true;
    }catch(e){toast(e.message,"error");return false}
  }
  let imPending=null,imImportRevision=0,imReading=false;
  const imagePendingReason=()=>imReading?tr("正在读取图片导入文件，请稍候。","Reading imported image settings; please wait."):tr("图片导入参数尚未应用，请先应用完整参数或放弃预览。","Image settings not applied. Apply full settings or discard the preview first.");
  $("imPresetImport").onclick=()=>$("imPresetFile").click();
  $("imPresetExport").onclick=()=>exportPreset("image");
  $("imPresetFile").onchange=async e=>{
    const file=e.target.files[0];e.target.value="";
    if(!file)return;
    const revision=++imImportRevision;imReading=true;imControls();
    try{
      const data=await sgComposerData.readMetadata(file);
      if(revision!==imImportRevision)return;
      imReading=false;
      if(data?.preset?.version!==2||data.preset.kind!=="image")throw Error(tr("请选择图片完整参数 JSON。","Choose an image full-settings JSON."));
      imPending=data.preset;$("imPresetSummary").textContent=summary(imPending);$("imPresetReview").hidden=false;imControls();$("imPresetApply").scrollIntoView?.({block:"nearest"});$("imPresetApply").focus();
    }catch(e){if(revision===imImportRevision){imReading=false;imControls();imNote(e.message,true)}}
  };
  $("imPresetClose").onclick=()=>{++imImportRevision;imPending=null;imReading=false;$("imPresetReview").hidden=true;imControls()};
  $("imPresetApply").onclick=()=>{
    if(!imPending||imReading||!studioLocale.confirm(tr("应用图片模型、模式和参数？不会上传或生成。","Apply image model, mode and settings? No upload or render.")))return;
    try{imNote(apply(imPending));$("imPresetClose").click()}
    catch(e){imNote(e.message,true)}
  };
  Object.assign(studioEnglish,{"导出完整参数…":"Export preset…","应用完整参数":"Apply full settings","应用完整参数或放弃预览后才可生成。原图片设置尚未改动。":"Apply full settings or discard the preview before rendering. Original image settings remain unchanged."});
  return {parse,capture,validate,apply,summary,summaryFields,exportPreset,imagePending:()=>!!imPending||imReading,imageReading:()=>imReading,imagePendingReason};
})();
