// Compute selection is session-only. Never activate it by restoring a draft or a history item.
const videoCloud = (() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const names={local:"Mac",colab:"Colab",runpod:"RunPod",modal:"Modal",deepinfra:"DeepInfra",deepinfra_ssh:"DeepInfra SSH"};
  const post=(action,body)=>api("/api/cloud/"+action,{method:"POST",
    headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const entry=document.createElement("button");
  entry.type="button";
  entry.id="computeButton";
  entry.innerHTML='<span class="sgComputeDot"></span><b>计算资源</b><span id="computeValue" translate="no">Mac · Metal / MPS</span><span aria-hidden="true">›</span>';
  $("btnGenerate").before(entry);
  const footer=entry.parentElement.querySelector(".disclaimer");
  const dialog=document.createElement("dialog");
  dialog.className="sgCompute";
  dialog.id="computeDialog";
  dialog.setAttribute("aria-labelledby","computeTitle");
  const review=document.createElement("dialog");
  review.className="sgCompute";
  review.id="computeReview";
  review.setAttribute("aria-labelledby","reviewTitle");
  document.body.append(dialog,review);
  Object.assign(studioEnglish,{"计算资源":"Compute","每个云端任务需确认上传和费用":"Review uploads and costs before each cloud job",
    "云端生成 · 提交前确认提示词和图片":"Cloud render · review prompt and images before submitting",
    "未确认 GPU 已释放，请检查云平台控制台":"GPU release unconfirmed. Check your provider console."});
  const initialText=footer?.textContent;
  let selected={provider:"local",gpu:"auto",profile:"auto",cache:false,minutes:45,rate:0};
  let details,sshPanel,colabInfo=null,verification=0;
  let runtime=null,colabBusy=false,releasing=false;
  let failedJob=null,acknowledgedJob=null;
  const needsRecovery=()=>!runtime&&selected.provider==="colab"&&!selected.web&&failedJob&&failedJob!==acknowledgedJob;
  const runtimeBar=document.createElement("button");
  runtimeBar.type="button";
  runtimeBar.id="colabIndicator";
  runtimeBar.hidden=true;
  runtimeBar.onclick=()=>entry.click();
  entry.before(runtimeBar);
  function showRuntimeBar(){
    runtimeBar.hidden=!runtime&&!needsRecovery();
    if(needsRecovery())runtimeBar.textContent=tr("Colab 直接申请失败 · 改连网页环境 ›","Colab allocation failed · Connect via browser ›");
  }
  function syncRuntime(info){
    if(releasing)return;
    const previous=runtime?.name;
    runtime=info.colab_runtime||null;
    colabBusy=!!info.colab_busy;
    if("colab_failed" in info)failedJob=info.colab_failed;
    showRuntimeBar();
    const box=$("colabSession");
    if(box)box.hidden=!runtime;
    if(runtime){
      const warning=runtime.state==="check"||runtime.state==="busy"&&!colabBusy;
      const label=runtime.error||("Colab · "+runtime.gpu+" · "+(warning?tr("待核对","Check status"):
        colabBusy?tr("任务中","In use"):tr("已保留","Retained")));
      runtimeBar.textContent=label+tr(" · 可能计费 ›"," · May be billed ›");
      if(box){
        $("colabSessionName").textContent=label+(runtime.name?" · "+runtime.name:"");
        $("colabSessionNote").textContent=colabBusy?
          tr("有任务运行或排队，完成后可手动释放。","Release after all Colab jobs finish."):
          tr("空闲或退出应用后仍可能计费。释放后可更换 GPU、云盘设置或关闭保留。","Charges may continue while idle or after quitting. Release to change GPU, Drive or retention.");
        $("colabRelease").disabled=colabBusy||!runtime.name;
      }
    }
    if(box&&dialog.open&&previous!==runtime?.name&&$("computeProvider").value==="colab")controls(false);
  }
  async function releaseRuntime(){
    const name=runtime?.name;
    if(!name||colabBusy||releasing)return;
    if(!window.confirm(tr("释放 Colab 环境 ","Release Colab runtime ")+name+tr("？临时模型缓存将丢失，Google Drive 文件会保留。","? Temporary weights will be lost. Google Drive files will remain.")))return;
    releasing=true;
    $("colabRelease").disabled=true;
    $("colabReleaseInfo").textContent=tr("正在核对并释放…","Verifying and releasing…");
    try{
      const result=await post("release",{name});
      if(!result.ok)throw Error(tr("未确认释放，请检查 Colab。","Release unconfirmed. Check Colab."));
      releasing=false;
      ++verification;
      delete status.colab;
      colabInfo=null;
      $("computeBalance").disabled=false;
      syncRuntime({colab_runtime:null});
      $("colabReleaseInfo").textContent=result.absent?
        tr("当前账号未找到该环境，已清除本机记录。","Runtime absent from this account. Local record cleared."):
        tr("已确认释放 ","Release confirmed for ")+name;
    }catch(e){
      $("colabReleaseInfo").textContent=e.message;
      $("colabRelease").disabled=false;
    }finally{releasing=false}
  }
  const defaultColab=()=>details?.colab_default||"A100";
  const selectableRAM=gpu=>(details?.colab_high_ram||["A100"]).includes(gpu);
  const ramLabel=gpu=>gpu==="auto"?"":selectableRAM(gpu)?" · High-RAM":tr(" · 固定内存"," · Fixed RAM");
  const cardLabel=gpu=>({G4:"G4 · RTX PRO 6000 Blackwell",L4:"L4 · 24 GB"})[gpu]||gpu;
  const smallCard=gpu=>gpu==="L4";
  const vramWarning=tr("显存较小，换人和高分辨率视频可能超出显存。","Limited VRAM. Swaps and high-resolution videos may run out of memory.");
  let webCards=[],scanId=0,webReady=null,watchUntil=0,webTimer;
  const usingWeb=()=>!runtime&&$("computeProvider").value==="colab"&&$("computeWeb").checked;
  const webCard=()=>usingWeb()&&webCards.find(c=>c.ref===$("webTargets").value&&c.compatible);
  const webBilling=()=>tr("网页环境由你管理。任务结束、取消或超时后仍可能计费，请在 Colab「管理会话」中终止。","You manage this runtime. Charges can continue after completion, cancellation or timeout. Terminate it in Colab’s Manage sessions.");
  function stopScanning(){
    clearTimeout(webTimer);
    watchUntil=0;
    webReady=null;
    ++scanId;
  }
  function webStatus(text,ready=false){
    $("webStatus").textContent=text;
    $("webStatus").classList.toggle("ready",ready);
  }
  async function scanWeb(refresh=true){
    if(!usingWeb()||!details.installed.colab)return;
    clearTimeout(webTimer);
    const seq=++scanId,select=$("webTargets"),prior=select.value||selected.web;
    const current=()=>seq===scanId&&dialog.open&&usingWeb();
    webReady=null;
    $("webRefresh").disabled=true;
    if(refresh){
      webCards=[];
      select.replaceChildren();
      webStatus(tr("正在查找同一账号的网页环境…","Looking for web runtimes on this account…"));
    }
    colabGpus(defaultColab());
    let retry=false;
    try{
      if(refresh){
        const data=await post("web",{});
        if(!current())return;
        webCards=data.runtimes;
        select.add(new Option(tr("请选择实际分配的显卡","Select the allocated GPU"),""));
        for(const card of webCards){
          const label=cardLabel(card.gpu)+" · "+card.ref.slice(0,10)+(card.below_minimum?tr(" · 低于 L4"," · Below L4"):card.confirm_ram?tr(" · 确认内存"," · Check RAM"):card.compatible?"":tr(" · 内存规格不符"," · Incompatible RAM"));
          const opt=new Option(label,card.ref);
          opt.disabled=!card.compatible;
          select.add(opt);
        }
        if(webCards.some(c=>c.ref===prior&&c.compatible))select.value=prior;
        else if(!prior&&webCards.length===1&&webCards[0].compatible)select.value=webCards[0].ref;
      }
      const card=webCard();
      if(!card){
        retry=!webCards.length;
        webStatus(!webCards.length?
          tr("未发现网页 GPU。请确认终端和网页使用同一账号，并在网页点「连接」。","No web GPU found. Sign in to the same account in Terminal and Colab, then click Connect in Colab."):
          webCards.every(c=>c.below_minimum)?
          tr("实际分配低于 L4，请在 Colab 更换 GPU 后刷新。","Assigned GPU below L4. Change the runtime in Colab and refresh."):
          !webCards.some(c=>c.compatible)?
          tr("内存规格不符，请在网页核对 High-RAM 后刷新。","Incompatible RAM. Check High-RAM in Colab and refresh."):
          tr("请选择独立的网页会话，核对实际分配的显卡。","Choose your dedicated runtime and check the allocated GPU."));
        return;
      }
      webStatus(tr("已发现 ","Found ")+card.gpu+tr("，正在检查 Python 内核…"," · Checking Python kernel…"));
      retry=true;
      const result=await post("web-probe",{ref:card.ref,gpu:card.gpu});
      if(!current())return;
      if(!result.ready||result.ref!==card.ref||result.gpu!==card.gpu||result.shape!==card.shape){
        webStatus(tr("环境或规格发生变化，请刷新。","Runtime or hardware changed. Refresh to check again."));
        return;
      }
      webReady=card.ref;
      webStatus("✓ "+card.gpu+tr(" · Python 内核空闲，可应用到工作台"," · Python kernel idle. Ready to apply."),true);
    }catch(e){if(current())webStatus(e.message)}
    finally{
      if(current()){
        $("webRefresh").disabled=false;
        colabGpus(defaultColab());
        if(!webReady&&retry&&Date.now()+8000<watchUntil){
          $("webStatus").textContent+=tr(" · 8 秒后自动刷新"," · Refreshing in 8s");
          webTimer=setTimeout(()=>{if(current()&&Date.now()<watchUntil)scanWeb()},8000);
        }else watchUntil=0;
      }
    }
  }
  function colabGpus(choice){
    const gpu=$("computeGPU"),allowed=colabInfo?.eligible,blocked=colabInfo?.denied||[];
    const web=usingWeb(),target=webCard();
    const available=id=>web?target?.gpu===id:runtime?.gpu?id===runtime.gpu:!blocked.includes(id)&&(!Array.isArray(allowed)||allowed.includes(id));
    const cards=details.gpus.colab;
    const preferred=defaultColab();
    const ordered=[preferred,...cards.filter(id=>id!==preferred)];
    const auto=Array.isArray(allowed)?ordered.find(available):null;
    const rows=ordered.map(id=>{
      const suffix=id===runtime?.gpu?tr(" · 已保留"," · Retained"):!available(id)?tr(" · 当前账号不可用"," · Ineligible"):
        id===preferred?tr(" · 默认"," · Default"):"";
      const item=new Option(cardLabel(id)+suffix,id);
      item.disabled=!available(id);
      return item;
    });
    const automatic=new Option((auto?tr("自动 · ","Auto · ")+auto:tr("自动 · 按账号资格","Auto · Check eligibility")),"auto");
    automatic.disabled=!!colabInfo&&!auto;
    gpu.replaceChildren(...rows,automatic);
    gpu.value=web?(target?.gpu||""):runtime?.gpu||(choice==="auto"||cards.includes(choice)?choice:preferred);
    gpu.disabled=web||!!runtime;
    function sync(){
      const denied=!web&&!!gpu.selectedOptions[0]?.disabled;
      $("computeApply").disabled=!details.installed.colab||denied||(web&&(!target||webReady!==target.ref));
      $("computeEligibility").textContent=denied?tr("所选显卡不可申请，请重新选择。","Choose an eligible GPU."):"";
      $("computeEligibility").hidden=!denied;
      const card=gpu.value==="auto"?auto:gpu.value;
      $("colabHighRAM").hidden=!selectableRAM(card)||!!target?.confirm_ram;
      $("colabRAMInfo").textContent=target?.confirm_ram?
        tr("接口将这台 A100 标为 STANDARD。若网页已勾选 High-RAM，点击应用时确认即可使用原环境。","The API reports STANDARD. If High-RAM is checked in Colab, confirm it when applying to use this A100."):
        web&&!target?"":!card?
        tr("确认单将显示首选显卡、内存规格及允许的备用显卡。","Review the GPU, memory and permitted fallback order before submitting."):
        selectableRAM(card)?
        tr("上传前核实 High-RAM。规格不符将停止任务。","Verify High-RAM before uploading. Stop if unavailable."):
        tr("该显卡仅提供固定系统内存，Colab 无法单独开启 High-RAM。","Colab provides fixed system RAM for this GPU. There is no High-RAM switch.");
      $("colabGPUHint").hidden=!smallCard(card)&&card!=="G4";
      $("colabGPUHint").textContent=card==="G4"?tr("RTX PRO 6000 Blackwell · 96 GB 显存，适合大型视频任务。","RTX PRO 6000 Blackwell · 96 GB VRAM for memory-intensive video workloads."):vramWarning;
    }
    gpu.onchange=sync;
    sync();
  }
  function accountLabel(data){
    const active=data.active?.length?" ("+data.active.join(", ")+")":"";
    const devices=Array.isArray(data.eligible)?tr("可申请 ","Eligible ")+(data.eligible.join(" / ")||tr("无","none")):tr("显卡资格未知","GPU eligibility unknown");
    return devices+" · "+data.balance+" CU · "+data.hourly+" CU/h"+(data.assignments?
      tr(" · 已有 "," · Active sessions ")+data.assignments+active:"");
  }
  function clearWebAccount(){
    stopScanning();
    webCards=[];
    $("webTargets").replaceChildren();
    webStatus(tr("请核对账号后刷新网页环境。","Check the account and refresh the runtime list."));
    $("webRefresh").disabled=!details.installed.colab;
  }
  function resetAccount(name){
    ++verification;
    delete status[name];
    if(name==="colab"){
      colabInfo=null;
      clearWebAccount();
      colabGpus($("computeGPU").value);
    }
    $("computeBalance").disabled=false;
    showAccount();
  }
  const usesWorkbench=()=>["colab","deepinfra","deepinfra_ssh"].includes(selected.provider);
  const login=value=>window.webkit.messageHandlers.folders.postMessage("cloudLogin:"+value);
  const status={};
  const showAccount=()=>{$("computeAccount").textContent=status[$("computeProvider").value]||tr("尚未验证","Not checked")};
  async function verify(){
    const name=$("computeProvider").value;
    const btn=$("computeBalance"),seq=++verification;
    btn.disabled=true;
    status[name]=tr("正在验证…","Verifying…");showAccount();
    try {
      const data=await post(name==="colab"?"usage":"deepinfra",{});
      if(seq!==verification)return;
      if(name==="colab")colabInfo=data.connected?data:null;
      status[name]=data.connected ? "✓ "+(name==="colab"?tr("账号已登录","Signed in")+" · "+accountLabel(data):tr("已连接","Connected"))
        : tr("请先点击登录按钮完成授权","Sign in using the login button first");
      if(data.retained&&runtime?.name===data.retained.name){
        status[name]+=data.retained.verified?
          tr(" · 已核实原环境 "," · Verified runtime ")+data.retained.name+ramLabel(runtime.gpu):
          tr(" · 未核实原环境，请检查登录账号或手动释放"," · Previous runtime not verified. Check your account or release manually.");
      }
    } catch(e){
      if(seq!==verification)return;
      if(name==="colab")colabInfo=null;
      status[name]=e.message;
    } finally{
      if(seq===verification){
        btn.disabled=false;
        if(name==="colab"&&$("computeProvider").value==="colab"){
          if(!colabInfo)clearWebAccount();
          colabGpus($("computeGPU").value);
        }
        showAccount();
      }
    }
  }
  const button=(id,zh,en)=>'<button type="button" class="text-btn" id="'+id+'">'+tr(zh,en)+'</button>';
  const cacheText=provider=>({
    deepinfra_ssh:tr("节点用户目录会保留已校验权重和独立 Python 环境。任务素材与成片使用临时目录。","Keep verified weights and isolated Python environments in the node home. Job files use temporary storage."),
    colab:tr("挂载 Google Drive，运行时可访问该账号的云盘。模型写入 MyDrive/Stargate-H3。","Mount Google Drive. The runtime can access your Drive. Models go in MyDrive/Stargate-H3."),
    modal:tr("将创建或复用 Modal 卷 stargate-h3-cache，存储可能持续计费。","Create or reuse Modal volume stargate-h3-cache. Storage charges may continue."),
    runpod:tr("将创建或复用 120 GB 网络卷 stargate-h3-cache，释放 GPU 后卷仍计费。","Create or reuse a 120 GB network volume, stargate-h3-cache. Storage is billed after GPU release.")
  })[provider];
  const engine=()=>({colab:"Colab · CUDA",deepinfra_ssh:"DeepInfra SSH · CUDA",deepinfra:"DeepInfra · API",modal:"Modal · CUDA",runpod:"RunPod · CUDA"})[selected.provider]||tr("Apple Silicon · 本地推理","Apple Silicon · Local");
  function draw(){
    const c=selected;
    showRuntimeBar();
    if($("computeEngine"))$("computeEngine").textContent=engine();
    entry.classList.toggle("remote",c.provider!=="local");
    $("computeValue").textContent=c.provider==="local"?"Mac · Metal / MPS":names[c.provider]+" · "+(c.provider==="deepinfra"?"API":c.gpu==="auto"?(c.provider==="colab"?tr("自动","Auto"):"H100"):c.gpu)+(c.provider==="deepinfra_ssh"?" #"+c.index:c.web?tr(" · 网页"," · Web"):c.provider==="colab"?ramLabel(c.gpu):"");
    if(footer)footer.textContent=c.provider==="local"?initialText:c.web?webBilling():"每个云端任务需确认上传和费用";
  }
  function controls(reset){
    const name=$("computeProvider").value;
    stopScanning();
    if(reset){
      $("computeWeb").checked=name==="colab"&&!runtime;
      webCards=[];
      $("webTargets").replaceChildren();
      const timeout=$("computeMinutes");
      timeout.value=name===selected.provider?selected.minutes:name==="colab"?timeout.max:45;
    }
    const local=name==="local";
    $("cloudControls").hidden=local;
    $("computeLocal").hidden=!local;
    $("computeApply").disabled=!local&&!details.installed[name];
    if(local)return;
    const apiMode=name==="deepinfra",colab=name==="colab",host=window.webkit?.messageHandlers?.folders;
    const ssh=name==="deepinfra_ssh";
    $("sshPanel").hidden=!ssh;
    $("computeAccountBox").hidden=ssh;
    $("colabRAM").hidden=!colab;
    $("webPicker").hidden=!colab;
    $("computeWeb").disabled=!!runtime;
    if(runtime)$("computeWeb").checked=false;
    const web=usingWeb();
    $("computeDirect").checked=!web;
    $("directInfo").hidden=web||!!runtime;
    $("webOpen").disabled=!!runtime||!details.installed.colab;
    $("webRefresh").disabled=!details.installed.colab;
    $("computeBalance").textContent=colab?tr("验证账号","Check account"):tr("验证连接","Verify connection");
    $("webPanel").hidden=!web;
    $("managedKeep").hidden=web;
    $("fallbackBox").hidden=web||!!runtime;
    $("computeFallback").checked=selected.fallback??true;
    $("computeGPU").disabled=false;
    $("computeCache").disabled=colab&&!!runtime;
    $("computeKeep").disabled=!!runtime;
    $("computeKeep").checked=colab&&(!!runtime||!!selected.keep);
    $("computeCacheLabel").textContent=colab?tr("用 Google Drive 跨环境缓存模型","Cache weights on Google Drive across runtimes"):tr("跨任务保留模型缓存","Keep model weights between jobs");
    $("computeGPU").parentElement.hidden=apiMode||web;
    $("computeProfile").parentElement.hidden=apiMode||colab||ssh;
    $("computeResolution").parentElement.hidden=!apiMode;
    $("computeRate").parentElement.hidden=apiMode;
    $("computeCache").parentElement.hidden=apiMode;
    $("computeWorkflow").textContent=ssh?
      tr("连接已分配的节点，沿用工作台模型、LoRA 和 CUDA 优化。公钥登记后仍需取得节点地址。","Use workbench models, LoRAs and CUDA on an existing node. A registered key still needs a node address."):
      apiMode?
      tr("托管 API · Wan 3.0 视频、Qwen Image 3.0 Pro 图片、LTX 放大。无法加载本地 H3 模型或换人流程。","Hosted API · Wan 3.0 video, Qwen Image 3.0 Pro, LTX Upscale. H3 weights and swaps are unavailable."):
      colab?tr("Colab 下载并校验权重。视频沿用偏好设置中的加速模式，图片量化由 CUDA 执行。跟踪、合成和导出留在 Mac。","Colab verifies downloaded weights and applies video preferences and CUDA image quantization. Tracking, compositing and export stay on Mac."):
      tr("仅视频和图片参考生成 · Euler 4 步，最长 15 秒。图片工作台和超分在本机运行。","Video and photo references · 4 Euler steps, up to 15s. Images and upscaling stay local.");
    $("computeBilling").textContent=web?webBilling():ssh?
      tr("停止、超时或完成只结束渲染。节点仍在租用，空闲时间也可能计费。","Stopping, timing out or completing a job does not end the rental. Idle time may be billed."):
      apiMode?
      tr("按模型实际用量计费。停止或超时无法撤回已发送的请求，平台仍可能收费。","Billed per model. Stopping or timing out cannot recall a submitted request. Charges may still apply."):
      tr("计时含加载和传输。超时请求释放 GPU，费用以平台为准。","Includes setup and transfer. Timeout requests GPU release. Provider charges apply.");
    const gpu=$("computeGPU");
    gpu.onchange=null;
    $("computeEligibility").hidden=true;
    if(colab)colabGpus(reset||selected.provider!=="colab"?defaultColab():selected.gpu);
    else{
      gpu.replaceChildren(new Option(tr("自动 · H100","Auto · H100"),"auto"),
        ...(details.gpus[name]||[]).map(id=>new Option(id,id)));
      gpu.value=reset?"auto":selected.gpu;
    }
    if(reset){
      $("computeRate").value="";
      $("computeCache").checked=false;
      $("computeProfile").value="auto";
    }
    if(colab&&runtime?.name)$("computeCache").checked=runtime.cache;
    $("computeUnit").textContent=ssh?tr("整机 USD/h","node USD/h"):name==="colab"?"CU/h":"USD/h";
    if(ssh)sshPanel.show(reset);
    $("computeBalance").hidden=!colab&&!apiMode;
    $("computeAccount").hidden=!colab&&!apiMode;
    $("computeSwitch").hidden=(!colab&&!apiMode)||!host;
    $("computeSwitch").disabled=colab&&!!runtime;
    $("computeSwitch").textContent=apiMode?tr("移除密钥","Remove key"):tr("切换账号","Switch account");
    $("computeLogin").textContent=apiMode?tr("设置 API Key","Set API key"):tr("打开终端登录","Sign in via Terminal");
    $("computeLogin").hidden=!details.installed[name]||!window.webkit?.messageHandlers?.folders;
    $("computeNote").textContent=details.installed[name]?tr("客户端已安装。首次使用请在终端登录，授权码仅粘贴到终端。","Client installed. Sign in in Terminal first. Paste any authorization code only in Terminal."):
      tr("未安装客户端，请先安装 cloud-env。","Install cloud-env to use this provider.");
    if(!ssh && details.installed[name]){
      if(colab)$("computeNote").textContent=tr("首次使用点「打开终端登录」，按提示授权。「验证账号」仅查询资格、活动会话和余额，不会申请 GPU。","Sign in via Terminal, then verify GPU eligibility, sessions and balance without requesting a GPU.");
      if(apiMode)$("computeNote").textContent=tr("在终端隐藏输入密钥，保存到 macOS 钥匙串。验证连接只检查授权。","Enter the key privately in Terminal to save in macOS Keychain. Verification checks access only.");
    }
    $("computeCommand").hidden=apiMode||!!host;
    const [client,action]={deepinfra_ssh:["",""],deepinfra:["",""],colab:["colab","usage"],runpod:["rp","login"],modal:["modal","setup"]}[name];
    $("computeCommand").value="'"+(details.tools+"/"+client).replaceAll("'","'\\''")+"' "+action;
    $("computeCacheInfo").textContent=web?tr("请先在网页挂载 Drive。Stargate 不会为网页环境自动挂载。","Mount Drive in the browser first. Stargate will not mount it for web runtimes."):cacheText(name);
    $("computeCacheInfo").hidden=apiMode||!$("computeCache").checked;
    $("computeCache").onchange=()=>{$("computeCacheInfo").hidden=!$("computeCache").checked};
    showAccount();
    if(web)scanWeb();
  }
  async function openCompute(preferWeb=false){
    try{ details=await api("/api/cloud"); } catch(e){toast(e.message,"error");return}
    dialog.innerHTML='<header><h2 id="computeTitle">'+tr("计算资源","Compute")+'</h2>'+button("computeClose","取消","Cancel")+'</header>'+
      '<section id="colabSession" class="sgComputeBox" hidden><strong id="colabSessionName" translate="no"></strong><p id="colabSessionNote"></p>'+button("colabRelease","手动释放环境","Release runtime")+'</section>'+
      '<output role="status" id="colabReleaseInfo"></output>'+
      '<label>'+tr("计算平台","Compute provider")+'<select class="select" id="computeProvider"><option value="local">'+tr("本地 Mac","Local Mac")+'</option><option value="colab">Google Colab</option><option value="runpod">RunPod</option><option value="modal">Modal</option><option value="deepinfra_ssh">DeepInfra · SSH GPU</option><option value="deepinfra">DeepInfra · API</option></select></label>'+
      '<p id="computeLocal">'+tr("使用当前工作台的模型和参数。每次启动默认在 Mac 生成。","Use the models and settings on this Mac. Each launch starts in local mode.")+'</p>'+
      '<div id="cloudControls"><section id="sshPanel" hidden></section>'+
      '<section id="webPicker" hidden><div class="sgComputeRow"><label class="sgComputeCheck"><input type="radio" name="colabRoute" id="computeWeb">'+tr("网页连接（推荐）","Web (recommended)")+'</label>'+
      '<label class="sgComputeCheck"><input type="radio" name="colabRoute" id="computeDirect">'+tr("直接申请","Request via CLI")+'</label></div>'+
      '<p id="directInfo">'+tr("直接申请可能返回 HTTP 503。若网页能分配 GPU，请选「网页连接」复用它。","CLI requests may return HTTP 503. Use Web to connect to a GPU allocated in Colab.")+'</p>'+
      '<div id="webPanel" class="sgComputeBox" hidden><p>'+tr("使用同一账号的独立 Python 3 笔记本。选择「运行时 → 更改运行时类型 → A100 + High-RAM」，保存并点「连接」。网页分配后可能开始计费。","Use a dedicated Python 3 notebook on the same account. Choose Runtime → Change runtime type → A100 + High-RAM. Save and connect. Allocation may incur charges.")+'</p>'+
      button("webOpen","打开 Colab","Open Colab")+'<div class="sgComputeRow"><label>'+tr("网页实际分配","Web runtime")+'<select class="select" id="webTargets"></select></label>'+button("webRefresh","刷新","Refresh")+'</div><output id="webStatus" role="status"></output></div></section>'+
      '<div class="sgComputeRow"><label>GPU<select class="select" id="computeGPU"></select></label>'+
      '<label>'+tr("视频画质","Resolution")+'<select class="select" id="computeResolution"><option>480P</option><option selected>720P</option><option>1080P</option></select></label>'+
      '<label>'+tr("云端模型","Cloud model")+'<select class="select" id="computeProfile"><option value="auto">'+tr("自动匹配","Auto")+'</option><option value="pi4">pi-H3 1.5</option><option value="fl4">FL2VA Turbo</option><option value="ref4">Ref2VA Turbo</option></select></label></div>'+
      '<div id="colabRAM" hidden><label id="colabHighRAM" class="sgComputeCheck"><input type="checkbox" checked disabled>High-RAM · '+tr("已开启","Enabled")+'</label><p id="colabRAMInfo"></p><p id="colabGPUHint" hidden></p>'+
      '<div id="fallbackBox"><label class="sgComputeCheck"><input type="checkbox" id="computeFallback">'+tr("申请失败时尝试备用显卡 · 最低 L4","Try backup GPUs if unavailable · L4 minimum")+'</label>'+
      '<p>'+tr("只尝试确认单中的卡，每种一次。显存和 CU 费率随卡型变化。","Only reviewed cards, once each. VRAM and CU rates vary by GPU.")+'</p></div>'+
      '<div id="managedKeep"><label class="sgComputeCheck"><input type="checkbox" id="computeKeep">'+tr("任务完成后保留环境","Keep runtime after each job")+'</label>'+
      '<p>'+tr("下一次复用同一台 GPU 和已下载的模型，无需挂载云盘。空闲或退出应用后仍可能消耗 CU，请手动释放。失败、取消或超时会请求释放。","Reuse this GPU and downloaded weights without Drive. Idle time may cost CU even after quitting. Release manually. Failed, cancelled or timed-out runs request release.")+'</p></div></div>'+
      '<p id="computeEligibility" role="status" hidden></p><p id="computeWorkflow"></p>'+
      '<div class="sgComputeRow"><label>'+tr("超时（分钟）","Timeout (min)")+'<input id="computeMinutes" type="number" min="5" max="120" class="select" required></label>'+
      '<label>'+tr("估算费率 · ","Estimate · ")+'<span id="computeUnit"></span><input class="select" id="computeRate" type="number" min="0" max="10000" step="any" placeholder="'+tr("选填","Optional")+'"></label></div>'+
      '<p id="computeBilling"></p>'+
      '<label class="sgComputeCheck"><input type="checkbox" id="computeCache"><span id="computeCacheLabel"></span></label>'+
      '<p id="computeCacheInfo"></p><div class="sgComputeBox" id="computeAccountBox"><p id="computeNote"></p>'+
      '<textarea readonly id="computeCommand" rows="2" translate="no" aria-label="Terminal"></textarea>'+
      button("computeLogin","打开终端登录","Sign in via Terminal")+button("computeBalance","验证连接","Verify connection")+button("computeSwitch","切换账号","Switch account")+'<output id="computeAccount"></output></div></div>'+
      '<button class="generate-btn" id="computeApply">'+tr("应用到本次工作台","Apply for this session")+'</button>';
    syncRuntime(details);
    $("colabRelease").onclick=releaseRuntime;
    sshPanel=sshGPUControls($("sshPanel"),details,selected,tr,post);
    $("computeProvider").value=selected.provider;
    webCards=[];
    $("computeWeb").checked=!!selected.web||preferWeb||!!needsRecovery();
    $("computeWeb").onchange=$("computeDirect").onchange=()=>controls(false);
    $("webRefresh").onclick=()=>scanWeb();
    $("webOpen").hidden=!window.webkit?.messageHandlers?.folders;
    $("webOpen").onclick=()=>{
      if(!usingWeb())return;
      watchUntil=Date.now()+300000;
      window.webkit.messageHandlers.folders.postMessage("colabWeb");
      if(!$("webRefresh").disabled)scanWeb();
    };
    $("webTargets").onchange=()=>scanWeb(false);
    $("computeMinutes").value=selected.minutes;
    $("computeRate").value=selected.rate||"";
    $("computeCache").checked=selected.cache;
    $("computeProfile").value=selected.profile;
    $("computeCommand").onclick=e=>e.target.select();
    $("computeResolution").value=selected.resolution||"720P";
    $("computeLogin").onclick=()=>{let id=$("computeProvider").value;resetAccount(id);login(id)};
    $("computeSwitch").onclick=async()=>{
      const id=$("computeProvider").value;
      try{
        await post("switch",{provider:id});
        resetAccount(id);
        login(id==="deepinfra"?"deepinfra-forget":"colab-switch");
      }catch(e){$("computeAccount").textContent=e.message}
    };
    $("computeClose").onclick=()=>dialog.close();
    $("computeProvider").onchange=()=>controls(true);
    $("computeBalance").onclick=verify;
    $("computeApply").onclick=()=>{
      const provider=$("computeProvider").value;
      if(provider!=="local"&&(!details.installed[provider]||!$("computeMinutes").reportValidity()||!$("computeRate").reportValidity()))return;
      const web=webCard();
      if(usingWeb()&&(!web||web.ref!==webReady))return;
      if(web?.confirm_ram&&!window.confirm(tr("Colab 接口报告 STANDARD，无法独立验证 High-RAM。已在网页确认这台 A100 的 High-RAM 开关开启，并继续使用该环境？","The API reports STANDARD. Have you confirmed High-RAM is checked in Colab and want to use this A100?")))return;
      const was=usesWorkbench();
      selected=provider==="deepinfra_ssh"?sshPanel.config():provider==="deepinfra"?{provider,resolution:$("computeResolution").value,minutes:Number($("computeMinutes").value)}:{provider,gpu:$("computeGPU").value||"auto",profile:provider==="colab"?"workbench":$("computeProfile").value,
        cache:$("computeCache").checked,minutes:Number($("computeMinutes").value),rate:Number($("computeRate").value)};
      if(provider==="colab"){
        acknowledgedJob=failedJob;
        selected.high_ram=selected.gpu==="auto"||selectableRAM(selected.gpu);
        selected.keep=!!web||$("computeKeep").checked;
        if(web)selected.web=web.ref;
        else if(!runtime)selected.fallback=$("computeFallback").checked;
        if(web?.confirm_ram)selected.web_ram_confirmed=true;
      }
      draw();
      checkService();
      if(was!==usesWorkbench()&&typeof refreshComputeCatalog==="function")refreshComputeCatalog();
      if(typeof imControls==="function")imControls();
      window.dispatchEvent(new Event("computechange"));
      dialog.close();
    };
    dialog.showModal();
    controls(false);
  }
  entry.onclick=()=>openCompute();
  dialog.onclose=()=>{
    ++verification;
    stopScanning();
  };
  window.addEventListener("focus",()=>{
    if(dialog.open&&usingWeb()&&!runtime&&!$("webRefresh").disabled)scanWeb();
  });
  function approve(plan,params){
    const c=plan.cloud;
    review.innerHTML='<header><h2 id="reviewTitle">'+tr("确认云端生成","Review cloud render")+'</h2>'+button("reviewCancel","取消","Cancel")+'</header>'+
      '<strong id="reviewGPU"></strong><p id="reviewJob"></p><p id="reviewPrice"></p><p id="reviewColab" hidden></p><p id="reviewCache"></p>'+
      '<section id="reviewCUDA" hidden><h3>'+tr("CUDA 优化","CUDA optimizations")+'</h3><ul></ul></section>'+
      '<h3>'+tr("上传内容","Uploads")+'</h3>'+
      '<div id="reviewFiles"></div><pre translate="no" id="reviewPrompt"></pre><div id="reviewPhotos"></div><p>'+
      (plan.sshTarget?tr("模型由节点下载。完成或取消仅结束任务，不退租，整机可能继续计费。","The node downloads weights. Completion or cancellation ends only the job. Node charges can continue."):
      plan.deepinfra?tr("按托管 API 计费，提交后不可撤回。","Hosted API billing. Submissions cannot be recalled."):
      c.web?tr("将在所选网页环境执行脚本、安装依赖并使用模型缓存。请勿同时运行其他单元格。","Runs scripts and installs dependencies on this runtime, reusing cached weights. Do not run other cells at the same time. ")+webBilling():
      c.keep?tr("完成后清理任务文件并保留环境。空闲和退出应用后仍可能计费，请手动释放。任务时限不限制空闲费用。","Job files are removed after success. Runtime charges may continue while idle or after quitting. Release manually. The job timeout does not cap idle costs."):
      tr("发送渲染脚本及所需参数。模型由云端下载，任务结束后请求释放 GPU。","Sends render code and job settings. The cloud downloads weights and receives a GPU release request after rendering."))+'</p>'+
      '<details id="reviewModels"><summary>'+tr("模型和下载量","Models and downloads")+'</summary><pre translate="no"></pre></details>'+
      '<button type="button" id="reviewApprove" class="generate-btn">'+tr("同意上传并使用付费算力","Upload and use paid compute")+'</button>';
    const sampler=plan.workbench?[plan.sampler,plan.steps?"× "+plan.steps:""].filter(Boolean).join(" "):"Euler × 4";
    $("reviewGPU").textContent=[names[c.provider],c.provider==="colab"?cardLabel(c.gpu):c.gpu,plan.model,sampler].filter(Boolean).join(" · ");
    if(c.provider==="colab")$("reviewGPU").textContent+=(c.web_ram_confirmed?tr(" · 网页已确认，接口 STANDARD"," · User confirmed High-RAM, API STANDARD"):ramLabel(c.gpu))+(c.web?tr(" · 网页 "," · Web ")+c.web.slice(0,10):c.reuse?tr(" · 复用 "," · Reuse ")+c.reuse:c.keep?tr(" · 完成后保留"," · Keep after job"):"");
    if(c.provider==="colab"&&plan.account){
      colabInfo=plan.account;
      $("reviewColab").hidden=false;
      $("reviewColab").textContent=accountLabel(plan.account);
      if(plan.account.assignments&&!c.reuse&&!c.web)$("reviewColab").textContent+=tr("。已有会话可能占用并发名额。"," · Existing sessions may count against your runtime limit.");
      status.colab="✓ "+tr("账号已登录","Signed in")+" · "+$("reviewColab").textContent;
    }
    if(plan.sshTarget)$("reviewGPU").textContent+=" · #"+c.index+" · "+plan.sshTarget;
    $("reviewJob").textContent=(plan.format||plan.width+" × "+plan.height+(plan.seconds?" · "+plan.seconds.toFixed(2)+" s":""))+
      (plan.windows>1?" · "+plan.windows+tr(" 个窗口"," windows"):"")+(plan.seed!=null?" · Seed "+plan.seed:"");
    if(c.provider==="colab"&&smallCard(c.gpu))$("reviewJob").textContent+=" · "+vramWarning;
    if(c.provider==="colab"&&["A100","L4"].includes(c.gpu)&&params.swap_engine==="metal"&&
       params.short_edge>=736&&params.swap_window>73&&plan.seconds*24>73&&!params.face_crop){
      $("reviewJob").textContent+=tr(" · 长窗口可能超出显存。可取消后将换人窗口改为 73 帧，保留完整时长。"," · Long windows may exceed VRAM. Cancel and select 73 frames for shorter windows at full duration.");
    }
    const settings=plan.acceleration?.[tr("zh","en")]||[];
    $("reviewCUDA").hidden=!settings.length;
    for(const text of settings){
      const line=document.createElement("li");
      line.textContent=text;
      $("reviewCUDA").querySelector("ul").append(line);
    }
    $("reviewFiles").textContent=[...(plan.uploads||[]),...(plan.notes||[])].join("\n");
    $("reviewModels").hidden=!plan.weights||!!plan.deepinfra;
    $("reviewModels").querySelector("pre").textContent=(c.keep||c.cache?tr("全量约 ","Full set ≈ "):"≈ ")+plan.download+" GB\n"+Object.entries(plan.weights||{}).map(([key,name])=>{
      const strength=key==="adapter"?plan.loras?.[0]:key.startsWith("extra")?plan.loras?.[1+Number(key.slice(5))]:null;
      return key+" · "+name+(strength==null?"":" × "+strength);
    }).join("\n");
    $("reviewPrice").textContent=tr("超时 ","Timeout ")+c.minutes+" min · "+(c.rate?
      tr("按此时长估算 ","Estimated at this duration ")+(c.rate*c.minutes/60).toFixed(2)+(c.provider==="colab"?" CU":" USD"):tr("按平台实际用量计费","Provider usage charges apply"));
    if(c.backups?.length){
      $("reviewPrice").textContent+=tr("。接受以下分配顺序（最低 L4，费率以实际显卡为准）"," · Approved order (minimum L4, actual GPU rates apply) ")+[c.gpu,...c.backups].join(" → ");
      $("reviewApprove").textContent=tr("同意按此顺序申请并上传","Accept this order and upload");
      if(c.backups.includes("L4"))$("reviewPrice").textContent+=" · "+vramWarning;
    }
    if(plan.sshTarget&&c.rate)$("reviewPrice").textContent+=tr(" · 按整机 $"," · Node $")+c.rate.toFixed(2)+"/h";
    $("reviewCache").textContent=c.web&&c.cache?tr("使用网页已挂载的 Google Drive。","Use Google Drive already mounted in the browser."):c.cache?cacheText(c.provider):c.keep?
      tr("复用环境内已校验的权重，仅下载缺失或损坏的模型。","Reuse verified weights on this runtime. Download only missing or damaged weights."):
      tr("仅本次运行使用模型缓存","Temporary model cache");
    $("reviewCache").hidden=!!plan.deepinfra;
    $("reviewPrompt").textContent=[plan.prompt,plan.negative].filter(Boolean).join("\n− ");
    $("reviewPrompt").hidden=!$("reviewPrompt").textContent;
    for (const key of plan.photos){
      const id=plan.workbench?key:key==="first"?params.image_path:key==="last"?params.last_image_path:params.refs.images[Number(key.slice(3))];
      const image=new Image();
      image.src=API+"/api/asset/"+encodeURIComponent(id);
      image.alt=key;
      $("reviewPhotos").append(image);
    }
    return new Promise(resolve=>{
      review.returnValue="";
      review.onclose=()=>resolve(review.returnValue==="yes");
      $("reviewCancel").onclick=()=>review.close("no");
      $("reviewApprove").onclick=()=>review.close("yes");
      review.showModal();
      $("reviewCancel").focus();
    });
  }
  let reviewing=false;
  async function submit(body){
    if(selected.provider==="local" || (!usesWorkbench()&&["image","metal_scale","viggle_2x"].includes(body.params.mode)))return api("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(reviewing)throw Error(tr("请先完成当前确认","Finish the open review first"));
    reviewing=true;
    try{
      if(selected.provider==="colab"&&!selected.web&&!runtime){
        if(needsRecovery()){
          await openCompute(true);
          throw Error(tr("上次直接申请失败。请先核对网页会话，再应用设置并生成。","Previous allocation failed. Check your web runtime, apply settings and submit again."));
        }
        // Do not claim another notebook or pay for a second session by accident.
        // Bind only after explicit user selection and the regular job review.
        const live=await post("web",{}).catch(()=>null);
        const cards=live?.runtimes?.filter(c=>c.compatible)||[];
        if(cards.length&&window.confirm(tr("已发现网页 GPU ","Found active web GPU ")+cards.map(c=>c.gpu).join(" / ")+
          tr("。要先选择已有环境，避免重复申请吗？取消则继续查看新建申请确认单。"," · Choose an existing runtime? Cancel to review a new allocation."))){
          await openCompute(true);
          throw Error(tr("选择网页环境并应用后，请重新点击生成。未申请 GPU。","Apply the web runtime and submit again. No GPU was requested."));
        }
      }
      const plan=await post("prepare",{...body,cloud:selected});
      if(!await approve(plan,body.params)){
        await post("discard",{ticket:plan.ticket});
        throw Error(tr("已取消云端生成","Cloud render cancelled"));
      }
      return await post("confirm",{ticket:plan.ticket});
    }finally{reviewing=false}
  }
  return {submit,usesWorkbench,engine,syncRuntime,provider:()=>selected.provider,active:()=>selected.provider!=="local"};
})();

window.stargateCompute=videoCloud;
