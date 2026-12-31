/* Native CUDA options live inside the existing per-job review boundary. */
window.stargateTela=(()=>{
  const get=id=>document.getElementById(id);
  function mount(provider,details,selected,tr,reset){
    const box=get("telaPanel"), cards=details.tela_gpus?.[provider];
    if(!box)return;
    box.hidden=!cards;
    if(!cards){box.replaceChildren();return}
    const current=(!reset&&box.dataset.provider===provider&&get("nativeTela"))?read():selected.provider===provider?selected.tela:null;
    box.dataset.provider=provider;
    box.replaceChildren();
    const toggle=document.createElement("input");
    toggle.id="nativeTela";toggle.type="checkbox";toggle.checked=!!current;
    const label=document.createElement("label");label.className="sgComputeCheck";
    label.append(toggle,tr("使用原生 tela 0.6.3","Use native tela 0.6.3"));
    const content=document.createElement("div");
    box.append(label,content);
    const note=(zh,en,parent=content)=>{
      const p=document.createElement("p");p.textContent=tr(zh,en);parent.append(p);
    };
    note("仅支持 "+cards.join(" / ")+"。请手动选卡。首次运行下载引擎和权重。每次提交前确认费用。","Select "+cards.join(" / ")+" manually. The first run downloads the engine and weights. Review costs before each job.");
    const group=(zh,en,open=false)=>{
      const d=document.createElement("details"),s=document.createElement("summary");
      s.textContent=tr(zh,en);d.append(s);d.open=open;content.append(d);return d;
    };
    const row=(parent,...items)=>{
      const wrap=document.createElement("div");wrap.className="sgComputeRow";
      for(const [key,zh,en,choices] of items){
        const l=document.createElement("label"),sel=document.createElement("select");
        sel.id="tela-"+key;sel.dataset.tela=key;sel.className="select";
        for(const item of choices){
          const [v,cn,eng]=typeof item==="string"?[item]:item;
          sel.add(new Option(cn?tr(cn,eng):v,v));
        }
        if(current?.[key])sel.value=current[key];
        l.append(tr(zh,en),sel);wrap.append(l);
      }
      parent.append(wrap);
    };
    const wb=["workbench","沿用工作台","Workbench"],off=["off","关闭","Off"],on=["on","开启","On"];
    if(cards.includes("A100")){
      row(content,["sm80","A100 实验适配","A100 experimental",[off,["build","从源码编译并自检","Build from source and test"]]]);
      note("仅选 A100 时开启。需 CUDA 12.8+、CMake 3.28+ 和 G++ 13/14。每次编译和测试都会占用计费时间，可能失败。","Only enable for A100. Requires CUDA 12.8+, CMake 3.28+ and G++ 13/14. Building and testing uses billed time on every job and may fail.");
    }
    if(cards.some(gpu=>["H100","H200"].includes(gpu))){
      row(content,["sm90","H100 / H200 实验适配 · SM90","H100 / H200 experimental · SM90",[off,["build","从源码编译并自检","Build from source and test"]]]);
      note("仅用于 H100 / H200。需要 570+ 驱动、CUDA Toolkit 12.8+、CMake 3.28+ 和 G++ 13/14。支持 INT8 和 W4A8。编译和自检占用计费时间，失败会停止。",
        "H100 / H200 only. Requires driver 570+, CUDA Toolkit 12.8+, CMake 3.28+ and G++ 13/14. Use INT8 or W4A8. Compilation and checks use billed time. Failure stops the job.");
      if(["hyperstack","deepinfra_ssh"].includes(provider))note("开启跨任务模型缓存后，同一节点还可复用已校验的 SM90 编译结果。每次仍会自检。","With model caching on, the same node can reuse a verified SM90 build. Device checks run each time.");
      if(["hyperstack","deepinfra_ssh"].includes(provider)){
        row(content,["warm","H3 跨任务显存驻留","H3 across jobs",[off,["90","空闲 90 秒后释放","Release after 90 s idle"]]]);
        note("仅用于 SM90 视频，需要开启跨任务模型缓存。驻留期间模型及上次任务数据可能留在节点内存中，显存继续占用。专用节点适用。",
          "SM90 video and model caching only. Use a dedicated node. Weights and last-job data may remain in memory and occupy VRAM while idle.");
      }
      const ampere=get("tela-sm80"),hopper=get("tela-sm90");
      if(ampere)for(const [a,b] of [[ampere,hopper],[hopper,ampere]])a.onchange=()=>{if(a.value==="build")b.value="off";};
    }
    const h=group("视频与参考","Video and references",true);
    row(h,["model","视频模型","Video model",[wb,["singularity_v3","Singularity V3","Singularity V3"],["int4","H3 · W4A8","H3 · W4A8"],["nvfp4","H3 · NVFP4","H3 · NVFP4"]]],
      ["adapter","加速 LoRA","Accelerator",[wb,["pika","Pika Flex · 6","Pika Flex · 6"],["anyflow","AnyFlow 2.0","AnyFlow 2.0"]]]);
    row(h,["text","H3 文本编码器","H3 encoder",["int8","int4","plato2","plato4","plato8"].map(k=>[k,k.replace("plato","Plato ") + (k.startsWith("plato")?"B":""),k.replace("plato","Plato ") + (k.startsWith("plato")?"B":"")])],
      ["sampler","采样器","Sampler",[wb,"euler","lcm","piflow","res_2s","euler_ancestral","res_multistep","dpmpp_2m","dpmpp_2m_sde","er_sde","dpmpp_3m_sde"]]);
    note("工作台 FL2VA GGUF 在云端使用对应 INT8。使用独立加速器时请先关闭主 LoRA。","FL2VA GGUF uses its INT8 counterpart. Clear the main LoRA before selecting a separate accelerator.",h);
    const a=group("缓存、注意力和长视频","Caching, attention and long video");
    row(a,["spark","Spark 稀疏注意力","Spark sparse attention",[off,on]],["topk","Spark 保留比例","Spark top-k",["0.2","0.35","0.5"]]);
    row(a,["steps","步缓存","Step cache",[off,"reuse","tea","taylor","reuse+tea","reuse+taylor","liteca"]],["refs","DnA 参考缓存","DnA reference cache",[off,"auto","dna"]]);
    row(a,["tokens","参考令牌","Ref tokens",["full","pcrg"]],["spectral","光谱采样","Spectral tracing",[off,on,"speed"]]);
    row(a,["residency","权重驻留","Residency",["auto","keep","park"]],["blend","长视频衔接","Long video blend",[["chain","分段衔接","Chain"],"pin","warmup","average"]]);
    row(a,["rope","窗口时钟","Window RoPE",["local","global"]]);
    note("长视频使用原生窗口时，请用统一提示词并关闭步缓存、DnA 和光谱。LiteCa 需要至少 10 步。","Native windows use one prompt with step cache, DnA and spectral tracing off. LiteCa needs 10+ steps.",a);
    const f=group("蒙版与局部细节","Masks and local detail");
    row(f,["facefix","FaceFix 局部放大重绘","FaceFix detail pass",[off,on]],
      ["diffusion","差分扩散","Differential diffusion",[["auto","自动","Auto"],on,off]]);
    note("需要 H3 底图与手动蒙版。FaceFix 放大蒙版区域，重绘后合回原图。差分扩散可保留柔和的边缘。","Requires an H3 canvas and a manual mask. FaceFix renders the masked crop and composites it back. Differential diffusion supports soft edges.",f);
    const c=group("视频断点与续算","Video checkpoints");
    row(c,["checkpoint","停在第几步","Stop after",[["0","关闭","Off"],"1","2","3","4","6","8","10","12","15","20"]],
      ["phase","提交阶段","Submit",[["preview","预览并保存","Save preview"],["resume","从断点续算","Resume"]]]);
    note("单段 Euler。预览后复用相同参数、种子和素材，切换到续算。两次独立计费，断点保存在本机。","Single-pass Euler. Reuse identical settings, seed and assets, then choose Resume. Two separately billed jobs. State stays on your Mac between jobs.",c);
    const im=group("图片与放大","Images and upscaling");
    row(im,["image","云端图片模型","Cloud image model",[["h3","H3 Image","H3 Image"],["ideogram","Ideogram 4.6 dev","Ideogram 4.6 dev"]]],
      ["size","生成尺寸","Output size",[["canvas","跟随画布","Canvas"],"2048x2048","4096x4096","4096x2304","2304x4096"]]);
    row(im,["snapback","Ideogram 背景锁定","Ideogram snapback",[off,on]],["upscale","SeedVR2 ×2","SeedVR2 ×2",[["seed3","3B","3B"],["seed7","7B Sharp","7B Sharp"]]]);
    row(im,["licensed","已阅读许可并预置授权的 Ideogram 权重","License accepted; licensed Ideogram weights preloaded",[["no","否","No"],["yes","是","Yes"]]]);
    note("图片工作台所选模型须与此处一致，不会替换模型。Ideogram 4.6 dev 原版许可为非商业用途（或另获授权），需本人阅读完整许可并在已验证节点预置三份对应版本权重，开启缓存。不会自动上传本机权重或绕过访问限制。","Match the image workspace model here; no substitution. Ideogram 4.6 dev uses a non-commercial license (or separate authorization); read the complete terms, preload the three exact licensed files on the verified node and enable caching. No automatic local-weight upload or access bypass.",im);
    note("官方许可与权重：huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy","Official license and weights: huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy",im);
    const retention=get("tela-warm");
    if(retention){
      const update=()=>{
        const on=retention.value==="90";
        if(on)get("tela-residency").value="keep";
        get("tela-residency").disabled=on;
      };
      retention.onchange=update;
      update();
    }
    const sync=()=>{
      const enabled=toggle.checked;
      content.hidden=!enabled;
      get("computeWorkflow").hidden=enabled;
      get("computeFallback").disabled=enabled;
      if(enabled)get("computeFallback").checked=false;
      if(["modal","runpod"].includes(provider)){
        get("computeProfile").parentElement.hidden=enabled;
        const gpu=get("computeGPU"),prev=gpu.value;
        const choices=enabled?cards:["auto",...details.gpus[provider]];
        gpu.replaceChildren(...choices.map(k=>new Option(k==="auto"?"Auto · H100":k,k)));
        gpu.value=choices.includes(prev)?prev:choices.includes(selected.gpu)?selected.gpu:choices[0];
        if(!enabled&&!get("computeProfile").value)get("computeProfile").value="auto";
      }
    };
    toggle.onchange=sync;
    sync();
  }
  function read(){
    if(!get("nativeTela")?.checked)return null;
    return Object.fromEntries([...get("telaPanel").querySelectorAll("select[data-tela]")].map(s=>[s.dataset.tela,s.value]));
  }
  return {mount,read};
})();
