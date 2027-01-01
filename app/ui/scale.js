// Only list complete local models or routes supported by the selected node.
(() => {
  const dialog=$("sgFilm"), side=dialog.querySelector(".sfSide");
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const box=document.createElement("section");
  box.setAttribute("translate","no");
  box.innerHTML=`<h3 id="sxTitle"></h3><div class="sgLine">
    <select id="sxModel"></select>
    <select id="sxFactor"><option>1.5</option><option selected>2</option><option>3</option><option>4</option></select> ×
    <select id="sxWindow"><option>5</option><option selected>9</option><option>17</option></select></div>
    <p id="sxHelp" class="sgMuted" role="status"></p>
    <div class="sgLine"><button id="sxPath"></button><button id="sxGo" disabled></button></div>`;
  side.insertBefore(box, side.querySelector("#sfAction").closest(".sgLine").previousElementSibling);
  const model=$("sxModel"), factor=$("sxFactor"), win=$("sxWindow"), run=$("sxGo"), help=$("sxHelp");
  const labels={seedvr2:"SeedVR2 3B",swiftvr:"SwiftVR",relay:"RelayVSR"};
  let items={},busy=false,revision=0,preferred="",previousFactor="2",loading=false;
  function environment(){
    const compute=window.stargateCompute,provider=compute?.provider()||"local";
    return {remote:provider!=="local",hosted:provider==="deepinfra",tela:!!compute?.tela?.()};
  }
  function choices(){
    const {remote,hosted,tela}=environment();
    // The dedicated hosted LTX route uses the existing scale request schema.
    if(hosted)return ["seedvr2"];
    if(remote)return tela?["seedvr2","relay"]:Object.keys(labels);
    return Object.keys(labels).filter(k=>items[k]?.bytes>0 && (k!=="relay"||items.decoder?.bytes>0));
  }
  function populate(){
    const keys=choices(),{hosted}=environment();
    const selected=hosted?keys[0]:preferred||keys[0];
    model.replaceChildren();
    if(!keys.includes(selected)){
      const empty=new Option(keys.length?tr("请选择模型","Choose a model"):
        loading?tr("正在检查…","Checking…"):tr("无可用模型","No available models"),"");
      empty.disabled=true;model.add(empty);
    }
    for(const key of keys)model.add(new Option(hosted?"LTX Upscale":labels[key],key));
    model.value=keys.includes(selected)?selected:"";
    model.disabled=!keys.length;
    update();
  }
  function scaleBody(){
    if(!choices().includes(model.value))throw Error(tr("请先选择可用的超分模型","Choose an available upscaler first"));
    if(model.value==="relay")return {params:{mode:"viggle_2x",seed:-1}};
    return {model:model.value,params:{mode:"metal_scale",scale_model:model.value,
      factor:Number(factor.value),scale_window:Number(win.value)}};
  }
  function output(width,height){
    const relay=model.value==="relay",n=relay?2:Number(factor.value);
    const w=2*Math.round(width*n/2),h=2*Math.round(height*n/2);
    const fits=w>0&&h>0&&(relay?width*height<=(environment().remote?1920*1080:4096*2160):
      Math.max(w,h)<=4096&&w*h<=4096*2160);
    return {w,h,n,fits};
  }
  function limit(){
    if(model.value==="relay")return environment().remote?tr("云端输入最高 1080p","Cloud input up to 1080p"):tr("本机输入最高 4K","Local input up to 4K");
    return tr("超过 4K 上限，请降低倍率","Above 4K limit. Reduce the factor.");
  }
  dialog.pairScale=({width,height,seconds})=>{
    const body=scaleBody(),{w,h,n,fits}=output(width,height);
    if(!fits)throw Error(limit());
    if(model.value==="relay"&&seconds>120)throw Error(tr("RelayVSR 最长 120 秒","RelayVSR supports up to 120 seconds"));
    const label=model.selectedOptions[0].textContent+" · "+n+"× · "+w+" × "+h+
      (!environment().hosted&&model.value==="seedvr2"?" · "+win.value+tr(" 帧"," frames"):model.value==="relay"?" · 24 fps":"");
    return {body,label};
  };
  function update() {
    const {remote,hosted}=environment(),relay=model.value==="relay",seed=model.value==="seedvr2";
    const ready=choices().includes(model.value);
    if(relay&&!factor.disabled){previousFactor=factor.value;factor.value="2";}
    if(!relay&&factor.disabled)factor.value=previousFactor;
    factor.disabled=relay;
    const player=$("sfPlayer"),{w,h,fits}=output(player.videoWidth,player.videoHeight);
    const tooLong=relay&&player.duration>120;
    model.setAttribute("aria-label",tr("超分模型","Upscaler"));
    factor.setAttribute("aria-label",tr("放大倍数","Scale factor"));
    win.title=tr("时间窗口帧数","Temporal window in frames");
    win.setAttribute("aria-label",win.title);win.hidden=!seed||hosted;model.hidden=hosted;
    $("sxTitle").textContent=remote?(hosted?"DeepInfra · LTX Upscale":window.stargateCompute.engine()):
      relay?tr("视频超分 · 本机 MPS","Super resolution · Local MPS"):tr("视频超分 · 本机","Super resolution · Local");
    $("sxPath").textContent=tr("模型路径","Model paths");
    run.textContent=tr("放大整段","Upscale full clip");
    run.disabled=busy||!ready||!fits||tooLong||!$("sfWork").value;
    help.textContent=!ready?(loading?tr("正在检查模型","Checking models"):model.disabled?
      tr("请设置超分模型路径。RelayVSR 需要 Flash VAE 2×。","Set model paths. RelayVSR requires Flash VAE 2×."):
      tr("原模型在此环境不可用，请重新选择","Previous model unavailable here. Choose another.")):[
      w&&h?w+" × "+h:"",
      hosted?"LTX · 1080p / 4K":relay?"RelayVSR · 2× · 24 fps":seed?win.value+tr(" 帧窗口"," frame window"):"SwiftVR",
      tooLong?tr("最长 120 秒","Maximum 120 seconds"):w&&!fits?limit():relay?
        tr("最长 120 秒，保留原片和声音","Up to 120 seconds, keeps original and audio"):tr("保留原片、帧率和声音","Keeps original, frame rate and sound")
    ].filter(Boolean).join(" · ");
    dialog.dispatchEvent(new Event("scalechange"));
  }
  async function refresh(){
    const id=++revision;
    if(!dialog.open)return;
    items={};loading=!environment().remote;populate();
    if(!loading)return;
    try{
      const info=await api("/api/model-paths");
      if(id!==revision)return;
      if(info.error)throw Error(info.error);
      items=info.items;loading=false;populate();
    }catch(e){if(id===revision){loading=false;populate();help.textContent=e.message;}}
  }
  window.addEventListener("computechange",refresh);
  model.onchange=()=>{preferred=model.value;update()};
  factor.onchange=win.onchange=update;
  $("sfPlayer").addEventListener("loadedmetadata",update);
  $("sfPlayer").addEventListener("emptied",update);
  new MutationObserver(refresh).observe(dialog,{attributes:true,attributeFilter:["open"]});
  new MutationObserver(populate).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  $("sxPath").onclick=()=>{dialog.close();window.showModelPaths(model.value||(items.relay?.bytes?"decoder":"relay"));};
  run.onclick=async()=>{
    if (run.disabled) return;
    const body=scaleBody(),params=body.params;
    params.source_video=$("sfWork").value;
    const label=model.selectedOptions[0].textContent+" · "+factor.value+"×";
    busy=true;update();
    try {
      const response=window.stargateCompute?await window.stargateCompute.submit(body):
        await api("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      if (!response.job_id) throw Error(response.error||tr("提交失败","Could not queue"));
      state.currentJob=response.job_id;state.activeJobs.push(response.job_id);
      addGenPlaceholder(response.job_id,label);
      startJobPolling();syncGenerateButton();dialog.close();
      toast(tr("已加入超分队列","Upscaler queued"),"success");
    } catch(e) {help.textContent=e.message;}
    finally {busy=false;update();}
  };
  populate();
})();
