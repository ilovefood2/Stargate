// Local render planning only. Do not enqueue, upload or change the form on review.
(() => {
  const tr=(cn,en)=>document.documentElement.lang==="en"?en:cn;
  Object.assign(studioEnglish,{
    "正在同步模型，请稍候":"Refreshing models. Please wait.",
    "请在模型路径中配置 Ref2VA":"Set up Ref2VA in Model Paths.",
    "请在模型路径中配置 FL2VA":"Set up FL2VA in Model Paths.",
    "关键帧支持单段 Metal。CFG、ControlNet 和 Dial 需要实验性 MPS。":"Single-clip Metal supports image guides. CFG, ControlNet and Dials require experimental MPS.",
    "本机渲染预检":"Local render review","采样画布":"Sampling canvas","导出尺寸":"Export size",
    "参考图精度":"Reference detail","跟随采样画布":"Match sampling canvas",
    "约 50 万像素 / 张":"About 0.5 MP each","约 25 万像素 / 张":"About 0.25 MP each",
    "保留原采样尺寸，使用实验性 MPS":"Keep the original sampling size with experimental MPS",
    "仅本次改用 Euler，保留步数并尝试 Metal":"Try Metal with Euler for this job and keep the step count",
    "返回修改":"Back to settings","加入本机队列":"Queue on Mac",
    "预计峰值":"Estimated peak","参考图与关键帧":"References and guides"
  });
  const dialog=document.createElement("dialog");
  dialog.id="renderPlan";
  dialog.setAttribute("aria-labelledby","rpTitle");
  dialog.innerHTML=`
    <div class="rpTop"><h2 id="rpTitle">本机渲染预检</h2><strong id="rpEngine"></strong></div>
    <div id="rpModel" translate="no"></div>
    <dl>
      <dt>采样画布</dt><dd id="rpSize"></dd>
      <dt>导出尺寸</dt><dd id="rpExport"></dd>
      <dt>参考图与关键帧</dt><dd id="rpInput"></dd>
      <dt>预计峰值</dt><dd id="rpMemory"></dd>
    </dl>
    <label id="rpSampling" hidden><input type="checkbox" id="rpEuler"> 仅本次改用 Euler，保留步数并尝试 Metal</label>
    <label id="rpFit" hidden><input type="checkbox" id="rpExact"> 保留原采样尺寸，使用实验性 MPS</label>
    <label id="rpRefs" hidden><span>参考图精度</span>
       <select class="select sm" id="rpPixels"><option value="0">跟随采样画布</option>
       <option value="500000">约 50 万像素 / 张</option><option value="250000">约 25 万像素 / 张</option></select></label>
    <p role="status" id="rpRisk"></p>
    <div class="rpActions"><button class="text-btn" id="rpCancel">返回修改</button>
      <button id="rpQueue">加入本机队列</button></div>`;
  document.body.append(dialog);
  const run=document.createElement("div");
  run.id="renderStage"; run.hidden=true;
  run.innerHTML='<strong></strong><span></span><progress></progress><div class="stage-details"></div>';
  $("previewStage").after(run);
  const names={
    "text encoder":["提示词编码","Prompt encoding"],"video VAE encoder":["图像编码","VAE encoding"],
    "Qwen vision":["视觉编码","Vision encoding"],"audio VAE":["音频解码","Audio decoding"],
    "video VAE load":["加载视频解码器","Loading video decoder"],"encode":["视频封装","Encoding video"],
    "load transformer core":["加载主模型","Loading transformer"],"denoise":["采样","Sampling"],
    "denoise enqueue":["提交采样","Submitting sample"],"torch":["采样","Sampling"],
    "素材编码":["素材编码","Encoding inputs"],"视觉编码":["视觉编码","Vision encoding"],
    "关键帧":["关键帧","Guide"],"读取参考图":["读取参考图","Reading still"],
    "视觉与提示词分词":["视觉与提示词分词","Tokenizing images and text"],
    "视觉与提示词编码":["视觉与提示词编码","Encoding images and text"],
    "加载文本编码器":["加载文本编码器","Loading text encoder"],"加载素材编码器":["加载素材编码器","Loading input encoder"]
  };
  const translated=s=>(s||"").replace(/^(.+?)(?= \d+\/\d+|$)/,k=>names[k]?tr(...names[k]):k);
  const detail=run.querySelector(".stage-details");
  window.renderStage=(id,t)=>{
    run.hidden=false;run.dataset.job=id;run.dataset.stale="false";
    const context=t.input_stage&&t.note!==t.input_stage?translated(t.input_stage):"";
    const label=[context,translated(t.note),t.total?t.step+"/"+t.total:""].filter(Boolean).join(" · ");
    run.querySelector("strong").textContent=[t.backend==="metal"?"Metal":t.backend==="mps"?"MPS":"",label].filter(Boolean).join(" · ");
    run.querySelector("span").textContent=tr("已用 ","Elapsed ")+imTime(t.elapsed||0);
    const bar=run.querySelector("progress");
    bar.setAttribute("aria-label",label);
    if(t.total>0){bar.max=t.total;bar.value=t.step}else bar.removeAttribute("value");
    const parts=[];
    if(Number.isFinite(t.progress_age))parts.push(tr("最近进展 ","Last progress ")+imTime(t.progress_age)+tr(" 前"," ago"));
    if(Number.isFinite(t.video_step_average))parts.push(tr("每步约 ","≈ ")+imTime(t.video_step_average)+tr(" / 步"," / step"));
    if(Number.isFinite(t.video_sampling_left))parts.push(tr("本轮采样约剩 ","This pass ≈ ")+imTime(t.video_sampling_left)+tr("（不含解码）"," (excl. decode)"));
    if(t.progress_age>Math.max(300,2*(t.video_step_average||0))) {
      parts.push(tr("长时间无新进展并不等于任务停止，查看任务日志。","No new progress for a while does not mean the job has stopped. Check Task Log."));
      run.dataset.stale="true";
    }
    detail.textContent=parts.join(" · ");
  };
  window.renderPollFailed=id=>{
    if(run.dataset.job===id||(!state.activeJobs.some(x=>x!==id&&run.dataset.job===x)&&state.activeJobs[0]===id)){
      run.hidden=false;run.dataset.job=id;run.dataset.stale="true";
      // The last good phase remains visible; never invent terminal state.
      detail.textContent=tr("暂时无法更新任务状态；仍在尝试连接。请勿据此判断任务已停止。","Job status unavailable. Reconnecting; this does not confirm the job has stopped.");
      if(!run.querySelector("strong").textContent)run.querySelector("strong").textContent=tr("任务状态待更新","Waiting for status");
    }
    const card=$("histGen-"+id);
    if(card)card.dataset.statusStale="true";
  };
  window.renderPollRecovered=(id,t)=>{
    const card=$("histGen-"+id);
    if(card)delete card.dataset.statusStale;
    if(t?.status==="queued"&&run.dataset.job===id)window.clearRenderStage(id);
  };
  window.clearRenderStage=id=>{if(run.dataset.job===id){run.hidden=true;delete run.dataset.job;detail.textContent=""}};
  const size=s=>s.join(" × ");
  let revision=0;
  window.reviewLocalVideo=async body=>{
    const p=body.params;
    if(!["t2v","i2v","flf2v","ref2v"].includes(p.mode)||p.longform||p.finish_op)return true;
    const high=p.width*p.height>1344*768;
    if(!high&&!p.guides?.length&&!(p.refs?.images?.length>=3)&&p.sampler_name==="euler"&&
       !p.control&&!p.dials?.length&&!(p.cfg>1)&&!p.lora_mount&&!p.slg&&p.ref_size!=="max")return true;
    const send=()=>api("/api/video-plan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const pixel=$("rpPixels"),exact=$("rpExact"),queue=$("rpQueue"),risk=$("rpRisk");
    const sampler=p.sampler_name,euler=$("rpEuler");
    const canSwitch=sampler!=="euler"&&!p.control&&!p.dials?.length&&!(p.cfg>1)&&!p.slg&&!p.lora_mount&&
      !p.refine&&!/pika/i.test(p.lora_name||"")&&(!high||p.quality!=="native");
    $("rpSampling").hidden=!canSwitch;
    euler.checked=exact.checked=false;pixel.value="0";
    $("rpModel").textContent=body.model;
    $("rpFit").hidden=$("rpRefs").hidden=true;
    for(const key of ["Engine","Size","Export","Input","Memory"])$("rp"+key).textContent="…";
    let allowExact=false;
    async function update(){
      const token=++revision;
      queue.disabled=true;
      risk.textContent=tr("正在检查模型、画布和内存…","Checking model, canvas and memory…");
      p.sampler_name=euler.checked?"euler":sampler;
      if(exact.checked)p.local_render="mps";else delete p.local_render;
      if(!exact.checked&&p.sampler_name==="euler"&&+pixel.value)p.ref_pixels=+pixel.value;else delete p.ref_pixels;
      try{
        const a=await send();
        if(token!==revision||!dialog.open)return;
        const metal=a.backend==="metal", fitted=size(a.canvas)!==size(a.requested);
        const exportSize=a.quality==="native"?size(a.canvas):a.quality==="4k"?"4K UHD":
             ["fit24","fit60"].includes(a.quality)?tr("等比适配 1080p","Fit 1080p"):
             a.canvas[0]>=a.canvas[1]?"1920 × 1080":"1080 × 1920";
        allowExact ||= sampler==="euler" && fitted && !!a.guides.length && !p.extra_loras?.length && !p.prompt_only_images?.length &&
            !p.live_preview && !p.sigmas && !p.refmods?.length && !a.ref_max && !body.auto_face;
        $("rpFit").hidden=!allowExact;
        $("rpRefs").hidden=!metal || !a.images || a.ref_max;
        $("rpEngine").textContent=metal?"Metal":tr("实验性 MPS","Experimental MPS");
        $("rpSize").textContent=size(a.canvas)+" · "+p.sampler_name+" · "+a.steps+tr(" 步"," steps");
        $("rpExport").textContent=exportSize+" · "+a.seconds+" s";
        $("rpInput").textContent=a.images+tr(" 张图"," images")+" · "+
          (a.guides.length?tr("关键帧 ","Guides ")+a.guides.map(f=>"#"+f).join(", "):tr("无指定帧","No guides"));
        $("rpMemory").textContent=a.peak!=null?a.peak+" / "+a.ram+" GiB":tr("运行时检查","Checked at runtime");
        const notes=[];
        if(!metal)notes.push(tr("MPS 可能在 CPU 上长时间编码。请留意内存压力。","MPS encoding can spend significant time on the CPU. Monitor memory pressure."));
        if(!metal&&high&&p.quality==="native")notes.push(tr("如需 Metal，可选择 1080p 导出和 Euler 采样。","Choose 1080p export and Euler to enable Metal on compatible jobs."));
        if(!metal&&canSwitch&&!euler.checked)notes.push(tr("当前采样器需要 MPS，改用 Euler 会改变生成效果。","This sampler requires MPS. Euler changes the output."));
        if(fitted)notes.push(tr("原画布 "+size(a.requested)+" 超出 Metal 采样上限，成片按上面的尺寸放大导出。",
          "The original "+size(a.requested)+" exceeds Metal’s limit. The sampled video will be scaled to the export size."));
        if(a.cost>1&&a.images)notes.push(tr("参考素材增加采样负担，预估为无参考时的 "+a.cost.toFixed(2)+" 倍。降低参考图精度可减轻负担，细节可能减少。",
          "Estimated sampling work is "+a.cost.toFixed(2)+"× the no-reference baseline. Lower reference resolution reduces work and may lose detail."));
        if(a.level===1||a.peak>a.ram*.72)notes.push(tr("预计内存占用较高，建议避免同时运行其他大模型。","High estimated memory use. Avoid other large models during this render."));
        if(a.level===2)notes.unshift(tr("超出内存预算，请缩减画布、参考图或时长。","Over memory budget. Reduce the canvas, references or duration."));
        risk.textContent=notes.join(" ")||tr("仅本机运行，素材保留在此 Mac。","Runs locally on this Mac.");
        queue.disabled=a.level===2;
      }catch(err){if(token===revision)risk.textContent=err.message}
    }
    return new Promise(resolve=>{
      dialog.returnValue="";
      dialog.onclose=()=>{++revision;resolve(dialog.returnValue==="queue"&&!queue.disabled&&!videoCloud.active())};
      $("rpCancel").onclick=()=>dialog.close("cancel");
      queue.onclick=()=>dialog.close("queue");
      exact.onchange=pixel.onchange=euler.onchange=update;
      dialog.showModal();update();
    });
  };
})();
