// Native storage is independent of the local service's temporary port.
// Keep a single valid form snapshot. No history scan or automatic replay.
async function installVideoDraft() {
  const bridge=window.webkit?.messageHandlers?.videoDraft;
  if (!bridge) return;
  Object.assign(studioEnglish,{
    "在本机自动保存视频草稿":"Autosave the video draft on this Mac",
    "保留最近一份有效的视频提示词、设置和素材编号。关闭后清除草稿，不删除素材。":"Keeps the last valid video prompt, settings and media IDs. Turning this off clears the saved draft and keeps your media.",
    "恢复视频草稿":"Restore video draft",
    "用已保存的草稿替换当前视频提示词、素材和参数？不会自动生成。":"Replace the current video prompt, media and settings with the saved draft? Generation will not start.",
    "未能保存草稿设置，请重试":"Could not update draft storage. Try again.",
    "草稿所用的模型或素材不可用，已保留当前设置":"A draft model or asset is unavailable. The current settings were kept.",
    "视频草稿已保存":"Video draft saved",
    "请补全视频参数，原草稿已保留":"Complete the video form to save. The previous draft was kept."
  });
  const panel=document.createElement("div");
  panel.innerHTML=`<label class="sgLine"><input type="checkbox" id="vdEnabled" disabled>在本机自动保存视频草稿</label>
    <p class="sgMuted">保留最近一份有效的视频提示词、设置和素材编号。关闭后清除草稿，不删除素材。</p>`;
  $("woNotify").closest("label").after(panel);
  const row=document.createElement("div");
  row.className="sgLine";
  row.innerHTML='<button id="vdRestore" type="button" class="text-btn">恢复视频草稿</button><span id="vdStatus" class="sgMuted"></span>';
  row.hidden=true;
  $("prompt").closest("section").append(row);
  const toggle=$("vdEnabled"),restore=$("vdRestore"),status=$("vdStatus");
  let saved="",timer=0,restoring=false,revision=0;
  const send=(action,draft="")=>bridge.postMessage({action,draft});
  const failure=()=>toast("未能保存草稿设置，请重试","error");
  function sync(){
    row.hidden=!toggle.checked;
    row.style.display=toggle.checked?"":"none";
    restore.disabled=!saved||restoring||toggle.disabled;
  }
  sync();
  try {
    const value=await send("load");
    toggle.checked=typeof value==="string";
    saved=value||"";
    toggle.disabled=false;
    sync();
  } catch { failure(); return }
  function assets(p){
    const refs=p.refs||{};
    return [...(refs.images||[]),...(refs.audios||[]),...(refs.videos||[]).flatMap(v=>p.mode==="magi2"?[v]:[v.video,v.audio]),
      p.image_path,p.last_image_path,p.soundtrack,p.source_video,p.mask_file,...(p.ref_images||[]),
      ...(p.swap_videos||[]),...(p.swap_sounds||[]),...(p.guides||[]).map(x=>x.path),
      p.control?.source,p.control?.mask,p.control?.hint].filter(Boolean);
  }
  function valid(p) {
    if (!p.model||!p.prompt?.trim()||p.prompt.length>(p.swap_engine==="metal"||p.longform?100000:8000)||p.prompt.includes("\0")||
        !Number.isInteger(p.seed)||p.seed< -1||p.seed>=2147483648||
        !Number.isInteger(p.steps)||p.steps<1||p.steps>(p.mode==="diffusers_video"?60:40)||
        !assets(p).every(id=>/^[0-9a-f]{32}\.[a-z0-9]{2,6}$/.test(id))) return false;
    if(p.mode==="diffusers_video")return ["wan21","wan_vace_14b","wan22_ti2v_5b","ltx","hunyuan","ltx25_distilled_22b"].includes(p.model)&&(p.model==="ltx25_distilled_22b"?["preview","480","720","1080"]:["preview","480","720"]).includes(p.resolution)&&typeof p.portrait==="boolean"&&Number.isFinite(p.seconds)&&p.seconds>0&&
      (p.model==="ltx25_distilled_22b"?(p.steps===11&&["disk","cpu"].includes(p.ltx25_offload)&&
        (p.ltx25_mode==="t2v"||p.ltx25_mode==="i2v"&&!!p.image_path||p.ltx25_mode==="flf2v"&&!!p.image_path&&!!p.last_image_path||p.ltx25_mode==="ref2v"&&p.refs?.images?.length>=2&&p.refs.images.length<=5&&!p.refs.videos?.length&&!p.refs.audios?.length)):
      p.model==="wan_vace_14b"?(
        p.vace_mode==="t2v"||p.vace_mode==="i2v"&&!!p.image_path||
        p.vace_mode==="flf2v"&&!!p.image_path&&!!p.last_image_path||
        p.vace_mode==="ref2v"&&p.refs?.images?.length<=3&&p.refs?.videos?.length<=2&&!!(p.refs.images.length+p.refs.videos.length)
      ):(!p.image_path||["ltx","wan22_ti2v_5b"].includes(p.model)));
    if (p.mode==="magi2") {
      const r=p.refs;
      return window.magiStudio?.isModel?.(p.model)&&r&&[r.images,r.videos,r.audios].every(Array.isArray)&&
        r.images.length<=9&&r.videos.length<=3&&r.audios.length<=3&&
        (p.magi_mode==="t2v"?assets(p).length===0:p.magi_mode==="i2v"?r.images.length===1&&assets(p).length===1:
          p.magi_mode==="ref2v"&&assets(p).length>0);
    }
    if (p.mode==="viggle") return !!(p.source_video&&p.ref_images?.length);
    if (p.mode==="i2v"&&!p.image_path || p.mode==="flf2v"&&!p.last_image_path) return false;
    if (p.mode==="ref2v"&&!(p.refs.images.length+p.refs.videos.length+p.refs.audios.length)) return false;
    return ["t2v","ref2v","i2v","flf2v"].includes(p.mode)&&
      [p.width,p.height].every(v=>v>=128&&v<=2048&&v%32===0)&&p.width*p.height<=2100000;
  }
  async function save(){
    clearTimeout(timer);
    timer=0;
    if (!toggle.checked||toggle.disabled||restoring) return;
    let raw;
    try {
      const {model,params}=videoDraft();
      if (!valid({...params,model})||!["magi2","viggle","diffusers_video"].includes(params.mode)&&
        ["width","height","seed"].some(k=>!$(k).value||!$(k).checkValidity())) throw Error();
      delete params.live_preview;
      for(const key of Object.keys(params))if(key.startsWith("license_"))delete params[key];
      raw=JSON.stringify({...params,model,frameMode:params.mode!=="magi2"&&$("duration").value==="frames"&&!params.longform});
    } catch {
      status.textContent="请补全视频参数，原草稿已保留";
      return;
    }
    try {
      if (raw!==saved) await send("save",raw);
      if (!toggle.checked) return;
      saved=raw;
      status.textContent="视频草稿已保存";
      sync();
    } catch { failure() }
  }
  toggle.onchange=async()=>{
    clearTimeout(timer);
    toggle.disabled=true;
    sync();
    try {
      await send(toggle.checked?"enable":"disable");
      if (!toggle.checked) {saved="";status.textContent=""}
    } catch {toggle.checked=!toggle.checked;failure()}
    toggle.disabled=false;
    sync();
    if (toggle.checked && !saved) save();
  };
  restore.onclick=async()=>{
    if (!saved||restoring||!studioLocale.confirm("用已保存的草稿替换当前视频提示词、素材和参数？不会自动生成。")) return;
    clearTimeout(timer);
    const before=revision;
    restoring=true;sync();
    try {
      const p=JSON.parse(saved);
      if (!valid(p)||p.mode!=="magi2"&&!state.models.some(m=>m.name===p.model)||
          p.lora_name&&!state.loras.some(l=>l.name===p.lora_name)) throw Error();
      for(const id of new Set(assets(p))){
        if (!(await fetch(API+"/api/asset/"+encodeURIComponent(id),{method:"HEAD"})).ok) throw Error();
      }
      if (!toggle.checked || before!==revision) return;
      reuseSettings(p);
      if (p.mode==="ref2v") renderRefs();
      if (p.mode!=="viggle" && (p.duration_mode==="auto"||p.frameMode)){
        $("duration").value=p.frameMode?"frames":"auto";
        if (p.frameMode) $("woCount").value=p.length;
        $("duration").dispatchEvent(new Event("change"));
      }
      status.textContent="";
    } catch {toast("草稿所用的模型或素材不可用，已保留当前设置","error")}
    finally {restoring=false;sync()}
  };
  function schedule(){
    if (!toggle.checked||toggle.disabled) return;
    revision++;
    if (restoring) return;
    clearTimeout(timer);
    timer=setTimeout(save,650);
  }
  function changed(e){
    if (row.contains(e.target)||!e.target.closest("aside.controls,#macExport,#woCrf,#woReuse,.hist-reuse")) return;
    schedule();
  }
  for(const event of ["input","change","click","drop"])document.addEventListener(event,changed,true);
  // File pickers and the material library finish asynchronously after their input events.
  const media=new MutationObserver(schedule);
  for(const id of ["refImages","refVideos","refAudios","thumbFirst","thumbLast","vgRefs","xaFiles"]) {
    if ($(id)) media.observe($(id),{childList:true});
  }
  window.addEventListener("pagehide",()=>{if(timer)save()});
}
