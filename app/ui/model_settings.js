// The settings service owns the paths. Generation sends only catalog IDs.
async function loadModels(snapshot,requestedOverride=null) {
  try {
    const data = snapshot || await api("/api/models");
    const requested=requestedOverride??catalogPreferredModel();
    state.models = data.models;
    state.paths = data.paths;
    state.encoderPaths = data.encoder_paths || {};
    state.catalogError = null;
    const select = $("modelSelect");
    select.replaceChildren();
    for (const family of ["minimax-h3", "hyperflow", "video-diffusers"]) {
      const group = document.createElement("optgroup");
      group.label = family === "hyperflow" ? "HyperFlow H3 Flash" : family==="video-diffusers"?"Wan / LTX / Hunyuan":"MiniMax-H3";
      for (const model of state.models.filter((m) => m.family === family)) {
        // Both checkpoint IDs remain in the catalog for draft/history restore.
        // The single selector entry always carries the ID for the current mode.
        if(model.sulphur_bf16){
          if(!group.querySelector("[data-sulphur-pair]")){
            const paired=new Option(model.label,model.name);
            paired.dataset.sulphurPair="";
            group.appendChild(paired);
          }
          continue;
        }
        const label =
          (model.preferred ? "自定 · " + model.variant.toUpperCase() + " · " : "") +
          model.label +
          "  ·  " +
          model.format.toUpperCase() +
          "  ·  " +
          (model.available ? model.size_gb + "G" : "文件不可用");
        const option = new Option(label, model.name);
        option.title = model.path;
        group.appendChild(option);
      }
      if (group.childElementCount) select.appendChild(group);
    }
    if (!state.models.length) select.appendChild(new Option("未找到模型", ""));
    window.magiStudio?.addOption?.(select);
    selectModelForMode(false,state.expertMode?requested:"",!!(state.expertMode&&requested));
  } catch (e) {
    state.catalogError = e.message;
    toast("加载模型失败 · " + e.message, "error");
  }
}
let catalogRevision=0;
const catalogFields=["sampler","steps","loraSelect","loraStrength","clipSelect","vaeVideo","vaeAudio","swPreset","swExtra","swStrength",
  "vmRes","vmAspect","vmSec","vmSteps","vmSeed","vmQuality","vmCfg","vmControl","vmNegative","vmLtxOffload","vmLtxStrength"];
