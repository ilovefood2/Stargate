// These pipelines use their own model snapshots and parameters, not H3 controls.
window.videoModelStudio=(()=>{
  const pick=$("modelSelect"), panel=document.createElement("div"), license=document.createElement("div");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  panel.id="videoFamilyPanel";panel.hidden=true;
  panel.innerHTML=`<div class="vm-grid">
    <label>采样分辨率<select id="vmRes" class="select sm"><option value="preview">Preview · 320 × 192</option><option value="480">480p · 832 × 480</option><option value="720">720 class · 1280 × 704</option></select></label>
    <label>画幅<select id="vmAspect" class="select sm"><option value="landscape">横屏</option><option value="portrait">竖屏</option></select></label>
    <label>时长（秒）<input id="vmSec" class="input sm" type="number" min="1" max="5" step="1" value="3"></label>
    <label>采样步数<input id="vmSteps" class="input sm" type="number" min="4" max="60" step="1" value="30"></label>
    <label>随机种子<input id="vmSeed" class="input sm" type="number" min="-1" max="2147483647" value="-1"></label>
    <label>导出规格<select class="select sm" id="vmQuality"><option value="native">原始尺寸</option><option value="1080">1080p · 裁剪</option></select></label>
    </div><p id="vmInfo" class="info-note"></p><p id="vmError" role="status" class="vm-error"></p>`;
  $("secParams").querySelector(".section-head").after(panel);
  license.id="videoLicense";license.hidden=true;
  license.innerHTML='<p id="vmLicenseText" class="info-note"></p><label class="vm-license-check"><input id="vmLicenseCheck" type="checkbox"><span id="vmLicenseLabel"></span></label>';
  $("activeModelPath").after(license);
  Object.assign(studioEnglish,{"横屏":"Landscape","竖屏":"Portrait","原始尺寸":"Native size","1080p · 裁剪":"1080p · cropped","其他视频模型":"Other video models","固定版本 Diffusers 目录，需要完整 SHA256 校验。":"Pinned Diffusers snapshot; complete checksum verification required.","H3 FL2VA · 固定版本 GGUF。":"H3 FL2VA · pinned GGUF.","分镜功能需要 H3 模型":"Storyboard currently requires H3.","当前分镜使用 H3 模型":"Storyboard currently requires H3."});
  const model=()=>state.models.find(m=>m.name===pick.value);
  const active=()=>model()?.family==="video-diffusers";
  const restricted=()=>model()?.sulphur||model()?.name==="hunyuan";
  const cloud=()=>videoCloud.active();
  const licenseOK=()=>!restricted()||$("vmLicenseCheck").checked;
  const clearLicense=()=>$("vmLicenseCheck").checked=false;
  const sizes={preview:[320,192],480:[832,480],720:[1280,704]};
  const get=()=>{
    const resolution=$("vmRes").value, portrait=$("vmAspect").value==="portrait";
    const [w,h]=sizes[resolution], seconds=Number($("vmSec").value), m=model(), fps=m?.fps||24;
    return {resolution,portrait,width:portrait?h:w,height:portrait?w:h,seconds,steps:Number($("vmSteps").value),seed:Number($("vmSeed").value),length:seconds*fps+1,quality:$("vmQuality").value};
  };
  let priorKey="",lastModel="",settings={};
  function hide(){panel.hidden=license.hidden=true;document.body.classList.remove("video-family-active");clearLicense();priorKey="";}
  function updateLicense(){
    const m=model(),needed=restricted(),key=(m?.name||"")+"|"+videoCloud.selectionKey();
    if(priorKey!==key){clearLicense();priorKey=key;}
    license.hidden=!needed;
    if(!needed)return;
    const exclude=m.sulphur?tr("欧盟、英国、韩国、美国","EU, UK, South Korea and US"):tr("欧盟、英国、韩国","EU, UK and South Korea");
    $("vmLicenseText").textContent=tr("模型许可不允许在以下地区使用："+exclude+"。请核对实际使用地及云端节点地域。","Model license excludes "+exclude+". Check your location and the GPU region.");
    $("vmLicenseLabel").textContent=tr("我已确认使用地及节点均符合该模型许可","I confirm both my location and the compute node comply with the model license.");
  }
  function blockReason(){
    const m=model();
    if(!m||(!active()&&!m.sulphur))return "";
    if(cloud()&&m.name==="sulphur3_q4_k_m.gguf")return tr("Sulphur Q4 用于本机，请选择云端 BF16","Sulphur Q4 is Mac-only. Choose cloud BF16.");
    if(cloud()&&(videoCloud.provider()!=="hyperstack"||videoCloud.tela()))return tr("请选择 Hyperstack 标准 CUDA（关闭 tela）","Select Hyperstack standard CUDA (disable tela).");
    if(!cloud()&&!m.available)return m.local===false?tr("HunyuanVideo 仅支持 80GB 级云端 GPU","HunyuanVideo requires an 80GB-class cloud GPU."):tr("模型尚未完整安装或校验，请核对模型路径","Model is not installed/verified. Check Model Paths.");
    if(!licenseOK())return tr("请先确认模型地域许可","Confirm the model's territorial license.");
    if(!active())return "";
    const p=get();
    if(m.name==="wan21"&&p.resolution==="720")return tr("Wan 1.3B 仅支持预览或 480p","Wan 1.3B supports preview or 480p.");
    if(!cloud()&&(p.resolution==="720"||p.seconds>3))return tr("本机当前仅支持 480p 或预览、最多 3 秒","Local limit: preview/480p, up to 3 seconds.");
    if(["vmSec","vmSteps","vmSeed"].some(id=>!$(id).value||!$(id).checkValidity()))return tr("请核对时长、步数和种子","Check duration, steps and seed.");
    if(state.mode==="i2v"&&!uploaded.first)return tr("请先选择首帧图","Choose a first-frame image.");
    return "";
  }
  function refresh(){
    updateLicense();
    if(active()){
      const m=model(),p=get();
      $("vmRes").querySelector('[value="720"]').disabled=m.name==="wan21"||!cloud();
      $("vmSec").max=cloud()?5:3;
      $("vmInfo").textContent=`${p.width} × ${p.height} · ${m.fps} fps · ${tr("无内置音轨","Silent video")} · ${cloud()?tr("提交前确认 GPU 与按需权重下载","Review GPU + on-demand model download before submission."):tr("本机 Metal/MPS，模型已校验后才可生成","Local MPS; verified model required.")}`;
      $("vmError").textContent=blockReason();
    }
    syncGenerateButton();
  }
  function sync(){
    const on=active(),m=model();
    document.body.classList.toggle("video-family-active",on);
    panel.hidden=!on;
    updateLicense();
    if(!on){if(lastModel)lastModel="";return false;}
    state.currentModel=m;
    updatePathLabel(m);
    if(lastModel!==m.name){
      const p=settings[m.name]||{resolution:"480",portrait:false,seconds:3,steps:m.steps,seed:-1,quality:"native"};
      $("vmRes").value=p.resolution;$("vmAspect").value=p.portrait?"portrait":"landscape";$("vmSec").value=p.seconds;
      $("vmSteps").value=p.steps;$("vmSeed").value=p.seed;$("vmQuality").value=p.quality;
      lastModel=m.name;
    }
    $("modelMeta").textContent=m.label+" · "+m.size_gb+" GiB · "+(cloud()?"Hyperstack · CUDA":"Apple Silicon · MPS");
    modelCheckup();refresh();return true;
  }
  function draft(){
    if(!active())throw Error("Video model unavailable");
    const m=model(),p=get();
    // Keep the draft independent of a territorial approval: check it again on every submit.
    const params={mode:"diffusers_video",prompt:$("prompt").value,...p,duration_mode:"manual"};
    if(state.mode==="i2v"&&uploaded.first)params.image_path=uploaded.first;
    if(restricted())params.license_region_confirmed=licenseOK();
    return {model:m.name,params};
  }
  function restore(p){
    const m=state.models.find(x=>x.name===p.model&&x.family==="video-diffusers");
    if(!m)return toast(tr("模型不在当前列表","Model not present in catalog."),"error");
    state.expertMode=true;applyExpertMode();
    state.mode=p.image_path?"i2v":"t2v";
    for(const tab of document.querySelectorAll("#modeGroup .seg"))tab.classList.toggle("active",tab.dataset.mode===state.mode);
    restoreVideoMedia({...p,mode:state.mode});updateModeUI();
    selectModelForMode(false,m.name);updateModelMeta();
    $("prompt").value=p.prompt||"";$("charCount").textContent=$("prompt").value.length;
    if(p.resolution in sizes)$("vmRes").value=p.resolution;
    $("vmAspect").value=p.portrait?"portrait":"landscape";
    $("vmSec").value=p.seconds;$("vmSteps").value=p.steps;$("vmSeed").value=p.seed;$("vmQuality").value=p.quality||"native";
    clearLicense();refresh();toast(tr("已复用参数，需重新确认计算资源与许可","Settings restored. Review compute and license before generation."),"success");
  }
  for(const id of ["vmRes","vmAspect","vmSec","vmSteps","vmSeed","vmQuality","vmLicenseCheck"])
    $(id).addEventListener("change",()=>{if(active())settings[model().name]=get();refresh()});
  window.addEventListener("computechange",refresh);
  new MutationObserver(()=>{if(active()||restricted())refresh()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  new MutationObserver(()=>{if(active())refresh()}).observe($("thumbFirst"),{childList:true});
  return {active,sync,hide,draft,restore,licenseOK,clearLicense,blockReason,
    summary:()=>{const m=model(),p=get();return [m.label,p.width+" × "+p.height,p.seconds+" s",p.steps+tr(" 步"," steps"),m.fps+" fps",cloud()?"Hyperstack":"Mac"].join(" · ")},
    actionLabel:()=>tr("生成 "+model().label.split(" · ")[0]+" 视频"+(cloud()?"（云端）":""),"Generate "+model().label.split(" · ")[0]+" video"+(cloud()?" (cloud)":""))};
})();
