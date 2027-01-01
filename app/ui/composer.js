// Parse only explicitly supported, inert values. Never replay a whole workflow.
const sgComposerData = (() => {
  const samplers = new Set("euler res_multistep euler_ancestral heun dpmpp_2m dpmpp_2m_sde dpmpp_3m_sde uni_pc ddpm lcm".split(" "));
  const valid = (s,max=8000) => typeof s === "string" && s.trim() && s.length<=max && !s.includes("\0");
  const object = x => x && typeof x==="object" && !Array.isArray(x);
  const compose = parts => parts.map(s=>s.trim()).filter(Boolean).join("\n");
  function fromGraph(graph) {
    // ComfyUI API graph. Follow the sampler's positive link only.
    const sampler = Object.values(graph).find(n=>["KSampler","KSamplerAdvanced"].includes(n?.class_type));
    const inputs=sampler?.inputs;
    if (!Array.isArray(inputs?.positive)) return {};
    const pos=graph[inputs.positive[0]], size=graph[inputs.latent_image?.[0]];
    if (pos?.class_type!=="CLIPTextEncode") return {};
    return {prompt:pos.inputs?.text,seed:inputs.seed??inputs.noise_seed,steps:inputs.steps,
      sampler_name:inputs.sampler_name,width:size?.inputs?.width,height:size?.inputs?.height};
  }
  function fromParameters(text) {
    const [prompt]=text.split(/\r?\n(?=Negative prompt:|Steps:)/,2);
    const settings=text.match(/^Steps: [^\r\n]+/m)?.[0]||"";
    const size=settings.match(/\bSize: (\d+)x(\d+)/);
    return {prompt,steps:Number(settings.match(/^Steps: (\d+)/)?.[1]),
      seed:Number(settings.match(/\bSeed: (\d+)/)?.[1]),width:Number(size?.[1]),height:Number(size?.[2]),
      sampler_name:settings.match(/\bSampler: ([^,]+)/)?.[1].toLowerCase().replaceAll(" ","_")};
  }
  function fromTela(tela) {
    const form=tela.form||{}, request=tela.request||{}, result=tela.result||{};
    // Form controls can be numeric strings. Reject arbitrary object coercion.
    const numeric=x=>typeof x==="number"?x:
      typeof x==="string" && /^-?\d{1,12}(?:\.\d{1,12})?$/.test(x.trim()) ? Number(x) : undefined;
    const size=request.size;
    const dimensions=Array.isArray(size) ? size : typeof size==="string"
      ? size.trim().match(/^(\d{2,5})\s*[xX×*]\s*(\d{2,5})$/)?.slice(1) : undefined;
    const seed=[result.seed,request.seed,form.seed].map(numeric)
      .find(v=>Number.isInteger(v) && v>=0 && v<2147483648);
    return {prompt:valid(form.prompt)?form.prompt:request.prompt, seed,
      seconds:numeric(form.sec),length:numeric(request.frames),steps:numeric(form.steps),
      sampler:typeof form.sampler==="string"?form.sampler.trim().toLowerCase():undefined,
      width:numeric(dimensions?.[0]),height:numeric(dimensions?.[1])};
  }
  // A named, inert native preset is deliberately distinct from arbitrary
  // imported media metadata. No file paths, endpoints, permissions, or
  // configuration side effects are accepted.
  function nativePreset(j){
    const exact=(obj,fields)=>object(obj)&&Object.keys(obj).length===fields.length&&fields.every(k=>Object.hasOwn(obj,k));
    if(!exact(j,["stargate_preset","version","model","mode","params","compute","sampling"])||
       j.stargate_preset!=="video"||j.version!==1||j.model!=="wan22_ti2v_5b"||!["t2v","i2v"].includes(j.mode))return null;
    const p=j.params,c=j.compute,a=j.sampling;
    if(!exact(p,["prompt","resolution","portrait","seconds","steps","seed","quality"])||
       !exact(c,["provider","gpu","engine","cache"])||!exact(a,["width","height","fps","cfg","precision","offload"])||
       !valid(p.prompt,4000)||!["preview","480","720"].includes(p.resolution)||typeof p.portrait!=="boolean"||
       !Number.isFinite(p.seconds)||p.seconds<=0||p.seconds>5||!Number.isInteger(p.steps)||p.steps<4||p.steps>60||
       !Number.isInteger(p.seed)||p.seed< -1||p.seed>=2147483648||!(["native","1080"].includes(p.quality)||p.quality==="720"&&p.resolution==="720")||
       c.provider!=="hyperstack"||!(/^[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}$/.test(c.gpu||""))||c.engine!=="standard-cuda"||typeof c.cache!=="boolean"||
       a.fps!==24||a.cfg!==5||a.precision!=="bf16"||a.offload!=="auto-model-cpu")return null;
    const dims={preview:[320,192],480:[832,480],720:[1280,736]}[p.resolution];
    if(a.width!==dims[p.portrait?1:0]||a.height!==dims[p.portrait?0:1])return null;
    return {prompt:p.prompt.trim(),settings:{},preset:{model:j.model,mode:j.mode,params:{...p},compute:{...c},sampling:{...a}}};
  }
  function parse(json) {
    if (!object(json)) return null;
    if(Object.hasOwn(json,"stargate_preset")){
      if(json.stargate_preset==="generation"){
        const preset=window.stargatePreset?.parse(json);
        return preset?{prompt:preset.controls[preset.kind==="image"?"imPrompt":"prompt"]||"",settings:{},preset}:null;
      }
      return nativePreset(json);
    }
    if (object(json.tela_webui)) json=fromTela(json.tela_webui);
    else if (object(json.form) && object(json.request)) json=fromTela(json);
    const j=[json.job,json.metadata,json].find(object), p=[j.params,j.settings,j].find(object);
    let data=p, prompt=p.prompt??p.positive_prompt??j.prompt;
    if (object(prompt)||!prompt) {
      data=typeof p.parameters==="string" ? fromParameters(p.parameters) : fromGraph(prompt||p);
      prompt=data.prompt;
    }
    if (!valid(prompt)) return null;
    const settings={}, {width,height,steps,seed}=data, method=data.sampler_name??data.sampler;
    const seconds=data.seconds??(Number.isInteger(data.length)?data.length/24:undefined);
    if ([width,height].every(n=>Number.isInteger(n)&&n>=256&&n<=2048&&n%32===0)&&width*height<=1344*768) {
      settings.width=width; settings.height=height;
    }
    if (Number.isFinite(seconds)&&seconds>=0.2&&seconds<=15.1) settings.seconds=seconds;
    if (Number.isInteger(seed)&&seed>=-1&&seed<2147483648) settings.seed=seed;
    if (Number.isInteger(steps)&&steps>=2&&steps<=40) settings.steps=steps;
    if (samplers.has(method)) settings.sampler=method;
    return {prompt:prompt.trim(),settings};
  }
  // Read small headers and seek over media payloads, even when moov follows mdat.
  // Both the amount read and the number of file operations are bounded.
  async function readMetadata(file) {
    const limit=1024*1024;
    let budget=limit+65536, reads=0;
    const decoder=new TextDecoder("utf-8",{fatal:true});
    const read=async (start,length)=>{
      if (!Number.isSafeInteger(start+length) || start<0 || length<0 || start+length>file.size ||
          ++reads>1024 || (budget-=length)<0) throw Error("metadata bounds");
      const raw=await file.slice(start,start+length).arrayBuffer();
      if (raw.byteLength!==length) throw Error("metadata truncated");
      return new Uint8Array(raw);
    };
    const jsonAt=async (start,length)=>{
      if (length<2 || length>limit) return null;
      return parse(JSON.parse(decoder.decode(await read(start,length))));
    };
    const be32=(bytes,offset=0)=>new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength).getUint32(offset);
    const tag=header=>String.fromCharCode(...header.subarray(4,8));
    async function mp4(start,end,depth=0) {
      const path=["moov","udta","meta","ilst","\xa9cmt","data"];
      for (let pos=start;pos+8<=end;) {
        const header=await read(pos,8), type=tag(header);
        let size=be32(header), body=pos+8;
        if (size===1) {
          if (body+8>end) return null;
          const big=await read(body,8);
          size=be32(big)*4294967296+be32(big,4);
          body+=8;
        } else if (size===0) size=end-pos;
        const next=pos+size;
        if (!Number.isSafeInteger(next) || next<body || next>end) return null;
        if (type===path[depth]) {
          if (type==="data") {
            // The data atom starts with the content type and locale.
            if (body+8<=next && be32(await read(body,4))===1) {
              const data=await jsonAt(body+8,next-body-8);
              if (data) return data;
            }
          } else {
            const found=await mp4(body+(type==="meta"?4:0),next,depth+1);
            if (found) return found;
          }
        }
        pos=next;
      }
      return null;
    }
    async function png() {
      const signature=[137,80,78,71,13,10,26,10], first=await read(0,8);
      if (!signature.every((v,i)=>first[i]===v)) return null;
      // keyword + terminator, uncompressed flag, method and two empty strings
      const prefix=new TextEncoder().encode("tela_webui\0\0\0\0\0");
      for (let pos=8;pos+12<=file.size;) {
        const header=await read(pos,8), size=be32(header), type=tag(header);
        const next=pos+12+size;
        if (next>file.size || type==="IEND") return null;
        if (type==="iTXt" && size>=prefix.length) {
          const key=await read(pos+8,prefix.length);
          if (prefix.every((v,i)=>key[i]===v)) {
            return jsonAt(pos+8+prefix.length,size-prefix.length);
          }
        }
        pos=next;
      }
      return null;
    }
    try {
      if (!Number.isSafeInteger(file.size) || file.size<=0) return null;
      if (/\.json$/i.test(file.name)) return await jsonAt(0,file.size);
      if (/\.mp4$/i.test(file.name)) return await mp4(0,file.size);
      if (/\.png$/i.test(file.name)) return await png();
    } catch {}
    return null;
  }
  function save(items,name,prompt) {
    name=name.trim(); prompt=prompt.trim();
    if (!valid(name,60)||!valid(prompt)) return null;
    const next=[{name,prompt}, ...items.filter(x=>x.name!==name)];
    return next.length<=100 && new TextEncoder().encode(JSON.stringify({items:next})).length<=131072 ? next : null;
  }
  return {compose,parse,readMetadata,save,valid};
})();

