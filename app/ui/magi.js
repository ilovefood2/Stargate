// One reviewed job per click. Switching the model never switches compute.
window.magiStudio=(()=>{
  if(!$("modelSelect"))return {};
  const ID="magi2_int8",QTIP="magi2_qtip_2bit";
  const tiers=new Map([
    [ID,{label:"INT8 8bit",use:"极致画质",gb:"506.21"}],
    ["magi2_w4a8",{label:"W4A8 4bit",use:"高画质",gb:"295.35"}],
    [QTIP,{label:"QTIP 2bit",use:"快速预览",gb:"157.64"}],
  ]);
  const isModel=id=>tiers.has(id);
  const supports=mode=>["t2v","i2v","ref2v"].includes(mode);
  const active=()=>isModel($("modelSelect").value);
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const dialog=document.createElement("dialog");
  dialog.id="magiStudio";
  dialog.setAttribute("aria-labelledby","mgTitle");
  dialog.innerHTML=`
  <form id="mgForm" class="mgForm">
    <header><div><small id="mgCompute"></small><h2 id="mgTitle">MAGI-2</h2></div>
      <button type="button" id="mgExample" title="只填入提示词和参数，待你确认后才会运行">填入 1 秒测试</button>
      <button type="button" id="mgChange">计算资源</button>
      <button type="button" id="mgClose" aria-label="关闭">×</button>
    </header>
    <nav><button type="button" id="mgGen">生成新片</button><button type="button" id="mgPolish">用 H3 精修原片</button></nav>
    <label id="mgPrecisionRow">主模型精度<select id="mgPrecision"></select></label>
    <section id="mgSource" hidden>
      <label>已完成的 MAGI-2 视频<select id="mgMovie"></select></label>
      <div class="mgGrid"><label>目标画幅<select id="mgTarget"><option value="1080">高清 · 约 1080p</option><option value="720">预览 · 约 720p</option></select></label>
        <label>去噪强度<input id="mgStrength" type="number" min="0.1" max="0.35" step="0.01" value="0.18"></label>
        <label>精修步数<select id="mgH3Steps"><option>3</option><option selected>4</option><option>5</option></select></label></div>
      <p>FL2VA INT8 · 24 fps · 等速。只上传无声画面，原声在 Mac 上合入。强度越高，人物和道具越可能变化。</p>
    </section>
    <section id="mgPlan">
      <div class="mgGrid">
        <label>生成方式<select id="mgMode"><option value="t2v">文生视频</option><option value="i2v">首帧生视频</option><option value="ref2v">多素材参考</option></select></label>
        <label>画幅<select id="mgAspect"><option>16:9</option><option>9:16</option><option>1:1</option><option>4:3</option><option>3:4</option><option>21:9</option></select></label>
        <label>采样分辨率<select id="mgRes"><option value="352">352p</option><option value="480">480p</option><option value="540">540p</option><option value="720">720p</option></select></label>
        <label>时长（秒）<input id="mgSec" type="number" min="0" step="any" required value="3"></label>
        <label>帧率<select id="mgFps"><option>12.5</option><option selected>25</option><option>24</option><option>30</option></select></label>
        <label>采样步数<select id="mgSteps"><option>4</option><option selected>6</option><option>8</option><option value="16">16 · 无 LoRA</option></select></label>
      </div>
      <div class="mgLine">
        <label id="mgPowerLabel">DMD2 V3 强度<input id="mgPower" type="number" min="0.1" max="1.5" step="0.05" value="1"></label>
        <label><input type="checkbox" id="mgSecond"> 1.5× 二次采样</label>
        <label id="mgAudioLabel"><input type="checkbox" id="mgAudio"> 包含参考视频原声</label>
      </div>
      <p id="mgMedia"></p>
    </section>
    <label>提示词<textarea rows="4" id="mgPrompt" required maxlength="8000" placeholder="写明人物、动作、运镜和声音。多素材参考可使用 @Image1、@Video1、@Audio1。"></textarea></label>
    <div class="mgLine"><label>种子<input id="mgSeed" type="number" min="-1" max="2147483647" value="-1"></label><span id="mgDims" class="mgDims"></span></div>
    <p id="mgNote"></p><div id="mgError" class="mgError" role="alert"></div>
    <footer><small>个人非商业用途 · 原片单独保留</small><button id="mgSubmit" type="submit">检查任务</button></footer>
  </form>`;
  document.body.append(dialog);
  for(const [id,tier] of tiers)$("mgPrecision").add(new Option(tier.label+" · "+tier.use+" · "+tier.gb+" GB",id));
  // The selected expert model is the single MAGI entry. The optional standalone
  // draft/refinement dialog shares validation and model IDs; opening it from a
  // history item does not replace the workbench's references.
  const panel=document.createElement("section");
  panel.id="mgInline";panel.className="section";panel.hidden=true;
  panel.innerHTML=`<div class="section-head"><span class="sec-num">04</span><h2 id="miTitle">MAGI-2</h2>
    <button type="button" id="miChange" class="text-btn">计算资源</button></div>
    <form id="miForm" class="mgForm"></form>`;
  const inlineForm=panel.querySelector("form");
  for(const source of [$("mgPlan"),$("mgSeed").parentElement.parentElement,$("mgNote"),$("mgError")]){
    const copy=source.cloneNode(true);
    for(const el of [copy,...copy.querySelectorAll("[id]")])if(el.id)el.id="mi"+el.id.slice(2);
    inlineForm.append(copy);
  }
  inlineForm.querySelector("#miMode").closest("label").remove();
  $("secParams").after(panel);
  const summary=document.createElement("button");
  summary.type="button";summary.id="miSummary";summary.hidden=true;
  summary.onclick=()=>panel.scrollIntoView({block:"nearest"});
  const status=document.createElement("p");
  status.id="miStatus";status.hidden=true;status.setAttribute("role","status");
  const tools=document.createElement("button");
  tools.type="button";tools.id="miTools";tools.className="text-btn";tools.hidden=true;
  tools.textContent="独立草稿 / H3 精修";
  tools.title="打开独立 MAGI-2 草稿与 H3 精修窗口，不改变当前工作台的素材";
  $("modelSelect").after(summary,status,tools);
  $("refImages").parentElement.addEventListener("change",()=>workbench.refresh());
  $("miChange").onclick=()=>$("computeButton").click();

  function editor(inline){
    const el=id=>$((inline?"mi":"mg")+id);
    const val=id=>el(id).value, num=id=>+val(id);
    const currentMode=()=>inline?state.mode:val("Mode");
    const model=()=>inline?$("modelSelect").value:val("Precision");
    let refine=false,local=false,loading=false,localStatus={},saved=null,busy=false;
    function media(){
      const mode=currentMode();
      if(mode==="t2v")return {images:[],videos:[],audios:[]};
      if(saved && saved.magi_mode===mode && saved.refs)return saved.refs;
      const refs=state.refAssets||{};
      const paths=k=>(refs[k]||[]).map(x=>x.path).filter(Boolean);
      if(mode==="i2v")return {images:[uploaded.first||(!inline&&paths("images")[0])].filter(Boolean),videos:[],audios:[]};
      return {images:paths("images"),videos:paths("videos"),audios:paths("audios")};
    }
    function dimensions(){
      const [a,b]=val("Aspect").split(":").map(Number);
      const area={352:640*352,480:832*480,540:896*512,720:1280*720}[num("Res")];
      const snap=x=>{const t=x/16,n=Math.floor(t);return 16*(t-n===.5?n+n%2:Math.round(t));};
      return [Math.sqrt(area*a/b),Math.sqrt(area*b/a)].map(x=>el("Second").checked?snap(1.5*snap(x)):snap(x));
    }
    function referenceError(r){
      if(refine||currentMode()!=="ref2v"||r===saved?.refs)return "";
      if(state.refAssets.videos.some(x=>x.audioPath))return "MAGI-2 不支持绑定音轨，请解绑并添加为独立音频。";
      if(state.refAssets.images.some(x=>x.promptOnly))return "MAGI-2 不支持仅提示图片，请取消勾选后再生成。";
      return "";
    }
    let blocked=false,revision=0;
    function refresh(){
      if(inline&&!active())return;
      const cloud=window.stargateCompute;
      local=cloud.provider()==="local";
      const tier=tiers.get(model());
      const cloudOnly=local && model()!==QTIP;
      const validCloud=cloud.provider()==="hyperstack"&&!cloud.tela();
      const compute=local?tr("Mac · MPS 实验模式","Mac · MPS preview"):validCloud?"Hyperstack · CUDA":tr("当前计算资源不支持","Unsupported compute");
      if(inline){
        el("Title").textContent="MAGI-2 · "+tier.label;
      }else{
        el("Compute").textContent=compute;
        el("PrecisionRow").hidden=refine;
        el("Plan").hidden=refine;el("Source").hidden=!refine;
        el("Gen").setAttribute("aria-pressed",!refine);el("Polish").setAttribute("aria-pressed",refine);
      }
      el("PowerLabel").hidden=num("Steps")===16;
      const r=media(),[w,h]=dimensions();
      el("AudioLabel").hidden=currentMode()!=="ref2v"||!r.videos.length;
      el("Media").textContent=currentMode()==="t2v"?"仅使用提示词，不读取工作台素材。":
          currentMode()==="i2v"&&inline?"只使用上方的首帧图。":
          currentMode()==="i2v"?(r.images.length?"使用首帧图，未指定时取第一张参考图。":"请先在工作台添加首帧或参考图。"):
          inline?"多素材参考 · 最多 9 张图片、3 段视频、3 段独立音频。":
          (saved?.refs===r?"复用历史素材":"来自工作台参考栏")+" · "+r.images.length+" 张图片 · "+r.videos.length+" 段视频 · "+r.audios.length+" 段音频";
      el("Dims").textContent=refine?"H3 · 24 fps · 32 像素对齐":w+" × "+h+" · "+val("Fps")+" fps";
      el("Note").textContent=refine?"精修单独排队，确认前可查看画布和模型下载量。":
        local&&!cloudOnly?(loading?"正在检查本机环境…":
          localStatus.ready?"本机从磁盘逐层读取，建议先试 352p、1 秒。":
          localStatus.message||""):
        "首次下载约 "+tier.gb+" GB · 确认后仅下载到云端节点 · 开启缓存可复用公共文件";
      if(!refine&&num("Sec")>(local?5:15))el("Note").textContent+=tr(" · 自动分段，生成前逐段核对。"," · Auto-split and review before rendering.");
      let err="";
      if(inline&&!supports(currentMode()))err="MAGI-2 仅支持文生、首帧和参考生成。";
      else if(cloudOnly&&!refine)err="INT8 和 W4A8 需在计算资源中选择 Hyperstack SSH，关闭原生 tela。Mac 仅支持 QTIP 2bit。";
      else if(!validCloud && (!local||refine))err="请在计算资源中选择 Hyperstack SSH 并关闭原生 tela。";
      else if(refine&&!val("Movie"))err="请先生成一条 MAGI-2 视频。";
      else if(local && !localStatus.ready)err=loading?"":"本机模型或环境未就绪。可切换到 Hyperstack SSH，关闭原生 tela。";
      else if(!refine && local&&(num("Res")>480||el("Second").checked))err="Mac 实验模式最多 480p，仅单次采样。";
      else if(!refine&&(w*h>2100000||Math.max(w,h)>2048))err="请降一档分辨率或关闭二次采样。";
      else if(!refine&&r.videos.length>3)err="MAGI-2 最多支持 3 段参考视频。";
      else if(!refine&&currentMode()!=="t2v"&&!Object.values(r).some(x=>x.length))err="请先在主工作台添加对应素材。";
      err ||= referenceError(r);
      el("Error").textContent=err;
      blocked=!!err||(local&&loading);
      if(inline){
        summary.textContent=(validCloud?$("computeValue")?.textContent||compute:compute)+" · "+w+" × "+h+" · "+val("Sec")+" s · "+val("Steps")+tr(" 步"," steps")+"  ↓";
        status.textContent=err;
        status.hidden=!err;
        summary.classList.toggle("warning",!!err);
        summary.title=err||el("Dims").textContent;
        syncGenerateButton();
      }else{
        el("Submit").disabled=busy||blocked;
        el("Submit").textContent=busy?"正在准备…":local?"在 Mac 开始生成":"生成 MAGI-2 视频（云端）";
      }
      el("Form").querySelectorAll("section input,section select").forEach(x=>x.disabled=x.closest("section").hidden||x.closest("label").hidden);
    }
    function selectMovie(){
      const src=state.history.find(x=>x.name===val("Movie"))?.settings;
      if(src)el("Prompt").value=src.prompt.replace(/@(Image|Video|Audio|图片|视频|音频)\s*\d+|<(Picture|Video|Audio)\s*\d+>/gi,"").trim();
    }
    async function check(){
      const token=++revision;
      loading=window.stargateCompute.provider()==="local";localStatus={};
      refresh();
      if(!loading)return;
      let result;
      try{result=await api("/api/magi2-status");}
      catch(e){result={message:e.message};}
      if(token!==revision)return;
      localStatus=result;loading=false;refresh();
    }
    function fill(s={}){
      saved=inline?null:s;refine=!inline&&!!s.magi_refine_source;
      if(!inline)el("Precision").value=isModel(s.model)?s.model:active()?$("modelSelect").value:val("Precision")||ID;
      const mac=window.stargateCompute.provider()==="local";
      for(const [id,value] of Object.entries({Mode:s.magi_mode||"t2v",Aspect:s.aspect||"16:9",Res:s.resolution||(mac?352:480),
          Fps:s.fps||25,Sec:refine?3:(s.seconds||(mac?1:3)),Steps:refine?6:(s.steps||6),Power:s.magi_lora||1,
          Prompt:s.prompt||$("prompt")?.value||"",Seed:s.seed??-1,Strength:s.magi_denoise||.18,Target:s.magi_target||1080,H3Steps:refine?s.steps:4}))if(el(id))el(id).value=value;
      el("Second").checked=!!s.magi_second;el("Audio").checked=!!s.video_audio;
    }
    async function open(s={}){
      fill(s);
      const movies=state.history.filter(x=>x.settings?.mode==="magi2"&&isModel(x.settings.model));
      el("Movie").replaceChildren(...movies.map(x=>new Option(x.name+" · "+tiers.get(x.settings.model).label+" · "+x.settings.width+" × "+x.settings.height,x.name)));
      if(refine)el("Movie").value=s.magi_refine_source;
      if(!dialog.open)dialog.showModal();
      await check();
    }
    if(!inline){
      el("Gen").onclick=()=>{refine=false;refresh();};
      el("Example").onclick=()=>open({model:model(),magi_mode:"t2v",seconds:1,resolution:352,steps:6,magi_lora:1,
        fps:25,seed:261231,prompt:"A continuous cinematic macro shot. A bright orange paper pinwheel on a thin wooden stem begins to spin gently in a breeze above green grass, soft golden evening light, shallow focus. Fixed camera. Only the subtle natural sound of wind and the soft rustle of paper."});
      el("Polish").onclick=()=>{refine=true;selectMovie();refresh();};
      el("Movie").onchange=selectMovie;
      el("Mode").onchange=()=>{saved=null;refresh();};
      el("Close").onclick=()=>dialog.close();
      el("Change").onclick=()=>{dialog.close();$("computeButton").click();};
    }
    el("Form").oninput=el("Form").onchange=refresh;
    el("Form").onsubmit=e=>{e.preventDefault();return inline?generate():submit();};
    function draft(forBoard=false){
      if(!el("Form").checkValidity()||!val("Seed")||!refine&&(!val("Sec")||num("Steps")!==16&&!val("Power")))
        throw Error("请检查 MAGI-2 采样参数");
      const params={prompt:(inline?$("prompt").value:val("Prompt")).trim(),seed:num("Seed"),duration_mode:"manual"};
      if(!forBoard&&!params.prompt)throw Error("请填写提示词");
      const refs=media(),error=referenceError(refs);
      if(error)throw Error(error);
      if(!forBoard&&params.prompt.length>8000)throw Error("请填写提示词，最多 8000 字");
      if(refine)Object.assign(params,{mode:"t2v",magi_refine_source:val("Movie"),magi_target:num("Target"),magi_denoise:num("Strength"),steps:num("H3Steps")});
      else Object.assign(params,{mode:"magi2",magi_mode:currentMode(),aspect:val("Aspect"),resolution:num("Res"),seconds:num("Sec"),
        fps:num("Fps"),steps:num("Steps"),magi_lora:num("Steps")===16?0:num("Power"),magi_second:el("Second").checked,
        refs,video_audio:currentMode()==="ref2v"&&refs.videos.length>0&&el("Audio").checked});
      return {model:refine?"minimax_h3_fl2va_pruned_int8_convrot.safetensors":model(),params};
    }
    async function submit(){
      if(inline&&window.videoPresetPreview?.pending?.()){window.videoPresetPreview.reveal();return toast(window.videoPresetPreview.reason(),"error");}
      if(busy||state.submitting||state.catalogLoading||state.activeJobs.length>=8)return;
      refresh();
      if(blocked){if(inline)toast(el("Error").textContent||"正在准备…","error");return;}
      try{
        window.requireMediaReady?.();
        const request=draft();
        busy=true;state.submitting=true;refresh();
        if(!refine&&request.params.seconds>(local?5:15)){
          const id=await stargateBoard.queueLong(request);
          if(id&&!inline)dialog.close();
          return id;
        }
        const result=await window.stargateCompute.submit(request);
        if(!result.job_id)throw Error(result.error||"未返回任务编号");
        state.currentJob=result.job_id;state.activeJobs.push(result.job_id);
        addGenPlaceholder(result.job_id,(refine?"H3 精修 · ":"MAGI-2 · ")+request.params.prompt);
        startJobPolling();if(!inline)dialog.close();toast("已加入生成队列","success");
        return result.job_id;
      }catch(e){el("Error").textContent=e.message;if(inline)toast(e.message,"error");}
      finally{
        busy=false;state.submitting=false;syncGenerateButton();
        if(!inline){
          el("Submit").disabled=blocked;
          el("Submit").textContent=local?"在 Mac 开始生成":"生成 MAGI-2 视频（云端）";
        }
      }
    }
    return {open,fill,check,refresh,submit,draft,assetRefs:()=>saved?.refs,blocked:()=>blocked};
  }
  const modal=editor(false),workbench=editor(true);
  tools.onclick=()=>modal.open();
  let initialized=false,lastH3=null;
  function rememberH3(){
    const model=state.currentModel;
    if(!model)return;
    lastH3={model:model.name,mode:state.mode,steps:$("steps").value,adapter:$("loraSelect").value,
      strength:$("loraStrength").value,sampler:$("sampler").value};
  }
  function resumeH3(model){
    const last=lastH3;
    lastH3=null;
    if(!last||model?.name!==last.model||state.mode!==last.mode||!state.expertMode)return;
    const adapter=$("loraSelect");
    if(![...adapter.options].some(o=>o.value===last.adapter&&!o.disabled))return;
    adapter.value=last.adapter;
    $("sampler").value=last.sampler;
    $("steps").value=$("stepsVal").textContent=last.steps;
    $("loraStrength").value=last.strength;
    $("loraStrengthVal").textContent=Number(last.strength).toFixed(2);
    updateAdapters();
  }
  function addOption(select){
    const group=document.createElement("optgroup");
    group.label="Sand.ai";
    for(const [id,tier] of tiers)group.append(new Option("MAGI-2 · "+tier.label+" · "+tier.use,id));
    select.append(group);
  }
  function sync(){
    const selected=active(),changed=selected!==document.body.classList.contains("magi-active");
    document.body.classList.toggle("magi-active",selected);
    panel.hidden=summary.hidden=tools.hidden=!selected;
    if(!selected)status.hidden=true;
    if(selected){
      if(changed)rememberH3();
      state.currentModel=null;
      if(!initialized){workbench.fill();initialized=true;}
      if(changed)workbench.check();else workbench.refresh();
    }else if(changed)syncGenerateButton();
    if(changed&&state.mode==="ref2v")renderRefs();
    return selected;
  }
  function restore(s){
    if(!isModel(s.model))throw Error("无法识别这条 MAGI-2 作品的模型精度");
    if(!supports(s.magi_mode)||!state.expertMode||!$("modelSelect").querySelector('option[value="'+s.model+'"]'))return modal.open(s);
    const mode=s.magi_mode;
    restoreVideoMedia({mode,image_path:s.refs?.images?.[0],refs:mode==="ref2v"?{...s.refs,videos:s.refs.videos.map(video=>({video}))}:null});
    state.mode=mode;
    document.querySelectorAll(".seg").forEach(t=>t.classList.toggle("active",t.dataset.mode===mode));
    workbench.fill(s);initialized=true;updateModeUI();selectModelForMode(true,s.model);
    $("prompt").value=s.prompt;
    $("prompt").dispatchEvent(new Event("input",{bubbles:true}));
  }
  window.addEventListener("computechange",()=>{if(active())workbench.check()});
  return {id:ID,isModel,active,supports,addOption,sync,restore,resumeH3,open:modal.open,refresh:workbench.refresh,
    blocked:workbench.blocked,submit:workbench.submit,draft:workbench.draft,assetRefs:()=>[modal.assetRefs(),workbench.assetRefs()]};
})();
