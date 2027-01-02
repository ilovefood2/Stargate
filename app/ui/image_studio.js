// A separate image workspace keeps the video draft and sampler untouched.
Object.assign(studioEnglish,{
  "人物设定图":"Character sheet","生成设定图":"Generate sheet","设定图尺寸":"Sheet size","用于参考生成":"Use as reference","用于人物替换":"Use for swap",
  "参考视角":"Reference role","选择单个视角":"Select one view","脸部身份":"Face / identity","正面构图":"Front view","左侧构图":"Left profile","背面构图":"Back view","服装细节":"Wardrobe",
  "选定参考图中的单人视角。多视角拼图请先分栏，不要上传整张合图作为设定图参考。":"Select a single-person view. Crop multi-view sheets before using them as character-sheet references.",
  "裁切人物参考图":"Crop character reference","拖选单个视角，或输入百分比。确认后仅替换当前参考项，原图保留。可添加多个分栏。":"Drag around one view or enter percentages. Add multiple crops; applying replaces only this reference, not the original file.",
  "左 %":"Left %","上 %":"Top %","宽 %":"Width %","高 %":"Height %","预览与添加分栏":"Preview and add crop","应用分栏":"Use crops","选择有效裁切区域":"Select a valid crop area.",
  "人物设定图参考视角设置无效":"Invalid character-sheet reference roles.",
  "只描述人物与服装；各栏角度由程序控制。常见多视图排版指令会从单栏提示词移除，原任务文字保留。":"Describe the character and outfit. The app controls each view. Recognized multi-view layout instructions are removed from individual renders; your original prompt stays unchanged.",
  "宽分栏 · 2048 × 864":"Wide panels · 2048 × 864",
  "超宽分栏 · 2048 × 640":"Extra-wide panels · 2048 × 640",
  "自动适配宽分栏（推荐）":"Auto-fit wider panels (recommended)",
  "普通人物保持所选尺寸；宽翅膀等无法安全裁切时自动改用宽分栏或超宽分栏，原图完整等比适配，必要时加中性灰留白，不重新生成已通过视角。实际成品尺寸可能不同。":"Ordinary portraits keep the selected size. If wings or broad silhouettes cannot fit, adapt to wide or extra-wide panels, retain original pixels at the same aspect ratio and add neutral gray margins if needed. Approved views are not rendered again. Final dimensions may differ.",
  "自动适配尺寸":"Auto-fitted layout",
  "完整画面适配":"Full-frame fit",
  "灰色留白 · 未补绘":"Gray margins · no outpainting",
  "宽翅膀、宽裙摆或长道具角色，建议选择宽分栏尺寸。原比例无法完整容纳时不会强行裁掉人体。":"For broad wings, skirts or long props, choose Wide panels. The app will not crop through the person to force a narrow layout.",
  "上次图片任务未完成，可手动恢复参数或查看日志。":"An earlier image task was unfinished. Restore its settings or open its log manually.",
  "未完成分栏保留在本机，成功后本次临时恢复副本清理。可手动预览失败候选、继续缺失视角或移除恢复数据；不会自动展示历史结果。":"Incomplete panels stay on this Mac; this job's recovery copies are cleared on success. Preview failed candidates, continue missing views or remove recovery data manually. History never opens automatically.",
  "查看未完成分栏":"Review unfinished panels","未完成设定图":"Unfinished sheet","已通过的视角":"Approved views","待检查的候选":"Unapproved candidates",
  "续用此前通过的分栏":"Reuse approved views","移除恢复数据…":"Remove recovery data…","取消续用":"Clear resume",
  "只生成缺失视角 · 不重复已通过分栏":"Generate missing views only · approved views will not be rendered again.",
  "保留原参考、模型与参数，新云端提交需重新确认上传和费用。":"Keep the original references, model and settings. Cloud resumption requires a new upload and cost review.",
  "请保持人物设定图模式或取消续用。":"Keep character-sheet mode or clear the resume selection.",
  "原人物描述、模型、参考图或参数已改变，无法安全续用分栏；请恢复原参数":"Character, model, references or settings changed. Restore the original settings to reuse the approved views safely.",
  "移除此未完成任务的恢复分栏与失败候选？原参考、任务参数、日志和已有作品保留。":"Remove this unfinished task's recovery panels and failed candidates? Original references, settings, logs and saved work are kept.",
  "已移除该任务的本机恢复分栏。":"Removed this task's local recovery panels.",
  "背面双裁窗关键点一致":"Two rear-view inspection crops agree",
  "仅当姿态识别不确定、没有已知构图错误时，才可人工核对背面候选。":"Manual rear-view review is available only when landmarks are uncertain and no known framing problem is detected.",
  "我已查看完整候选，确认只有同一人物、完全背对镜头、发顶及双脚完整、无拼接，外观和服装符合要求。":"I inspected the entire candidate: one matching person, fully facing away, complete head and both feet, no collage, desired appearance and clothing.",
  "采用该背面候选并本机合成":"Accept this rear candidate and assemble locally",
  "经人工核对背面":"Manually reviewed rear view","未使用新 GPU":"No new GPU render",
  "背面候选已人工核对并本机合成，无新 GPU 生成。":"Rear candidate manually approved and assembled locally. No new GPU render.",
  "查看上次未完成图片任务日志":"View previous unfinished image task log",
  "脸部、正面、左侧和背面各只能指定一张参考图":"Assign at most one face, front, left and back reference each.",
  "将这张已生成的设定图按实际版式分成四张参考图，并替换当前参考项？原作品与提示词保留。":"Split this generated sheet into its four exact views and replace the current references? The original work and prompt are kept.",
  "用作设定图参考 · 四栏":"Use as sheet reference · 4 views",
  "已添加四张单独视角，原作品保留。请描述要修改的服装或人物细节。":"Added four separate views. The original work is kept. Describe the outfit or character changes.",
  "已应用分栏，原图保留。":"Applied crops; original image retained.",
  "选定作品的尺寸与设定图不符，请使用手动分栏。":"The selected work does not match the sheet layout. Use manual crops.",
  "检测到多个视角或人物，请先使用「选择单个视角」裁切，再生成设定图。":"Multiple people or views detected. Use Select one view to crop references before generating.",
  "等宽四栏 1":"Equal column 1","等宽四栏 2":"Equal column 2","等宽四栏 3":"Equal column 3","等宽四栏 4":"Equal column 4",
  "设定图版式 1":"Sheet layout 1","设定图版式 2":"Sheet layout 2","设定图版式 3":"Sheet layout 3","设定图版式 4":"Sheet layout 4",
  "预览分栏":"Crop preview","删除此分栏":"Remove crop","手动选择":"Manual selection","分栏":"Crop layout",
  "该分栏已添加，请选择其他视角":"This crop is already added. Select a different view.",
  "裁切结果为空，请重新选择视角":"The crop is blank. Select another view.",
  "无法检查单个视角，请确认图片可用或重新裁切。":"Could not check a single view. Verify the image or crop it again.",
  "脸部特写":"Portrait","正面":"Front","左侧":"Profile","背面":"Back",
  "自动生成顺序":"Automatic generation order",
  "四个视角依次生成，无需逐项选择。完成后可分别预览。":"All four views are generated in order. No selection is needed. Inspect them individually when finished.",
  "人物设定图局部预览":"Character sheet views","整张":"Full sheet",
  "点击切换预览视角，下方操作仍使用整张设定图。":"Click to inspect a view. Actions below still use the full sheet.",
  "可只写人物描述，或用首图定脸、其余图补充服装。逐栏检查构图、朝向和脚部，不合格的视角最多重试两次。":"Describe the character, or use the first photo for identity and others for wardrobe. Framing, direction and feet are checked before assembly. Each failed view gets up to two retries.",
  "正面特写":"Headshot","正面全身":"Front","左侧全身":"Left profile","背面全身":"Back",
  "检查人物视角":"Checking view","合成人物设定图":"Assembling character sheet",
  "脸部过小或未检测到脸":"Face too small or missing","特写需要一张清晰正脸":"Expected one clear face",
  "特写出现横向拼接":"Split portrait","特写偏移或头部被裁切":"Off-center or cropped head",
  "特写未正对镜头":"Face not straight on","无法确认全身姿势":"Unclear full-body pose",
  "头顶或脚部贴边":"Head or feet at the frame edge","人物过小或脚部不完整":"Too small or feet missing",
  "无法确认脚踝位置":"Ankles unclear","脚踝下方没有完整的脚部轮廓":"Incomplete foot outline",
  "正面全身未正对镜头":"Not facing the camera","躯干没有完全侧转":"Torso not in profile",
  "侧身角度不确定":"Unclear profile","未朝画面左侧":"Not facing left","无法确认左侧脸":"Unclear left profile",
  "未完全背对镜头":"Not facing away","画面有多个人物":"Multiple people detected","脸部过小":"Face too small",
  "已重试 2 次，未合成设定图":"Two retries failed. No sheet was saved.",
  "无法启动人物视角检查，请检查 Stargate 安装":"Cannot run the view checker. Check your Stargate installation.",
  "描述同一个人的五官、发型、身材、衣服、鞋和配饰…":"Describe one character’s face, hair, build, outfit, footwear and accessories…",
  "人物设定图仅支持本机图片生成":"Character sheets are local only.",
  "人物设定图请使用本机图片或受支持的 Hyperstack CUDA 环境":"Use Local Mac or supported Hyperstack CUDA for character sheets.",
  "云端人物设定图仅支持 Hyperstack 标准 CUDA 原版 Qwen-Image 2.1":"Cloud character sheets require stock Qwen-Image 2.1 on standard Hyperstack CUDA.",
  "云端人物设定图需要启用模型缓存":"Cloud character sheets require model caching.",
  "云端设定图需要原版 Qwen-Image 2.1 或 MiniMax H3 Image、Hyperstack 标准 CUDA、模型缓存及至少 10 分钟总时限":"Cloud sheets require stock Qwen-Image 2.1 or MiniMax H3 Image, standard Hyperstack CUDA, caching and at least 10 minutes total.",
  "Qwen 与 H3 Image 设定图支持本机或 Hyperstack / DeepInfra SSH 标准 CUDA。其他云端暂不支持；普通图片和视频环境保持不变。":"Qwen and H3 Image sheets support Local Mac or standard Hyperstack CUDA or DeepInfra SSH. Other cloud backends are unsupported; regular image and video settings are unchanged.",
  "H3 Image 云端许可":"H3 Image cloud license",
  "我当前所在地":"My actual location","已核实节点所在地":"Verified GPU node location",
  "节点只检测到系统盘，没有独立临时盘。请在云平台控制台核对实例所配临时卷，或配置独立数据卷并由管理员挂载至 /ephemeral。不会向系统盘下载权重，也不会自动创建、挂载或格式化卷。":"Only the system disk is detected; no separate scratch volume. Verify the instance's scratch volume in Hyperstack, or have an administrator attach and mount an independent volume at /ephemeral. No weights are downloaded to the system disk, and no volume is created, mounted or formatted automatically.",
  "MiniMax H3 Image 许可排除欧盟、英国、韩国、美国。请选择你实际所在地及在云平台控制台核实的节点所在地。年收入超过 100 万美元或为第三方提供托管服务，需额外书面许可。":"MiniMax H3 Image excludes the EU, UK, South Korea and US. Select your actual location and the GPU node location verified in Hyperstack. Annual revenue above USD 1 million or hosted services for third parties require separate written permission.",
  "我已阅读并接受完整使用、输出及商业许可条款，确认实际使用地与节点均符合许可。":"I have read and accept the full use, output and commercial license terms and confirm that both actual locations are permitted.",
  "请确认 H3 Image 许可、实际所在地及已核实的 GPU 节点地区。":"Confirm the H3 Image license, your actual location and the verified GPU node region.",
  "阅读原始完整许可（本机）":"Read the original license (local copy)",
  "云端设定图需要原版 Qwen-Image 2.1、Hyperstack 标准 CUDA、模型缓存及至少 10 分钟总时限":"Cloud sheets require stock Qwen-Image 2.1, standard Hyperstack CUDA, caching and at least 10 minutes total.",
  "云端设定图剩余时限不足 5 分钟，请重新确认后再试":"Less than five minutes remain. Review a new cloud sheet job before retrying.",
  "云端人物设定图已达总时限":"The cloud character sheet reached its total time budget.",
  "确认后原参考素材已变化，请重新确认":"Original references changed after approval. Review again.",
  "超过人物设定图生成次数限制":"The character sheet reached its render-attempt limit.",
  "缺少人物视角检查工具，请检查 Stargate 安装":"The view checker is missing. Check your Stargate installation.",
  "运行环境":"Runtime","本机 Mac · Apple Silicon":"Local Mac · Apple Silicon",
  "配置云端环境…":"Configure cloud runtime…","配置图片云端环境…":"Configure image cloud runtime…","模型下载…":"Model downloads…",
  "图片与视频的运行环境独立。云端任务提交前确认上传和费用。":"Image and video runtimes are independent. Confirm uploads and costs before cloud submission.",
  "Qwen 设定图支持本机或 Hyperstack / DeepInfra SSH 标准 CUDA。其他云端暂不支持；普通图片和视频环境保持不变。":"Qwen sheets support Local Mac or standard Hyperstack CUDA or DeepInfra SSH. Other cloud backends are unsupported; regular image and video settings are unchanged.",
  "固定 SSH：4 个视角，最多 12 次生成，Mac 检查与合成。提交前一次确认全部素材上传与总时限。":"SSH: 4 views, up to 12 renders; the Mac checks and assembles them. Review all uploads and the total timeout before submitting.",
  "此模型的设定图仅支持本机，不上传图片和提示词。":"Character sheets for this model run locally without uploading images or prompts.",
  "云端设定图需要固定 SSH 标准 CUDA、启用模型缓存，建议设置较长总时限（最少 10 分钟）。":"Cloud sheets require standard Hyperstack CUDA, model caching and a total timeout of at least 10 minutes.",
  "生成设定图（云端）":"Generate sheet (cloud)",
  "已恢复上次的云端设定图环境和参数 · 尚未提交":"Restored cloud sheet runtime and settings · Not submitted",
  "Ideogram 本机文生图，不上传图片和提示词。普通图片的环境选择保持不变。":"Local Ideogram text-to-image does not upload images or prompts. Your regular image runtime choice is preserved.",
  "请点击「配置图片云端环境…」，为当前图片模式选择并应用运行环境；不会切换视频环境，也不会启动任务。":"Choose Configure image cloud runtime… and apply a runtime for this image mode. The video runtime stays unchanged; no job starts.",
  "已恢复参数 · 图片云端环境待配置，尚未提交":"Settings restored · configure the image cloud runtime before submitting.",
  "图片云端环境待配置 · 尚未提交":"Image cloud runtime needs configuration · Not submitted",
  "本机图片模型不可用，请配置模型路径。":"Local image model unavailable. Set its model path.",
  "Ideogram 本机文生图或已验证 SSH 节点的原生 CUDA；云端支持参考编辑，需先预置已授权权重，确认非商业许可或另获授权。":"Ideogram runs text-to-image locally or via native CUDA on verified SSH nodes. Cloud reference editing requires preloaded licensed weights and non-commercial permitted use or separate authorization.",
  "云端 Ideogram 需要 Hyperstack 或 DeepInfra SSH、原生 tela、缓存及授权权重。请配置图片运行环境。":"Cloud Ideogram needs Hyperstack or DeepInfra SSH, native tela, caching and licensed weights. Configure the image runtime.",
  "图片模型与原生 tela 不一致，请使用标准 CUDA 或配置对应的原生模型。":"The selected image model does not match native tela. Use standard CUDA or configure the matching native model.",
  "选中的自定义 MLX 图片权重没有对应的 CUDA 权重。请在模型路径选择原版 Qwen-Image 2.1 或使用本机；不会自动替换。":"The selected custom MLX image weights have no corresponding CUDA checkpoint. Choose stock Qwen-Image 2.1 in Model Paths or use Local Mac; no automatic substitution.",
  "DeepInfra API 使用托管 Qwen Image 3.0 Pro，不运行本机 Qwen 2.1 权重。":"DeepInfra API uses hosted Qwen Image 3.0 Pro, not local Qwen 2.1 weights.",
  "已授权的 Ideogram 三份固定版本权重尚未在该 SSH 节点私有缓存中完整预置。请按官方许可自行取得并放入 ~/.cache/stargate-ssh-v1/models/tela/ 对应版本及文件路径；不会自动上传本机权重或下载受限文件。未提交任务。":"The three pinned, licensed Ideogram weights are not completely preloaded in this SSH node's private cache. Obtain them under the official license and place them at the corresponding revision and file paths under ~/.cache/stargate-ssh-v1/models/tela/. No local weights will be uploaded or restricted files downloaded. No job was submitted.",
  "已恢复上次的本机设定图参数 · 不会自动启动":"Restored local character-sheet settings · Not submitted",
  "已恢复上次的图片环境和参数 · 尚未提交":"Restored image runtime and settings · Not submitted",
  "上次云端环境不支持当前图片工作台，请选择运行环境后再提交。已保留提示词和参数。":"The previous cloud runtime is unsupported here. Choose a runtime before submitting. Prompt and settings are preserved.",
  "云端图片生成 · 提交前确认上传和费用":"Cloud image generation · Confirm uploads and costs before submitting",
  "生成图片（云端）":"Generate image (cloud)","按指令编辑（云端）":"Edit image (cloud)","根据底图生成（云端）":"Generate from base (cloud)",
  "参考图已不可用，请移除后重新添加。":"A reference is unavailable. Remove it and add it again.",
  "手动蒙版已不可用，请移除后重新添加。":"The manual mask is unavailable. Remove it and add it again.",
  "Ideogram 不支持人物设定图，请选择 Qwen-Image 2.1 或 MiniMax H3 Image。":"Ideogram cannot create character sheets. Select Qwen-Image 2.1 or MiniMax H3 Image.",
  "请选择有效的设定图尺寸。":"Select a valid character-sheet size.",
  "已恢复提示词和参数。模型与上次不同，请检查模型路径。":"Restored prompt and settings. The model differs from the previous job; check its path.",
  "查看当前图片运行环境。不会更改视频计算资源。":"Choose the image runtime without changing video compute.",
  "MOSS-Image 仅支持文生图，请清空参考图或切换模型。":"MOSS-Image is text-to-image only. Clear references or switch models.",
  "请连接 Data 盘或在模型路径选择完整的 MOSS-Image SFT MLX 8-bit 目录。":"Connect the Data drive or select the complete MOSS-Image SFT MLX 8-bit folder in Model Paths.",
  "缺少 MOSS-Image MLX 环境，请运行 setup_moss.sh":"MOSS-Image runtime missing. Run setup_moss.sh.",
  "当前环境不支持所选模型，请选择兼容的运行环境。不会自动切换或提交。":"This runtime cannot run the selected model. Choose a compatible runtime. Nothing was submitted.",
  "MOSS-Image SFT · CUDA BF16，首次约 27.22 GB。确认后节点下载并校验权重，仅发送提示词与生成参数。":"MOSS-Image SFT · CUDA BF16. The node downloads and verifies about 27.22 GB on first use after approval. Only prompts and settings are sent.",
  "仅文生图 · 支持中文、英文及排版 JSON":"Text to image · Chinese, English and layout JSON",
  "本机 MLX · 8-bit · 分阶段加载，不上传提示词。":"Local MLX · 8-bit · Staged loading. Prompts stay on this Mac.",
  "MOSS-Image 使用 CFG 引导，负面提示词在 CFG 大于 1 时生效。":"MOSS-Image uses CFG. Negative prompts require CFG above 1.",
  "使用负面提示词时请将 CFG 设为大于 1":"Set CFG above 1 to use a negative prompt.",
  "选择包含 transformer、text_encoder、tokenizer 和 vae 的 MOSS-Image SFT MLX 8-bit 文件夹。":"Choose the MOSS-Image SFT MLX 8-bit folder containing transformer, text_encoder, tokenizer and vae.",
  "请先移除 Ideogram 的参考图（仅支持文生图）。":"Remove references for Ideogram (text-to-image only).",
  "人物设定图最多 8 张参考图":"Use up to 8 references for a character sheet.",
  "人物设定最多 4200 字":"Use up to 4,200 characters for the description.",
  "四个视角":"Four views",
  "已有参考图时可留空，默认沿用原人物和服装。":"Optional. Leave blank to keep the person and outfit in the references.",
  "新建人物设定图":"Create character sheet",
  "拖动缩略图排序，素材编号同步更新。":"Drag thumbnails to reorder. Media tags update automatically.",
  "生成张数":"Image count",
  "批量种子":"Batch seeds",
  "逐张递增":"Increment by one",
  "逐张随机":"Random per image",
  "逐张运行，每张单独保存。种子为 -1 时每张随机。出错或停止后，其余图片不会提交。":"Runs and saves each image separately. A seed of −1 randomizes each image. On failure or stop, remaining images are skipped.",
  "批量进度":"Batch progress",
  "已保存张数":"Images saved",
  "停止本批":"Stop batch",
  "图片数量应为 1 至 12 张":"Choose 1 to 12 images.",
  "递增种子超出范围，请降低起始值":"Incremental seeds exceed the limit. Lower the starting seed.",
  "未收到图片任务编号，请检查图片库再重试":"Missing image job ID. Check the gallery before retrying.",
  "本批图片已全部保存":"All images in this batch were saved.",
  "手动蒙版合成":"Manual Mask Compositing",
  "重绘强度":"Redraw Strength",
  "数值越低，越接近底图。数值越高，重绘越多。实际采样步数随强度变化，最多 6 步。":
    "Lower preserves the original. Higher redraws more. The strength determines the number of sampling steps, up to six.",
  "采样步数上限":"Max. Sampling Steps",
  "最多 6 步":"Up to 6 steps",
  "图生图需要一张底图，重绘强度为 0.05–1":"For image-to-image, choose one base image and a redraw strength from 0.05 to 1.",
  "H3 Image 采用 6 步时间表":"H3 Image uses a six-step schedule.",
  "选择黑白图…":"Choose Mask…",
  "移除蒙版":"Remove Mask",
  "反转黑白":"Invert Mask",
  "羽化（像素）":"Feather (px)",
  "生成后合成。白色显示新图，黑色保留第一张参考图，灰色按比例混合。底图和蒙版会缩放到画布尺寸。":
    "Composited after generation. White shows the new image, black keeps the first reference, and gray blends them. The base and mask are resized to the canvas.",
  "手动蒙版需要底图和一张 PNG、JPEG 或 WebP 黑白图":"A manual mask needs a base image and a grayscale PNG, JPEG or WebP.",
  "蒙版羽化范围为 0–64 像素":"Mask feathering must be an integer from 0 to 64 px.",
  "蒙版没有显示生成结果的区域，请检查黑白方向":"The mask hides the entire result. Check the mask or invert it.",
  "无法准备蒙版底图":"Could not prepare the base for compositing.",
  "准备底图和手动蒙版":"Preparing the base and manual mask",
  "按手动蒙版合成图片":"Compositing with the manual mask",
  "手动蒙版合成失败":"Manual mask compositing failed",
  "正在准备手动蒙版…":"Preparing manual mask…",
  "蒙版预览":"Mask Preview",
  "请选择有效的黑白图":"Choose a valid grayscale image"
});
const imageStudio = document.createElement("dialog");
imageStudio.id = "imageStudio";
imageStudio.setAttribute("aria-labelledby", "imageTitle");
imageStudio.innerHTML = `
  <header>
    <h2 id="imageTitle">图片生成</h2><span id="imDevice">Apple Silicon · MLX</span>
    <button id="imClose" aria-label="关闭图片生成">关闭</button>
  </header>
  <div class="im-body">
  <div class="im-controls">
    <div class="im-scroll">
      <div>
        <div class="im-row im-engine-row">
          <select id="imBackend" aria-label="图片模型"><option value="qwen">Qwen-Image 2.1</option><option value="h3">MiniMax H3 Image</option><option value="ideogram">Ideogram 4.6 dev · MPS</option><option value="moss">MOSS-Image SFT</option></select>
          <details class="im-model"><summary id="imLabel">图片模型</summary><p id="imPath"></p></details>
          <button id="imSettings">切换模型…</button>
        </div>
        <div class="im-row im-runtime">
          <label for="imCompute">运行环境</label>
          <select id="imCompute" aria-label="运行环境" aria-describedby="imComputeStatus imBlockedReason">
            <option value="local">本机 Mac · Apple Silicon</option>
            <option value="hyperstack">Hyperstack · CUDA</option>
            <option value="colab">Colab · CUDA</option>
            <option value="deepinfra_ssh">DeepInfra SSH · CUDA</option>
            <option value="runpod">RunPod · CUDA</option><option value="modal">Modal · CUDA</option>
            <option value="deepinfra">DeepInfra · API</option>
          </select>
          <button type="button" id="imComputeConfigure" hidden>配置云端环境…</button>
        </div>
        <p id="imComputeStatus" class="im-help im-runtime-note" role="status"></p>
        <p id="imBlockedReason" class="im-help im-error" role="status" hidden></p>
        <details id="imH3SheetLicense" open hidden>
          <summary>H3 Image 云端许可</summary>
          <p class="im-help">MiniMax H3 Image 许可排除欧盟、英国、韩国、美国。请选择你实际所在地及在云平台控制台核实的节点所在地。年收入超过 100 万美元或为第三方提供托管服务，需额外书面许可。</p>
          <button id="imH3LicenseRead" type="button" class="text-btn">阅读原始完整许可（本机）</button>
          <div class="vm-grid">
            <label><span>我当前所在地</span><select id="imH3UserRegion" class="select sm"></select></label>
            <label><span>已核实节点所在地</span><select id="imH3NodeRegion" class="select sm"></select></label>
          </div>
          <label class="vm-license-check"><input id="imH3LicenseCheck" type="checkbox"><span>我已阅读并接受完整使用、输出及商业许可条款，确认实际使用地与节点均符合许可。</span></label>
        </details>
        <div class="im-modes" role="radiogroup" aria-label="生成方式">
          <label><input type="radio" name="imMode" id="imAuto" value="auto" checked><span>自动</span></label>
          <label><input type="radio" name="imMode" id="imGenerate" value="generate"><span>标准生成</span></label>
          <label><input type="radio" name="imMode" id="imEdit" value="edit"><span>指令编辑</span></label>
          <label><input type="radio" name="imMode" id="imSheet" value="sheet"><span>人物设定图</span></label>
        </div>
        <div id="imSheetOptions" hidden>
          <p class="im-help sheetOrderTitle">自动生成顺序</p>
          <ol class="sheetLayout" role="list" aria-label="自动生成顺序"><li><span>1</span>脸部特写</li><li><span>2</span>正面</li><li><span>3</span>左侧</li><li><span>4</span>背面</li></ol>
          <p class="im-help">四个视角依次生成，无需逐项选择。完成后可分别预览。</p>
          <p class="im-help">未完成分栏保留在本机，成功后本次临时恢复副本清理。可手动预览失败候选、继续缺失视角或移除恢复数据；不会自动展示历史结果。</p>
          <p class="im-help">可只写人物描述，或用首图定脸、其余图补充服装。逐栏检查构图、朝向和脚部，不合格的视角最多重试两次。</p>
          <p class="im-help">只描述人物与服装；各栏角度由程序控制。常见多视图排版指令会从单栏提示词移除，原任务文字保留。</p>
          <div class="im-row"><label for="imSheetSize">设定图尺寸</label><select id="imSheetSize">
            <option value="1152x864">1152 × 864</option><option selected value="1440x1088">1440 × 1088</option><option value="1728x1280">1728 × 1280</option>
            <option value="2048x864">宽分栏 · 2048 × 864</option><option value="2048x640">超宽分栏 · 2048 × 640</option>
          </select></div>
          <label class="im-help"><input id="imSheetAutoFit" type="checkbox" checked>自动适配宽分栏（推荐）</label>
          <p class="im-help">普通人物保持所选尺寸；宽翅膀等无法安全裁切时自动改用宽分栏或超宽分栏，原图完整等比适配，必要时加中性灰留白，不重新生成已通过视角。实际成品尺寸可能不同。</p>
        </div>
        <div class="im-row im-command"><code id="imCommand"></code><span id="imKind"></span></div>
      </div>
      <div class="im-field">
        <div class="im-row"><label for="imPrompt">提示词</label><span class="im-help" id="imChars"></span></div>
        <textarea id="imPrompt" rows="4" maxlength="5000" placeholder="描述主体、场景、构图和光线…"></textarea>
        <div class="im-row im-preset-actions">
          <button type="button" id="imPresetImport">导入参数</button>
          <button type="button" id="imPresetExport">导出完整参数…</button>
          <input type="file" id="imPresetFile" accept=".json,application/json" hidden>
        </div>
        <div id="imPresetReview" hidden><p class="preset-pending" role="status">导入参数已读取 · 尚未应用</p><p class="im-help" id="imPresetSummary"></p>
          <p class="im-help">应用完整参数或放弃预览后才可生成。原图片设置尚未改动。</p><div class="im-row"><button type="button" id="imPresetApply">应用完整参数</button><button type="button" id="imPresetClose">放弃预览</button></div>
        </div>
        <div class="im-row">
          <button id="imChoose">添加参考图…</button>
          <button id="imMedia">素材库</button>
          <button id="imClear" hidden>清空</button><span class="im-help" id="imRefHint"></span>
          <input type="file" id="imFile" multiple hidden accept="image/jpeg,image/png,image/webp">
        </div>
        <div id="imRefs" hidden></div>
        <div id="imSheetRefTools" hidden>
          <div class="im-row"><label for="imSheetRefPick">参考图</label><select id="imSheetRefPick"></select>
            <label for="imSheetRefRole">参考视角</label><select id="imSheetRefRole"></select></div>
          <div class="im-row"><button type="button" id="imCropSheetRef">选择单个视角</button></div>
          <p class="im-help">选定参考图中的单人视角。多视角拼图请先分栏，不要上传整张合图作为设定图参考。</p>
        </div>
        <p class="im-help" id="imDragHint" hidden>拖动缩略图排序，素材编号同步更新。</p>
      </div>
      <div class="im-field" id="imManual" hidden>
        <div class="im-row"><label for="imMaskPick">手动蒙版合成</label>
          <button type="button" id="imMaskPick">选择黑白图…</button>
          <input type="file" id="imMaskUpload" hidden accept="image/jpeg,image/png,image/webp">
        </div>
        <div id="imMaskPreview" class="im-field" hidden>
          <div class="im-row">
            <img width="70" height="55" style="object-fit:contain;background:var(--bg);border-radius:6px" id="imMaskThumb" alt="蒙版预览">
            <label class="im-check"><input type="checkbox" id="imMaskInvert">反转黑白</label>
            <button type="button" id="imMaskRemove">移除蒙版</button>
          </div>
          <div class="im-row"><label for="imMaskFeather">羽化（像素）</label>
            <input type="number" style="max-width:92px" id="imMaskFeather" min="0" max="64" step="1" value="0" required></div>
          <p class="im-help">生成后合成。白色显示新图，黑色保留第一张参考图，灰色按比例混合。底图和蒙版会缩放到画布尺寸。</p>
        </div>
      </div>
      <div class="im-field" id="imBaseControls" hidden>
        <div class="im-row"><label id="imInfluenceLabel" for="imInfluence">原图保留强度</label><input id="imInfluence" type="number" value="0.6" step="0.01" min="0.01" max="0.99" required></div>
        <p class="im-help" id="imInfluenceHelp">数值越大，越接近底图。希望按文字修改局部时可切到「指令编辑」。</p>
      </div>
      <div class="im-field" id="imEditControls" hidden>
        <div class="im-pair">
          <label>编辑强度<input id="imStrength" type="number" value="1" step="0.01" min="0.01" max="1" required></label>
          <label>参考图分辨率<select id="imResolution"><option>512</option><option>768</option><option selected>1024</option><option>1344</option><option>1536</option></select></label>
        </div>
        <p class="im-help">降低编辑强度可多保留第一张图的细节。参考图分辨率控制输入像素预算，输出尺寸由画布决定。</p>
        <label for="imMask">自动蒙版 · 可选</label>
        <input id="imMask" type="text" maxlength="200" placeholder="填写第一张图中要重绘的物体，如红色外套">
      </div>
      <div class="im-field">
        <div class="im-row">
          <label for="imFormat">画布</label>
          <select id="imFormat">
            <option value="1024x1024">1:1 · 1024 × 1024</option>
            <option value="768x1344">9:16 · 768 × 1344</option><option value="1344x768">16:9 · 1344 × 768</option>
            <option value="864x1152">3:4 · 864 × 1152</option><option value="1152x864">4:3 · 1152 × 864</option>
            <option value="1152x2048">9:16 · 1152 × 2048</option><option value="2048x1152">16:9 · 2048 × 1152</option>
            <option value="512x512">预览 · 512 × 512</option><option value="256x256">测试 · 256 × 256</option>
            <option value="custom">自定义尺寸</option>
          </select>
        </div>
        <div class="im-field" id="imCustom" hidden>
          <div class="im-pair">
            <label>宽度<input id="imWidth" type="number" min="256" max="2048" step="32" value="1024" required></label>
            <label>高度<input id="imHeight" type="number" min="256" max="2048" step="32" value="1024" required></label>
          </div>
          <p class="im-help">256–2048 像素，按 32 递增，最多 240 万像素。</p>
        </div>
        <div class="im-pair">
          <label><span id="imStepsTitle">采样步数</span><input id="imSteps" type="number" min="2" max="80" value="40" required></label>
          <label>种子 · -1 随机<input id="imSeed" type="number" min="-1" max="2147483647" value="42" required></label>
        </div>
        <div class="im-pair">
          <label>生成张数<input id="imBatchCount" type="number" min="1" max="12" value="1" required></label>
          <label>批量种子<select id="imBatchSeeds" disabled><option value="increment">逐张递增</option><option value="random">逐张随机</option></select></label>
        </div>
        <p id="imBatchHelp" class="im-help" hidden>逐张运行，每张单独保存。种子为 -1 时每张随机。出错或停止后，其余图片不会提交。</p>
        <div class="im-pair">
          <label>权重量化<select id="imQuantize"><option value="4">4-bit · 省内存</option><option value="6">6-bit</option><option value="8">8-bit</option><option value="none">不量化</option></select></label>
          <label>计算精度<select id="imPrecision"><option value="default">模型默认</option><option value="float16">混合 FP16</option></select></label>
        </div>
        <p id="imQuantHint" class="im-help" hidden></p>
      </div>
      <details class="im-details" id="imAdvanced">
        <summary>高级设置<span class="im-help" id="imSummary"></span></summary>
        <div class="im-field">
          <div class="im-row"><label for="imGuidance">引导强度（CFG）</label><input id="imGuidance" type="number" min="1" max="20" step="0.1" value="1" required></div>
          <label for="imNegative">负面提示词</label>
          <textarea id="imNegative" rows="2" maxlength="5000" placeholder="描述希望避免的画面内容…"></textarea>
          <p class="im-help" id="imCfgHint"></p>
          <label class="im-check"><input id="imLowRam" type="checkbox" checked>低内存模式</label>
          <div class="im-field" id="imGenerateCache">
            <div class="im-row"><label for="imRatio">采样步复用</label><select id="imRatio"><option value="0">关闭</option><option value="0.15">15%</option><option value="0.25">25%</option><option value="0.4">40%</option></select></div>
          </div>
          <div class="im-field" id="imEditCache" hidden>
            <label class="im-check"><input id="imKV" type="checkbox" checked>复用文字和参考图（KV 缓存）</label>
            <label class="im-check"><input id="imStepCache" type="checkbox">相似步骤加速（需启用 KV 缓存）</label>
          </div>
          <p class="im-help">采样步复用和相似步骤加速需要至少 10 步，可能改变细节。</p>
          <button id="imReset" type="button">恢复默认参数，保留提示词和参考图</button>
        </div>
      </details>
    </div>
    <div class="im-footer">
      <div class="im-row im-help" id="imBatchInfo" role="status" hidden>
        <span id="imBatchLabel">批量进度</span><span id="imBatchStatus"></span>
      </div>
      <div class="im-task">
        <p id="imStatus" role="status"></p>
        <button type="button" id="imageTaskLog" title="查看当前图片的任务日志">查看日志</button>
      </div>
      <button type="button" id="imRecovery" title="恢复提示词、参数和参考图，不会自动提交" hidden>恢复上次任务参数</button>
      <button type="button" id="imReviewRecovery" hidden>查看未完成分栏</button>
      <div class="im-row" id="imResumeRow" role="status" hidden><span id="imResumeSummary"></span><button type="button" id="imClearResume">取消续用</button></div>
      <progress id="imProgress" aria-label="图片采样进度" hidden></progress>
      <p id="imTiming" hidden></p>
      <button id="imRun">生成图片</button><button id="imStop" hidden>停止任务</button>
    </div>
  </div>
  <div class="im-view">
    <div id="imCanvas"><div id="imEmpty"><svg viewBox="0 0 32 32" width="48" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="26" height="26" rx="5"/><circle cx="11" cy="11" r="3"/><path d="m4 25 8-8 4 4 6-8 7 10"/></svg>
      <strong>图片预览</strong><p>输入提示词生成图片，也可以添加参考图进行编辑。</p></div><img alt="生成的图片" id="imOutput" hidden><canvas id="imSheetPanel" role="img" aria-label="人物设定图局部预览" hidden></canvas></div>
    <div id="imSheetPreview" hidden>
      <div class="im-sheet-views" role="group" aria-label="人物设定图局部预览">
        <button type="button" data-sheet-view="0" aria-pressed="true">整张</button>
        <button type="button" data-sheet-view="1" aria-pressed="false" disabled>脸部特写</button>
        <button type="button" data-sheet-view="2" aria-pressed="false" disabled>正面</button>
        <button type="button" data-sheet-view="3" aria-pressed="false" disabled>左侧</button>
        <button type="button" data-sheet-view="4" aria-pressed="false" disabled>背面</button>
      </div>
      <p class="im-help">点击切换预览视角，下方操作仍使用整张设定图。</p>
    </div>
    <div class="im-row" id="imActions" hidden><span id="imMeta"></span><button id="imReuse">复用参数</button><button id="imUseSheetSource" hidden>用作设定图参考 · 四栏</button><button id="imReveal">在访达显示</button><button id="imSend">用作首帧</button><button id="imToRef">用于参考生成</button><button id="imToSwap">用于人物替换</button></div>
    <div class="jobReceipts" id="imReceipts" role="status"></div>
    <div class="im-library"><strong id="imCount">图片库</strong><div id="imStrip"></div></div>
  </div>
  </div>`;