function catalogPreferredModel(){
  const selected=$("modelSelect").value;
  if(window.magiStudio?.isModel?.(selected)&&window.magiStudio.supports(state.mode))return selected;
  if(acceptsModel(state.models.find(m=>m.name===selected)))return selected;
  // A disabled stale option is not an explicit valid selection. Retain the
  // last compatible model instead. A genuinely missing exact selection
  // stays missing until the user picks a replacement or the model returns.
  if(acceptsModel(state.currentModel))return state.currentModel.name;
  return state.catalogMissingSelection||"";
}
function catalogForm(){
  return {model:catalogPreferredModel(),mode:state.mode,expert:state.expertMode,
    values:Object.fromEntries(catalogFields.filter(k=>$(k)).map(k=>[k,$(k).value]))};
}
function restoreCatalogForm(before){
  if(!before.expert||!before.model||before.model!==$("modelSelect").value||before.mode!==state.mode||state.catalogMissingSelection)return;
  const valid=(el,v)=>!el.options||[...el.options].some(o=>o.value===v&&!o.disabled);
  const old=before.values,lora=$("loraSelect");
  if(!lora.disabled&&valid(lora,old.loraSelect))lora.value=old.loraSelect;
  const sameAdapter=lora.value===old.loraSelect;
  for(const [id,v] of Object.entries(old)){
    if(id==="loraSelect"||id==="clipSelect"&&state.paths?.clip?.custom||["steps","sampler","loraStrength"].includes(id)&&!sameAdapter)continue;
    const el=$(id);if(!el.disabled&&valid(el,v))el.value=v;
  }
  if(!sameAdapter&&!window.videoModelStudio?.active?.())toast("原加速 LoRA 不可用，已采用当前模型的默认采样，请核对参数","error");
  $("stepsVal").textContent=$("steps").value;
  $("loraStrengthVal").textContent=Number($("loraStrength").value).toFixed(2);
  if(window.videoModelStudio?.active?.())window.videoModelStudio.sync();
  else updateAdapters();
  updatePathLabel(state.currentModel);
}
async function loadCatalog() {
  const revision=++catalogRevision;
  const provider=window.stargateCompute?.provider?.()||"local";
  const current=()=>revision===catalogRevision&&provider===(window.stargateCompute?.provider?.()||"local");
  try {
    let data;
    try{data=await api("/api/catalog")}catch(err){
      if(err.status!==404)throw err;
    }
    if(!current())return false;
    // Compatibility with an older service, or a fixture that supplies the
    // four original endpoints. Do not fall back on genuine network errors.
    if(!data||!["models","loras","text_encoders","vae"].every(k=>Array.isArray(data[k]))) {
      const model=await api("/api/models");
      const lora=await api("/api/loras");
      const encoders=await api("/api/text_encoders");
      const vae=await api("/api/vae");
      data={...model,...lora,...encoders,...vae};
    }
    if(!current())return false;
    // Snapshot at commit, not at request start. All three installers are
    // synchronous when given a catalog snapshot, so no user event or older
    // response can interleave a default model selection with the restoration.
    const before=catalogForm();
    loadLoras(data);
    loadSelects(data);
    loadModels(data,before.model);
    showConfiguredNames();
    restoreCatalogForm(before);
    return current();
  }catch(err){
    if(current()){state.catalogError=err.message;toast("加载模型失败 · "+err.message,"error");modelCheckup()}
    return false;
  }
}
function updatePathLabel(model) {
  const label = $("activeModelPath");
  if(model?.sulphur_bf16){
    label.textContent=model.path;
    label.classList.remove("offline");
    return;
  }
  label.textContent = model ? (model.available ? "" : "文件不可用 · ") + model.path : "";
  if(model?.family==="video-diffusers"){label.classList.toggle("offline",!model.available);return;}
  const picker = $("clipSelect"), path = state.encoderPaths?.[picker.value] || state.paths?.clip?.path;
  if (path) {
    picker.title = path;
    if (model) label.textContent += " · " + (path === state.paths?.clip?.default ?
      "Qwen3-VL Q4_K_M" : path.split("/").pop());
  }
  label.classList.toggle("offline", !!model && !model.available);
}
$("clipSelect").addEventListener("change",()=>updatePathLabel(state.currentModel));
function acceptsModel(m) {
  if(m?.family==="video-diffusers")return state.expertMode && m.modes?.includes(state.mode);
  if(m?.sulphur&&!state.expertMode)return false;
  if(m?.sulphur_bf16 && state.mode==="viggle" && !swapStudio.native())return false;
  const variant = variantForMode(state.mode);
  if(m && m.name===window.precisionStudio?.model && !window.precisionStudio.available())return false;
  return m?.variant === variant && (state.mode !== "viggle" ||
    (m.family === "minimax-h3" && (swapStudio.native() || (!m.remix && m.format === "safetensors"))));
}
function selectModelForMode(keepCurrent = true, requested = "", exact = false) {
  const magi=window.magiStudio;
  const selected=requested||(keepCurrent?$("modelSelect").value:"");
  const pair=$("modelSelect").querySelector("[data-sulphur-pair]");
  const variant=variantForMode(state.mode);
  const matching=state.models.find(m=>m.sulphur_bf16 && m.variant===variant);
  if(pair){
    pair.value=matching?.name||"";
    pair.disabled=!matching;
    pair.textContent="Sulphur-3 · BF16 · "+(variant==="ref2va"?"Ref2VA":"FL2VA")+(window.stargateCompute?.active?.()?" · CUDA":" · Mac");
    pair.title=matching?.path||"";
  }
  for (const opt of $("modelSelect").options) {
    const model = state.models.find(m => m.name === opt.value);
    if (model) opt.disabled = !acceptsModel(model);
    else if(magi?.isModel?.(opt.value))opt.disabled=!magi.supports(state.mode);
  }
  if(state.expertMode && magi?.isModel?.(selected) && magi.supports(state.mode)){
    state.catalogMissingSelection=null;
    $("modelSelect").value=selected;
    updateModelMeta();
    return;
  }
  if(magi?.active?.()&&!magi.supports(state.mode))toast("此模式不支持 MAGI-2，已切回 H3");
  const options = state.models.filter(acceptsModel);
  if(exact&&selected&&!options.some(m=>m.name===selected)){
    state.catalogMissingSelection=selected;
    $("modelSelect").value="";state.currentModel=null;updateModelMeta();
    toast(document.documentElement.lang==="en"?"Selected model unavailable. No replacement selected. Review settings.":"原选模型当前不可用，未自动换成其他模型。请重新核对。","error");
    return;
  }
  state.catalogMissingSelection=null;
  const current = keepCurrent && state.expertMode && options.find((m) =>
    m.name === state.currentModel?.name || (state.currentModel?.sulphur_bf16 && m.sulphur_bf16));
  const choice =
    options.find(m=>m.name===requested) || current ||
    options.find((m) => m.preferred && m.available!==false) ||
    (state.mode==="viggle" && swapStudio.native() && options.find(m=>m.remix && m.available!==false)) ||
    options.find((m) => m.family === "minimax-h3" && m.available!==false && !m.sulphur) ||
    options.find(m=>m.available!==false && !m.sulphur) ||
    options.find(m=>!m.sulphur);
  $("modelSelect").value = choice?.name || "";
  if (state.currentModel !== choice || !choice || requested) updateModelMeta();
}
function currentModeModel() {
  if(window.magiStudio?.active?.())return null;
  const picked=state.models.find(m=>m.name===$("modelSelect").value);
  if(!picked&&state.catalogMissingSelection)return null;
  if(!acceptsModel(picked) || picked!==state.currentModel) {
    selectModelForMode(true, acceptsModel(picked)?picked.name:"");
    updateAdapters();
  }
  return state.currentModel;
}
function showConfiguredNames() {
  extraVideo.drawDials();
  const info = state.paths || {};
  for (const [id, key] of [
    ["clipSelect", "clip"],
    ["vaeVideo", "video"],
    ["vaeAudio", "audio"],
  ]) {
    const slot = info[key],
      option = $(id).options[0];
    if (!slot || !option) continue;
    if (key==="clip" && state.encoderPaths?.[option.value]) $(id).value=option.value;
    if (slot.custom) {
      option.textContent = slot.path.split("/").pop() + " · 自定";
      $(id).value = option.value;
    }
    option.title = slot.path;
  }
  for (const opt of $("clipSelect").options) {
    const p = state.encoderPaths?.[opt.value];
    if (!p) continue;
    opt.title = p;
    if (opt.value.startsWith("stargate_default_"))
      opt.textContent = "Qwen3-VL 32B · Q4_K_M · " + "默认";
    else if (opt.value.startsWith("library_")) opt.textContent = p.split("/").pop();
  }
  updatePathLabel(state.currentModel);
  for (const opt of $("loraSelect").options) {
    const item = state.loras?.find((l) => l.name === opt.value);
    if (!item) continue;
    opt.title = item.path;
    if (item.path && item.name.includes("_turbo_") && item.path.split("/").pop() !== item.name)
      opt.textContent = item.path.split("/").pop() + " · " + item.steps + " 步 · 自定";
  }
}
async function refreshConfiguredModels() {
  state.catalogLoading=(state.catalogLoading||0)+1;syncGenerateButton();
  try {
    if(!await loadCatalog())return;
    if(!state.expertMode)pickLoraSteps(readActiveMP()<=0.35?4:8);
    updateAdapters();updatePathLabel(state.currentModel);
    await modelCheckup();await loadHistory();
  }finally{
    state.catalogLoading--;syncGenerateButton();
    if(!state.catalogLoading)window.dispatchEvent(new Event("catalogchange"));
  }
}
const modelSections = [
  [
    "主模型",
    [
      [
        "fl2va",
        "FL2VA",
        "文生视频、首帧、首尾帧。支持 MiniMax-H3 或 HyperFlow Flash 的 GGUF、INT8 Safetensors。",
      ],
      ["ref2va", "Ref2VA", "参考生成和 Metal 换人。Viggle 需要原生 Ref2VA INT8。"],
      ["remix", "Remix Animate v2", "可选 · 参考生成和 Metal 换人，可搭配 Pika 6 步。"],
    ],
  ],
  ["其他视频模型",[
    ...[["h3_ref_bf16","H3 Ref2VA BF16"],["h3_clip_bf16","Qwen3-VL H3 BF16"],["sulphur_fl_bf16","Sulphur-3 FL2VA BF16"],["sulphur_ref_bf16","Sulphur-3 Ref2VA BF16"]].map(([id,label])=>[id,label,"Safetensors · SHA256"]),
    ["magi2","MAGI-2 · INT8 / W4A8 / QTIP","选择包含 diffusion_models、text_encoders、vae 和 loras 的根目录。各精度分别核验。"],
    ["sulphur3","Sulphur-3 Q4_K_M","H3 FL2VA · 固定版本 GGUF。"],["wan21","Wan 2.1 1.3B","固定版本 Diffusers 目录，需要完整 SHA256 校验。"],["wan_vace_14b","Wan 2.1 VACE 14B","固定版本 Diffusers 目录，需要完整 SHA256 校验。"],["ltx","LTX-Video 2B","固定版本 Diffusers 目录，需要完整 SHA256 校验。"],
    ...[["wan22_ti2v_5b","Wan 2.2 TI2V 5B"],["hunyuan","HunyuanVideo"],["ltx25_distilled_22b","LTX 2.5 Distilled 22B"]].map(([id,label])=>[id,label,"固定版本模型目录，需要完整 SHA256 校验。"])]],
  [
    "视频编码器与 VAE",
    [
      ["clip", "视频文本编码器", "含视觉模块的 H3 Qwen3-VL 32B。支持 GGUF 和实验性 ComfyUI INT8。可在工作台切回原版 Q4。"],
      ["video", "视频 VAE", "MiniMax-H3 视频编解码器 · Safetensors"],
      ["audio", "音频 VAE", "MiniMax-H3 音频编解码器 · Safetensors"],
    ],
  ],
  [
    "加速与换人",
    [
      ["turbo4", "Turbo 4 步", "快速档 · FL2V Turbo LoRA · Safetensors"],
      ["turbo8", "Turbo 8 步", "标准、精细与高清档 · FL2V Turbo LoRA · Safetensors"],
      ["ref4", "Ref2V Turbo 4", "可选 · Ref2VA · Turbo 4 步"],
      ["ref8", "Ref2V Turbo 8", "可选 · Ref2VA · Turbo 8 步"],
      ["pika", "Pika H3 Flex", "可选 · Ref2VA · BF16 · 6 步"],
      ["depth","Depth Anything V2","可选 · 人脸深度白模，选择含 config.json 和 model.safetensors 的本地目录。"],
      ["control","ControlNet Union 2.0","可选 · MiniMax-H3 Fun ControlNet · MPS"],
      ["viggle", "角色替换", "Viggle Remake 换人 LoRA · Safetensors"],
    ],
  ],
  [
    "视频放大",
    [
      ["seedvr2","SeedVR2 3B","可选 · SeedVR2-3B-MLX · config.json · transformer / vae / pos_emb"],
      ["swiftvr","SwiftVR","可选 · SwiftVR · transformer / reae / prompt_embedding"],
      ["latent2x", "Latent 2×", "可选 · MiniMax-H3 LatentResizer3D · BF16 Safetensors"],
      ["relay", "RelayVSR 2×", "视频超分辨率模型 · Safetensors"],
      ["decoder", "Flash VAE 2×", "RelayVSR 专用解码器 · Safetensors"],
    ],
  ],
  [
    "图片模型",
    [
      [
        "image",
        "Qwen-Image 2.1",
        "文生图和图片编辑。请选择含 transformer、text_encoder、vae、processor 的完整目录。恢复默认可切回原版。",
      ],
      ["moss","MOSS-Image SFT · MLX 8-bit","选择包含 transformer、text_encoder、tokenizer 和 vae 的 MOSS-Image SFT MLX 8-bit 文件夹。"],
      ["h3image","H3-Image","可选 · 选择 H3-Image 目录，或包含同系列图片主模型和 VAE 的 ComfyUI models 目录。"],
    ],
  ],
];
// Only requirements for the selected workflow belong in the blocking banner.
function workflowRequirements() {
  if (window.videoModelStudio?.active?.()) return {missing:state.currentModel?.available===false?[state.currentModel.label]:[],remote:!!window.stargateCompute?.active?.()};
  if (window.stargateCompute?.active?.() || window.magiStudio?.active?.()) return {missing:[],remote:true};
  if (!state.paths || state.catalogError) return {missing:[],unknown:true};
  const missing = [];
  const m=state.currentModel;
  if (!m || m.available===false) missing.push(variantForMode(state.mode)==="ref2va"?"Ref2VA":"FL2VA");
  for (const [slot,label] of [["clip","视频文本编码器"],["video","视频 VAE"],["audio","音频 VAE"]]) {
    const entry=state.paths[slot];
    if (!entry || entry.bytes) continue;
    // A different selected encoder may be in the catalog even if the default is offline.
    if (slot==="clip") {
      const selected=state.encoderPaths?.[$("clipSelect").value];
      if (selected && selected!==entry.path) continue;
    }
    missing.push(label);
  }
  if (state.mode==="viggle" && !swapStudio.native() && state.paths.viggle && !state.paths.viggle.bytes)
    missing.push("角色替换");
  return {missing};
}
function modelCheckup() {
  const info=workflowRequirements(), missing=info.missing;
  $("ckText").textContent = info.unknown
    ? "暂时无法读取模型配置，请检查模型路径或刷新。"
    : "当前模式缺少模型 · " + missing.join("、") + "。请检查模型路径或连接外置盘。";
  $("checkupBanner").style.display = missing.length || info.unknown ? "flex" : "none";
  window.updateWorkflowSummary?.();
}
const pathDialog = document.createElement("dialog");
pathDialog.id = "pathDialog";
pathDialog.setAttribute("aria-labelledby", "pathTitle");
pathDialog.innerHTML =
  '<header><h2 id="pathTitle">模型路径</h2>' +
  "<p>可选择本机或外置盘上的模型，也可粘贴路径。图片和视频分开设置，原文件保留在原处。</p>" +
  '<nav id="pathTabs" aria-label="模型类型"></nav></header><div id="pathFields"></div>' +
  '<footer><div id="pathMessage" role="alert"></div><button id="pathAll">全部恢复默认</button>' +
  '<button id="pathCancel">取消</button><button id="pathSave">保存并应用</button></footer>';
