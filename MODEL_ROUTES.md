# Stargate 模型与运行环境 / Model execution

## 长期规则

用户先选定任务的运行环境，切换模型时保留环境。模型决定使用哪份权重，运行环境决定在哪里执行。选择云节点后，先显示模型、参数、将要上传的素材、预计下载量和费用提示。用户确认后，由节点下载所需的指定版本文件、验证完整性并执行。启用缓存时复用通过验证的文件。缺少云端实现、许可、容量或下载来源时明确停止。禁止静默切换成本机执行、替换为其他权重、自动开机或自动创建计费任务。

Each new generative model needs a reviewed cloud-node path. Keep the selected device when changing a model. Never send local weights or API credentials inside a render packet. Keep image, video and assistant resources independent. Record exceptions in this table and add offline tests in [test_model_routes.py](app/test_model_routes.py).

## 分镜排队 / Storyboards

- 在「分镜批量」导入 MD 或 TXT，选择镜头并点「加入队列」。可用小数秒，未写时间段时沿用工作台时长。只要存在可运行的生成工作流，就应当让当前和未来的视频生成模型排队。新模型需通过 [分镜回归测试](app/test_storyboard_models.py)。
- 每镜按模型帧率取整，最短输出一帧。长镜按当前模型和设备的单次采样能力自动拆分，保留原种子作为第一段种子，后续种子在核对页逐段列出。每镜的分段总会按原速拼回。LTX 2.5 原生 1080p 单次采样 3 秒以内，其他尺寸 5 秒以内。普通长镜拆分后逐段核对。「自动合并」另控制是否将选中的所有镜头合为一部作品。
- 便携 ZIP 分镜可从「导入分镜…」先预览，每镜使用自己的静态 PNG 首尾锚点，不依赖工作台全局图片编号。确认导入只写入本机素材库与应用参数，不切换节点。H3/VACE 首尾帧、LTX 2.5 2–5个时序图支持指定输出帧数；禁止隐式拆分带锚点的精确镜头，合并前检查真实帧数。LTX 2.5 720p 原生1280×768，成片1280×720，无放大。受限权重仍须本人合法预置及核对上传费用。
- 导入的完整模型/采样参数与每镜独立关键帧分开保存。若工作台模型或参数变化，可使用当前模型先核对转换方案，原始设置仍可单独恢复。兼容标准 H3/Sulphur 或 LTX 2.5 使用全部定时锚点，其他首尾帧模型可按相邻锚点明确分段并去掉共享边界帧；首帧、外观参考、文生等能力可由用户明确选择有损转换。目标帧率不同需展示映射与实际帧数/时长并另行确认。不会重新上传或修改运行节点，提交前仍需冻结批次并正常审核上传、许可、算力与费用。独立锚点不跨硬切自动接尾。
- 不同工作台可在已验证的不同物理 SSH 节点独立批量生成；相同节点仍需等待。其他窗口的活动批次只读显示，不阻止导入、本机编辑或覆盖当前草稿。旧版批次无法识别节点时，仅阻止提交；新版每个窗口私有复制 SSH 配置，切换不覆盖其他窗口；仍须独立核对节点、许可和费用。
- 可用首帧时优先承接上段末帧。纯文生模型或参考位已满时分别生成，切点可能可见。原模型不具备的声音、关键帧、遮罩等能力不会凭空增加。无声模型遇到 `@sound generate` 会在核对页提示。
- 模型与环境分开选择。可在兼容的本机环境或已验证的固定 Hyperstack / DeepInfra SSH 标准 CUDA 节点核对整批。MAGI-2 使用所选标准 CUDA 节点。动态节点仍沿用单次确认流程。许可、存储、显存、素材有效性和用户设定的任务超时仍需满足。
- There is no fixed generated shot count, duration or combined timeline ceiling. Native sampling windows apply to individual executions. The local service checks request size, planning memory and free disk space. It retains progress and referenced media IDs without duplicating segment prompts or persisting license approvals. Stopping or failing the batch prevents later submissions. Already completed clips stay in the gallery.

## H3 CUDA attention / 注意力兼容性

H3 image and video workers on CUDA 12 or earlier select PyTorch SDPA before sampling. This takes precedence over checkpoint INT8 attention preferences. It does not dequantize the checkpoint, change the chosen GPU or start another job. CUDA 13 retains the existing selection. A pre-existing explicit attention override is preserved.

H3 图片和视频在 CUDA 12 及更早的运行环境中使用 PyTorch SDPA，优先于权重内的 INT8 注意力偏好。已有显式覆盖和 CUDA 13 的选择保持不变。计算环境、模型权重、任务核对和费用确认流程不变。

## 导演模式 / Director

自动导演使用[拍摄条件与原声规则](DIRECTOR.md)。H3 视频的 Metal 分词器按发布词表识别对白起止符，补全缺失的特殊词元。自动导演与长剧只把编译后的拍摄提示交给所选视频模型。H3 的对白、语言和角色编号不放进环境声字段。分段提示在上传核对前展开，服务器和本机遵循相同的分段次序，原始导演笔记不进入生成提示。没有增加模型、后配音、静音或自动换模步骤。手动剪辑依然可用。