document.body.appendChild(imageStudio);
const imState = { batch: null, job: null, lastJob: null, unfinished: null, recoverable:null, selected: null, refs: [], loading: false, ready: false, timer: 0, model: null, sheetView: 0, preferredCompute:"local", sheetCompute:"local", refPick:null, resume:null };
function imNote(text, bad = false) {
  $("imStatus").textContent = text;
  $("imStatus").classList.toggle("im-error", bad);
}
window.imageLogID = () => imageStudio.open
  ? imState.job || imState.lastJob || imState.selected?.name.replace(/\.png$/, "") || imState.unfinished?.job_id || null
  : null;
function imTime(seconds) {
  const n = Math.max(0, Math.floor(seconds || 0));
  const mmss = [Math.floor(n / 60) % 60, n % 60].map(i => String(i).padStart(2, "0")).join(":");
  return (n >= 3600 ? Math.floor(n / 3600) + ":" : "") + mmss;
}
function imProgress(job) {
  const queued = job.status === "queued";
  const sampling = !queued && job.note === "图片采样" && job.total > 0;
  const bar = $("imProgress"), timing = $("imTiming");
  bar.hidden = !sampling;
  timing.hidden = false;
  if (sampling) {
    bar.max = job.total;
    bar.value = job.step;
    imNote("采样 " + job.step + " / " + job.total + " 步 · " + job.progress + "%");
  } else {
    imNote(queued ? "排队中 · 前方 " + job.ahead + " 项" : job.note || "正在准备");
  }
  const extra = queued ? job.waiting_for : job.sampling_left ? "采样约剩 " + imTime(job.sampling_left) : "";
  timing.textContent = (job.sheet_view ? job.sheet_view+" · " : "") + (queued ? "已等 " : "运行用时 ") + imTime(job.elapsed) + (extra ? " · " + extra : "");
  if (!queued && job.memory) timing.append(document.createElement("br"), job.memory);
}
function imEngine() {
  if ($("imEdit").checked || (($("imAuto").checked || $("imSheet").checked) && imState.refs.length)) return "edit";
  return "generate";
}
function imStrengthControls(h3,redraw){
  $("imInfluenceLabel").textContent=h3?"重绘强度":"原图保留强度";
  $("imInfluenceHelp").textContent=h3?
    "数值越低，越接近底图。数值越高，重绘越多。实际采样步数随强度变化，最多 6 步。":
    "数值越大，越接近底图。希望按文字修改局部时可切到「指令编辑」。";
  $("imInfluence").min=h3?"0.05":"0.01";
  $("imInfluence").max=h3?"1":"0.99";
  $("imStepsTitle").textContent=h3&&redraw?"采样步数上限":"采样步数";
}
const imProviders=["local","hyperstack","colab","deepinfra_ssh","runpod","modal","deepinfra"];
const imProviderNames={runpod:"RunPod · CUDA",modal:"Modal · CUDA",hyperstack:"Hyperstack · CUDA",colab:"Colab · CUDA",deepinfra_ssh:"DeepInfra SSH · CUDA",deepinfra:"DeepInfra · API"};
function imSheetCloud(){return $("imSheet").checked&&["qwen","h3"].includes($("imBackend").value)}
function imModelChoice(){return $("imBackend").value}
function imLocalOnly(){return $("imSheet").checked&&!imSheetCloud()}
function imAllowedProvider(provider){
  if(provider==="local")return true;
  if(imLocalOnly())return false;
  if(imSheetCloud())return ["hyperstack","deepinfra_ssh"].includes(provider);
  if(imModelChoice()==="ideogram")return ["hyperstack","deepinfra_ssh"].includes(provider);
  return provider!=="deepinfra"||imModelChoice()==="qwen";
}
function imProvider(){
  if(imLocalOnly())return "local";
  // Preserve the chosen provider across models. Unsupported combinations
  // must block visibly rather than silently starting a Mac job.
  return (imSheetCloud()?imState.sheetCompute:imState.preferredCompute)||"local";
}
function imComputeConfig(){
  const provider=imProvider();
  if(provider==="local")return {provider:"local"};
  const selected=window.stargateCompute?.imageConfig?.(provider,imSheetCloud(),imModelChoice())||null;
  if(imModelChoice()==="moss"&&selected){
    const node={...selected,profile:"workbench"};
    delete node.tela; // MOSS uses standard CUDA on the same node, never H3 native weights.
    return node;
  }
  return selected;
}
function imRemote(){return imProvider()!=="local"}
function imH3LicenseNeeded(){return $("imSheet").checked&&$("imBackend").value==="h3"&&["hyperstack","deepinfra_ssh"].includes(imProvider())}
let imH3LicenseScope="",imH3LicenseLocale="";
function imH3LicenseClear(){
  $("imH3LicenseCheck").checked=false;
  $("imH3UserRegion").value=$("imH3NodeRegion").value="";
}
function imH3LicenseUpdate(){
  const needed=imH3LicenseNeeded(), c=imComputeConfig(), scope=needed?[c?.node_id,c?.index,c?.gpu,c?.minutes,c?.rate,c?.cache].join("|"):"";
  if(scope!==imH3LicenseScope){imH3LicenseClear();imH3LicenseScope=scope}
  $("imH3SheetLicense").hidden=!needed;
  const locale=document.documentElement.lang==="en"?"en":"zh-Hans";
  if(needed&&locale!==imH3LicenseLocale&&window.videoModelStudio){
    for(const id of ["imH3UserRegion","imH3NodeRegion"])window.videoModelStudio.fillRegions($(id),"h3image",locale);
    imH3LicenseLocale=locale;
  }
  for(const id of ["imH3UserRegion","imH3NodeRegion","imH3LicenseCheck","imH3LicenseRead"])$(id).disabled=!!(imState.job||imState.batch||imState.loading);
}
function imH3LicenseOK(){
  const vm=window.videoModelStudio;
  return !imH3LicenseNeeded()||!!vm&&$("imH3LicenseCheck").checked&&["imH3UserRegion","imH3NodeRegion"].every(id=>vm.eligible($(id).value,"h3image"));
}
function imH3LicenseFields(){
  return imH3LicenseNeeded()?{license_use_confirmed:imH3LicenseOK(),license_use:"license_permitted",license_region_confirmed:imH3LicenseOK(),
    license_user_region:$("imH3UserRegion").value,license_node_region:$("imH3NodeRegion").value}:{};
}
function imComputeMessage(){
  return imRemote()?(imComputeConfig()?"云端图片生成 · 提交前确认上传和费用":"图片云端环境待配置 · 尚未提交"):"本机运行 · 不上传图片和提示词";
}
function imBlockReason(submission=true){
  if(submission&&window.stargatePreset?.imagePending?.())return window.stargatePreset.imagePendingReason();
  if(!imAllowedProvider(imProvider()))return "当前环境不支持所选模型，请选择兼容的运行环境。不会自动切换或提交。";
  if(imModelChoice()==="moss"){
    if(imState.refs.length||$("imSheet").checked||imState.resume)return "MOSS-Image 仅支持文生图，请清空参考图或切换模型。";
    if(submission&&!imRemote()&&!imState.moss?.bytes)return "请连接 Data 盘或在模型路径选择完整的 MOSS-Image SFT MLX 8-bit 目录。";
    if(submission&&!imRemote()&&!imState.moss?.runtime)return "缺少 MOSS-Image MLX 环境，请运行 setup_moss.sh";
    if($("imNegative").value.trim()&&$("imGuidance").valueAsNumber<=1)return "使用负面提示词时请将 CFG 设为大于 1";
  }
  if(imState.resume&&!$("imSheet").checked)return "请保持人物设定图模式或取消续用。";
  if($("imSheet").checked&&$("imBackend").value==="ideogram")return "Ideogram 不支持人物设定图，请选择 Qwen-Image 2.1 或 MiniMax H3 Image。";
  if($("imSheet").checked&&!["1152x864","1440x1088","1728x1280","2048x864","2048x640"].includes($("imSheetSize").value))return "请选择有效的设定图尺寸。";
  if(imState.refs.some(r=>r.missing))return "参考图已不可用，请移除后重新添加。";
  if(!$("imSheet").checked&&imState.mask?.missing)return "手动蒙版已不可用，请移除后重新添加。";
  if(imModelChoice()==="ideogram"&&!imRemote()&&imState.refs.length)return "请先移除 Ideogram 的参考图（仅支持文生图）。";
  if($("imSheet").checked&&imState.refs.length>8)return "人物设定图最多 8 张参考图";
  if($("imSheet").checked){
    const roles=imState.refs.map(imSheetRole);
    if(imSheetRoles.some(r=>r!=="wardrobe"&&roles.filter(x=>x===r).length>1))return "脸部、正面、左侧和背面各只能指定一张参考图";
  }
  if(submission&&imRemote()&&!imComputeConfig())return "请点击「配置图片云端环境…」，为当前图片模式选择并应用运行环境；不会切换视频环境，也不会启动任务。";
  if(submission&&imRemote()){
    const c=imComputeConfig(),model=imModelChoice();
    if(model==="ideogram"&&(!c.tela||c.tela.image!=="ideogram"||c.tela.licensed!=="yes"||!c.cache))
      return "云端 Ideogram 需要 Hyperstack 或 DeepInfra SSH、原生 tela、缓存及授权权重。请配置图片运行环境。";
    if(model==="qwen"&&c.provider!=="deepinfra"&&imState.model?.cuda_stock===false)
      return "选中的自定义 MLX 图片权重没有对应的 CUDA 权重。请在模型路径选择原版 Qwen-Image 2.1 或使用本机；不会自动替换。";
    if(c.tela&&c.tela.image!==(model==="qwen"?null:model))
      return "图片模型与原生 tela 不一致，请使用标准 CUDA 或配置对应的原生模型。";
  }
  if(submission&&imSheetCloud()&&imRemote()){
    const c=imComputeConfig();
    if(!["hyperstack","deepinfra_ssh"].includes(c.provider)||c.tela||!c.cache||c.minutes<10)return "云端设定图需要固定 SSH 标准 CUDA、启用模型缓存，建议设置较长总时限（最少 10 分钟）。";
  }
  if(submission&&!imH3LicenseOK())return "请确认 H3 Image 许可、实际所在地及已核实的 GPU 节点地区。";
  if(submission&&!imRemote()&&!imState.ready)return "本机图片模型不可用，请配置模型路径。";
  return "";
}
function imControls() {
  const sheet=$("imSheet").checked;
  $("imSheetOptions").hidden=!sheet;
  $("imFormat").closest(".im-row").hidden=sheet;
  const h3 = $("imBackend").value === "h3";
  const ideo = $("imBackend").value==="ideogram";
  const moss=imModelChoice()==="moss";
  $("imWidth").step=$("imHeight").step=moss?"16":"32";
  const model = moss ? imState.moss : ideo ? imState.ideogram : h3 ? imState.h3 : imState.model;
  if (model) {
    imState.ready = !!model.bytes;
    $("imLabel").textContent = h3 ? "MiniMax H3 Image" : model.label;
    $("imPath").textContent = $("imPath").title = model.path;
  } else imState.ready = false;
  const remote=imRemote(), compute=imComputeConfig(), provider=imProvider();
  if(remote)imState.ready=!!compute;
  $("imDevice").textContent = remote?(compute?videoCloud.engine(compute):imProviderNames[provider]):ideo?"Apple Silicon · MPS":h3 ? "Apple Silicon · Metal" : "Apple Silicon · MLX";
  for(const option of $("imCompute").options)option.disabled=!imAllowedProvider(option.value);
  $("imCompute").value=provider;
  $("imBackend").querySelector('[value="qwen"]').textContent=provider==="deepinfra"?"Qwen Image 3.0 Pro · Hosted API":"Qwen-Image 2.1";
  if(provider==="deepinfra"&&imModelChoice()==="qwen"){
    $("imLabel").textContent="Qwen Image 3.0 Pro · Hosted API";
    $("imPath").textContent=$("imPath").title="DeepInfra · Qwen/Qwen-Image-3.0-Pro";
  }
  $("imComputeConfigure").hidden=!remote||!imAllowedProvider(provider);
  $("imComputeConfigure").textContent=remote&&!compute?"配置图片云端环境…":"配置云端环境…";
  $("imCompute").title="查看当前图片运行环境。不会更改视频计算资源。";
  $("imSteps").disabled = h3;
  $("imQuantize").closest(".im-pair").hidden = $("imAdvanced").hidden = h3;
  if (h3) $("imSteps").value = 6;
  const busy = !!(imState.job || imState.batch);
  $("imSheetAutoFit").disabled=busy||imState.loading||!sheet;
  $("imCompute").disabled=busy||imState.loading;
  $("imComputeConfigure").disabled=busy||imState.loading;
  const multi = $("imBatchCount").valueAsNumber > 1;
  $("imBatchHelp").hidden = !multi;
  $("imBatchSeeds").disabled = !multi || busy;
  $("imBatchCount").disabled = busy||!!imState.resume;
  for(const id of ["imPresetImport","imPresetExport","imPresetApply"])$(id).disabled=busy||imState.loading;
  $("imPresetExport").disabled ||= !!window.stargatePreset?.imagePending?.();
  $("imPresetApply").disabled ||= !!window.stargatePreset?.imageReading?.();
  $("imStop").textContent = imState.batch?.seeds.length > 1 ? "停止本批" : "停止任务";
  const edit = imEngine() === "edit";
  const count = imState.refs.length;
  const limit = $("imGenerate").checked ? 1 : $("imSheet").checked ? 8 : 10;
  const quantized = imState.model?.bits;
  const enough = $("imSteps").valueAsNumber >= 10;
  const kv = $("imKV").checked;
  $("imRecovery").hidden = busy || imState.loading || !imState.unfinished;
  $("imReviewRecovery").hidden=busy||imState.loading||!imState.recoverable?.sheet_recovery;
  $("imResumeRow").hidden=!imState.resume||busy||imState.loading;
  if(imState.resume)$("imResumeSummary").textContent=document.documentElement.lang==="en"?
    `Reuse ${imState.resume.accepted.length}/4 approved views`:`续用已通过 ${imState.resume.accepted.length}/4 栏`;
  $("imageTaskLog").title=!busy&&!imState.lastJob&&!imState.selected&&imState.unfinished?"查看上次未完成图片任务日志":"查看当前图片的任务日志";
  $("imReuse").disabled=busy||imState.loading;
  $("imUseSheetSource").disabled=busy||imState.loading;
  $("imRun").hidden = busy;
  imH3LicenseUpdate();
  const blocked=imBlockReason();
  const pendingPreset=!!window.stargatePreset?.imagePending?.();
  const pendingUI=()=>{if(pendingPreset){$("imRun").disabled=true;$("imRun").textContent=window.stargatePreset.imageReading()?document.documentElement.lang==="en"?"Reading imported settings…":"正在读取导入参数…":document.documentElement.lang==="en"?"Apply or discard imported settings":"请应用或放弃导入参数";$("imBlockedReason").textContent=window.stargatePreset.imagePendingReason();$("imBlockedReason").hidden=false;}};
  $("imRun").disabled = imState.loading || !imState.ready || !!blocked;
  $("imRun").title=blocked;
  $("imRun").textContent = window.stargatePreset?.imagePending?.()?(document.documentElement.lang==="en"?"Apply or discard imported settings":"请应用或放弃导入参数"):sheet ? (imState.resume?(remote?"续生成剩余视角（云端）":"续生成剩余视角"):(remote?"生成设定图（云端）":"生成设定图")) : !count ? (remote?"生成图片（云端）":"生成图片") :
    edit ? (remote?"按指令编辑（云端）":"按指令编辑") : (remote?"根据底图生成（云端）":"根据底图生成");
  $("imComputeStatus").textContent=sheet?
    imSheetCloud()?(remote?"固定 SSH：4 个视角，最多 12 次生成，Mac 检查与合成。提交前一次确认全部素材上传与总时限。" :"Qwen 与 H3 Image 设定图支持本机或 Hyperstack / DeepInfra SSH 标准 CUDA。其他云端暂不支持；普通图片和视频环境保持不变。"):
    "此模型的设定图仅支持本机，不上传图片和提示词。" : ideo?
    "Ideogram 本机文生图或已验证 SSH 节点的原生 CUDA；云端支持参考编辑，需先预置已授权权重，确认非商业许可或另获授权。" :
    provider==="deepinfra"?"DeepInfra API 使用托管 Qwen Image 3.0 Pro，不运行本机 Qwen 2.1 权重。":
    "图片与视频的运行环境独立。云端任务提交前确认上传和费用。";
  $("imBlockedReason").textContent=blocked;
  $("imBlockedReason").hidden=!blocked;
  $("imStop").hidden = !busy;
  if(!busy)$("imStop").disabled=false;
  if (!busy) $("imProgress").hidden = $("imTiming").hidden = true;
  $("imageStudioButton").classList.toggle("running", busy);
  $("imCommand").textContent = remote?(provider==="deepinfra"?"Qwen Image 3.0 Pro":h3?"MiniMax H3 Image · CUDA":"Qwen Image 2.1 · CUDA"):h3 ? "MiniMax H3 Image · Metal" : "mflux-generate-qwen-2.1" + (edit ? "-edit" : "");
  const native=remote?compute?.tela:null;
  if(native&&native.image===imModelChoice()){
    const label=native.image==="ideogram"?"Ideogram 4.6 dev":"H3 Image · "+(["int4","nvfp4"].includes(native.model)?native.model:"INT8");
    $("imLabel").textContent=label;
    $("imPath").textContent=$("imPath").title="tela · "+videoCloud.engine(compute);
    $("imCommand").textContent=label+" · tela"+(native.size==="canvas"?"":" · "+native.size);
  }
  if(sheet) $("imCommand").textContent=h3?(remote?"MiniMax H3 Image · CUDA × 4":"MiniMax H3 Image · Metal × 4"):remote?"Qwen-Image 2.1 · CUDA × 4":"Qwen-Image 2.1 · MLX × 4";
  $("imKind").textContent = sheet ? "四个视角" : !count ? "文生图" : edit ? "参考图编辑" : "图生图";
  $("imPrompt").placeholder = sheet ? (count?"已有参考图时可留空，默认沿用原人物和服装。":"描述同一个人的五官、发型、身材、衣服、鞋和配饰…") : count ? "描述要修改的地方，以及希望保留的内容…" : "描述主体、场景、构图和光线…";
  $("imChars").textContent = $("imPrompt").value.length + ($("imSheet").checked?" / 4200":" / 5000");
  $("imFile").multiple = limit > 1;
  $("imChoose").disabled = count >= limit;
  $("imChoose").textContent = limit === 1 ? "添加底图…" : "添加参考图…";
  $("imClear").hidden = $("imRefs").hidden = !count;
  $("imDragHint").hidden=count<2;
  imSheetRefControls(busy||imState.loading);
  $("imRefHint").textContent = imState.refs.some(r=>r.missing)?"参考图已不可用，请移除后重新添加。":sheet && count>limit ? "人物设定图最多 8 张参考图" : count > limit ? "多图请选指令编辑" : count ? count + " / " + limit + " 张"
    : $("imAuto").checked ? "添加后自动切换到指令编辑" : "最多 " + limit + " 张";
  $("imManual").hidden = sheet || !count;
  $("imMaskPreview").hidden = !imState.mask;
  $("imMaskThumb").style.filter = $("imMaskInvert").checked ? "grayscale(1) invert(1)" : "grayscale(1)";
  $("imEditControls").hidden = sheet || h3 || !edit || !count;
  $("imBaseControls").hidden = sheet || edit || !count;
  imStrengthControls(h3,!!count && !edit);
  $("imCustom").hidden = sheet || $("imFormat").value !== "custom";
  $("imQuantize").disabled = !!quantized;
  if (quantized) $("imQuantize").value = String(quantized);
  const cuda=remote&&["colab","deepinfra_ssh","hyperstack"].includes(provider);
  const bits=$("imQuantize").value;
  const cudaHint="CUDA · "+(bits==="6"?"6-bit → INT8":bits==="4"?"NF4":bits==="8"?"INT8":
    $("imPrecision").value==="float16"?"FP16":"BF16");
  const warn = cuda?cudaHint:quantized ? "模型已量化为 " + quantized + "-bit，沿用文件精度。"
    : $("imQuantize").value === "none" ? "不量化需要更多内存。达到内存保护阈值时任务会停止。" : "";
  if(native){
    $("imQuantize").closest(".im-pair").hidden=true;
    $("imQuantHint").textContent=$("imCommand").textContent;
  }else $("imQuantHint").textContent = warn;
  $("imQuantHint").hidden = h3 || !warn;
  if (h3 && !imState.ready && !busy && !remote) $("imBlockedReason").textContent="需要独立的 H3 Image 模型目录，请在模型路径中设置。";
  $("imCfgHint").textContent = edit ? "负面提示词在 CFG 大于 1 时生效。" : "标准生成需要同时设置 CFG 大于 1 和负面提示词才能启用引导。";
  $("imGenerateCache").hidden = edit;
  $("imEditCache").hidden = !edit;
  $("imStepCache").disabled = !enough || !kv;
  $("imRatio").disabled = !enough;
  if (!enough || !kv) $("imStepCache").checked = false;
  if (!enough) $("imRatio").value = "0";
  $("imAuto").closest(".im-modes").hidden=moss||ideo&&!sheet;
  $("imLowRam").closest("label").hidden=moss;
  $("imMedia").disabled=ideo&&!remote;
  $("imSettings").disabled=busy||imState.loading;
  $("imSettings").textContent=ideo?"模型下载…":"切换模型…";
  if(ideo){
    if(!remote)$("imDevice").textContent="Apple Silicon · MPS";
    $("imCommand").textContent=remote?"Ideogram 4.6 dev · CUDA · tela":"Ideogram 4.6 dev · INT8 · Euler";
    $("imKind").textContent=remote&&count?"参考图编辑":"文生图";
    $("imRun").disabled=!!(blocked||!remote&&count||!imState.ready||imState.loading);
    $("imRun").textContent=sheet?"生成设定图":remote?(count?"按指令编辑（云端）":"生成图片（云端）"):"生成图片";
    $("imChoose").disabled=!remote||count>=10;
    if(!remote)$("imRefHint").textContent=count?"请清空参考图":!imState.ready?"模型尚未安装完整":"仅文生图 · CFG 1";
    $("imQuantize").closest(".im-pair").hidden=$("imAdvanced").hidden=$("imQuantHint").hidden=true;
    $("imEditControls").hidden=$("imBaseControls").hidden=true;
    $("imManual").hidden=!remote||!count||sheet;
  }
  if(moss){
    $("imComputeStatus").textContent=remote?"MOSS-Image SFT · CUDA BF16，首次约 27.22 GB。确认后节点下载并校验权重，仅发送提示词与生成参数。":"本机 MLX · 8-bit · 分阶段加载，不上传提示词。";
    $("imLabel").textContent=remote?"MOSS-Image SFT · CUDA BF16":"MOSS-Image SFT · MLX 8-bit";
    if(remote)$("imPath").textContent=$("imPath").title="OpenMOSS-Team/MOSS-Image-SFT";
    $("imKind").textContent="文生图";
    $("imCommand").textContent=$("imLabel").textContent;
    $("imRun").textContent=remote?"生成图片（云端）":"生成图片";
    $("imPrompt").placeholder=document.documentElement.lang==="en"?'Describe the image and put exact lettering in quotes…':'描述画面，把要出现在图中的文字放进引号，例如「星门」…';
    $("imChoose").disabled=$("imMedia").disabled=true;
    $("imRefHint").textContent="仅文生图 · 支持中文、英文及排版 JSON";
    $("imQuantize").closest(".im-pair").hidden=$("imQuantHint").hidden=true;
    $("imEditControls").hidden=$("imBaseControls").hidden=$("imManual").hidden=true;
    $("imGenerateCache").hidden=$("imEditCache").hidden=true;
    $("imCfgHint").textContent="MOSS-Image 使用 CFG 引导，负面提示词在 CFG 大于 1 时生效。";
    $("imSummary").textContent="CFG "+$("imGuidance").value+(remote?" · CUDA BF16":" · MLX 8-bit");
    pendingUI();return;
  }
  $("imSummary").textContent = "CFG " + $("imGuidance").value +
    ($("imLowRam").checked ? (cuda?" · CPU offload":" · 低内存") : "");
  pendingUI();
}
function imSetFormat(width, height) {
  $("imWidth").value = width;
  $("imHeight").value = height;
  $("imFormat").value = width + "x" + height;
  if (!$("imFormat").value) $("imFormat").value = "custom";
}
function imApplyOptions(p) {
  if (p.image_engine) $("imBackend").value = ["ideogram","h3","moss"].includes(p.image_engine) ? p.image_engine : "qwen";
  if (p.image_engine==="h3") p={...p,image_engine:p.image_strength!=null?"generate":"auto"};
  $(p.image_engine === "edit" ? "imEdit" : p.image_engine === "generate" ? "imGenerate" : "imAuto").checked = true;
  if(p.character_sheet) {
    $("imSheet").checked=true;
    $("imSheetSize").value=(p.requested_width??p.width)+"x"+(p.requested_height??p.height);
    $("imSheetAutoFit").checked=p.sheet_auto_fit!==false;
  } else imSetFormat(p.width ?? 1024, p.height ?? 1024);
  $("imSteps").value = p.steps ?? (imModelChoice()==="moss"?50:40);
  $("imSeed").value = p.seed ?? 42;
  if (!imState.batch) {
    $("imBatchCount").value = 1;
    $("imBatchSeeds").value = "increment";
    $("imBatchInfo").hidden = true;
  }
  $("imQuantize").value = String(p.quantize ?? 4);
  $("imPrecision").value = p.compute_precision ?? "default";
  $("imLowRam").checked = p.low_ram ?? true;
  $("imGuidance").value = p.guidance ?? (imModelChoice()==="moss"?3:1);
  $("imNegative").value = p.negative_prompt ?? "";
  $("imInfluence").value = p.image_strength ?? 0.6;
  $("imStrength").value = p.edit_strength ?? 1;
  $("imMask").value = p.auto_mask ?? "";
  $("imResolution").value = String(p.reference_resolution ?? 1024);
  $("imKV").checked = p.use_kv_cache ?? true;
  $("imStepCache").checked = p.use_step_cache ?? false;
  $("imRatio").value = String(p.step_cache_ratio ?? 0);
  imState.previousEngine=$("imBackend").value;
  imControls();
}
function imSetManual(mask,settings={}) {
  if (imState.mask?.file) URL.revokeObjectURL(imState.mask.url);
  imState.mask=mask;
  $("imMaskInvert").checked=!!settings.mask_invert;
  $("imMaskFeather").value=settings.mask_feather ?? 0;
  if(mask)$("imMaskThumb").src=mask.url;
  else $("imMaskThumb").removeAttribute("src");
  imControls();
}
$("imMaskPick").onclick=()=>$("imMaskUpload").click();
$("imMaskRemove").onclick=()=>imSetManual(null);
$("imMaskUpload").onchange=async()=>{
  const field=$("imMaskUpload"),file=field.files[0],first=imState.refs[0];
  field.value="";
  if(!file || !first)return;
  if(!file.size || file.size>32*1024*1024 || !/\.(png|jpe?g|webp)$/i.test(file.name)){
    imNote("请选择每张 32 MB 以内的 PNG、JPEG 或 WebP 图片",true);
    return;
  }
  const url=URL.createObjectURL(file);
  try{
    const img=new Image();
    img.src=url;
    await img.decode();
    if(first!==imState.refs[0]){URL.revokeObjectURL(url);return}
    imSetManual({file,url});
  }catch{
    URL.revokeObjectURL(url);
    imNote("请选择有效的黑白图",true);
  }
};
function imReferences(refs) {
  if(imState.mask && refs[0]!==imState.refs[0])imSetManual(null);
  for (const old of imState.refs) {
    if (old.file && !refs.includes(old)) URL.revokeObjectURL(old.url);
  }
  imState.refs = refs;
  $("imRefs").replaceChildren(...refs.map((ref, index) => {
    const thumb = document.createElement("button");
    const img = document.createElement("img");
    img.alt = "参考图 " + (index + 1);
    img.src = ref.url;
    img.draggable=false;
    thumb.draggable=true;
    thumb.dataset.idx=index;
    thumb.title = ref.missing?"参考图已不可用，请移除后重新添加。":"移除第 " + (index + 1) + " 张图片";
    thumb.classList.toggle("im-missing-ref",!!ref.missing);
    thumb.setAttribute("aria-label", thumb.title);
    thumb.append(img);
    thumb.onclick = () => imReferences(imState.refs.filter(x => x !== ref));
    return thumb;
  }));
  imControls();
}

