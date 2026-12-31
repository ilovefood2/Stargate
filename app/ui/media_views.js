// Only the selected item loads an original. All scrollable lists share two
// cover requests, including during rapid switching between modal windows.
const mediaViews=(()=>{
  const roots=new Set(), observed=new WeakSet(), requests=new Map();
  let loading=0;
  function pump(){
    if(loading>=2)return;
    for(const root of [...roots].reverse()){
      if(!root.isConnected){roots.delete(root);continue}
      if(root.closest("dialog:not([open])"))continue;
      const view=root.getBoundingClientRect();
      if(!view.width)continue;
      for(const card of root.querySelectorAll("[data-cover-url]:not([data-cover])")){
        const rect=card.getBoundingClientRect();
        if(rect.top>view.bottom+220)break;
        if(rect.right<view.left-300||rect.left>view.right+300||rect.bottom<view.top-220)continue;
        load(card);
        if(loading>=2)return;
      }
    }
  }
  function watch(root){
    if(!observed.has(root)){
      observed.add(root);
      root.addEventListener("scroll",pump,{passive:true});
    }
    roots.add(root);
    pump();
  }
  async function load(card){
    const url=card.dataset.coverUrl, key=url+"@"+card.dataset.version;
    ++loading;
    card.dataset.cover="pending";
    const target=card.querySelector("[data-cover-target]");
    try{
      if(!requests.has(key))requests.set(key,api(url).finally(()=>requests.delete(key)));
      const data=await requests.get(key);
      if(!data.jpeg)throw Error();
      if(!card.isConnected||!card.contains(target))return;
      const image=new Image();
      image.alt="";
      image.src="data:image/jpeg;base64,"+data.jpeg;
      await image.decode();
      if(!card.isConnected||!card.contains(target))return;
      target.removeAttribute("title");
      target.replaceChildren(image);
      const duration=card.querySelector(".hist-dur");
      if(duration&&Number.isFinite(data.seconds)&&data.seconds>0)duration.textContent=Math.round(10*data.seconds)/10+"s";
      card.dataset.cover="ready";
    }catch{
      card.dataset.cover="failed";
      if(target)target.title=document.documentElement.lang==="en"?"Preview unavailable. Click to open":"封面暂不可用，点击打开";
    }finally{
      --loading;
      pump();
    }
  }
  function release(root){
    for(const node of root.querySelectorAll("video,audio")){
      node.pause();
      node.removeAttribute("src");
      node.load();
    }
  }
  // A stable key preserves cards, scroll position and selection when filtering.
  function sync(root,items,key,create,update){
    const old=new Map([...root.children].map(node=>[node.dataset.row,node]));
    const retained=new Set(items.map(key));
    for(const node of [...root.children])if(!retained.has(node.dataset.row)){
      release(node);
      node.remove();
    }
    let cursor=root.firstElementChild;
    for(const [index,item] of items.entries()){
      const k=key(item),node=old.get(k)||create(item,index);
      node.dataset.row=k;
      update?.(node,item,index);
      if(node.dataset.cover==="failed")delete node.dataset.cover;
      if(node!==cursor)root.insertBefore(node,cursor);
      cursor=node.nextElementSibling;
    }
    watch(root);
  }
  window.addEventListener("resize",pump);
  window.addEventListener("focus",pump);
  document.addEventListener("visibilitychange",pump);
  function videoDuration(url){
    return new Promise((resolve,reject)=>{
      const el=document.createElement("video");
      const timer=setTimeout(()=>finish(0),15000);
      function finish(t){
        clearTimeout(timer);el.onerror=el.onloadedmetadata=null;
        el.removeAttribute("src");el.load();
        if(isFinite(t)&&t>0)resolve(t);else reject(Error("无法读取视频时长"));
      }
      el.preload="metadata";el.onloadedmetadata=()=>finish(el.duration);el.onerror=()=>finish(0);el.src=url;
    });
  }
  return {sync,watch,release,pump,duration:videoDuration};
})();
