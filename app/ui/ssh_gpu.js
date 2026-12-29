// Workbench connection to an existing Linux node. The signed Python client owns the key.
function sshGPUControls(panel,details,selected,tr,post){
  panel.innerHTML='<div class="sgComputeRow sshAddress"><label>'+tr("SSH 登录地址","SSH destination")+
    '<input class="select" id="sshAddress" translate="no" placeholder="user@host" autocomplete="off" maxlength="350" spellcheck="false"></label>'+
    '<label>'+tr("端口","Port")+'<input class="select" id="sshPort" type="number" min="1" max="65535" value="22" required></label></div>'+
    '<p id="sshKeyInfo"></p><div id="sshTrust" hidden><p>'+tr("请用 DeepInfra 提供的服务器指纹核对下方内容。与上传的用户公钥指纹不同。","Compare this server fingerprint with the one from DeepInfra. It differs from your user key fingerprint.")+
    '</p><code id="sshFingerprint"></code><label class="sgComputeCheck"><input id="sshTrustCheck" type="checkbox">'+tr("已核对服务器指纹","I verified the server fingerprint")+'</label></div>'+
    '<div class="sshActions"><button id="sshConnect" type="button"></button><button class="text-btn" id="sshReset" type="button">'+tr("重新核对指纹","Reset fingerprint")+'</button></div>'+
    '<output id="sshStatus" role="status"></output><div class="sgComputeBox sshRates"><b>'+tr("SSH 整机起价 · 8 张卡","Starting price · 8-GPU node")+
    '</b><div id="sshPrices"></div><p>'+tr("每个任务使用一张卡。请按租约填入整台节点的每小时价格。","One GPU per job. Enter the hourly price of the whole node from your quote.")+
    '</p><output id="sshEstimate"></output></div>';
  const address=$("sshAddress"),port=$("sshPort"),status=$("sshStatus"),check=$("sshConnect"),
    reset=$("sshReset"),trust=$("sshTrust"),verified=$("sshTrustCheck"),gpu=$("computeGPU"),
    rate=$("computeRate"),minutes=$("computeMinutes"),apply=$("computeApply"),location=$("computeProvider");
  const info=details.ssh||{rates:{}},ready=!!(details.installed.deepinfra_ssh && info.key);
  let node=info.node||null,pin=node?.target?.fingerprint||"",pending=false;
  const active=()=>location.value==="deepinfra_ssh";
  const device=()=>node?.cards.find(c=>String(c.index)===gpu.value);
  $("sshKeyInfo").textContent=!info.key?tr("未找到专用密钥，请检查 ~/.ssh/id_ed25519_deepinfra 和权限。","Check ~/.ssh/id_ed25519_deepinfra and its permissions."):
    tr("使用本机 id_ed25519_deepinfra。可直接粘贴 ssh -p 端口 user@host。","Uses id_ed25519_deepinfra. You can paste ssh -p PORT user@host.");
  $("sshPrices").textContent=Object.entries(info.rates).map(([k,v])=>k+" $"+v.toFixed(2)).join(" · ")+tr(" / 小时"," / h");
  function price(){
    if(!active())return;
    const value=Number(rate.value),estimate=$("sshEstimate");
    const time=Number(minutes.value);
    const family=device()?.gpu||"H200";
    estimate.textContent=value>0&&rate.validity.valid&&minutes.validity.valid?
      family+" · "+[...new Set([10,30,time])].map(n=>n+tr(" 分钟"," min")+" ≈ $"+(value*n/60).toFixed(2)).join("  /  "):
      tr("按实际租约计费","Billed per your node contract");
  }
  function quote(){
    rate.value=info.rates[device()?.gpu||"H200"]||"";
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
  function showCards(keepRate=false){
    const selectedCard=node?.id===selected.node_id?selected.index:null;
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
    }
    gpu.disabled=!node;
    if(!keepRate)quote();else price();
    update();
  }
  function invalidate(){
    if(pending)return;
    node=null;pin="";verified.checked=false;status.textContent="";
    showCards();
  }
  address.oninput=port.oninput=reset.onclick=invalidate;
  verified.onchange=update;
  gpu.addEventListener("change",()=>{if(active())quote()});
  rate.addEventListener("input",price);
  minutes.addEventListener("input",price);
  check.onclick=async()=>{
    if(check.disabled||!active())return;
    pending=true;
    update();
    status.textContent=tr("正在检查节点…","Checking node…");
    try {
      const result=await post("ssh-probe",{address:address.value.trim(),port:Number(port.value),fingerprint:pin});
      if(!panel.isConnected)return;
      const target=result.challenge||result.node.target;
      address.value=target.address;port.value=String(target.port);
      pin=target.fingerprint;verified.checked=false;
      node=result.node||null;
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
    if(node){
      address.value=node.target.address;
      port.value=String(node.target.port);
    }
    if(resetProvider)$("computeCache").checked=true;
    showCards(!resetProvider&&node?.id===selected.node_id);
  }
  function config(){
    const card=device();
    if(!card||!ready||pending)throw Error(tr("请先验证节点","Verify the node first"));
    return {provider:"deepinfra_ssh",node_id:node.id,index:card.index,gpu:card.gpu,profile:"workbench",
            rate:Number(rate.value),minutes:Number(minutes.value),cache:$("computeCache").checked};
  }
  return {show,config};
}
