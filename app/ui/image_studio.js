// A separate image workspace keeps the video draft and sampler untouched.
const imageStudio = document.createElement("dialog");
imageStudio.id = "imageStudio";
imageStudio.setAttribute("aria-labelledby", "imageTitle");
imageStudio.innerHTML = [
  '<header><h2 id="imageTitle">图片生成</h2><span>Apple Silicon · MLX</span><button id="imageTaskLog" title="查看当前阶段、步数和任务日志（⌘L）">任务日志</button><button id="imClose" aria-label="关闭图片生成">关闭</button></header>',
  '<div class="im-body"><div class="im-controls">',
  '<div class="im-row"><strong>图片模型</strong><button id="imSettings">切换模型…</button></div>',
  '<p id="imLabel"></p><p id="imPath"></p>',
  '<label for="imPrompt">提示词</label><textarea id="imPrompt" maxlength="5000" placeholder="描述要生成的图片，或说明想对参考图做哪些修改…"></textarea>',
  '<div class="im-row"><button id="imChoose">添加参考图…</button><button id="imClear" hidden>移除</button>',
  '<input type="file" id="imFile" hidden accept="image/jpeg,image/png,image/webp"><img id="imThumb" alt="参考图" hidden></div>',
  '<div class="im-row"><label for="imFormat">画布</label><select id="imFormat">',
  '<option value="1024x1024">1:1 · 1024 × 1024</option><option value="768x1344">9:16 · 768 × 1344</option>',
  '<option value="1344x768">16:9 · 1344 × 768</option><option value="864x1152">3:4 · 864 × 1152</option>',
  '<option value="1152x2048">9:16 · 1152 × 2048</option><option value="512x512">预览 · 512 × 512</option>',
  '<option value="256x256">测试 · 256 × 256</option></select></div>',
  '<div class="im-row"><label for="imSteps">步数</label><input id="imSteps" type="number" min="1" max="80" value="40">',
  '<label for="imSeed">种子</label><input id="imSeed" type="number" min="-1" max="2147483647" value="42" title="-1 为随机种子"></div>',
  '<p id="imStatus" role="status"></p><button id="imRun">生成图片</button><button id="imStop" hidden>停止任务</button></div>',
  '<div class="im-view"><div id="imCanvas"><div id="imEmpty"><svg viewBox="0 0 32 32" width="48" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="26" height="26" rx="5"/><circle cx="11" cy="11" r="3"/><path d="m4 25 8-8 4 4 6-8 7 10"/></svg>',
  '<strong>图片预览</strong><p>输入提示词生成图片，也可以添加参考图进行编辑。</p></div><img alt="生成的图片" id="imOutput" hidden></div>',
  '<div class="im-row" id="imActions" hidden><span id="imMeta"></span><button id="imReuse">复用参数</button><button id="imReveal">在访达显示</button><button id="imSend">用作首帧</button></div>',
  '<div class="im-library"><strong id="imCount">图片库</strong><div id="imStrip"></div></div></div></div>',
].join("");
document.body.appendChild(imageStudio);
const imState = { job: null, selected: null, source: null, loading: false, ready: false, timer: 0 };
function imNote(text, bad = false) {
  $("imStatus").textContent = text;
  $("imStatus").classList.toggle("im-error", bad);
}
function imControls() {
  const busy = !!imState.job;
  $("imRun").hidden = busy;
  $("imRun").disabled = imState.loading || !imState.ready;
  $("imRun").textContent = imState.source ? "根据参考图生成" : "生成图片";
  $("imStop").hidden = !busy;
  $("imageStudioButton").classList.toggle("running", busy);
}
const imageUrl = (name) => API + "/api/still/" + encodeURIComponent(name);
function selectPicture(pic) {
  imState.selected = pic;
  $("imEmpty").hidden = !!pic;
  $("imOutput").hidden = $("imActions").hidden = !pic;
  if (pic) {
    $("imOutput").src = imageUrl(pic.name);
    $("imMeta").textContent = pic.width + " × " + pic.height + " · " + pic.steps + " 步 · " + pic.seed;
    $("imMeta").title = pic.image_label || "";
  } else $("imOutput").removeAttribute("src");
  for (const card of $("imStrip").children)
    card.classList.toggle("selected", card.dataset.name === pic?.name);
}
function imCard(pic) {
  const card = document.createElement("div");
  card.dataset.name = pic.name;
  const view = document.createElement("button"),
    img = document.createElement("img"),
    trash = document.createElement("button");
  img.loading = "lazy";
  img.src = imageUrl(pic.name);
  img.alt = pic.name;
  view.appendChild(img);
  view.title = (pic.prompt || "").slice(0, 150);
  view.onclick = () => selectPicture(pic);
  trash.textContent = "删除";
  trash.className = "im-trash";
  trash.title = "移到废纸篓";
  trash.onclick = async () => {
    if (
      !confirm(
        "将这件作品移到废纸篓？\n" + pic.name + "\n\n这张图片及生成参数会一起移走。原始素材和模型保留。",
      )
    )
      return;
    try {
      await api("/api/history/trash", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: pic.name }),
      });
      await refreshImages();
    } catch (e) {
      imNote(e.message, true);
    }
  };
  card.append(view, trash);
  return card;
}
async function refreshImages(prefer = null) {
  const data = await api("/api/images");
  const m = data.model;
  imState.ready = !!m.bytes;
  $("imLabel").textContent = m.label;
  $("imPath").textContent = m.path;
  $("imPath").title = m.path;
  $("imCount").textContent = "图片库 · " + data.items.length;
  $("imStrip").replaceChildren(...data.items.map(imCard));
  selectPicture(
    data.items.find((x) => x.name === (prefer || imState.selected?.name)) || data.items[0] || null,
  );
  if (!imState.ready) imNote(m.error || "请设置图片模型目录", true);
  else if (!imState.job) imNote("本机运行 · 不上传图片和提示词");
  if (data.active && !imState.job) {
    imState.job = data.active;
    pollImage();
  }
  imControls();
}
async function pollImage() {
  clearTimeout(imState.timer);
  const id = imState.job;
  if (!id) return;
  try {
    const job = await api("/api/job/" + id);
    if (id !== imState.job) return;
    if (["done", "error", "cancelled"].includes(job.status)) {
      imState.job = null;
      imControls();
      const done = job.status === "done";
      const message = done ? "图片已保存" : job.error || "已停止";
      if (done) await refreshImages(job.result.image);
      imNote(message, !done);
      if (!imageStudio.open) toast(message, done ? "success" : "error");
      return;
    }
    imNote((job.note || "正在处理") + (job.progress ? " · " + job.progress + "%" : ""));
  } catch (e) {
    imNote(e.message, true);
  }
  if (imState.job) imState.timer = setTimeout(pollImage, 1500);
}
window.showImageStudio = async function () {
  if (imageStudio.open || pathDialog.open) return;
  imageStudio.showModal();
  $("imPrompt").focus();
  try {
    await refreshImages();
  } catch (e) {
    imNote(e.message, true);
  }
};
$("imageStudioButton").onclick = window.showImageStudio;
$("imClose").onclick = () => imageStudio.close();
$("imSettings").onclick = () => window.showModelPaths("image");
$("imChoose").onclick = () => $("imFile").click();
$("imClear").onclick = () => {
  imState.source = null;
  $("imFile").value = "";
  $("imThumb").removeAttribute("src");
  $("imThumb").hidden = $("imClear").hidden = true;
  $("imChoose").textContent = "添加参考图…";
  imControls();
};
$("imFile").onchange = () => {
  const f = $("imFile").files[0];
  if (!f) return;
  if (f.size > 32 * 1024 * 1024 || !/\.(jpe?g|png|webp)$/i.test(f.name)) {
    imNote("请选择 32 MB 以内的 PNG、JPEG 或 WebP 图片", true);
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    imState.source = f;
    $("imThumb").src = reader.result;
    $("imThumb").hidden = $("imClear").hidden = false;
    $("imChoose").textContent = "更换参考图…";
    imControls();
  };
  reader.readAsDataURL(f);
};
$("imRun").onclick = async () => {
  if (imState.job || imState.loading) return;
  const [width, height] = $("imFormat").value.split("x").map(Number);
  const params = {
    mode: "image",
    prompt: $("imPrompt").value.trim(),
    width,
    height,
    steps: $("imSteps").valueAsNumber,
    seed: $("imSeed").valueAsNumber,
  };
  if (!params.prompt) {
    imNote("请先输入提示词", true);
    $("imPrompt").focus();
    return;
  }
  if (!["imSteps", "imSeed"].every((k) => $(k).value !== "" && $(k).reportValidity())) return;
  imState.loading = true;
  imControls();
  try {
    imNote("正在检查图片模型…");
    if (imState.source) {
      const body = new FormData();
      body.append("file", imState.source);
      params.source = (await api("/api/upload", { method: "POST", body })).path;
    }
    const data = await api("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ params }),
    });
    imState.job = data.job_id;
    pollImage();
  } catch (e) {
    imNote(e.message, true);
  } finally {
    imState.loading = false;
    imControls();
  }
};
$("imStop").onclick = async () => {
  if (!imState.job) return;
  try {
    await api("/api/cancel/" + imState.job, { method: "POST" });
    imNote("正在停止…");
  } catch (e) {
    imNote(e.message, true);
  }
};
$("imReveal").onclick = () =>
  window.webkit.messageHandlers.folders.postMessage("image:" + imState.selected.name);
$("imReuse").onclick = () => {
  const p = imState.selected;
  $("imPrompt").value = p.prompt || "";
  $("imSteps").value = p.steps;
  $("imSeed").value = p.seed;
  $("imFormat").value = p.width + "x" + p.height;
  imNote("已复用文字、尺寸、步数和种子。请确认当前模型和参考图。");
};
$("imSend").onclick = async () => {
  try {
    if (uploaded.first && !confirm("将当前视频首帧换成这张图片？")) return;
    const picture = imState.selected;
    const response = await fetch(imageUrl(picture.name));
    if (!response.ok) throw new Error("图片已不可用");
    const body = new FormData();
    body.append("file", await response.blob(), picture.name);
    const data = await api("/api/upload", { method: "POST", body });
    imageStudio.close();
    document.querySelector('#modeGroup [data-mode="i2v"]').click();
    uploaded.first = data.path;
    const img = document.createElement("img");
    img.src = imageUrl(picture.name);
    img.alt = "首帧";
    $("thumbFirst").replaceChildren(img);
    toast("已设为视频首帧", "success");
  } catch (e) {
    imNote(e.message, true);
  }
};
