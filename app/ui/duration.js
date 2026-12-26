// Automatic timing is opt-in. Only submit the scene description and media
// identifiers to the app's local service. The service also resolves at submit.
const durationSelect = $("duration");
const autoOption = durationSelect.querySelector('option[value="auto"]');
const timingHint = document.createElement("div");
timingHint.id = "durationHint";
timingHint.setAttribute("role", "status");
timingHint.hidden = true;
durationSelect.after(timingHint);
let timingTimer,
  timingRevision = 0;
function scheduleTiming(delay = 0) {
  clearTimeout(timingTimer);
  const rev = ++timingRevision;
  timingHint.hidden = durationSelect.value !== "auto" || state.mode === "viggle";
  autoOption.textContent = "自动";
  if (timingHint.hidden) return;
  const prompt = $("prompt").value.trim();
  timingHint.textContent = prompt ? "正在估算…" : "输入提示词后自动估算";
  if (!prompt) return;
  timingTimer = setTimeout(async () => {
    const body = { mode: state.mode, prompt };
    if (state.mode === "ref2v") {
      const refs = state.refAssets;
      body.refs = {
        videos: refs.videos.map((v) => ({ video: v.path, audio: v.audioPath || null })),
        audios: refs.audios.map((v) => v.path),
      };
    }
    try {
      const plan = await api("/api/duration", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (rev !== timingRevision) return;
      autoOption.textContent = "自动 · " + plan.seconds + " 秒";
      timingHint.textContent = plan.reason;
    } catch (e) {
      if (rev === timingRevision) timingHint.textContent = "暂无法估算，提交时重试";
    }
  }, delay);
}
durationSelect.addEventListener("change", () => scheduleTiming());
$("prompt").addEventListener("input", () => scheduleTiming(900));
$("prompt").addEventListener("change", () => scheduleTiming());
function restoreTiming(job) {
  // Reusing a work replays its concrete duration, even if the local model changes.
  const sec = Number(job.seconds || job.length / 24);
  durationSelect.querySelector("[data-replayed]")?.remove();
  if (Number.isFinite(sec) && sec > 0 && sec <= 15.1) {
    let chosen = [...durationSelect.options].find((v) => Math.abs(Number(v.value) - sec) < 0.02);
    if (!chosen) {
      chosen = new Option(sec + " 秒 · 复用", String(sec));
      chosen.dataset.replayed = "1";
      durationSelect.add(chosen);
    }
    durationSelect.value = chosen.value;
  }
  scheduleTiming();
}