导演助手与视频执行环境分开选择。「本地 AI」连接用户手动启动的回环服务，服从服务当前载入的模型。助手输出只能描述分镜，不能提供节点、命令、文件名、授权或更换模型。视频任务冻结工作台上的原模型、运行环境与素材。自动模式下本机生成由「一键导演并生成」确认，受限许可与云端任务始终另行核对。手动分镜继续使用原核对页。未增加新模型。

H3 的指定帧以 24 fps 转为 guides，长镜由现有队列按段重排帧号。动作视频按入点截取。数字构图在视频返回本项目后、镜内分段合并后、取下一镜所需尾帧前执行，不随模型请求上传。每镜保留原片，检查输出帧数、帧率、分辨率和声音。支持同一套分镜模型及节点审批路径。相关验证见 [导演 UI 测试](app/tests/director_browser.cjs) 和 [逐帧测试](app/test_director.py)。

### 长剧与执行环境

#### MAGI-2 本机流式推理（B97）

在工作台选择本机和目标精度。W4A8、INT8 使用各自的 41 个分片和索引。模型目录由“模型路径”管理。已有通用编码器、VAE 和 LoRA 会在同一目录中复用。权重必须匹配对应清单。切换精度不会启动下载、改设备或自动改选 QTIP。

Mac 使用独立 Python 进程内已有的 EasyMAGI2 与 Comfy 核心模块，无需启动 ComfyUI 服务。骨干和码表使用两个交替缓冲。确定路由后，每次只安排一个头的有效专家，并在当前头计算时异步预取下一头。若所有专家都被激活，仍须读完整个专家库。预读缓冲估算不含编码器、激活、视频解码等峰值。Metal 内核仅处理匹配的连续 I8 张量，其他形状沿用原权重解码器。计算结果按原有精度合并。运行时仍受内存压力和可用磁盘保护。

云节点继续按原流程核对、下载、校验、缓存与导入。Mac 专用代码不进入云端执行包。离线回归见 `app/test_magi_stream.py`、`app/test_model_routes.py`、`app/test_magi.py` 与 `app/tests/magi_browser.cjs`。

集数、镜数和总片长由故事决定，可选总时长仅影响单片。存在上下文、可用内存、媒体帧率和单次采样窗口约束。长剧先建立本机项目，再分集调用现有队列。许可、节点和订阅授权不写入剧本存档。ChatGPT 与 Google 订阅是独立文本助手，通过官方 CLI 使用账号会话，不改变视频的运行环境。

MAGI-2 本机目录默认为 `/Volumes/Data/models/MAGI-2`，可在「模型路径」中选择包含 `diffusion_models` 的根目录，或在启动时指定 `STARGATE_MAGI_MODELS`。三种精度使用各自的校验清单。推理依赖项目独立的 `StargateRuntime/magi2/inference` 和 EasyMAGI2 组件。标准云节点只接收所选分片清单、程序和本次授权素材。首次运行所需存储量差异很大，缓存可复用，确认前不会创建收费实例。托管 API 和不具备指定采样器的引擎不接受任意模型。

新增测试覆盖本机及云节点模型身份、运行环境保持、无本地权重时打包、许可、缓存与返回路径。新 MPS 大模型路径仍需在具备足够资源和完整授权权重的机器上实测。实际本机视频验证使用的是 pi-H3 两步和最小画布。

## 图片与视频

下表中的标准节点包括 Hyperstack SSH、DeepInfra SSH、Colab、RunPod 和 Modal。可用性取决于已配置的运行环境、卡型、磁盘空间和模型许可。RunPod 和 Modal 使用工作台配置，手动指定的旧版云端预设仍按预设执行。

