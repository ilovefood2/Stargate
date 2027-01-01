// Advanced controls are opt-in. Off by default, including when replaying older jobs.
const extraVideo = (() => {
  Object.assign(studioEnglish,{
    "引导算法":"Guidance","主 LoRA 挂载":"Main LoRA","自动选择":"Automatic","融合":"Merge","旁路":"Bypass",
    "SLG 跳层":"Skip layer guidance","层号（0–49）":"Layers (0–49)","生效区间":"Interval",
    "替代引导需要 CFG 大于 1":"Alternative guidance requires CFG above 1",
    "扩展引导和手动挂载仅限本机 MPS":"Custom guidance and manual mounting require local MPS",
    "请检查 SLG 层号、强度和起止区间":"Check SLG layers, strength and interval",
    "二采后自动排超分":"Queue upscale after refinement",
    "仅本次生成。二采成片会保留，RelayVSR 另存 2×、24 fps 版本。":"For this generation only. Keep the refined export and create a separate RelayVSR 2× video at 24 fps.",
    "已保留二采成片，RelayVSR 2× 已排队":"Refined video saved. RelayVSR 2× queued.",
    "Dial 风格向量":"Dial Steering",
    "添加 Dial":"Add Dial",
    "扫描 Dial 目录":"Scan Dial Folder",
    "锁定方向":"Hold",
    "锁定后，同一阶段的其他未锁定向量不会改变这个方向。强度可设为负数。":"Hold protects this direction from unlocked dials in the same stage. Strength can be negative.",
    "Dial 需要普通 H3 和 MPS，请关闭换人、Pika、Pi-H3 及附加 LoRA":"Dials need native H3 on MPS. Disable Swap, Pika, Pi-H3 and extra LoRAs.",
    "请选择 MiniMax H3 的 5376 维 Dial 向量":"Choose a MiniMax H3 Dial with 5,376 components.",
    "Dial 必须来自模型目录，最多 8 个，强度为 -5 到 5":"Choose up to eight scanned Dials with strengths from −5 to 5.",
    "Dial 文件已变化，请重新扫描":"The Dial has changed. Scan it again.",
    "Dial 超出范围，请降低强度":"Dial out of range. Reduce the strength.",
    "此模型不支持 H3 Dial":"This model does not support H3 Dials.",
    "Dial 未生效，请检查模型和推理环境":"Dial was not applied. Check the model and runtime.",
    "时间表、Dial、关键帧与局部重绘":"Schedules, Dials, Keyframes and Inpainting",
    "选择本地 H3 Dial 文件夹，扫描后保存。使用 Dial 会切换到实验性 MPS，不支持 Pika、Pi-H3、换人及附加 LoRA。":
      "Scan a local H3 Dial folder and save. Dials run on experimental MPS. Disable Pika, Pi-H3, Swap and extra LoRAs."
  });
  const box=document.createElement("details");
  box.className="sgAdvanced expert-only";
  box.innerHTML=`
    <summary>时间表、Dial、关键帧与局部重绘</summary>
    <p class="sgMuted">Metal · 自定义采样</p>
    <label>视频 Sigma 序列<input class="input sm" id="xaCurve" placeholder="1, 0.92, 0.74, 0.45, 0"></label>
    <div class="sgLine"><label for="xaAudio">音频 Sigma shift · 0 自动</label><input class="input sm" id="xaAudio" type="number" min="0" max="100" value="0" step="0.1"></div>
    <div class="sgLine"><label for="xaRefine">潜空间二采</label><select id="xaRefine" class="select sm">
      <option value="">关闭</option><option>1.25</option><option>1.5</option><option>2</option></select>
      <label for="xaAmount">重绘强度</label><input type="number" id="xaAmount" class="input sm" min=".05" max=".7" step=".05" value=".3"></div>
    <p class="sgMuted">二采需要放大模型和原生 Euler。倍率应用于首轮画布，增加 4 步细化。</p>
    <div id="xaRelayRow" hidden>
      <label class="sgLine"><input type="checkbox" id="xaRelay"><span>二采后自动排超分</span><small>RelayVSR 2×</small></label>
      <p class="sgMuted">仅本次生成。二采成片会保留，RelayVSR 另存 2×、24 fps 版本。</p>
    </div>
    <p class="sgMuted">关键帧支持单段 Metal。CFG、ControlNet 和 Dial 需要实验性 MPS。</p>
    <div class="sgLine"><label for="xaDial">Dial 风格向量</label><button id="xaScan" type="button" class="text-btn">扫描 Dial 目录</button></div>
    <p class="sgMuted">选择本地 H3 Dial 文件夹，扫描后保存。使用 Dial 会切换到实验性 MPS，不支持 Pika、Pi-H3、换人及附加 LoRA。</p>
    <div class="sgLine"><select class="select sm" id="xaDial" style="flex:1;min-width:0" translate="no"></select>
      <button type="button" class="text-btn" id="xaStack">添加 Dial</button></div>
    <div id="xaDials"></div>
    <p id="xaHold" class="sgMuted" hidden>锁定后，同一阶段的其他未锁定向量不会改变这个方向。强度可设为负数。</p>
    <div class="sgLine"><label for="xaCFG">CFG</label><input type="number" id="xaCFG" class="input sm" min="1" max="6" value="1" step=".1">
      <button class="text-btn" id="xaDefault">恢复默认</button></div>
    <div class="sgLine"><label for="xaGuide">引导算法</label><select id="xaGuide" class="select sm">
      <option value="">CFG</option><option value="zero_star">Zero-Star</option><option value="tcfg">TCFG</option>
      <option value="norm">Norm</option><option value="apg">APG</option></select>
      <label for="xaMount">主 LoRA 挂载</label><select id="xaMount" class="select sm">
      <option value="">自动选择</option><option value="merge">融合</option><option value="bypass">旁路</option></select></div>
    <label class="sgLine"><input type="checkbox" id="xaSlg">SLG 跳层</label>
    <div id="xaSlgOptions" hidden><div class="sgLine"><label for="xaLayers">层号（0–49）</label>
      <input class="input sm" id="xaLayers" value="7,8" maxlength="150"><label for="xaSkipStrength">强度</label>
      <input class="input sm" id="xaSkipStrength" type="number" min="0.01" max="5" step=".01" value="1"></div>
      <div class="sgLine"><span>生效区间</span><input class="input sm" type="number" id="xaFrom" min="0" max="1" value="0" step=".01">
      – <input class="input sm" type="number" id="xaTo" min="0" max="1" value=".25" step=".01"></div></div>
    <textarea id="xaNegative" rows="2" class="input" placeholder="负面提示词（CFG 大于 1）" maxlength="4000"></textarea>
    <div class="sgLine"><label>指定帧 · 从 0 开始，24 fps</label><button id="xaAdd" class="text-btn">＋ 添加图片</button></div>
    <div id="xaGuides"></div>
    <div class="sgLine"><label for="xaCtrl">H3 Fun ControlNet</label>
      <select id="xaCtrl" class="select sm"><option value="">关闭</option><option value="hint">控制图或视频</option>
      <option value="mask">局部重绘</option><option value="both">控制与重绘</option></select></div>
    <div id="xaArea" hidden>
      <p class="sgMuted">仅限 FL2VA。上传已处理的控制信号。蒙版白色重绘，黑色保留。</p>
      <div id="xaFiles"></div>
      <label id="xaEdgeRow" class="sgLine"><input type="checkbox" id="xaEdge">自动提取控制图或视频的边缘</label>
      <div class="sgLine"><label for="xaStrength">强度</label><input id="xaStrength" class="input sm" type="number" min=".05" max="3" step=".05" value="1">
        <label for="xaStart">开始</label><input id="xaStart" class="input sm" type="number" min="0" max="1" step=".05" value="0">
        <label for="xaEnd">结束</label><input id="xaEnd" class="input sm" type="number" min="0" max="1" step=".05" value="1"></div>
    </div>
    <input type="file" id="xaUpload" hidden>`;
  $("loraBlock").after(box);
  const controls=["hint","mask","source"], labels=["控制图或视频","重绘蒙版","原视频"];
  const tr=(z,e)=>document.documentElement.lang==="en"?e:z;
  let guides=[],files={},pending,dials=[];
  function drawDials(){
    const options=state.paths?.models?.dials||[],picker=$("xaDial");
    const available=options.filter(d=>!dials.some(item=>item.id===d.id));
    picker.replaceChildren(...available.map(d=>{
      const o=new Option(d.label+" · "+d.mode,d.id);o.title=d.path;return o;
    }));
    if(!available.length)picker.add(new Option(options.length?
      tr("已全部添加","All added"):tr("未找到 H3 Dial","No H3 Dials found"),""));
    picker.disabled=!available.length;
    $("xaStack").disabled=picker.disabled||dials.length>=8;
    $("xaHold").hidden=!dials.length;
    $("xaDials").replaceChildren(...dials.map((d,index)=>{
      const entry=options.find(o=>o.id===d.id);
      const row=document.createElement("div");
      row.className="sgLine";
      const title=document.createElement("span");
      title.style.cssText="flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis";
      title.setAttribute("translate","no");
      title.textContent=entry?entry.label+" · "+entry.mode:tr("已断开","Unavailable");
      if(entry)title.title=entry.path;else title.style.color="var(--amber)";
      const input=Object.assign(document.createElement("input"),{type:"number",min:-5,max:5,step:.05,
        className:"input sm",value:d.strength});
      input.setAttribute("aria-label",tr("强度","Strength"));
      input.oninput=()=>{d.strength=input.valueAsNumber};
      const hold=document.createElement("label");
      const checkbox=Object.assign(document.createElement("input"),{type:"checkbox",checked:d.hold});
      checkbox.onchange=()=>{d.hold=checkbox.checked};
      hold.append(checkbox,"锁定方向");
      const remove=Object.assign(document.createElement("button"),{type:"button",className:"text-btn",textContent:"×"});
      remove.setAttribute("aria-label",tr("移除","Remove"));
      remove.onclick=()=>{dials.splice(index,1);drawDials()};
      row.append(title,input,hold,remove);
      return row;
    }));
  }
  $("xaScan").onclick=()=>window.showModelPaths("models");
  $("xaStack").onclick=()=>{
    const id=$("xaDial").value;
    if(id&&dials.length<8&&!dials.some(x=>x.id===id))dials.push({id,strength:1,hold:false});
    drawDials();
  };
  box.ontoggle=()=>{if(box.open)drawDials()};
  function choose(target){
    pending=target;
    $("xaUpload").accept=target==="guide"?"image/png,image/jpeg,image/webp":"image/png,image/jpeg,image/webp,video/*";
    $("xaUpload").click();
  }
  function draw(){
    $("xaGuides").replaceChildren(...guides.map((g,i)=>{
      const line=document.createElement("div");line.className="sgLine";
      const image=document.createElement("img");image.src=API+"/api/asset/"+encodeURIComponent(g.path);
      const input=document.createElement("input");Object.assign(input,{className:"input sm",type:"number",min:0,max:361,step:1,value:g.frame});
      const time=document.createElement("span");
      input.oninput=()=>{g.frame=input.valueAsNumber;time.textContent=(g.frame/24).toFixed(3)+" s"};
      input.oninput();
      const remove=document.createElement("button");remove.className="text-btn";remove.textContent="×";
      remove.onclick=()=>{guides.splice(i,1);draw()};
      line.append(image,input,time,remove);
      return line;
    }));
    $("xaAdd").disabled=guides.length>=9;
    const mode=$("xaCtrl").value;
    $("xaArea").hidden=!mode;
    $("xaEdgeRow").hidden=mode==="mask";
    $("xaFiles").replaceChildren(...controls.map((k,i)=>{
      const row=document.createElement("div");
      row.className="sgLine";row.hidden=mode==="hint"?i!==0:mode==="mask"?i===0:false;
      const b=document.createElement("button");b.textContent=labels[i];b.className="text-btn";b.onclick=()=>choose(k);
      const name=document.createElement("span");name.textContent=files[k]||"—";name.title=name.textContent;
      row.append(b,name);return row;
    }));
  }
  $("xaCtrl").onchange=draw;
  $("xaAdd").onclick=()=>choose("guide");
  $("xaUpload").onchange=async e=>{
    const field=pending, file=e.target.files[0];e.target.value="";
    if(!file)return;
    try{
      const path=await uploadRefFile(file);
      if(field==="guide")guides.push({path,frame:guides.length?guides.at(-1).frame+12:12});
      else files[field]=path;
      draw();
    }catch(err){toast(err.message,"error")}
  };
  $("xaSlg").onchange=()=>$("xaSlgOptions").hidden=!$("xaSlg").checked;
  const relay=$("xaRelay");
  function showRelay(){
    $("xaRelayRow").hidden=!$("xaRefine").value;
    relay.checked=false;
  }
  $("xaRefine").addEventListener("change",showRelay);
  $("expertToggle").addEventListener("change",showRelay);
  document.querySelectorAll(".seg[data-mode]").forEach(el=>el.addEventListener("click",showRelay));
  // A per-submit action. Never put it in a reusable draft or a storyboard.
  function requestRelay(p){
    const requested=!!(p.refine && relay.checked && state.expertMode && !$("xaRelayRow").hidden);
    relay.checked=false;
    return requested;
  }
  function restore(p){
    $("xaGuide").value=p.guidance_mode||"";$("xaMount").value=p.lora_mount||"";
    $("xaSlg").checked=!!p.slg;$("xaSlg").onchange();
    $("xaLayers").value=p.slg?.layers.join(",")||"7,8";$("xaSkipStrength").value=p.slg?.strength??1;
    $("xaFrom").value=p.slg?.start??0;$("xaTo").value=p.slg?.end??.25;
    if(p.slg||p.lora_mount)box.open=true;
    dials=(p.dials||[]).map(d=>({id:d.id,strength:d.strength,hold:!!d.hold}));
    drawDials();
    guides=(p.guides||[]).map(x=>({...x}));
    $("xaCurve").value=(p.sigmas||[]).join(", ");
    $("xaAudio").value=p.audio_shift||0;
    $("xaCFG").value=p.cfg||1;$("xaNegative").value=p.negative_prompt||"";
    $("xaRefine").value=p.refine?.ratio||"";$("xaAmount").value=p.refine?.strength??.3;
    showRelay();
    $("xaEdge").checked=!!p.control?.edges;
    files={...p.control};$("xaCtrl").value=files.mode||"";
    $("xaStart").value=files.start??0;$("xaEnd").value=files.end??1;$("xaStrength").value=files.strength??1;
    draw();
    if(dials.length || p.control || p.guides?.length || p.cfg>1 || p.refine || p.sigmas || p.audio_shift) box.open=true;
  }
  $("xaDefault").onclick=()=>restore({});
  function apply(p){
    if(dials.length){
      if(!dials.every(d=>state.paths?.models?.dials?.some(o=>o.id===d.id) &&
          Number.isFinite(d.strength) && Math.abs(d.strength)<=5))
        throw Error(tr("请检查 Dial 文件和强度","Check Dial files and strengths"));
      p.dials=dials.map(d=>({...d}));
    }
    const curve=$("xaCurve").value.trim();
    if(curve){
      p.sigmas=curve.split(/[,，\s]+/).map(Number);
      if(p.sigmas.length!==p.steps+1||!p.sigmas.every(Number.isFinite))
        throw Error(tr("Sigma 个数应为步数加一","Sigma count must equal steps + 1"));
    }
    if(+$("xaAudio").value)p.audio_shift=+$("xaAudio").value;
    if($("xaRefine").value)p.refine={ratio:+$("xaRefine").value,strength:+$("xaAmount").value};
    if(+$("xaCFG").value!==1)p.cfg=+$("xaCFG").value;
    if($("xaNegative").value.trim())p.negative_prompt=$("xaNegative").value.trim();
    if($("xaGuide").value){
      if(!(p.cfg>1))throw Error(tr("替代引导需要 CFG 大于 1","Alternative guidance requires CFG above 1"));
      p.guidance_mode=$("xaGuide").value;
    }
    if($("xaMount").value)p.lora_mount=$("xaMount").value;
    if($("xaSlg").checked){
      const layers=$("xaLayers").value.trim().split(/[,，\s]+/).filter(Boolean).map(Number);
      p.slg={layers,strength:$("xaSkipStrength").valueAsNumber,start:$("xaFrom").valueAsNumber,end:$("xaTo").valueAsNumber};
    }
    if(guides.length)p.guides=guides.map(g=>({...g}));
    if($("xaCtrl").value)p.control={...files,edges:$("xaCtrl").value!=="mask"&&$("xaEdge").checked,mode:$("xaCtrl").value,strength:+$("xaStrength").value,start:+$("xaStart").value,end:+$("xaEnd").value};
  }
  return {apply,restore,drawDials,requestRelay,presetDials:()=>dials.map(d=>({id:d.id,strength:d.strength,hold:!!d.hold})),setPresetDials:items=>{dials=items.map(d=>({...d}));drawDials()},assetRefs:()=>[guides,files]};
})();
