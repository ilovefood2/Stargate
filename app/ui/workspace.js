// Native window commands and common video controls. Never auto-submit a draft.
const workspaceTools=(()=>{
  const tr=(cn,en)=>document.documentElement.lang==="en"?en:cn;
  const post=value=>window.webkit?.messageHandlers?.folders?.postMessage(value);
  const preferences=window.studioPreferences||{};
  const dialog=document.createElement("dialog");
  dialog.id="sgOptions";
  dialog.innerHTML=`<div class="sgLine"><b>偏好设置</b><button class="text-btn" id="woClose">关闭</button></div>
    <div class="sgLine"><label for="woTheme">外观</label><select class="select sm" id="woTheme"><option value="dark">深色</option><option value="light">浅色</option></select></div>
    <div class="sgLine"><label for="woScale">界面缩放</label><select class="select sm" id="woScale">
    ${[85,90,100,110,120].map(n=>'<option value="'+n+'">'+n+'%</option>').join("")}</select></div>
    <div class="sgLine"><label for="woCrf">转码 CRF</label><select class="select sm" id="woCrf">
      <option value="0">0 · 无损转码</option><option>8</option><option>12</option><option selected>14</option><option>16</option><option>20</option></select></div>
    <p class="sgMuted">下次视频导出时生效。越小文件越大，0 可能不兼容部分播放器。可直接保留原片时不转码。</p>
    <label class="sgLine"><input type="checkbox" id="woNotify">完成时播放提示音并提醒</label>
    <div class="sgLine"><label for="woMetal">Metal 视频加速</label><select class="select sm" id="woMetal">
      <option value="quality">画质优先 · BF16</option><option value="int8">速度优先 · INT8</option><option value="original">原始模式</option></select></div>
    <p id="woMetalHint" class="sgMuted">按可用内存缓存权重，不减少采样步数。M5 的 INT8 模式可能改变细节。原始模式关闭缓存和 INT8 加速。</p>
    <div id="woLocalCache">
      <label class="sgLine"><input type="checkbox" id="woResident">${tr("Metal · 跨任务复用模型，空闲 30 秒释放","Metal · Reuse across jobs, release after 30s")}</label>
      <label class="sgLine"><input type="checkbox" id="woSteps">${tr("保存断点 · Euler / Pika / 长视频 Pin，复用原种子和参数续算","Checkpoints · Euler / Pika / Pin. Reuse settings and seed")}</label>
      <details><summary class="sgLine">${tr("Metal 实验选项","Experimental Metal options")}</summary>
        <label class="sgLine">Spark · ${tr("保留视频块","Video blocks kept")}
          <select class="select sm" id="woSpark"><option value="">${tr("关闭","Off")}</option><option value="50">50%</option><option value="35">35%</option><option value="20">20%</option></select>
        </label>
        <label class="sgLine"><input type="checkbox" id="woDNA">${tr("DnA · 缓存参考 K/V，每 4 步刷新","DnA · Cache reference K/V for 4 steps")}</label>
        <label class="sgLine"><input type="checkbox" id="woSpectral">${tr("Spectral · 先小画布，再扩展到原尺寸","Spectral · Start smaller and expand")}</label>
        <label class="sgLine">Plato Keys
          <select class="select sm" id="woPlato"><option value="">${tr("原编码器","Default encoder")}</option><option value="2">Qwen3-VL 2B</option><option value="4">Qwen3-VL 4B</option><option value="8">Qwen3-VL 8B</option></select>
        </label>
        <label class="sgLine">${tr("长视频衔接","Window overlap")}
          <select class="select sm" id="woJoin"><option value="pin">Pin · ${tr("锁定前段","Lock tail")}</option><option value="warmup">Warmup · ${tr("前两步融合","Blend first two")}</option><option value="average">Average · ${tr("逐步融合","Blend each step")}</option></select>
        </label>
        <p class="sgMuted">${tr("可能改变画质或耗时。Plato 支持单段文字与图片，可在「模型路径 → 模型下载」安装。DnA 和 Spectral 请分开使用，关闭断点与采样复用。联合衔接需关闭镜头树。","May change quality or speed. Install Plato under Model paths → Model downloads for single clips with text or pictures. Use DnA or Spectral separately with checkpoints and reuse off. Disable take trees for joint windows.")}</p>
      </details>
      <label class="sgLine"><input type="checkbox" id="woReduce">${tr("Metal · 合并相邻令牌，可能损失细节","Metal · Pair adjacent tokens, may lose detail")}</label>
    </div>
    <div class="sgLine"><label for="woReuse">采样复用</label><select class="select sm" id="woReuse">
      <option value="">关闭</option><option value="denoise">降噪 · 每 2 步</option><option value="core">主干 · 每 4 步</option></select></div>
    <p id="woReuseHint" class="sgMuted">限普通 Metal Euler 10 步以上。可能影响运动和细节，换人不生效。</p>
    <label class="sgLine"><input type="checkbox" id="woLive"><b id="woLiveTitle" style="font-weight:inherit">逐步预览 · Metal Euler</b></label>
    <p id="woLiveHint" class="sgMuted">每步解码一张中间帧，会增加内存和耗时。仅当前会话有效。</p>`;
  Object.assign(studioEnglish,{
    "Metal 视频加速":"Metal video acceleration","画质优先 · BF16":"Quality · BF16","速度优先 · INT8":"Speed · INT8","原始模式":"Original",
    "按可用内存缓存权重，不减少采样步数。M5 的 INT8 模式可能改变细节。原始模式关闭缓存和 INT8 加速。":"Caches weights as memory allows and keeps all sampling steps. M5 INT8 may change details. Original turns off both optimizations.",
    "磁盘缓存":"Disk cache","项目运行目录":"Runtime folder","项目缓存目录":"Project cache folder",
    "切换位置只影响下次使用，不会自动移动或删除原有缓存。":"Changes take effect on next use. Existing files stay in place.",
    "查看缓存":"Show cache","调整预览大小":"Resize preview","重置预览":"Reset preview",
    "请等待队列完成后再处理缓存":"Wait until the queue finishes before changing caches."
  });
  dialog.insertAdjacentHTML("beforeend",'<details id="woCache"><summary>磁盘缓存</summary>'+
    '<div class="sgLine"><label for="woCachePath">SwiftVR</label><select class="select sm" id="woCachePath" disabled>'+
    '<option value="runtime">项目运行目录</option><option value="project">项目缓存目录</option></select></div>'+
    '<p class="sgMuted">切换位置只影响下次使用，不会自动移动或删除原有缓存。</p>'+
    '<p id="woCacheDir" class="sgMuted" translate="no"></p><div id="woCacheItems"></div>'+
    '<button type="button" class="text-btn" id="woCacheLoad">查看缓存</button><output id="woCacheSize" role="status" class="sgMuted"></output></details>');
  document.body.append(dialog);
  let cacheBusy=false;
  async function caches(request={}){
    if(cacheBusy)return;
    cacheBusy=true;
    const items=$("woCacheItems"), path=$("woCachePath"), status=$("woCacheSize");
    items.replaceChildren();path.disabled=true;status.textContent=" …";
    try{
      const data=await api("/api/cache",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(request)});
      $("woCacheDir").textContent=data.path;path.value=data.location;
      const size=n=>n>=1073741824?(n/1073741824).toFixed(2)+" GiB":(n/1048576).toFixed(2)+" MiB";
      for(const entry of data.items){
        const row=document.createElement("div"), info=document.createElement("span"), button=document.createElement("button");
        row.className="sgLine";info.title=entry.name;
        info.textContent=(entry.root==="runtime"?tr("运行目录","Runtime"):tr("项目目录","Project"))+
          (entry.name.endsWith("partial")?tr(" · 未完成"," · Partial"):"")+" · "+size(entry.bytes);
        button.className="text-btn";button.type="button";button.textContent=tr("移至废纸篓","Move to Trash");
        button.onclick=()=>{
          if(window.confirm(entry.name+" · "+size(entry.bytes)+"\n"+tr("将此缓存移至废纸篓？下次使用时会重新构建。","Move this cache to Trash? It will be rebuilt when needed.")))caches(entry);
        };
        row.append(info,button);items.append(row);
      }
      status.textContent=" · "+size(data.items.reduce((sum,i)=>sum+i.bytes,0));
      path.disabled=false;
    }catch(err){status.textContent=" "+err.message}
    finally{cacheBusy=false}
  }
  $("woCacheLoad").onclick=()=>caches();
  $("woCache").ontoggle=()=>{if($("woCache").open)caches()};
  $("woCachePath").onchange=()=>caches({location:$("woCachePath").value});
  const accelLabels=[
    [dialog.querySelector("label[for=woMetal]"),"CUDA 视频加速","CUDA video acceleration"],
    [$("woMetal").options[1],"速度优先 · 兼容层 INT8","Speed · INT8 where supported"],
    [$("woMetal").options[2],"CUDA 默认","CUDA defaults"],
    [$("woMetalHint"),"Colab 自动选择注意力内核，按显存余量跨窗口复用模型。速度优先允许 TF32，保留原有模型文件。",
      "Colab selects attention kernels and reuses models across windows when VRAM allows. Speed mode permits TF32 and keeps the selected weights."],
    [$("woReuseHint"),"普通 H3 Euler 至少 10 步可用。首尾步完整计算，复用可能影响细节。换人及少步模型不适用。",
      "Standard H3 Euler, at least 10 steps. First and last steps run in full. Reuse can affect detail. Excludes swaps and few-step models."],
    [$("woLiveTitle"),"逐步预览 · CUDA Euler","Step previews · CUDA Euler"],
    [$("woLiveHint"),"缩略图通过 Colab 会话日志回传。","Thumbnail previews pass through Colab session logs."]
  ].map(([el,zh,en])=>[el,el.textContent,zh,en]);
  function accelerationLabels(){
    $("woLocalCache").hidden=!!window.stargateCompute?.active?.();
    const native=!!window.stargateCompute?.tela?.();
    for(const id of ["woReuse","woLive","woMetal"])$(id).disabled=native;
    const cuda=["colab","deepinfra_ssh","hyperstack"].includes(window.stargateCompute?.provider());
    const ssh=({hyperstack:"Hyperstack SSH",deepinfra_ssh:"DeepInfra SSH"})[window.stargateCompute?.provider()];
    for (const [el,local,zh,en] of accelLabels){
      const text=tr(zh,en);
      el.textContent=native&&el.id.endsWith("Hint")?tr("请在计算资源中设置原生 tela。","Configure native tela in Compute."):!cuda?local:ssh&&el.id==="woLiveHint"?tr("缩略图通过 SSH 回传。","Thumbnails are returned over SSH."):
        ssh?text.replace("Colab",ssh):text;
    }
  }
  window.addEventListener("computechange",accelerationLabels);
  $("sgPreferences").onclick=async()=>{
    accelerationLabels();
    dialog.showModal();
    if($("woLocalCache").hidden)return;
    try {
      const info=await api("/api/optional-weights");
      for (const item of info.items||[]) {
        if (!/^plato[248]$/.test(item.action))continue;
        const opt=$("woPlato").querySelector('option[value="'+item.action.slice(-1)+'"]');
        opt.textContent="Qwen3-VL "+item.action.slice(-1)+"B · "+(item.ready?tr("已安装","Installed"):tr("需下载","Download required"));
        opt.title=item.path;
      }
    } catch { /* Backend checks availability again at submission. */ }
  };
  $("woClose").onclick=()=>dialog.close();
  $("woTheme").value=preferences.theme==="light"?"light":"dark";
  $("woScale").value=preferences.zoom||"100";
  $("woNotify").checked=preferences.notify==="on";
  $("woMetal").value=["original","int8"].includes(preferences.metalMode)?preferences.metalMode:"quality";
  function display(){
    preferences.theme=$("woTheme").value;
    document.documentElement.classList.toggle("sgLight",preferences.theme==="light");
    const app=document.querySelector(".app");
    const zoom=Number($("woScale").value)/100||1;
    if(app){app.style.zoom=zoom;app.style.height=(100/zoom)+"vh"}
  }
  display();
  $("woTheme").onchange=()=>{display();post("studioTheme:"+$("woTheme").value)};
  $("woScale").onchange=()=>{display();post("studioZoom:"+$("woScale").value)};
  $("woNotify").onchange=()=>post("studioNotify:"+($("woNotify").checked?"on":"off"));
  $("woMetal").onchange=()=>post("studioMetalMode:"+$("woMetal").value);
  $("expertToggle").addEventListener("change",()=>post("studioExpert:"+($("expertToggle").checked?"1":"0")));
  const frames=document.createElement("div");
  frames.className="sgLine";frames.id="woFrames";
  frames.innerHTML='<button class="text-btn" id="woSwap">交换首尾</button><button class="text-btn" id="woLoop">首尾同图</button><button class="text-btn" id="woLastOnly">仅用尾帧</button>';
  $("uploadRow").after(frames);
  $("woSwap").onclick=()=>{
    const a=uploaded.first,b=uploaded.last;
    if (!b||!a) return toast(tr("先选择首尾两张图片","Select both frames first"),"error");
    restoreVideoMedia({mode:"flf2v",image_path:b,last_image_path:a});
  };
  $("woLoop").onclick=()=>{
    if(!uploaded.first)return toast(tr("请先选择首帧","Choose a first frame first"),"error");
    restoreVideoMedia({mode:"flf2v",last_image_path:uploaded.first});
  };
  $("woLastOnly").onclick=()=>{
    if (!uploaded.last)return toast(tr("请先选择尾帧","Choose a last frame first"),"error");
    uploaded.first=null;$("thumbFirst").textContent="+";
  };
  const refHelp=document.createElement("p");
  refHelp.id="woRefHelp";refHelp.className="sgMuted";
  const dragHint=document.createElement("p");
  dragHint.id="woDragHint";dragHint.className="sgMuted";dragHint.hidden=true;
  dragHint.textContent="拖动缩略图排序，素材编号同步更新。";
  $("refPanel").append(dragHint,refHelp);
  const refOptions=document.createElement("div"),swapOptions=document.createElement("div");
  $("refImages").after(refOptions);$("vgRefs").after(swapOptions);
  function promptImages(swap=false){
    const list=swap?state.viggle.refs:state.refAssets.images;
    if(swap && $("vgDragHint"))$("vgDragHint").hidden=list.filter(Boolean).length<2;
    const group=swap?swapOptions:refOptions;
    group.style.cssText="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px";
    group.replaceChildren();
    if(swap&&!swapStudio.native()||!list.some(Boolean))return;
    const info=document.createElement("small");
    info.className="sgMuted";
    info.textContent="仅提示 · 选中的图只交给视觉语言编码器。Metal 需保留一份普通图片或视频。";
    info.style.flexBasis="100%";
    group.append(info);
    list.forEach((item,i)=>{
      if(!item)return;
      const box=document.createElement("label"), cb=document.createElement("input");
      cb.type="checkbox";cb.checked=!!item.promptOnly;
      cb.onchange=()=>item.promptOnly=cb.checked;
      box.append(cb," Picture "+(i+1));
      box.style.cssText="font-size:12px;cursor:pointer";
      group.append(box);
    });
  }
  $("swEngine").addEventListener("change",()=>promptImages(true));
  document.addEventListener("keydown",e=>{
    if(!e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.isComposing||e.repeat||document.querySelector("dialog[open]"))return;
    const key=/^Digit([1-5])$/.exec(e.code);
    if(!key)return;
    const mode=document.querySelectorAll("#modeGroup .seg")[Number(key[1])-1];
    if(mode){e.preventDefault();mode.click()}
  });
  function reorder(kind,a,b){
    const swap=kind==="swap", image=kind==="image";
    const items=swap?state.viggle.refs:image?imState.refs:state.refAssets[kind];
    if(a===b||!items[a]||!items[b])return;
    const before=items.filter(Boolean),next=before.slice();
    next.splice(b,0,next.splice(a,1)[0]);
    if(image){
      if(imState.mask&&next[0]!==before[0]&&!studioLocale.confirm(tr("更改第一张图将移除手动蒙版，继续？","Changing the first image clears the manual mask. Continue?")))return;
      imReferences(next);
    }else{
      items.splice(0,next.length,...next);
      if(swap){
        const pins=$("swPins").value.trim().split(/[,，\s]+/);
        if(pins.length===before.length)$("swPins").value=next.map(x=>pins[before.indexOf(x)]).join(", ");
        renderViggleRefs();
      }else renderRefs();
    }
    const mapping=(old,list)=>old.map(item=>list.indexOf(item)+1);
    const order=mapping(before,next);
    const maps={};
    if(kind==="videos"){
      maps.video=order;
      maps.audio=mapping(before.filter(v=>v.audioPath),next.filter(v=>v.audioPath));
    }else if(kind==="audios"){
      const bound=state.refAssets.videos.filter(v=>v.audioPath).length;
      maps.audio=Array(bound).fill(null).concat(order.map(i=>i+bound));
    }else maps.picture=order;
    function rewrite(text,indices=maps){
      return text.replace(/([<@]\s*(图片|图像|Picture|Image|视频|Video|音频|音乐|Audio)\s*)(\d+)(?=>|\b)/gi,
        (_,prefix,type,n)=>{
          const key=/^(视频|video)$/i.test(type)?"video":/^(音频|音乐|audio)$/i.test(type)?"audio":"picture";
          return prefix+(indices[key]?.[+n-1]||n);
        });
    }
    const field=$(image?"imPrompt":"prompt");
    field.value=rewrite(field.value);
    if(!image && typeof stargateBoard!=="undefined")stargateBoard.reorder?.(maps,rewrite);
    field.dispatchEvent(new Event("input",{bubbles:true}));
    toast(tr("已排序，素材编号已同步","Reordered and updated media tags"));
  }
  for(const [id,kind,selector] of [["refImages","images"],["refVideos","videos"],["refAudios","audios"],["vgRefs","swap",".vg-ref.has"],["imRefs","image","button"]]){
    const grid=$(id),match=selector||".ref-card.filled";
    if(!grid)continue;
    let source,target;
    const index=el=>Number(el.dataset.idx??el.dataset.vgIdx);
    const mark=el=>{target?.classList.remove("sgDropTarget");target=el;el?.classList.add("sgDropTarget")};
    const reset=()=>{source=null;mark(null)};
    grid.addEventListener("dragstart",e=>{
      source=e.target.closest(match);
      if(!source||!e.dataTransfer)return reset();
      e.dataTransfer.setData("application/x-stargate-index",String(index(source)));
      e.dataTransfer.effectAllowed="move";
    });
    grid.addEventListener("dragend",reset);
    grid.addEventListener("dragleave",e=>{if(!grid.contains(e.relatedTarget))mark(null)});
    grid.addEventListener("dragover",e=>{
      if(!source||!grid.contains(source)||Array.from(e.dataTransfer?.types||[]).includes("Files"))return reset();
      e.preventDefault();e.stopPropagation();
      mark(e.target.closest(match));
      if(e.dataTransfer)e.dataTransfer.dropEffect="move";
    },true);
    grid.addEventListener("drop",e=>{
      if(!source||Array.from(e.dataTransfer?.types||[]).includes("Files"))return reset();
      const from=source,to=e.target.closest(match);reset();
      if(!grid.contains(from)||!to)return;
      e.preventDefault();e.stopPropagation();
      reorder(kind,index(from),index(to));
    },true);
    grid.addEventListener("keydown",e=>{
      if(!e.altKey||!["ArrowLeft","ArrowRight"].includes(e.key))return;
      const from=e.target.closest(match);
      if(!from)return;
      e.preventDefault();
      const a=index(from),b=a+(e.key==="ArrowLeft"?-1:1);
      reorder(kind,a,b);
      grid.querySelectorAll(match)[b]?.focus();
    });
  }
  document.addEventListener("paste",e=>{
    if(e.defaultPrevented||document.querySelector("dialog[open]"))return;
    const files=Array.from(e.clipboardData?.files||[]).filter(f=>isKindFile(f,"images"));
    if(!files.length || !["ref2v","viggle"].includes(state.mode))return;
    e.preventDefault();
    if(state.mode==="viggle")uploadViggleRefs(files);
    else handleRefFiles("images",files);
  });
  const videoOptions=document.createElement("div");
  $("refVideos").after(videoOptions);
  function guideOptions(){
    const videos=state.refAssets.videos;
    videoOptions.replaceChildren();
    if(!videos.length)return;
    const long=$("lvOn").checked;
    const info=document.createElement("small");
    info.className="sgMuted";
    info.textContent=tr("Metal · 仅限制参考视频输入像素，输出尺寸不变。","Metal · Limit guide pixels without changing output size.");
    if(long){
      let range="";
      try{
        const count=longVideo.timeline(+$("lvSecs").value,+$("lvWin").value,+$("lvOverlap").value,false,$("lvChain")?.checked&&$("lvLoop")?.checked&&!window.stargateCompute?.active?.()).ranges.length;
        range="0–"+(count-1);
      }catch{}
      info.textContent+=" "+tr("窗口 "+range+"，0 对应时间表 #1。留空使用全部窗口，绑定音频跟随视频。","Windows "+range+". 0 = timeline #1. Blank for all. Linked audio follows its video.");
    }
    videoOptions.append(info);
    videos.forEach((item,i)=>{
      const row=document.createElement("div"), select=document.createElement("select");
      row.className="sgLine";select.className="select sm";
      select.setAttribute("aria-label","Video "+(i+1)+" · MP");
      select.add(new Option(tr("自动","Auto"),"0"));
      for(const n of [500000,250000])select.add(new Option(n/1e6+" MP",String(n)));
      select.value=String(item.maxPixels||0);
      select.onchange=()=>item.maxPixels=+select.value;
      row.append("Video "+(i+1),select);
      if(long){
        const input=document.createElement("input");
        input.className="input sm";input.style.cssText="min-width:65px;flex:1";
        input.placeholder=tr("窗口 0,2","Windows 0,2");
        input.setAttribute("aria-label","Video "+(i+1)+" · "+tr("窗口","Windows"));
        input.value=item.windowList||"";
        input.oninput=()=>item.windowList=input.value;
        row.append(input);
      }
      videoOptions.append(row);
    });
  }
  for(const id of ["lvOn","lvWin","lvSecs","lvOverlap"])$(id).addEventListener("change",guideOptions);
  new MutationObserver(guideOptions).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  function saveGuides(p,board){
    if(p.mode!=="ref2v")return;
    p.refs.videos.forEach((ref,i)=>{
      const item=state.refAssets.videos[i];
      if(item.maxPixels)ref.max_pixels=item.maxPixels;
      const raw=item.windowList?.trim();
      if(!raw||!$("lvOn").checked)return;
      if(board)throw Error(tr("分镜不支持长视频窗口选择，请关闭长视频。","Disable long video before using window-specific guides in a storyboard."));
      if(!/^\d+(?:\s*[,，]\s*\d+)*$/.test(raw))
        throw Error(tr("窗口编号请用逗号分隔，例如 0,2","Separate window indices with commas, e.g. 0,2"));
      ref.windows=raw.split(/[,，]/).map(Number);
    });
  }
  function references(){
    guideOptions();
    promptImages();
    document.querySelectorAll("#refPanel .ref-card.filled").forEach(el=>el.draggable=true);
    const {images,videos}=state.refAssets;
    dragHint.hidden=![images,videos,state.refAssets.audios].some(list=>list.length>1);
    refHelp.textContent=videos.length?"视频引导动作。要替换表演者，请选「人物替换」。":
      images.length>=2?"多图提供外观参考，不按上传顺序定时。要规定动作发生时间，使用专家模式的指定帧或加入动作视频。":"";
  }
  const custom=new Option("按帧指定…","frames");
  $("duration").add(custom);
  $("duration").insertAdjacentHTML("afterend",'<div id="woRange" class="sgLine" hidden><input type="number" class="input sm" min="5" max="360" value="90" id="woCount" aria-label="帧数"><output id="woSeconds"></output></div>');
  function length(){
    $("woRange").hidden=$("duration").value!=="frames"||$("lvOn")?.checked;
    $("woSeconds").textContent=(Number($("woCount").value||0)/24).toFixed(3)+" s · 24 fps";
  }
  $("woCount").oninput=length;$("duration").addEventListener("change",length);
  $("lvOn")?.addEventListener("change",length);
  $("btnInspiration").insertAdjacentHTML("afterend",'<button id="woSpeech" class="inspiration-btn" type="button">台词</button><button id="woAt" class="inspiration-btn" type="button">@</button>');
  $("prompt").insertAdjacentHTML("beforebegin",'<div class="sgLine" id="woItems" hidden></div>');
  $("woSpeech").onclick=()=>{
    const input=$("prompt"),start=input.selectionStart,end=input.selectionEnd;
    const tag=tr("<d>[Chinese] ","<d>[English] ");
    const line=input.value.slice(start,end)||tr("台词","Dialogue");
    input.setRangeText(tag+line+"</d>",start,end,"end");input.focus();
    input.setSelectionRange(start+tag.length,start+tag.length+line.length);
    input.dispatchEvent(new Event("input",{bubbles:true}));
  };
  function suggestions(typed){
    const menu=$("woItems");
    menu.replaceChildren();
    const items=state.mode==="ref2v"?state.refAssets:null;
    const swap=state.mode==="viggle";
    const counts=[["Picture",swap?state.viggle.refs.filter(Boolean).length:items?.images.length],
      ["Video",swap?(state.viggle.source?1:0):items?.videos.length],
      ["Audio",swap?0:(items?.audios.length||0)+(items?.videos.filter(v=>v.audioPath).length||0)]];
    for (const [kind,count] of counts)for(let i=1;i<=count;i++){
      const item=document.createElement("button");
      item.type="button";item.className="inspiration-btn";item.textContent="<"+kind+" "+i+">";
      item.onclick=()=>{
        const p=$("prompt"),n=p.selectionStart;
        if(typed&&p.value[n-1]==="@")p.setRangeText("",n-1,n,"end");
        insertPrompt(item.textContent);menu.hidden=true;
      };menu.append(item);
    }
    menu.hidden=!menu.children.length;
    if(menu.hidden&&!typed)toast(tr("请先添加参考素材","Add reference media first"));
  }
  $("woAt").onclick=()=>suggestions(false);
  $("prompt").addEventListener("input",()=>{
    const input=$("prompt");
    if(input.value[input.selectionStart-1]==="@")suggestions(true);
    else $("woItems").hidden=true;
  });
  $("prompt").addEventListener("keydown",e=>{if(e.key==="Escape")$("woItems").hidden=true});
  $("previewStage").insertAdjacentHTML("beforeend",'<figure id="woLiveCard" hidden><img alt="采样预览"><figcaption></figcaption></figure>');
  const live=$("woLiveCard");
  const zoom=document.createElement("input"), reset=document.createElement("button");
  zoom.type="range";zoom.min="20";zoom.max="100";zoom.value="100";zoom.setAttribute("aria-label","调整预览大小");
  reset.type="button";reset.className="text-btn";reset.textContent="重置预览";
  const controls=document.createElement("div");controls.className="sgLine";
  controls.append(zoom,reset);live.lastElementChild.before(controls);
  zoom.oninput=()=>{live.firstElementChild.style.maxWidth=zoom.value+"%";live.firstElementChild.style.maxHeight=zoom.value+"%"};
  reset.onclick=live.firstElementChild.ondblclick=()=>{zoom.value="100";zoom.oninput()};
  function dismissPreview(id){if(live.dataset.job===id){live.hidden=true;live.firstElementChild.removeAttribute("src")}}
  function progress(id,data){
    if(!data.preview_version||data.status!=="running")return;
    const src=API+"/api/preview/"+encodeURIComponent(id)+"?v="+data.preview_version;
    if(live.firstElementChild.getAttribute("src")!==src){
      live.dataset.job=id;
      live.firstElementChild.onload=()=>{live.hidden=false};
      live.firstElementChild.src=src;
      live.lastElementChild.textContent=tr("采样预览","Sampling preview")+" · "+(data.progress||0)+"%";
    }
  }
  $("refPanel").insertAdjacentHTML("beforeend",'<div id="woFaceRow"><label class="sgLine"><input id="woFace" type="checkbox">生成后自动修脸</label><p class="sgMuted">仅本次本机生成。以第一张人物图重绘最大的人脸，另存一条视频，最长 15 秒。多人请用局部换脸。</p></div>');
  function faceOption(){
    $("woFaceRow").hidden=!!$("lvOn")?.checked||!!window.stargateCompute?.active?.();
    $("woFace").checked=false;
  }
  window.addEventListener("computechange",faceOption);
  $("lvOn")?.addEventListener("change",faceOption);
  function mode(){
    faceOption();
    frames.hidden=state.mode!=="flf2v";
    $("woAt").hidden=!["viggle","ref2v"].includes(state.mode);
    $("woItems").hidden=true;
    $("woSpeech").hidden=state.mode==="viggle";
    length();
  }
  window.focusCharacterSwap=()=>{
    if(document.querySelector("dialog[open]"))return;
    const button=document.querySelector('.seg[data-mode="viggle"]');
    if(state.mode!=="viggle")button.click();
    document.querySelector(".panel-scroll").scrollTop=0;
    $("swGoal").focus({preventScroll:true});
  };
  let curve="";
  for (const id of ["sampler","steps","loraSelect","modelSelect","xaCurve","xaCFG","xaAudio"])
    $(id).addEventListener("input",()=>{curve=""});
  function apply(p,board){
    saveGuides(p,board);
    if(!window.stargateCompute?.active?.()){
      if($("woSteps").checked && p.mode!=="viggle" && !p.longform?.chain)p.save_steps=true;
      if($("woSpark").value)p.spark=$("woSpark").value;
      if(p.mode==="ref2v" && $("woDNA").checked)p.dna=true;
      if(p.mode!=="viggle" && !p.longform){
        if($("woPlato").value)p.plato=$("woPlato").value;
        if($("woSpectral").checked)p.spectral=true;
      }
      if(p.longform && !p.longform.chain && $("woJoin").value!=="pin")p.join_mode=$("woJoin").value;
      if($("woResident").checked)p.resident=true;
      if($("woReduce").checked)p.reduce_tokens=true;
    }
    if(p.mode!=="viggle"||p.swap_engine==="metal"||["colab","deepinfra_ssh","hyperstack"].includes(window.stargateCompute?.provider()))p.metal_mode=$("woMetal").value;
    if(!window.stargateCompute?.tela?.() && $("woLive").checked && p.sampler_name==="euler" && (p.mode!=="viggle"||p.swap_engine==="metal"))p.live_preview=true;
    const inputs=p.mode==="ref2v"?state.refAssets.images:p.swap_engine==="metal"?state.viggle.refs:[];
    const selected=inputs.flatMap((item,i)=>item?.promptOnly?[i+1]:[]);
    if(selected.length)p.prompt_only_images=selected;
    if(p.mode==="viggle"||+$("woCrf").value!==14)p.crf=+$("woCrf").value;
    if(p.mode==="viggle")return;
    if(!window.stargateCompute?.tela?.() && $("woReuse").value)p.reuse=$("woReuse").value;
    if($("duration").value==="frames"&&!$("lvOn")?.checked){
      const n=Number($("woCount").value);
      if(!Number.isInteger(n)||n<5||n>360)throw Error(tr("帧数范围 5–360","Use 5–360 frames"));
      p.length=n;p.seconds=n/24;p.duration_mode="manual";
    }
    if(curve && !p.slg && !p.lora_mount && !p.sigmas && p.sampler_name==="euler" && !p.guides?.length && !p.control && !p.cfg && !p.dials?.length &&
      (curve==="25"&&p.steps===25&&!p.lora_name || curve==="turbo8"&&p.steps===8&&p.lora_name&&!state.loras.some(l=>l.name===p.lora_name&&l.fusion)))p.tela_curve=curve;
  }
  function restore(p){
    if(p.mode==="ref2v"&&p.refs){
      state.refAssets.videos.forEach((item,i)=>{
        const ref=p.refs.videos[i];
        item.maxPixels=ref?.max_pixels||0;
        item.windowList=ref?.windows?.join(",")||"";
      });
      guideOptions();
    }
    $("woCrf").value=String(p.crf??14);
    $("woLive").checked=!!p.live_preview;
    $("woSpark").value=p.spark||"";
    $("woDNA").checked=!!p.dna;
    $("woPlato").value=p.plato||"";
    $("woSpectral").checked=!!p.spectral;
    $("woJoin").value=p.join_mode||"pin";
    $("woSteps").checked=!!p.save_steps;
    $("woResident").checked=!!p.resident;
    $("woReduce").checked=!!p.reduce_tokens;
    $("woReuse").value=p.reuse||"";
    curve=p.tela_curve||"";
    length();
  }
  return {mode,references,promptImages,apply,restore,progress,dismissPreview,
    preset:v=>{curve=v==="25"?"25":v==="turbo"?"turbo8":""},
    notify:()=>{if($("woNotify").checked)post("videoDone")}};
})();