document.body.appendChild(pathDialog);
let pathBusy = false;
let pathEditors = {};
function showPathSection(index) {
  [...$("pathTabs").children].forEach((button, i) => {
    button.setAttribute("aria-pressed", String(i === index));
    $("pathFields").children[i].hidden = i !== index;
  });
  $("pathFields").scrollTop = 0;
  const downloads = index === modelSections.length;
  $("pathSave").hidden = $("pathAll").hidden = downloads;
  $("pathCancel").textContent = downloads ? "关闭" : "取消";
  if (downloads) pollOptional(); else clearTimeout(optionalTimer);
}
function buildPathRow(group, index, row, slot) {
  const [key, label, tip] = row;
  const el = document.createElement("div");
  el.className = "path-row";
  el.innerHTML =
    '<div class="path-title"><label></label><span class="path-status"></span>' +
    '<button class="path-reset">恢复默认</button></div><p class="path-tip"></p>' +
    '<div class="path-file"><input type="text" spellcheck="false" autocorrect="off" autocomplete="off">' +
    '<button class="path-pick">选择文件…</button></div>';
  const input = el.querySelector("input"),
    status = el.querySelector(".path-status");
  const pick = el.querySelector(".path-pick"),
    reset = el.querySelector(".path-reset");
  input.id = "path-" + key;
  el.querySelector("label").htmlFor = input.id;
  el.querySelector("label").textContent = label;
  el.querySelector(".path-tip").textContent = tip;
  input.value = slot.path;
  input.placeholder = slot.folder ? "粘贴完整模型目录" : "粘贴完整文件路径";
  if (slot.folder) pick.textContent = "选择目录…";
  reset.setAttribute("aria-label", label + " 恢复默认");
  pick.setAttribute("aria-label", label + (slot.folder ? " 选择目录" : " 选择文件"));
  let heretic;
  if (slot.heretic) {
    heretic = document.createElement("button");
    heretic.className = "heretic-select";
    heretic.setAttribute("aria-label", label + " 使用 Heretic");
    heretic.onclick = () => {
      input.value = slot.heretic;
      update();
      input.scrollLeft = input.scrollWidth;
    };
    reset.before(heretic);
  }
  function update() {
    const changed = input.value !== slot.path;
    const isDefault = input.value === slot.default;
    reset.disabled = isDefault;
    const active = slot.heretic && slot.heretic === input.value;
    if (heretic) {
      heretic.textContent = active ? "Heretic 已选" : "使用 Heretic";
      heretic.disabled = !!active;
    }
    input.title = input.value;
    input.removeAttribute("aria-invalid");
    if("root_ready" in slot&&!changed){
      status.dataset.warn=String(!slot.root_ready);
      status.textContent=slot.root_ready?(document.documentElement.lang==="en"?"Check each precision":"按精度检查"):(document.documentElement.lang==="en"?"Folder missing":"目录不可用");
      return;
    }
    status.dataset.warn = String(changed || !slot.bytes);
    status.textContent = changed
      ? isDefault
        ? "待恢复"
        : "待检查"
      : !slot.bytes
        ? "文件不可用"
        : (active ? "Heretic" : isDefault ? "默认" : "自定") +
          " · " +
          (slot.bytes / 1073741824).toFixed(2) +
          " GiB";
    $("pathMessage").textContent = "";
  }
  input.oninput = update;
  reset.onclick = () => {
    input.value = slot.default;
    update();
    input.scrollLeft = 0;
  };
  pick.onclick = async () => {
    if (pathBusy) return;
    try {
      const file = await window.webkit.messageHandlers.modelPicker.postMessage({
        slot: key,
        path: input.value,
      });
      if (file) {
        input.value = file;
        update();
        input.scrollLeft = input.scrollWidth;
      }
    } catch (e) {
      $("pathMessage").textContent = "无法打开选择器，可直接粘贴文件路径。";
    }
  };
  pathEditors[key] = { index, input, label, reset };
  group.appendChild(el);
  update();
}
let optionalTimer, optionalSeq = 0;
async function pollOptional(action) {
  clearTimeout(optionalTimer);
  const seq = ++optionalSeq;
  const button = $("weightAction");
  const el = $("weightItems");
  if (action) button.disabled = true;
  try {
    const info = await api("/api/optional-weights", action ? {
      method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({action})
    } : undefined);
    if (seq !== optionalSeq || !el.isConnected) return;
    const size = n => (n / 1e9).toFixed(2) + " GB";
    el.replaceChildren();
    for (const item of info.items) {
      const row = document.createElement("div");
      row.className = "path-row";
      const percent = Math.min(99.9, Math.floor(1000 * item.received / item.total)/10);
      const stateText = item.custom ? "自定" : item.ready ? "已安装" : !item.received ? (info.busy ? "等待下载" : "未安装") :
        size(item.received)+" / "+size(item.total)+" · "+percent.toFixed(1)+"%";
      const title = document.createElement("strong");
      title.textContent = item.label+" · "+(item.ready || item.received ? "" : size(item.total)+" · ")+stateText;
      const progress = document.createElement("progress");
      progress.max = item.total; progress.value = item.received;
      progress.setAttribute("aria-label",item.label);
      const path = document.createElement("p"); path.textContent = item.path;
      row.append(title, progress, path);
      if(item.single && !item.ready){
        const start=document.createElement("button");
        start.type="button"; start.className="btn"; start.disabled=info.busy;
        const en=document.documentElement.lang==="en";
        const action=item.received?(en?"Resume":"继续下载"):(en?"Download":"单独下载");
        start.textContent=action+" "+(item.action?item.label:"Singularity V3")+" · "+size(item.total-item.received);
        start.onclick=()=>pollOptional(item.action || "singularity"); row.append(start);
      }
      el.append(row);
    }
    const done = info.items.every(i=>i.single || i.ready);
    $("weightStatus").textContent = info.paused ? (info.busy ? "正在暂停…" : "已暂停，断点已保留") :
      (!info.busy && !done && info.message.startsWith("正在") ? "下载中断，可从断点继续" : info.message);
    button.hidden = done && !info.busy;
    button.disabled = info.busy && info.paused;
    button.textContent = info.busy ? "暂停下载" : info.items.some(i=>!i.single && i.received && !i.ready) ? "继续下载" :
      info.items.some(i=>!i.single && i.ready) ? "补齐 Remix / Pika" : "下载 Remix + Pika";
    button.dataset.action = info.busy ? "pause" : "resume";
    if (info.busy || action) optionalTimer = setTimeout(()=>pollOptional(),action?1200:3500);
    if (info.items.some(i=>!i.action && i.ready && ![...state.models,...state.loras].some(m=>m.path===i.path)))
      await refreshOptionalCatalog();
  } catch (err) {
    if (el.isConnected) {
      $("weightStatus").textContent = err.message;
      button.disabled = false;button.textContent = "刷新";button.dataset.action = "";
    }
  }
}
async function refreshOptionalCatalog(){
  // Insert newly verified options without disturbing the current selection or prompt.
  const [models, adapters] = await Promise.all([api("/api/models"), api("/api/loras")]);
  for (const m of models.models.filter(m=>(m.remix||m.singularity) && !state.models.some(v=>v.name===m.name))) {
    state.models.push(m);
    const o = new Option(m.label + " · " + m.size_gb + "G",m.name);
    o.title=m.path;o.disabled=!acceptsModel(m);
    ($("modelSelect").querySelector("optgroup") || $("modelSelect")).append(o);
  }
  for (const l of adapters.loras.filter(l=>l.pika && !state.loras.some(v=>v.name===l.name))) {
    state.loras.push(l);
    const o = new Option(l.label+" · 6 步 · "+l.size_gb+"G",l.name);
    o.title=l.path;o.dataset.steps="6";o.dataset.variant=l.variant;o.disabled=state.mode!=="ref2v";
    $("loraSelect").append(o);
  }
}
$("remixPreset").onclick = async () => {
  try {
    await refreshOptionalCatalog();
    if (state.mode!=="ref2v") return;
    const remix = state.models.find(m=>m.remix);
    if (!remix || !state.loras.some(l=>l.pika)) return window.showModelPaths("downloads");
    $("modelSelect").value=remix.name;
    updateModelMeta();
    toast("已选择 Remix Animate v2 + Pika · Euler 6 步","success");
  } catch (err) {toast(err.message,"error")}
};
pathDialog.addEventListener("close",()=>{clearTimeout(optionalTimer);optionalSeq++});
window.showModelPaths = async function (section) {
  if (pathDialog.open || pathBusy) return;
  try {
    const info = await api("/api/model-paths");
    if (pathDialog.open) return;
    pathEditors = {};
    $("pathTabs").replaceChildren();
    $("pathFields").replaceChildren();
    modelSections.forEach(([name, rows], i) => {
      const btn = document.createElement("button");
      btn.textContent = name;
      btn.onclick = () => showPathSection(i);
      $("pathTabs").appendChild(btn);
      const group = document.createElement("section");
      group.className = "path-group";
      for (const row of rows) buildPathRow(group, i, row, info.items[row[0]]);
      $("pathFields").appendChild(group);
    });
    const tab = document.createElement("button");
    tab.textContent = "模型下载";
    tab.onclick = () => showPathSection(modelSections.length);
    $("pathTabs").append(tab);
    const extra = document.createElement("section");
    extra.id = "weightDownloads";
    extra.className = "path-group";
    extra.innerHTML = '<div id="weightItems"></div><p id="weightStatus" role="status"></p>' +
      '<button type="button" id="weightAction" disabled>读取进度…</button>' +
      '<p>从 Hugging Face 下载到本机。支持暂停和断点续传，预留 12 GiB 可用空间。完成后自动校验，不替换已有模型。下载与路径设置分别生效。</p>' +
      '<p>下载后，在专家模式的「参考生成」中选择 Singularity V3、Remix Animate v2 或原版 Ref2VA。Pika 可在「加速 LoRA」中单独选择。</p>';
    $("pathFields").append(extra);
    modelScan.build(info.items.models.path,modelSections.length+1);
    $("weightAction").onclick = () => pollOptional($("weightAction").dataset.action);
    $("pathMessage").textContent = info.error || "";
    showPathSection(section === "downloads" ? modelSections.length : pathEditors[section]?.index ?? 0);
    pathDialog.returnValue = "cancel";
    pathDialog.showModal();
  } catch (e) {
    toast("读取模型路径失败 · " + e.message, "error");
  }
};
$("modelPathsButton").onclick = () => window.showModelPaths();
$("pathAll").onclick = () => Object.values(pathEditors).forEach((r) => r.reset.click());
$("pathCancel").onclick = () => pathDialog.close("cancel");
pathDialog.oncancel = (e) => {
  if (pathBusy) e.preventDefault();
};
pathDialog.onclose = () =>
  window.webkit?.messageHandlers.folders.postMessage(
    pathDialog.returnValue === "saved" ? "pathsSaved" : "pathsCancelled",
  );
