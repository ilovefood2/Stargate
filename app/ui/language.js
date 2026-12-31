// UI labels only. Never translate a prompt, model path, media name or API value.
const studioLocale = (() => {
  const labels = studioEnglish;
  const originals = new WeakMap();
  const attributes = ["title", "placeholder", "aria-label", "alt"];
  const userContent = '[translate="no"],script,style,pre,code,[contenteditable],.hg-title,.hist-name,' +
    '.it-prompt,.insp-cat,.maCaption,#maName,#maTags,#imPath,.ref-name,.ref-media,.ref-audio-slot.has-audio';
  let english = false;
  const lookup = s => Object.hasOwn(labels, s) ? labels[s] : s;
  const formats = [
    [/^首次下载约 ([\d.]+) GB$/, "Initial download ≈ $1 GB"],
    [/^人物设定图 (\d+\/4)$/, "Sheet $1"], [/^重试 (\d+\/2)$/, "Retry $1"],
    [/^(\d+) 字$/, "$1 characters"], [/^(\d+) 个作品$/, "$1 videos"],
    [/^(\d+) 条 · (\d+) 个分类$/, "$1 prompts · $2 categories"],
    [/^点击条目插入提示词 · 内容来源：(.*)$/, "Click to insert a prompt · Source $1"],
    [/^加入队列 · (\d+)$/, "Add to Queue · $1"], [/^全部停止 · (\d+)$/, "Stop All · $1"],
    [/^停止全部 (\d+) 个视频任务？将同时取消排队中的视频。$/, "Stop all $1 video jobs, including queued videos?"],
    [/^已取消 (\d+) 个视频任务$/, "Cancelled $1 video jobs"],
    [/^用 RelayVSR 把「(.+)」放大 2 倍？\n（后台任务，完成后出现在作品库）$/, "Upscale “$1” 2× with RelayVSR?\nThe result will appear in the gallery."],
    [/^自动 (\S+) 秒$/, "Auto $1 s"], [/^([\d.]+) 秒$/, "$1 s"],
    [/^([^·]+) · ([\d.]+) 秒（点击可更换）$/, "$1 · $2 s (click to replace)"],
    [/^([\d.]+) 秒 · 复用$/, "$1 s · Restored"], [/^(\d+) ?步$/, "$1 steps"],
    [/^找不到匹配的 (\d+) 步 LoRA，使用原生 (\d+) 步。$/, "No matching $1-step LoRA. Using $2 native steps."],
    [/^已添加 (\d+) 个参考素材$/, "Added $1 references"], [/^已为 Video (\d+) 绑定音轨$/, "Audio linked to Video $1"],
    [/^排队中 · 前方 (\d+) 项$/, "Queued · $1 ahead"], [/^排队中 · 第 (\d+) 项$/, "Queued · Position $1"],
    [/^第 (\d+) 项$/, "Position $1"], [/^前方 (\d+) 项$/, "$1 ahead"], [/^生成中 ([\d.]+s)$/, "Generating $1"],
    [/^图片库 · (\d+)$/, "Image Gallery · $1"], [/^移除第 (\d+) 张图片$/, "Remove image $1"],
    [/^参考图 (\d+)$/, "Reference $1"], [/^最多 (\d+) 张$/, "Up to $1 images"],
    [/^(\d+ \/ \d+) 张$/, "$1 images"], [/^当前模式最多使用 (\d+) 张图片$/, "This mode supports up to $1 images."],
    [/^模型已量化为 (\d+)-bit，沿用文件精度。$/, "Using the model’s existing $1-bit quantization."],
    [/^正在准备参考图 (.+)$/, "Preparing references $1"],
    [/^采样 (\d+ \/ \d+) 步$/, "Sampling $1 steps"], [/^图片采样 ([\d/]+)$/, "Image sampling $1"],
    [/^已等 ([\d:]+)$/, "Waited $1"], [/^运行用时 ([\d:]+)$/, "Elapsed $1"], [/^采样约剩 ([\d:]+)$/, "Sampling ETA $1"],
    [/^进程 ([\d.]+ GiB)$/, "Process $1"], [/^可回收 (.+ GiB)$/, "Reclaimable $1"],
    [/^近 8 秒交换写入 (.+ MiB)$/, "Swap writes in 8 s $1"], [/^压力(正常|警告|危急|未知)$/, (_,level) => "Pressure " + lookup(level)],
    [/^压缩内存快速增加，可回收内存降至 (.+) GiB，低于 10 GiB 保护线$/, "Compressed memory grew quickly. Reclaimable memory fell to $1 GiB, below the 10 GiB limit."],
    [/^系统写入交换空间 (.+) MiB，已触发内存保护$/, "Memory protection triggered after $1 MiB of swap writes."],
    [/^图片进程内存超过保护上限 (.+)$/, "Image job exceeded the $1 memory limit"],
    [/^可回收内存过低（(.+)）$/, "Low reclaimable memory ($1)"],
    [/^系统短时间内大量写入交换空间（(.+)），内存压力(.+)$/, (_,size,level) => "High swap writes ("+size+") · Pressure "+lookup(level)],
    [/^文件不可用 · (.+)。请检查模型路径或连接外置盘。$/, (_,names) =>
      "Unavailable: " + names.split("、").map(lookup).join(", ") + ". Check model paths or connect the external drive."],
    [/^当前模式缺少模型 · (.+)。请检查模型路径或连接外置盘。$/, (_,names) =>
      "Missing for this mode: " + names.split("、").map(lookup).join(", ") + ". Check Model Paths or connect the external drive."],
    [/^磁盘剩余 ([\d.]+G)$/, "Disk free $1"],

    [/^请选择 (\.\w+(?: 或 \.\w+)*) 文件$/, (_,types) => "Select a " + types.replaceAll(" 或 "," or ") + " file."],
    [/^模型层数与 (.+) 不符$/, "Layer count does not match $1."],
    [/^路径标出了 (.+)，请检查所选模型类型$/, "The path identifies $1. Check the selected model type."],
    [/^本地服务回收 ([\d.]+ MiB)$/, "Service reclaimed $1"],
    [/^解散「(.+)」？分组内的素材会保留。$/, "Dissolve “$1”? All media will be kept."],
    [/^导入到「(.+)」$/, "Import into “$1”"], [/^导入文件将加入「(.+)」$/, "Importing into “$1”"],
    [/^已选 (\d+) 项$/, "$1 selected"], [/^(\d+) 项$/, "$1 items"], [/^(\d+) 份素材$/, "$1 items"],
    [/^导入 (\d+ \/ \d+) · (.*)$/, "Importing $1 · $2"], [/^新增 (\d+)$/, "Added $1"],
    [/^已复用 (\d+)$/, "Reused $1"], [/^失败 (\d+)：(.*)$/, "$1 failed · $2"],
    [/^已载入 (\d+) 份素材$/, "Loaded $1 items"], [/^合并显示 (\d+) 份$/, "$1 copies"],
    [/^该模式最多 (\d+) 张图，请先移除多余的参考图$/, "Remove extra references. This mode allows up to $1 images."],
    [/^绑定到视频 (\d+)$/, "Link to video $1"], [/^正在下载 ([^·]+)$/, "Downloading $1"],
    [/^正在校验 (.+)$/, "Verifying $1"], [/^已合并 (.+ MiB)$/, "Merged $1"],
    [/^导出 (.+)$/, "Exporting $1"], [/^(.+) (选择文件|选择目录|使用 Heretic|恢复默认)$/, (_,name,action) => lookup(name)+" · "+lookup(action)],
  ];
  function translate(s) {
    if (s.startsWith("/") && s.endsWith(" · Heretic 编码器")) return s.replace(/编码器$/, "encoder");
    if (s.startsWith("/")) return s;
    if (!/[\u3400-\u9fff]/.test(s)) return s;
    if (Object.hasOwn(labels,s)) return labels[s];
    for (const [pattern,format] of formats) if (pattern.test(s)) return s.replace(pattern,format);
    if (s.startsWith("将这件作品移到废纸篓？")) return s;
    if (s.startsWith("ERROR ")) return "ERROR " + translate(s.slice(6));
    if (s.endsWith("时停止")) return "Stopped during " + translate(s.slice(0,-3));
    if (s.startsWith("已保存的素材.")) return s.replace("已保存的素材.", "Saved media.");
    if (s.includes(" · ")) return s.split(/\s+·\s+/).map(translate).join(" · ");
    if (s.startsWith("已检查服务内存") || s.startsWith("本地服务回收 ")) {
      return s.split("。").map(part => part.replace(/^本地服务回收 (.+ MiB)$/, "Service reclaimed $1")).map(lookup).join(". ");
    }
    return s.replace(/^(提交失败|上传失败): (.*)$/, (_,key,reason) => lookup(key)+" · "+translate(reason));
  }
  function label(node, key, value) {
    if (!value) return;
    const previous = originals.get(node)?.[key];
    const source = previous?.rendered === value ? previous.source : value;
    const trimmed = source.trim();
    let translated = trimmed;
    if (english) {
      if (node.parentElement?.parentElement?.id === "maToGroup" && trimmed.includes(" · ")) {
        translated = trimmed.replace(/^(角色|项目) · /, (_,type) => lookup(type)+" · ");
      } else if (node.parentElement?.id === "imLabel") {
        translated = trimmed === "Qwen-Image 2.1 · 原版" || trimmed === "图片模型" ? lookup(trimmed) : trimmed;
      } else if (node.parentElement?.tagName === "SELECT" && trimmed === "关闭") translated = "Off";
      else translated = translate(trimmed);
    }
    const rendered = translated === trimmed ? source : source.replace(trimmed, () => translated);
    if (rendered === value) return;
    if (!originals.has(node)) originals.set(node, {});
    originals.get(node)[key] = {source, rendered};
    if (key === "text") node.data = rendered;
    else node.setAttribute(key, rendered);
  }
  function visit(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const parent = node.parentElement;
      if (parent && !parent.matches("textarea,.it-title") && !parent.closest(userContent)) label(node,"text",node.data);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches("svg") || node.closest(userContent)) return;
    if (!node.matches(".hist-card,.maCard,.maThumb img,#maPreview img,.path-file input[title^='/'],option[title^='/']")) {
      for (const name of attributes) if (node.hasAttribute(name)) label(node,name,node.getAttribute(name));
    } else if (node.matches(".path-file input")) label(node,"placeholder",node.placeholder);
    for (const child of node.childNodes) visit(child);
  }
  // Localize new labels as jobs, galleries and dialogs update. On a language
  // change restore the exact original nodes without rebuilding forms or playback.
  const observer = new MutationObserver(records => {
    if (!english) return;
    for (const change of records) {
      if (change.type === "childList") {
        for (const node of change.addedNodes) if (node.isConnected) visit(node);
      } else if (change.target.isConnected) visit(change.target);
    }
  });
  const select = document.getElementById("interfaceLanguage");
  function apply(language) {
    observer.disconnect();
    english = language === "en";
    document.documentElement.lang = english ? "en" : "zh-Hans";
    select.value = document.documentElement.lang;
    select.setAttribute("aria-label", english ? "Language" : "界面语言");
    visit(document.documentElement);
    if (english) observer.observe(document.body, {subtree:true, childList:true, characterData:true,
      attributes:true, attributeFilter:attributes});
  }
  select.addEventListener("change", () => {
    apply(select.value);
    const handler = window.webkit?.messageHandlers?.folders;
    if (handler) handler.postMessage("language:" + select.value);
    else localStorage.setItem("stargate-language", select.value);
  });
  const prefs = window.studioPreferences;
  const badge = document.querySelector(".ver-badge");
  if (badge && prefs?.version) badge.textContent = prefs.version + " · Mac";
  apply(prefs?.language || localStorage.getItem("stargate-language"));
  window.setInterfaceLanguage = apply;
  return {confirm(message) {
    // Keep the native destructive-dialog marker, filename and cancel-default behavior intact.
    if (message.startsWith("将这件作品移到废纸篓？\n")) return window.confirm(message);
    return window.confirm(english ? translate(message) : message);
  }};
})();
