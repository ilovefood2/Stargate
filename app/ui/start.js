const showTaskLog = () => window.webkit.messageHandlers.folders.postMessage("taskLog");
$("taskLogButton").onclick = showTaskLog;
$("imageTaskLog").onclick = () => {
  const job = window.imageLogID?.();
  if (job) window.webkit.messageHandlers.folders.postMessage("imageLog:" + job);
  else showTaskLog();
};

window.recoverActiveVideoJobs=info=>{
  if(state.recoveredInitialJobs||!Array.isArray(info?.active))return;
  state.recoveredInitialJobs=true;
  for(const id of info.active){
    if(typeof id!=="string"||state.activeJobs.includes(id))continue;
    state.activeJobs.push(id);
    addGenPlaceholder(id,"视频任务 · "+id.slice(-8));
  }
  if(state.activeJobs.length)startJobPolling();
};
state.catalogLoading=(state.catalogLoading||0)+1;
init().then(async()=>{
  state.initialized=true;
  installVideoDraft().catch(err=>toast(err.message,"error"));
  // Later health checks also recover jobs if the service starts slowly.
  await checkService();
  stargateBoard.recover?.().catch(()=>{});
}).catch(err=>toast("工作台加载失败 · "+err.message,"error"))
  .finally(()=>{state.catalogLoading--;syncGenerateButton();modelCheckup();});