$("pathSave").onclick = async () => {
  if (pathBusy) return;
  const paths = {};
  const error = (item, msg) => {
    if (item) {
      showPathSection(item.index);
      item.input.setAttribute("aria-invalid", "true");
      item.input.focus();
    }
    $("pathMessage").textContent = (item ? item.label + " · " : "") + msg;
  };
  for (const [key, item] of Object.entries(pathEditors)) {
    const p = item.input.value.trim();
    if (!p && key!=="models") {
      error(item, "请选择文件或点击恢复默认");
      return;
    }
    paths[key] = p;
  }
  pathBusy = true;
  $("pathSave").textContent = "正在检查…";
  $("pathFields").inert = true;
  $("pathSave").disabled = $("pathCancel").disabled = $("pathAll").disabled = true;
  try {
    await api("/api/model-paths", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paths }),
    });
    pathDialog.close("saved");
    await refreshConfiguredModels();
    if ($("imageStudio")?.open) await refreshImages();
    toast("模型路径已保存，下次生成使用新设置", "success");
  } catch (e) {
    $("pathFields").inert = false;
    const pos = e.message.indexOf("|");
    if (pathDialog.open)
      error(pos > 0 ? pathEditors[e.message.slice(0, pos)] : null, e.message.slice(pos + 1));
    else toast("路径已保存，请重新加载工作台 · " + e.message, "error");
  } finally {
    pathBusy = false;
    $("pathFields").inert = false;
    $("pathSave").disabled = $("pathCancel").disabled = $("pathAll").disabled = false;
    $("pathSave").textContent = "保存并应用";
  }
};

