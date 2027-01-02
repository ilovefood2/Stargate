# Changelog · 更新日志

[English overview](README.md) · [中文使用指南](README.zh-CN.md) · [GitHub Releases](https://github.com/ilovefood2/Stargate/releases)

## 2.53.5 · Build 105
- H3 image and video sampling on pre-13 CUDA runtimes now selects PyTorch SDPA on the model itself, before the sampler can use the checkpoint’s preferred Kitchen INT8 attention. CUDA 13 keeps its existing backend. The selected checkpoint, precision, node and review steps stay unchanged.
- The job log records the SDPA selection and distinguishes an insufficient driver from a missing device. This update does not resubmit failed jobs.
- 修复 CUDA 12 上 H3 图片和视频采样仍可能调用不兼容的 INT8 注意力内核的问题。改用模型级 PyTorch SDPA，保留所选权重、精度、计算节点和确认流程。任务日志会单独标明驱动版本过低。

## 2.53.4 · Build 104
- This combined release includes Director and local MAGI-2 streaming from builds 93–102, plus the CUDA diagnostics and task log checks from build 103 and the 2.48.1 stable release. Use the full version number to distinguish the two Build 104 packages.
- Director can plan a film or series from a brief, keep actors consistent across inserts and time dialogue and reactions. Review model, compute and any paid work before generation. See the [Director guide](DIRECTOR.md).
- 合并 B93 至 B103 的自动导演、运镜与对白、MAGI-2 本机流式推理，以及 v2.48.1 的 CUDA 故障诊断和任务日志检查。两个安装包均标为 B104，合并版的完整版本号为 v2.53.4。

## 2.53.3 · Build 103 (local development)
- CUDA failures now retain bounded, privacy-safe diagnostics before remote cleanup. The log distinguishes H3 image text/conditioning/model/sampler/VAE stages, recognized error categories, safe dtype/shape details, best-effort allocator memory, known public traceback frames, and abrupt process exits. Unknown exceptions remain unknown. Raw exception messages, source paths, private prompts, media and credentials are never emitted by the diagnostic protocol.
- The existing task log and job usage report retain the original diagnostic even if cleanup or later transport fails. Existing explicit approval, cancellation, cache reuse and cleanup handling stay intact. No automatic retry.
- 云端CUDA失败记录具体阶段、错误分类、可安全披露的显存/类型/维度及已知公共调用位置；不记录原始异常文本、个人路径、提示词与凭据。进程异常退出不推断OOM；保留原诊断及清理状态，不自动重投。

## 2.53.2 · Build 102
- 反应近景起落景别相同时，默认稳住机位，保留指定推拉。侧面构图保持近眼焦点。对白按完整对话和听者反应设计语气与停顿。
- Hold matched reaction close-ups, respect requested camera motion and adjust focus for profile views. Plan speech as exchanges.

## 2.53.1 · Build 101
- Gemini 长篇编排允许一次请求等待更长时间，保留取消与超时，不在后台重复消耗订阅额度。
- Gemini receives a longer response window for long-form scripts. Cancellation remains available and no retry is issued automatically.

## 2.53.0 · Build 100
- 自动导演从物件特写回切时，在同场同机位、同造型且支持首帧的文生视频中可沿用插镜前的人物末帧。核对页列出取帧来源。明确硬切、换场和续作批次边界不会借用旧帧。
- Director can return to a previous camera setup across an insert using an earlier actor frame from the same reviewed batch.

## 2.52.2 · Build 99
- 指定音轨时按实际停顿安排口型，去除与对白冲突的闭口指令。极小两步预览提示彩斑风险。
- Supplied audio no longer forces silent mouths. Tiny two-step previews show a color-artifact warning.

## 2.52.1 · Build 98
- 移除旧版 GPT-6 Astra 选项。保留 GPT-6.3 Astra 和 Gemini Carbon。外部 Agent 入口明确标记手动交接。
- Removed the legacy GPT-6 Astra choice and added a direct link to the manual external-agent editor.

## 2.52.0 · Build 97
- MAGI-2 本机 INT8 和 W4A8 改用独立的骨干双缓冲，按路由预读专家。增加 Metal 解码，保留原模型的码表、旋转与缩放。快速测试按钮使用 352p、12.5 fps 和 4 步。
- Local MAGI-2 INT8 and W4A8 now separate dense staging from routed expert reads and decode packed weights on Metal. Cloud approval and model choice remain independent.

## 2.51.1 · Build 96
- 自动导演结合画幅、帧率、工作流和原生声音能力编排。订阅确认时展示本次发送的拍摄参数。
- 增加固定机位转焦、跨镜造型与说话人描述、场景光源连续性和对白时间估算。详见[导演案例](DIRECTOR.md)。
- The director now plans against actual capture capabilities. Added rack focus, consistent cast descriptions and scene lighting, and time for scripted lines.

## 2.51.0 · Build 95
- 自动导演按剧情转折安排机位、视线、推近和停留，在生成前分开表演笔记、环境声、对白与旁白。长镜中台词只编排一次。
- 修正原生 H3 视频分词器缺失对白标记的情况。保留原始词表和图片分词路径。
- Automatic direction separates camera and performance cues from speech before generation. Native H3 video tokenization recognizes dialogue markers even when the tokenizer sidecar is missing.

## 2.50.0 · Build 94
- 自动导演按剧情决定片长。新增分集制作、剧本存档、续作、表演调度和本机抽帧检查。
- 导演助手支持本机模型、ChatGPT 和 Google 订阅客户端。GPT 与 Gemini 不使用按量 API Key。
- MAGI-2 三种精度及其他视频模型根据权重、运行环境、资源和许可检查可用性。保留所选模型和设备。
- Automatic series, optional duration, continuity, acting cues and sampled motion checks. New subscription client choices and device-independent model selection.

## 2.49.0 · Build 93
- 自动导演从一段描述完成编排、逐镜生成、末帧承接与整片合成。可选分镜编辑支持单镜返工、动作锚点和本机逐帧构图。
- Director turns a brief into a rendered sequence with cuts or last-frame continuity. Optional editing supports retakes, timed guides and local digital framing.

## 2.48.1 · Build 104
- Public stable-branch maintenance: bounded privacy-safe CUDA failure diagnosis, precise H3 image conditioning/denoising/VAE stages, known error categories and numeric details, known public call frames, best-effort allocator/device memory, and verified exit/signal if the process terminates without an exception record. Unknown exceptions and SIGKILL are not automatically labeled OOM.
- Preserve the original diagnosis separately from cleanup/transport status in the existing task log and structured job report. Never retain raw exception text, source paths, input prompts, private media or credentials. No automatic retry or change to model/compute/approval behavior.
- CUDA远端错误日志增强：明确阶段、可核验错误类别、公开调用位置、显存及安全类型/尺寸信息。未知错误和退出信号不推断OOM；原诊断与清理失败独立保留。无原始异常、私密素材或提示词，无自动重投。
- Verified with offline worker, SSH runner, signed app bundle, synthetic task-log/report and general regression tests. No actual paid GPU inference or claim that specific prior inference errors are fixed.

## 2.48.0 · Build 92
- 在作品库打开「作品批量管理」，或在图片库打开「图片批量管理」。可按缩略图多选、按住 Shift 连选、全选当前结果或反选。更改搜索条件会清空选择。
- 确认前可核对所有选中的作品。每件作品的文件夹、生成参数和日志一起移到访达废纸篓。可停止后续操作，未移走的作品保留选中，失败原因逐项显示。素材库原件、模型和外部另存的副本保留。
- Open **Manage works** in the video gallery or **Manage images** in the image gallery. Select thumbnails, Shift-click a range, select all results or invert the selection. Changing the search clears the selection.
- Review selected works before moving their folders, settings and logs to Finder Trash. Stop after the current item or inspect errors on individual cards. Source assets, models and separate external copies stay in place.

## 2.47.0 · Build 91
- 外部视频可选原生 2×、1080p、2K、4K 或 8K。Mac 应用把成片另存到原视频旁，保留作品库副本，重名自动编号。「强化状态」可查看进度和保存结果。
- 本机 RelayVSR 分段、分块处理。中断后点「续跑」并重新选择原文件，可复用已校验的进度。右键超分按环境列出可用模型，修正 SeedVR2 MLX 空元数据识别。
- External video exports now offer native 2×, 1080p, 2K, 4K and 8K. The Mac app saves a separate copy next to the original, numbers duplicate names and keeps the gallery copy. Open **Upscale status** to track jobs and find the output.
- Local RelayVSR processes overlapping tiles and segments. Select **Resume** and reselect the original file to reuse verified work. The upscaler picker reflects the selected environment and recognizes SeedVR2 MLX weights with null metadata.

## 2.46.1 · Build 90
- 作品库新增「外部视频 2×」。选择文件后，RelayVSR 按当前运行环境放大，原文件保持不变。分镜底部新增「批量改参数」，可修改选中镜头的时长、种子和衔接方式。
- Choose **External video 2×** in the gallery to upscale a file with RelayVSR in the selected environment. The original stays unchanged. Use **Edit selected** in the storyboard footer to set duration, seed and continuation for selected shots.
- 分镜确认页新增「已核对本批全部镜头」，可整批或逐镜勾选，实时显示已核对数量。每次核对从未勾选开始，仍需单独确认上传和使用付费算力。
- Review model licences for all required shots in one step or adjust individual shots. Split segments count once per original shot. Selections reset on every review and never submit a job.

## 2.46.0 · Build 89
- Portable storyboard model retargeting: retain the original preset as an optional restore point, choose the current compatible model/mode and sampling, and review actual per-shot conditioning and exact output before the normal single batch confirmation. Preserve independent cuts and never silently change the model, node, source references or approval.
- Use native H3/Sulphur/LTX timed conditioning when available. Endpoint-only workflows explicitly split at adjacent anchors, review editable segment prompts and remove one shared boundary frame. Verify raw and final frame count, FPS, canvas, silent output, and total joined timeline; preserve raw renders and the original anchors.
- Support explicit first-frame, text or appearance-only conversions when a target cannot use timed guides. Show omitted anchors, acknowledge loss, and explicitly review cross-FPS frame/time mapping when necessary. MAGI-2 native audio is discarded locally in a converted timeline; unsupported fractional-rate, source-editing and hardware routes remain clearly blocked. Existing license and upload/compute reviews remain mandatory.
- Saved projects can retain a changed target while keeping the original import preset. Offline native UI, real resolver, normalized CUDA packet, mocked worker conditioning and synthetic exact-frame queue tests; no claim of live GPU visual quality.
- 便携分镜导入后不再锁定模型；按当前模型明确核对关键帧、兼容转换、画幅与实际时长。保留原始预设，标准 H3/Sulphur/LTX 保留定时引导，首尾帧模型可按真实锚点分段去重，有损参考或变帧率须主动确认。保留原节点、付费审批与许可，不自动提交。

## 2.45.2 · Build 88
- Portable storyboard retains its original full generation preset, separately from the current model and runtime. Show the imported model and settings, block mismatched submission, and offer explicit **Restore imported settings** without altering any shot prompt, seed, anchor or cloud connection. Saved portable storyboard projects carry the original preset; legacy projects without it can reimport their original ZIP without duplicating media.
- If a catalog refresh delays applying the approved import, retain the imported local shots and anchors and let the user restore the exact preset. Catalog reloads preserve the most recent compatible selected model and its controls; an unavailable exact selection is not silently switched to another model.
- For independently timed imported anchors, replace the global chain-last-frame checkbox with an explicit no-cross-cut note. Each shot's existing endpoint/timed references remain untouched; regular storyboard carry functionality is retained.
- 修复便携分镜参数与工作台漂移问题，显示原始模型和完整参数，一键恢复，不重导关键帧、不切换节点、不生成。模型目录异步刷新保留用户最新合法选择，缺失的精确模型不会偷偷退回其他模型。独立锚点分镜不自动接前一镜末帧，保留硬切。

## 2.45.1 · Build 87
- Independent storyboard queues for verified physical SSH nodes. A foreign H100/A6000 batch no longer locks another window's local import/editor. A shared node remains serialized by pinned host/GPU identity and the existing remote cache/render lock.
- Private per-workbench verified SSH profile snapshots; probing a different node no longer overwrites another window's profile. The initial compute selection remains local and the exact approved target is rechecked.
- Cross-version support: keep the legacy active journal untouched; verify the existing renderer's private pinned endpoint/GPU before running an independent batch. Unknown legacy scope blocks admission, not local editing. Old clients cannot follow a new scoped queue or auto-replay prior tasks.
- Stable batch-specific receipts, progress, cancellation and archived terminal records; a lost response is reconciled or its still-unsubmitted ticket is abandoned, never resent. Foreign records cannot take over the draft or cancel another window's task.
- 修复不同物理云端节点的分镜批次互相锁定：允许独立窗口本机导入和编辑；同节点仍串行，未知旧版节点阻止提交而非导入。独立SSH配置及按批次核对回执，旧版运行不被中断，不自动重投或切换节点。

## 2.45.0 · Build 86
- Import a bounded portable storyboard ZIP (manifest + per-shot still PNG anchors) through a local preview and explicit apply. Set model, mode and full creative settings without changing the saved cloud connection; no inference, upload, gated downloads or payment approvals on import.
- Supported first/last routes: H3 FL2VA, Wan VACE and LTX 2.5. LTX 2.5 supports 2–5 precisely timed conditions per shot at native 24 fps. The final anchor conditions the sampler's final native frame; retain the exact requested output frame count. Aspect-fit references to the requested crop-only export before padding to the native sampling canvas. Anchors guide the model, not a pixel-exact result.
- Freeze each independently anchored shot in one reviewed batch. Do not split or silently replace an explicit timed reference. Verify actual output frame counts, speed and applicable dimensions before proceeding and before reporting merged success. LTX 2.5 outputs silent video; preserve original audio separately using a local edit.
- 新增便携分镜 ZIP 的本机核对与明确导入；每镜独立关键帧、精确帧数、单次批量费用与上传确认。不自动换节点或下载受限模型；支持 H3、VACE 首尾帧和 LTX 2.5 2–5个非等距时序锚点。合并检查实际帧数，锚点不是逐像素生成保证。
- Verified with local archive parsing, native UI and synthetic batch/FFmpeg checks; actual gated LTX 2.5 GPU visual quality and performance remain unverified.

## 2.44.2 · Build 85

- 视频提示词工具采用带图标的高对比按钮，导入和导出入口始终可见。预览中可核对模型、预设环境和采样设置，编辑导入的提示词，再选择应用或放弃。
- Separate prompt actions from preset review. Keep import and export visible when the composer is collapsed, show the editable prompt alongside the pending settings, and retain explicit confirmation before applying.

## 2.44.1 · Build 84
- Make imported full-generation settings explicitly pending in both video and image workbenches. The original model, prompt and media remain unchanged until the user selects **Apply full settings** and confirms; the preview can be discarded without changing the existing draft.
- Block new render submission from a pending preview, including MCP and storyboard paths derived from the current video form. The active queue and existing jobs are unaffected. Hide LTX 2.5-specific controls when a different model is selected.
- 参数导入后清楚标记「尚未应用」；应用完整参数或放弃预览后才可生成，取消不改变原工作台。不自动切换节点、不上传素材、不接受许可或费用确认。修复旧 LTX 模型中误显示 2.5 专属参数的问题。

## 2.44.0 · Build 83
- Integrate official LTX 2.5 22B Distilled native pipeline, fixed BF16 8+3 denoise, 24 fps, text/first image/first-last/timeline keyframes, two-stage native 1920×1088 with exact crop-only 1920×1080. Standard existing Hyperstack CUDA only, guarded disk/CPU offload. SHA-pinned 71.12 GB licensed checkpoint is preloaded by authorized users; no automatic gated download.
- Official Hugging Face license and token-setting links, interactive node login/preload guidance, explicit read-only gated metadata access and preloaded-size check. The app never accepts terms or stores/transmits authentication tokens. Paid submission still requires the ordinary explicit upload/cost confirmation; MCP can only stage and request it for the exact node/model. Universal portable presets include LTX parameters without media or consent.
- 新增 LTX 2.5 原生双阶段 1080p 精细化，24fps 无声、8+3 固定步数，支持首尾和时序关键帧、BF16 磁盘/CPU offload。授权、节点预置与费用核对分开，应用可打开官方页面由用户本人接受条款，不能自动获取受限模型或代为确认。
- Offline source, packet, real Mac UI, synthetic crop and mock pipeline validation. The new gated checkpoint has not been downloaded or live GPU-tested; 48GB performance is not guaranteed.

## 2.43.0 · Build 82
- Integrate official Apache-2.0 Wan 2.2 TI2V 5B for text or one starting image on compatible standard CUDA GPUs, including 48GB-class A6000. 20 pinned components (34.20 GB), native 24 fps, 1280×736 native HD and optional 1280×720 crop without upscale; no local weights required.
- MCP discovers cloud model IDs, stages exact Wan2.2 draft parameters, and requests the existing in-app review for the explicitly selected Hyperstack GPU. The normal manual upload/cost approval remains mandatory; no automatic node selection, rental, or cloud submission. Optional private per-process profiles avoid replacing another window's pinned node.
- Import and export a single versioned full generation preset across video and image model families, including H3, MAGI, Wan, LTX, VACE, swap, Qwen, H3 Image, Ideogram and MOSS. Exact model/mode and applicable controls are restored after explicit review. No media references, local paths, provider credentials, node IDs or prior consent; legacy Wan2.2 preset import remains supported.
- 添加 Wan 2.2 TI2V 5B 原生高清文生/首帧生视频，标准 CUDA、A6000，按需下载固定权重。MCP 在独立会话中核对同一模型与显卡，仅请求原有云端人工确认，不自动提交；所有视频与图片模型通用完整 JSON 参数导入/导出，素材、云端连接及付款授权保持独立，兼容原 Wan2.2 专用格式。
- Offline backend/GUI and mock cloud protocol validation; real GPU outcome is not a release prerequisite or guaranteed.

## 2.42.0 · Build 81

- 所有视频生成模型均可使用分镜工作台。支持小数秒，长镜自动分段，逐段核对后按原速拼回同一镜。取消固定镜头数和自动合并总时长上限。短镜头按帧输出，换人不会为补帧多截取原片。
- Queue storyboards with H3, Sulphur-3, HyperFlow, MAGI-2, both Wan families, LTX and Hunyuan. The review shows per-segment seeds, model downloads, silent output and chargeable jobs. See [runtime and continuity notes](MODEL_ROUTES.md#分镜排队--storyboards).

## 2.41.0 · Build 80

- 专家模式新增 Wan 2.1 · VACE 14B，支持文生视频、首帧、首尾帧和参考生成。确认云端任务后，节点按需下载并校验约 75.14 GB 权重。支持引导视频与黑白视频蒙版，输出 16 fps 无声视频。
- Select Wan 2.1 · VACE 14B in the video workbench. Keep the selected runtime and review the exact inputs before a node downloads the pinned checkpoint. [Modes, controls and model details](VIDEO_MODELS.md#wan-21-vace-14b).

## 2.40.0 · Build 79

- 图片生成新增 MOSS-Image SFT。所选环境决定在 Mac 使用 MLX 8-bit，或由标准 CUDA 节点下载并验证官方 BF16 权重。文生图支持中英文、排版 JSON、种子、步数、CFG、负面提示词和批量生成。
- [模型与运行环境 / Execution matrix](MODEL_ROUTES.md) · Preserve the selected runtime on model changes. Route supported image, video and upscaling jobs to the reviewed node, including RunPod and Modal workbench jobs.
- Run [OpenMOSS] on Mac(https://github.com/OpenMOSS/MOSS-Image) text-to-image via the independent [MLX implementation](https://github.com/felix-ab/moss-image-mlx) and the [8-bit SFT weights](https://huggingface.co/VisualInference/MOSS-Image-SFT-MLX-8bit). Mac inference uses 16 verified files offline. CUDA nodes independently fetch the official 18-file model snapshot after confirmation. No weights are bundled.
- On Apple silicon with uv and hf installed, run `bash app/setup_moss.sh /path/to/project [absolute-model-folder]` from the source checkout. The script installs a separate Python environment in the project runtime and downloads about 14.06 GB. The default model path is `/Volumes/Data/models/MOSS-Image-SFT-MLX-8bit`. If you choose another folder, select it in Model Paths. Start with 1024 × 1024, 50 steps and CFG 3.

## 2.39.13 · Build 78

- 专家模式新增「Sulphur-3 · BF16」统一选项。文生视频、首帧和首尾帧使用 FL2VA，参考生成和 H3 换人切至 Ref2VA。本机也能看到云端入口，提交前需配置 Hyperstack 标准 CUDA 并确认模型许可。
- Enable expert model options immediately when switching out of simple mode. Sulphur BF16 follows the active H3 mode and loads only the selected checkpoint on a reviewed Hyperstack job. Local Q4_K_M retains its original FL2VA modes.

## 2.39.12 · Build 77 (local)

- Preserve the installed B77 video encoder and character sheet recovery sources.

## 2.39.11 · Build 76 (local)

- 未完成分栏可在完整预览后手动确认左侧候选。仅限姿态或脚踝关键点不确定、可核对为单人且面朝左侧的图。原图与排版后的图都会检查轮廓、人数、朝向及明显错误。确认后另存三栏恢复记录，只需续生成背面。原任务保留。
- 全身构图指令不再强制穿鞋。Wan 和 LTX 的本机文本编码器改为逐层加载。
- Review uncertain left profiles without resampling approved views. Preserve requested footwear. Stream local T5 blocks to limit memory usage.

## 2.39.10 · Build 75
- Restore Last Settings and Review unfinished panels are independent, full-width responsive rows in the Image workspace. Either action can appear without changing the other action's width; resume remains explicitly cancelable.
- Restoring prior cloud image parameters does not restore a stale node, credentials or paid consent. Clearly identify the missing image-mode runtime and point to its configuration, retaining the prompt, references and settings without changing video compute or submitting any job.
- 图片生成的「恢复上次任务参数」及「查看未完成分栏」各自恢复完整宽度，适配紧凑窗口、双语及深浅主题。恢复云端图片参数后若当前模式尚未配置环境，明确指引配置独立的图片运行环境，保留任务参数，不改变视频计算资源或自动提交。
- Verified with offline browser and real WebKit layout tests; no paid inference.

## 2.39.9 · Build 74
- For uncertain rear-view pose landmarks, check a separate Vision person-instance count and two differently sized full-height inspection crops. Only use independently agreeing, mapped complete limb landmarks consistent with available original joints; preserve existing orientation, person count, foot, edge and actual-output acceptance. Retry prompts improve visibility of the back, legs and heels without removing character traits.
- Privately retain the approved original and framed panels, current failed candidates, integrity receipts and attempted seeds for unfinished sheets on the Mac. Explicitly review them, restore unchanged settings and continue only remaining views with new seeds and a fresh cost/upload review. No prior view is silently rerendered; no history opens automatically. Completed tasks remove their own recovery copies; older retained checkpoints can be explicitly reviewed or removed.
- A user may visually approve an uncertain rear candidate only after three earlier views passed. Independent single-person, no-face/known wrong direction, no-clipping and complete actual-frame checks still apply; explicit human confirmation is required. Assemble a separate, marked manually reviewed complete image locally. No new GPU inference and no automatic acceptance of missing posture.
- 背面视觉检查增加独立单人物分割和两个不同宽度的全高裁窗，只有关键点独立一致才自动使用；保持原人体边缘、脚部、人数与朝向检查。未完成任务保留本机私有分栏与失败候选，可主动查看、恢复原参数，只重做缺失栏并使用新种子及新的云端核对，不默认显示历史结果。对明确无构图错误、仅背面姿态未识别的候选，须用户看原图并确认完整单人背面，Mac 再做边缘与真正成品检查，本机合成单独并标识人工核对的作品；不新增付费调用。旧版已清理的候选不可恢复。
- Offline synthetic geometry, real serialized cloud packet and local workbench checks; no paid real inference.

## 2.39.8 · Build 73
- Ideogram 4.6 dev is now an explicit native CUDA image model in the Image workspace, using its independent Hyperstack or DeepInfra SSH runtime and preloaded, legally authorized original weights. Local text-to-image is unchanged; cloud supports text or reference edits. The non-commercial model license or separate permission must be confirmed. Cache presence is checked read-only before the paid review and again before uploading inputs; the worker verifies exact SHA-256. No automatic gated download, local weight transfer or access bypass.
- Prevent silent substitutions between selected Qwen/H3/Ideogram and a different native tela model. Label hosted DeepInfra Qwen Image 3.0 Pro as the actual hosted model and disable H3 access through that unrelated API. Keep custom MLX weights local unless their exact compatible cloud model is supported. A model/provider compatibility guide documents the real supported routes and constraints.
- Ideogram 4.6 dev 支持独立的 Hyperstack / DeepInfra SSH 原生 CUDA 图片运行环境，允许文生图与参考编辑，须按原版非商业许可或另获授权预置远端三份权重。提交确认前及上传前只读核对，推理前校验文件哈希。不自动上传本机 gated 权重或绕过访问限制。明确不匹配的模型/平台，不偷偷换成 H3 或托管 Qwen；实际兼容矩阵见使用指南。
- Offline synthetic and mock protocol verification; no actual paid generation or gated-model transfer.

## 2.39.7 · Build 72
- MiniMax H3 Image joins the existing Hyperstack standard CUDA four-view sheet workflow: separate image runtime, six-step per-view image generation or reference edits, one scoped upload/time-cost review for up to twelve renders, the same raw/output pose checks and adaptive local assembly. No new GPU allocation or silent retries on transport failure. The model's distinct pinned license is available locally; confirm actual user and GPU-node locations and permitted use. No model files are bundled.
- Distinguish a Hyperstack node with only a system disk and no independent scratch volume from an unmounted/ambiguous volume. Fail closed before uploading or downloading weights; do not mount, format, attach or silently fall back to the system disk.
- MiniMax H3 Image 人物设定图支持 Hyperstack 标准 CUDA；每栏 6 步、原参考和生成视角依次衔接、一次确认最多十二次生成，Mac 执行原始图及成品检查和自适应版式。须核实实际使用地与节点所在地并接受独立模型许可。不会自动申请 GPU、网络失败重投或附带模型权重。
- 新增只检测到系统盘、未配独立临时卷的准确诊断，保留只在验证独立盘后提交的保护，不自动挂载、格式化、附加卷或降级写系统盘。离线合成素材、模拟云端包与 UI 回归验证；未执行实际付费推理。

## 2.39.6 · Build 71
- Broad character sheets support default-enabled, user-controllable auto-fit. The now-visible Wide 2048×864 and Extra-wide 2048×640 options preserve whole-frame content when a narrow column cannot safely fit wings or broad outfits. Entire accepted source frames are resized at an exact aspect ratio and receive only neutral-gray margins when needed, not invented anatomy or a crop that hides clipped content.
- Preserve approved raw panels within the current job; adapt or reframe prior accepted views locally if a later view needs a wider layout. No repeated GPU render for already approved views. The requested size and raw generation scope do not change after cloud confirmation; actual sheet assembly size may change when auto-fit is enabled. A fixed layout that is geometrically impossible fails early with useful guidance.
- Person count, orientation, head/foot and actual-output checks stay in force; raw clipped anatomy cannot pass through padding. Record actual output dimensions and adaptation/padding in a small layout receipt; preview, reference splitting and restore remain correct. No new private failed-panel retention.
- 人物设定图宽分栏选项实际可见，并新增默认可关闭的自动适配及2048×640超宽分栏。宽体人物保留整个已经通过原图检查的画幅，只进行等比缩放和必要的中性灰留白；不生成补边人体、不重复已通过的GPU视角。后续栏变宽时本机重排此前通过的分栏。成品显示实际尺寸/留白，恢复原请求参数；固定画幅几何上不可能容纳时提前提示。
- Verified using synthetic actual-pixel tests, offline UI and mocked cloud packets; no live paid inference.

## 2.39.5 · Build 70
- The assistant's attachment tray is an editable session draft even when the current model is text-only. DeepSeek V4 Pro explicitly identifies its limitation; a visible switch to DeepSeek Flash (vision) keeps the prompt, names, referenced workbench slots and checked items. No implicit upload or clearing of selections when switching.
- Prevent sending selected media or unresolved media references to a text-only model. Explicitly check referenced attachments; distinguish image/video slot numbers, including original workbench aliases, and retain useful missing-reference warnings. Pro rejects image requests before credential access or network transport.
- Remote requests containing media now review destination, selected item names/counts, video frame budget, and upload/billing implications before any send. Decline without uploading. The same existing limits apply: up to 12 attachments, 4 videos, 6 frames per video and 16 total images/frames; original video/audio/path metadata not transmitted. The session attachment tray is not auto-persisted on close.
- AI 助手附件可在文字模型中暂存、勾选。V4 Pro 明确不支持图像；一键切换支持视觉的 Flash，保留提示词、名称、引用和勾选。文本模型不会静默省略附件，未勾选/失效引用有明确提示；支持原工作台编号。远程含媒体的请求先核对上传目标、附件及费用，无需上传原视频或音频，关闭窗口不自动留存附件。
- Tested with synthetic media and offline/mock requests; no actual paid API request.

## 2.39.4 · Build 69
- Character sheets isolate recognized multi-view layout directions from each single-view render, preserve the original prompt and appearance/wardrobe details, and avoid passing both an original front reference and its derived portrait unnecessarily. Duplicate-person retries switch the accepted subject reference strategy, without dropping designated wardrobe inputs or relaxing person-count, pose or cropping checks.
- Optional 2048×864 wide character sheet (four 512×864 columns) for broad wings, costumes and props, with correct orientation geometry, preview/crop mapping and cloud packet sizes. Existing layouts remain the default; no automatic layout change.
- Shared storyboard batches owned by another workbench instance no longer register its leaf jobs in the current window or falsely report them failed. The UI labels external progress, keeps actual batch state and explicit stop controls, and treats unknown local status as unverified, never resubmitting. Terminal records are re-read under the project lock before interruption recovery. Cancellation waits for current-job cleanup and stops later shots.
- Fresh image workspaces don't select a historical result or automatically display the previous failed task as the current error. View gallery/history, restore settings or inspect logs explicitly; real current job completion continues to show actual results.
- 人物设定图单栏移除可识别的多视图排版指令，保留原始提示词及服装细节，避免重复传入同人物原正面图和其派生特写。重复人物重试改换参考策略，不放宽人数、构图及姿态检查。新增可选 2048×864 宽分栏（四栏各 512×864），原默认尺寸不变。
- 修正跨窗口共享分镜把外部叶任务误当本窗口任务的问题，明确标示其他窗口、保留共享批次及停止控制；未知状态不等于失败、不自动重投。活动批次结束时重新读锁内记录，取消等待清理再停止剩余任务。初次打开图片工作台不强行显示旧结果/失败，历史、恢复、日志入口保留。
- Offline synthetic and mocked-packet tests only; no live paid inference.

## 2.39.3 · Build 68
- Character-sheet full-body views now render on a wider 2× column-width working canvas, explicitly request generous head, foot and side margins, and adapt the framing prompt to previous quality failures. The native checker first verifies the complete raw silhouette, ankles and orientation; an aspect-preserving crop uses original pixels only and the actual cropped output must pass the existing full-body quality checks. Later rotations use the accepted wider reference. Cropped/missing anatomy is not padded, and incomplete sheets are never published. The final four-column dimensions and existing retry/cost confirmation limits are unchanged; wider inference may take longer. Offline synthetic and packet tests, no live paid GPU inference.
- Storyboard import is always visible in the editor/status header, including compact windows and completed or failed batches. Reopening a storyboard with a terminal batch defaults to editing; its record is available via View last batch. Importing a new draft never changes a persisted batch; running/reviewing batches visibly lock editing. MAGI-2 and independent video models no longer hide the editor/import; unsupported batch workflows cannot queue until a compatible H3 model is selected.
- 人物设定图：全身使用双倍分栏工作画布、明确留白及针对失败原因重新取景。原图通过头脚、完整轮廓与方向检查后等比裁切，对实际分栏再次检查；后续旋转沿用已通过的宽幅参考。不会补边掩盖裁切或发布不完整成品。原最终尺寸、重试次数和费用确认不变，单次生成可能更久。本次未进行真实付费推理。
- 分镜：编辑和批量状态页顶部常驻导入入口；完成/失败后重新打开默认编辑，通过「查看上次批次」看记录；活动批次显示进度和锁定原因。独立模型仍可导入、编辑，未适配批量的模型须选择兼容 H3 才能排队。

## 2.39.2 · Build 66
- Release preflight: identify exact LTX 2B v0.9 RAIL-M research-only snapshot; include model-source/license notices; enforce explicit permitted-country and use confirmations for Sulphur-3/HunyuanVideo, and academic/research confirmation for LTX. No weight files shipped.
- Storyboard bulk settings: fill only selected generation shots, choose duration/seed/continuation separately, keep explicit overrides by default or opt into replacement. Fixed/increment/random/follow seeds and explicit/follow duration remain editable before a batch is reviewed.
- Per-shot automatic last-frame continuation decodes the preceding selected successful clip's actual final usable frame. Text generation becomes H3 first-frame generation; References use the decoded frame as an additional composition reference. Fixed 22/39/56-frame overlap is distinct, and explicit Off overrides global chaining. Actual decoded frame count/index and FPS are recorded when known. No change to an active batch or automatic paid submission.

## 2.39.1 · Build 64 (development / 开发版)
- Confirm a whole storyboard once, with a frozen ordered list, model/download scope, fixed GPU/node, references (including explicitly scoped previous-shot continuation), timeout and cost estimate.
- Project-owned queue persists independently of the storyboard window. Progress, stop after current, cancel current/remaining and fail-closed continuation are visible. Interrupted service sessions preserve status without automatically resubmitting ambiguous paid work.
- Standard Hyperstack/DeepInfra SSH and local queues supported; dynamic or native tela allocations still require individual review. Shared Markdown context is not a separate shot when explicit shot headings are present.
## 2.39 · Build 63 (development / 开发版)
- Add explicit video model selection for Wan 2.1 1.3B and LTX-Video 2B (local MPS and reviewed Hyperstack CUDA), original HunyuanVideo 13B (80GB-class cloud only), and Sulphur-3 (Metal Q4 / cloud BF16).
- Independent parameters, exact pinned SHA256 snapshots, local integrity markers and cloud scratch-space preflight. Silent Diffusers output preserves the model's native frame rate. Territorial license attestation is never persisted.
- Inference on a real GPU is not claimed by the offline contract tests.

## 2.38.5 · Build 62 (development / 开发版)

**English** — Character-sheet reference inputs now have explicit identity, front, left, back and wardrobe roles. A known generated sheet can be split at its exact four-panel geometry; arbitrary imported sheets require the user to select and preview single-person crops. Crops create draft references without editing or removing the originals. Local geometry preflight rejects references where multiple faces or poses are detected before a paid cloud review. Front/profile/back generation uses the corresponding designated views and the already-approved portrait/front result where appropriate, without requesting a composite. A quality retry for duplicated subjects may switch to a single designated reference within the prior attempt/time approval; wardrobe references are not silently dropped. Existing four-view validation and complete-sheet-only publishing are retained. No live paid inference was run for this change.

**中文** — 人物设定图参考图新增脸部身份、正面、左侧、背面、服装角色。已生成的 Stargate 设定图可按准确版式一键拆成四栏；其他来源合图由用户明确拖选单人视角、预览并应用裁切，原素材及作品不修改、不删除。云端费用确认前在 Mac 检查参考图，检测多脸或多姿态时提示先分栏。正面及旋转视角沿用已检查结果和明确指定的对应视角，不生成拼图；重复人物的质量重试可在已确认次数和时限内改用单张明确参考，不擅自丢弃服装参考。原四栏构图/方向/脚部质量检查与完整设定图保存条件不变。本次未运行真实付费推理。

## [2.38.4](https://github.com/ilovefood2/Stargate/releases/tag/v2.38.4) · Build 61

**English** — Qwen-Image 2.1 character sheets can now use Local Mac or a verified existing Hyperstack standard CUDA node. The image and sheet runtimes remember separate session choices without changing video compute. Cloud sheets require the stock model, cached weights and a total time budget. A single upload/cost review covers four linked views and up to two quality retries per view. Only the accepted portrait/front panel is used as a generated identity reference; the Mac checks orientation/framing and assembles a complete sheet. Transport failure, cancellation, exhausted retries or time budget stop the sequence. No incomplete sheet is published. The rental stays under the owner's control; cleanup may take extra time. Other cloud providers and H3 Image cloud sheets are not supported.

DeepSeek now streams visible text and uses a selectable 4K–32K output budget (8K default). Free text questions accept up to 64,000 characters; optional thinking shares the output budget. Incomplete visible replies are preserved with the available usage and completion reason. Text-only questions can be continued, or the request retried, only after explicit confirmation of a new separately billed request. No automatic extra requests or hidden reasoning output.

**中文** — Qwen-Image 2.1 人物设定图可选择本机或已验证的 Hyperstack 标准 CUDA 节点。普通图片、设定图分别保留本次会话的运行环境，不改变视频环境。云端使用原版模型、启用模型缓存并设置总时限；一次上传/费用确认覆盖四个连续视角，每栏最多两次质量重试。只沿用通过检查的特写与正面全身生成图作为后续人物参考，Mac 逐栏检查构图/方向后合成。不因传输失败自动重发；取消、超时或重试耗尽不保存不完整成品。清理可能额外耗时，节点租期仍由用户管理。其他云端平台及 H3 Image 云端设定图暂不支持。

DeepSeek 流式保留可见正文，输出上限可选 4K–32K token（默认 8K），自由文字提问最多 64,000 字符；可选思考与正文共用输出预算。未完整回复保留已接收文字，显示可获得的用量与停止原因。文字自由提问可手动继续，或手动重试；每次均须确认额外计费的新请求。不会自动额外请求或显示隐藏思考内容。

**Validation / 验证：** 473 Python tests passed, 18 skipped; 20 offline browser suites passed. Cloud packet sequencing and DeepSeek streaming were verified with synthetic/mocked data, not a live paid GPU or API request. / Python 测试通过 473 项、跳过 18 项，20 套离线浏览器测试通过。云端数据包流程及 DeepSeek 流式请求使用合成数据和模拟服务验证，未进行真实付费推理。

### Included from Build 60 · 包含 Build 60 临时盘修复

**English** — Hyperstack standard CUDA jobs, including H3 Image and ordinary video/image models, check the mounted scratch device and required model, derived encoder, isolated environment and temporary-file space before confirmation and again before and after upload. New model and runtime files stay in the private `/ephemeral/data/stargate-ssh-v1` workspace instead of filling the boot disk. Existing compatible home-disk weights are retained and reused read-only only after SHA-256 verification when caching is enabled; no existing files are moved or deleted. Low disk space, public source/access problems and network interruptions now report distinct fixed errors without exposing raw credentials or diagnostics. Missing mounts and unsafe directories fail closed; unfinished downloads are retained when caching is enabled, but hibernation may discard the scratch volume. Native tela and non-Hyperstack SSH configurations keep their established storage routing.

**中文** — Hyperstack 标准 CUDA（含 H3 Image 与普通视频、图片模型）提交前及上传前后核对独立临时盘容量，将新模型、派生编码器、独立环境与工作文件写入私有 `/ephemeral/data/stargate-ssh-v1`，不再塞满系统盘。开启缓存时只读复用通过 SHA-256 校验的原系统盘模型；不迁移、不删除已有数据。磁盘不足、公开来源访问/文件异常和网络中断以明确固定错误报告，不暴露原始凭据或日志。挂载或权限不安全时停止；开启缓存保留未完成下载，但休眠仍可能清空临时盘。原生 tela 与其他 SSH 平台保持原有存储方式。

## [2.38.2](https://github.com/ilovefood2/Stargate/releases/tag/v2.38.2) · Build 59

**English** — Image Studio has its own runtime selection and cloud configuration, independent from video compute. Local-only character sheets and Ideogram use the local Mac with a clear explanation; cloud options are disabled for incompatible modes and regular image runtime preferences are retained when switching back. Restoring image settings keeps the saved compatible runtime type, prompt, references and parameters without reusing old cloud credentials or starting work. Missing local models, references or configuration are reported explicitly. Cloud image submissions still require individual upload and cost approval. Idle cloud video and MAGI-2 buttons now describe generating the next video rather than reviewing an already completed job.

**中文** — 图片工作台独立选择本机或云端运行环境，配置不影响视频工作台。人物设定图及本机 Ideogram 只在 Mac 运行，显示原因并禁用不兼容的云端选项；返回普通图片模式仍保留原选择。恢复图片任务保留兼容的环境类型、提示词、参考图和参数，不恢复旧云端凭据、不自动生成；未配置的环境、缺失模型和参考素材明确提示。云端图片仍须逐项确认上传和费用。闲置或完成任务后的云端/MAGI-2 按钮表示开始生成下一条视频，不再误写为核对上一条任务。

## [2.38.1](https://github.com/ilovefood2/Stargate/releases/tag/v2.38.1) · Build 58

**English** — Hyperstack MAGI-2, H3 refinement and BF16 now check the separate mounted ephemeral block device before review and before uploading media. If a fresh mounted disk has no private `/ephemeral/data`, confirm to initialize only that missing directory with the current SSH user's ownership and 0700 permissions. Existing directories, wrong/missing mounts and unavailable admin privileges fail closed without changing disks. MAGI-2 initializes its model subdirectory before installing its isolated environment, reuses a verified working environment, resumes a safely initialized incomplete pinned Git checkout, and reports precise setup stages. Hibernation can still discard ephemeral models: missing dependencies and weights require a normal authorized download.

**中文** — Hyperstack 的 MAGI-2、H3 精修、BF16 在确认前和上传前核对独立临时盘。如恢复后正确挂载的临时盘缺少私有 `/ephemeral/data`，确认后仅初始化缺失目录（当前 SSH 用户、0700）。不更改已有目录、不自动挂载或格式化；不正确的挂载、权限或缺少管理权限会提前报错。MAGI-2 在安装前建立确切模型子目录，复用通过校验的独立环境，安全恢复首次未完成的固定版本 Git 下载，并显示明确的安装阶段。休眠仍可能清空临时盘，丢失的环境及权重需要重新下载。

## [2.38](https://github.com/ilovefood2/Stargate/releases/tag/v2.38) · Build 57

**English** — In Media, select one or more items and choose **Move to Trash** to review their project-owned copies. Works, presets, inspiration and draft references protect the entire deduplicated item; shared or linked files are kept. Confirm only unused copies; any incomplete removal is reported. Finder Trash can recover the files, and refreshing Media restores their catalog entries. Original source files and generated works are not deleted. Close other project windows and wait for tasks/assistant operations to finish first.

**中文** — 素材库支持单选、多选后「移到废纸篓」。确认页检查作品、预设、灵感、草稿与同内容副本；有引用或共享文件的素材整组保留。确认后仅移除未引用的项目素材副本，逐项报告未完全移除的情况。可以从 Finder 废纸篓恢复文件，再刷新素材库。不会删除外部原文件或已生成作品；请先关闭同项目其他窗口并等待任务与助手操作结束。

## 2.37 · Build 56

### English

- Reorganized the video workbench, task and resource status, export settings and contextual model checks. Select MAGI-2 INT8, W4A8 or QTIP from the expert video-model selector; the redundant top-level MAGI-2 entry is removed. The selected MAGI-2 workspace offers **Standalone draft / H3 refine**.
- Clarified the automatic four-view character-sheet generation order; completed sheets can be inspected one view at a time without rendering again. Output actions still use the full sheet.
- Repaired project selection for side-by-side and relocated apps. An app in a source checkout finds the existing project rather than inventing a second model directory. New projects safely initialize the model-lock folder; the legacy project lock and per-user resource lock protect local generation. Keep the original installation lock even when opening another project, and hold the lease before loading a resident renderer until it exits.
- Fixed native sampling fallback without a Turbo LoRA, offline adapter selection, model-setting resets, reference tag renumbering and task/log status.
- Use one model catalog snapshot per refresh; reduce redundant task and log reads. Show reported progress age, sampling-only estimate, swap and free disk space.
- Verified the Apple silicon build and offline regression checks with synthetic test data; no GPU sampling speed or output-quality claim.

### 中文

- 重构工作台、任务状态、资源监控、参数与导出设置；仅在专家模式的「视频模型」中选择 MAGI-2 的 INT8、W4A8 或 QTIP，移除顶部重复入口。选中 MAGI-2 后可打开「独立草稿 / H3 精修」。
- 人物设定图的四个视角改为清晰的自动生成顺序，不再伪装成可选按钮；成品可切换单视角预览，无需重新生成，下方操作仍使用完整设定图。
- 修复独立/移动 App 误用源码工作目录的问题，允许选择真实项目并保留模型、设置与作品。新项目安全初始化模型锁，同时保留原项目旧版互斥锁和新版跨项目资源锁。切换不同项目时仍遵守原安装项目的旧版锁；常驻渲染器从启动加载到退出始终持有互斥锁。
- 修复缺少 Turbo LoRA 时的原生采样回退、离线 LoRA、模型设置复用、参考编号及任务/日志状态等缺陷。
- 合并模型目录扫描，减少重复任务和日志读取；显示上次进度、当前轮采样估算、交换空间与磁盘余量。
- 通过本机合成数据测试与 Apple Silicon 构建；未验证真实 GPU 采样速度或生成画质变化。

## [2.36](https://github.com/ilovefood2/Stargate/tree/v2.36) · Build 52

### English

- Open **Gallery → Tasks** to see the current queue alongside earlier video and image jobs. Filter by status or type, or search by prompt, model, seed, job ID or error.
- Select a page or all matching results. Cancel selected jobs or pause the queue after the current render. Jobs running in other windows are read-only.
- Requeue eligible jobs with their saved settings and seeds. Each cloud job requires a new review. Cancelling a job does not terminate a rented GPU instance.
- Move selected records and their outputs to the Mac Trash after confirmation. Uploaded source media stays in the project.

### 中文

- 打开 **作品库 → 任务管理**，同时查看当前队列与历史图片、视频任务。可按状态和类型筛选，也可搜索提示词、模型、种子、任务编号或报错。
- 支持全选本页、全选筛选结果和批量取消。暂停队列后，当前渲染会继续，下一项等待恢复。其他窗口正在运行的任务只能查看。
- 可按原参数和种子重新提交支持复用的任务。云端任务逐条重新确认。取消任务不会自动退租 GPU。
- 确认后可将选中的任务记录及作品移到 Mac 废纸篓，项目中上传的源素材会保留。

## 2.35.1 · Build 51

**English** — Hyperstack now uses Xet for large BF16 downloads. SSH jobs report download failures after checking remote cleanup, so the original error remains visible.

**中文** — Hyperstack 改用 Xet 下载大型 BF16 权重。SSH 任务核对远端清理状态后仍会显示原始下载错误，方便排查。

## 2.35 · Build 50

**English** — Name images and videos in the AI assistant and refer to them individually in a prompt. Added local Qwen4 High support.

**中文** — AI 助手支持为多张图片和多段视频命名，在提示词中逐一引用。新增本机 Qwen4 High 支持。

## 2.34 · Build 49

**English** — Save prompts, generation settings and visual previews in a local library. Group, search and favorite entries for reuse.

**中文** — 本地灵感库可保存提示词、生成参数和图片或视频预览，支持分类、搜索、收藏和复用。

## 2.33 · Build 48

**English** — Choose MAGI-2 INT8, W4A8 or QTIP weights on Hyperstack. The downloader verifies shards, resumes interrupted transfers and shares common files between variants.

**中文** — Hyperstack 可选择 MAGI-2 的 INT8、W4A8 或 QTIP 权重。支持分片校验、断点续传和跨版本复用公共文件。

## 2.32 · Build 47

**English** — Switch between H3 and MAGI-2 in the main workbench. The assistant reuses saved credentials when switching between supported models on the same service.

**中文** — 主工作台支持切换 H3 与 MAGI-2。在同一服务的兼容模型之间切换时，AI 助手可以复用已保存的凭据。

## 2.31 · Build 46

**English** — Added 20- and 25-step H3 Ref2VA BF16 presets for reference video and character swap on Hyperstack. The GPU node downloads weights on demand and loads the encoder and sampler in stages.

**中文** — Hyperstack 的参考生成和人物替换新增 H3 Ref2VA BF16 的 20 步及 25 步预设。GPU 节点按需下载权重，分阶段加载编码器和采样模型。

## 2.30 · Build 45

**English** — Galleries load visible thumbnails first. Queued jobs protect their sources from deletion across windows. Cloud cancellation now reports local stop, remote cleanup and rental status separately.

**中文** — 作品库优先加载可见缩略图。排队中的任务会跨窗口保护源文件。取消云端任务后，分别显示本机停止、远端清理和实例租用状态。

## Earlier highlights · 早期版本摘要

| Version · 版本 | English | 中文 |
| --- | --- | --- |
| 2.29.2 | Kept gallery covers visible during renders and refreshes. | 渲染和刷新队列时保留作品封面。 |
| 2.29 | Added experimental native tela support for H100 and H200. | 原生 tela 新增 H100、H200 实验支持。 |
| 2.28 | Added a fallback for SSH images without Python venv support. | 为缺少 Python venv 的 SSH 镜像增加备用安装方式。 |
| 2.27 | Added HD continuation controls and separate generation and join sizes. | 续写支持高清画布，可分别核对生成尺寸和拼接尺寸。 |
| 2.26 | Added Hyperstack SSH for existing GPU instances. | 支持通过 SSH 连接已有的 Hyperstack GPU 实例。 |
| 2.25 | Added Metal model reuse, checkpoints and experimental settings. | 新增 Metal 模型复用、断点和实验选项。 |
| 2.24 | Added prompt assistance for video and image workflows. | 视频和图片工作台新增提示词助手。 |
| 2.20 | Added local keyframes, multiple reference images and render checks. | 新增本机关键帧、多图参考与渲染预检。 |
| 2.19 | Added branching takes and retakes within long clips. | 长镜头支持分叉续写和局部重拍。 |
| 2.18.1 | Added character sheet checks and fixed media selection order. | 新增人物设定图检查，修复素材选择顺序。 |
| 2.18 | Added the local Muse Glimmer assistant. | 新增本机 Muse Glimmer 助手。 |
| 2.17 | Added character sheets and multi-person swaps. | 新增人物设定图和多人替换。 |
| 2.16.1 | Unified light and dark appearance. | 统一浅色与深色外观。 |
| 2.16 | Added creative workflows and a local MCP interface. | 新增创作工作流和本地 MCP 接口。 |
| 2.15 | Added preview and deblurring for reference portraits. | 参考人脸支持预览和去模糊。 |
| 2.12–2.14 | Added motion alignment and expanded Colab connection and allocation options. | 新增动作校准，扩展 Colab 连接和资源申请方式。 |
| 2.7–2.11 | Added Colab GPU selection, per-window logs and side-by-side exports. | 新增 Colab 显卡选择、分窗口日志与对比视频导出。 |
| 2.1 | Added character swap and Markdown storyboards. | 新增人物替换和 Markdown 分镜。 |
