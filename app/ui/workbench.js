const API = location.origin + location.pathname.slice(0, -1),
  $ = (e) => document.getElementById(e);
let state = {
  models: [],
  loras: [],
  mode: "t2v",
  currentModel: null,
  currentJob: null,
  activeJobs: [],
  serviceReady: !1,
  pollTimer: null,
  statusTimer: null,
  history: [],
  expertMode: "1" === (window.studioPreferences?.expert ?? localStorage.getItem("stargate-expert-mode")),
  refAssets: { images: [], videos: [], audios: [] },
  viggle: { source: null, sourceName: "", refs: Array(9).fill(null) },
};
function toast(e, t = "") {
  const a = $("toast");
  ((a.textContent = e),
    (a.className = "toast" + (t ? " " + t : "")),
    (a.style.display = "block"),
    clearTimeout(toast._t),
    (toast._t = setTimeout(() => (a.style.display = "none"), 3e3)));
}
async function api(e, t) {
  if(window.stargateCompute?.usesWorkbench() && ["/api/models","/api/loras","/api/text_encoders","/api/vae","/api/catalog"].includes(e))
    e+="?colab=1";
  if (t?.body instanceof FormData) {
    const f = t.body.get("file");
    const sep = e.includes("?") ? "&" : "?";
    e += sep + "ext=" + encodeURIComponent(f.name.split(".").pop().toLowerCase()) +
      "&name=" + encodeURIComponent(f.name.slice(0, 180));
    t = { method: "POST", body: f };
  }
  const a = await fetch(API + e, t);
  if (!a.ok) {const error=new Error((await a.text()).slice(0, 200));error.status=a.status;throw error}
  return a.json();
}
async function init() {
  if (
    (checkService(),
    (state.statusTimer = setInterval(checkService, 4e3)),
    await loadCatalog(),
    showConfiguredNames(),
    updateModeUI(),
    updateMPLabel(),
    syncModelToMode(),
    updateModelMeta(),
    applyExpertMode(),
    bindEvents(),
    bindInspiration(),
    loadPromptLibrary(),
    modelCheckup(),
    !state.expertMode)
  ) {
    const e = $("qualityGroup").querySelector('.quality[data-mp="0.5"]');
    e && e.click();
  }
  loadHistory();
}
function fmtGB(e) {
  return (e / 1024 ** 3).toFixed(1);
}
function syncGenerateButton() {
  const e = $("btnGenerate"),
    t = state.activeJobs.length;
  ((e.disabled = !state.serviceReady || t >= 8 || !!state.catalogLoading || !!state.submitting || mediaImports.size>0),
    ($("genLabel").textContent = mediaImports.size ? "正在导入素材…" : state.submitting ? "正在准备…" : t ? "加入队列 · " + t : window.stargateCompute?.active?.()?"生成视频（云端）":"生成视频"),
    (e.title = state.serviceReady
      ? t
        ? "依次执行，避免占满内存"
        : "点击生成视频"
      : "本地服务尚未就绪，请稍候…"),
    ($("btnStop").textContent = t > 1 ? "全部停止 · " + t : "停止生成"),
    ($("btnStop").style.display = t ? "block" : "none"));
  if(window.magiStudio?.active?.()){
    e.disabled ||= window.magiStudio.blocked();
    if(!mediaImports.size&&!state.submitting&&!t)$("genLabel").textContent=window.stargateCompute.provider()==="local"?"生成 MAGI-2 视频":"生成 MAGI-2 视频（云端）";
    if($("miError").textContent)e.title=$("miError").textContent;
  }
  if(!window.magiStudio?.active?.()){
    const reason=window.videoModelStudio?.blockReason?.();
    if(reason){e.disabled=true;e.title=reason;}
    if(window.videoModelStudio?.active?.()&&!mediaImports.size&&!state.submitting&&!t) $("genLabel").textContent=window.videoModelStudio.actionLabel();
  }
  if(window.videoPresetPreview?.pending?.()){
    e.disabled=true;e.title=window.videoPresetPreview.reason();
    $("genLabel").textContent=window.videoPresetPreview.reading()?document.documentElement.lang==="en"?"Reading imported settings…":"正在读取导入参数…":document.documentElement.lang==="en"?"Apply or discard imported settings":"请应用或放弃导入参数";
  }
  window.updateWorkflowSummary?.();
}
async function checkService() {
  if(state.checkingService)return state.checkingService;
  const check=readService();
  state.checkingService=check;
  try{return await check}finally{state.checkingService=null}
}
async function readService() {
  let e = !1,
    t = !1;
  try {
    const health = await api("/api/health",{signal:globalThis.AbortSignal?.timeout?.(10000)});
    e = !!health.comfy_connected;
    t = true;
    window.stargateCompute?.syncRuntime?.(health);
    if(state.initialized){
      window.recoverActiveVideoJobs?.(health);
      if(e&&state.catalogError&&!state.catalogLoading&&!state.serviceReady)refreshConfiguredModels().catch(()=>{});
    }
  } catch (e) {}
  const a = $("statusChip"), ready=e||(t&&(videoCloud.active()||window.videoModelStudio?.active?.()&&state.currentModel?.local_ready));
  ((state.serviceReady = ready),
    (ready)
      ? ((a.className = "status-chip online"), ($("statusText").textContent = videoCloud.active()?"云端模式 · 本机服务已连接":"本地服务就绪"))
      : ((a.className = "status-chip offline"),
        ($("statusText").textContent = t
          ? "引擎加载中…（首次较慢）"
          : "本地服务未连接 · 查看任务日志")),
    syncGenerateButton());
  try {
    const e = await api("/api/system",{signal:globalThis.AbortSignal?.timeout?.(10000)});
    if (e.ok) {
      state.lastMachine=e;
      if(document.querySelector(".res-bar"))delete document.querySelector(".res-bar").dataset.stale;
      window.updateWorkflowSummary?.();
      e.gpu && ($("gpuChip").textContent = "GPU " + e.gpu);
      const pressure=e.pressure;
      if($("ramChip"))$("ramChip").dataset.level=pressure==="critical"?"critical":pressure==="warn"?"warn":"";
      const swap=$("swapChip"),disk=$("diskChip");
      if(swap){
        swap.hidden=!Number.isFinite(e.swap_used);
        if(!swap.hidden){swap.textContent="Swap "+fmtGB(e.swap_used)+"G";swap.dataset.level=e.ram_total&&e.swap_used>e.ram_total*.25?"warn":""}
      }
      if(disk){
        disk.hidden=!Number.isFinite(e.disk_free);
        if(!disk.hidden){disk.textContent="磁盘剩余 "+fmtGB(e.disk_free)+"G";disk.dataset.level=e.disk_free<8*1024**3?"critical":e.disk_free<20*1024**3?"warn":""}
      }
      const t = (e, t) => {
        const a = Math.min(100, Math.round((e / t) * 100));
        return `<span class="meter"><i class="${a > 95 ? "hot" : a > 85 ? "warn" : ""}" style="width:${a}%"></i></span>`;
      };
      (e.vram_total &&
        ($("vramChip").innerHTML =
          `显存 <b>${fmtGB(e.vram_used)}</b><span class="sep">/ ${fmtGB(e.vram_total)}G</span>${t(e.vram_used, e.vram_total)}`),
        e.ram_total &&
          ($("ramChip").innerHTML =
            `统一内存 <b>${fmtGB(e.ram_used)}</b><span class="sep">/ ${fmtGB(e.ram_total)}G</span>${t(e.ram_used, e.ram_total)}`));
    }
  } catch (e) {
    state.lastMachine=null;
    if(document.querySelector(".res-bar"))document.querySelector(".res-bar").dataset.stale="true";
    window.updateWorkflowSummary?.();
  }
}
async function loadSelects(snapshot) {
  try {
    const e = snapshot || await api("/api/text_encoders"),
      t = snapshot || await api("/api/vae"),
      a = $("clipSelect");
    a.innerHTML = "";
    const s =
      e.text_encoders.find((e) => e.includes("heretic") && e.includes("nvfp4")) ||
      e.text_encoders.find((e) => !e.toLowerCase().endsWith(".gguf") && e!==window.precisionStudio?.clip) ||
      e.text_encoders[0];
    (e.text_encoders.forEach((e) => {
      const t = document.createElement("option");
      ((t.value = e), (t.textContent = e), a.appendChild(t));
    }),
      s && (a.value = s));
    const n = t.vae.filter((e) => e.includes("video")),
      o = t.vae.filter((e) => e.includes("audio")),
      i = (e, t) => {
        ((e.innerHTML = ""),
          t.forEach((t) => {
            const a = document.createElement("option");
            ((a.value = t), (a.textContent = t), e.appendChild(a));
          }));
      };
    // A missing audio/video VAE is not interchangeable with the other kind.
    // Actual file changes are made through the model path settings.
    for(const [el,options] of [[$("vaeVideo"),n],[$("vaeAudio"),o]]){
      i(el,options);
      if(!options.length)el.appendChild(new Option("文件不可用",""));
      el.disabled=!options.length;
    }
  } catch (e) {}
}
async function loadLoras(snapshot) {
  try {
    const e = snapshot || await api("/api/loras"),
      t = $("loraSelect");
    ((t.innerHTML = '<option value="">不使用 LoRA</option>'),
      e.loras.forEach((e) => {
        const a = document.createElement("option");
        ((a.value = e.name),
          (a.textContent = `${e.label || e.name}  ·  ${e.steps || "自定"}步  ·  ${e.available===false?"文件不可用":e.size_gb+"G"}`),
          (a.dataset.steps = e.steps || ""),
          (a.dataset.variant = e.variant),
          t.appendChild(a));
      }),
      (state.loras = e.loras));
  } catch (e) {}
}
function variantForMode(e) {
  return "ref2v" === e || "viggle" === e ? "ref2va" : "fl2va";
}
function syncModelToMode() {
  selectModelForMode();
}
function updateModelMeta() {
  if($("modelSelect").value&&state.models.some(m=>m.name===$("modelSelect").value))state.catalogMissingSelection=null;
  const video=window.videoModelStudio;
  if(window.magiStudio?.sync?.()){video?.hide?.();return;}
  if(video?.sync?.())return;
  const e = state.models.find((e) => e.name === $("modelSelect").value);
  if (((state.currentModel = e || null), updatePathLabel(e), !e)){
    $("modelMeta").textContent = "";
    modelCheckup();
    return;
  }
  const t = "hyperflow" === e.family,
    a = t ? "HyperFlow H3 Flash" : e.sulphur_bf16 ? "Sulphur-3 · BF16" : e.sulphur ? "Sulphur-3" : e.name===window.precisionStudio?.model ? "MiniMax-H3 BF16" : e.remix ? "Remix Animate v2" : e.singularity ? "Singularity V3" : "MiniMax-H3",
    s = t ? "HyperFlowLoader" : "gguf" === e.format ? "UnetLoaderGGUF" : "UNETLoader";
  $("modelMeta").innerHTML =
    `<b>${a}</b> · ${e.variant.toUpperCase()} · ${e.format.toUpperCase()} · ${e.size_gb}G<br><span id="computeEngine">${window.stargateCompute?.engine()||"Apple Silicon · 本地推理"}</span>`;
  const n = $("loraBlock"),
    o = $("loraSelect"),
    i = $("loraStrength");
  $("steps").disabled = false;
  $("remixPreset").hidden = state.mode !== "ref2v";
  if (t)
    (n.classList.add("disabled"),
      (o.disabled = !0),
      (i.disabled = !0),
      (o.value = ""),
      ($("loraNote").textContent = "HyperFlow 模型不支持加速 LoRA，已自动禁用。"),
      ($("steps").max = 8),
      ($("steps").value = 4),
      ($("sampler").value = "euler"),
      ($("modeHint").textContent = "HyperFlow 推荐 euler + 4/8 步，无需负面提示词。"));
  else {
    (n.classList.remove("disabled"),
      (o.disabled = !1),
      (i.disabled = !1),
      ($("steps").max = 40),
      ($("loraNote").textContent = "Pi-H3 使用 Euler 和标注步数。参考生成可选 Ref2V Turbo 4 / 8 步。要使用原生 20 步，请选择「不使用 LoRA」。"));
    const t = (state.loras || []).filter(l => l.available !== false),
      a = "ref2va" === e.variant ? "ref2v" : "fl2v",
      s = e.sulphur ? null : e.remix ? t.find((l) => l.pika) :
        t.find((l) => !l.fusion && l.variant === a && l.steps===8) || t.find((l) => !l.fusion && l.variant === a && !l.pika && l.steps);
    if (s) {
      o.value = s.name;
      const e = s.steps || 8;
      (($("steps").value = e), ($("sampler").value = "euler"));
    } else ((o.value = ""), ($("steps").value = 20), ($("sampler").value = "euler"));
    $("modeHint").textContent = "Euler 优先使用原生 Metal。高级采样、Viggle 和 2× 放大使用 MPS（实验性）。";
  }
  if(e.sulphur_bf16 && state.mode==="viggle"){
    $("swPreset").value="20";
    swapStudio.refresh();
  }
  window.precisionStudio?.modelChanged(e);
  $("stepsVal").textContent = $("steps").value;
  updateAdapters(true);
  window.magiStudio?.resumeH3?.(e);
  modelCheckup();
  if(e.sulphur)syncGenerateButton(); else if(window.videoModelStudio)syncGenerateButton();
}
function updateAdapters(reset = false) {
  if(window.magiStudio?.active?.()||window.videoModelStudio?.active?.())return;
  if (window.precisionStudio?.active())queueMicrotask(window.precisionStudio.display);
  studioTools.sync();
  const model = state.currentModel;
  const ref = state.mode === "ref2v";
  $("remixPreset").hidden = !ref;
  for (const opt of $("loraSelect").options) {
    opt.disabled = !!opt.value && (state.mode === "viggle" || (opt.dataset.variant === "ref2v") !== ref ||
      state.loras.some(l => l.name === opt.value && (l.available === false || (!model?.fusion_base && l.fusion))));
  }
  if (state.mode!=="viggle" && $("loraSelect").selectedOptions[0]?.disabled) $("loraSelect").value="";
  $("sampler").disabled = false;
  if (!model || model.family === "hyperflow") return;
  const adapter = state.loras.find(l => l.name === $("loraSelect").value);
  const pika = adapter?.pika && ref;
  const prev = $("loraSelect").dataset.pika === "yes";
  $("loraSelect").dataset.pika = pika ? "yes" : "no";
  const fusion = adapter?.fusion && ref;
  $("sampler").disabled = !!fusion;
  $("steps").disabled = !!pika || !!fusion;
  $("loraStrength").disabled = false;
  if (fusion) {
    $("steps").value = $("stepsVal").textContent = "8";
    $("sampler").value = "euler";
    if (reset) {
      $("loraStrength").value = "1";
      $("loraStrengthVal").textContent = "1.0";
    }
    $("loraNote").textContent = "LightX2V Turbo Fusion · Full · Ref2VA · Euler × 8";
    $("modeHint").textContent = "Turbo Fusion · Video 12 · Audio 3";
  } else if (pika) {
    $("steps").value = $("stepsVal").textContent = "6";
    if (reset) {
      $("loraStrength").value = "1";
      $("loraStrengthVal").textContent = "1.0";
      $("sampler").value = "euler";
    }
    $("loraNote").textContent = "Pika H3 Flex · 6 步 · 建议强度 1.0 · 请选择 LCM 或 Euler。";
    $("modeHint").textContent = "使用原生 Metal 和 Pika 的 6 步采样时间表。无需叠加其他 LoRA。";
  } else {
    if (prev && reset) $("sampler").value = "euler";
    $("loraNote").textContent = ref
      ? "参考生成可用 Ref2V Turbo 4 / 8 步或 Pika 6 步。选「不使用 LoRA」恢复为 20 步。"
      : "原生模式默认 20 步。选择加速 LoRA 会同步调整步数。";
    $("modeHint").textContent = "Euler 优先使用原生 Metal。高级采样、Viggle 和 2× 放大使用 MPS（实验性）。";
  }
}
function presetAdapter(variant, steps) {
  const exact = (state.loras || []).filter((l) => l.available !== false && !l.fusion && l.variant === variant && l.steps === steps);
  return exact.find((l) => l.name.includes("_turbo_")) || exact[0];
}
function pickLoraSteps(steps) {
  const model = state.currentModel;
  if(window.precisionStudio?.active())return;
  if (!model || model.family === "hyperflow" || state.mode === "viggle") return;
  const variant = model.variant === "ref2va" ? "ref2v" : "fl2v";
  const adapter = model.remix ? state.loras.find(l => l.pika && l.available !== false) : presetAdapter(variant, steps);
  $("loraSelect").value = adapter ? adapter.name : "";
  // A 4/8-step preset is only valid with the matching distilled adapter.
  // Native H3 without the adapter defaults to its normal 20-step schedule.
  $("steps").value = adapter?.steps || 20;
  $("stepsVal").textContent = $("steps").value;
  $("sampler").value = "euler";
  updateAdapters();
  if (!adapter)
    toast("找不到匹配的 " + steps + " 步 LoRA，使用原生 20 步。", "");
}
function readActiveMP() {
  const e =
    $("qualityGroup").querySelector(".quality.active") ||
    $("qualityGroup").querySelector(".quality:not(.expert-only)");
  return parseFloat(e && e.dataset.mp) || 0.3;
}
function applyQualityPreset(e) {
  (setDims(calcDims(e, ($("ratioGroup").querySelector(".active") || {}).dataset?.ratio || "16:9")),
    pickLoraSteps(e <= 0.35 ? 4 : 8));
}
function autoPickSimpleModel() {
  selectModelForMode(false);
}
function applyExpertMode() {
  document.body.classList.toggle("expert", state.expertMode);
  document.body.classList.toggle("simple", !state.expertMode);
  $("expertToggle").checked = state.expertMode;
}
function insertPrompt(e) {
  const t = $("prompt"),
    a = t.selectionStart ?? t.value.length,
    s = t.value.slice(0, a),
    n = t.value.slice(t.selectionEnd ?? a),
    o = s && !/\n$|\s$/.test(s) ? "，" : "";
  ((t.value = s + o + e + n), t.focus());
  const i = (s + o + e).length;
  (t.setSelectionRange(i, i),
    ($("charCount").textContent = t.value.length + " 字"),
    scheduleTiming(),
    toast("已插入提示词", "success"));
}
function bindEvents() {
  ($("expertToggle").addEventListener("change", (e) => {
    ((state.expertMode = e.target.checked),
      localStorage.setItem("stargate-expert-mode", state.expertMode ? "1" : "0"),
      applyExpertMode(),
      state.expertMode ? selectModelForMode() : (autoPickSimpleModel(), applyQualityPreset(readActiveMP())));
  }),
    $("modelSelect").addEventListener("change", updateModelMeta),
    $("loraSelect").addEventListener("change", (e) => {
      const t = e.target.selectedOptions[0];
      if (t && (!t.value || t.dataset.steps)) {
        $("steps").value = $("stepsVal").textContent = t.dataset.steps || "20";
        $("sampler").value = "euler";
      }
      updateAdapters(true);
    }),
    $("loraStrength").addEventListener(
      "input",
      (e) => ($("loraStrengthVal").textContent = parseFloat(e.target.value).toFixed(2)),
    ),
    $("steps").addEventListener("input", (e) => ($("stepsVal").textContent = e.target.value)),
    $("prompt").addEventListener(
      "input",
      (e) => ($("charCount").textContent = e.target.value.length + " 字"),
    ),
    $("btnRandomSeed").addEventListener(
      "click",
      () => ($("seed").value = Math.floor(Math.random() * 2 ** 31)),
    ),
    $("btnClearVram").addEventListener("click", clearVram),
    document.querySelectorAll(".ratio").forEach((e) => {
      e.addEventListener("click", () => {
        (document.querySelectorAll(".ratio").forEach((e) => e.classList.remove("active")),
          e.classList.add("active"),
          setDims(calcDims(readMP(), e.dataset.ratio)));
      });
    }),
    document.querySelectorAll(".quality").forEach((e) => {
      e.addEventListener("click", () => {
        (document.querySelectorAll(".quality").forEach((e) => e.classList.remove("active")),
          e.classList.add("active"));
        const t = ($("ratioGroup").querySelector(".active") || {}).dataset?.ratio || "16:9";
        (setDims(calcDims(parseFloat(e.dataset.mp), t)),
          state.expertMode || pickLoraSteps(parseFloat(e.dataset.mp) <= 0.35 ? 4 : 8));
      });
    }),
    $("btnSwapDim").addEventListener("click", () => {
      const e = parseInt($("width").value);
      setDims([parseInt($("height").value), e]);
    }),
    ["width", "height"].forEach((e) => {
      $(e).addEventListener("change", () => {
        const t = Math.max(256, Math.min(2048, parseInt($(e).value) || 512));
        (($(e).value = 32 * Math.round(t / 32)), updateMPLabel());
      });
    }),
    $("btnGenerate").addEventListener("click", generate),
    $("btnStop").addEventListener("click", stop),
    $("btnRefreshHistory").addEventListener("click", loadHistory),
    $("btnOpenModels").addEventListener("click", () => {
      window.showModelPaths();
    }),
    $("btnOpenFolder").addEventListener("click", () => {
      window.webkit.messageHandlers.folders.postMessage("history");
    }),
    document.querySelectorAll(".seg").forEach((e) => {
      e.addEventListener("click", () => {
        const enteringSwap=state.mode!=="viggle" && e.dataset.mode==="viggle";
        if(enteringSwap && state.currentModel?.sulphur_bf16){
          $("swEngine").value="metal";
          swapStudio.refresh();
        }
        (document.querySelectorAll(".seg").forEach((e) => e.classList.remove("active")),
          e.classList.add("active"),
          (state.mode = e.dataset.mode),
          updateModeUI(),
          selectModelForMode(!enteringSwap || !!state.currentModel?.sulphur_bf16),
          updateAdapters(),
          state.expertMode || pickLoraSteps(readActiveMP() <= 0.35 ? 4 : 8));
      });
    }),
    $("btnAdvToggle").addEventListener("click", () => {
      const e = $("btnAdvToggle"),
        t = "true" === e.getAttribute("aria-expanded");
      (e.setAttribute("aria-expanded", String(!t)),
        ($("advBody").style.display = t ? "none" : "block"),
        ($("advSummary").textContent = t ? "查看配置" : "点击收起"));
    }),
    $("fileFirst").addEventListener("change", (e) => handleFile(e, "thumbFirst")),
    $("fileLast").addEventListener("change", (e) => handleFile(e, "thumbLast")),
    bindDrop("uploadFirst", "thumbFirst"),
    bindDrop("uploadLast", "thumbLast"),
    bindRefPanel(),
    bindVigglePanel());
}
const MP_TABLE = [
  [0.2, 608, 352],
  [0.3, 736, 416],
  [0.4, 864, 480],
  [0.5, 960, 544],
  [0.6, 1056, 608],
  [0.7, 1152, 640],
  [0.8, 1216, 672],
  [0.9, 1280, 736],
  [0.98, 1344, 768],
  [1, 1376, 768],
  [1.2, 1504, 832],
  [1.5, 1664, 928],
  [1.8, 1824, 1024],
  [2, 1920, 1088],
];
function readMP() {
  return ((parseInt($("width").value) || 1344) * (parseInt($("height").value) || 768)) / 1e6;
}
function updateMPLabel() {
  const e = parseInt($("width").value) || 0,
    t = parseInt($("height").value) || 0;
  $("mpVal").textContent = ((e * t) / 1e6).toFixed(2) + " MP";
}
function calcDims(e, t) {
  const [a, s] = t.split(":").map(Number);
  let n, o;
  if ("16:9" === t) {
    let t = MP_TABLE[0];
    for (const a of MP_TABLE) Math.abs(a[0] - e) < Math.abs(t[0] - e) && (t = a);
    [n, o] = [t[1], t[2]];
  } else {
    const t = a / s;
    ((n = Math.sqrt(1e6 * e * t)),
      (o = n / t),
      (n = Math.max(256, 32 * Math.round(n / 32))),
      (o = Math.max(256, 32 * Math.round(o / 32))));
  }
  // A rounded portrait canvas can also exceed the native Metal pixel budget.
  if (e <= 1 && n * o > 1344 * 768) n > o ? n -= 32 : o -= 32;
  return [n, o];
}
function setDims([e, t]) {
  (($("width").value = e), ($("height").value = t), updateMPLabel());
}
function updateModeUI() {
  swapStudio.enter(state.mode);
  refModUI.mode();
  workspaceTools.mode();
  scheduleTiming();
  const e = "ref2v" === state.mode,
    t = "viggle" === state.mode;
  (($("uploadRow").style.display = e || t || "t2v" === state.mode ? "none" : "flex"),
    ($("refPanel").style.display = e ? "flex" : "none"),
    ($("vigglePanel").style.display = t ? "flex" : "none"),
    ($("secParams").style.display = t ? "none" : ""),
    ($("vgSkeletons").style.display = t ? "flex" : "none"),
    ($("uploadLast").style.display = "flf2v" === state.mode ? "flex" : "none"),
    ($("labelFirst").textContent = "首帧图"),
    e && renderRefs(),
    t && renderViggleRefs());
  modelCheckup();
}
let uploaded = { first: null, last: null };
// A slot has exactly one current import. Commit its preview and opaque asset
// ID together, and keep the last valid pair on failure.
const mediaImports=new Map();
function beginMediaImport(slot){
  const ticket=Symbol();
  mediaImports.set(slot,ticket);
  syncGenerateButton();
  return {
    current:()=>mediaImports.get(slot)===ticket,
    end(){if(this.current())invalidateMediaImport(slot)}
  };
}
function invalidateMediaImport(slot){
  if(mediaImports.delete(slot))syncGenerateButton();
}
function requireMediaReady(){
  if(mediaImports.size)throw Error("请等待素材导入完成");
}
window.requireMediaReady=requireMediaReady;
function releaseRef(item){
  for(const url of new Set([item?.preview,item?.vurl,item?.url]))
    if(url?.startsWith("blob:"))URL.revokeObjectURL(url);
}
const localMediaURL=id=>API+"/api/asset/"+encodeURIComponent(id);
function setFrame(slot,id){
  invalidateMediaImport(slot);
  uploaded[slot]=id;
  window.magiStudio?.refresh?.();
  const target=$(slot==="first"?"thumbFirst":"thumbLast");
  if(!id){target.textContent="+";return}
  const img=new Image();
  img.src=localMediaURL(id);
  target.replaceChildren(img);
}
async function uploadImageFile(file,target) {
  if(!file)return;
  if(!isKindFile(file,"images"))return toast("请拖入图片文件（png / jpg / webp）","error");
  const slot=target==="thumbFirst"?"first":"last", ticket=beginMediaImport(slot);
  try{
    const id=await uploadRefFile(file);
    if(!ticket.current())return;
    const img=new Image();
    img.src=localMediaURL(id);
    await img.decode();
    if(!ticket.current())return;
    setFrame(slot,id);
    toast("图片已上传","success");
  }catch(error){if(ticket.current())toast("上传失败: "+error.message,"error")}
  finally{ticket.end()}
}
function handleFile(e, t) {
  uploadImageFile(e.target.files[0], t);
  e.target.value="";
}
function bindDrop(e, t) {
  const a = $(e),
    s = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  let n = 0;
  (a.addEventListener("dragenter", (e) => {
    s(e) && (e.preventDefault(), e.stopPropagation(), (n += 1), a.classList.add("dragover"));
  }),
    a.addEventListener("dragover", (e) => {
      s(e) && (e.preventDefault(), e.stopPropagation(), (e.dataTransfer.dropEffect = "copy"));
    }),
    a.addEventListener("dragleave", (e) => {
      (e.preventDefault(),
        e.stopPropagation(),
        (n = Math.max(0, n - 1)),
        0 === n && a.classList.remove("dragover"));
    }),
    a.addEventListener("drop", (e) => {
      (e.preventDefault(), e.stopPropagation(), (n = 0), a.classList.remove("dragover"));
      const s = e.dataTransfer.files && e.dataTransfer.files[0];
      s && uploadImageFile(s, t);
    }));
}
function isFileDragGlobal(e) {
  return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
}
["dragover", "drop"].forEach((e) => {
  document.addEventListener(e, (e) => {
    isFileDragGlobal(e) && e.preventDefault();
  });
});
const VG_REF_LABELS = ["人物A · 头像", "人物A · 全身", "人物B · 头像", "人物B · 全身"],
  VG_SKELETONS = {
    single:
      "subject_definitions（主体定义）:\n<Subject 1> 是 <Video 1> 里的人物。TA 的头部、脸型和发型来自 <Picture 1>；身材体型和服装来自 <Picture 2>。\n<Video 1> 是本次要编辑的源视频，提供镜头结构、机位取景、人物动作、【场景：如教室 / 街头 / 卧室】背景、光照和画面字幕。\n<Audio 1> 是 <Video 1> 的同步音轨，将整段复用为成片的完整声音。\n\nsummary（编辑摘要）:\n[video editing + audio reuse] 成片是 <Video 1> 的换人版本：保留原来的机位构图、人物走位、动作、背景和光照，只替换主角。主角的头脸发型跟随 <Picture 1>，身材服装跟随 <Picture 2>，全程保持一致。\n\nshots（镜头描述）:\n[Shot 1]（【0.0s-结束时间，如 0.0s-8.0s】）：【按镜头顺序描述：谁在哪里做什么】.\n\nvisual_details（视觉细节）:\n皮肤质感和头发跟随 <Picture 1>；服装跟随 <Picture 2>。光照和调色继承 <Video 1>。【补充：如摘掉眼镜、保留配饰等】\n\ndialogue（对白）:\n无对白。<Audio 1> 整段复用（fully_copy），保留原声的音色、语气节奏、环境音和背景音乐。\n\nnon_diegetic_music（背景音乐）:\n除源视频音轨外没有额外音乐。",
    double:
      "subject_definitions（主体定义）:\n<Subject 1> 是 <Video 1> 里出现在【镜头/位置描述】的人物。TA 的头部、脸型和发型来自 <Picture 1>；身材体型和全身服装来自 <Picture 2>。\n<Subject 2> 是 <Video 1> 里出现在【镜头/位置描述】的人物。TA 的头部、脸型和发型来自 <Picture 3>；身材体型和全身服装来自 <Picture 4>。\n<Video 1> 是本次要编辑的源视频，提供镜头结构、机位取景、人物走位、动作、【场景】背景、光照和画面字幕。\n<Audio 1> 是 <Video 1> 的同步音轨，将整段复用为成片的完整声音。\n\nsummary（编辑摘要）:\n[video editing + audio reuse] 成片是 <Video 1> 的换人版本：保留原来的双机位镜头序列、机位构图、人物位置、动作与表情、背景和光照，只替换两个人物。人物1的头跟随 <Picture 1>、身体跟随 <Picture 2>；人物2的头跟随 <Picture 3>、身体跟随 <Picture 4>，全程保持一致。\n\nshots（镜头描述）:\n[Shot 1]（【0.0s-结束时间，如 0.0s-8.0s】）：【按镜头顺序描述两个人的位置与动作】.\n\nvisual_details（视觉细节）:\n皮肤质感和头发跟随各自头像参考图；服装跟随各自全身参考图。光照和调色继承 <Video 1>。【补充：如原始配饰的去除或保留】\n\ndialogue（对白）:\n无对白。<Audio 1> 整段复用（fully_copy），保留原声的音色、语气节奏、环境音和背景音乐。\n\nnon_diegetic_music（背景音乐）:\n除源视频音轨外没有额外音乐。",
    single_en:
      "subject_definitions:\n<Subject 1> is the person in <Video 1>. Their head, face, and hairstyle come from <Picture 1>; their body build, silhouette, and costume come from <Picture 2>.\n<Video 1> is the source video for the target edit, providing the shot structure, camera framing, actions, [setting, e.g. classroom, street or bedroom] background, lighting, and burned-in subtitles.\n<Audio 1> is the synchronized audio track of <Video 1>, reused in full as the target video's complete final audio track.\n\nsummary:\n[video editing + audio reuse] The target video is an edited version of <Video 1>. The original camera framing, character blocking, actions, background and lighting are preserved; only the main subject is replaced. The subject's head/face/hairstyle follow <Picture 1> and body/costume follow <Picture 2>, consistent across every frame.\n\nshots:\n[Shot 1] ([0.0s–end time]): [describe who does what and where, in shot order].\n\nvisual_details:\nSkin texture and hair follow <Picture 1>; clothing follows <Picture 2>. Lighting and color grading inherited from <Video 1>. [extra details, e.g. remove glasses and keep accessories]\n\ndialogue:\nNo dialogue. Reuse <Audio 1> as fully_copy, including voice timbre, delivery rhythm, room tone, and any background music on its original timeline.\n\nnon_diegetic_music:\nNone beyond the source audio.",
    double_en:
      "subject_definitions:\n<Subject 1> is the person in <Video 1> appearing in [shot or position]. Their head, face, and hairstyle come from <Picture 1>; their body build, silhouette, and full costume come from <Picture 2>.\n<Subject 2> is the person in <Video 1> appearing in [shot or position]. Their head, face, and hairstyle come from <Picture 3>; their body build, silhouette, and full costume come from <Picture 4>.\n<Video 1> is the source video for the target edit, providing the shot structure, camera framing, character blocking, actions, [setting] background, lighting, and burned-in subtitles.\n<Audio 1> is the synchronized audio track of <Video 1>, reused in full as the target video's complete final audio track.\n\nsummary:\n[video editing + audio reuse] The target video is an edited version of <Video 1>. The original two-shot sequence, camera positions and framing, character positions, actions and expressions, background and lighting are preserved; only the two subjects are replaced. Subject 1's head follows <Picture 1> and body follows <Picture 2>; Subject 2's head follows <Picture 3> and body follows <Picture 4>, consistent across every frame.\n\nshots:\n[Shot 1] ([0.0s–end time]): [describe both people’s positions and actions in shot order].\n\nvisual_details:\nSkin texture and hair follow the head references; clothing follows the body references. Lighting and color grading inherited from <Video 1>. [specify which accessories to remove or retain]\n\ndialogue:\nNo dialogue. Reuse <Audio 1> as fully_copy, including voice timbre, delivery rhythm, room tone, and any background music on its original timeline.\n\nnon_diegetic_music:\nNone beyond the source audio.",
  };