// Explicit reference roles and local-only cropping. The original media item
// is never moved, edited or deleted. Only selected crops enter the draft.
const imSheetRoles=["identity","front","left","back","wardrobe"];
const imSheetRoleLabels={identity:"脸部身份",front:"正面构图",left:"左侧构图",back:"背面构图",wardrobe:"服装细节"};
function imSheetRole(ref,index){
  return imSheetRoles.includes(ref.sheetRole)?ref.sheetRole:index===0?"identity":"wardrobe";
}
function imRoleOptions(select){
  select.replaceChildren(...imSheetRoles.map(role=>new Option(imSheetRoleLabels[role],role)));
}
imRoleOptions($("imSheetRefRole"));
function imSheetRefControls(busy){
  const refs=imState.refs, i=Math.max(0,refs.indexOf(imState.refPick));
  imState.refPick=refs[i]||null;
  $("imSheetRefTools").hidden=!$("imSheet").checked||!refs.length;
  const pick=$("imSheetRefPick");
  pick.replaceChildren(...refs.map((r,n)=>new Option(String(n+1)+" · "+imSheetRoleLabels[imSheetRole(r,n)],String(n))));
  pick.value=String(i);
  $("imSheetRefRole").value=refs.length?imSheetRole(refs[i],i):"identity";
  pick.disabled=$("imSheetRefRole").disabled=$("imCropSheetRef").disabled=busy||!refs.length;
  if(refs[i]?.missing)$("imCropSheetRef").disabled=true;
}
$("imSheetRefPick").onchange=()=>{imState.refPick=imState.refs[Number($("imSheetRefPick").value)];imControls()};
$("imSheetRefRole").onchange=()=>{
  if(imState.job||imState.batch||imState.loading||!imState.refPick)return;
  imState.refPick.sheetRole=$("imSheetRefRole").value;imControls();
};
function imCropRectangle(width,height,values){
  if(![width,height,...values].every(Number.isFinite)||values.length!==4)throw Error("选择有效裁切区域");
  const [x,y,w,h]=values;
  if(x<0||y<0||w<=0||h<=0||x+w>100.00001||y+h>100.00001)throw Error("选择有效裁切区域");
  const a=Math.round(x*width/100),b=Math.round(y*height/100),
    c=Math.min(width,Math.round((x+w)*width/100)),d=Math.min(height,Math.round((y+h)*height/100));
  if(c-a<32||d-b<32)throw Error("选择有效裁切区域");
  return [a,b,c-a,d-b];
}
async function imCropFile(img,rect,role){
  const [x,y,w,h]=rect, factor=Math.min(1,2048/Math.max(w,h));
  const canvas=document.createElement("canvas");
  canvas.width=Math.round(w*factor);canvas.height=Math.round(h*factor);
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  if(!ctx)throw Error("选择有效裁切区域");
  // WKWebView may return a transparent canvas for a lazily decoded image.
  // Materialize the cropped bitmap, force a pixel readback before encoding,
  // and never add an empty reference. No pixels leave the Mac here.
  let bitmap=null,raster=null;
  try{
    if(typeof createImageBitmap==="function"){
      try{bitmap=await createImageBitmap(img,x,y,w,h)}catch{}
    }
    for(let attempt=0;attempt<2;attempt++){
      ctx.clearRect(0,0,canvas.width,canvas.height);
      if(bitmap)ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
      else ctx.drawImage(img,x,y,w,h,0,0,canvas.width,canvas.height);
      const data=ctx.getImageData(0,0,canvas.width,canvas.height);
      for(let i=3;i<data.data.length;i+=4)if(data.data[i]){raster=data;break}
      if(raster)break;
      if(bitmap){bitmap.close?.();bitmap=null}
      await new Promise(resolve=>requestAnimationFrame(resolve));
    }
    if(!raster)throw Error("裁切结果为空，请重新选择视角");
    ctx.putImageData(raster,0,0);
  }finally{bitmap?.close?.()}
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
  if(!blob||!blob.size||blob.size>32*1024*1024)throw Error("选择有效裁切区域");
  const file=new File([blob],"sheet-"+role+".png",{type:"image/png"});
  return {file,url:URL.createObjectURL(file),sheetRole:role};
}
const imCropDialog=document.createElement("dialog");
imCropDialog.id="imSheetCrop";imCropDialog.setAttribute("aria-labelledby","imCropTitle");
imCropDialog.innerHTML=`<header><strong id="imCropTitle">裁切人物参考图</strong><button type="button" id="imCropClose">取消</button></header>
  <div class="im-crop-body"><p class="im-help">拖选单个视角，或输入百分比。确认后仅替换当前参考项，原图保留。可添加多个分栏。</p>
  <div class="im-crop-stage"><div id="imCropWrap"><img id="imCropImage" alt="参考图" draggable="false"><span id="imCropBox"></span></div></div>
  <div class="im-crop-grid">
    <label>左 %<input id="imCropX" type="number" min="0" max="100" step="0.01" value="0"></label>
    <label>上 %<input id="imCropY" type="number" min="0" max="100" step="0.01" value="0"></label>
    <label>宽 %<input id="imCropW" type="number" min="0.1" max="100" step="0.01" value="100"></label>
    <label>高 %<input id="imCropH" type="number" min="0.1" max="100" step="0.01" value="100"></label>
  </div>
  <div class="im-row"><select id="imCropPreset" aria-label="分栏"><option value="">手动选择</option>
    <option value="equal1">等宽四栏 1</option><option value="equal2">等宽四栏 2</option><option value="equal3">等宽四栏 3</option><option value="equal4">等宽四栏 4</option>
    <option value="sheet1">设定图版式 1</option><option value="sheet2">设定图版式 2</option><option value="sheet3">设定图版式 3</option><option value="sheet4">设定图版式 4</option>
    </select><label for="imCropRole">参考视角</label><select id="imCropRole"></select><button type="button" id="imCropAdd">预览与添加分栏</button></div>
  <div id="imCropList" aria-label="预览分栏"></div><output id="imCropStatus" role="status" aria-live="polite"></output></div>
  <div class="im-row im-crop-actions"><button type="button" id="imCropApply" disabled>应用分栏</button></div>`;