(() => {
  Object.assign(studioEnglish,{
    "提示词工具 · 草稿与模板":"Prompt composer · Drafts & templates",
    "主体与外貌":"Subject and appearance","服饰与配件":"Clothing and accessories",
    "场景与时间":"Setting and time","动作与方向":"Action and direction",
    "镜头与构图":"Camera and framing","光影与色彩":"Lighting and colour",
    "组合为草稿":"Build draft","读取当前提示词":"Copy current prompt",
    "导出完整参数…":"Export full settings…","请先选 Wan 2.2 与已验证的 Hyperstack 标准 CUDA 运行环境，并检查参数。":"Select Wan 2.2 and a verified standard Hyperstack CUDA runtime, then check settings.","已导出参数 · 不包含节点地址、密钥和媒体路径":"Preset exported · no node address, keys or media paths included","应用完整参数":"Apply full settings","将切换模型、模式、提示词及采样参数；单独选择首帧和已验证的 GPU。不会更改云端连接或开始生成。":"Applies model, mode, prompt and sampling settings. Choose the first frame and verified GPU separately. No cloud connection change or render.",
    "Wan 2.2 参数已载入。请单独选择首帧（如适用），并核对计算资源、上传和费用。":"Wan 2.2 settings loaded. Choose a first frame if needed, then review compute, uploads and costs.",
    "Wan 2.2 模型不可用，请先更新模型目录。":"Wan 2.2 unavailable. Refresh the model catalog.",
    "导入参数":"Import metadata","在这里预览和修改草稿":"Preview and edit your draft here",
    "一并应用兼容参数":"Apply compatible settings too",
    "仅预览提示词与可用参数，保留模型、模式和参考素材。":"Preview prompt and compatible settings. Models, mode and references stay unchanged.",
    "追加到提示词":"Append to prompt","替换提示词":"Replace prompt",
    "模板名称":"Template name","保存草稿为模板":"Save draft as template",
    "选择本地模板":"Choose a local template","载入草稿":"Load draft","删除模板":"Delete template",
    "要覆盖同名模板吗？":"Overwrite the existing template?","要删除所选模板吗？":"Delete this template?",
    "请填写草稿，最多 8000 字":"Enter a draft of up to 8,000 characters.",
    "请填写模板名和草稿。上限 100 份，共 128 KiB。":"Enter a name and draft. Limit of 100 templates and 128 KiB combined.",
    "无法读写本地模板":"Could not access local templates.",
    "没有可读取的提示词。请选择含生成参数的 MP4、PNG 或 JSON，参数上限 1 MiB。":"No readable prompt. Choose an MP4, PNG or JSON with generation metadata up to 1 MiB.",
    "将 MP4、PNG 或 JSON 拖到提示词框也可预览参数。仅本机读取，不上传文件。":"Drop an MP4, PNG or JSON on the prompt to preview its settings. Files stay on this device.",
    "当前模式或加速设置不支持部分参数，已跳过":"Some settings were skipped due to the current mode or accelerator."
  });
  const box=document.createElement("details");
  box.className="sgAdvanced";
  box.innerHTML=`
    <summary>提示词工具 · 草稿与模板</summary>
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px">
      ${["主体与外貌","服饰与配件","场景与时间","动作与方向","镜头与构图","光影与色彩"].map(label=>
        `<input class="input sm" style="min-width:0;width:100%" data-composer-field maxlength="1000" placeholder="${label}" aria-label="${label}">`).join("")}
    </div>
    <div class="sgLine"><button type="button" class="text-btn" id="scmBuild">组合为草稿</button>
      <button type="button" class="text-btn" id="scmRead">读取当前提示词</button>
      <button type="button" class="text-btn" id="scmImport">导入参数</button>
      <button type="button" class="text-btn" id="scmExportVideoPreset">导出完整参数…</button>
      <input id="scmFile" type="file" accept=".mp4,.png,.json,video/mp4,image/png,application/json" hidden></div>
    <div id="scmPreset" hidden><p class="preset-pending" role="status">导入参数已读取 · 尚未应用</p><p id="scmPresetSummary" class="sgMuted"></p><p class="sgMuted">当前工作台仍使用原模型和提示词。应用完整参数或放弃预览后才可生成。应用不会更改云端连接、上传素材或开始任务。</p><div class="sgLine"><button type="button" class="inspiration-btn" id="scmApplyVideoPreset">应用完整参数</button><button type="button" class="text-btn" id="scmDiscardVideoPreset">放弃预览</button></div></div>
    <div class="sgMuted">将 MP4、PNG 或 JSON 拖到提示词框也可预览参数。仅本机读取，不上传文件。</div>
    <div class="sgLine"><select class="select sm" id="scmList" aria-label="选择本地模板"></select>
      <button type="button" class="text-btn" id="scmLoad">载入草稿</button>
      <button type="button" class="text-btn" id="scmDelete">删除模板</button></div>
    <textarea id="scmDraft" class="prompt" style="min-height:88px;height:100px" maxlength="8000" placeholder="在这里预览和修改草稿"></textarea>
    <div class="sgLine"><input id="scmName" class="input sm" style="min-width:0;flex:1" maxlength="60" placeholder="模板名称">
      <button type="button" class="text-btn" id="scmSave">保存草稿为模板</button></div>
    <div id="scmMeta" hidden><div class="sgMuted" id="scmSummary"></div>
      <label><input id="scmApply" type="checkbox"> 一并应用兼容参数</label></div>
    <div class="sgMuted">仅预览提示词与可用参数，保留模型、模式和参考素材。</div>
    <div class="sgLine"><button type="button" class="inspiration-btn" id="scmAppend">追加到提示词</button>
      <button type="button" class="text-btn" id="scmReplace">替换提示词</button></div>`;
  $("prompt").closest("section").append(box);
  const {readMetadata,compose,save,valid}=sgComposerData;
  const draft=$("scmDraft"),list=$("scmList"),name=$("scmName"),field=$("prompt");
  let settings={},items=[],busy=false,loaded=false,preset=null,reading=false;
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const reason=()=>reading?tr("正在读取导入文件，请稍候。","Reading imported settings; please wait."):tr("导入参数尚未应用，请先应用完整参数或放弃预览。","Imported settings are not applied. Apply full settings or discard the preview first.");
  const jump=document.createElement("button");
  jump.type="button";jump.className="text-btn";jump.id="scmPendingJump";jump.hidden=true;
  jump.textContent="查看待应用的导入参数";$("workflowReady").after(jump);
  function reveal(){box.open=true;if(preset){$("scmApplyVideoPreset").scrollIntoView?.({block:"nearest"});$("scmApplyVideoPreset").focus();}}
  jump.onclick=reveal;
  function pendingChanged(){
    const on=!!preset||reading;
    $("scmPreset").hidden=!preset;jump.hidden=!preset;
    $("scmApplyVideoPreset").disabled=reading;
    for(const id of ["scmAppend","scmReplace","scmBuild","scmRead","scmExportVideoPreset"])$(id).disabled=on;
    sync();syncGenerateButton();
  }
  function clearPending(){preset=null;reading=false;pendingChanged();}
  window.videoPresetPreview={pending:()=>!!preset||reading,reading:()=>reading,reason,reveal};

  function stage(prompt,meta={},title="",native=null) {
    if (!native&&!valid(prompt)) return toast("请填写草稿，最多 8000 字","error");
    draft.value=prompt;
    name.value=title;
    settings=meta;preset=native;
    $("scmPreset").hidden=!preset;
    $("scmPresetSummary").textContent=preset?.version===2?window.stargatePreset.summary(preset):preset?[preset.model,preset.mode,preset.sampling.width+" × "+preset.sampling.height+" @24fps",
      preset.params.seconds+"s",preset.params.steps+" steps","CFG 5 · BF16 · Auto CPU offload",
      preset.compute.provider+" · "+preset.compute.gpu+" · Standard CUDA",preset.params.quality==="720"?"1280×720 crop (no upscale)":preset.params.quality].join(" · "):"";
    $("scmSummary").textContent=Object.entries(meta).map(([k,v])=>k+" "+v).join(" · ");
    $("scmMeta").hidden=!Object.keys(meta).length;
    $("scmApply").checked=false;pendingChanged();
  }
  $("scmBuild").onclick=()=>stage(compose([...box.querySelectorAll("[data-composer-field]")].map(el=>el.value)));
  $("scmRead").onclick=()=>stage(field.value);
  $("scmImport").onclick=()=>$("scmFile").click();
  $("scmExportVideoPreset").onclick=()=>window.stargatePreset.exportPreset("video");
  let importRevision=0;
  $("scmDiscardVideoPreset").onclick=()=>{++importRevision;clearPending();toast(tr("已放弃完整参数预览；原工作台未改动。","Preset preview discarded; original form unchanged."),"success")};
  async function previewFile(file) {
    if (!file) return;
    const revision=++importRevision;reading=true;pendingChanged();
    let data;try{data=await readMetadata(file)}catch{}
    if (revision!==importRevision) return;
    reading=false;pendingChanged();
    if (!data) return toast("没有可读取的提示词。请选择含生成参数的 MP4、PNG 或 JSON，参数上限 1 MiB。","error");
    if(data.preset?.version===2&&data.preset.kind!=="video")return toast(tr("请在图片生成工作台导入这份图片参数。","Open Image Studio to import this image preset."),"error");
    stage(data.prompt,data.settings,"",data.preset||null);
    box.open=true;
    if(preset)reveal();else draft.focus();
  }
  $("scmFile").onchange=e=>{
    const file=e.target.files[0]; e.target.value="";
    previewFile(file);
  };
  field.addEventListener("dragover",e=>{
    if (!isFileDragGlobal(e)) return;
    e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect="copy";
  });
  field.addEventListener("drop",e=>{
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault(); e.stopPropagation();
    previewFile(e.dataTransfer.files[0]);
  });
  function apply(s) {
    if (!Object.keys(s).length) return;
    if (state.mode==="viggle") return toast("当前模式或加速设置不支持部分参数，已跳过","");
    if (s.width) setDims([s.width,s.height]);
    if (s.seconds) restoreTiming(s);
    if (s.seed!==undefined) $("seed").value=s.seed;
    const steps=$("steps"),sampler=$("sampler");
    if (s.steps && state.expertMode && !steps.disabled && !$("loraSelect").value &&
        s.steps<=Number(steps.max) && (state.currentModel?.family!=="hyperflow" || [4,6,8].includes(s.steps))) {
      steps.value=s.steps; steps.dispatchEvent(new Event("input"));
    }
    if (s.sampler && state.expertMode && !sampler.disabled && !$("loraSelect").value &&
        state.currentModel?.family!=="hyperflow" && [...sampler.options].some(o=>o.value===s.sampler&&!o.disabled)) {
      sampler.value=s.sampler; sampler.dispatchEvent(new Event("change"));
    }
    if ((s.steps && Number(steps.value)!==s.steps)||(s.sampler && sampler.value!==s.sampler))
      toast("当前模式或加速设置不支持部分参数，已跳过","");
  }
  function insert(append) {
    if(preset||reading)return toast(reason(),"error");
    const text=compose([append?field.value:"",draft.value]);
    if (!valid(draft.value)||!valid(text)) return toast("请填写草稿，最多 8000 字","error");
    field.value=text; field.dispatchEvent(new Event("input",{bubbles:true}));
    if ($("scmApply").checked) apply(settings);
    $("scmApply").checked=false;
    field.focus();
  }
  $("scmApplyVideoPreset").onclick=()=>{
    if(!preset||reading)return;
    if(state.submitting||state.catalogLoading)return toast(tr("当前模型列表或任务正在准备，请稍候再应用。","Wait for the current model refresh or submission before applying."),"error");
    if(preset.version===2){
      if(!studioLocale.confirm("将切换模型、模式、提示词及采样参数；单独选择首帧和已验证的 GPU。不会更改云端连接或开始生成。"))return;
      try{
        if(preset.kind!=="video")throw Error(document.documentElement.lang==="en"?"Open Image Studio to import this image preset.":"请在图片生成工作台导入这份图片参数。");
        const p={...preset,controls:{...preset.controls,prompt:draft.value}};
        const message=window.stargatePreset.apply(p);clearPending();toast(message,"success");
      }catch(e){toast(e.message,"error")}
      return;
    }
    if(!valid(draft.value,4000))return;
    if(!state.models.some(m=>m.name===preset.model&&m.family==="video-diffusers"))
      return toast("Wan 2.2 模型不可用，请先更新模型目录。","error");
    if(!studioLocale.confirm("将切换模型、模式、提示词及采样参数；单独选择首帧和已验证的 GPU。不会更改云端连接或开始生成。"))return;
    const p=preset;
    reuseSettings({...p.params,prompt:draft.value.trim(),mode:"diffusers_video",model:p.model,preset_mode:p.mode});
    if($("modelSelect").value!==p.model||state.mode!==p.mode)return toast("Wan 2.2 模型不可用，请先更新模型目录。","error");
    clearPending();toast("Wan 2.2 参数已载入。请单独选择首帧（如适用），并核对计算资源、上传和费用。","success");
  };
  $("scmAppend").onclick=()=>insert(true);
  $("scmReplace").onclick=()=>insert(false);
  function sync() {
    $("scmLoad").disabled=!!preset||reading||busy||!loaded||list.value==="";$("scmDelete").disabled=busy||!loaded||list.value==="";
    $("scmSave").disabled=busy||!loaded;
  }
  async function templates(next) {
    if (busy) return;
    busy=true; loaded=false; sync();
    try {
      const data=await api("/api/templates",next?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({items:next})}:undefined);
      items=next||data.items;
      if (!Array.isArray(items)) throw Error();
      list.replaceChildren(new Option("选择本地模板",""));
      items.forEach((item,i)=>{const opt=new Option(item.name,String(i));opt.setAttribute("translate","no");list.add(opt)});
      loaded=true;
      if (next && next[0]?.name===name.value.trim()) list.value="0";
    } catch { toast("无法读写本地模板","error"); }
    finally {busy=false;sync()}
  }
  list.onchange=sync;
  $("scmSave").onclick=()=>{
    const next=save(items,name.value,draft.value);
    if (!next) return toast("请填写模板名和草稿。上限 100 份，共 128 KiB。","error");
    if (next.length!==items.length||studioLocale.confirm("要覆盖同名模板吗？")) templates(next);
  };
  $("scmLoad").onclick=()=>{if(preset||reading)return toast(reason(),"error");const item=items[list.value]; if(item) stage(item.prompt,{},item.name)};
  $("scmDelete").onclick=()=>{
    if (list.value!=="" && studioLocale.confirm("要删除所选模板吗？")) templates(items.filter((_,i)=>String(i)!==list.value));
  };
  box.addEventListener("toggle",()=>{if(box.open) templates()});
  Object.assign(studioEnglish,{"导入参数已读取 · 尚未应用":"Imported settings · not applied","当前工作台仍使用原模型和提示词。应用完整参数或放弃预览后才可生成。应用不会更改云端连接、上传素材或开始任务。":"The workbench still uses its original model and prompt. Apply full settings or discard this preview before rendering. Applying does not change cloud connections, upload media or start tasks.","放弃预览":"Discard preview","查看待应用的导入参数":"Review pending imported settings"});
  sync();
})();
