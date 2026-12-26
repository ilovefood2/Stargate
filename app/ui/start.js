const showTaskLog = () => window.webkit.messageHandlers.folders.postMessage("taskLog");
$("taskLogButton").onclick = showTaskLog;
$("imageTaskLog").onclick = showTaskLog;

init().then(async () => {
  const info = await api("/api/health");
  if (info.active.length) {
    state.activeJobs = info.active;
    info.active.forEach(addGenPlaceholder);
    startJobPolling();
  }
  syncGenerateButton();
});
