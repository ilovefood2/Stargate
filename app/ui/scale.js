// Keep optional native restorers separate from the RelayVSR MPS action.
(() => {
  const dialog=$("sgFilm"), side=dialog.querySelector(".sfSide");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const box=document.createElement("section");
  box.setAttribute("translate","no");
  box.innerHTML=`<h3 id="sxTitle"></h3><div class="sgLine">
    <select id="sxModel"><option value="seedvr2">SeedVR2 3B</option><option value="swiftvr">SwiftVR</option></select>
    <select id="sxFactor"><option>1.5</option><option selected>2</option><option>3</option><option>4</option></select> ×
    <select id="sxWindow"><option>5</option><option selected>9</option><option>17</option></select></div>
    <p id="sxHelp" class="sgMuted" role="status"></p>
    <div class="sgLine"><button id="sxPath"></button><button id="sxGo" disabled></button></div>`;
  side.insertBefore(box, side.querySelector("#sfAction").closest(".sgLine").previousElementSibling);
  const model=$("sxModel"), factor=$("sxFactor"), win=$("sxWindow"), run=$("sxGo"), help=$("sxHelp");
  let items={}, busy=false;
  function scaleBody(){
    return {model:model.value,params:{mode:"metal_scale",scale_model:model.value,
      factor:Number(factor.value),scale_window:Number(win.value)}};
  }
  dialog.pairScale=({width,height})=>{
    const remote=window.stargateCompute?.usesWorkbench(),hosted=remote&&window.stargateCompute.provider()==="deepinfra";
    if(!remote&&!items[model.value]?.bytes)throw Error(tr("请先设置超分模型目录","Choose an upscaler model directory first"));
    const body=scaleBody(),target=n=>2*Math.round(n*body.params.factor/2);
    const w=target(width),h=target(height);
    if(Math.max(w,h)>4096||w*h>4096*2160)
      throw Error(tr("对比画面超分后超过 4K，请降低倍率","The upscaled comparison exceeds 4K. Reduce the factor."));
    const label=(hosted?"LTX":model.selectedOptions[0].textContent)+" · "+body.params.factor+"× · "+w+" × "+h+
      (!hosted&&model.value==="seedvr2"?" · "+win.value+tr(" 帧"," frames"):"");
    return {body,label};
  };
  function update() {
    const remote=window.stargateCompute?.usesWorkbench(),seed=model.value==="seedvr2", ready=remote||!!items[model.value]?.bytes;
    const hosted=remote&&window.stargateCompute.provider()==="deepinfra";
    const player=$("sfPlayer"), target=n=>2*Math.round(n*Number(factor.value)/2);
    const w=target(player.videoWidth), h=target(player.videoHeight);
    const fits=w>0 && h>0 && Math.max(w,h)<=4096 && w*h<=4096*2160;
    model.setAttribute("aria-label",tr("超分模型","Upscaler"));
    factor.setAttribute("aria-label",tr("放大倍数","Scale factor"));
    win.title=tr("时间窗口帧数","Temporal window in frames");
    win.setAttribute("aria-label",win.title);win.hidden=!seed||hosted;model.hidden=!!hosted;
    $("sxTitle").textContent=remote?(hosted?"DeepInfra · LTX Upscale":window.stargateCompute.engine()):tr("视频超分 · Metal","Super resolution · Metal");
    $("sxPath").textContent=tr("模型路径","Model paths");
    run.textContent=tr("放大整段","Upscale full clip");
    run.disabled=busy || !ready || !fits || !$("sfWork").value;
    help.textContent=[
      w&&h?w+" × "+h:"",
      hosted?"LTX · 1080p / 4K":remote?window.stargateCompute.engine()+" · "+model.value:seed?win.value+tr(" 帧窗口"," frame window"):tr("首次使用会创建本机缓存","First use creates a local cache"),
      !ready?tr("请先设置模型目录","Choose a model directory first"):
        w&&!fits?tr("超过 4K 上限","Above 4K limit"):tr("保留原片、帧率和声音","Keeps original, frame rate and sound")
    ].filter(Boolean).join(" · ");
    dialog.dispatchEvent(new Event("scalechange"));
  }
  async function refresh() {
    if (!dialog.open) return;
    items={};update();
    try {
      const info=await api("/api/model-paths");
      if (info.error) throw Error(info.error);
      items=info.items;
      if (!items[model.value]?.bytes && items.swiftvr?.bytes) model.value="swiftvr";
      update();
    } catch(e) {help.textContent=e.message;}
  }
  window.addEventListener("computechange",update);
  model.onchange=factor.onchange=win.onchange=update;
  $("sfPlayer").addEventListener("loadedmetadata",update);
  $("sfPlayer").addEventListener("emptied",update);
  new MutationObserver(refresh).observe(dialog,{attributes:true,attributeFilter:["open"]});
  new MutationObserver(update).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  $("sxPath").onclick=()=>{dialog.close();window.showModelPaths(model.value);};
  run.onclick=async()=>{
    if (run.disabled) return;
    const body=scaleBody(),params=body.params;
    params.source_video=$("sfWork").value;
    busy=true;update();
    try {
      const response=window.stargateCompute?await window.stargateCompute.submit(body):
        await api("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      if (!response.job_id) throw Error(response.error||tr("提交失败","Could not queue"));
      state.currentJob=response.job_id;state.activeJobs.push(response.job_id);
      addGenPlaceholder(response.job_id,params.scale_model+" · "+params.factor+"×");
      startJobPolling();syncGenerateButton();dialog.close();
      toast(tr("已加入超分队列","Upscaler queued"),"success");
    } catch(e) {help.textContent=e.message;}
    finally {busy=false;run.disabled=!((window.stargateCompute?.usesWorkbench()||items[model.value]?.bytes) && $("sfWork").value);}
  };
  update();
})();
