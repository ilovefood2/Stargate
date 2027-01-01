// Organize the existing workbench actions, without changing their workflows.
(() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  Object.assign(studioEnglish,{
    "创作工作区":"Creative workspaces","工作台设置":"Workspace settings","更多工具":"More tools",
    "服务和任务状态":"Service and job status","视频工作台":"Video studio","模型与编码器":"Model & encoders",
    "生成参数":"Generation settings","采样画布":"Sampling canvas","采样宽度":"Sampling width","采样高度":"Sampling height",
    "导出规格":"Export format","本次生成设置":"Current render settings","专家":"Advanced",
    "界面、渲染与应用偏好设置":"Appearance, render and app preferences",
    "选择生成模式，添加素材或提示词，在左侧开始生成。":"Choose a mode, add media or a prompt, then start in the left panel.",
    "当前模式缺少模型":"Missing for this mode","暂时无法读取模型配置，请检查模型路径或刷新。":"Model configuration is unavailable. Check Model Paths or refresh.",
    "服务未返回任务编号，请在任务管理中核对后重试":"No job ID returned. Check Tasks before retrying.",
    "原加速 LoRA 不可用，已采用当前模型的默认采样，请核对参数":"Previous adapter unavailable. Check the model’s current default sampling settings.",
    "点击调整生成参数":"Edit generation settings","本次生成设置，点击调整参数":"Current settings; edit generation parameters",
    "选择首帧图":"Choose first frame","选择尾帧图":"Choose last frame","选择源视频":"Choose source video",
    "提示词中引用了要移除的素材。继续将删除对应标签，并自动调整其余标签编号。请重新检查当前提示词和分镜。":"The prompt references this media. Continue to remove its tags and renumber remaining tags? Review the prompt and storyboard afterwards.",
    "参考素材编号已调整，请核对提示词和分镜":"Media tags updated. Review the prompt and storyboard.",
    "素材数量已达上限，请减少选择后重试":"Too many references. Select fewer files.",
    "最多使用三条音频（含绑定音轨）":"Up to three audio inputs, including bound tracks.",
    "素材已移除，请核对提示词和分镜":"Reference removed. Review the prompt and storyboard.",
    "云端模式":"Cloud mode","本机服务已连接":"Local service connected","本地服务未连接":"Local service disconnected",
  });
  // Decorate the original prompt controls after the editor and AI tools mount.
  // Paths are bundled constants; imported prompts and presets are text only.
  const promptIcons={
    btnInspiration:"M10 3l2.4 6.6L19 12l-6.6 2.4L10 21l-2.4-6.6L1 12l6.6-2.4L10 3ZM19 2v6m-3-3h6",
    sgGlimmer:"M12 3v4m-2-4h4M4 10a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3ZM1 12v3m22-3v3M9 12v2m6-2v2M10 17h4",
    woSpeech:"M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2ZM7 9h10M7 13h6",
    scmImport:"M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    scmExportVideoPreset:"M12 15V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    scmPendingJump:"M10 18l-6-6 6-6M4 12h10a6 6 0 0 1 6 6",
    scmToggle:"M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7Zm6 6h4v4h-4Zm-6 6h4v4H7Z",
    scmBuild:"m3 17 12-12 4 4L7 21H3ZM12 8l4 4M5 2v6M2 5h6m11 10v6m-3-3h6",
    scmRead:"M9 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-3M9 3h6v4H9ZM8 12h8m-8 4h5",
    scmAppend:"M5 12h14M12 5v14",
    scmReplace:"M3 8h17l-4-4m5 12H4l4 4",
    scmApplyVideoPreset:"m4 12 5 5L20 6"
  };
  for(const [id,d] of Object.entries(promptIcons)){
    $(id)?.insertAdjacentHTML("afterbegin",`<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="${d}"/></svg>`);
  }
  $("woAt")?.setAttribute("aria-label","参考素材标签");
  // Move the original elements, retaining listeners, IDs and native commands.
  const creation=$("creationNav"),status=$("statusActions"),menu=$("moreStudioMenu");
  if (creation && $("sgBoardOpen")) creation.insertBefore($("sgBoardOpen"),$("mediaBrowse"));
  if (status && $("tmOpen")) status.prepend($("tmOpen"));
  // Compute and export remain above the execution action. Stop is visually
  // secondary, and preserves the same confirmation and cancellation logic.
  if($("btnGenerate")&&$("btnStop")){
    const actions=document.createElement("div");
    actions.className="gen-actions";
    $("btnGenerate").before(actions);
    actions.append($("btnGenerate"),$("btnStop"));
  }
  for (const id of ["sgSkillsButton","sgAssistant"]) if(menu&&$(id)) {
    const button=$(id);menu.append(button);
    button.addEventListener("click",()=>{$("moreStudioTools").open=false});
  }
  document.addEventListener("pointerdown",e=>{
    if ($("moreStudioTools")?.open && !$("moreStudioTools").contains(e.target)) $("moreStudioTools").open=false;
  });
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape" && $("moreStudioTools")?.open){$("moreStudioTools").open=false;$("moreStudioTools").querySelector("summary").focus()}
    if(e.key!=="Enter"&&e.key!==" ")return;
    const target=e.target;
    if(target.matches?.("label.upload-box,label.vg-source,label.vg-ref.empty")){
      e.preventDefault();target.querySelector("input[type=file]")?.click();
    } else if(target.matches?.("[data-ref-add],[data-ref-copy],[data-audio-slot]")){
      e.preventDefault();target.click();
    }
  });
  $("workflowSummary")?.addEventListener("click",()=>{
    const target=window.magiStudio?.active?.()?$("mgInline"):state.mode==="viggle"?$("vigglePanel"):$("secParams");
    target?.scrollIntoView({block:"start",behavior:"auto"});
  });
  const hints={
    t2v:["从文字出发，无需参考图。","Start from a description; no reference image needed."],
    i2v:["让一张图片动起来：选择首帧。","Animate a still by choosing the first frame."],
    flf2v:["控制结尾：添加尾帧，首帧可选。","Control the ending. Choose a last frame; the first is optional."],
    ref2v:["组合图片、视频与音频；在提示词里引用标签。","Combine images, video and audio; cite their tags in the prompt."],
    viggle:["用源视频保留动作，以参考图替换演员。","Keep motion from a source video and replace the actor with reference images."]
  };
  const write=(id,text)=>{const el=$(id);if(el&&el.textContent!==text)el.textContent=text};
  function update(){
    if(!$("workflowSummary"))return;
    const taskCount=state.activeJobs.length+(typeof imState!=="undefined"&&imState.job?1:0);
    if($("tmOpen"))$("tmOpen").dataset.count=taskCount?String(taskCount):"";
    const mode=state.mode, magi=window.magiStudio?.active?.(),m=state.currentModel;
    for(const button of document.querySelectorAll("#modeGroup .seg"))
      button.setAttribute("aria-pressed",String(mode===button.dataset.mode));
    write("workflowHint",tr(...(hints[mode]||hints.t2v)));
    const dims=$("width").value+" × "+$("height").value;
    const time=$("duration").selectedOptions[0]?.textContent.trim()||"—";
    const model=m?.sulphur?"Sulphur-3":m?.remix?"Remix Animate v2":m?.family==="hyperflow"?"HyperFlow H3":m?.name?"MiniMax-H3 "+String(m.variant||"").toUpperCase():"";
    const lora=$("loraSelect").value;
    const adapter=state.loras.find(l=>l.name===lora);
    const compute=window.stargateCompute?.active?.()?window.stargateCompute.provider():"Mac";
    const general=[model,mode!=="viggle"?dims:"",mode!=="viggle"?time:"",
      mode!=="viggle"?$("steps").value+tr(" 步"," steps"):"",adapter?(adapter.label||adapter.name):m?.family==="minimax-h3"&&mode!=="viggle"?tr("原生采样","Native"):"",compute].filter(Boolean);
    write("workflowSummary",magi?["MAGI-2",$("modelSelect").selectedOptions[0]?.textContent.replace(/^MAGI-2 · /,"").split(" · ")[0],$("miDims")?.textContent,$("miSec")?.value+" s",$("miSteps")?.value+tr(" 步"," steps"),compute].filter(Boolean).join(" · "):window.videoModelStudio?.active?.()?window.videoModelStudio.summary():general.join(" · "));
    let message="",kind="";
    const req=workflowRequirements();
    if(state.catalogLoading){message=tr("正在刷新模型列表…","Refreshing models…")}
    else if(state.submitting){message=tr("正在核对并提交任务…","Reviewing and submitting…")}
    else if(!state.serviceReady){message=tr("等待本地服务连接","Waiting for the local service")}
    else if(mediaImports.size){message=tr("素材导入中…","Importing media…")}
    else if(window.videoPresetPreview?.pending?.()){message=window.videoPresetPreview.reason();kind="warn"}
    else if(!magi&&window.videoModelStudio?.blockReason?.()){message=window.videoModelStudio.blockReason();kind="warn"}
    else if(!magi&&req.missing.length){message=tr("请先设置当前模式需要的模型","Set up the models for this mode");kind="warn"}
    else if(!magi&&req.unknown){message=tr("请核对模型路径","Check model paths");kind="warn"}
    else if(!magi&&mode==="i2v"&&!uploaded.first){message=tr("还需选择首帧图片","Choose a first-frame image");kind="warn"}
    else if(!magi&&mode==="flf2v"&&!uploaded.last){message=tr("还需选择尾帧图片","Choose a last-frame image");kind="warn"}
    else if(!magi&&mode==="ref2v"&&!Object.values(state.refAssets).some(list=>list.length)){message=tr("还需添加参考素材","Add at least one reference");kind="warn"}
    else if(!magi&&mode==="viggle"&&(!state.viggle.source||!state.viggle.refs.some(Boolean))){message=tr("还需源视频和人物参考图","Choose a source video and character reference");kind="warn"}
    else if(!magi&&mode!=="viggle"&&!$("prompt").value.trim()){message=tr("还需填写提示词","Add a prompt");kind="warn"}
    else if(state.activeJobs.length>=8){message=tr("队列已满，请等待或管理任务","Queue full. Wait or manage jobs.");kind="warn"}
    else if(!magi&&!window.stargateCompute?.active?.()&&["warn","critical"].includes(state.lastMachine?.pressure)){
      message=state.activeJobs.length?tr("当前内存压力较高，任务将排队依次执行","Memory pressure is high. Jobs run sequentially."):tr("当前内存压力较高，建议减少其他模型或降低画布","High memory pressure. Close other models or reduce the canvas.");kind="warn";
    }
    else if(!magi){message=state.activeJobs.length?tr("等待执行，不会打断当前任务","Queues without interrupting the current job"):tr("已准备好，可开始生成","Ready to generate");kind="ready"}
    write("workflowReady",message);
    $("workflowReady").dataset.kind=kind;
  }
  let scheduled=false;
  function schedule(){
    if(scheduled)return;scheduled=true;
    queueMicrotask(()=>{scheduled=false;if(!window.document?.documentElement)return;update()});
  }
  window.updateWorkflowSummary=schedule;
  for (const event of ["input","change","click","drop"])
    document.addEventListener(event,e=>{if(e.target.closest?.(".controls,#utilityNav"))schedule()});
  window.addEventListener("computechange",()=>{modelCheckup();schedule()});
  new MutationObserver(schedule).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  for(const id of ["refImages","refVideos","refAudios","thumbFirst","thumbLast","vgRefs","vgSource"])
    if($(id))new MutationObserver(schedule).observe($(id),{childList:true});
  schedule();
})();