document.body.append(imCropDialog);imRoleOptions($("imCropRole"));
let imCropSource=null,imCropItems=[],imCropDrag=null,imCropGeneration=0,imCropBusy=false;
const imCropInputs=["imCropX","imCropY","imCropW","imCropH"];
function imCropValues(){return imCropInputs.map(id=>$(id).valueAsNumber)}
function imCropSet(values){
  const rounded=values.map(v=>Math.round(v*100)/100);
  rounded[2]=Math.min(rounded[2],100-rounded[0]);rounded[3]=Math.min(rounded[3],100-rounded[1]);
  rounded.forEach((v,i)=>$(imCropInputs[i]).value=String(Math.round(v*100)/100));
  imCropPreview();
}
function imCropPreview(){
  const [x,y,w,h]=imCropValues(),box=$("imCropBox"),img=$("imCropImage");
  let ok=false;
  try{
    imCropRectangle(img.naturalWidth,img.naturalHeight,[x,y,w,h]);ok=true;
    Object.assign(box.style,{left:x+"%",top:y+"%",width:w+"%",height:h+"%"});
  }catch{}
  box.hidden=!ok;
  $("imCropAdd").disabled=!ok||imCropBusy||imCropItems.length+imState.refs.length-1>=8;
}
function imCropList(){
  $("imCropList").replaceChildren(...imCropItems.map(ref=>{
    const card=document.createElement("button"),img=document.createElement("img");
    card.type="button";card.title="删除此分栏";card.setAttribute("aria-label","删除此分栏");
    img.src=ref.url;img.alt=imSheetRoleLabels[ref.sheetRole];card.append(img,imSheetRoleLabels[ref.sheetRole]," ×");
    card.onclick=()=>{if(imCropBusy)return;URL.revokeObjectURL(ref.url);imCropItems=imCropItems.filter(r=>r!==ref);imCropList()};
    return card;
  }));
  $("imCropApply").disabled=imCropBusy||!imCropItems.length;
  imCropPreview();
}
function imCropDiscard(){
  ++imCropGeneration;imCropBusy=false;
  for(const r of imCropItems)URL.revokeObjectURL(r.url);
  imCropItems=[];imCropSource=null;imCropDrag=null;$("imCropImage").removeAttribute("src");
}
$("imCropClose").onclick=()=>imCropDialog.close();
imCropDialog.addEventListener("close",()=>{if(!imCropDialog.open)imCropDiscard()});
for(const id of imCropInputs)$(id).oninput=()=>{$("imCropPreset").value="";imCropPreview()};
$("imCropImage").onload=()=>{
  const img=$("imCropImage");
  for(const o of $("imCropPreset").options)if(o.value.startsWith("sheet"))
    o.disabled=!imSheetBounds(img.naturalWidth,img.naturalHeight,1);
  imCropPreview();
};
$("imCropPreset").onchange=()=>{
  const mode=$("imCropPreset").value,img=$("imCropImage"),n=Number(mode.at(-1));
  if(mode.startsWith("equal"))imCropSet([(n-1)*25,0,25,100]);
  else if(mode.startsWith("sheet")){
    const r=imSheetBounds(img.naturalWidth,img.naturalHeight,n);
    if(r)imCropSet([100*r[0]/img.naturalWidth,100*r[1]/img.naturalHeight,100*r[2]/img.naturalWidth,100*r[3]/img.naturalHeight]);
  }
};
function imCropPoint(e){
  const r=$("imCropImage").getBoundingClientRect();
  return [Math.max(0,Math.min(100,100*(e.clientX-r.left)/r.width)),Math.max(0,Math.min(100,100*(e.clientY-r.top)/r.height))];
}
$("imCropWrap").onpointerdown=e=>{
  if(e.button!==0||imCropBusy)return;
  imCropDrag=imCropPoint(e);$("imCropWrap").setPointerCapture?.(e.pointerId);e.preventDefault();
};
$("imCropWrap").onpointermove=e=>{
  if(!imCropDrag)return;
  const [x,y]=imCropPoint(e),[a,b]=imCropDrag;
  $("imCropPreset").value="";imCropSet([Math.min(x,a),Math.min(y,b),Math.abs(x-a),Math.abs(y-b)]);
};
$("imCropWrap").onpointerup=$("imCropWrap").onpointercancel=()=>{imCropDrag=null};
$("imCropAdd").onclick=async()=>{
  if(imCropBusy||!imCropSource)return;
  const gen=imCropGeneration,role=$("imCropRole").value,img=$("imCropImage");
  if(role!=="wardrobe"&&(imCropItems.some(r=>r.sheetRole===role)||
      imState.refs.some((r,i)=>r!==imCropSource&&imSheetRole(r,i)===role))){
    $("imCropStatus").textContent="脸部、正面、左侧和背面各只能指定一张参考图";return;
  }
  try{
    const rect=imCropRectangle(img.naturalWidth,img.naturalHeight,imCropValues());
    if(imCropItems.some(r=>r.cropRect?.join()===rect.join()))throw Error("该分栏已添加，请选择其他视角");
    imCropBusy=true;imCropList();
    const ref=await imCropFile(img,rect,role);
    if(gen!==imCropGeneration||!imCropDialog.open){URL.revokeObjectURL(ref.url);return}
    ref.cropRect=rect;imCropItems.push(ref);$("imCropStatus").textContent="";
    $("imCropRole").value=imSheetRoles.find(r=>r!=="wardrobe"&&!imCropItems.some(x=>x.sheetRole===r))||"wardrobe";
  }catch(e){if(gen===imCropGeneration)$("imCropStatus").textContent=e.message}
  finally{if(gen===imCropGeneration){imCropBusy=false;imCropList()}}
};
$("imCropApply").onclick=()=>{
  const i=imState.refs.indexOf(imCropSource);
  if(i<0||imCropBusy||!imCropItems.length||imState.job||imState.batch||imState.loading)return;
  const next=imState.refs.slice();next.splice(i,1,...imCropItems);
  if(next.length>8)return;
  const roles=next.map(imSheetRole);
  if(imSheetRoles.some(r=>r!=="wardrobe"&&roles.filter(x=>x===r).length>1)){
    $("imCropStatus").textContent="脸部、正面、左侧和背面各只能指定一张参考图";return;
  }
  imState.refPick=imCropItems[0];imCropItems=[];imReferences(next);
  imCropDialog.close();imNote("已应用分栏，原图保留。");
};
$("imCropSheetRef").onclick=()=>{
  const ref=imState.refPick;
  if(!ref||ref.missing||imState.job||imState.batch||imState.loading)return;
  imCropDiscard();imCropSource=ref;
  $("imCropRole").value=imSheetRole(ref,imState.refs.indexOf(ref));$("imCropPreset").value="";
  $("imCropStatus").textContent="";imCropSet([0,0,100,100]);$("imCropImage").src=ref.url;
  imCropList();imCropDialog.showModal();$("imCropX").focus();
};
function imReadOptions() {
  const sheet=$("imSheet").checked;
  const blocked=imBlockReason(false);
  if(blocked)throw Error(blocked);
  if(sheet && imState.refs.length>8)throw Error("人物设定图最多 8 张参考图");
  if(sheet && $("imPrompt").value.trim().length>4200)throw Error("人物设定最多 4200 字");
  const edit = imEngine() === "edit";
  const count = imState.refs.length;
  const guidance = $("imGuidance").valueAsNumber;
  const negative = $("imNegative").value.trim();
  const custom = !sheet && $("imFormat").value === "custom";
  const [width, height] = custom ? [$("imWidth").valueAsNumber, $("imHeight").valueAsNumber]
    : $(sheet?"imSheetSize":"imFormat").value.split("x").map(Number);
  const params = {
    ...(sheet?{character_sheet:true,sheet_reference_roles:imState.refs.map(imSheetRole),sheet_auto_fit:$("imSheetAutoFit").checked,...(imState.resume?{sheet_resume:imState.resume.job_id}:{})}:{}), mode: "image", image_engine: imEngine(), prompt: $("imPrompt").value.trim(),
    width, height, steps: $("imSteps").valueAsNumber, seed: $("imSeed").valueAsNumber,
    quantize: $("imQuantize").value === "none" ? "none" : Number($("imQuantize").value),
    compute_precision: $("imPrecision").value, low_ram: $("imLowRam").checked,
    guidance, negative_prompt: negative,
  };
  if (sheet && count && !params.prompt) {
    params.prompt = document.documentElement.lang==="en"
      ? "Preserve the first subject’s identity, hair and proportions. Match the outfit, footwear and accessories in the references."
      : "保留第一张参考图中人物的五官、发型和身材比例，沿用参考图中的服装、鞋和配饰。";
  }
  if (!params.prompt) {
    $("imPrompt").focus();
    throw new Error("请先输入提示词");
  }
  if(imModelChoice()==="moss"){
    for(const id of ["imSteps","imSeed","imGuidance",...(custom?["imWidth","imHeight"]:[])]){
      if(!$(id).checkValidity()){$(id).reportValidity();throw Error("请检查数值范围和步长")}
    }
    if(width*height>2400000)throw Error("画布最多 240 万像素，请降低宽度或高度");
    return {mode:"image",image_engine:"moss",prompt:params.prompt,width,height,steps:params.steps,
            seed:params.seed,guidance,negative_prompt:negative};
  }
  if ($("imBackend").value==="ideogram"){
    if(sheet||count&&!imRemote())throw Error("本机 Ideogram 仅支持文生图");
    if(count>10)throw Error("最多 10 张参考图");
    return {mode:"image",image_engine:"ideogram",prompt:params.prompt,width,height,steps:params.steps,seed:params.seed};
  }
  if (!edit && count > 1) throw new Error("标准生成只支持一张底图。请移除多余图片或切到指令编辑。");
  if ($("imBackend").value === "h3") {
    const h3 = {...(sheet?{character_sheet:true,sheet_reference_roles:imState.refs.map(imSheetRole),sheet_auto_fit:$("imSheetAutoFit").checked,...(imState.resume?{sheet_resume:imState.resume.job_id}:{})}:{}),mode:"image",image_engine:"h3",prompt:params.prompt,width,height,steps:6,seed:params.seed};
    for(const id of ["imSeed",...(custom?["imWidth","imHeight"]:[]),...(count && !edit?["imInfluence"]:[])]){
      if(!$(id).checkValidity()){
        $(id).reportValidity();
        throw new Error(id==="imInfluence"?"图生图需要一张底图，重绘强度为 0.05–1":"请检查数值范围和步长");
      }
    }
    if(width*height>2400000)throw new Error("画布最多 240 万像素，请降低宽度或高度");
    if (count && !edit) h3.image_strength = $("imInfluence").valueAsNumber;
    return h3;
  }
  const fields = ["imSteps", "imSeed", "imGuidance"];
  if (custom) fields.push("imWidth", "imHeight");
  if (!sheet && count) fields.push(edit ? "imStrength" : "imInfluence");
  for (const id of fields) {
    if (!$(id).checkValidity()) {
      if (id === "imGuidance") $("imAdvanced").open = true;
      $(id).reportValidity();
      throw new Error("请检查数值范围和步长");
    }
  }
  if (width * height > 2400000) throw new Error("画布最多 240 万像素，请降低宽度或高度");
  if ((negative && guidance <= 1) || (!edit && guidance > 1 && !negative)) {
    $("imAdvanced").open = true;
    $(negative ? "imGuidance" : "imNegative").focus();
    throw new Error(negative ? "负面提示词需要将 CFG 设为大于 1" : "标准生成的 CFG 大于 1 时，请填写负面提示词");
  }
  if (edit) {
    params.use_kv_cache = $("imKV").checked;
    params.use_step_cache = $("imStepCache").checked;
    if (count) {
      params.edit_strength = sheet ? 1 : $("imStrength").valueAsNumber;
      params.reference_resolution = Number($("imResolution").value);
      params.auto_mask = sheet ? "" : $("imMask").value.trim();
    }
  } else {
    params.step_cache_ratio = Number($("imRatio").value);
    if (count) params.image_strength = $("imInfluence").valueAsNumber;
  }
  return params;
}
const imageUrl = (name) => API + "/api/still/" + encodeURIComponent(name);
// Character sheets are saved as one PNG. The native assembler stacks a portrait
// occupying 1/3 of the width in the legacy layouts, with body columns of 2/9.
// The explicit wide layout is four equal columns.
// Crop only the preview, never replace the source image or invoke a render.
function imSheetBounds(width,height,view) {
  if (!["1152x864","1440x1088","1728x1280","2048x864","2048x640"].includes(width+"x"+height) ||
      !Number.isInteger(view) || view<1 || view>4) return null;
  const column=width===2048&&[864,640].includes(height)?512:width*2/9, portrait=width-3*column;
  return view===1 ? [0,0,portrait,height] : [portrait+(view-2)*column,0,column,height];
}
const imViewNames=["整张","脸部特写","正面","左侧","背面"];
function imUpdateSheetPreview() {
  const picture=imState.selected, img=$("imOutput"), canvas=$("imSheetPanel");
  const sheet=!!picture?.character_sheet;
  let ready=sheet && imageStudio.open && img.complete && img.src===imageUrl(picture.name) &&
    !!imSheetBounds(img.naturalWidth,img.naturalHeight,1);
  if (!ready) imState.sheetView=0;
  const bounds=ready && imSheetBounds(img.naturalWidth,img.naturalHeight,imState.sheetView);
  let cropped=false;
  if (bounds) {
    const [x,y,width,height]=bounds;
    canvas.width=width; canvas.height=height;
    try {
      const ctx=canvas.getContext("2d");
      if (ctx) {
        ctx.drawImage(img,x,y,width,height,0,0,width,height);
        canvas.setAttribute("aria-label",imViewNames[imState.sheetView]);
        cropped=true;
      } else ready=false;
    } catch { ready=false; }
  }
  if (!cropped) {
    imState.sheetView=0;
    canvas.width=canvas.height=0;
  }
  canvas.hidden=!cropped;
  img.hidden=!picture || cropped;
  $("imSheetPreview").hidden=!sheet;
  for (const button of $("imSheetPreview").querySelectorAll("button")) {
    const view=Number(button.dataset.sheetView);
    button.disabled=!!view && !ready;
    button.setAttribute("aria-pressed",String(view===imState.sheetView));
  }
}
$("imSheetPreview").addEventListener("click",event=>{
  const button=event.target.closest("button[data-sheet-view]");
  if (!button || button.disabled || !imState.selected?.character_sheet) return;
  imState.sheetView=Number(button.dataset.sheetView);
  imUpdateSheetPreview();
});
$("imOutput").addEventListener("load",imUpdateSheetPreview);
$("imOutput").addEventListener("error",imUpdateSheetPreview);
function selectPicture(pic) {
  if (pic?.name!==imState.selected?.name || pic?.cover_version!==imState.selected?.cover_version) imState.sheetView=0;
  imState.selected = pic;
  $("imEmpty").hidden = !!pic;
  $("imActions").hidden = !pic;
  $("imUseSheetSource").hidden=!pic?.character_sheet;
  if (pic) {
    if(imageStudio.open && $("imOutput").src!==imageUrl(pic.name))$("imOutput").src=imageUrl(pic.name);
    const steps=pic.image_engine==="h3" && pic.image_strength!=null?"最多 6 步":pic.steps+" 步";
    $("imMeta").textContent = (pic.character_sheet ? (document.documentElement.lang==="en"?"Character sheet":"人物设定图")+" · " : "") + pic.width + " × " + pic.height + " · " + steps + " · " + pic.seed+
      (pic.sheet_manual_reviewed?" · "+(document.documentElement.lang==="en"?"Manually reviewed rear view":"经人工核对背面"):"")+
      (pic.sheet_layout_adapted?" · "+(document.documentElement.lang==="en"?"Auto-fitted layout":"自动适配尺寸"):"")+
      (pic.sheet_padding?" · "+(document.documentElement.lang==="en"?"Gray margins · no outpainting":"灰色留白 · 未补绘"):pic.sheet_full_frame?" · "+(document.documentElement.lang==="en"?"Full-frame fit":"完整画面适配"):"");
    $("imMeta").title = pic.image_engine === "moss" ? pic.image_label+" · CFG "+pic.guidance : pic.image_engine === "ideogram" ? "Ideogram 4.6 dev · MPS" : pic.image_engine === "h3" ? "MiniMax H3 Image · Metal" : [pic.image_label, pic.image_engine === "generate" ? "标准生成" : "指令编辑",
      pic.quantize === "none" ? "不量化" : (pic.quantize ?? 4) + "-bit", "CFG " + (pic.guidance ?? 1)].join(" · ");
  } else $("imOutput").removeAttribute("src");
  imUpdateSheetPreview();
  for (const card of $("imStrip").children)
    card.classList.toggle("selected", card.dataset.name === pic?.name);
}
function imCard(pic) {
  const card = document.createElement("div");
  card.dataset.name = pic.name;
  const view = document.createElement("button"),
    trash = document.createElement("button");
  card.dataset.coverUrl="/api/still-cover/"+encodeURIComponent(pic.name);
  card.dataset.version=String(pic.cover_version||"");
  view.dataset.coverTarget="";
  view.setAttribute("aria-label",pic.name);
  view.textContent="▧";
  view.translate = false;
  view.title = (pic.prompt || "").slice(0, 150);
  view.onclick = () => {
    if (!imState.job) {
      imState.lastJob = null;
      if (imState.unfinished) imNote("已选历史图片 · 可查看这张图的日志");
    }
    selectPicture(pic);
  };
  trash.textContent = "删除";
  trash.className = "im-trash";
  trash.title = "移到废纸篓";
  trash.onclick = async () => {
    if (
      !studioLocale.confirm(
        "将这件作品移到废纸篓？\n" + pic.name + "\n\n这张图片及生成参数会一起移走。原始素材和模型保留。",
      )
    )
      return;
    try {
      await api("/api/history/trash", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: pic.name }),
      });
      if (imState.lastJob + ".png" === pic.name) imState.lastJob = null;
      await refreshImages();
    } catch (e) {
      imNote(e.message, true);
    }
  };
  card.append(view, trash);
  return card;
}
let imageRevision=0;
async function refreshImages(prefer = null) {
  const revision=++imageRevision;
  const data = await api("/api/images");
  if(revision!==imageRevision)return;
  const m = data.model;
  if (imState.model?.bits && !m.bits) $("imQuantize").value = "4";
  imState.moss=data.moss;
  imState.ideogram=data.ideogram;
  imState.h3 = data.h3;
  imState.model = m;
  imState.ready = !!m.bytes;
  $("imLabel").textContent = m.label;
  $("imPath").textContent = m.path;
  $("imPath").title = m.path;
  $("imCount").textContent = "图片库 · " + data.items.length;
  if(imageStudio.open)mediaViews.sync($("imStrip"),data.items,p=>p.name+"@"+(p.cover_version||""),imCard);
  selectPicture(
    data.items.find((x) => x.name === (prefer || imState.selected?.name)) || null,
  );
  imState.unfinished = data.unfinished || null;
  imState.recoverable = data.recoverable || (data.unfinished?.sheet_recovery?data.unfinished:null);
  if (!imState.job && !imState.batch) {
    if (imRemote()) imNote(imComputeMessage());
    else if (!imState.ready && $("imBackend").value === "qwen") imNote(m.error || "请设置图片模型目录", true);
    else if (imState.unfinished && !imState.lastJob && !imState.selected) imNote("上次图片任务未完成，可手动恢复参数或查看日志。");
    else imNote("本机运行 · 不上传图片和提示词");
  }
  if (data.active && !imState.job && !imState.batch) {
    imState.job = data.active;
    pollImage();
  }
  imControls();
}
async function pollImage() {
  clearTimeout(imState.timer);
  const id = imState.job;
  if (!id) return;
  try {
    const job = await api("/api/job/" + id);
    if (id !== imState.job) return;
    if(job.owned===false||job.status==="unavailable"||(job.status==="error"&&job.error==="任务不存在")){
      imState.job=null;
      const message=document.documentElement.lang==="en"?"This window cannot confirm the image task. Check Tasks or the original window; remaining jobs were not submitted.":"当前窗口无法确认图片任务状态，请核对任务管理或原工作台；未提交剩余任务。";
      if(imState.batch)imFinishBatch(imState.batch,message,true);
      else {imControls();imNote(message);}
      return;
    }
    if (["done", "error", "cancelled"].includes(job.status)) {
      reportCleanup(id,job);
      imState.lastJob = id;
      imState.job = null;
      if (imState.batch) {
        await imCompleteItem(imState.batch, id, job);
        return;
      }
      imControls();
      const done = job.status === "done";
      await refreshImages(done ? job.result.image : null);
      if (imState.job) return;
      const failure = imState.unfinished?.job_id === id ? imState.unfinished.reason : job.error;
      const message = done ? "图片已保存 · " + imTime(job.elapsed) : failure || "已停止";
      imNote(message, !done);
      if (!imageStudio.open) toast(message, done ? "success" : "error");
      return;
    }
    if(job.status==="cancelling"){
      $("imStop").disabled=true;
      imNote("正在停止，等待清理确认…");
    }else imProgress(job);
  } catch (e) {
    if (imState.job && id !== imState.job) return;
    $("imProgress").hidden = $("imTiming").hidden = true;
    imNote(imState.job ? "进度暂时不可用，正在重试…" : e.message, true);
  }
  if (imState.job) imState.timer = setTimeout(pollImage, 1000);
}
window.showImageStudio = async function () {
  if (imageStudio.open || pathDialog.open) return;
  imageStudio.showModal();
  $("imPrompt").focus();
  try {
    await refreshImages();
  } catch (e) {
    imNote(e.message, true);
  }
};
$("imageStudioButton").onclick = window.showImageStudio;
$("vgRefs")?.insertAdjacentHTML("afterend",'<div class="sgSheetTools"><button type="button" id="vgCreateSheet" class="text-btn">新建人物设定图</button><span class="sgMuted" id="vgDragHint" hidden>拖动缩略图排序，素材编号同步更新。</span></div>');
$("vgCreateSheet")?.addEventListener("click",()=>{
  if (imageStudio.open || pathDialog.open) return;
  if (["ideogram","moss"].includes(imModelChoice())) $("imBackend").value="qwen";
  $("imSheet").checked=true;
  imControls();
  imageStudio.querySelector(".im-scroll").scrollTop=0;
  window.showImageStudio();
});
$("imH3LicenseRead").onclick=()=>window.videoModelStudio?.readLicense("model-license-h3-image.txt",$("imH3LicenseRead"));
for(const id of ["imH3UserRegion","imH3NodeRegion"])$(id).onchange=()=>{$("imH3LicenseCheck").checked=false;imControls()};
$("imBackend").onchange = () => {
  const previous=imState.previousEngine||"qwen";
  if(previous==="moss"){
    imState.mossSteps=$("imSteps").value;
    imState.mossGuidance=$("imGuidance").value;
    $("imGuidance").value=imState.beforeMossGuidance||"1";
    $("imSteps").value=imState.qwenSteps||40;
  }
  if(imModelChoice()==="moss"){
    if($("imSheet").checked && imState.sheetCompute)imState.preferredCompute=imState.sheetCompute;
    if(previous==="qwen")imState.qwenSteps=$("imSteps").value;
    imState.beforeMossGuidance=$("imGuidance").value;
    $("imAuto").checked=true;
    $("imSteps").value=imState.mossSteps||50;
    $("imGuidance").value=imState.mossGuidance||3;
  } else if ($("imBackend").value==="ideogram") {
    $("imAuto").checked=true;
    if (!$("imSteps").disabled) imState.qwenSteps=$("imSteps").value;
    $("imSteps").value=16;
  } else if ($("imBackend").value==="h3") {
    if (imState.previousEngine!=="ideogram") imState.qwenSteps=$("imSteps").value;
    imState.qwenInfluence=$("imInfluence").value;
    $("imInfluence").value=imState.h3Influence || "0.6";
  } else {
    imState.h3Influence=$("imInfluence").value;
    $("imSteps").value=imState.qwenSteps || 40;
    $("imInfluence").value=imState.qwenInfluence || "0.6";
  }
  imState.previousEngine=$("imBackend").value;
  if (!imState.job) imNote(imComputeMessage());
  imControls();
};
$("imCompute").onchange=()=>{
  if(imState.job||imState.batch||imState.loading){imControls();return}
  const choice=$("imCompute").value;
  if(!imProviders.includes(choice)||!imAllowedProvider(choice)){imControls();return}
  if(imSheetCloud())imState.sheetCompute=choice;
  else imState.preferredCompute=choice;
  window.stargateCompute?.chooseImage?.(choice,imSheetCloud(),imModelChoice());
  imNote(imComputeMessage());imControls();
};
$("imComputeConfigure").onclick=()=>{
  if(imRemote()&&!imState.job&&!imState.batch&&!imState.loading)window.stargateCompute?.configureImage?.(imProvider(),imSheetCloud(),imModelChoice());
};
window.addEventListener("imagecomputechange",e=>{
  if(!imLocalOnly()&&!!e.detail?.sheet===imSheetCloud()&&(!e.detail?.model||e.detail.model===imModelChoice())&&imProviders.includes(e.detail?.provider)&&imAllowedProvider(e.detail.provider)){
    if(imSheetCloud())imState.sheetCompute=e.detail.provider;
    else imState.preferredCompute=e.detail.provider;
    if(!imState.job&&!imState.batch)imNote(imComputeMessage());
    imControls();
  }
});
$("imClose").onclick = () => imageStudio.close();
imageStudio.addEventListener("close",()=>{
  if(imageStudio.open)return;
  imH3LicenseClear();
  $("imStrip").replaceChildren();
  $("imOutput").removeAttribute("src");
  imUpdateSheetPreview();
});
$("imSettings").onclick = () => window.showModelPaths(imModelChoice()==="moss"?"moss":imModelChoice()==="ideogram"?"downloads":"image");
$("imChoose").onclick = () => $("imFile").click();
$("imClear").onclick = () => imReferences([]);
$("imFile").onchange = () => {
  const files = Array.from($("imFile").files);
  $("imFile").value = "";
  if (!files.length) return;
  if (files.some(f => !f.size || f.size > 32 * 1024 * 1024 || !/\.(jpe?g|png|webp)$/i.test(f.name))) {
    imNote("请选择每张 32 MB 以内的 PNG、JPEG 或 WebP 图片", true);
    return;
  }
  const limit = $("imGenerate").checked ? 1 : $("imSheet").checked ? 8 : 10;
  if (files.length + imState.refs.length > limit) {
    imNote("当前模式最多使用 " + limit + " 张图片", true);
    return;
  }
  imReferences([...imState.refs, ...files.map(file => ({file, url: URL.createObjectURL(file)}))]);
  if (!imState.job) imNote("已添加图片，点击缩略图可移除");
};
$("imFormat").onchange = () => {
  if ($("imFormat").value !== "custom") imSetFormat(...$("imFormat").value.split("x").map(Number));
  imControls();
};
imageStudio.addEventListener("change", imControls);
$("imPrompt").oninput = () => { $("imChars").textContent = $("imPrompt").value.length + ($("imSheet").checked?" / 4200":" / 5000"); };
$("imReset").onclick = () => {
  imState.resume=null;
  imApplyOptions({});
  imSetManual(null);
  if (!imState.job) imNote("已恢复默认参数");
};
// The local service admits one active image at a time. Snapshot inputs once,
// then advance only after a confirmed success. Never retry an uncertain POST.
function imBatchPlan(seed, count, strategy) {
  if (!Number.isInteger(count) || count<1 || count>12) throw Error("图片数量应为 1 至 12 张");
  if (seed===-1 || (count>1 && strategy==="random")) return Array(count).fill(-1);
  if (seed+count-1>2147483647) throw Error("递增种子超出范围，请降低起始值");
  return Array.from({length:count},(_,i)=>seed+i);
}
function imBatchStatus(batch, finished=false) {
  const total=batch.seeds.length;
  $("imBatchInfo").hidden=total===1;
  $("imBatchLabel").textContent=finished?"已保存张数":"批量进度";
  $("imBatchStatus").textContent=(finished?batch.saved:Math.min(total,batch.saved+1))+" / "+total;
}
function imFinishBatch(batch, message, failed=false) {
  if (imState.batch!==batch) return;
  imBatchStatus(batch,true);
  imState.batch=null;
  imState.loading=false;
  imControls();
  imNote(message,failed);
  if (!imageStudio.open) toast(message,failed?"error":"success");
}
async function imCancelCurrent() {
  const id=imState.job;
  if (!id) return;
  try {
    const result=await api("/api/cancel/"+id,{method:"POST"});
    if (result.ok && imState.job===id) imNote("正在停止…");
  } catch(e) {
    if (imState.job===id) imNote(e.message,true);
  }
}
async function imSubmitNext(batch) {
  if (batch.stopped) return imFinishBatch(batch,"已停止");
  imBatchStatus(batch);
  $("imProgress").hidden=$("imTiming").hidden=true;
  imNote("正在检查图片模型…");
  try {
    const params={...batch.params,seed:batch.seeds[batch.saved]};
    const data=await videoCloud.submit({params},batch.compute,true);
    if (!data.job_id) throw Error("未收到图片任务编号，请检查图片库再重试");
    batch.ids.push(data.job_id);
    imState.unfinished=null;
    imState.recoverable=null;
    imState.resume=null;
    imState.job=data.job_id;
    imState.loading=false;
    imControls();
    imNote(batch.stopped?"正在停止…":"已加入队列…");
    if (batch.stopped) await imCancelCurrent();
    pollImage();
  } catch(e) {
    imFinishBatch(batch,e.message,true);
  }
}
async function imCompleteItem(batch,id,job) {
  const done=job.status==="done";
  if (done) batch.saved++;
  try {
    await refreshImages(done ? job.result.image : null);
  } catch(e) {
    imFinishBatch(batch,e.message,true);
    return;
  }
  if (!done) {
    const reason=imState.unfinished?.job_id===id ? imState.unfinished.reason : job.error;
    return imFinishBatch(batch,reason||"已停止",true);
  }
  if (batch.saved===batch.seeds.length) {
    return imFinishBatch(batch,batch.saved===1?"图片已保存 · "+imTime(job.elapsed):"本批图片已全部保存");
  }
  await imSubmitNext(batch);
}
$("imRun").onclick = async () => {
  if (imState.batch || imState.job || imState.loading || !imState.ready || imBlockReason()) return;
  try {
    const params = {...imReadOptions(),...imH3LicenseFields()};
    if(imRemote()&&imModelChoice()==="ideogram"){
      params.license_use_confirmed=imComputeConfig()?.tela?.licensed==="yes";
      params.license_use="ideogram_permitted";
    }
    const seeds=imBatchPlan(params.seed,imState.resume?1:$("imBatchCount").valueAsNumber,$("imBatchSeeds").value);
    const refs = [...imState.refs];
    const mask = !params.character_sheet && refs.length && imState.mask;
    if(mask){
      if(!$("imMaskFeather").checkValidity())throw Error("蒙版羽化范围为 0–64 像素");
      params.mask_invert=$("imMaskInvert").checked;
      params.mask_feather=$("imMaskFeather").valueAsNumber;
    }
    ++imageRevision;
    const batch=imState.batch={params,compute:imComputeConfig(),seeds,ids:[],saved:0,stopped:false};
    imBatchStatus(batch);
    imState.loading = true;
    imH3LicenseClear();
    imControls();
    if (refs.length) {
      params.sources = [];
      for (const ref of refs) {
        if (batch.stopped) return imFinishBatch(batch,"已停止");
        imNote("正在准备参考图 " + (params.sources.length + 1) + " / " + refs.length);
        if (!ref.path) ref.path = await uploadRefFile(ref.file);
        params.sources.push(ref.path);
      }
    }
    if(mask && !batch.stopped){
      imNote("正在准备手动蒙版…");
      if(!mask.path)mask.path=await uploadRefFile(mask.file);
      params.manual_mask=mask.path;
    }
    await imSubmitNext(batch);
  } catch (e) {
    if (imState.batch) imFinishBatch(imState.batch,e.message,true);
    else imNote(e.message,true);
  }
};
$("imStop").onclick = async () => {
  if (imState.batch) {
    imState.batch.stopped=true;
    imNote("正在停止…");
  }
  await imCancelCurrent();
};
$("imReveal").onclick = () =>
  window.webkit.messageHandlers.folders.postMessage("image:" + imState.selected.name);
