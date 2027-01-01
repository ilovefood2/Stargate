// These pipelines use their own model snapshots and parameters, not H3 controls.
window.videoModelStudio=(()=>{
  const pick=$("modelSelect"), panel=document.createElement("div"), license=document.createElement("div");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  panel.id="videoFamilyPanel";panel.hidden=true;
  panel.innerHTML=`<div class="vm-grid">
    <label>采样分辨率<select id="vmRes" class="select sm"><option value="preview">Preview · 320 × 192</option><option value="480">480p · 832 × 480</option><option value="720">720 class · 1280 × 704</option></select></label>
    <label>画幅<select id="vmAspect" class="select sm"><option value="landscape">横屏</option><option value="portrait">竖屏</option></select></label>
    <label>时长（秒）<input id="vmSec" class="input sm" type="number" min="0" step="any" required value="3"></label>
    <label>采样步数<input id="vmSteps" class="input sm" type="number" min="4" max="60" step="1" value="30"></label>
    <label>随机种子<input id="vmSeed" class="input sm" type="number" min="-1" max="2147483647" value="-1"></label>
    <label>导出规格<select class="select sm" id="vmQuality"><option value="native">原始尺寸</option><option value="720" hidden disabled>720p · 无缩放裁剪</option><option value="1080">1080p · 裁剪</option></select></label>
    </div>
    <div id="vmVace" hidden>
      <div class="vm-grid">
        <label><span id="vmCfgLabel"></span><input id="vmCfg" class="input sm" type="number" min="1" max="12" step="0.1" value="5" required></label>
        <label><span id="vmControlLabel"></span><input id="vmControl" class="input sm" type="number" min="0" max="2" step="0.05" value="1" required></label>
      </div>
      <label for="vmNegative" id="vmNegativeLabel"></label>
      <textarea id="vmNegative" rows="2" maxlength="4000"></textarea>
      <p class="info-note" id="vmVaceHint"></p>
    </div>
    <p id="vmInfo" class="info-note"></p><p id="vmError" role="status" class="vm-error"></p>`;
  $("secParams").querySelector(".section-head").after(panel);
  license.id="videoLicense";license.hidden=true;
  license.innerHTML='<p id="vmLicenseText" class="info-note"></p><button type="button" class="text-btn" id="vmLicenseLink"></button><div id="vmLicenseRegions" class="vm-grid"><label><span id="vmUserRegionLabel"></span><select id="vmUserRegion" class="select sm"></select></label><label id="vmNodeRegionRow"><span id="vmNodeRegionLabel"></span><select id="vmNodeRegion" class="select sm"></select></label></div><label class="vm-license-check"><input id="vmLicenseCheck" type="checkbox"><span id="vmLicenseLabel"></span></label>';
  const variantNote=document.createElement("p"),setup=document.createElement("button");
  variantNote.id="sulphurVariant";variantNote.className="info-note";
  setup.id="sulphurCompute";setup.type="button";setup.className="text-btn";
  setup.onclick=()=>videoCloud.configureSulphur();
  license.prepend(variantNote,setup);
  $("activeModelPath").after(license);
  Object.assign(studioEnglish,{"720p · 无缩放裁剪":"720p · crop only","横屏":"Landscape","竖屏":"Portrait","原始尺寸":"Native size","1080p · 裁剪":"1080p · cropped","其他视频模型":"Other video models","固定版本 Diffusers 目录，需要完整 SHA256 校验。":"Pinned Diffusers snapshot; complete checksum verification required.","H3 FL2VA · 固定版本 GGUF。":"H3 FL2VA · pinned GGUF.","分镜功能需要 H3 模型":"Storyboard currently requires H3.","当前分镜使用 H3 模型":"Storyboard currently requires H3."});
  const model=()=>state.models.find(m=>m.name===pick.value);
  const active=()=>model()?.family==="video-diffusers";
  const vace=()=>model()?.name==="wan_vace_14b";
  const wan22=()=>model()?.name==="wan22_ti2v_5b";
  const refNote=document.createElement("p");
  refNote.id="vmRefHint";refNote.className="info-note";refNote.hidden=true;
  $("refPanel").prepend(refNote);
  function vaceControls(){
    const on=vace(),ref=on&&state.mode==="ref2v";
    $("vmVace").hidden=!on;
    refNote.hidden=!ref;
    document.body.classList.toggle("vace-references",ref);
    document.body.classList.toggle("vace-no-audio",ref&&!state.refAssets.audios.length);
    const hd=$("vmRes").querySelector('[value="720"]');
    hd.textContent=on?"720p · 1280 × 720":wan22()?"HD native · 1280 × 736":"720 class · 1280 × 704";
    if(!on)return;
    $("vmCfgLabel").textContent=tr("提示词引导 CFG","Prompt guidance (CFG)");
    $("vmControlLabel").textContent=tr("VACE 控制强度","VACE conditioning");
    $("vmControl").disabled=state.mode==="t2v";
    $("vmNegativeLabel").textContent=tr("负面提示词（可选）","Negative prompt (optional)");
    refNote.textContent=tr("VACE · 最多 3 张参考图。视频 1 为引导，视频 2 为可选蒙版（白色重绘、黑色保留）。只取开头所选时长，无音轨。",
      "VACE · Up to 3 reference images. Video 1 guides motion. Video 2 is an optional mask (white regenerates, black conditions). Only the selected duration from the start is used, without audio.");
    $("vmVaceHint").textContent=cloud()?
      tr("首次约 75.14 GB，确认后由节点下载。建议启用模型缓存并使用 80 GB 级 GPU。","First run downloads about 75.14 GB on the node after review. An 80 GB GPU and model caching are recommended."):
      tr("可直接选择 Hyperstack 标准 CUDA，无需在 Mac 下载权重。","Choose Hyperstack standard CUDA to run without Mac weights.");
  }
  const licenseKey=()=>model()?.sulphur?"sulphur":model()?.name==="hunyuan"?"hunyuan":model()?.name==="ltx"?"ltx":"";
  const restricted=()=>!!licenseKey();
  const cloud=()=>videoCloud.active();
  const countries=new Set("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" "));
  const eu="AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE AX GF GP MQ RE YT MF".split(" "),us="US AS GU MP PR UM VI".split(" ");
  const denied=key=>new Set(["sulphur","h3image"].includes(key)?[...eu,...us,"GB","KR"]:key==="hunyuan"?[...eu,"GB","KR"]:[]);
  const eligible=(region,key)=>countries.has(region)&&!denied(key).has(region);
  const regionsOK=()=>licenseKey()==="ltx"||eligible($("vmUserRegion").value,licenseKey())&&(!cloud()||eligible($("vmNodeRegion").value,licenseKey()));
  const licenseOK=()=>!restricted()||$("vmLicenseCheck").checked&&regionsOK();
  function clearLicense(){ $("vmLicenseCheck").checked=false;$("vmUserRegion").value="";$("vmNodeRegion").value=""; }
  function licenseFields(){
    if(!restricted())return {};
    if(licenseKey()==="ltx")return {license_use_confirmed:licenseOK(),license_use:"academic_research"};
    return {license_use_confirmed:licenseOK(),license_use:"license_permitted",license_region_confirmed:licenseOK(),
      license_user_region:$("vmUserRegion").value,...(cloud()?{license_node_region:$("vmNodeRegion").value}:{})};
  }
  const licenseFile={sulphur:"model-license-sulphur.txt",hunyuan:"model-license-hunyuan.txt",ltx:"model-license-ltx.txt"};
  let showingLicense=false;
  async function readLicense(file,button){
    if(showingLicense||!file)return;
    showingLicense=true;
    try{
      const reply=await fetch(API+"/"+file);
      if(!reply.ok)throw Error("License file unavailable");
      const content=await reply.text();
      if(!content||content.length>100000)throw Error("Invalid license");
      const reader=document.createElement("dialog");reader.className="vm-license-reader";
      reader.setAttribute("aria-label",tr("原始模型许可条款","Original model license"));
      const header=document.createElement("header"),title=document.createElement("strong"),close=document.createElement("button"),pre=document.createElement("pre");
      title.textContent=tr("原始模型许可条款（随应用提供）","Original model license (bundled locally)");
      close.type="button";close.textContent=tr("关闭","Close");close.onclick=()=>reader.close();header.append(title,close);
      pre.textContent=content;reader.append(header,pre);document.body.append(reader);
      reader.onclose=()=>{reader.remove();showingLicense=false;button?.focus()};reader.showModal();close.focus();
    }catch(err){showingLicense=false;toast(tr("无法读取内置许可，先不要生成。","Bundled license unavailable. Do not proceed."),"error")}
  }
  $("vmLicenseLink").onclick=()=>readLicense(licenseFile[licenseKey()],$("vmLicenseLink"));
  function fillRegions(select,kind,locale){
    let names;
    try{names=new Intl.DisplayNames([locale],{type:"region"})}catch{}
    const rows=[...countries].map(code=>[code,names?.of(code)||code]).sort((a,b)=>a[1].localeCompare(b[1],locale));
    const old=select.value;select.replaceChildren(new Option(tr("请选择实际国家/地区","Choose actual country/region"),""));
    for(const [code,label] of rows)select.add(new Option(label+" ("+code+")"+(eligible(code,kind)?"":tr(" · 不适用"," · excluded")),code));
    select.value=old;
  }
  const sizes={preview:[320,192],480:[832,480],720:[1280,704]};
  const get=()=>{
    const resolution=$("vmRes").value, portrait=$("vmAspect").value==="portrait";
    const [w,h]=resolution==="720"&&(vace()||wan22())?[1280,vace()?720:736]:sizes[resolution], seconds=Number($("vmSec").value), m=model(), fps=m?.fps||24;
    return {resolution,portrait,width:portrait?h:w,height:portrait?w:h,seconds,steps:Number($("vmSteps").value),seed:Number($("vmSeed").value),length:Math.round(seconds*fps)+1,quality:$("vmQuality").value};
  };
  let priorKey="",lastModel="",settings={},regionsKey="";
  function hide(){refNote.hidden=true;document.body.classList.remove("vace-references","vace-no-audio");panel.hidden=license.hidden=true;document.body.classList.remove("video-family-active");clearLicense();priorKey="";}
  function sulphurTarget(){
    if(!cloud()||videoCloud.provider()==="deepinfra"||videoCloud.tela())
      return tr("请选择标准 CUDA 节点，关闭原生 tela。","Choose a standard CUDA node with native tela off.");
    return "";
  }
  function updateLicense(){
    const m=model(),needed=restricted(),key=(m?.name||"")+"|"+videoCloud.selectionKey();
    if(priorKey!==key){clearLicense();priorKey=key;}
    license.hidden=!needed;
    if(!needed)return;
    const kind=licenseKey();
    variantNote.hidden=!m.sulphur_bf16;
    setup.hidden=!m.sulphur_bf16||!sulphurTarget();
    if(m.sulphur_bf16){
      const ref=m.variant==="ref2va";
      variantNote.textContent=(ref?
        tr("Ref2VA · 参考生成 / H3 换人。此变体未经单独训练，建议先试短片。","Ref2VA · References / H3 swap. This variant was not trained separately. Try a short clip first."):
        tr("FL2VA · 文生视频 / 首帧 / 首尾帧。切到参考生成或 H3 换人时自动改用 Ref2VA。","FL2VA · Text / first frame / first and last frames. Switches to Ref2VA for references or H3 swap."))+
        tr(" 每个版本约 40.2 GB，按需下载。需 80 GB 级 A100 / H100 / H200。"," Each version downloads ~40.2 GB on demand. Requires an 80 GB-class A100 / H100 / H200.");
      setup.textContent=tr("配置 Hyperstack 标准 CUDA…","Set up Hyperstack standard CUDA…");
    }
    $("vmLicenseRegions").hidden=kind==="ltx";
    $("vmNodeRegionRow").hidden=!cloud();
    $("vmLicenseLink").textContent=tr("阅读原始完整许可（本机）","Read the original license (local copy)");
    if(kind==="ltx"){
      $("vmLicenseText").textContent=tr("LTX-Video 2B v0.9 · RAIL-M：仅限学术或研究用途，不可商用。模型由使用者自行按许可下载。","LTX-Video 2B v0.9 · RAIL-M: academic or research purposes only; not commercial. Users obtain weights under the model license.");
      $("vmLicenseLabel").textContent=tr("我已阅读并接受完整许可，本次仅用于学术或研究，遵守用途限制。","I have read and accept the license. This job is solely for academic or research purposes and follows all use restrictions.");
      return;
    }
    const exclude=kind==="sulphur"?tr("欧盟、英国、韩国、美国","EU, UK, South Korea and US"):tr("欧盟、英国、韩国","EU, UK and South Korea");
    $("vmLicenseText").textContent=tr("许可排除："+exclude+"。请选择你当前实际所在地及（如适用）云平台控制台核实的节点国家/地区。未知或排除地区不得生成。Stargate 软件可用性不代表模型授权。","License excludes "+exclude+". Select your actual location and, for cloud jobs, the node country verified in your provider console. Unknown or excluded locations cannot proceed. App availability is not model authorization.");
    $("vmLicenseLabel").textContent=tr("我已阅读并接受完整许可，确认实际使用地、运行地、用途与输出使用均符合许可及适用限制（含商业授权条件）。","I have read and accept the complete license and confirm my actual location, compute location, intended use and output use meet all restrictions, including commercial-license conditions.");
    $("vmUserRegionLabel").textContent=tr("我当前所在地","My actual location");
    $("vmNodeRegionLabel").textContent=tr("已核实节点所在地","Verified GPU node location");
    const locale=document.documentElement.lang==="en"?"en":"zh-Hans",rk=kind+"|"+locale;
    if(regionsKey!==rk){
      regionsKey=rk;
      for(const id of ["vmUserRegion","vmNodeRegion"])fillRegions($(id),kind,locale);
    }
  }
  function blockReason(){
    const m=model();
    if(!m||(!active()&&!m.sulphur))return "";
    if(m.sulphur_bf16&&sulphurTarget())return sulphurTarget();
    if(cloud()&&(videoCloud.provider()==="deepinfra"||videoCloud.tela()))return tr("请选择标准 CUDA 节点（关闭 tela）","Choose a standard CUDA node with tela off.");
    if(vace()&&!cloud()&&!m.available)return tr("本机未安装 VACE。请选择 Hyperstack 标准 CUDA，确认后云端自动下载。","VACE is not installed locally. Choose Hyperstack standard CUDA for on-demand download.");
    if(wan22()&&!cloud())return tr("Wan 2.2 TI2V 5B 请选择标准 CUDA 云端 GPU（如 A6000），无需本机下载。","Wan 2.2 TI2V 5B requires standard cloud CUDA (for example A6000); no Mac model download.");
    if(!cloud()&&!m.available)return m.local===false?tr("HunyuanVideo 仅支持 80GB 级云端 GPU","HunyuanVideo requires an 80GB-class cloud GPU."):tr("模型尚未完整安装或校验，请核对模型路径","Model is not installed/verified. Check Model Paths.");
    if(!licenseOK())return licenseKey()==="ltx"?tr("LTX v0.9 仅限学术/研究，请确认用途许可","Confirm LTX v0.9 academic/research use."):tr("请确认模型许可、实际使用地及云端节点地域","Confirm the license, actual user location and cloud node region.");
    if(!active())return "";
    const p=get();
    if(m.name==="wan21"&&p.resolution==="720")return tr("Wan 1.3B 仅支持预览或 480p","Wan 1.3B supports preview or 480p.");
    if(!cloud()&&p.resolution==="720")return tr("本机支持 480p 或预览","Local preview or 480p only.");
    if(["vmSec","vmSteps","vmSeed"].some(id=>!$(id).value||!$(id).checkValidity()))return tr("请核对时长、步数和种子","Check duration, steps and seed.");
    if(vace()){
      if(!$("vmCfg").checkValidity()||!$("vmControl").checkValidity())return tr("请检查 VACE 引导与控制强度。","Check VACE guidance and control values.");
      if(state.mode==="flf2v"&&(!uploaded.first||!uploaded.last))return tr("请选择首帧和尾帧。","Select both first and last frames.");
      if(state.mode==="ref2v"){
        const {images,videos,audios}=state.refAssets;
        if(audios.length||videos.some(v=>v.audioPath))return tr("VACE 不接收音轨，请移除独立音频和绑定音轨。","Remove audio tracks and linked audio for VACE.");
        if(images.some(i=>i.promptOnly))return tr("VACE 请取消「仅提示词」参考图。","Disable prompt-only references for VACE.");
        if(!images.length&&!videos.length||images.length>3||videos.length>2)
          return tr("VACE 需参考图或引导视频，最多 3 张图和 2 段视频。","VACE needs references or a guide. Use up to 3 images and 2 videos.");
      }
    }
    if(state.mode==="i2v"&&!uploaded.first)return tr("请先选择首帧图","Choose a first-frame image.");
    return "";
  }
  function refresh(){
    vaceControls();updateLicense();
    if(active()){
      const m=model();
      const crop=$("vmQuality").querySelector('[value="720"]');
      crop.hidden=crop.disabled=!wan22()||$("vmRes").value!=="720";
      if(crop.disabled&&$("vmQuality").value==="720")$("vmQuality").value="native";
      const p=get();
      $("vmRes").querySelector('[value="720"]').disabled=m.name==="wan21"||!cloud();
      $("vmInfo").textContent=`${p.width} × ${p.height} · ${m.fps} fps · ${tr("无内置音轨","Silent video")} · ${cloud()?tr("提交前确认 GPU 与按需权重下载","Review GPU + on-demand model download before submission."):tr("本机 Metal/MPS，模型已校验后才可生成","Local MPS; verified model required.")}`;
      if(wan22())$("vmInfo").textContent+=tr(" · 首次约 34.20 GB · Apache 2.0 · HD 为原生采样，720p 裁剪无放大"," · ~34.20 GB first download · Apache 2.0 · Native HD sampling, 720p crop without upscale");
      if(p.seconds>(cloud()?5:3))$("vmInfo").textContent+=tr(" · 自动分段，生成前核对。"," · Auto-split and review before rendering.");
      $("vmError").textContent=blockReason();
    }
    syncGenerateButton();
  }
  function sync(){
    const on=active(),m=model();
    const changedRefs=document.body.classList.contains("vace-references")!==!!(vace()&&state.mode==="ref2v");
    vaceControls();
    if(changedRefs&&state.mode==="ref2v")renderRefs();
    document.body.classList.toggle("video-family-active",on);
    panel.hidden=!on;
    updateLicense();
    if(!on){if(lastModel)lastModel="";return false;}
    state.currentModel=m;
    updatePathLabel(m);
    if(lastModel!==m.name){
      const p=settings[m.name]||{resolution:wan22()&&cloud()?"720":"480",portrait:false,seconds:3,steps:m.steps,seed:-1,quality:"native"};
      $("vmRes").value=p.resolution;$("vmAspect").value=p.portrait?"portrait":"landscape";$("vmSec").value=p.seconds;
      $("vmSteps").value=p.steps;$("vmSeed").value=p.seed;$("vmQuality").value=p.quality;
      lastModel=m.name;
    }
    $("modelMeta").textContent=m.label+" · "+m.size_gb+" GiB · "+(cloud()?videoCloud.engine():"Apple Silicon · MPS");
    modelCheckup();refresh();return true;
  }
  function draft(forBoard=false){
    if(!active())throw Error("Video model unavailable");
    const m=model(),p=get();
    // Keep the draft independent of a territorial approval: check it again on every submit.
    const params={mode:"diffusers_video",prompt:$("prompt").value,...p,duration_mode:"manual"};
    if(["i2v","flf2v"].includes(state.mode)&&uploaded.first)params.image_path=uploaded.first;
    if(vace()){
      params.vace_mode=state.mode;
      params.guidance=$("vmCfg").valueAsNumber;
      params.conditioning_scale=state.mode==="t2v"?1:$("vmControl").valueAsNumber;
      params.negative_prompt=$("vmNegative").value.trim();
      if(state.mode==="flf2v")params.last_image_path=uploaded.last;
      if(state.mode==="ref2v"){
        const r=state.refAssets;
        if(forBoard&&(r.audios.length||r.videos.some(v=>v.audioPath)||r.images.some(i=>i.promptOnly)))
          throw Error(tr("请移除 VACE 不支持的音轨或仅提示词引用","Remove unsupported audio or prompt-only references from VACE."));
        params.refs={images:r.images.map(x=>x.path),videos:r.videos.map(v=>({video:v.path})),audios:[]};
      }
    }
    if(restricted())Object.assign(params,licenseFields());
    return {model:m.name,params};
  }
  function restore(p){
    const m=state.models.find(x=>x.name===p.model&&x.family==="video-diffusers");
    if(!m)return toast(tr("模型不在当前列表","Model not present in catalog."),"error");
    state.expertMode=true;applyExpertMode();
    state.mode=m.name==="wan_vace_14b"&&m.modes.includes(p.vace_mode)?p.vace_mode:m.name==="wan22_ti2v_5b"&&["t2v","i2v"].includes(p.preset_mode)?p.preset_mode:p.image_path?"i2v":"t2v";
    if(m.name==="wan_vace_14b"){
      $("vmCfg").value=p.guidance??5;$("vmControl").value=p.conditioning_scale??1;
      $("vmNegative").value=p.negative_prompt||"";
    }
    for(const tab of document.querySelectorAll("#modeGroup .seg"))tab.classList.toggle("active",tab.dataset.mode===state.mode);
    restoreVideoMedia({...p,mode:state.mode});updateModeUI();
    selectModelForMode(false,m.name);updateModelMeta();
    $("prompt").value=p.prompt||"";$("charCount").textContent=$("prompt").value.length;
    if(p.resolution in sizes)$("vmRes").value=p.resolution;
    $("vmAspect").value=p.portrait?"portrait":"landscape";
    $("vmSec").value=p.seconds;$("vmSteps").value=p.steps;$("vmSeed").value=p.seed;$("vmQuality").value=p.quality||"native";
    clearLicense();refresh();toast(tr("已复用参数，需重新确认计算资源与许可","Settings restored. Review compute and license before generation."),"success");
  }
  for(const id of ["vmRes","vmAspect","vmSec","vmSteps","vmSeed","vmQuality","vmLicenseCheck","vmCfg","vmControl","vmNegative"])
    $(id).addEventListener("change",()=>{if(active())settings[model().name]=get();refresh()});
  for(const id of ["vmUserRegion","vmNodeRegion"])$(id).addEventListener("change",()=>{$("vmLicenseCheck").checked=false;refresh()});
  window.addEventListener("computechange",refresh);
  new MutationObserver(()=>{if(active()||restricted())refresh()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  const mediaChanges=new MutationObserver(()=>{if(active())refresh()});
  for(const id of ["thumbFirst","thumbLast","refImages","refVideos","refAudios"])mediaChanges.observe($(id),{childList:true});
  return {fillRegions,eligible,readLicense,active,vace,sync,hide,draft,restore,licenseOK,licenseFields,clearLicense,afterSubmit:()=>{if(restricted()){$("vmLicenseCheck").checked=false;refresh()}},blockReason,
    summary:()=>{const m=model(),p=get();return [m.label,p.width+" × "+p.height,p.seconds+" s",p.steps+tr(" 步"," steps"),m.fps+" fps",cloud()?videoCloud.engine():"Mac"].join(" · ")},
    actionLabel:()=>tr("生成 "+model().label.split(" · ")[0]+" 视频"+(cloud()?"（云端）":""),"Generate "+model().label.split(" · ")[0]+" video"+(cloud()?" (cloud)":""))};
})();