function restoreVideoMedia(draft) {
  function asset(id) {
    if (typeof id !== "string" || !/^[0-9a-f]{32}\.[a-z0-9]{2,6}$/.test(id)) throw Error("参考素材编号无效");
    const preview = API + "/api/asset/" + encodeURIComponent(id);
    return { file: { name: "已保存的素材." + id.split(".").pop() }, path: id, preview, vurl: preview };
  }
  if (draft.mode === "ref2v" && draft.refs) {
    Object.values(state.refAssets).flat().forEach(releaseRef);
    state.refAssets = {
      images: draft.refs.images.map((id,i)=>({...asset(id),promptOnly:!!draft.prompt_only_images?.includes(i+1)})),
      videos: draft.refs.videos.map((v) => {
        const item = asset(v.video);
        if (v.audio) {
          item.audioFile = asset(v.audio).file;
          item.audioPath = v.audio;
        }
        return item;
      }),
      audios: draft.refs.audios.map(asset),
    };
  }
  for (const [key, id] of [
    ["first", draft.image_path],
    ["last", draft.last_image_path],
  ]) {
    if (!id || !["i2v", "flf2v"].includes(draft.mode)) continue;
    setFrame(key,asset(id).path);
  }
}
window.reopenVideo = async function () {
  if (imageStudio.open || pathDialog.open) return;
  try {
    const job = await api("/api/last-video");
    if (
      $("prompt").value.trim() &&
      $("prompt").value.trim() !== job.prompt.trim() &&
      !studioLocale.confirm("要用最近的视频任务替换当前提示词、参考素材和参数吗？")
    )
      return;
    reuseSettings(job);
    if (job.mode === "ref2v") renderRefs();
  } catch (e) {
    toast(e.message, "error");
  }
};

// Switching transport must keep the current model, acceleration and swap controls.
async function refreshComputeCatalog(){
  state.catalogLoading=(state.catalogLoading||0)+1;syncGenerateButton();
  try{
    if(!await loadCatalog())return;
    currentModeModel();
    updateAdapters();swapStudio.refresh();
    if(window.stargateCompute.usesWorkbench())$("checkupBanner").style.display="none";
    else await modelCheckup();
  }finally{
    state.catalogLoading--;syncGenerateButton();
    if(!state.catalogLoading)window.dispatchEvent(new Event("catalogchange"));
  }
}
