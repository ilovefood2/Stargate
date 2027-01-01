// These pipelines use their own model snapshots and parameters, not H3 controls.
window.videoModelStudio=(()=>{
  const pick=$("modelSelect"), panel=document.createElement("div"), license=document.createElement("div");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  panel.id="videoFamilyPanel";panel.hidden=true;
  panel.innerHTML=`<div class="vm-grid">
    <label>采样分辨率<select id="vmRes" class="select sm"><option value="preview">Preview · 320 × 192</option><option value="480">480p · 832 × 480</option><option value="720">720 class · 1280 × 704</option><option value="1080" hidden disabled>1080 · 1920 × 1088</option></select></label>
    <label>画幅<select id="vmAspect" class="select sm"><option value="landscape">横屏</option><option value="portrait">竖屏</option></select></label>
    <label>时长（秒）<input id="vmSec" class="input sm" type="number" min="0" step="any" required value="3"></label>
    <label>采样步数<input id="vmSteps" class="input sm" type="number" min="4" max="60" step="1" value="30"></label>
    <label>随机种子<input id="vmSeed" class="input sm" type="number" min="-1" max="2147483647" value="-1"></label>
    <label>导出规格<select class="select sm" id="vmQuality"><option value="native">原始尺寸</option><option value="720" hidden disabled>720p · 无缩放裁剪</option><option value="1080">1080p · 裁剪</option></select></label>
    </div>
    <div id="vmLtx25" hidden class="vm-grid"><label><span id="vmLtxOffloadLabel"></span><select id="vmLtxOffload" class="select sm"><option value="disk">Disk offload · BF16</option><option value="cpu">CPU offload · BF16</option></select></label><label><span id="vmLtxStrengthLabel"></span><input id="vmLtxStrength" class="input sm" type="number" min="0.1" max="1" step="0.05" value="0.8"></label></div>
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
  const gated=document.createElement("details");gated.id="vmLtxAccess";gated.hidden=true;
  gated.innerHTML='<summary id="vmLtxAccessTitle"></summary><p class="info-note" id="vmLtxAccessNote"></p><button type="button" class="text-btn" id="vmLtxOfficial"></button> <button type="button" class="text-btn" id="vmLtxTokens"></button><p class="info-note" id="vmLtxAuthHint"></p><button type="button" class="text-btn" id="vmLtxAuthCopy"></button> <button type="button" class="text-btn" id="vmLtxPreloadCopy"></button><button type="button" class="text-btn" id="vmLtxAccessCheck"></button><p id="vmLtxAccessStatus" class="info-note" role="status"></p>';
  license.append(gated);$("activeModelPath").after(license);
  const hf="/ephemeral/data/stargate-ssh-v1/video-diffusers-py312-cu128-291/bin/hf";
  const pin="69ecadd4932572caf956135d41cbcdbd697aa442";
  const wanted=["diffusion_models/ltx-2.5-22b-distilled-transformer-bf16.safetensors","text_encoders/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors","vae/ltx-2.5-video-vae-bf16.safetensors","vae/ltx-2.5-audio-vae-bf16.safetensors","latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"];
  const copyCmd=async text=>{try{await navigator.clipboard.writeText(text);toast(tr("已复制命令；不会执行。","Command copied; not executed."),"success")}catch{toast(tr("复制不可用，请查看完整说明。","Copy unavailable; see the setup guide."),"error")}};
  $("vmLtxOfficial").onclick=()=>window.webkit?.messageHandlers?.folders?.postMessage("ltx25OfficialModel");
  $("vmLtxTokens").onclick=()=>window.webkit?.messageHandlers?.folders?.postMessage("hfReadTokenSettings");
  $("vmLtxAuthCopy").onclick=()=>copyCmd('umask 077; '+hf+' auth login');
  $("vmLtxPreloadCopy").onclick=()=>copyCmd('umask 077; base=/ephemeral/data/stargate-ssh-v1/models; dest="$base/'+pin+'"; '+
    'mountpoint -q /ephemeral && [ "$(findmnt -n -o TARGET --target "$base")" = /ephemeral ] && [ -d "$base" ] && [ -O "$base" ] && [ ! -L "$base" ] && [ "$(stat -c %a "$base")" = 700 ] && '+
    '{ [ ! -e "$dest" ] || { [ -d "$dest" ] && [ -O "$dest" ] && [ ! -L "$dest" ] && [ -z "$(find "$dest" -type l -print -quit)" ]; }; } && '+
    '[ "$(df -B1 --output=avail "$base" | tail -1 | tr -d " ")" -ge 107374182400 ] && timeout --kill-after=30s 60m '+hf+
    ' download Lightricks/LTX-2.5 --revision '+pin+' --local-dir "$dest" '+wanted.join(' ')+' || echo "Preload stopped: check mounted private storage, free space, official authorization and HF CLI."');
  $("vmLtxAccessCheck").onclick=async()=>{
    const button=$("vmLtxAccessCheck"),current=videoCloud.selectionKey();button.disabled=true;
    $("vmLtxAccessStatus").textContent=tr("只读核对官方访问权限…","Checking official access (metadata only)…");
    try{
      const r=await videoCloud.ltx25Access();
      if(videoCloud.selectionKey()!==current)return;
      const status={verified:tr("官方访问已验证","Official access verified"),no_session:tr("节点尚未登录 Hugging Face","No Hugging Face session on node"),gated:tr("官方访问未获许可；请本人接受条款并检查 Read token","Gated access; personally accept terms and verify Read token"),cli_missing:tr("节点尚未安装可用 HF CLI；参阅安装指南","No existing HF CLI; see setup guide"),storage_unavailable:tr("独立磁盘未就绪","Independent storage not ready")}[r.access]||tr("暂时无法验证官方访问","Official access not verified");
      $("vmLtxAccessStatus").textContent=status+" · "+(r.preloaded?tr("五文件大小已核对，生成前仍会 SHA 校验","Five file sizes match; SHA verification before inference"):tr("权重尚未完整预置","Weights not fully preloaded"));
    }catch{if(videoCloud.selectionKey()===current)$("vmLtxAccessStatus").textContent=tr("核对失败；未上传素材、下载权重或生成。","Check failed; no upload, model download or generation.")}
    finally{button.disabled=false}
  };

  Object.assign(studioEnglish,{"720p · 无缩放裁剪":"720p · crop only","横屏":"Landscape","竖屏":"Portrait","原始尺寸":"Native size","1080p · 裁剪":"1080p · cropped","其他视频模型":"Other video models","固定版本 Diffusers 目录，需要完整 SHA256 校验。":"Pinned Diffusers snapshot; complete checksum verification required.","H3 FL2VA · 固定版本 GGUF。":"H3 FL2VA · pinned GGUF.","分镜功能需要 H3 模型":"Storyboard currently requires H3.","当前分镜使用 H3 模型":"Storyboard currently requires H3."});
  const model=()=>state.models.find(m=>m.name===pick.value);
  const active=()=>model()?.family==="video-diffusers";
  const vace=()=>model()?.name==="wan_vace_14b";
  const wan22=()=>model()?.name==="wan22_ti2v_5b";
  const ltx25=()=>model()?.name==="ltx25_distilled_22b";
  const refNote=document.createElement("p");
  refNote.id="vmRefHint";refNote.className="info-note";refNote.hidden=true;
  $("refPanel").prepend(refNote);
  function vaceControls(){
    const on=vace(),lt=ltx25(),ref=(on||lt)&&state.mode==="ref2v";
    $("vmVace").hidden=!on;$("vmLtx25").hidden=!lt;
    $("vmLtxOffloadLabel").textContent=tr("权重卸载（不量化）","Weight offload (no quantization)");
    $("vmLtxStrengthLabel").textContent=tr("关键帧引导强度","Keyframe strength");
    $("vmLtxStrength").disabled=state.mode==="t2v";
    $("vmSteps").disabled=lt;
    if(lt)$("vmSteps").value="11";
    const full=$("vmRes").querySelector('[value="1080"]');full.hidden=full.disabled=!lt;
    if(!lt&&$("vmRes").value==="1080")$("vmRes").value="480";
    $("vmRes").querySelector('[value="480"]').textContent=lt?"480 class · 832 × 512":"480p · 832 × 480";
    refNote.hidden=!ref;
    document.body.classList.toggle("vace-references",ref);
    document.body.classList.toggle("vace-no-audio",ref&&!state.refAssets.audios.length);
    const hd=$("vmRes").querySelector('[value="720"]');
    hd.textContent=lt?"HD native · 1280 × 768":on?"720p · 1280 × 720":wan22()?"HD native · 1280 × 736":"720 class · 1280 × 704";
    if(lt){refNote.textContent=tr("LTX 2.5 时序关键帧：按顺序选 2–5 张图，均匀安排到起点、中间和终点；不是身份参考，不接受视频或音频。","LTX 2.5 timeline keyframes: select 2–5 ordered images, evenly placed from start to end; not identity reference. No video/audio.");return;}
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
  const licenseKey=()=>model()?.sulphur?"sulphur":model()?.name==="hunyuan"?"hunyuan":model()?.name==="ltx"?"ltx":ltx25()?"ltx25":"";
  const restricted=()=>!!licenseKey();
  const cloud=()=>videoCloud.active();
  const countries=new Set("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" "));
  const eu="AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE AX GF GP MQ RE YT MF".split(" "),us="US AS GU MP PR UM VI".split(" ");
  const denied=key=>new Set(["sulphur","h3image"].includes(key)?[...eu,...us,"GB","KR"]:key==="hunyuan"?[...eu,"GB","KR"]:[]);
  const eligible=(region,key)=>countries.has(region)&&!denied(key).has(region);
  const regionsOK=()=>["ltx","ltx25"].includes(licenseKey())||eligible($("vmUserRegion").value,licenseKey())&&(!cloud()||eligible($("vmNodeRegion").value,licenseKey()));
  const licenseOK=()=>!restricted()||$("vmLicenseCheck").checked&&regionsOK();
  function clearLicense(){ $("vmLtxAccessStatus").textContent="";$("vmLicenseCheck").checked=false;$("vmUserRegion").value="";$("vmNodeRegion").value=""; }
  function licenseFields(){
    if(!restricted())return {};
    if(licenseKey()==="ltx")return {license_use_confirmed:licenseOK(),license_use:"academic_research"};
    if(licenseKey()==="ltx25")return {license_use_confirmed:licenseOK(),license_use:"license_permitted"};
    return {license_use_confirmed:licenseOK(),license_use:"license_permitted",license_region_confirmed:licenseOK(),
      license_user_region:$("vmUserRegion").value,...(cloud()?{license_node_region:$("vmNodeRegion").value}:{})};
  }
  const licenseFile={sulphur:"model-license-sulphur.txt",hunyuan:"model-license-hunyuan.txt",ltx:"model-license-ltx.txt",ltx25:"model-license-ltx25.txt"};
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
  const sizes={preview:[320,192],480:[832,480],720:[1280,704],1080:[1920,1088]},ltxSizes={preview:[320,192],480:[832,512],720:[1280,768],1080:[1920,1088]};
  const get=()=>{
    const resolution=$("vmRes").value, portrait=$("vmAspect").value==="portrait";
    const [w,h]=ltx25()?ltxSizes[resolution]:resolution==="720"&&(vace()||wan22())?[1280,vace()?720:736]:sizes[resolution], seconds=Number($("vmSec").value), m=model(), fps=m?.fps||24;
    return {resolution,portrait,width:portrait?h:w,height:portrait?w:h,seconds,steps:Number($("vmSteps").value),seed:Number($("vmSeed").value),length:Math.round(seconds*fps)+1,quality:$("vmQuality").value,...(ltx25()?{ltx25_offload:$("vmLtxOffload").value,ltx25_strength:Number($("vmLtxStrength").value)}:{})};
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
    license.hidden=!needed;gated.hidden=!ltx25();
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
    $("vmLicenseRegions").hidden=["ltx","ltx25"].includes(kind);
    $("vmNodeRegionRow").hidden=!cloud();
    $("vmLicenseLink").textContent=tr("阅读原始完整许可（本机）","Read the original license (local copy)");
    if(kind==="ltx25"){
      $("vmLtxAccessTitle").textContent=tr("首次授权与服务器准备（只读/手动）","First-time license & node setup (read-only/manual)");
      $("vmLtxAccessNote").textContent=tr("在官方浏览器本人登录并点击 Agree and Access；此操作会按官方声明向 Lightricks 分享联系方式。Stargate 不会代为接受条款。","Personally sign in on the official website and select Agree and Access; Hugging Face shares contact details with Lightricks as disclosed. Stargate does not accept on your behalf.");
      $("vmLtxOfficial").textContent=tr("打开官方模型条款","Open official model terms");
      $("vmLtxTokens").textContent=tr("打开 Read token 设置","Open Read token settings");
      $("vmLtxAuthHint").textContent=tr("在已验证 A6000 的 SSH 终端使用现有 HF CLI 交互登录，私下输入 Read token，不添加 Git credential。若没有此环境请参阅官方 CLI 安装指南。仅复制下载命令，不会执行；首次约 71.12 GB / 60 分钟上限，需自行授权。不要把 token 输入 Stargate、聊天或命令。","In the verified A6000 SSH terminal, use its existing HF CLI and enter a Read token privately, without adding a Git credential. If missing, see official CLI installation. Copying the preload command does not run it; ~71.12 GB, 60min cap. Authorize it before running. Never enter tokens in Stargate, chat or command arguments.");
      $("vmLtxAuthCopy").textContent=tr("复制 A6000 交互登录命令","Copy interactive A6000 login command");
      $("vmLtxPreloadCopy").textContent=tr("复制手动预置命令","Copy manual preload command");
      $("vmLtxAccessCheck").textContent=tr("核对官方访问与预置状态","Check official access & preload");

      $("vmLicenseText").textContent=tr("LTX-2.x Community License：须由用户本人在官方 Hugging Face 接受条款并预置约 71.12 GB 五份固定权重，不会自动下载。商业实体年收入达到 1000 万美元需商业许可；详见完整原文。","LTX-2.x Community License: personally accept official Hugging Face terms and preload five pinned weights (~71.12 GB). No automatic download. Commercial entities with annual revenue ≥ US$10M require a commercial license; read the full terms.");
      $("vmLicenseLabel").textContent=tr("我已阅读并接受完整许可，确认已合法取得预置权重、本次用途及输出符合所有限制。","I have read and accept the license, lawfully obtained the preloaded weights, and confirm that my use and output comply with all restrictions.");return;
    }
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
    if(ltx25()&&(!cloud()||videoCloud.provider()!=="hyperstack"||videoCloud.tela()))return tr("LTX 2.5 需要现有 Hyperstack 标准 CUDA 与授权预置权重。","LTX 2.5 requires existing Hyperstack standard CUDA and licensed preloaded weights.");
    if(wan22()&&!cloud())return tr("Wan 2.2 TI2V 5B 请选择标准 CUDA 云端 GPU（如 A6000），无需本机下载。","Wan 2.2 TI2V 5B requires standard cloud CUDA (for example A6000); no Mac model download.");
    if(!cloud()&&!m.available)return m.local===false?tr("HunyuanVideo 仅支持 80GB 级云端 GPU","HunyuanVideo requires an 80GB-class cloud GPU."):tr("模型尚未完整安装或校验，请核对模型路径","Model is not installed/verified. Check Model Paths.");
    if(!licenseOK())return licenseKey()==="ltx"?tr("LTX v0.9 仅限学术/研究，请确认用途许可","Confirm LTX v0.9 academic/research use."):tr("请确认模型许可、实际使用地及云端节点地域","Confirm the license, actual user location and cloud node region.");
    if(!active())return "";
    const p=get();
    if(m.name==="wan21"&&p.resolution==="720")return tr("Wan 1.3B 仅支持预览或 480p","Wan 1.3B supports preview or 480p.");
    if(!cloud()&&p.resolution==="720")return tr("本机支持 480p 或预览","Local preview or 480p only.");
    if(["vmSec","vmSteps","vmSeed"].some(id=>!$(id).value||!$(id).checkValidity()))return tr("请核对时长、步数和种子","Check duration, steps and seed.");
    if(ltx25()){
      const p=get();
      if(p.seconds>(p.resolution==="1080"?3:5))return tr("LTX 2.5 1080p 每段最多 3 秒，其他尺寸最多 5 秒。","LTX 2.5: up to 3s at 1080p; up to 5s at other sizes.");
      if(!$("vmLtxStrength").checkValidity())return tr("请核对关键帧强度。","Check keyframe strength.");
      if(state.mode==="flf2v"&&(!uploaded.first||!uploaded.last))return tr("请选择首尾关键帧。","Select both timeline keyframes.");
      if(state.mode==="ref2v"){const r=state.refAssets;if(r.videos.length||r.audios.length||r.images.some(i=>i.promptOnly)||r.images.length<2||r.images.length>5)return tr("选择按时间排序的 2–5 张图；移除视频、音轨及仅提示词引用。","Select 2–5 ordered images; remove videos, audio and prompt-only references.");}
      if(!videoCloud.publicTarget().cache)return tr("请启用模型缓存及已验证的临时盘。","Enable model cache and verified independent storage.");
    }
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
      crop.hidden=crop.disabled=!(wan22()||ltx25())||$("vmRes").value!=="720";
      const hdCrop=$("vmQuality").querySelector('[value="1080"]');hdCrop.hidden=hdCrop.disabled=ltx25()&&$("vmRes").value!=="1080";
      hdCrop.textContent=ltx25()?tr("1080p · 无缩放裁剪","1080p · crop only"):tr("1080p · 裁剪","1080p · cropped");
      if(hdCrop.disabled&&$("vmQuality").value==="1080")$("vmQuality").value="native";
      if(crop.disabled&&$("vmQuality").value==="720")$("vmQuality").value="native";
      const p=get();
      $("vmRes").querySelector('[value="720"]').disabled=m.name==="wan21"||!cloud();
      $("vmInfo").textContent=`${p.width} × ${p.height} · ${m.fps} fps · ${tr("无内置音轨","Silent video")} · ${cloud()?tr("提交前确认 GPU 与按需权重下载","Review GPU + on-demand model download before submission."):tr("本机 Metal/MPS，模型已校验后才可生成","Local MPS; verified model required.")}`;
      if(ltx25())$("vmInfo").textContent=`${p.width} × ${p.height} · 24 fps · 8+3 · BF16 · ${p.ltx25_offload} offload · `+tr("两阶段模型细化到原生尺寸，输出可无放大裁剪 · 无音轨 · 71.12 GB 授权预置（无自动下载） · 48GB GPU 实测待验证","Two-stage model refinement at native canvas; crop-only export · silent · 71.12 GB licensed preloaded (no auto-download) · live 48GB test pending");
      if(wan22())$("vmInfo").textContent+=tr(" · 首次约 34.20 GB · Apache 2.0 · HD 为原生采样，720p 裁剪无放大"," · ~34.20 GB first download · Apache 2.0 · Native HD sampling, 720p crop without upscale");
      if(p.seconds>(cloud()?5:3))$("vmInfo").textContent+=tr(" · 自动分段，生成前核对。"," · Auto-split and review before rendering.");
      $("vmError").textContent=blockReason();
    }
    syncGenerateButton();
  }
  function sync(){
    const on=active(),m=model();
    const changedRefs=document.body.classList.contains("vace-references")!==!!((vace()||ltx25())&&state.mode==="ref2v");
    vaceControls();
    if(changedRefs&&state.mode==="ref2v")renderRefs();
    document.body.classList.toggle("video-family-active",on);
    panel.hidden=!on;
    updateLicense();
    if(!on){if(lastModel)lastModel="";return false;}
    state.currentModel=m;
    updatePathLabel(m);
    if(lastModel!==m.name){
      const p=settings[m.name]||{resolution:ltx25()?"1080":wan22()&&cloud()?"720":"480",portrait:false,seconds:ltx25()?2:3,steps:m.steps,seed:-1,quality:ltx25()?"1080":"native"};
      $("vmRes").value=p.resolution;$("vmAspect").value=p.portrait?"portrait":"landscape";$("vmSec").value=p.seconds;
      $("vmSteps").value=p.steps;$("vmSeed").value=p.seed;$("vmQuality").value=p.quality;
      $("vmLtxOffload").value=p.ltx25_offload||"disk";$("vmLtxStrength").value=p.ltx25_strength??0.8;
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
    if(ltx25()){
      params.ltx25_mode=state.mode;
      if(state.mode==="flf2v")params.last_image_path=uploaded.last;
      if(state.mode==="ref2v"){const r=state.refAssets;if(r.videos.length||r.audios.length||r.images.some(i=>i.promptOnly))throw Error(tr("LTX 2.5 时序关键帧仅支持图片。","LTX 2.5 timeline keyframes only accept images."));params.refs={images:r.images.map(x=>x.path),videos:[],audios:[]};}
    }
    if(restricted())Object.assign(params,licenseFields());
    return {model:m.name,params};
  }
  function restore(p){
    const m=state.models.find(x=>x.name===p.model&&x.family==="video-diffusers");
    if(!m)return toast(tr("模型不在当前列表","Model not present in catalog."),"error");
    state.expertMode=true;applyExpertMode();
    state.mode=m.name==="ltx25_distilled_22b"&&m.modes.includes(p.ltx25_mode)?p.ltx25_mode:m.name==="wan_vace_14b"&&m.modes.includes(p.vace_mode)?p.vace_mode:m.name==="wan22_ti2v_5b"&&["t2v","i2v"].includes(p.preset_mode)?p.preset_mode:p.image_path?"i2v":"t2v";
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
    if(m.name==="ltx25_distilled_22b"){$("vmLtxOffload").value=p.ltx25_offload||"disk";$("vmLtxStrength").value=p.ltx25_strength??0.8;}
    clearLicense();refresh();toast(tr("已复用参数，需重新确认计算资源与许可","Settings restored. Review compute and license before generation."),"success");
  }
  for(const id of ["vmRes","vmAspect","vmSec","vmSteps","vmSeed","vmQuality","vmLicenseCheck","vmCfg","vmControl","vmNegative","vmLtxOffload","vmLtxStrength"])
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
