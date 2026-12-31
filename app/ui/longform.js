// A single queued job with native latent continuity. Separate from the
// storyboard, whose shots can be cut, re-ordered and rendered independently.
const longVideo=(()=>{
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  function timeline(seconds,limit,overlap,anchor,loop=false) {
    let total=Math.round(24*seconds);
    if (total<=360 || total>14400 || !Number.isFinite(total) ||
        ![90,141,192,243,362].includes(limit) || ![5,22,39,56].includes(overlap))
      throw Error(tr("请指定超过 15 秒、最多 600 秒的时长","Use a duration above 15 s and at most 600 s."));
    if (loop) total=Math.max(374,Math.min(14399,17*Math.round(total/17)));
    else if (anchor) total=Math.min(5+17*Math.floor((14400-5)/17),5+17*Math.round((total-5)/17));
    const ranges=[];
    for (let from=0;from<total;from+=limit-overlap) {
      const to=Math.min(from+limit,total), start=from?from+overlap:0;
      ranges.push({start,to,frames:to-from+(22-(to-from)%17)%17});
      if (to===total) break;
    }
    return {total,ranges};
  }
  if (typeof document==="undefined") return {timeline};
  const duration=$("duration"), box=document.createElement("div");
  box.setAttribute("translate","no");
  box.className="sgToolBox";box.style.cssText="grid-column:1/-1;margin:0";
  box.innerHTML=`<label class="sgLine"><input type="checkbox" id="lvOn"><b id="lvTitle"></b></label>
    <div id="lvBody" hidden>
      <div class="sgLine"><label for="lvSecs" id="lvTime"></label>
      <input type="number" id="lvSecs" class="input sm" min="15.05" max="600" step="any" value="30">
      <label for="lvWin" id="lvLimit"></label><select class="select sm" id="lvWin">
      <option>90</option><option>141</option><option>192</option><option selected>243</option><option>362</option></select>
      <label for="lvOverlap" id="lvShared"></label><select class="select sm" id="lvOverlap">
      <option>5</option><option>22</option><option selected>39</option><option>56</option></select></div>
      <label id="lvFollowRow"><input type="checkbox" id="lvFollow"> <span id="lvFollowLabel"></span></label>
      <div id="lvLocal">
        <label class="sgLine"><input type="checkbox" id="lvChain" checked><b id="lvChainLabel"></b></label>
        <div id="lvOptions">
          <div class="sgLine"><label for="lvStyle" id="lvStyleLabel"></label>
          <select class="select sm" id="lvStyle"><option value="auto"></option><option value="portrait"></option><option value="off"></option></select></div>
          <label id="lvFaceRow" class="sgLine"><input type="checkbox" id="lvFace"><b id="lvFaceLabel"></b></label>
          <label id="lvLoopRow" class="sgLine"><input type="checkbox" id="lvLoop"><b id="lvLoopLabel"></b></label>
          <p class="sgMuted" id="lvStorage"></p>
        </div>
      </div>
      <p class="sgMuted" id="lvHelp"></p>
      <details><summary id="lvCount"></summary>
      <pre class="sgMuted" id="lvList" style="max-height:145px;overflow:auto;user-select:text"></pre>
      <button class="text-btn" id="lvTemplate" type="button"></button><button class="text-btn" id="lvSplit" type="button"></button></details>
    </div>`;
  duration.closest(".param-grid").append(box);
  const enabled=$("lvOn");
  let savedDuration;
  const local=()=>!window.stargateCompute?.active?.();
  const chain=()=>local()&&$("lvChain").checked;
  const loop=()=>chain()&&state.mode!=="flf2v"&&$("lvLoop").checked;
  function plan() {
    return timeline(+$("lvSecs").value,+$("lvWin").value,+$("lvOverlap").value,state.mode==="flf2v",loop());
  }
  function describe() {
    $("lvTitle").textContent=tr("长视频 · 连续音画","Long video · linked motion and audio")+(["colab","deepinfra_ssh","hyperstack"].includes(window.stargateCompute?.provider())?" · CUDA":" · Metal");
    $("lvChainLabel").textContent=tr("连续解码 · 保存到镜头树","Continuous decode · save take tree");
    $("lvStyleLabel").textContent=tr("光色与纹理保护","Tone and texture");
    [tr("自动换景","Adaptive"),tr("稳定人像","Portrait"),tr("关闭","Off")].forEach((v,i)=>$("lvStyle").options[i].textContent=v);
    $("lvFaceLabel").textContent=tr("人物增强 · 每窗追加图 1 人脸特写","Portrait guidance · add face from Picture 1 to each window");
    $("lvLoopLabel").textContent=tr("首尾循环 · 自动对齐时长","Loop · align duration");
    $("lvTime").textContent=tr("总秒数","Seconds");
    $("lvLimit").textContent=tr("窗口帧数","Window");
    $("lvShared").textContent=tr("衔接帧数","Overlap");
    $("lvFollowLabel").textContent=tr("主参考视频跟随时间轴（须覆盖全片）","Advance first video along the timeline (requires a full-length reference)");
    $("lvSplit").textContent=tr("按镜头拆分","Split by shot");
    $("lvTemplate").textContent=tr("复制分窗提示词模板","Copy window prompt template");
    update();
  }
  window.addEventListener("computechange",describe);
  function update() {
    $("lvBody").hidden=!enabled.checked;
    duration.disabled=enabled.checked;
    if (!enabled.checked) return;
    $("lvLocal").hidden=!local();
    $("lvOptions").hidden=!chain();
    $("lvFaceRow").hidden=state.mode!=="ref2v";
    $("lvLoopRow").hidden=state.mode==="flf2v";
    $("lvFollowRow").hidden=state.mode!=="ref2v";
    $("lvList").textContent="";
    $("lvHelp").textContent=tr("按窗口用 || 分隔动作。只有一段时每窗都会重复使用，动作可能循环。各窗种子依次递增。","Separate actions with ||. A single prompt repeats across windows and may loop the action. Seeds increment per window.")+
      (state.mode==="flf2v"?tr(" 首尾帧模式自动对齐时长以保留尾帧。"," Duration snaps to preserve the final anchor."):"");
    try {
      const {total,ranges}=plan(), requested=$("prompt").value.split("||").length;
      const mb=ranges.reduce((n,r)=>n+(24*(2+5*(r.frames-5)/17)*Number($("width")?.value||0)*Number($("height")?.value||0)/256+64*r.frames*5/3)*4,0)/1048576;
      $("lvStorage").textContent=tr("约 "+Math.ceil(mb)+" MiB 分段缓存，随作品保留。可在作品库重拍或精修。","About "+Math.ceil(mb)+" MiB cached with the video for retakes and refinement.");
      $("lvCount").textContent=(total/24).toFixed(3)+" s · "+total+" f · "+ranges.length+
        tr(" 窗 · 提示词 "," windows · prompts ")+requested+" / "+ranges.length;
      $("lvList").textContent=ranges.map(({start,to,frames},i)=>
        "#"+(i+1)+"   "+(start/24).toFixed(3)+" – "+(to/24).toFixed(3)+" s   ·   "+frames+" f").join("\n");
    } catch(error) {$("lvCount").textContent=error.message;}
  }
  $("lvSplit").onclick=()=>{
    try{
      const {ranges}=plan(),parts=stargateBoard.splitPrompt($("prompt").value);
      if(parts.length!==ranges.length||parts.some(p=>!p.trim()))throw Error("Shot "+parts.length+" ≠ "+ranges.length);
      $("prompt").value=parts.join("\n||\n");$("prompt").dispatchEvent(new Event("input",{bubbles:true}));
    }catch(err){toast(err.message,"error")}
  };
  $("lvTemplate").onclick=async()=>{
    try {
      const {ranges}=plan();
      const text=tr("按每段新增画面的时间编写提示词，保持人物与环境连续。每段只描述对应动作，不重复前一段。用 || 分隔各段。\n",
        "Write one prompt per new time range, preserving identity and setting. Only describe new actions in each segment. Separate them using ||.\n")+
        ranges.map(({start,to},i)=>"#"+(i+1)+" "+(start/24).toFixed(3)+"–"+(to/24).toFixed(3)+" s").join("\n")+"\n\n"+$("prompt").value;
      try {await navigator.clipboard.writeText(text);}
      catch {
        const field=document.createElement("textarea");
        field.value=text;field.readOnly=true;field.className="prompt";
        $("lvList").after(field);field.select();
        if (!document.execCommand("copy")) return;
        field.remove();
      }
      toast(tr("已复制","Copied"),"success");
    } catch(e){toast(e.message,"error");}
  };
  enabled.onchange=()=>{
    if(enabled.checked){
      savedDuration=duration.value;
      if(duration.value==="auto") duration.value="15";
    }else if(savedDuration)duration.value=savedDuration;
    scheduleTiming();update();
  };
  for(const id of ["lvSecs","lvWin","lvOverlap","prompt","lvLoop","lvChain","width","height"])$(id)?.addEventListener("input",update);
  document.querySelectorAll(".seg").forEach(el=>el.addEventListener("click",()=>queueMicrotask(update)));
  new MutationObserver(describe).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  describe();
  function apply(p) {
    if (!enabled.checked || p.mode==="viggle") return;
    const {total,ranges}=plan();
    const prompts=p.prompt.split("||");
    if (!prompts.every(q=>q.trim()) || (prompts.length!==1 && prompts.length!==ranges.length))
      throw Error(tr("请填写一条通用提示词或用 || 分隔 "+ranges.length+" 段","Provide one shared prompt or "+ranges.length+" prompts separated by ||"));
    p.seconds=total/24;p.length=total;p.duration_mode="manual";
    p.longform={window:+$("lvWin").value,overlap:+$("lvOverlap").value,
                follow:p.mode==="ref2v"&&$("lvFollow").checked};
    if(chain())Object.assign(p.longform,{chain:true,style:$("lvStyle").value,loop:loop(),
                                        face:p.mode==="ref2v"&&$("lvFace").checked});
  }
  function restore(p) {
    savedDuration=null;
    enabled.checked=!!p.longform;
    if (enabled.checked) {
      $("lvChain").checked=!!p.longform.chain;
      $("lvFace").checked=!!p.longform.face;
      $("lvLoop").checked=!!p.longform.loop;
      $("lvStyle").value=p.longform.style||"auto";
      $("lvSecs").value=String(p.seconds);$("lvWin").value=p.longform.window;
      $("lvOverlap").value=p.longform.overlap;$("lvFollow").checked=!!p.longform.follow;
      if (duration.value==="auto") {duration.value="15";scheduleTiming();}
    }
    update();
  }
  return {apply,restore,timeline};
})();
