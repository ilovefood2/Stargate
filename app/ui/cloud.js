// Video compute and image compute are independent, session-only selections. Neither restores or rents a cloud node automatically.
const videoCloud = (() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const names={local:"Mac",colab:"Colab",runpod:"RunPod",modal:"Modal",deepinfra:"DeepInfra",deepinfra_ssh:"DeepInfra SSH",hyperstack:"Hyperstack SSH"};
  const isSSH=provider=>["deepinfra_ssh","hyperstack"].includes(provider);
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
  Object.assign(studioEnglish,{"计算资源":"Compute","提交前需确认上传和费用":"Confirm uploads and costs before submission",
    "云端生成 · 提交前确认提示词和图片":"Cloud render · review prompt and images before submitting",
    "未确认 GPU 已释放，请检查云平台控制台":"GPU release unconfirmed. Check your provider console."});
  const initialText=footer?.textContent;
  const defaults=provider=>({provider,gpu:"auto",profile:"auto",cache:false,minutes:45,rate:0});
  const clone=c=>JSON.parse(JSON.stringify(c));
  let selected=defaults("local");
  // A regular image mode remembers its own selected provider in this window.
  // Copy a verified video configuration only following explicit image selection.
  // Do not persist node IDs, cloud selections, or credentials across launches.
  const imageProviders=["local","hyperstack","colab","deepinfra_ssh","runpod","modal","deepinfra"];
  const imageConfigs=new Map(),sheetConfigs=new Map(),ideogramConfigs=new Map();
  const imageMap=(sheet,model)=>model==="ideogram"?ideogramConfigs:sheet?sheetConfigs:imageConfigs;
  const allowedImage=(provider,sheet,model)=>imageProviders.includes(provider)&&
    (!sheet||["local","hyperstack"].includes(provider))&&
    (model!=="ideogram"||["local","hyperstack","deepinfra_ssh"].includes(provider))&&
    (!["h3","moss"].includes(model)||provider!=="deepinfra");
  let editing=null,opening=false;
  const dialogConfig=()=>editing?.config||selected;
  const imageConfig=(provider,sheet=false,model=null)=>{
    const configs=imageMap(sheet,model);
    return provider==="local"?defaults("local"):configs.has(provider)?clone(configs.get(provider)):null;
  };
  function chooseImage(provider,sheet=false,model=null){
    if(!allowedImage(provider,sheet,model))return null;
    const configs=imageMap(sheet,model);
    if(provider!=="local"&&!configs.has(provider)){
      const source=(sheet||model==="ideogram")&&imageConfigs.get(provider)||selected.provider===provider&&selected;
      if(source){
        const inherited=clone(source);
        if(model==="ideogram"&&inherited.tela)inherited.tela.licensed="no";
        configs.set(provider,inherited);
      }
    }
    return imageConfig(provider,sheet,model);
  }
  let details,sshPanel,colabInfo=null,verification=0;
  let runtime=null,colabBusy=false,releasing=false,failedRelease=null;
  let failedJob=null,acknowledgedJob=null;
  const needsRecovery=(config=selected)=>!runtime&&config.provider==="colab"&&!config.web&&failedJob&&failedJob!==acknowledgedJob;
  const runtimeBar=document.createElement("button");
  runtimeBar.type="button";
  runtimeBar.id="colabIndicator";
  runtimeBar.hidden=true;
  runtimeBar.onclick=()=>entry.click();
  entry.before(runtimeBar);
  function showRuntimeBar(){
    runtimeBar.hidden=!runtime&&!needsRecovery();
    if(needsRecovery())runtimeBar.textContent=tr("Colab 申请失败 · 选择其他连接方式 ›","Colab allocation failed · Choose another connection ›");
  }
  function syncRuntime(info){
    const previous=runtime?.name;
    runtime=info.colab_runtime||null;
    colabBusy=!!info.colab_busy;
    if(runtime?.public_api!==true||runtime.name!==failedRelease)failedRelease=null;
    if("colab_failed" in info)failedJob=info.colab_failed;
    showRuntimeBar();
    const box=$("colabSession");
    if(box){
      box.hidden=!runtime;
      $("colabForget").hidden=!failedRelease||releasing||colabBusy;
      if(previous!==runtime?.name)$("colabReleaseInfo").textContent="";
    }
    if(runtime){
      const warning=runtime.state==="check"||runtime.state==="busy"&&!colabBusy;
      const recovery=runtime.public_api===true&&!colabBusy;
      const label=recovery?tr("Colab · 公共 API 恢复记录","Colab · Public API recovery record"):
        runtime.error||("Colab · "+runtime.gpu+" · "+(warning?tr("待核对","Check status"):
          colabBusy?tr("任务中","In use"):tr("已保留","Retained")));
      runtimeBar.textContent=label+tr(" · 可能计费 ›"," · May be billed ›");
      if(box){
        $("colabSessionName").textContent=label+(runtime.name?" · "+runtime.name:"");
        $("colabSessionNote").textContent=colabBusy?
          tr("有任务运行或排队，完成后可手动释放。","Release after all Colab jobs finish."):
          recovery?tr("尚未确认公共 API 环境已释放。请先尝试手动释放，并在 Colab「管理会话」中核对，避免继续计费。",
            "Public API release is unconfirmed. Try releasing the runtime and check Manage sessions in Colab to avoid further charges."):
          tr("空闲或退出应用后仍可能计费。释放后可更换 GPU、云盘设置或关闭保留。","Charges may continue while idle or after quitting. Release to change GPU, Drive or retention.");
        $("colabRelease").disabled=releasing||colabBusy||!runtime.name;
      }
    }
    if(box&&dialog.open&&previous!==runtime?.name&&$("computeProvider").value==="colab")controls(false);
  }
  async function releaseRuntime(localOnly=false){
    const name=runtime?.name;
    const output=$("colabReleaseInfo"),isPublic=runtime?.public_api===true;
    const current=()=>dialog.open&&output===$("colabReleaseInfo")&&runtime?.name===name&&
      (runtime.public_api===true)===isPublic;
    if(!name||releasing||colabBusy||!current()||localOnly&&(!isPublic||failedRelease!==name))return;
    const prompt=localOnly?
      tr("已在 Colab「管理会话」中手动核对并确认环境 ","Have you manually checked Manage sessions in Colab and confirmed runtime ")+name+
      tr(" 已终止或不存在？此操作只清除本机恢复记录，不会停止远程环境。仍在运行的环境可能继续计费。",
        " is terminated or absent? This clears only the local recovery record. It does not stop a remote runtime. Active runtimes may still incur charges."):
      tr("释放 Colab 环境 ","Release Colab runtime ")+name+tr("？临时模型缓存将丢失，Google Drive 文件会保留。","? Temporary weights will be lost. Google Drive files will remain.");
    if(!window.confirm(prompt)||!current()||colabBusy)return;
    releasing=true;
    failedRelease=null;
    $("colabForget").hidden=true;
    $("colabRelease").disabled=true;
    output.textContent=localOnly?tr("正在清除本机记录…","Clearing local record…"):tr("正在核对并释放…","Verifying and releasing…");
    try{
      const result=localOnly?await post("forget-public",{name,confirmed:true}):await post("release",{name});
      if(!current())return;
      if(!result.ok)throw Error(localOnly?tr("未能清除本机记录。","Could not clear the local record."):tr("未确认释放，请检查 Colab。","Release unconfirmed. Check Colab."));
      releasing=false;
      ++verification;
      delete status.colab;
      colabInfo=null;
      $("computeBalance").disabled=false;
      if(localOnly)acknowledgedJob=failedJob;
      syncRuntime({colab_runtime:null});
      output.textContent=localOnly?
        tr("已清除本机恢复记录。未停止远程环境，仍可能计费。","Local recovery record cleared. No remote stop was requested. Charges may continue."):result.absent?
        tr("当前账号未找到该环境，已清除本机记录。","Runtime absent from this account. Local record cleared."):
        tr("已确认释放 ","Release confirmed for ")+name;
    }catch(e){
      if(!current())return;
      output.textContent=e.message;
      if(isPublic){
        failedRelease=name;
        // Health can report this release operation itself as busy.
        $("colabForget").hidden=colabBusy;
      }
    }finally{
      releasing=false;
      $("colabRelease").disabled=colabBusy||!runtime?.name;
    }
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
    const seq=++scanId,select=$("webTargets"),prior=select.value||dialogConfig().web;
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
  const usingPublic=()=>!runtime&&$("computeProvider").value==="colab"&&$("computePublic").checked;
  const publicBilling=()=>tr("每个任务最多申请一次所选 GPU，不换卡，不挂载云盘。回传后自动请求释放。若取消、超时或释放未确认，请在 Colab 检查会话，避免继续计费。",
    "One GPU request at most per job. No fallback or Drive. Release is requested automatically after transfer. Check Colab sessions after cancellation, timeout or unconfirmed release to avoid further charges.");
  let checkedProject=null,projectCheckId=0;
  const publicReady=()=>usingPublic()&&checkedProject?.project===$("publicProject").value&&checkedProject.cards.includes($("computeGPU").value);
  function resetProject(){
    ++projectCheckId;
    checkedProject=null;
    const project=$("publicProject").value;
    const valid=/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(project);
    $("publicCheck").disabled=!valid||!details.installed.colab||!usingPublic();
    $("publicStatus").classList.remove("ready");
    $("publicStatus").textContent=project&&!valid?
      tr("项目 ID 需为 6–30 位小写字母、数字或连字符，以字母开头，末尾不能是连字符。","Enter a 6–30 character project ID using lowercase letters, digits and hyphens. Start with a letter and end with a letter or digit."):
      tr("只查询可用规格和活动会话，不申请 GPU。","Checks eligibility and sessions without requesting a GPU.");
  }
  async function checkProject(){
    resetProject();
    if($("publicCheck").disabled)return;
    const project=$("publicProject").value,seq=projectCheckId;
    const current=()=>seq===projectCheckId&&dialog.open&&usingPublic()&&project===$("publicProject").value;
    const output=$("publicStatus");
    $("publicCheck").disabled=true;
    output.textContent=tr("正在检查公共 API…","Checking the public API…");
    colabGpus();
    try{
      const data=await post("public-check",{project});
      if(!current())return;
      if(!data.connected)throw Error(tr("请先在终端登录 Colab。","Sign in to Colab in Terminal first."));
      if(data.assignments!==0||data.active?.length)throw Error(tr("请先在 Colab 核对并结束已有会话，或改用网页连接。","Check and end existing sessions in Colab or use Web instead."));
      const eligible=Array.isArray(data.eligible)?data.eligible:[];
      const cards=details.gpus.colab.filter(gpu=>["A100","H100","G4","L4"].includes(gpu)&&eligible.includes(gpu));
      if(!cards.length)throw Error(tr("当前没有符合条件的显卡。A100 需要 High-RAM，最低卡型为 L4。","No eligible GPUs. A100 requires High-RAM and L4 is the minimum."));
      checkedProject={project,cards};
      output.classList.add("ready");
      output.textContent=tr("✓ 项目可用。请选择一张显卡，实际分配以提交结果为准。","✓ Project verified. Choose one GPU. Availability is checked at allocation.");
    }catch(e){if(current())output.textContent=e.message}
    finally{
      if(current()){
        $("publicCheck").disabled=false;
        colabGpus();
      }
    }
  }
  function colabGpus(choice){
    const gpu=$("computeGPU"),allowed=colabInfo?.eligible,blocked=colabInfo?.denied||[];
    const web=usingWeb(),target=webCard(),publicApi=usingPublic();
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
    if(publicApi){
      const placeholder=new Option(checkedProject?tr("请选择显卡","Select a GPU"):tr("请先检查项目","Check the project first"),"");
      placeholder.disabled=true;
      const eligible=checkedProject?.cards||[];
      gpu.replaceChildren(placeholder,...eligible.map(id=>new Option(cardLabel(id)+ramLabel(id),id)));
      gpu.value=eligible.includes(choice)?choice:"";
      gpu.disabled=!checkedProject;
    }else{
      gpu.replaceChildren(...rows,automatic);
      gpu.value=web?(target?.gpu||""):runtime?.gpu||(choice==="auto"||cards.includes(choice)?choice:preferred);
      gpu.disabled=web||!!runtime;
    }
    function sync(){
      const denied=!publicApi&&!web&&!!gpu.selectedOptions[0]?.disabled;
      $("computeApply").disabled=runtime?.public_api===true||!details.installed.colab||denied||(web&&(!target||webReady!==target.ref))||(publicApi&&!publicReady());
      $("computeEligibility").textContent=denied?tr("所选显卡不可申请，请重新选择。","Choose an eligible GPU."):"";
      $("computeEligibility").hidden=!denied;
      const card=gpu.value==="auto"?auto:gpu.value;
      $("colabHighRAM").hidden=!selectableRAM(card)||!!target?.confirm_ram;
      $("colabRAMInfo").textContent=target?.confirm_ram?
        tr("接口将这台 A100 标为 STANDARD。若网页已勾选 High-RAM，点击应用时确认即可使用原环境。","The API reports STANDARD. If High-RAM is checked in Colab, confirm it when applying to use this A100."):
        (web&&!target)||(publicApi&&!card)?"":!card?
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
      resetProject();
      colabGpus($("computeGPU").value);
    }
    $("computeBalance").disabled=false;
    showAccount();
  }
  const usesWorkbench=(config=selected)=>!!config.tela||isSSH(config.provider)||["colab","deepinfra"].includes(config.provider)||config.profile==="workbench";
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
        // The legacy usage endpoint can fail even when the project's public API works.
        if(name==="colab"&&$("computeProvider").value==="colab"&&!usingPublic()){
          if(!colabInfo)clearWebAccount();
          colabGpus($("computeGPU").value);
        }
        showAccount();
      }
    }
  }
  const button=(id,zh,en)=>'<button type="button" class="text-btn" id="'+id+'">'+tr(zh,en)+'</button>';
  const cacheText=provider=>provider==="hyperstack"?tr("标准 CUDA 将新权重、独立环境和任务临时文件保存在已验证的临时盘；可只读复用系统盘已校验权重。休眠或退租可能清空临时盘。","Standard CUDA stores new weights, isolated environments and job scratch on the verified scratch disk. Verified legacy weights can be reused read-only. Hibernation or release may clear scratch storage."):isSSH(provider)?tr("节点用户目录会保留已校验权重和独立 Python 环境。任务素材与成片使用临时目录。","Keep verified weights and isolated Python environments in the node home. Job files use temporary storage."):({
    colab:tr("挂载 Google Drive，运行时可访问该账号的云盘。模型写入 MyDrive/Stargate-H3。","Mount Google Drive. The runtime can access your Drive. Models go in MyDrive/Stargate-H3."),
    modal:tr("将创建或复用 Modal 卷 stargate-h3-cache，存储可能持续计费。","Create or reuse Modal volume stargate-h3-cache. Storage charges may continue."),
    runpod:tr("将创建或复用 120 GB 网络卷 stargate-h3-cache，释放 GPU 后卷仍计费。","Create or reuse a 120 GB network volume, stargate-h3-cache. Storage is billed after GPU release.")
  })[provider];
  const engine=(config=selected)=>config.tela?"tela 0.6.3 · "+config.gpu:({colab:"Colab · CUDA",deepinfra_ssh:"DeepInfra SSH · CUDA",hyperstack:"Hyperstack · CUDA",deepinfra:"DeepInfra · API",modal:"Modal · CUDA",runpod:"RunPod · CUDA"})[config.provider]||tr("Apple Silicon · 本地推理","Apple Silicon · Local");
  function draw(){
    const c=selected;
    showRuntimeBar();
    if($("computeEngine"))$("computeEngine").textContent=engine();
    entry.classList.toggle("remote",c.provider!=="local");
    $("computeValue").textContent=c.provider==="local"?"Mac · Metal / MPS":names[c.provider]+" · "+(c.provider==="deepinfra"?"API":c.gpu==="auto"?(c.provider==="colab"?tr("自动","Auto"):"H100"):c.gpu)+(isSSH(c.provider)?" #"+c.index:c.web?tr(" · 网页"," · Web"):c.provider==="colab"?ramLabel(c.gpu):"");
    if(c.tela)$("computeValue").textContent+=" · tela";
    if(c.public_project)$("computeValue").textContent+=tr(" · 公共 API"," · Public API");
    if(footer)footer.textContent=c.provider==="local"?initialText:c.web?webBilling():"提交前需确认上传和费用";
  }
  function controls(reset){
    const name=$("computeProvider").value,config=dialogConfig();
    stopScanning();
    if(reset){
      $("computePublic").checked=false;
      $("computeWeb").checked=name==="colab"&&!runtime;
      webCards=[];
      $("webTargets").replaceChildren();
      const timeout=$("computeMinutes");
      timeout.value=name===config.provider?config.minutes:name==="colab"?timeout.max:45;
    }
    resetProject();
    const local=name==="local",recovering=name==="colab"&&runtime?.public_api===true;
    $("cloudControls").hidden=local||recovering;
    $("computeLocal").hidden=!local;
    $("computeWeb").disabled=!!runtime;
    $("computePublic").disabled=!!runtime;
    $("computeApply").disabled=recovering||!local&&!details.installed[name];
    $("computeFallback").disabled=false;
    $("computeWorkflow").hidden=false;
    if(local||recovering)return;
    const apiMode=name==="deepinfra",colab=name==="colab",host=window.webkit?.messageHandlers?.folders;
    const ssh=isSSH(name);
    $("sshPanel").hidden=!ssh;
    $("computeAccountBox").hidden=ssh;
    $("colabRAM").hidden=!colab;
    $("webPicker").hidden=!colab;
    const web=usingWeb(),publicApi=usingPublic();
    $("computeDirect").checked=!web&&!publicApi;
    $("directInfo").hidden=web||publicApi||!!runtime;
    $("publicPanel").hidden=!publicApi;
    $("webOpen").disabled=!!runtime||!details.installed.colab;
    $("webRefresh").disabled=!details.installed.colab;
    $("computeBalance").textContent=colab?tr("验证账号","Check account"):tr("验证连接","Verify connection");
    $("webPanel").hidden=!web;
    $("managedKeep").hidden=web||publicApi;
    $("fallbackBox").hidden=web||publicApi||!!runtime;
    $("computeFallback").checked=!publicApi&&(config.fallback??true);
    $("computeGPU").disabled=false;
    $("computeCache").disabled=publicApi||colab&&!!runtime;
    $("computeKeep").disabled=publicApi||!!runtime;
    $("computeKeep").checked=colab&&!publicApi&&(!!runtime||!!config.keep);
    $("computeCacheLabel").textContent=colab?tr("用 Google Drive 跨环境缓存模型","Cache weights on Google Drive across runtimes"):tr("跨任务保留模型缓存","Keep model weights between jobs");
    $("computeGPU").parentElement.hidden=apiMode||web;
    $("computeProfile").parentElement.hidden=editing?.imageScope||apiMode||colab||ssh;
    $("computeResolution").parentElement.hidden=!apiMode;
    $("computeRate").parentElement.hidden=apiMode;
    $("computeCache").parentElement.hidden=apiMode||publicApi;
    $("computeWorkflow").textContent=name==="hyperstack"?
      tr("每个任务使用一张显卡。默认使用标准 CUDA。A100、H100 和 H200 的原生 tela 需单独开启实验编译。","Each job uses one GPU. Standard CUDA is the default. Native tela on A100, H100 and H200 requires the experimental build."):
      ssh?
      tr("连接已分配的节点，沿用工作台模型、LoRA 和 CUDA 优化。公钥登记后仍需取得节点地址。","Use workbench models, LoRAs and CUDA on an existing node. A registered key still needs a node address."):
      apiMode?
      tr("托管 API · Wan 3.0 视频、Qwen Image 3.0 Pro 图片、LTX 放大。无法加载本地 H3 模型或换人流程。","Hosted API · Wan 3.0 video, Qwen Image 3.0 Pro, LTX Upscale. H3 weights and swaps are unavailable."):
      colab?tr("Colab 下载并校验权重。视频沿用偏好设置中的加速模式，图片量化由 CUDA 执行。跟踪、合成和导出留在 Mac。","Colab verifies downloaded weights and applies video preferences and CUDA image quantization. Tracking, compositing and export stay on Mac."):
      tr("仅视频和图片参考生成 · Euler 4 步，最长 15 秒。图片工作台和超分在本机运行。","Video and photo references · 4 Euler steps, up to 15s. Images and upscaling stay local.");
    $("computeBilling").textContent=publicApi?publicBilling():web?webBilling():ssh?
      tr("停止、超时或完成只结束渲染。节点仍在租用，空闲时间也可能计费。","Stopping, timing out or completing a job does not end the rental. Idle time may be billed."):
      apiMode?
      tr("按模型实际用量计费。停止或超时无法撤回已发送的请求，平台仍可能收费。","Billed per model. Stopping or timing out cannot recall a submitted request. Charges may still apply."):
      tr("计时含加载和传输。超时请求释放 GPU，费用以平台为准。","Includes setup and transfer. Timeout requests GPU release. Provider charges apply.");
    const gpu=$("computeGPU");
    gpu.onchange=null;
    $("computeEligibility").hidden=true;
    if(colab)colabGpus(reset||config.provider!=="colab"?defaultColab():config.gpu);
    else{
      gpu.replaceChildren(new Option(tr("自动 · H100","Auto · H100"),"auto"),
        ...(details.gpus[name]||[]).map(id=>new Option(id,id)));
      gpu.value=reset?"auto":config.gpu;
    }
    if(reset){
      $("computeRate").value="";
      $("computeCache").checked=false;
      $("computeProfile").value="auto";
    }
    if(colab&&runtime?.name)$("computeCache").checked=runtime.cache;
    $("computeUnit").textContent=ssh?tr("整机 USD/h","node USD/h"):name==="colab"?"CU/h":"USD/h";
    if(ssh)sshPanel.show(reset);
    window.stargateTela?.mount(editing?.sheetScope?"local":name,details,config,tr,reset);
    if(ssh)sshPanel.syncEngine();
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
    $("computeCommand").hidden=ssh||apiMode||!!host;
    const [client,action]=ssh?["",""]:{deepinfra:["",""],colab:["colab","usage"],runpod:["rp","login"],modal:["modal","setup"]}[name];
    $("computeCommand").value="'"+(details.tools+"/"+client).replaceAll("'","'\\''")+"' "+action;
    $("computeCacheInfo").textContent=web?tr("请先在网页挂载 Drive。Stargate 不会为网页环境自动挂载。","Mount Drive in the browser first. Stargate will not mount it for web runtimes."):cacheText(name);
    $("computeCacheInfo").hidden=apiMode||publicApi||!$("computeCache").checked;
    $("computeCache").onchange=()=>{$("computeCacheInfo").hidden=!$("computeCache").checked};
    showAccount();
    if(web)scanWeb();
  }
  async function openCompute(preferWeb=false,imageProvider=null,sheetScope=false,imageModel=null,standardHyperstack=false){
    if(dialog.open||opening)return;
    const imageScope=imageProvider!==null;
    if(imageScope&&!allowedImage(imageProvider,sheetScope,imageModel))return;
    opening=true;
    try{ details=await api("/api/cloud"); } catch(e){toast(e.message,"error");return}
    finally{opening=false}
    let config=imageScope?imageConfig(imageProvider,sheetScope,imageModel)||{...defaults(imageProvider),profile:"workbench",cache:sheetScope}:selected;
    if(imageScope&&imageModel==="moss"){
      config={...config,profile:"workbench"};delete config.tela;
    }
    if(standardHyperstack){
      // Suggest an editable platform only. Apply still requires the SSH selection
      // and the normal review. Never submit or enable a rental from a model click.
      config={...(selected.provider==="hyperstack"?selected:defaults("hyperstack")),profile:"workbench"};
      delete config.tela;
    }
    if(imageScope&&imageModel==="ideogram"&&imageProvider!=="local"){
      // This is a proposed dialog config, not a selected or paid task.
      // Do not inherit native H3-only options or pre-approve the gated license.
      config={...config,profile:"workbench",cache:true,tela:config.tela?.image==="ideogram"?
        {...config.tela,licensed:"no",size:"canvas"}:{image:"ideogram",size:"canvas",licensed:"no"}};
    }
    editing={imageScope,sheetScope,imageModel,config};
    dialog.innerHTML='<header><h2 id="computeTitle">'+(imageScope?tr("图片运行环境","Image runtime"):tr("计算资源","Compute"))+'</h2>'+button("computeClose","取消","Cancel")+'</header>'+
      '<section id="colabSession" class="sgComputeBox" hidden><strong id="colabSessionName" translate="no"></strong><p id="colabSessionNote"></p>'+button("colabRelease","手动释放环境","Release runtime")+button("colabForget","仅清除本机记录…","Clear local record only…")+'</section>'+
      '<output role="status" id="colabReleaseInfo"></output>'+
      '<label>'+tr("计算平台","Compute provider")+'<select class="select" id="computeProvider"><option value="local">'+tr("本地 Mac","Local Mac")+'</option><option value="colab">Google Colab</option><option value="runpod">RunPod</option><option value="modal">Modal</option><option value="hyperstack">Hyperstack · SSH GPU</option><option value="deepinfra_ssh">DeepInfra · SSH GPU</option><option value="deepinfra">DeepInfra · API</option></select></label>'+
      '<p id="computeLocal">'+tr("使用当前工作台的模型和参数。每次启动默认在 Mac 生成。","Use the models and settings on this Mac. Each launch starts in local mode.")+'</p>'+
      '<div id="cloudControls"><section id="sshPanel" hidden></section>'+
      '<section id="webPicker" hidden><div class="sgComputeRow" id="colabRoutes"><label class="sgComputeCheck"><input type="radio" name="colabRoute" id="computeWeb">'+tr("网页连接（推荐）","Web (recommended)")+'</label>'+
      '<label class="sgComputeCheck"><input type="radio" name="colabRoute" id="computePublic">'+tr("公共 API（异步）","Public API (async)")+'</label>'+
      '<label class="sgComputeCheck"><input type="radio" name="colabRoute" id="computeDirect">'+tr("CLI 直接申请","CLI")+'</label></div>'+
      '<p id="directInfo">'+tr("直接申请遇到 HTTP 503 时，可选择「公共 API」异步申请，或用「网页连接」复用已有 GPU。","If CLI requests return HTTP 503, try the public API or use Web to connect to an existing GPU.")+'</p>'+
      '<div id="publicPanel" class="sgComputeBox" hidden><p>'+tr("在你的 Google Cloud 项目中启用 Colab API。沿用终端登录的账号，须有该项目的服务使用权限。只填项目 ID，请勿输入 API 密钥。","Enable the Colab API in your Google Cloud project. The account signed in via Terminal needs Service Usage Consumer access. Enter only a project ID. Do not enter an API key.")+'</p>'+
      button("publicSetup","打开 Google Cloud 控制台","Open Google Cloud Console")+
      '<div class="sgComputeRow"><label>'+tr("配额项目 ID","Quota project ID")+'<input id="publicProject" class="select" type="text" autocomplete="off" spellcheck="false" autocapitalize="none" placeholder="my-colab-project" translate="no"></label>'+button("publicCheck","检查项目","Check project")+'</div>'+
      '<output id="publicStatus" role="status"></output></div>'+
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
      '<section id="telaPanel" class="sgComputeBox" hidden></section><p id="computeEligibility" role="status" hidden></p><p id="computeWorkflow"></p>'+
      '<div class="sgComputeRow"><label>'+tr("超时（分钟）","Timeout (min)")+'<input id="computeMinutes" type="number" min="5" max="120" class="select" required></label>'+
      '<label>'+tr("估算费率 · ","Estimate · ")+'<span id="computeUnit"></span><input class="select" id="computeRate" type="number" min="0" max="10000" step="any" placeholder="'+tr("选填","Optional")+'"></label></div>'+
      '<p id="computeBilling"></p>'+
      '<label class="sgComputeCheck"><input type="checkbox" id="computeCache"><span id="computeCacheLabel"></span></label>'+
      '<p id="computeCacheInfo"></p><div class="sgComputeBox" id="computeAccountBox"><p id="computeNote"></p>'+
      '<textarea readonly id="computeCommand" rows="2" translate="no" aria-label="Terminal"></textarea>'+
      button("computeLogin","打开终端登录","Sign in via Terminal")+button("computeBalance","验证连接","Verify connection")+button("computeSwitch","切换账号","Switch account")+'<output id="computeAccount"></output></div></div>'+
      '<button class="generate-btn" id="computeApply">'+(imageScope?tr("应用到图片工作台","Apply to image workspace"):tr("应用到本次工作台","Apply for this session"))+'</button>';
    failedRelease=null;
    syncRuntime(details);
    $("colabRelease").onclick=()=>releaseRuntime();
    $("colabForget").onclick=()=>releaseRuntime(true);
    sshPanel=sshGPUControls($("sshPanel"),details,config,tr,post);
    if(imageScope){
      for(const opt of Array.from($("computeProvider").options)){
        if(!allowedImage(opt.value,sheetScope,imageModel))opt.remove();
      }
    }
    $("computeProvider").value=config.provider;
    webCards=[];
    $("computePublic").checked=!!config.public_project;
    $("computeWeb").checked=!!config.web||preferWeb||!!needsRecovery(config);
    $("computeWeb").onchange=$("computePublic").onchange=$("computeDirect").onchange=()=>controls(false);
    $("publicProject").value=config.public_project||"";
    $("publicProject").oninput=()=>{
      resetProject();
      if(usingPublic())colabGpus();
    };
    $("publicSetup").hidden=!window.webkit?.messageHandlers?.folders;
    $("publicSetup").onclick=()=>window.webkit.messageHandlers.folders.postMessage("colabAPI");
    $("publicCheck").onclick=checkProject;
    $("webRefresh").onclick=()=>scanWeb();
    $("webOpen").hidden=!window.webkit?.messageHandlers?.folders;
    $("webOpen").onclick=()=>{
      if(!usingWeb())return;
      watchUntil=Date.now()+300000;
      window.webkit.messageHandlers.folders.postMessage("colabWeb");
      if(!$("webRefresh").disabled)scanWeb();
    };
    $("webTargets").onchange=()=>scanWeb(false);
    $("computeMinutes").value=config.minutes;
    $("computeRate").value=config.rate||"";
    $("computeCache").checked=config.cache;
    $("computeProfile").value=config.profile==="workbench"?"auto":config.profile;
    $("computeCommand").onclick=e=>e.target.select();
    $("computeResolution").value=config.resolution||"720P";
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
      if(provider==="colab"&&runtime?.public_api===true)return;
      if(provider!=="local"&&(!details.installed[provider]||!$("computeMinutes").reportValidity()||!$("computeRate").reportValidity()))return;
      const web=webCard(),publicApi=usingPublic();
      if(usingWeb()&&(!web||web.ref!==webReady))return;
      if(publicApi&&!publicReady())return;
      if(web?.confirm_ram&&!window.confirm(tr("Colab 接口报告 STANDARD，无法独立验证 High-RAM。已在网页确认这台 A100 的 High-RAM 开关开启，并继续使用该环境？","The API reports STANDARD. Have you confirmed High-RAM is checked in Colab and want to use this A100?")))return;
      const native=!sheetScope&&details.tela_gpus?.[provider]&&window.stargateTela?.read();
      if(imageScope&&provider!=="local"){
        if(imageModel==="moss"&&native){
          $("computeAccount").textContent=tr("MOSS-Image 使用标准 CUDA，请关闭原生 tela。","MOSS-Image needs standard CUDA. Turn native tela off.");
          return;
        }
        const expected=imageModel==="ideogram"?"ideogram":imageModel==="h3"?"h3":null;
        const incompatible=imageModel==="ideogram"?(!native||native.image!=="ideogram"||native.licensed!=="yes"||!$("computeCache").checked):
          !!native&&(!expected||native.image!==expected);
        if(incompatible){
          $("computeEligibility").hidden=false;
          $("computeEligibility").textContent=imageModel==="ideogram"?
            tr("Ideogram 需启用原生 tela、Ideogram 模型、缓存，并确认官方许可及远端预置权重。","Ideogram requires native tela, the Ideogram model, caching and confirmation of the official license and preloaded remote weights."):
            tr("所选图片模型与 tela 不一致。请使用标准 CUDA 或选择对应的原生模型。","The selected image model does not match tela. Use standard CUDA or the matching native model.");
          return;
        }
      }
      let sshChoice;
      try{sshChoice=isSSH(provider)?sshPanel.config():null;}
      catch(e){$("computeEligibility").hidden=false;$("computeEligibility").textContent=e.message;return}
      const targetGPU=sshChoice?.gpu||$("computeGPU").value;
      const hopper=["H100","H200"].includes(targetGPU);
      if(native&&((native.sm90==="build")!==hopper)){
        $("computeEligibility").hidden=false;
        $("computeEligibility").textContent=tr("H100 / H200 需开启 SM90 实验编译和自检，其他显卡请关闭此选项。","Enable SM90 build and tests only for H100 / H200.");
        return;
      }
      if(native?.warm==="90"&&(!hopper||!sshChoice?.cache||native.checkpoint!=="0")){
        $("computeEligibility").hidden=false;
        $("computeEligibility").textContent=tr("显存驻留需 H100 / H200、跨任务模型缓存，并关闭断点。","Warm reuse needs H100 / H200 with model caching on and checkpoints off.");
        return;
      }
      if(native&&hopper&&native.model==="nvfp4"){
        $("computeEligibility").hidden=false;
        $("computeEligibility").textContent=tr("H100 / H200 不支持 NVFP4，请使用 INT8 或 W4A8。","H100 / H200 require INT8 or W4A8 instead of NVFP4.");
        return;
      }
      if(native&&((native.sm80==="build")!==(targetGPU==="A100"))){
        $("computeEligibility").hidden=false;
        $("computeEligibility").textContent=tr("A100 需要开启实验编译和自检，其他显卡请关闭此选项。","Enable the experimental build only for A100. Disable it for other GPUs.");
        return;
      }
      if(native&&!details.tela_gpus[provider].includes(sshChoice?.gpu||$("computeGPU").value)){
        $("computeEligibility").hidden=false;
        $("computeEligibility").textContent=tr("原生 tela 请选择 ","Native tela requires ")+details.tela_gpus[provider].join(" / ");
        return;
      }
      const was=usesWorkbench();
      const next=sshChoice?sshChoice:provider==="deepinfra"?{provider,resolution:$("computeResolution").value,minutes:Number($("computeMinutes").value)}:{provider,gpu:$("computeGPU").value||"auto",profile:provider==="colab"?"workbench":$("computeProfile").value,
        cache:$("computeCache").checked,minutes:Number($("computeMinutes").value),rate:Number($("computeRate").value)};
      if(provider==="colab"){
        acknowledgedJob=failedJob;
        next.high_ram=next.gpu==="auto"||selectableRAM(next.gpu);
        next.keep=!!web||$("computeKeep").checked;
        if(publicApi){
          next.public_project=checkedProject.project;
          next.cache=false;
          next.keep=false;
        }else if(web)next.web=web.ref;
        else if(!runtime)next.fallback=$("computeFallback").checked;
        if(web?.confirm_ram)next.web_ram_confirmed=true;
      }
      if(provider==="runpod"||provider==="modal"){
        if(imageScope||next.profile==="auto")next.profile="workbench";
      }
      if(native){ next.tela=native; next.profile="workbench"; delete next.fallback; }
      if(imageScope){
        if(next.provider!=="local")imageMap(sheetScope,imageModel).set(next.provider,clone(next));
        window.dispatchEvent(new CustomEvent("imagecomputechange",{detail:{provider:next.provider,sheet:sheetScope,model:imageModel}}));
      }else{
        selected=next;
        draw();
        checkService();
        if(was!==usesWorkbench()&&typeof refreshComputeCatalog==="function")refreshComputeCatalog();
        if(typeof imControls==="function")imControls();
        window.dispatchEvent(new Event("computechange"));
      }
      dialog.close();
    };
    dialog.showModal();
    controls(false);
  }
  entry.onclick=()=>openCompute();
  dialog.onclose=()=>{
    editing=null;
    failedRelease=null;
    ++verification;
    ++projectCheckId;
    stopScanning();
  };
  window.addEventListener("focus",()=>{
    if(dialog.open&&usingWeb()&&!runtime&&!$("webRefresh").disabled)scanWeb();
  });
  function approve(plan,params){
    const c=plan.cloud;
    review.innerHTML='<header><h2 id="reviewTitle">'+tr("确认云端生成","Review cloud render")+'</h2>'+button("reviewCancel","取消","Cancel")+'</header>'+
      '<strong id="reviewGPU"></strong><p id="reviewProject" hidden></p><p id="reviewJob"></p><p id="reviewPrice"></p><p id="reviewColab" hidden></p><p id="reviewCache"></p>'+
      '<section id="reviewCUDA" hidden><h3>'+tr("CUDA 优化","CUDA optimizations")+'</h3><ul></ul></section>'+
      '<h3>'+tr("上传内容","Uploads")+'</h3>'+
      '<div id="reviewFiles"></div><pre translate="no" id="reviewPrompt"></pre><div id="reviewPhotos"></div><p>'+
      (plan.sshTarget?tr("模型由节点下载。完成或取消仅结束任务，不退租，整机可能继续计费。","The node downloads weights. Completion or cancellation ends only the job. Node charges can continue."):
      plan.deepinfra?tr("按托管 API 计费，提交后不可撤回。","Hosted API billing. Submissions cannot be recalled."):
      c.public_project?tr("发送脚本和任务参数，模型由云端下载。","Sends scripts and settings. Colab downloads the models. ")+publicBilling():
      c.web?tr("将在所选网页环境执行脚本、安装依赖并使用模型缓存。请勿同时运行其他单元格。","Runs scripts and installs dependencies on this runtime, reusing cached weights. Do not run other cells at the same time. ")+webBilling():
      c.keep?tr("完成后清理任务文件并保留环境。空闲和退出应用后仍可能计费，请手动释放。任务时限不限制空闲费用。","Job files are removed after success. Runtime charges may continue while idle or after quitting. Release manually. The job timeout does not cap idle costs."):
      tr("发送渲染脚本及所需参数。模型由云端下载，任务结束后请求释放 GPU。","Sends render code and job settings. The cloud downloads weights and receives a GPU release request after rendering."))+'</p>'+
      '<details id="reviewModels"><summary>'+tr("模型和下载量","Models and downloads")+'</summary><pre translate="no"></pre></details>'+
      '<button type="button" id="reviewApprove" class="generate-btn">'+tr("同意上传并使用付费算力","Upload and use paid compute")+'</button>';
    const sampler=plan.workbench?[plan.sampler,plan.steps?"× "+plan.steps:""].filter(Boolean).join(" "):"Euler × 4";
    $("reviewGPU").textContent=[names[c.provider],c.provider==="colab"?cardLabel(c.gpu):c.gpu,plan.model,sampler].filter(Boolean).join(" · ");
    if(c.provider==="colab")$("reviewGPU").textContent+=(c.web_ram_confirmed?tr(" · 网页已确认，接口 STANDARD"," · User confirmed High-RAM, API STANDARD"):ramLabel(c.gpu))+(c.web?tr(" · 网页 "," · Web ")+c.web.slice(0,10):c.reuse?tr(" · 复用 "," · Reuse ")+c.reuse:c.keep?tr(" · 完成后保留"," · Keep after job"):"");
    if(c.public_project){
      $("reviewProject").hidden=false;
      $("reviewProject").textContent=tr("公共 API · 配额项目 ","Public API · Quota project ")+c.public_project;
    }
    if(c.provider==="colab"&&Number.isFinite(plan.account?.balance)&&Number.isFinite(plan.account?.hourly)){
      colabInfo=plan.account;
      $("reviewColab").hidden=false;
      $("reviewColab").textContent=accountLabel(plan.account);
      if(plan.account.assignments&&!c.reuse&&!c.web)$("reviewColab").textContent+=tr("。已有会话可能占用并发名额。"," · Existing sessions may count against your runtime limit.");
      status.colab="✓ "+tr("账号已登录","Signed in")+" · "+$("reviewColab").textContent;
    }
    if(plan.sshTarget)$("reviewGPU").textContent+=" · #"+c.index+" · "+plan.sshTarget;
    $("reviewJob").textContent=(plan.format||plan.width+" × "+plan.height+(plan.seconds?" · "+plan.seconds.toFixed(2)+" s":""))+
      (plan.sheet_views?(plan.sheet_resume_count?
        " · "+plan.sheet_resume_count+tr(" 栏已通过，剩余 "," approved, remaining ")+(4-plan.sheet_resume_count)+tr(" 栏，最多 "," views, up to ")+3*(4-plan.sheet_resume_count)+tr(" 次生成"," renders"):
        " · "+plan.sheet_views+tr(" 个视角，最多 12 次生成"," views, up to 12 renders")):plan.windows>1?" · "+plan.windows+tr(" 个窗口"," windows"):"")+(plan.seed!=null?" · Seed "+plan.seed:"");
    if((c.provider==="colab"&&smallCard(c.gpu))||(isSSH(c.provider)&&c.gpu==="A4000"))$("reviewJob").textContent+=" · "+vramWarning;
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
    const download=Number.isFinite(plan.download)?(c.keep||c.cache?tr("全量约 ","Full set ≈ "):"≈ ")+plan.download+" GB\n":"";
    $("reviewModels").querySelector("pre").textContent=download+Object.entries(plan.weights||{}).map(([key,name])=>{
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
    if(c.provider==="hyperstack" && c.tela) $("reviewCache").textContent=c.cache?
      tr("原生 tela 保留节点现有缓存及构建配置。","Native tela retains its existing node cache and build settings."):
      tr("仅本次运行使用模型缓存","Temporary model cache");
    $("reviewCache").hidden=!!plan.deepinfra;
    if(c.provider==="hyperstack" && plan.weights?.base==="minimax_h3_ref2va_pruned_bf16.safetensors"){
      $("reviewCache").textContent=c.cache?
        tr("权重在节点临时盘按需下载和校验，保留至实例释放。","Verified cache on the instance scratch disk. ")+
        " /ephemeral/data/models/H3-BF16":
        tr("云端临时下载，任务结束后清理。","Download to temporary storage and remove after the job.");
    }
    if(c.provider==="hyperstack" && (params.mode==="magi2"||params.magi_refine_source)){
      const folder=params.mode==="magi2"?"/ephemeral/data/models/MAGI-2":"/ephemeral/data/h3-refine/models";
      $("reviewCache").textContent=c.cache?
        tr("模型缓存在节点临时盘 ","Model cache on node scratch disk ")+folder+tr("。释放实例后缓存可能清空。"," · Cache may be lost when released."):
        tr("缓存关闭。权重存入节点临时目录，正常结束后清理。","No cache. Temporary model files are removed on normal exit.");
    }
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
  async function submit(body,request=selected,imageScope=false){
    if(!request)throw Error(tr("请先配置图片运行环境","Configure the image runtime first"));
    if(imageScope&&body.params.mode!=="image")throw Error(tr("图片运行环境只能生成图片","The image runtime only supports images"));
    if(imageScope&&request.provider!=="local"){
      const engine=body.params.image_engine;
      if(engine==="moss"&&(request.provider==="deepinfra"||request.tela))throw Error(tr("MOSS-Image 需要标准 CUDA 节点","MOSS-Image requires standard CUDA"));
      if(engine==="ideogram"&&(!["hyperstack","deepinfra_ssh"].includes(request.provider)||request.tela?.image!=="ideogram"||
          request.tela?.licensed!=="yes"||!request.cache))
        throw Error(tr("云端 Ideogram 需要已验证 SSH 节点、原生 tela、缓存和授权权重","Cloud Ideogram requires a verified SSH node, native tela, caching and licensed weights"));
      if(engine==="h3"&&request.provider==="deepinfra")throw Error(tr("DeepInfra API 不提供 H3 Image","DeepInfra API does not run H3 Image"));
      if(request.tela&&request.tela.image!==(engine==="ideogram"?"ideogram":engine==="h3"?"h3":null))
        throw Error(tr("图片模型与 tela 设置不一致；不会替换成其他模型。","Selected image model does not match tela; no other model will be substituted."));
      if(body.params.character_sheet&&(request.provider!=="hyperstack"||request.tela||!request.cache||request.minutes<10||
          !["auto","generate","edit","h3"].includes(body.params.image_engine)))
        throw Error(tr("云端设定图需要原版 Qwen-Image 2.1 或 MiniMax H3 Image、Hyperstack 标准 CUDA、模型缓存及至少 10 分钟总时限",
          "Cloud sheets require stock Qwen-Image 2.1 or MiniMax H3 Image, standard Hyperstack CUDA, model caching and a total timeout of at least 10 minutes"));
    }
    if(request.provider==="local")return api("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(reviewing)throw Error(tr("请先完成当前确认","Finish the open review first"));
    reviewing=true;
    try{
      if(needsRecovery(request)){
        await openCompute(true,imageScope?request.provider:null,!!body.params.character_sheet,imageScope?(body.params.image_engine==="ideogram"?"ideogram":body.params.image_engine==="h3"?"h3":"qwen"):null);
        throw Error(tr("上次申请失败。请选择网页连接或公共 API，应用设置后重新生成。","Previous allocation failed. Choose Web or the public API, apply settings and submit again."));
      }
      if(request.public_project&&runtime)throw Error(tr("请先处理 Stargate 保留的 Colab 环境。","Resolve the retained Colab runtime first."));
      if(request.public_project&&body.auto_relay)throw Error(tr("公共 API 每次仅申请一台 GPU，请取消自动 RelayVSR，成片后可单独确认超分。","The public API requests one GPU per job. Turn off automatic RelayVSR and approve upscaling separately after rendering."));
      if(request.provider==="colab"&&!request.web&&!request.public_project&&!runtime){
        // Do not claim another notebook or pay for a second session by accident.
        // Bind only after explicit user selection and the regular job review.
        const live=await post("web",{}).catch(()=>null);
        const cards=live?.runtimes?.filter(c=>c.compatible)||[];
        if(cards.length&&window.confirm(tr("已发现网页 GPU ","Found active web GPU ")+cards.map(c=>c.gpu).join(" / ")+
          tr("。要先选择已有环境，避免重复申请吗？取消则继续查看新建申请确认单。"," · Choose an existing runtime? Cancel to review a new allocation."))){
          await openCompute(true,imageScope?request.provider:null,!!body.params.character_sheet,imageScope?(body.params.image_engine==="ideogram"?"ideogram":body.params.image_engine==="h3"?"h3":"qwen"):null);
          throw Error(tr("选择网页环境并应用后，请重新点击生成。未申请 GPU。","Apply the web runtime and submit again. No GPU was requested."));
        }
      }
      const plan=await post("prepare",{...body,cloud:request});
      const c=plan.cloud;
      if(request.tela&&(!c.tela||c.gpu!==request.gpu||c.fallback||c.backups?.length||Object.entries(request.tela).some(([k,v])=>c.tela[k]!==v))){
        await post("discard",{ticket:plan.ticket});
        throw Error(tr("tela 设置或显卡已改变，请重新确认。","tela settings or GPU changed. Review again."));
      }
      if((request.public_project||c.public_project)&&(c.provider!=="colab"||c.profile!=="workbench"||
          c.public_project!==request.public_project||c.gpu!==request.gpu||c.high_ram!==request.high_ram||
          c.keep||c.cache||c.web||c.reuse||c.fallback||c.backups?.length)){
        await post("discard",{ticket:plan.ticket});
        throw Error(tr("公共 API 申请信息已变化，请重新检查项目。","Public API settings changed. Check the project again."));
      }
      if(!await approve(plan,body.params)){
        await post("discard",{ticket:plan.ticket});
        throw Error(tr("已取消云端生成","Cloud render cancelled"));
      }
      return await post("confirm",{ticket:plan.ticket});
    }finally{reviewing=false}
  }
  async function prepareStoryboard(body){
    if(reviewing)throw Error(tr("请先完成当前确认","Finish the open review first"));
    const request=body.shots.every(s=>s.pass)?{provider:"local"}:clone(selected);
    if(request.provider!=="local"&&(!isSSH(request.provider)||request.tela))
      throw Error(tr("批量云端仅支持固定 Hyperstack / DeepInfra SSH 标准 CUDA","Batch cloud requires fixed Hyperstack / DeepInfra SSH standard CUDA."));
    return api("/api/storyboard-batch",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...body,cloud:request.provider==="local"?{provider:"local"}:request})});
  }
  const storyboardScope=()=>selected.provider==="local"?{provider:"local"}:
    isSSH(selected.provider)&&!selected.tela&&selected.node_id?{provider:selected.provider,node_id:selected.node_id,index:selected.index,gpu:selected.gpu}:null;
  return {submit,prepareStoryboard,storyboardScope,usesWorkbench,engine,
    ltx25Access:()=>{if(selected.provider!=="hyperstack"||selected.tela||!selected.node_id)throw Error(tr("请选择并验证 Hyperstack 标准 CUDA 节点。","Select and verify a Hyperstack standard CUDA node."));return post("ltx25-access",{node_id:selected.node_id,index:selected.index,gpu:selected.gpu})},
    configureSulphur:()=>openCompute(false,null,false,null,true),tela:()=>selected.tela,syncRuntime,provider:()=>selected.provider,active:()=>selected.provider!=="local",
    publicTarget:()=>({provider:selected.provider,gpu:selected.gpu,standard:!selected.tela,cache:!!selected.cache}),
    selectionKey:()=>[selected.provider,selected.gpu,selected.node_id,selected.node,selected.index,selected.tela].join("|"),imageConfig,chooseImage,configureImage:(provider,sheet=false,model=null)=>openCompute(false,provider,sheet,model)};
})();

window.stargateCompute=videoCloud;