| 模型或流程 | Mac | 云端下载与运行 |
| --- | --- | --- |
| [MOSS-Image SFT](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT) | [MLX 8-bit](https://huggingface.co/VisualInference/MOSS-Image-SFT-MLX-8bit)，约 14.06 GB | 五种标准节点，官方 SFT BF16 约 27.22 GB。无需先安装 Mac 权重。文生图、排版 JSON、CFG、种子、步数和负面提示词。两种精度不保证像素一致。 |
| Qwen-Image 2.1 | MLX / mflux | 五种标准节点，原版 Diffusers 权重。自定义 MLX 模型不得自动换成原版。 |
| H3 Image | Metal | 五种标准节点或支持的原生 tela。人物设定图另需确认许可。 |
| Ideogram 4.6 dev | MPS | 已验证 SSH 节点的原生 tela。受控权重须由有权使用的用户在节点预置，验证通过后才能执行。 |
| H3 FL2VA / Ref2VA、HyperFlow、Singularity、Remix、pi-H3、Viggle | Metal / MPS，按模式匹配 | 标准节点按任务清单获取模型、文本编码器、VAE 与适配器。H3 Ref2VA BF16 可在本机匹配 BF16 编码器，或选择支持的标准 CUDA。 |
| Sulphur-3 | FL2VA Q4_K_M、FL2VA / Ref2VA BF16 | 标准节点可下载原 Q4_K_M 或所选 BF16。BF16 的 FL2VA 和 Ref2VA 按模式切换，需固定 80 GB 级 GPU。保留各项许可确认。 |
| [Wan 2.1 VACE 14B](VIDEO_MODELS.md#wan-21-vace-14b) | 可选，需完整权重和足够的统一内存 | 五种标准节点，首次按需下载 28 个文件共约 75.14 GB，支持首尾帧、参考图、引导和蒙版视频。建议 80 GB 级 GPU。 |
| Wan 2.1 / 2.2、LTX-Video | MPS | 标准节点按清单加载 Diffusers，至少 24 GB 级 BF16 GPU，保留 LTX 用途确认。 |
| LTX 2.5 22B Distilled | MPS 实验路径，需用户已安装的独立 LTX 环境及五份授权权重 | 有预置校验能力的固定 SSH 标准 CUDA，48GB级 BF16，已验证独立临时盘、5份经授权预置模型文件（不自动下载），8+3双阶段，原生1080p裁剪；实际推理未验证。 |
| HunyuanVideo | MPS，保留双编码器，实际内存需求高 | 标准节点，指定 80 GB 级 GPU 并确认地区和用途。 |
| MAGI-2 | INT8、W4A8、QTIP 逐层读取，MPS 实验模式 | 标准 CUDA 在节点上建立独立运行环境，下载并校验 INT8、W4A8 或 QTIP 分片。H3 精修须单独确认。 |
| RelayVSR 2×（作品库、右键视频超分、对比版或外部视频） | 菜单仅显示本机文件完整的模型，RelayVSR 需同时具备 Flash VAE 2×。外部视频可保留原生 2× 或选 1080p、2K (QHD)、4K、8K。先超分一次，再在 Mac 按画幅等比适配导出尺寸，保留完整画面，云端核对页列出最终尺寸。外部文件通过 Mac 选取器导入本机素材库。强化后在原目录另存并保留作品库副本，不覆盖原文件。通过「强化状态」查看进度，失败后可重新选择同一文件，按原种子和参数续跑已校验分段及分块。最长 120 秒，输入最高 4K，输出 24 fps | 沿用所选环境与审核，云端输入最高 1080p。确认后只传无声视频，按原清单获取 RelayVSR 和解码器，原声在本机合回，新成片进入作品库。外部视频在本机另存到原目录，目录授权和路径不发送到节点。云端重试仍须重新确认。 |
| SwiftVR、SeedVR2、潜空间二采 | 支持本机版本 | 标准节点按相应清单下载。原生 tela 的专用规格按其模型清单执行。 |
| 人物设定图 | Qwen / H3 | 独立的固定 SSH 标准 CUDA 配置。Mac 保留分栏检查、恢复和合成。 |

## 边界与验证

- DeepInfra 托管 API 与 DeepInfra SSH 是两个入口。托管服务只提供其已命名的模型（Wan 3.0、Qwen Image 3.0 Pro、LTX Upscale），不接受任意权重。要使用指定开源模型，选择兼容的标准节点。
- 本机自选文件、额外 LoRA 和私有衍生模型需要精确、可访问且可校验的云端来源。工作台不会将私有权重上传。模型选项中的参考图、换人、遮罩、控制、后处理和分镜能力仍由该模型及对应工作流决定。
- AI 助手有独立的本地 AI、局域网和 DeepSeek 选择。Muse Video CLI、已有的模型 API、OCR/视觉检查、运动校准、深度、FFmpeg 剪辑与合成不是可任意部署到生成节点的模型选择器。图像和视频平台的切换不会复制会话或改变这些服务的凭据。
- 本次检查范围包括标准下载清单、主模型列表、节点选择、参数、任务打包、确认、缓存校验和结果导入。验证使用合成输入和模拟节点，没有为本次检查创建收费环境。离线测试不等同于真实 GPU 渲染成功。

## MOSS-Image 安装

在「图片生成」里选 MOSS-Image SFT 和运行环境。Mac 使用独立的 `moss-mlx` 环境与 [moss-image-mlx](https://github.com/felix-ab/moss-image-mlx)。从源码安装可运行 `bash app/setup_moss.sh /path/to/project [absolute-model-folder]`。云节点单独校验 [固定快照](app/moss_cuda.json) 和上游推理模块，无需运行此 Mac 安装脚本。

### 物件插镜与人物回切
在同批次自动导演的文生模式，若中间只有物件插镜，返回同一场景、同一 take 且造型编号仍相同的角色镜可选择之前人物末帧。只从已核对的本批镜头按序号选取，不能由助手提供文件路径。传递一帧画面，不传音轨。与普通末帧承接共用模型、环境、许可和上传确认逻辑。重新提交或恢复制作时仅核对当前批次，不跨项目取图。普通手动分镜导出不携带这一运行时关系。
