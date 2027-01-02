// Session-only BF16 profile. Keep the ordinary workbench, drafts, and review flow.
window.precisionStudio=(()=>{
  const model="minimax_h3_ref2va_pruned_bf16.safetensors";
  const clip="qwen3vl_32b_minimax_h3_bf16.safetensors";
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const active=()=>state.currentModel?.name===model;
  const supported=()=>state.mode==="ref2v" || (state.mode==="viggle" && swapStudio.native());
  const available=()=>supported() && window.stargateCompute?.provider?.()!=="deepinfra" && !window.stargateCompute?.tela?.();
  const row=$("h3Precision");
  let previous=null;
  function display(){
    row.hidden=!available();
    const on=active(),swap=state.mode==="viggle";
    for(const opt of $("modelSelect").options)if(opt.value===model)opt.disabled=!available();
    const steps=Number($(swap?"swPreset":"steps").value);
    for (const n of [20,25]){
      const b=$("bf"+n);
      b.textContent=tr("高清 "+n+" 步","BF16 · "+n+" steps");
      b.setAttribute("aria-pressed",String(on&&n===steps));
    }
    $("bfBack").hidden=!on;
    $("bfBack").textContent=tr("退出","Exit");
    $("bfHint").textContent=on?
      tr("BF16 主模型和编码器 · 视频 FP16 · 无加速 LoRA · 基础权重 97.55 GB",
         "BF16 model and encoder · FP16 video · No speed LoRA · 97.55 GB base"):
      window.stargateCompute?.provider?.()==="local"?tr("本机 · 在模型路径配置 BF16 主模型和编码器。","Local · set the BF16 weights and encoder in Model Paths."):tr("主模型 40.23 GB + Qwen3-VL 51.51 GB · 云端按需下载",
         "40.23 GB model + 51.51 GB Qwen3-VL · On demand");
    for(const opt of $("clipSelect").options)if(opt.value===clip){
      opt.disabled=!on;opt.textContent="Qwen3-VL 32B · H3 BF16";
    }
    if(on){
      $("loraSelect").disabled=true;
      $("sampler").disabled=true;
      $("steps").disabled=true;
      $("loraNote").textContent=tr("高清模式关闭加速 LoRA，保留附加 LoRA。","Only the acceleration LoRA is off.");
    }
  }
  function modelChanged(m){
    if(m.name!==model){
      if($("clipSelect").value===clip){
        const old=previous?.encoder;
        const options=Array.from($("clipSelect").options);
        $("clipSelect").value=(options.find(o=>o.value===old&&old!==clip)||options.find(o=>o.value!==clip))?.value||"";
      }
      previous=null;
    }else{
      if(!previous)previous={encoder:$("clipSelect").value};
      $("clipSelect").value=clip;
      $("loraSelect").value="";
      $("sampler").value="euler";
      $("steps").value="20";
      if(state.mode==="viggle"){
        $("swPreset").value="20";
      }
      $("woReuse").value="";
    }
    updatePathLabel(m);
    queueMicrotask(display);
  }
  function select(n){
    if(!available()||state.catalogLoading||!state.models.some(m=>m.name===model)){
      toast(tr("请等待模型列表加载完成","Wait for the model catalog"),"error");
      return;
    }
    const old=active()?previous?.model:state.currentModel?.name;
    selectModelForMode(true,model);
    if(!active())return;
    previous.model=old;
    $("steps").value=$("stepsVal").textContent=String(n);
    if(state.mode==="viggle")$("swPreset").value=String(n);
    swapStudio.refresh();
    display();
  }
  function apply(p){
    if(!active())return;
    if(!available() || ![20,25].includes(p.steps) || p.lora_name || p.clip_name!==clip || p.reuse)
      throw Error(tr("请重新点击 BF16 高清 20 或 25 步，关闭采样复用","Reapply the BF16 preset without step reuse"));
    Object.assign(p,{metal_mode:"quality",sampler_name:"euler",vae_video:"minimax_h3_video_vae_fp16.safetensors",
      vae_audio:"minimax_h3_audio_vae_fp32.safetensors"});
  }
  for(const n of [20,25])$("bf"+n).onclick=()=>select(n);
  $("bfBack").onclick=()=>{
    selectModelForMode(false,previous?.model||"");
    swapStudio.refresh();display();
  };
  window.addEventListener("computechange",()=>{
    if(active()&&!available()){
      toast(tr("当前引擎不支持 BF16 高清，已保留所选模型","The selected engine lacks BF16 support. Model selection retained."),"error");
    }
    display();
  });
  document.addEventListener("change",e=>{if(["swEngine","swPreset","steps","modelSelect"].includes(e.target.id))display();});
  document.addEventListener("click",e=>{if(e.target.closest(".seg"))queueMicrotask(display);});
  return {active,available,modelChanged,model,clip,apply,display};
})();
