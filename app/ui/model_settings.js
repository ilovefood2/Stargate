// The settings service owns the paths. Generation sends only catalog IDs.
async function loadModels() {
  try {
    const data = await api("/api/models");
    state.models = data.models;
    state.paths = data.paths;
    const select = $("modelSelect");
    select.replaceChildren();
    for (const family of ["minimax-h3", "hyperflow"]) {
      const group = document.createElement("optgroup");
      group.label = family === "hyperflow" ? "HyperFlow H3 Flash" : "MiniMax-H3";
      for (const model of state.models.filter((m) => m.family === family)) {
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
    selectModelForMode(false);
  } catch (e) {
    toast("加载模型失败 · " + e.message, "error");
  }
}
function updatePathLabel(model) {
  const label = $("activeModelPath");
  label.textContent = model ? (model.available ? "" : "文件不可用 · ") + model.path : "";
  const clip = state.paths?.clip;
  if (model && clip?.custom && clip.heretic === clip.path) label.textContent += " · Heretic 编码器";
  label.classList.toggle("offline", !!model && !model.available);
}
function selectModelForMode(keepCurrent = true) {
  const variant = variantForMode(state.mode);
  const options = state.models.filter(
    (m) =>
      m.variant === variant &&
      (state.mode !== "viggle" || (m.family === "minimax-h3" && m.format === "safetensors")),
  );
  const current = keepCurrent && state.expertMode && options.find((m) => m.name === state.currentModel?.name);
  const choice =
    current ||
    options.find((m) => m.preferred) ||
    options.find((m) => m.family === "minimax-h3") ||
    options[0];
  $("modelSelect").value = choice?.name || "";
  if (state.currentModel !== choice || !choice) updateModelMeta();
}
function showConfiguredNames() {
  const info = state.paths || {};
  for (const [id, key] of [
    ["clipSelect", "clip"],
    ["vaeVideo", "video"],
    ["vaeAudio", "audio"],
  ]) {
    const slot = info[key],
      option = $(id).options[0];
    if (!slot || !option) continue;
    if (slot.custom) {
      option.textContent = slot.path.split("/").pop() + " · 自定";
      $(id).value = option.value;
    }
    option.title = slot.path;
  }
  for (const opt of $("loraSelect").options) {
    const item = state.loras?.find((l) => l.name === opt.value);
    if (!item) continue;
    opt.title = item.path;
    if (item.path && item.name.includes("_turbo_") && item.path.split("/").pop() !== item.name)
      opt.textContent = item.path.split("/").pop() + " · " + item.steps + " 步 · 自定";
  }
}
async function refreshConfiguredModels() {
  const previous = state.currentModel;
  const old = {};
  for (const k of ["sampler", "steps", "loraSelect", "clipSelect"]) old[k] = $(k).value;
  await loadModels();
  await loadLoras();
  await loadSelects();
  showConfiguredNames();
  selectModelForMode(false);
  updateModelMeta();
  if (
    state.expertMode &&
    previous &&
    state.currentModel &&
    previous.variant === state.currentModel.variant &&
    previous.family === state.currentModel.family
  ) {
    for (const k in old) {
      const el = $(k);
      if (k === "clipSelect" && state.paths?.clip?.custom) continue;
      if (!el.disabled && (!el.options || [...el.options].some((o) => o.value === old[k]))) el.value = old[k];
    }
    $("stepsVal").textContent = $("steps").value;
  } else if (!state.expertMode) pickLoraSteps(readActiveMP() <= 0.35 ? 4 : 8);
  await modelCheckup();
  await loadHistory();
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
      ["ref2va", "Ref2VA", "参考生成。角色替换仅使用原生 Ref2VA INT8，选择其他格式后换人仍使用内置 INT8。"],
    ],
  ],
  [
    "视频编码器与 VAE",
    [
      ["clip", "视频文本编码器", "H3 专用 Qwen3-VL 32B。Heretic 使用原包 IQ2_XXS 语言权重和本机视觉模块。"],
      ["video", "视频 VAE", "MiniMax-H3 视频编解码器 · Safetensors"],
      ["audio", "音频 VAE", "MiniMax-H3 音频编解码器 · Safetensors"],
    ],
  ],
  [
    "加速与换人",
    [
      ["turbo4", "Turbo 4 步", "快速档 · FL2V Turbo LoRA · Safetensors"],
      ["turbo8", "Turbo 8 步", "标准、精细与高清档 · FL2V Turbo LoRA · Safetensors"],
      ["viggle", "角色替换", "Viggle Remake 换人 LoRA · Safetensors"],
    ],
  ],
  [
    "视频放大",
    [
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
    ],
  ],
];
async function modelCheckup() {
  const missing = [];
  for (const [, rows] of modelSections) {
    for (const [slot, label] of rows) {
      if (slot === "image") continue;
      const entry = state.paths?.[slot];
      if (!entry || entry.bytes) continue;
      if (!entry.custom && slot.startsWith("turbo")) continue;
      if (!entry.custom && state.models.some((m) => m.variant === slot && m.available)) continue;
      missing.push(label);
    }
  }
  $("ckText").textContent = state.paths
    ? "文件不可用 · " + missing.join("、") + "。请检查模型路径或连接外置盘。"
    : "无法读取模型配置，请检查模型路径。";
  $("checkupBanner").style.display = missing.length || !state.paths ? "flex" : "none";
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
    $("pathMessage").textContent = info.error || "";
    showPathSection(pathEditors[section]?.index ?? 0);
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
    if (!p) {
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
    state.refAssets = {
      images: draft.refs.images.map(asset),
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
    const item = asset(id),
      img = document.createElement("img");
    img.src = item.preview;
    uploaded[key] = item.path;
    $(key === "first" ? "thumbFirst" : "thumbLast").replaceChildren(img);
  }
}
window.reopenVideo = async function () {
  if (imageStudio.open || pathDialog.open) return;
  try {
    const job = await api("/api/last-video");
    if (
      $("prompt").value.trim() &&
      $("prompt").value.trim() !== job.prompt.trim() &&
      !confirm("要用最近的视频任务替换当前提示词、参考素材和参数吗？")
    )
      return;
    reuseSettings(job);
    if (job.mode === "ref2v") renderRefs();
  } catch (e) {
    toast(e.message, "error");
  }
};