function renderViggleRefs() {
  $("vgRefs").innerHTML = state.viggle.refs
    .map((e, t) => {
      if (e) {
        const a = `<Picture ${t + 1}>`;
        return `<div class="vg-ref has" draggable="true" tabindex="0" data-vg-idx="${t}">\n        <img src="${e.url}" alt="">\n        <button type="button" class="vg-ref-tag" data-vg-tag="${a}" title="点击插入提示词">&lt;Picture ${t + 1}&gt;</button>\n        <span class="vg-ref-label">${VG_REF_LABELS[t]||"Picture "+(t+1)}</span>\n        <button type="button" class="vg-ref-del" data-vg-del="${t}" title="移除这张图">×</button>\n      </div>`;
      }
      return `<label class="vg-ref empty" tabindex="0" role="button" data-vg-idx="${t}" title="点击或拖入图片">\n      <input type="file" class="vg-ref-file" data-vg-file="${t}" accept="image/*" multiple hidden />\n      <span class="vg-ref-plus">+</span>\n      <span class="vg-ref-label">${VG_REF_LABELS[t]||"Picture "+(t+1)}</span>\n      <span class="drop-hint">拖入图片</span>\n    </label>`;
    })
    .join("");
  swapStudio.refresh();
  workspaceTools.promptImages(true);
}
let fillingViggle=false;
async function uploadViggleRefs(input, slot=-1) {
  const files=Array.from(input);
  if (!files.length) return;
  if (fillingViggle) return toast("请等待参考图上传完成","error");
  if (!files.every(f=>isKindFile(f,"images"))) return toast("请选择图片文件（png / jpg / webp）","error");
  const refs=state.viggle.refs, before=refs.slice();
  const replace=files.length===1 && refs[slot];
  const limit=swapStudio.native()?9:4;
  if (before.filter(Boolean).length+files.length-(replace?1:0)>limit)
    return toast("角色替换支持 1 条源视频，Metal 最多 9 张图片，Viggle 最多 4 张","error");
  fillingViggle=true;
  const pending=beginMediaImport("portraits");
  try {
    const paths=[];
    for(const file of files)paths.push(await uploadRefFile(file));
    if(!pending.current()||state.viggle.refs!==refs || before.some((item,i)=>refs[i]!==item))
      return toast("参考图已变动，请重新添加","error");
    releaseRef(replace);
    paths.forEach((path,i)=>{
      const index=replace?slot:refs.findIndex(x=>!x);
      refs[index]={path,url:localMediaURL(path),promptOnly:!!replace?.promptOnly};
    });
    renderViggleRefs();
    toast("参考图已上传","success");
  }catch(e){toast(e.message,"error")}
  finally{fillingViggle=false;pending.end()}
}
async function uploadViggleSource(file) {
  if(!file)return;
  if(!isKindFile(file,"videos"))return toast("请选择视频文件（mp4 / webm / mov）","error");
  const ticket=beginMediaImport("source");
  try{
    const temp=URL.createObjectURL(file);
    let dur;
    try{dur=await mediaViews.duration(temp)}finally{URL.revokeObjectURL(temp)}
    if(!ticket.current())return;
    if(dur<0.208)throw Error("视频过短（至少 0.21 秒）");
    const path=await uploadRefFile(file);
    if(!ticket.current())return;
    setSwapSource(path,dur,file.name);
    swapStudio.refresh();
    toast("源视频已上传","success");
  }catch(error){if(ticket.current())toast("上传失败: "+error.message,"error")}
  finally{ticket.end()}
}
function setSwapSource(path,dur,name){
  invalidateMediaImport("source");
  releaseRef(state.viggle.source);
  state.viggle.source={path,url:localMediaURL(path),dur};
  const el=$("vgSource");
  el.classList.add("has");
  el.querySelector(".vg-src-icon").textContent="✓";
  el.querySelector(".vg-src-text").textContent=name+" · "+dur.toFixed(1)+" 秒";
  $("vgSrcInfo").textContent=dur.toFixed(1)+" 秒";
  $("vgSrcTag").style.display="";
}
function bindVigglePanel() {
  ($("vgFileSource").addEventListener("change", (e) => {uploadViggleSource(e.target.files[0]);e.target.value=""}),
    $("vgSource").addEventListener("click", (e) => {
      const t = e.target.closest("[data-vg-tag]");
      if (t) return (e.preventDefault(), e.stopPropagation(), void insertPrompt(t.dataset.vgTag));
      // Native label activation opens the picker once, including keyboard input.
    }));
  const e = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files"),
    t = (t, a) => {
      (t.addEventListener("dragover", (a) => {
        e(a) &&
          (a.preventDefault(),
          a.stopPropagation(),
          (a.dataTransfer.dropEffect = "copy"),
          t.classList.add("dragover"));
      }),
        t.addEventListener("dragleave", () => t.classList.remove("dragover")),
        t.addEventListener("drop", (s) => {
          e(s) &&
            (s.preventDefault(),
            s.stopPropagation(),
            t.classList.remove("dragover"),
            a(s.dataTransfer.files,s.target));
        }));
    };
  (t($("vgSource"), (e) => uploadViggleSource(e[0])),
    t($("vgRefs"),(files,target)=>uploadViggleRefs(files,Number(target.closest("[data-vg-idx]")?.dataset.vgIdx))));
  ($("vgRefs").addEventListener("change", (e) => {
      const t=e.target.closest(".vg-ref-file");
      if(t){uploadViggleRefs(t.files,Number(t.dataset.vgFile));t.value=""}
    }),
    $("vgRefs").addEventListener("click", (e) => {
      const t = e.target.closest("[data-vg-tag]");
      if (t) return (e.stopPropagation(), void insertPrompt(t.dataset.vgTag));
      const a = e.target.closest("[data-vg-del]");
      if (a) {
        const e = parseInt(a.dataset.vgDel,10),t=state.viggle.refs[e];
        if(!t)return;
        const before={picture:[...state.viggle.refs],video:[],audio:[]};
        const after={picture:before.picture.slice(),video:[],audio:[]};
        after.picture.splice(e,1);after.picture.push(null);
        const change=remapReferencePrompt(before,after,true);
        if(!change)return;
        const pins=$("swPins")?.value.trim().split(/[,，\s]+/);
        if(pins?.length===before.picture.filter(Boolean).length){
          const pinIndex=before.picture.slice(0,e).filter(Boolean).length;
          pins.splice(pinIndex,1);$("swPins").value=pins.join(", ");
        }
        releaseRef(t);state.viggle.refs.splice(e,1);state.viggle.refs.push(null);
        renderViggleRefs();applyRefRemap(change);
        if(!change.changed)toast("素材已移除，请核对提示词和分镜");
        return;
      }

    }),
    $("vgQuality").addEventListener("click", (e) => {
      const t = e.target.closest("[data-se]");
      t &&
        $("vgQuality")
          .querySelectorAll(".vq")
          .forEach((e) => e.classList.toggle("active", e === t));
    }),
    document.querySelectorAll(".skel-btn").forEach((e) =>
      e.addEventListener("click", () => {
        if ($("prompt").value.trim() && !studioLocale.confirm("用骨架模板替换当前提示词内容？")) return;
        const t = VG_SKELETONS[e.dataset.skel] || "";
        (($("prompt").value = t), ($("charCount").textContent = t.length + " 字"));
      }),
    ));
}
const REF_LIMITS = {
  get images(){return window.videoModelStudio?.vace?.()?3:9},
  get videos(){return window.videoModelStudio?.vace?.()?2:window.magiStudio?.active?.()?3:4},
  get audios(){return window.videoModelStudio?.vace?.()?0:window.magiStudio?.active?.()?3:Math.max(0,3-state.refAssets.videos.filter(v=>v.audioPath).length)}
};
function refTag(e, t) {
  if ("images" === e) return `<Picture ${t + 1}>`;
  if ("videos" === e) return `<Video ${t + 1}>`;
  if ("audios" === e) {
    return `<Audio ${state.refAssets.videos.filter((e) => e.audioFile).length + t + 1}>`;
  }
  return "";
}
function audioTag(e) {
  let t = 0;
  for (let a = 0; a <= e; a++) state.refAssets.videos[a]?.audioFile && t++;
  return `<Audio ${t}>`;
}
async function uploadRefFile(e) {
  const t = new FormData();
  t.append("file", e);
  return (await api("/api/upload", { method: "POST", body: t })).path;
}
function acceptFor(e) {
  return "images" === e
    ? "image/*"
    : "videos" === e
      ? "video/mp4,video/webm,video/quicktime,video/*"
      : "audio/*";
}
function isKindFile(e, t) {
  return (
    !!e &&
    ("images" === t
      ? e.type.startsWith("image/")
      : "videos" === t
        ? e.type.startsWith("video/")
        : e.type.startsWith("audio/"))
  );
}
// Keep explicit numbered media tokens attached to the same assets when
// a deletion or a newly bound soundtrack changes the numbering.
function refIdentities(refs=state.refAssets) {
  return {picture:[...refs.images],video:[...refs.videos],
    audio:[...refs.videos.filter(v=>v.audioPath),...refs.audios]};
}
function remapReferencePrompt(before,after,confirmRemoval=false) {
  const maps=Object.fromEntries(Object.keys(before).map(key=>[key,before[key].map(item=>item?after[key].indexOf(item)+1:undefined)]));
  const field=$("prompt");let removed=0;
  const text=field.value.replace(/([<@]\s*(图片|图像|Picture|Image|视频|Video|音频|音乐|Audio)\s*)(\d+)(\s*>|\b)/gi,
    (tag,prefix,type,num,suffix)=>{
      const key=/^(视频|video)$/i.test(type)?"video":/^(音频|音乐|audio)$/i.test(type)?"audio":"picture";
      const n=maps[key][+num-1];
      if(n===undefined)return tag;
      if(!n){removed++;return ""}
      return prefix+n+suffix;
    });
  if(removed&&confirmRemoval&&!studioLocale.confirm("提示词中引用了要移除的素材。继续将删除对应标签，并自动调整其余标签编号。请重新检查当前提示词和分镜。"))return null;
  return {text,changed:text!==field.value};
}
function applyRefRemap(change) {
  if(!change?.changed)return;
  $("prompt").value=change.text;
  $("prompt").dispatchEvent(new Event("input",{bubbles:true}));
  toast("参考素材编号已调整，请核对提示词和分镜");
}
function bindRefPanel() {
  ($("refPanel").addEventListener("click", (e) => {
    const t = e.target.closest("[data-ref-add]");
    if (t) return void $(`refFile-${t.dataset.refAdd}`).click();
    const a = e.target.closest("[data-ref-del]");
    if (a) {
      e.stopPropagation();
      const { refDel: t, refIdx: s } = a.dataset;
      const index=parseInt(s,10),before=refIdentities(),after=refIdentities();
      const item=t==="video-audio"?state.refAssets.videos[index]:state.refAssets[t]?.[index];
      if(!item)return;
      if(t==="images")after.picture.splice(index,1);
      if(t==="videos")after.video.splice(index,1);
      if(t==="video-audio"||t==="videos"||t==="audios")after.audio=after.audio.filter(x=>x!==item);
      const change=remapReferencePrompt(before,after,true);
      if(!change)return;
      if(t==="video-audio"){item.audioFile=null;item.audioPath=null;}
      else releaseRef(state.refAssets[t].splice(index,1)[0]);
      renderRefs();applyRefRemap(change);
      if(!change.changed)toast("素材已移除，请核对提示词和分镜");
      return;
    }
    const s = e.target.closest("[data-ref-copy]");
    if (s) return (e.stopPropagation(), void insertPrompt(s.dataset.refCopy));
    const n = e.target.closest("[data-audio-slot]");
    n && $(`refAudioFile-${n.dataset.audioSlot}`).click();
  }),
    $("refPanel").addEventListener("change", (e) => {
      const t = e.target;
      if (t.id)
        if (t.id.startsWith("refFile-")) {
          const e = t.id.slice(8),
            a = Array.from(t.files || []);
          ((t.value = ""), a.length && handleRefFiles(e, a));
        } else if (t.id.startsWith("refAudioFile-")) {
          const e = parseInt(t.id.slice(13), 10),
            a = t.files[0];
          ((t.value = ""), a && handleBoundAudio(a, e));
        }
    }),
    ["refImages", "refVideos", "refAudios"].forEach((e) => {
      const t = $(e);
      if (!t) return;
      let a = 0;
      (t.addEventListener("dragenter", (e) => {
        isFileDrag(e) && (e.preventDefault(), e.stopPropagation(), a++, t.classList.add("dragover"));
      }),
        t.addEventListener("dragover", (e) => {
          isFileDrag(e) && (e.preventDefault(), e.stopPropagation());
        }),
        t.addEventListener("dragleave", (e) => {
          isFileDrag(e) &&
            (e.preventDefault(),
            e.stopPropagation(),
            (a = Math.max(0, a - 1)),
            0 === a && t.classList.remove("dragover"));
        }),
        t.addEventListener("drop", (s) => {
          if (!isFileDrag(s)) return;
          (s.preventDefault(), s.stopPropagation(), (a = 0), t.classList.remove("dragover"));
          handleRefFiles(
            "refImages" === e ? "images" : "refVideos" === e ? "videos" : "audios",
            Array.from(s.dataTransfer.files || []), Number(s.target.closest(".ref-card.filled")?.dataset.idx),
          );
        }));
    }));
}
function isFileDrag(e) {
  return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
}
async function handleRefFiles(kind, input, slot=-1) {
  const list=state.refAssets[kind],old=list[slot];
  const replace=old && input.length===1;
  const files=Array.from(input).filter(f=>isKindFile(f,kind));
  if(!files.length || files.length!==input.length)return toast("请检查素材类型","error");
  if(!replace&&files.length>Math.max(0,REF_LIMITS[kind]-list.length))
    return toast("素材数量已达上限，请减少选择后重试","error");
  const ticket=beginMediaImport("refs-"+kind+"-"+slot);
  try{
    const entries=[];
    for(const file of files){
      const path=await uploadRefFile(file);
      if(!ticket.current()||list!==state.refAssets[kind])return;
      const item={file:{name:file.name,type:file.type},path};
      if(kind==="videos")item.vurl=localMediaURL(path);
      if(kind==="images")item.preview=localMediaURL(path);
      entries.push(item);
    }
    if(replace){
      if(list[slot]!==old)return;
      releaseRef(old);
      list[slot]={...old,...entries[0]};
    }else{
      if(list.length+entries.length>REF_LIMITS[kind])throw Error("素材数量已达上限");
      list.push(...entries);
    }
    renderRefs();
    toast("已添加 "+entries.length+" 个参考素材","success");
  }catch(err){if(ticket.current())toast("上传失败: "+err.message,"error")}
  finally{ticket.end()}
}
async function handleBoundAudio(file,index) {
  if(!isKindFile(file,"audios"))return toast("请上传音频文件（wav / mp3 / m4a）","error");
  if(window.magiStudio?.active?.())return toast("MAGI-2 不支持绑定音轨，请解绑并添加为独立音频。","error");
  const item=state.refAssets.videos[index];
  const room=()=>item.audioPath||state.refAssets.videos.filter(v=>v.audioPath).length+state.refAssets.audios.length<3;
  if(!item||!room())return toast("最多使用三条音频（含绑定音轨）","error");
  const ticket=beginMediaImport("audio-"+index);
  try{
    const path=await uploadRefFile(file);
    if(!ticket.current()||!item||item!==state.refAssets.videos[index])return;
    if(!room())throw Error("最多使用三条音频（含绑定音轨）");
    const before=refIdentities();
    item.audioFile={name:file.name};item.audioPath=path;
    const remap=remapReferencePrompt(before,refIdentities());
    renderRefs();applyRefRemap(remap);
    if(!remap.changed)toast("已为 Video "+(index+1)+" 绑定音轨","success");
  }catch(err){if(ticket.current())toast("上传失败: "+err.message,"error")}
  finally{ticket.end()}
}
function renderRefs() {
  mediaViews.release($("refVideos"));
  scheduleTiming();
  const e = state.refAssets;
  (($("refImgCount").textContent = `${e.images.length} / ${REF_LIMITS.images}`),
    ($("refVidCount").textContent = `${e.videos.length} / ${REF_LIMITS.videos}`),
    ($("refAudCount").textContent = `${e.audios.length} / ${REF_LIMITS.audios}`));
  $("refImages").innerHTML =
    e.images.map((e, t) => refCardHTML("images", t, e)).join("") + addCardHTML("images");
  $("refVideos").innerHTML =
    e.videos
      .map((e, t) => {
        const a = refTag("videos", t),
          s = audioTag(t),
          n = e.audioPath
            ? `<div class="ref-audio-slot has-audio" tabindex="0" role="group" data-audio-slot="${t}" title="点击更换音轨"><span class="slot-tag">${escapeHtml(s)}</span> ${escapeHtml(e.audioFile.name)}<button class="ref-del" data-ref-del="video-audio" data-ref-idx="${t}" title="移除音轨">×</button></div>`
            : `<div class="ref-audio-slot" tabindex="0" role="button" data-audio-slot="${t}" title="点击上传绑定音轨">+ 绑定音轨</div>`;
        return `<div class="ref-card filled" draggable="true" tabindex="0" data-ref-drop="videos" data-idx="${t}">\n      <button class="ref-del" data-ref-del="videos" data-ref-idx="${t}" title="移除">×</button>\n      ${e.vurl ? `<span class="ref-preview video" data-cover-url="/api/asset-cover/${encodeURIComponent(e.path)}"><span data-cover-target>▷</span></span>` : `<div class="ref-media">${escapeHtml(e.file.name)}</div>`}\n      <div class="ref-foot"><span class="ref-tag" tabindex="0" role="button" data-ref-copy="${a}" title="点击插入提示词">${escapeHtml(a)}</span><span class="ref-name">${escapeHtml(e.file.name)}</span></div>\n      ${n}\n      <input type="file" id="refAudioFile-${t}" accept="audio/*" hidden />\n    </div>`;
      })
      .join("") + addCardHTML("videos");
  mediaViews.watch($("refVideos"));
  $("refAudios").innerHTML =
    e.audios
      .map((e, t) => {
        const a = refTag("audios", t);
        return `<div class="ref-card filled" draggable="true" tabindex="0" data-ref-drop="audios" data-idx="${t}">\n      <button class="ref-del" data-ref-del="audios" data-ref-idx="${t}" title="移除">×</button>\n      <div class="ref-media">♪ ${escapeHtml(e.file.name)}</div>\n      <div class="ref-foot"><span class="ref-tag" tabindex="0" role="button" data-ref-copy="${a}" title="点击插入提示词">${escapeHtml(a)}</span><span class="ref-name">Audio</span></div>\n    </div>`;
      })
      .join("") + addCardHTML("audios");
  workspaceTools.references();
  window.magiStudio?.refresh?.();
}
function refCardHTML(e, t, a) {
  const s = refTag(e, t);
  return `<div class="ref-card filled" draggable="true" tabindex="0" data-ref-drop="${e}" data-idx="${t}">\n    <button class="ref-del" data-ref-del="${e}" data-ref-idx="${t}" title="移除">×</button>\n    ${"images" === e ? `<img class="ref-preview" src="${a.preview || ""}" alt="">` : `<div class="ref-media">${escapeHtml(a.file.name)}</div>`}\n    <div class="ref-foot"><span class="ref-tag" tabindex="0" role="button" data-ref-copy="${s}" title="点击插入提示词">${escapeHtml(s)}</span><span class="ref-name">${escapeHtml(a.file.name)}</span></div>\n  </div>`;
}
function addCardHTML(e) {
  if (state.refAssets[e].length >= REF_LIMITS[e]) return "";
  return `<div class="ref-card add" tabindex="0" role="button" data-ref-add="${e}" title="点击或拖入"><span>+</span><span class="add-label">${"images" === e ? "加图片" : "videos" === e ? "加视频" : "加音频"}</span>\n    <input type="file" id="refFile-${e}" accept="${acceptFor(e)}" hidden multiple /></div>`;
}
function escapeHtml(e) {
  return String(e).replace(
    /[&<>"']/g,
    (e) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[e],
  );
}
async function clearVram() {
  const button = $("btnClearVram");
  button.disabled = true;
  try {
    const info = await api("/api/clear_vram", { method: "POST" });
    toast(info.message, "success");
    await checkService();
  } catch (e) {
    toast("清理失败 · " + e.message, "error");
  } finally {
    button.disabled = false;
  }
}
function videoDraft(forBoard=false) {
  requireMediaReady();
  if(state.catalogLoading)throw Error("正在同步模型，请稍候");
  if(window.magiStudio?.active?.()){
    return window.magiStudio.draft(forBoard);
  }
  if(window.precisionStudio?.active() && !window.precisionStudio.available())
    throw Error("请检查所选引擎是否支持 BF16 与当前模式");
  currentModeModel();
  if(window.videoModelStudio?.active?.()){
    return window.videoModelStudio.draft(forBoard);
  }
  const a = 32 * Math.round((parseInt($("width").value) || 1344) / 32),
    s = 32 * Math.round((parseInt($("height").value) || 768) / 32),
    n =
      $("duration").value === "auto" && state.mode !== "viggle"
        ? null
        : parseFloat($("duration").value) || 5.2;
  let o = Math.max(5, Math.round(24 * n));
  o += (22 - (o % 17)) % 17;
  const i = parseInt($("seed").value);
  const r = {
    mode: state.mode,
    quality: $("macExport").value,
    seconds: n,
    duration_mode: n === null ? "auto" : "manual",
    prompt: $("prompt").value,
    width: a,
    height: s,
    length: o,
    steps: parseInt($("steps").value),
    seed: Number.isFinite(i) ? i : -1,
    sampler_name: $("sampler").value,
    clip_name: $("clipSelect").value,
    vae_video: $("vaeVideo").value,
    vae_audio: $("vaeAudio").value,
    lora_name: $("loraSelect").disabled ? null : $("loraSelect").value || null,
    lora_strength: parseFloat($("loraStrength").value),
  };
  if (
    ("t2v" !== state.mode && "ref2v" !== state.mode && uploaded.first && (r.image_path = uploaded.first),
    "flf2v" === state.mode && uploaded.last && (r.last_image_path = uploaded.last),
    "ref2v" === state.mode)
  ) {
    const e = state.refAssets;
    r.refs = {
      images: e.images.map((e) => e.path),
      videos: e.videos.map((e) => ({ video: e.path, audio: e.audioPath || null })),
      audios: e.audios.map((e) => e.path),
    };
  }
  if (state.mode !== "viggle") studioTools.addParams(r);
  else swapStudio.prepare(r,state.currentModel,forBoard);
  refModUI.apply(r);
  if (!forBoard && state.mode!=="viggle") longVideo.apply(r);
  workspaceTools.apply(r,forBoard);
  window.precisionStudio?.apply(r);
  if(state.currentModel?.sulphur)Object.assign(r,window.videoModelStudio.licenseFields());
  return {model:state.currentModel?.name || "",params:r};
}
async function generate() {
  if(window.videoPresetPreview?.pending?.()){window.videoPresetPreview.reveal();return toast(window.videoPresetPreview.reason(),"error");}
  if(state.submitting||state.catalogLoading)return;
  if (!state.serviceReady) return void toast("服务尚未就绪，请稍候…", "error");
  if(window.magiStudio?.active?.())return window.magiStudio.submit();
  const e = currentModeModel();
  const blocked=window.videoModelStudio?.blockReason?.();if(blocked)return toast(blocked,"error");
  if ((!e || e.available===false) && !videoCloud.active())
    return void toast(variantForMode(state.mode)==="ref2va"?"请在模型路径中配置 Ref2VA":"请在模型路径中配置 FL2VA","error");
  const t = state.mode === "viggle" ? swapStudio.prompt() : $("prompt").value.trim();
  if (!t) return void toast("请输入提示词", "error");
  if (state.mode === "i2v" && !uploaded.first) return toast("请先选择首帧","error");
  if (state.mode === "flf2v" && !uploaded.last) return toast("请先选择尾帧","error");
  if (state.mode === "ref2v") {
    const e = state.refAssets;
    if (!e.images.length && !e.videos.length && !e.audios.length)
      return void toast("请至少添加一个参考素材（图片 / 视频 / 音频）", "error");
  }
  let r;
  try { r = videoDraft().params; } catch(err) { return toast(err.message,"error"); }
  if(r.mode==="diffusers_video"&&r.seconds>(e.name==="ltx25_distilled_22b"&&r.resolution==="1080"?3:5)){
    state.submitting=true;syncGenerateButton();
    try{return await stargateBoard.queueLong({model:e.name,params:r})}
    catch(err){toast(err.message,"error")}
    finally{state.submitting=false;syncGenerateButton()}
    return;
  }
  if(r.longform&&!r.prompt.includes("||")&&!r.longform.follow&&!studioLocale.confirm("每窗将重复同一段提示词，动作可能循环。继续生成？"))return;
  const correctFace=r.mode==="ref2v"&&$("woFace")?.checked&&!$("woFaceRow").hidden;
  if(correctFace&&(!r.refs?.images.length||e?.family!=="minimax-h3"||r.seconds>15||r.longform||videoCloud.active()||$("xaRelay")?.checked))
    return toast("自动修脸需要本机 H3 参考生成、第一张人物图和不超过 15 秒的片段，不能同时自动超分","error");
  if (r.seed < 0) $(r.mode==="diffusers_video"?"vmSeed":r.mode==="viggle" ? "swSeed" : "seed").value = r.seed = Math.floor(Math.random() * 2 ** 31);
  state.submitting=true;
  (($("btnGenerate").disabled = !0),
    ($("genLabel").textContent = "提交中…"),
    ($("emptyState").style.display = "none"),
    ($("progressOverlay").style.display = "flex"),
    ($("progressFill").style.width = "5%"),
    ($("progressText").textContent = "正在提交任务…"));
  try {
    const body={model:state.currentModel?.name || "",params:r,...(correctFace?{auto_face:true}:{}),auto_relay:r.mode==="diffusers_video"?false:extraVideo.requestRelay(r)};
    if (!videoCloud.active() && window.reviewLocalVideo && !(await window.reviewLocalVideo(body))) {
      restorePreview();
      return;
    }
    const t = await videoCloud.submit(body);
    if (t.error) throw new Error(t.error);
    if (typeof t.job_id !== "string" || !t.job_id) throw Error("服务未返回任务编号，请在任务管理中核对后重试");
    if(correctFace)$("woFace").checked=false;
    window.videoModelStudio?.afterSubmit?.();
    (t.warning && toast(t.warning, "error"),
      (state.currentJob = t.job_id),
      state.activeJobs.push(t.job_id),
      addGenPlaceholder(t.job_id, r.prompt),
      restorePreview(),
      syncGenerateButton(),
      toast(
        t.duration_plan ? "已加入队列 · 自动 " + t.duration_plan.seconds + " 秒" : "已加入生成队列",
        "success",
      ),
      startJobPolling());
    return t.job_id;
  } catch (e) {
    restorePreview();
    (syncGenerateButton(), toast(e.message, "error"));
  } finally {state.submitting=false;syncGenerateButton()}
}
function restorePreview(){
  $("progressOverlay").style.display="none";
  const player=$("resultVideo"), hasVideo=!!player.getAttribute("src");
  player.style.display=hasVideo?"block":"none";
  $("emptyState").style.display=hasVideo?"none":"flex";
}
function addGenPlaceholder(e, prompt = "视频任务") {
  try {
    if (document.getElementById("histGen-" + e)) return;
    const t = $("historyStrip"),
      a = t.querySelector(".history-empty");
    a && a.remove();
    const s = document.createElement("div");
    ((s.className = "hist-gen"),
      (s.id = "histGen-" + e),
      (s.dataset.start = Date.now()),
      (s.innerHTML = '<div class="hg-bar"><i></i></div><div class="hg-text">排队中…</div>'));
    const label = document.createElement("span");
    label.textContent = prompt;
    label.className = "hg-title";
    label.title = prompt;
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "hg-cancel";
    cancel.textContent = "取消此任务";
    cancel.addEventListener("click", () => cancelVideoJobs([e]));
    s.prepend(label);
    s.append(cancel);
    t.prepend(s);
  } catch (e) {}
}
// Standalone and storyboard jobs share the same poller and terminal events.
const jobObservers=new Map();
function waitForVideoJob(id,progress){
  return new Promise((resolve,reject)=>{
    jobObservers.set(id,{progress,resolve,reject});
    pollActiveJobs();
  });
}
function startJobPolling() {
  state.pollTimer || (state.pollTimer = setInterval(pollActiveJobs, 2e3));
}
async function pollActiveJobs() {
  if(state.polling)return state.polling;
  const round=pollVideoRound();
  state.polling=round;
  try{return await round}finally{state.polling=null}
}
async function pollVideoRound(){
  if (!state.activeJobs.length) return (clearInterval(state.pollTimer), void (state.pollTimer = null));
  for (const e of [...state.activeJobs]) {
    let t = null;
    try {
      t = await api("/api/job/" + e,{signal:globalThis.AbortSignal?.timeout?.(10000)});
    } catch (err) {
      globalThis.renderPollFailed?.(e);
      continue;
    }
    if (!state.activeJobs.includes(e)) continue;
    if(t.upscale||t.owned===false)globalThis.updateUpscaleStatus?.(e,t);
    if(t.owned===false||t.status==="unavailable"||(t.status==="error"&&t.error==="任务不存在")){
      const message=document.documentElement.lang==="en"?"This window cannot read the job status. Check Tasks or the original window; no job was resubmitted.":"当前窗口无法读取该任务状态，请核对任务管理或原工作台；没有重新提交任务。";
      forgetVideoJob(e,{status:"unavailable",error:message});
      loadHistory();toast(message);
      continue;
    }
    globalThis.renderPollRecovered?.(e,t);
    if(state.stopping?.has(e)&&["queued","running"].includes(t.status))continue;
    if(t.status==="cancelling"){
      showStopping(e,t.elapsed);
      continue;
    }
    workspaceTools.progress(e,t);
    if(t.status==="running")window.renderStage?.(e,t);
    const a = document.getElementById("histGen-" + e),
      s = a ? a.querySelector(".hg-text") : null;
    if ("running" === t.status || "queued" === t.status) {
      jobObservers.get(e)?.progress(t);
      if (s && a) {
        const e = Math.round((Date.now() - Number(a.dataset.start || Date.now())) / 1e3),
          n = a.querySelector(".hg-bar i");
        if ("queued" === t.status) {
          s.textContent = t.waiting_for?.startsWith("队列暂停") ? t.waiting_for : "排队中 · 第 " + (t.ahead + 1) + " 项" + (t.waiting_for?.startsWith("图片") ? " · " + t.waiting_for : "");
          a.dataset.start = Date.now();
        }
        else {
          const a = ["生成中 " + (t.elapsed??e) + "s"];
          if (t.cloud_rate) a.push("≈ "+(t.elapsed*t.cloud_rate/3600).toFixed(3)+" "+t.cloud_unit);
          (t.note && a.push(t.note),
            ($("progressText").textContent = a.join(" · ")),
            ($("progressFill").style.width = (t.progress || 5) + "%"),
            t.progress &&
              t.progress > 5 &&
              (a.push(t.progress + "%"),
              n && ((n.style.animation = "none"), (n.style.width = t.progress + "%"))),
            (s.textContent = a.join(" · ")));
        }
      }
    } else if (["done","error","cancelled"].includes(t.status)) {
      forgetVideoJob(e,t);
      if (t.status === "done") {
        const child = t.relay_job||t.face_job;
        if (child && !state.activeJobs.includes(child)) {
          state.activeJobs.push(child);
          state.currentJob = child;
          addGenPlaceholder(child, (t.face_job?"Face · ":"RelayVSR 2× · ") + e);
        }
        handleResult(t);
        if(t.relay_file?.saved)toast((document.documentElement.lang==="en"?"Saved beside original · ":"已存到原视频目录 · ")+t.relay_file.saved,"success");
        else if(t.relay_file?.warning)toast(t.relay_file.warning,"error");
        else if(t.face_error)toast(t.face_error,"error");
        else if(t.face_job)toast("原片已保留，自动修脸已排队","success");
        else if (t.relay_error) toast(t.relay_error, "error");
        else if (child) toast("已保留二采成片，RelayVSR 2× 已排队", "success");
      }
      else {
        loadHistory();
        if (t.status === "error") toast("生成失败 · " + (t.error || t.status), "error");
      }
      if (t.release_warning) toast("未确认 GPU 已释放，请检查云平台控制台","error");
    }
  }
  syncGenerateButton();
}
function handleResult(e) {
  $("progressOverlay").style.display = "none";
  const t = e.result?.videos || [];
  if (!t.length) return (toast("生成完成，但未找到视频文件", ""), void loadHistory());
  const a = t[t.length - 1],
    s = a.filename || (a.filename_subfolder ? a.filename_subfolder + "/" + a.filename : null);
  if (s) {
    const e = API + "/api/output/" + encodeURIComponent(s.split("/").pop()) + "?t=" + Date.now();
    (($("resultVideo").src = e),
      ($("resultVideo").style.display = "block"),
      ($("emptyState").style.display = "none"));
  }
  workspaceTools.notify();
  (toast("生成完成！", "success"), loadHistory());
}
function showStopping(id,elapsed){
  (state.stopping??=new Set()).add(id);
  const label=document.documentElement.lang==="en"?"Stopping · Checking cleanup…":"正在停止 · 等待清理确认…";
  const card=$("histGen-"+id);
  if(card){
    card.querySelector(".hg-text").textContent=label;
    card.querySelector(".hg-cancel").disabled=true;
  }
  jobObservers.get(id)?.progress({status:"cancelling",note:label});
  if(elapsed!=null)window.renderStage?.(id,{note:label,elapsed});
}
function reportCleanup(id,job){
  if(!job?.cloud)return;
  const en=document.documentElement.lang==="en",tr=(zh,eng)=>en?eng:zh;
  const ssh=["hyperstack","deepinfra_ssh"].includes(job.provider);
  const web=job.web_runtime||["web_check","web_attached"].includes(job.allocation);
  const canceled=job.status==="cancelled";
  if(!ssh&&!web&&!job.release_warning&&!job.retained&&!canceled&&!job.released)return;
  const status=canceled?tr("本机任务已停止","Local task stopped"):job.status==="done"?tr("已完成","Completed"):tr("任务失败","Failed");
  const parts=[id.slice(-8),status];
  let warn=false;
  if(ssh||web){
    warn=job.remote_cleanup!=="confirmed";
    parts.push(warn?tr("远端清理未确认，请检查会话","Remote cleanup unconfirmed. Check session"):
      tr("远端任务文件已清理","Remote job files cleared"));
    parts.push(ssh?tr("SSH 任务不会退租，节点可能继续计费","SSH node rental continues until ended separately"):
      tr("网页环境请在 Colab 手动终止","Terminate the web runtime in Colab"));
  }else if(job.retained)parts.push(tr("保留环境可能继续计费","Retained runtime may still incur charges"));
  else if(job.released)parts.push(tr("已确认释放 GPU","GPU release confirmed"));
  else if(job.provider==="colab"&&(["not_requested","unavailable","rejected"].includes(job.allocation)||job.no_active_sessions))
    parts.push(tr("未新建或未发现活动会话","No allocation or active session found"));
  else if(job.provider!=="deepinfra"){
    warn=true;parts.push(tr("GPU 释放未确认，请检查云平台","GPU release unconfirmed. Check provider"));
  }
  for(const panel of [$("jobReceipts"),job.image?$("imReceipts"):null]){
    if(!panel)continue;
    const line=document.createElement("div"),dismiss=document.createElement("button");
    line.className=warn?"warning":"";
    line.textContent=parts.join(" · ");
    dismiss.type="button";dismiss.textContent="×";
    dismiss.setAttribute("aria-label",tr("关闭这条提示","Dismiss notice"));
    dismiss.onclick=()=>line.remove();
    line.append(dismiss);panel.prepend(line);
    const ordinary=panel.querySelectorAll("div:not(.warning)");
    if(ordinary.length>4)ordinary[ordinary.length-1].remove();
  }
}
function forgetVideoJob(id,completed=null) {
  state.stopping?.delete(id);
  const observer=jobObservers.get(id);
  jobObservers.delete(id);
  if(completed?.status==="done")observer?.resolve(completed.result?.videos?.[0]?.filename||id+".mp4");
  else observer?.reject(Error(completed?.error||"已取消"));
  reportCleanup(id,completed);
  window.clearRenderStage?.(id);
  if(typeof studioTools!=="undefined")studioTools.onJobSettled?.(id,completed);
  workspaceTools.dismissPreview(id);
  state.activeJobs = state.activeJobs.filter((job) => job !== id);
  state.currentJob = state.activeJobs.at(-1) || null;
  document.getElementById("histGen-" + id)?.remove();
  if (!state.activeJobs.length&&!state.submitting)restorePreview();
}
async function cancelVideoJobs(ids) {
  if (!ids.length) return;
  const question = ids.length > 1
    ? "停止全部 " + ids.length + " 个视频任务？将同时取消排队中的视频。"
    : "取消这一个视频任务？其他任务和已完成的作品会保留。";
  if (!studioLocale.confirm(question)) return;
  let count = 0;
  for (const id of ids) {
    if (!state.activeJobs.includes(id)) continue;
    try {
      const result = await api("/api/cancel/" + id, { method: "POST" });
      if (result.ok && state.activeJobs.includes(id)) {
        if(result.pending)showStopping(id);
        else forgetVideoJob(id);
        count++;
      }
    } catch (err) { toast("取消失败 · " + err.message, "error"); }
  }
  syncGenerateButton();
  if (count&&!state.stopping?.size)toast("已取消 " + count + " 个视频任务", "");
  loadHistory();
}
function stop() { return cancelVideoJobs([...state.activeJobs]); }
function reuseSettings(e) {
  if (e) {
    if(e.mode==="magi2")return window.magiStudio.restore(e);
    if(e.mode==="diffusers_video")return window.videoModelStudio.restore(e);
    if(state.models.some(m=>m.name===e.model&&m.sulphur)){state.expertMode=true;applyExpertMode();window.videoModelStudio.clearLicense();}
    if(e.magi_refine_source)return window.magiStudio.open(e);
    if(e.model && e.model===window.precisionStudio?.model &&
       (window.stargateCompute?.provider?.()==="deepinfra" || window.stargateCompute.tela?.()))
      return toast("当前引擎不支持 BF16 高清","error");
    if(e.mode==="flf2v" && !e.image_path)setFrame("first",null);
    if(e.mode==="flf2v" && !e.last_image_path)setFrame("last",null);
    restoreVideoMedia(e);
    $("macExport").value = e.quality || "native";
    if (
      (e.mode &&
        ((state.mode = e.mode),
        document
          .querySelectorAll(".seg")
          .forEach((t) => t.classList.toggle("active", t.dataset.mode === e.mode)),
        updateModeUI()),
      selectModelForMode(!window.magiStudio?.active?.(),e.model||""),
      void 0 !== e.prompt &&
        (($("prompt").value = e.prompt), ($("charCount").textContent = e.prompt.length + " 字")),
      e.width && e.height)
    ) {
      (($("width").value = e.width), ($("height").value = e.height), updateMPLabel());
      const t = (e.width * e.height) / 1e6;
      document
        .querySelectorAll(".quality")
        .forEach((e) => e.classList.toggle("active", Math.abs(parseFloat(e.dataset.mp) - t) < 0.06));
    }
    const clip=Object.keys(state.encoderPaths||{}).find(key=>e.encoder_path && state.encoderPaths[key]===e.encoder_path) || e.clip_name;
    if (clip && [...$("clipSelect").options].some(o => o.value === clip)) {
      $("clipSelect").value=clip;
      updatePathLabel(state.currentModel);
    }
    studioTools.restore(e);
    refModUI.restore(e);
    restoreTiming(e);
    longVideo.restore(e);
    workspaceTools.restore(e);
    (void 0 !== e.seed && ($("seed").value = e.seed),
      e.short_edge &&
        document
          .querySelectorAll("#vgQuality .vq")
          .forEach((t) => t.classList.toggle("active", t.dataset.se === String(e.short_edge))),
      "viggle" === e.mode && swapStudio.restore(e),
      (e.sampler_name || e.sampler) && ($("sampler").value = e.sampler_name || e.sampler),
      e.steps && (($("steps").value = e.steps), ($("stepsVal").textContent = e.steps)),
      !$("loraSelect").disabled && ($("loraSelect").value = e.lora_name || ""),
      void 0 !== e.lora_strength &&
        (($("loraStrength").value = e.lora_strength),
        ($("loraStrengthVal").textContent = parseFloat(e.lora_strength).toFixed(2))),
      updateAdapters(),
      e.encoder_path && state.encoderPaths?.[$("clipSelect").value]!==e.encoder_path
        ? toast("上次的文本编码器路径已改变，请核对模型路径", "error")
        : toast("已复用参数（含种子），可直接重新生成", "success"));
  }
}
// A row of native <video> layers may turn blank when WebKit recomposites
// the scroller. Use stills here; only the selected movie needs a player.
let historyRevision = 0;

function historyCard(item, reusable, regenerate) {
  const card = document.createElement("div");
  card.className = "hist-card";
  card.tabIndex = 0;
  card.setAttribute("role","group");
  card.setAttribute("aria-label",item.name);
  card.addEventListener("keydown",event=>{
    if (event.target===card && (event.key==="Enter"||event.key===" ")) {
      event.preventDefault();
      card.click();
    }
  });
  card.title = item.name;
  card.dataset.url = API + "/api/output/" + encodeURIComponent(item.name);
  card.dataset.coverUrl = "/api/history/cover/" + encodeURIComponent(item.name);
  card.dataset.version = item.cover_version || "";
  card.innerHTML = `
    <span class="hist-thumb" data-cover-target aria-hidden="true">▷</span>
    <button type="button" class="hist-trash" title="移到废纸篓">
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>删除</button>
    <span class="hist-dur"></span>
    <span class="hist-name"></span>
    <div class="hist-actions">
      <button class="save-movie" title="原样保存这条视频">另存为</button>
      ${reusable ? '<button class="hist-reuse" title="复用这组参数（含种子）">复用参数</button>' : ""}
      ${regenerate ? '<button class="hist-regen" title="用这组参数立即再生成一条">再来一张 ↻</button>' : ""}
      ${item.settings?.mode !== "viggle_2x" ? '<button class="hist-up2x" title="用 RelayVSR 把这条视频放大 2 倍">⤢ 2x 放大</button>' : ""}
    </div>`;
  return card;
}

function syncHistoryCards(strip, items) {
  const existing = new Map([...strip.querySelectorAll(".hist-card")].map(card => [card.title, card]));
  const names = new Set(items.map(item => item.name));
  for (const [name, card] of existing) if (!names.has(name)) card.remove();
  strip.querySelector(".history-empty")?.remove();
  if (!items.length && !strip.querySelector(".hist-gen")) {
    strip.innerHTML = '<span class="history-empty">生成历史将显示在这里</span>';
    return;
  }
  // Preserve live queue entries, loaded covers and the horizontal scroll position.
  let next = strip.querySelector(".hist-card");
  for (const item of items) {
    const s = item.settings || {};
    const reusable = s.seed !== undefined && !!s.model && !s.finish_op;
    const regenerate = reusable && !s.magi_refine_source && s.mode === "t2v";
    const label = s.backend === "cloud" && s.cloud_render
      ? `${s.cloud_render.provider} · ${s.cloud_render.gpu} · ${s.cloud_render.weights?.base || s.cloud_render.profile}`
      : reusable ? `${String(s.model).replace(/\.(gguf|safetensors)$/i, "").slice(0, 18)} · seed ${s.seed}`
      : item.name.replace(/\.(mp4|webm|gif)$/i, "");
    let card = existing.get(item.name);
    if (card && (card.dataset.version !== (item.cover_version || "") ||
        !!card.querySelector(".hist-reuse") !== reusable ||
        !!card.querySelector(".hist-regen") !== regenerate ||
        !!card.querySelector(".hist-up2x") !== (s.mode !== "viggle_2x"))) {
      if (card === next) next = card.nextElementSibling;
      card.remove();
      card = null;
    }
    if (!card) card = historyCard(item, reusable, regenerate);
    if (card !== next) strip.insertBefore(card, next);
    next = card.nextElementSibling;
    const caption = card.querySelector(".hist-name");
    if (caption.textContent !== label) caption.textContent = label;
    if (card.dataset.cover === "failed") delete card.dataset.cover;
  }
  mediaViews.watch($("historyStrip"));
}

async function loadHistory() {
  const strip = $("historyStrip"), revision = ++historyRevision;
  try {
    const {items} = await api("/api/history");
    if (revision !== historyRevision || !Array.isArray(items)) return;
    syncHistoryCards(strip, items);
    state.history = items;
    $("histCount").textContent = items.length ? `${items.length} 个作品` : "";
    window.syncCloudCompare?.(items);
  } catch {
    if (revision === historyRevision && !strip.querySelector(".hist-gen, .hist-card"))
      strip.innerHTML = '<span class="history-empty">历史加载失败</span>';
  }
}

async function queueRelayVideo(source,output="2x",ticket) {
  const params={mode:"viggle_2x",source_video:source,seed:-1};
  if(output!=="2x")params.relay_output=output;
  const job=await videoCloud.submit(ticket?{params,relay_ticket:ticket}:{params});
  if (!job?.job_id) throw Error(job?.error || "RelayVSR · "+(document.documentElement.lang==="en"?"Could not queue":"提交失败"));
  state.activeJobs.push(job.job_id);
  addGenPlaceholder(job.job_id, "RelayVSR · "+(output==="2x"?"2×":output));
  startJobPolling();
  toast(document.documentElement.lang==="en"?"Queued · See Upscale status":"已加入放大队列 · 可查看强化状态","success");
}

function bindExternalRelay() {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const button=document.createElement("button"),picker=document.createElement("input");
  button.type="button";button.id="relayExternal";button.className="text-btn";
  picker.type="file";picker.hidden=true;picker.accept=".mp4,.mov,.m4v,.webm,.mkv,.avi";
  const group=document.createElement("span"),size=document.createElement("select");
  group.className="relayExternalGroup";group.setAttribute("translate","no");
  size.id="relayOutput";size.className="select sm";
  for(const [value,label] of [["2x","2×"],["1080p","1080p · 1920 × 1080"],["2K","2K · 2560 × 1440"],
      ["4K","4K · 3840 × 2160"],["8K","8K · 7680 × 4320"]])size.add(new Option(label,value));
  group.append(size,button,picker);
  $("histCount").after(group);
  function label(){
    button.textContent=button.disabled?tr("正在处理…","Working…"):tr("⤢ 外部视频…","⤢ External video…");
    size.disabled=button.disabled;
    size.setAttribute("aria-label",tr("外部视频导出分辨率","External video output resolution"));
    size.title=tr("先选导出分辨率，再选择外部视频。竖屏自动适配。","Choose output resolution before selecting a video. Portrait adapts automatically.");
    button.title=tr("RelayVSR · 选择外部视频放大，另存到作品库","RelayVSR · Upscale a video file and save a new gallery video");
  }
  label();
  new MutationObserver(label).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  const native=window.webkit?.messageHandlers?.relayFile;
  button.onclick=async()=>{
    if(!state.serviceReady)return toast("本地服务尚未就绪，请稍候再试","error");
    if(!native)return picker.click();
    try{await selected(await native.postMessage("choose"))}
    catch(e){toast(e.message,"error")}
  };
  picker.onchange=()=>{
    const file=picker.files[0];picker.value="";
    return selected(file);
  };
  window.reselectRelay=async id=>{
    if(!native)throw Error(tr("请从 Mac 应用重新选择视频","Select the file in the Mac app"));
    const file=await native.postMessage("choose");
    if(!file)throw Error(tr("已取消选择原视频","File selection cancelled"));
    const imported=await native.postMessage(file.key);
    if(imported.path!==id)throw Error(tr("源视频不匹配，未提交","Source video does not match. Nothing queued."));
    return imported.ticket;
  };
  async function selected(file){
    if(!file||button.disabled)return;
    if(!/\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(file.name)||!file.size||file.size>2**31)
      return toast(tr("请选择不超过 2 GiB 的视频文件","Choose a video up to 2 GiB")+" · "+picker.accept,"error");
    const key=videoCloud.selectionKey(),target=videoCloud.publicTarget();
    const cloud=target.provider!=="local";
    const device=cloud?[target.provider,target.gpu].filter(Boolean).join(" · "):tr("本机 Mac","Local Mac");
    const limit=cloud?"1080p":"4K";
    const output=size.value,hosted=target.provider==="deepinfra";
    const description=output==="2x"?"":size.selectedOptions[0].textContent+
      tr(" · 超分后等比缩放，竖屏自动适配，不裁切。"," · Fit after upscaling, portrait supported, no cropping.")+"\n";
    const save=native?tr("成片另存到原视频所在文件夹，也保留在作品库。","Save a new file beside the original and keep a gallery copy."):
      tr("浏览器仅保存到作品库。","Browser mode saves to the gallery only.");
    if(!window.confirm((hosted?"DeepInfra LTX Upscale":"RelayVSR 2×")+" · "+device+"\n"+file.name+"\n"+description+
      tr("输入上限 "+limit+" / 120 秒。导入本机素材库，输出 24 fps。",
         "Up to "+limit+" / 120 s. Import locally at 24 fps.")+"\n"+save+
      (cloud?tr("\n下一步核对云端任务，确认后才上传。","\nReview the cloud job before any remote upload."):"")))return;
    button.disabled=true;label();
    try{
      const imported=native?await native.postMessage(file.key):{path:await uploadRefFile(file)};
      if(key!==videoCloud.selectionKey())throw Error(tr("运行环境已改变，未提交。请重新选择视频。","Environment changed. Nothing queued. Select the file again."));
      await queueRelayVideo(imported.path,output,imported.ticket);
    }catch(error){toast(error.message,"error")}
    finally{button.disabled=false;label()}
  };
}
bindExternalRelay();

$("historyStrip").addEventListener("click", async event => {
  const card = event.target.closest(".hist-card");
  if (!card) return;
  const button = event.target.closest("button");
  if (!button) {
    const player = $("resultVideo");
    player.src = card.dataset.url;
    player.style.display = "block";
    $("emptyState").style.display = "none";
    player.play().catch(() => {});
    return;
  }
  const item = state.history.find(row => row.name === card.title);
  if (!item) return;
  if (button.matches(".hist-reuse,.hist-regen")) {
    event.stopPropagation();
    reuseSettings(item.settings);
    if (button.matches(".hist-regen")) {
      if (state.serviceReady) generate();
      else toast("本地服务尚未就绪，请稍候再试", "error");
    }
  } else if (button.matches(".hist-up2x")) {
    event.stopPropagation();
    if (!state.serviceReady) return toast("本地服务尚未就绪，请稍候再试", "error");
    if (!studioLocale.confirm(`用 RelayVSR 把「${item.name}」放大 2 倍？\n（后台任务，完成后出现在作品库）`)) return;
    try { await queueRelayVideo(item.name); }
    catch (error) { toast("提交失败: " + error.message, "error"); }
  }
});

$("historyStrip").addEventListener(
  "click",
  async (ev) => {
    const button = ev.target.closest(".hist-trash");
    if (!button) return;
    ev.stopPropagation();
    const card = button.closest(".hist-card"),
      name = card.title;
    if (button.disabled || !name) return;
    if (
      !studioLocale.confirm(
        "将这件作品移到废纸篓？\n" +
          name +
          "\n\n这次生成的整个文件夹会一起移走，包括成片、中间文件和生成参数。原始上传素材和模型会保留。\n\n如需恢复，请在访达的废纸篓中将文件夹放回原处，然后刷新作品库。",
      )
    )
      return;
    button.disabled = true;
    try {
      await api("/api/history/trash", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const player = $("resultVideo");
      if (player.src && new URL(player.src).pathname === new URL(card.dataset.url).pathname) {
        player.pause();
        player.removeAttribute("src");
        player.load();
        player.style.display = "none";
        if (!state.activeJobs.length) $("emptyState").style.display = "flex";
      }
      const strip = $("historyStrip");
      ++historyRevision;
      for (const item of strip.querySelectorAll(".hist-card")) if (item.title === name) item.remove();
      mediaViews.watch($("historyStrip"));
      state.history = state.history.filter((item) => item.name !== name);
      $("histCount").textContent = state.history.length ? state.history.length + " 个作品" : "";
      if (!state.history.length && !state.activeJobs.length) await loadHistory();
      toast("作品已移到废纸篓", "success");
    } catch (err) {
      button.disabled = false;
      toast("删除失败 · " + err.message, "error");
    }
  },
  true,
);
