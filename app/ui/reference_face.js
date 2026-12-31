// Keep candidate crops outside the draft and media library until explicitly confirmed.
(() => {
  const tr=(zh,en)=>document.documentElement.lang==="en"?en:zh;
  const refs=()=>state.viggle.refs;
  const signature=()=>JSON.stringify(refs().map(r=>r&&[r.path,!!r.promptOnly]));
  const bar=document.createElement("div");
  bar.className="rfActions";
  bar.innerHTML='<button type="button" id="rfOpen"><svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M2 6V2h4m8 0h4v4m0 8v4h-4M6 18H2v-4"/><circle cx="10" cy="8" r="3"/><path d="M5 15c1-4 9-4 10 0"/></svg>参考人脸增强</button><button type="button" id="rfUndo" hidden>撤销增强</button>';
  Object.assign(studioEnglish,{"参考人脸增强":"Enhance reference face","撤销增强":"Undo enhancement"});
  $("vgRefs").after(bar);
  const dialog=document.createElement("dialog");
  dialog.id="rfDialog";
  dialog.setAttribute("aria-labelledby","rfTitle");
  document.body.append(dialog);
  let undo=null;
  function sync(){
    $("rfOpen").disabled=!refs().some(Boolean);
    if(undo&&undo.after!==signature())undo=null;
    $("rfUndo").hidden=!undo;
  }
  new MutationObserver(sync).observe($("vgRefs"),{childList:true});
  sync();
  $("rfUndo").onclick=()=>{
    if(!undo||undo.after!==signature())return sync();
    refs().splice(0,refs().length,...undo.before);
    undo=null;
    renderViggleRefs();
    sync();
  };
  const request=body=>api("/api/reference-face",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const clamp=(x,lo,hi)=>Math.min(hi,Math.max(lo,x));
  $("rfOpen").onclick=()=>{
    if(dialog.open||!refs().some(Boolean))return;
    const original=signature(),goal=$("swGoal").value;
    const unchanged=()=>state.mode==="viggle"&&signature()===original&&$("swGoal").value===goal;
    dialog.innerHTML=`
      <header><div><h2 id="rfTitle">${tr("参考人脸增强","Enhance reference face")}</h2>
      <p>${tr("仅在本机处理 · 确认后才保存新头像，原图保留。","On this Mac · Save a new portrait only on confirmation. The original stays intact.")}</p></div>
      <button id="rfCancel" type="button">${tr("取消","Cancel")}</button></header>
      <fieldset id="rfEditor">
        <div class="rfTools">
          <label>${tr("人物参考图","Reference")}<select id="rfImage"></select></label>
          <label>${tr("目标人脸","Face")}<select id="rfFace"></select></label>
          <label>${tr("去模糊","Deblur")}<select id="rfLevel">
            <option value="0">${tr("关闭 · 仅放大","Off · Upscale only")}</option>
            <option value="1">${tr("轻微","Light")}</option>
            <option value="2" selected>${tr("标准","Standard")}</option>
            <option value="3">${tr("强","Strong")}</option>
          </select></label>
        </div>
        <div class="rfViews">
          <figure><figcaption>${tr("原图 · 点击定位","Original · Click to center")}</figcaption>
            <div class="rfFrame"><div id="rfPhoto"><img id="rfSource" draggable="false" alt=""><span id="rfBox" hidden></span></div></div>
          </figure>
          <figure><figcaption>${tr("增强前","Before")}</figcaption><div class="rfFrame"><img id="rfBefore" alt=""></div></figure>
          <figure><figcaption>${tr("增强后","After")} <small>768 × 768</small></figcaption><div class="rfFrame"><img id="rfAfter" alt=""></div></figure>
        </div>
        <div class="rfSizing"><label for="rfSize">${tr("裁切范围","Crop size")}</label>
          <input type="range" id="rfSize" min="32" step="1"><output id="rfPixels"></output>
          <button id="rfReset" type="button">${tr("重置","Reset")}</button></div>
        <p id="rfHint"></p>
        <label id="rfKeepRow" hidden><input id="rfKeep" type="checkbox" checked>${tr("同时将全身原图放入 Picture 2，保留服装和身材参考","Also use the original in Picture 2 for clothes and body shape")}</label>
      </fieldset>
      <footer><output role="status" id="rfStatus"></output><button id="rfApply" type="button" disabled></button></footer>`;
    const input=$("rfImage"),face=$("rfFace"),size=$("rfSize"),level=$("rfLevel");
    const apply=$("rfApply"),status=$("rfStatus"),photo=$("rfSource"),box=$("rfBox");
    const index=()=>Number(input.value);
    const canKeep=()=>index()===0&&!refs()[1]&&["replace","motion"].includes(goal)&&swapStudio.native();
    refs().forEach((r,i)=>{if(r)input.add(new Option("Picture "+(i+1),String(i)))});
    let meta=null,point=null,version=0,accepted=null,timer,saving=false;
    const active=ticket=>dialog.open&&version===ticket&&input===$("rfImage");
    function invalidate(){
      clearTimeout(timer);
      apply.disabled=true;
      accepted=null;
      $("rfBefore").removeAttribute("src");$("rfAfter").removeAttribute("src");
      return ++version;
    }
    function preview(delay=0){
      if(!meta||saving)return;
      const ticket=invalidate(),n=Number(size.value);
      const x=clamp(Math.round(point.x-n/2),0,meta.width-n),y=clamp(Math.round(point.y-n/2),0,meta.height-n);
      const pct=(x,m)=>100*x/m+"%";
      Object.assign(box.style,{left:pct(x,meta.width),top:pct(y,meta.height),width:pct(n,meta.width),height:pct(n,meta.height)});
      box.hidden=false;
      $("rfPixels").textContent=n+" × "+n;
      status.textContent=tr("正在生成本地预览…","Preparing local preview…");
      const body={image:refs()[index()]?.path,crop:[x,y,n],level:Number(level.value)};
      timer=setTimeout(async()=>{
        try{
          const result=await request(body);
          if(!active(ticket))return;
          $("rfBefore").src=result.before;$("rfAfter").src=result.after;
          await Promise.all([$("rfBefore").decode(),$("rfAfter").decode()]);
          if(!active(ticket))return;
          if(!unchanged())throw Error(tr("参考图已变化，请重新打开。","References changed. Reopen the preview."));
          accepted=result.after;
          apply.disabled=false;
          status.textContent=tr("请核对五官。增强不能还原照片中缺失的细节。","Check facial features. Missing detail cannot be recovered.");
        }catch(e){if(active(ticket))status.textContent=e.message}
      },delay);
    }
    function choose(){
      if(!meta)return;
      const found=meta.faces[Number(face.value)];
      point=found||{x:meta.width/2,y:meta.height/2,side:Math.round(Number(size.max)*0.6)};
      size.value=String(clamp(point.side,32,Number(size.max)));
      $("rfHint").textContent=found?
        tr("原图人脸宽约 ","Detected face width ≈ ")+found.pixels+" px"+(found.pixels<128?
          tr(" · 五官细节有限。如有更清晰的近照，优先使用近照。"," · Limited detail. A sharper close-up is preferable."):""):
        tr("点击原图中的人脸，再调整裁切范围。","Click a face in the original, then adjust crop size.");
      preview();
    }
    async function detect(){
      const ticket=invalidate();
      meta=null;face.replaceChildren();box.hidden=true;photo.removeAttribute("src");
      $("rfHint").textContent="";$("rfPixels").textContent="";
      $("rfKeepRow").hidden=!canKeep();
      apply.textContent=tr("确认用于 ","Apply to ")+input.selectedOptions[0].textContent;
      status.textContent=tr("正在本机检测人脸…","Detecting faces on this Mac…");
      try{
        const result=await request({image:refs()[index()].path});
        if(!active(ticket))return;
        $("rfPhoto").style.width=100*Math.min(1,result.width/result.height)+"%";
        photo.src=result.source;
        await photo.decode();
        if(!active(ticket))return;
        meta=result;
        size.max=String(Math.min(meta.width,meta.height));
        meta.faces.forEach((f,i)=>face.add(new Option(tr("人脸 ","Face ")+(i+1)+" · "+f.pixels+" px",String(i))));
        face.add(new Option(tr("手动定位","Manual"),"-1"));
        choose();
      }catch(e){if(active(ticket))status.textContent=e.message}
    }
    input.onchange=detect;
    face.onchange=choose;
    $("rfReset").onclick=()=>{face.selectedIndex=0;choose()};
    photo.onclick=e=>{
      if(!meta||saving)return;
      const rect=photo.getBoundingClientRect();
      if(!rect.width||!rect.height)return;
      point={x:(e.clientX-rect.left)*meta.width/rect.width,y:(e.clientY-rect.top)*meta.height/rect.height};
      face.value="-1";
      $("rfHint").textContent=tr("手动定位 · 拖动滑块调整范围。","Manual selection · Adjust the crop with the slider.");
      preview();
    };
    size.oninput=()=>preview(130);
    level.onchange=()=>preview();
    dialog.oncancel=e=>{if(saving)e.preventDefault()};
    dialog.onclose=()=>{clearTimeout(timer);++version;accepted=null;if(!dialog.open)dialog.replaceChildren()};
    $("rfCancel").onclick=()=>dialog.close();
    apply.onclick=async()=>{
      if(!accepted||saving||!dialog.open)return;
      if(!unchanged()){apply.disabled=true;status.textContent=tr("参考图已变化，请重新打开。","References changed. Reopen the preview.");return}
      const slot=index(),keep=canKeep()&&$("rfKeep").checked;
      saving=true;
      $("rfEditor").disabled=$("rfCancel").disabled=apply.disabled=true;
      status.textContent=tr("正在存入本机素材库…","Saving to the local library…");
      try{
        // Carry the exact approved preview through the existing loopback upload endpoint.
        const bytes=Uint8Array.from(atob(accepted.split(",")[1]),ch=>ch.charCodeAt(0));
        const data=new FormData();
        data.append("file",new File([bytes],tr("增强头像","Enhanced face")+".png",{type:"image/png"}));
        const result=await api("/api/upload",{method:"POST",body:data});
        if(!unchanged())throw Error(tr("已存入素材库。参考图已变化，未替换。","Saved to library. References changed and were left intact."));
        const before=refs().slice();
        if(keep)refs()[1]=before[0];
        refs()[slot]={...before[slot],path:result.path,url:API+"/api/asset/"+encodeURIComponent(result.path),promptOnly:!!before[slot].promptOnly};
        undo={before,after:signature()};
        renderViggleRefs();
        sync();
        dialog.close();
        toast(tr("已使用增强头像，原图保留在素材库。","Reference updated. The original stays in the library."),"success");
      }catch(e){
        status.textContent=e.message;
        $("rfEditor").disabled=$("rfCancel").disabled=false;
        apply.disabled=!unchanged();
      }finally{saving=false}
    };
    dialog.showModal();
    detect();
  };
})();