function restoreImageSettings(p, recovery = false) {
  if (!p || imState.loading || imState.job || imState.batch) return;
  if (recovery) {
    if (($("imPrompt").value || imState.refs.length) && !studioLocale.confirm("用上次任务替换当前的提示词、参考图和参数？不会启动生成。")) return;
    imState.lastJob = p.job_id;
  } else if ((imState.refs.some(r => !r.path) || (imState.mask && !imState.mask.path)) && !studioLocale.confirm("复用时会替换当前选择的参考图，继续吗？")) return;
  imState.resume=null;
  imH3LicenseClear();
  $("imPrompt").value = p.prompt || "";
  const missing=new Set(p.missing_sources||[]);
  imReferences((p.sources || []).map((path,i) => ({path,sheetRole:p.sheet_reference_roles?.[i],missing:missing.has(path), url: API + "/api/asset/" + encodeURIComponent(path)})));
  imApplyOptions(p);
  // Restore only the declared compatible environment type. A saved cloud
  // job does not re-activate an old node or copy a stale target/credential.
  if(imSheetCloud()){
    imState.sheetCompute=["hyperstack","deepinfra_ssh"].includes(p.compute_provider)?p.compute_provider:"local";
  } else if(!imLocalOnly()&&imProviders.includes(p.compute_provider))imState.preferredCompute=p.compute_provider;
  if(!$("imSheet").checked&&!imLocalOnly()&&p.compute_provider==="unsupported")imState.preferredCompute="local";
  imSetManual(p.manual_mask && imState.refs.length ?
    {path:p.manual_mask,missing:!!p.missing_mask,url:API+"/api/asset/"+encodeURIComponent(p.manual_mask)} : null,p);
  imControls();
  imageStudio.querySelector(".im-scroll").scrollTop = 0;
  if (imState.job) return;
  const changed = !imRemote()&&p.image_path && (p.image_engine==="moss"?imState.moss:p.image_engine==="h3" ? imState.h3 : p.image_engine==="ideogram"?imState.ideogram:imState.model)?.path !== p.image_path;
  imNote(imRemote()&&!imComputeConfig()?"已恢复参数 · 图片云端环境待配置，尚未提交":changed ? "已恢复提示词和参数。模型与上次不同，请检查模型路径。" :
    p.character_sheet?(imRemote()?"已恢复上次的云端设定图环境和参数 · 尚未提交":"已恢复上次的本机设定图参数 · 不会自动启动"):
    p.compute_provider==="unsupported"?"上次云端环境不支持当前图片工作台，请选择运行环境后再提交。已保留提示词和参数。":
    "已恢复上次的图片环境和参数 · 尚未提交", (imRemote()&&!imComputeConfig())||!!changed||p.compute_provider==="unsupported");
  return true;
}
$("imReuse").onclick = () => restoreImageSettings(imState.selected);
$("imRecovery").onclick = () => restoreImageSettings(imState.unfinished, true);
Object.assign(studioEnglish,{"续生成剩余视角":"Continue missing views","续生成剩余视角（云端）":"Continue missing views (cloud)"});
const imRecoveryDialog=document.createElement("dialog");
imRecoveryDialog.id="imRecoveryDialog";
imRecoveryDialog.setAttribute("aria-labelledby","imRecoveryTitle");
imRecoveryDialog.innerHTML=`<header><h2 id="imRecoveryTitle">未完成设定图</h2><button id="imRecoveryClose" type="button">关闭</button></header>
  <div id="imRecoveryContent"><p class="im-help">只生成缺失视角 · 不重复已通过分栏</p>
  <p class="im-help">保留原参考、模型与参数，新云端提交需重新确认上传和费用。</p>
  <div id="imRecoveryGrid"></div><img id="imRecoveryPreview" alt="预览分栏" hidden><p id="imRecoveryDescription" role="status"></p>
  <div id="imManualRearReview" hidden><p class="im-help">仅当姿态识别不确定、没有已知构图错误时，才可人工核对背面候选。</p>
  <label><input type="checkbox" id="imManualRearCheck"><span>我已查看完整候选，确认只有同一人物、完全背对镜头、发顶及双脚完整、无拼接，外观和服装符合要求。</span></label>
  <button type="button" id="imManualRearFinish" disabled>采用该背面候选并本机合成</button></div></div>
  <footer><button type="button" id="imDiscardRecovery">移除恢复数据…</button><button type="button" class="generate-btn" id="imResumeRecovery">续用此前通过的分栏</button></footer>`;
