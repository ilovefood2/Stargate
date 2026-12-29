const showTaskLog = () => window.webkit.messageHandlers.folders.postMessage("taskLog");
$("taskLogButton").onclick = showTaskLog;
$("imageTaskLog").onclick = () => {
  const job = window.imageLogID?.();
  if (job) window.webkit.messageHandlers.folders.postMessage("imageLog:" + job);
  else showTaskLog();
};

init().then(async () => {
  installVideoDraft();
  const info = await api("/api/health");
  if (info.active.length) {
    state.activeJobs = info.active;
    info.active.forEach((id) => addGenPlaceholder(id, "视频任务 · " + id.slice(9,15)));
    startJobPolling();
  }
  syncGenerateButton();
});
