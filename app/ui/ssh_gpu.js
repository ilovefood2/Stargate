// Workbench connection to an existing Linux node. The signed Python client owns the key.
function sshGPUControls(panel,details,selected,tr,post){
  panel.innerHTML='<div id="hyperstackSetup" hidden><div class="sshActions">'+
    '<button type="button" class="text-btn" id="hyperstackDeploy">'+tr("打开 Hyperstack 部署页","Open Hyperstack deployment")+'</button>'+
    '<button type="button" class="text-btn" id="hyperstackCopy">'+tr("复制 SSH 公钥","Copy SSH public key")+'</button></div>'+
    '<textarea id="hyperstackKey" rows="3" aria-label="SSH public key" translate="no" readonly spellcheck="false"></textarea>'+
    '<p>'+tr("请在虚拟机所在环境导入公钥，部署时选用该密钥。使用带 NVIDIA 驱动的 Ubuntu 镜像，SSH 仅允许你的来源 IP。","Import the key in the VM’s environment and select it during deployment. Choose Ubuntu with NVIDIA drivers. Restrict SSH to your source IP.")+'</p></div>'+
    '<div class="sgComputeRow sshAddress"><label>'+tr("SSH 登录地址","SSH destination")+
    '<input class="select" id="sshAddress" translate="no" placeholder="user@host" autocomplete="off" maxlength="350" spellcheck="false"></label>'+
    '<label>'+tr("端口","Port")+'<input class="select" id="sshPort" type="number" min="1" max="65535" value="22" required></label></div>'+
    '<p id="sshKeyInfo"></p><div id="sshTrust" hidden><p>'+tr("通过可信渠道核对虚拟机的主机指纹。它与上传的用户公钥指纹不同。","Check this server fingerprint through a trusted channel. It differs from your user key fingerprint.")+
    '</p><code id="sshFingerprint"></code><label class="sgComputeCheck"><input id="sshTrustCheck" type="checkbox">'+tr("已核对服务器指纹","I verified the server fingerprint")+'</label></div>'+
    '<div class="sshActions"><button id="sshConnect" type="button"></button><button class="text-btn" id="sshReset" type="button">'+tr("重新核对指纹","Reset fingerprint")+'</button></div>'+
    '<output id="sshStatus" role="status"></output><div class="sgComputeBox sshRates"><b id="sshRateTitle">'+tr("SSH 整机起价 · 8 张卡","Starting price · 8-GPU node")+
    '</b><div id="sshPrices"></div><p>'+tr("每个任务使用一张卡。请按租约填入整台节点的每小时价格。","One GPU per job. Enter the hourly price of the whole node from your quote.")+
    '</p><output id="sshEstimate"></output></div>';
  const address=$("sshAddress"),port=$("sshPort"),status=$("sshStatus"),check=$("sshConnect"),
    reset=$("sshReset"),trust=$("sshTrust"),verified=$("sshTrustCheck"),gpu=$("computeGPU"),
    rate=$("computeRate"),minutes=$("computeMinutes"),apply=$("computeApply"),location=$("computeProvider");
  let provider="",info,ready=false,node=null,pin="",pending=false;
  const active=()=>location.value===provider;
  const device=()=>node?.cards.find(c=>String(c.index)===gpu.value);
  const deploy=$("hyperstackDeploy"),copy=$("hyperstackCopy"),key=$("hyperstackKey");
  deploy.hidden=!window.webkit?.messageHandlers?.folders;
  deploy.onclick=()=>window.webkit.messageHandlers.folders.postMessage("hyperstackDeploy");
  key.onclick=()=>key.select();
  copy.onclick=async()=>{
    if(!key.value||provider!=="hyperstack")return;
    try{
      await navigator.clipboard.writeText(key.value);
      copy.textContent=tr("公钥已复制","Public key copied");
    }catch{
      key.focus();key.select();
      copy.textContent=tr("按 ⌘C 复制公钥","Press ⌘C to copy");
    }
  };
  function configure(){
    provider=location.value;
    const hyper=provider==="hyperstack";
    info=(hyper?details.hyperstack:details.ssh)||{rates:{}};
    ready=!!(details.installed[provider]&&info.key);
    node=info.node||null;
    pin=node?.target.fingerprint||"";
    verified.checked=false;
    status.textContent="";
    address.value=node?.target.address||"";
    port.value=String(node?.target.port||22);
    address.placeholder=hyper?tr("公网 IP 或 ubuntu@host","Public IP or ubuntu@host"):"user@host";
    $("hyperstackSetup").hidden=!hyper;
    key.value=hyper?info.public_key||"":"";
    key.hidden=copy.hidden=!key.value;
    copy.textContent=tr("复制 SSH 公钥","Copy SSH public key");
    $("sshKeyInfo").textContent=hyper?
      (info.key?tr("使用本机 id_ed25519_hyperstack。只填 IP 时以 ubuntu 登录，其他镜像请填 user@host。","Uses id_ed25519_hyperstack. A bare IP uses ubuntu. For other users enter user@host."):
        tr("请检查 StargateRuntime/ssh/id_ed25519_hyperstack 及其权限。","Check StargateRuntime/ssh/id_ed25519_hyperstack and its permissions.")):
      (info.key?tr("使用本机 id_ed25519_deepinfra。可直接粘贴 ssh -p 端口 user@host。","Uses id_ed25519_deepinfra. You can paste ssh -p PORT user@host."):
        tr("未找到专用密钥，请检查 ~/.ssh/id_ed25519_deepinfra 和权限。","Check ~/.ssh/id_ed25519_deepinfra and its permissions."));
    $("sshRateTitle").textContent=hyper?tr("Hyperstack · 整机时价","Hyperstack · VM hourly rate"):
      tr("SSH 整机起价 · 8 张卡","Starting price · 8-GPU node");
    $("sshPrices").textContent=hyper?tr("请按控制台报价填写。完成任务后请自行管理虚拟机。","Use your console quote. Manage the VM yourself after the job."):
      Object.entries(info.rates).map(([k,v])=>k+" $"+v.toFixed(2)).join(" · ")+tr(" / 小时"," / h");
  }
  function price(){
    if(!active())return;
    const value=Number(rate.value),estimate=$("sshEstimate");
    const time=Number(minutes.value);
    const family=device()?.gpu||(provider==="hyperstack"?"Hyperstack":"H200");
    estimate.textContent=value>0&&rate.validity.valid&&minutes.validity.valid?
      family+" · "+[...new Set([10,30,time])].map(n=>n+tr(" 分钟"," min")+" ≈ $"+(value*n/60).toFixed(2)).join("  /  "):
      tr("按实际租约计费","Billed per your node contract");
  }
  function quote(){
    if(provider!=="hyperstack")rate.value=info.rates[device()?.gpu||"H200"]||"";
    price();
  }
  function update(){
    const hasChallenge=!!pin&&!node;
    trust.hidden=!hasChallenge;
    $("sshFingerprint").textContent=hasChallenge?pin:"";
    check.textContent=pending?tr("检查中…","Checking…"):!pin?tr("获取主机指纹","Get host fingerprint"):
       tr("验证连接和显卡","Verify SSH and GPUs");
    check.disabled=pending||!ready||!address.value.trim()||!port.validity.valid||(hasChallenge&&!verified.checked);
    reset.hidden=!pin;
    reset.disabled=address.disabled=port.disabled=verified.disabled=location.disabled=pending;
    if(active())apply.disabled=pending||!ready||!device();
  }
  function syncEngine(){
    if(!active())return;
    const toggle=$("nativeTela"),card=device();
    if(!toggle||$("telaPanel").dataset.provider!==provider)return;
    const unsupported=card&&!details.tela_gpus[provider].includes(card.gpu);
    const hint=$("computeEligibility");
    toggle.disabled=!!unsupported;
    if(unsupported&&toggle.checked){
      toggle.checked=false;
      toggle.dispatchEvent(new Event("change"));
    }
    const hopper=card&&["H100","H200"].includes(card.gpu)&&!unsupported;
    hint.hidden=!unsupported&&!hopper;
    if(hopper){
      hint.textContent=card.gpu+tr(" 默认使用标准 CUDA。使用原生 tela 请开启 SM90 实验适配。"," defaults to standard CUDA. Enable the experimental SM90 build for native tela.");
      return;
    }
    hint.textContent=unsupported?card.gpu+tr(
      " 可使用标准 CUDA，原生 tela 0.6.3 不支持此显卡。",
      " can run standard CUDA. Native tela 0.6.3 does not support this GPU."):"";
  }
  function showCards(keepRate=false){
    const selectedCard=node&&provider===selected.provider&&node.id===selected.node_id?selected.index:null;
    gpu.replaceChildren();
    if(!node){
      gpu.add(new Option(tr("验证后选择 GPU","Verify to select a GPU"),""));
    } else {
      for(const c of node.cards){
        gpu.add(new Option("#"+c.index+" · "+c.gpu+" · "+(c.free/1024).toFixed(1)+" / "+(c.total/1024).toFixed(1)+" GiB "+tr("可用","free"),String(c.index)));
      }
      const best=node.cards.reduce((a,b)=>a.free>=b.free?a:b);
      gpu.value=String(selectedCard??best.index);
      status.textContent=tr("已验证并保存在本机","Verified and saved locally")+" · "+node.cards.length+" GPU · Python "+node.python+
        " · "+(node.disk/1024**3).toFixed(0)+" GiB "+tr("磁盘可用","disk free");
      if(node.venv===false)status.textContent+=tr(
        "。缺少 venv 或 ensurepip。首次标准 CUDA 任务将使用 uv 自动建立独立环境，必要时下载 uv。原生 tela 无需此步骤。",
        ". Missing venv or ensurepip. The first standard CUDA job will use uv to create an isolated environment, downloading uv if needed. Native tela skips this step.");
    }
    gpu.disabled=!node;
    syncEngine();
    if(!keepRate)quote();else price();
    update();
  }
  function invalidate(){
    if(pending)return;
    if(provider==="hyperstack"&&node)rate.value="";
    node=null;pin="";verified.checked=false;status.textContent="";
    showCards();
  }
  address.oninput=port.oninput=reset.onclick=invalidate;
  verified.onchange=update;
  gpu.addEventListener("change",()=>{if(active()){quote();syncEngine()}});
  rate.addEventListener("input",price);
  minutes.addEventListener("input",price);
  check.onclick=async()=>{
    if(check.disabled||!active())return;
    pending=true;
    update();
    status.textContent=tr("正在检查节点…","Checking node…");
    try {
      const result=await post("ssh-probe",{provider,address:address.value.trim(),port:Number(port.value),fingerprint:pin});
      if(!panel.isConnected)return;
      const target=result.challenge||result.node.target;
      address.value=target.address;port.value=String(target.port);
      pin=target.fingerprint;verified.checked=false;
      node=result.node||null;
      if(node)info.node=node;
      status.textContent=node?"":tr("核对后再登录。尚未发送任务。","Verify the fingerprint before sign-in. No job sent.");
      showCards(node?.id===selected.node_id);
    } catch(e){
      node=null;
      verified.checked=false;
      status.textContent=e.message;
      showCards();
    }finally{
      pending=false;
      if(panel.isConnected)update();
    }
  };
  function show(resetProvider){
    configure();
    if(resetProvider){
      $("computeCache").checked=true;
      if(provider===selected.provider&&node?.id===selected.node_id)rate.value=selected.rate||"";
    }
    showCards(!resetProvider&&node?.id===selected.node_id);
  }
  function config(){
    const card=device();
    if(!active()||!card||!ready||pending)throw Error(tr("请先验证节点","Verify the node first"));
    return {provider,node_id:node.id,index:card.index,gpu:card.gpu,profile:"workbench",
            rate:Number(rate.value),minutes:Number(minutes.value),cache:$("computeCache").checked};
  }
  return {show,config,syncEngine};
}