document.body.append(imRecoveryDialog);
$("imRecoveryClose").onclick=()=>imRecoveryDialog.close();
$("imClearResume").onclick=()=>{imState.resume=null;imControls()};
let imReviewRecord=null,imReviewCandidate=null,reviewSaving=false;
function setViewReview(side){
  const en=document.documentElement.lang==="en";
  const phrase=key=>en?studioEnglish[key]||key:key;
  const box=$("imManualRearReview");
  box.querySelector("p").textContent=side?
    (en?"Check the left profile when clothing hides the ankles. This only saves a new recovery copy.":"长裙或护甲遮住脚踝时，请核对左侧全身图。会另存恢复副本，不启动生成。"):
    phrase("仅当姿态识别不确定、没有已知构图错误时，才可人工核对背面候选。");
  box.querySelector("span").textContent=side?
    (en?"I checked the whole image. One matching person faces left in profile, with the head and feet intact and no collage.":"已查看整张图，确认同一人物朝画面左侧，头和躯干均为侧面，发顶与双脚完整、无拼接，服装正确。"):
    phrase("我已查看完整候选，确认只有同一人物、完全背对镜头、发顶及双脚完整、无拼接，外观和服装符合要求。");
  $("imManualRearFinish").textContent=side?
    (en?"Keep this profile · prepare back view":"采用左侧候选，准备续生成背面"):
    phrase("采用该背面候选并本机合成");
}
function clearRearReview(){
  imReviewCandidate=null;
  $("imManualRearReview").hidden=true;
  $("imManualRearCheck").checked=false;
  $("imManualRearCheck").disabled=true;
  $("imManualRearFinish").disabled=true;
}
$("imRecoveryPreview").onload=()=>{
  const shown=$("imRecoveryPreview");
  if(imReviewCandidate&&shown.naturalWidth>0&&shown.src.endsWith("/"+encodeURIComponent(imReviewCandidate.file)))
    $("imManualRearCheck").disabled=false;
};
$("imRecoveryPreview").onerror=()=>{
  $("imManualRearCheck").checked=false;$("imManualRearCheck").disabled=true;$("imManualRearFinish").disabled=true;
};
$("imManualRearCheck").onchange=()=>{$("imManualRearFinish").disabled=$("imManualRearCheck").disabled||!$("imManualRearCheck").checked||!imReviewCandidate};
$("imManualRearFinish").onclick=async()=>{
  const rec=imReviewRecord,candidate=imReviewCandidate;
  if(reviewSaving||!rec||!candidate||$("imManualRearCheck").disabled||!$("imManualRearCheck").checked||rec.job_id!==imState.recoverable?.job_id)return;
  reviewSaving=true;
  $("imManualRearFinish").disabled=true;$("imManualRearCheck").disabled=true;
  $("imDiscardRecovery").disabled=$("imResumeRecovery").disabled=true;
  try{
    if(candidate.index===2){
      const data=await api("/api/sheet-recovery/manual-profile",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({job:rec.job_id,candidate:candidate.file,confirmed:true})});
      if(data.checkpoint?.accepted?.length!==3)throw Error("未收到侧面恢复记录");
      const next={...rec,job_id:data.checkpoint.job_id,sheet_recovery:data.checkpoint};
      imState.recoverable=next;
      if(!imRecoveryDialog.open)return;
      imRecoveryDialog.close();
      if(restoreImageSettings(next,true)){
        imState.resume=data.checkpoint;
        $("imBatchCount").value="1";
        imControls();
        imNote(document.documentElement.lang==="en"?"3 views saved. Continue to render the back only.":"已保留三栏。点击续生成剩余视角，只补背面。");
      }
      return;
    }
    const data=await api("/api/sheet-recovery/manual-finish",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({job:rec.job_id,candidate:candidate.file,confirmed:true})});
    if(!data.image||!data.manual_reviewed)throw Error("未收到本机合成结果");
    imState.resume=null;imRecoveryDialog.close();await refreshImages(data.image);
    imNote("背面候选已人工核对并本机合成，无新 GPU 生成。");
  }catch(e){$("imRecoveryDescription").textContent=e.message}
  finally{reviewSaving=false;$("imDiscardRecovery").disabled=$("imResumeRecovery").disabled=false;$("imManualRearCheck").disabled=false;$("imManualRearFinish").disabled=!$("imManualRearCheck").checked||!imReviewCandidate}
};
function reviewSheetRecovery(){
  if(imState.loading||imState.job||imState.batch)return;
  const rec=imState.recoverable, checkpoint=rec?.sheet_recovery;
  if(!checkpoint||checkpoint.job_id!==rec.job_id)return;
  imReviewRecord=rec;
  clearRearReview();
  $("imRecoveryGrid").replaceChildren();$("imRecoveryPreview").hidden=true;
  $("imRecoveryPreview").removeAttribute("src");$("imRecoveryDescription").textContent="";
  const labels=["脸部特写","正面全身","左侧全身","背面全身"];
  const lang=document.documentElement.lang==="en";
  for(const [group,rows,approved] of [["已通过的视角",checkpoint.accepted,true],["待检查的候选",checkpoint.candidates,false]]){
    if(!rows.length)continue;
    const title=document.createElement("h3");title.textContent=lang?studioEnglish[group]:group;
    const list=document.createElement("div");list.className="im-recovery-tiles";$("imRecoveryGrid").append(title,list);
    for(const row of rows){
      const label=labels[row.index];const url=API+"/api/sheet-recovery/"+encodeURIComponent(checkpoint.job_id)+"/"+encodeURIComponent(row.file);
      const button=document.createElement("button");button.type="button";button.className="im-recovery-tile";
      const img=new Image();img.src=url;img.alt=lang?studioEnglish[label]||label:label;
      const text=document.createElement("span");text.textContent=img.alt+(approved?(lang?" · Approved":" · 已通过"):" · Seed "+row.seed);
      button.append(img,text);
      button.onclick=()=>{
        if(reviewSaving)return;
        clearRearReview();
        $("imRecoveryPreview").src=url;$("imRecoveryPreview").hidden=false;
        $("imRecoveryDescription").textContent=approved?text.textContent:(lang?studioEnglish[row.reason]||row.reason:row.reason);
        if(!approved&&checkpoint.accepted.length===row.index&&[2,3].includes(row.index)&&["无法确认全身姿势","无法确认脚踝位置"].includes(row.reason)){
          setViewReview(row.index===2);
          imReviewCandidate=row;$("imManualRearReview").hidden=false;
          if($("imRecoveryPreview").complete)$("imRecoveryPreview").onload();
        }
      };
      list.append(button);
    }
  }
  $("imResumeRecovery").disabled=!checkpoint.accepted.length&&checkpoint.remaining===4&&!checkpoint.candidates.length;
  imRecoveryDialog.showModal();
}
$("imReviewRecovery").onclick=reviewSheetRecovery;
$("imResumeRecovery").onclick=()=>{
  const rec=imReviewRecord;
  if(!rec||rec.job_id!==imState.recoverable?.job_id)return;
  if(!restoreImageSettings(rec,true))return;
  imState.resume=rec.sheet_recovery;
  $("imBatchCount").value="1";
  imControls();imRecoveryDialog.close();
  imNote(imRemote()&&!imComputeConfig()?"已恢复参数 · 图片云端环境待配置，尚未提交":"只生成缺失视角 · 不重复已通过分栏",imRemote()&&!imComputeConfig());
};
$("imDiscardRecovery").onclick=async()=>{
  const rec=imReviewRecord;
  if(!rec||!studioLocale.confirm("移除此未完成任务的恢复分栏与失败候选？原参考、任务参数、日志和已有作品保留。"))return;
  try{
    await api("/api/sheet-recovery/discard",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({job:rec.job_id,confirmed:true})});
    if(imState.resume?.job_id===rec.job_id)imState.resume=null;
    imRecoveryDialog.close();await refreshImages();imNote("已移除该任务的本机恢复分栏。");
  }catch(e){$("imRecoveryDescription").textContent=e.message}
};
$("imUseSheetSource").onclick=async()=>{
  const picture=imState.selected;
  if(!picture?.character_sheet||imState.job||imState.batch||imState.loading||!studioLocale.confirm("将这张已生成的设定图按实际版式分成四张参考图，并替换当前参考项？原作品与提示词保留。"))return;
  const created=[];
  imState.loading=true;imControls();
  try{
    const shown=$("imOutput"), img=shown.src===imageUrl(picture.name)&&shown.complete&&shown.naturalWidth?shown:new Image();
    if(img!==shown){img.src=imageUrl(picture.name);await img.decode()}
    if(img.naturalWidth!==picture.width||img.naturalHeight!==picture.height||!imSheetBounds(img.naturalWidth,img.naturalHeight,1))
      throw Error("选定作品的尺寸与设定图不符，请使用手动分栏。");
    for(let i=1;i<=4;i++)created.push(await imCropFile(img,imSheetBounds(img.naturalWidth,img.naturalHeight,i),imSheetRoles[i-1]));
    if(!imageStudio.open||imState.selected!==picture)throw Error("选定作品已更改");
    if(["ideogram","moss"].includes(imModelChoice()))$("imBackend").value="qwen";
    $("imSheet").checked=true;imState.refPick=created[0];
    imReferences(created);imNote("已添加四张单独视角，原作品保留。请描述要修改的服装或人物细节。");
  }catch(e){for(const r of created)if(!imState.refs.includes(r))URL.revokeObjectURL(r.url);imNote(e.message,true)}
  finally{imState.loading=false;imControls()}
};
async function imShare(picture) {
    const response = await fetch(imageUrl(picture.name));
    if (!response.ok) throw new Error("图片已不可用");
    const body = new FormData();
    body.append("file", await response.blob(), picture.name);
    return api("/api/upload", { method: "POST", body });
}
for(const [id,target] of [["imToRef","ref"],["imToSwap","swap"]]){
  $(id).onclick=async()=>{
    $(id).disabled=true;
    try{
      const picture=imState.selected, data=await imShare(picture);
      if(await window.sgApplyMedia([{kind:"image",path:data.path,name:picture.name,sheet:!!picture.character_sheet}],target)){
        imageStudio.close();
        $(target==="swap"?"vgRefs":"refImages").scrollIntoView({block:"nearest"});
      }
    }catch(e){imNote(e.message,true)}
    finally{$(id).disabled=false}
  };
}
$("imSend").onclick = async () => {
  try {
    if (uploaded.first && !studioLocale.confirm("将当前视频首帧换成这张图片？")) return;
    const picture=imState.selected,ticket=beginMediaImport("first");
    try{
      const data=await imShare(picture);
      if(!ticket.current()||!imageStudio.open||picture!==imState.selected)return;
      imageStudio.close();
      document.querySelector('#modeGroup [data-mode="i2v"]').click();
      setFrame("first",data.path);
    }finally{ticket.end()}
    toast("已设为视频首帧", "success");
  } catch (e) {
    imNote(e.message, true);
  }
};
