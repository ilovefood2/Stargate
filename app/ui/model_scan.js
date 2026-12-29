// Read-only model discovery. Nothing is committed until the surrounding dialog saves.
const modelScan = (() => {
  Object.assign(studioEnglish,{
    "H3 Image VAE 缺少有效的 24 通道均值和标准差":"H3 Image VAE requires valid 24-channel means and standard deviations.",
    "请选择 ComfyUI 的 models 目录":"Choose the ComfyUI models folder.",
    "ComfyUI 目录需要一份 H3 Image 主模型和一份同系列图片 VAE":"The folder needs one H3 Image model and one matching image VAE.",
    "H3 Image 权重格式不匹配":"Incompatible H3 Image weights.",
    "选择配套目录":"Choose the containing models folder",
    "扫描目录":"Scan Folder","检查当前模型":"Check Active Models","检查中…":"Checking…",
    "模型目录":"Model Folder","可选":"Optional","可选目录":"Optional model folder",
    "取消关联":"Unlink","选择模型根目录":"Choose a Model Folder",
    "扫描 ComfyUI 的 models 目录或其他权重目录。保存后，主模型、编码器、附加 LoRA 和 Dial 会出现在工作台。文件保留在原处。":
      "Scan a ComfyUI models folder or another weights directory. Save to list checkpoints, encoders, extra LoRAs and Dials in the studio. Files stay in place.",
    "选择文件可修改对应的默认路径。自动填入会跳过多个候选和已有自定路径。":
      "Choose a file to change the corresponding default. Autofill skips ambiguous matches and custom paths.",
    "目录仅供读取。保存后生效。":"Read-only link. Save to apply.",
    "此目录未发现可用权重":"No compatible weights found here",
    "模型目录过大，请选择较小的子目录":"This directory is too large. Choose a subfolder.",
    "检查已保存的路径和模型文件头，不会加载模型或启动推理。":"Checks saved paths and weight headers without loading models or running inference.",
    "当前模型检查":"Active Model Check","检查范围":"Checked Files",
    "自动填入":"Autofill","已填入":"Filled","已选路径":"Selected","选用":"Select",
    "保存后列出":"Listed after save","待保存":"Pending save",
    "可用文件":"Valid files","文件缺失":"Missing file","需要检查":"Check required",
    "本机未支持":"Unsupported","未判定用途":"Unknown role","文件校验失败":"Invalid file",
    "兼容性由文件头判断，实际生成需对应的推理环境。":"Compatibility is based on headers. Generation also needs the corresponding runtime.",
    "扫描已达上限，请选择更小的目录。":"Scan limit reached. Choose a smaller folder.",
    "下载完成，已跳过自定模型":"Downloads complete. Custom weights were skipped.",
    "下载缺失模型":"Download Missing Models",
    "已跳过链接或无法读取的文件":"Skipped links or unreadable files",
    "请选择模型文件夹":"Choose a model folder.","请选择具体的模型目录":"Choose a specific model folder.",
    "无法读取模型目录，请检查路径和权限":"Could not read the model folder. Check its path and permissions.",
    "未找到可用的模型，请检查目录或清空目录设置":"No compatible weights found. Check or clear the folder.",
    "需要非加速型 H3 LoRA":"Choose a non-accelerating H3 LoRA.",
    "此 LoRA 无法完整映射到 H3":"This LoRA does not map completely to H3.",
    "需要对应的 FL2V 或 Ref2V Turbo LoRA":"Choose the matching FL2V or Ref2V Turbo LoRA.",
    "需要 H3 的 50 层 Qwen3-VL 32B INT8 编码器和完整视觉模块":"Choose a 50-layer H3 Qwen3-VL 32B INT8 encoder with vision.",
    "需要 Remix Animate v2 INT8":"Choose Remix Animate v2 INT8.",
    "需要 Pika H3 Flex Ref2VA BF16":"Choose Pika H3 Flex Ref2VA BF16.",
    "请选择包含 transformer、vae 和 vae/config.json 的 H3-Image 目录":"Choose an H3-Image folder containing transformer, vae and vae/config.json.",
    "参考生成和 Metal 换人。Viggle 需要原生 Ref2VA INT8。":"References and Metal Swap. Viggle requires native Ref2VA INT8.",
    "可选 · 参考生成和 Metal 换人，可搭配 Pika 6 步。":"Optional for References and Metal Swap with 6-step Pika.",
    "含视觉模块的 H3 Qwen3-VL 32B。支持 GGUF 和实验性 ComfyUI INT8。可在工作台切回原版 Q4。":
      "H3 Qwen3-VL 32B with vision. Choose GGUF or experimental ComfyUI INT8. Switch back to the original Q4 in the studio.",
    "可选 · 选择 H3-Image 目录，或包含同系列图片主模型和 VAE 的 ComfyUI models 目录。":
      "Optional. Select an H3-Image folder or a ComfyUI models folder with a matching image checkpoint and VAE.",
    "需要 MiniMax-H3 Fun ControlNet Union 2.0 权重":"Choose MiniMax-H3 Fun ControlNet Union 2.0 weights.",
    "需要完整的 SeedVR2-3B-MLX 模型目录":"Choose a complete SeedVR2-3B-MLX folder.",
    "需要完整的 SwiftVR 模型目录":"Choose a complete SwiftVR folder.",
    "需要 24 通道 MiniMax-H3 LatentResizer3D 权重":"Choose 24-channel MiniMax-H3 LatentResizer3D weights.",
    "Turbo 4 步":"Turbo 4 steps","Turbo 8 步":"Turbo 8 steps",
  });
  const roles={fl:"FL2VA",ref:"Ref2VA",fl2va:"FL2VA",ref2va:"Ref2VA",
    clip:"Qwen3-VL",video:"视频 VAE",audio:"音频 VAE",image:"Qwen-Image 2.1",h3image:"H3-Image",
    remix:"Remix Animate v2",pika:"Pika Flex",ref4:"Ref2V Turbo 4",ref8:"Ref2V Turbo 8",
    turbo4:"FL2V Turbo 4",turbo8:"FL2V Turbo 8",viggle:"Viggle",relay:"RelayVSR",decoder:"Flash VAE",
    extra_ref2v:"Ref2V LoRA",extra_fl2v:"FL2V LoRA",control:"ControlNet 2.0",swiftvr:"SwiftVR",seedvr2_raw:"SeedVR2 · ComfyUI",dials:"Dial",
    latent2x:"Latent 2×",seedvr2:"SeedVR2",h3_image:"H3-Image",uncertain:"H3",vae:"VAE"};
  const why={pair:"选择配套目录",unsupported:"本机未支持",uncertain:"未判定用途",invalid:"文件校验失败",missing:"文件缺失"};
  const node=(tag,text,cls)=>{
    const el=document.createElement(tag);
    el.textContent=text;
    if(cls)el.className=cls;
    if(tag==="button")el.type="button";
    return el;
  };
  function build(saved,index){
    const tab=node("button","扫描目录"), panel=node("section","","path-group model-scan");
    tab.onclick=()=>showPathSection(index);
    $("pathTabs").append(tab);
    $("pathFields").append(panel);
    const head=node("div","","path-title"), label=node("label","模型目录"), reset=node("button","取消关联","path-reset");
    head.append(label,reset);
    const line=node("div","","path-file"), input=node("input",""), pick=node("button","选择目录…"),
      scan=node("button","扫描目录"), check=node("button","检查当前模型");
    label.htmlFor=input.id="scanDirectory";
    input.type="text";
    input.value=saved;
    input.spellcheck=false;
    input.autocomplete="off";
    input.placeholder="可选目录";
    pathEditors.models={index,input,label:"模型目录",reset};
    line.append(input,pick,scan);
    const status=node("p","","path-tip"), results=node("div","","scan-results");
    status.setAttribute("role","status");
    const controls=node("div","","scan-controls");
    controls.append(check,status);
    panel.append(head,node("p","扫描 ComfyUI 的 models 目录或其他权重目录。保存后，主模型、编码器、附加 LoRA 和 Dial 会出现在工作台。文件保留在原处。","path-tip"),
      line,controls,results);
    let seq=0;
    function clear(){
      ++seq;
      input.title=input.value;
      reset.disabled=!input.value;
      input.removeAttribute("aria-invalid");
      scan.disabled=!input.value.trim();
      check.disabled=false;
      status.textContent=input.value!==saved?"目录仅供读取。保存后生效。":"";
      results.replaceChildren();
      $("pathMessage").textContent="";
    }
    input.oninput=clear;
    reset.onclick=()=>{input.value="";clear()};
    function choose(item){
      const field=pathEditors[item.slot].input;
      field.value=item.path;
      field.oninput();
      field.scrollLeft=field.scrollWidth;
      status.textContent="待保存 · "+roles[item.slot];
    }
    function draw(data,active){
      results.replaceChildren();
      const good=data.items.filter(x=>x.valid);
      status.title=data.root||"";
      status.textContent=(active?"当前模型检查":"扫描目录")+" · "+good.length+" / "+data.items.length+" · 可用文件";
      if(active){
        const cards=node("div","","scan-cards");
        for(const [kind,missing] of Object.entries(data.missing)){
          const badge=node("span",roles[kind]+(kind==="remix"?" + Pika":"")+" · "+
            (missing.length?missing.map(k=>roles[k]||k).join(" / ")+" · 文件缺失":"✓"),missing.length?"warn":"ready");
          cards.append(badge);
        }
        results.append(cards,node("p","兼容性由文件头判断，实际生成需对应的推理环境。","path-tip"));
      } else {
        if(data.truncated)results.append(node("p","扫描已达上限，请选择更小的目录。","warn"));
        if(data.skipped)results.append(node("p","已跳过链接或无法读取的文件 · "+data.skipped,"warn"));
        if(!good.length){
          results.append(node("p","此目录未发现可用权重","warn"));
        }else{
          const box=node("div","","scan-controls"), fill=node("button","自动填入");
          const auto=good.filter(r=>pathEditors[r.slot] && good.filter(q=>q.slot===r.slot).length===1 &&
            pathEditors[r.slot].input.value===state.paths[r.slot]?.default && r.path!==state.paths[r.slot].default);
          fill.disabled=!auto.length;
          fill.onclick=()=>{
            if(pathBusy)return;
            const picked=auto.filter(item=>pathEditors[item.slot].input.value===state.paths[item.slot]?.default);
            picked.forEach(choose);
            draw(data,false);
            status.textContent="已填入 · "+picked.length+" · 待保存";
          };
          box.append(fill,node("span","选择文件可修改对应的默认路径。自动填入会跳过多个候选和已有自定路径。","path-tip"));
          results.append(box);
        }
      }
      for(const entry of data.items){
        const row=node("div","","scan-entry"), role=node("strong",roles[entry.slot]||entry.slot),
          body=node("div",""), name=node("div",active?entry.path:entry.relative,"scan-path");
        name.title=entry.path;
        name.setAttribute("translate","no");
        body.append(name);
        if(entry.detail)body.append(node("div",entry.detail,"warn"));
        if(entry.bytes)body.append(node("small",(entry.bytes/1073741824).toFixed(2)+" GiB"));
        row.append(role,body);
        if(!entry.valid)row.append(node("span",why[entry.reason]||"需要检查","warn"));
        else if(active)row.append(node("span","✓","ready"));
        else if(!pathEditors[entry.slot])row.append(node("span","保存后列出","ready"));
        else {
          const already=pathEditors[entry.slot].input.value===entry.path;
          const apply=node("button",already?"已选路径":"选用");
          apply.disabled=already;
          apply.onclick=()=>{
            if(pathBusy)return;
            choose(entry);
            draw(data,false);
            status.textContent="待保存 · "+roles[entry.slot];
          };
          row.append(apply);
        }
        results.append(row);
      }
    }
    async function run(active){
      const id=++seq;
      const path=active?"":input.value.trim();
      if(!active && !path)return;
      scan.disabled=check.disabled=true;
      status.textContent="检查中…";
      results.replaceChildren();
      try{
        const data=await api("/api/model-scan",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({path})});
        if(id===seq && panel.isConnected)draw(data,active);
      }catch(err){
        if(id===seq)status.textContent=err.message;
      }finally{
        if(id===seq){check.disabled=false;scan.disabled=!input.value.trim()}
      }
    }
    scan.onclick=()=>run(false);
    check.onclick=()=>run(true);
    pick.onclick=async()=>{
      try{
        const path=await window.webkit.messageHandlers.modelPicker.postMessage({slot:"models",path:input.value});
        if(path && panel.isConnected && !pathBusy){
          input.value=path;
          clear();
          run(false);
        }
      }catch(err){status.textContent="无法打开选择器，可直接粘贴文件路径。"}
    };
    clear();
    status.textContent="检查已保存的路径和模型文件头，不会加载模型或启动推理。";
  }
  return {build};
})();
