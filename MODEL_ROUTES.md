# Stargate 模型与运行环境 / Model execution

## 长期规则

用户先选定任务的运行环境，切换模型时保留环境。模型决定使用哪份权重，运行环境决定在哪里执行。选择云节点后，先显示模型、参数、将要上传的素材、预计下载量和费用提示。用户确认后，由节点下载所需的指定版本文件、验证完整性并执行。启用缓存时复用通过验证的文件。缺少云端实现、许可、容量或下载来源时明确停止。禁止静默切换成本机执行、替换为其他权重、自动开机或自动创建计费任务。

Each new generative model needs a reviewed cloud-node path. Keep the selected device when changing a model. Never send local weights or API credentials inside a render packet. Keep image, video and assistant resources independent. Record exceptions in this table and add offline tests in [test_model_routes.py](app/test_model_routes.py).

## 图片与视频

下表中的标准节点包括 Hyperstack SSH、DeepInfra SSH、Colab、RunPod 和 Modal。可用性取决于已配置的运行环境、卡型、磁盘空间和模型许可。RunPod 和 Modal 使用工作台配置，手动指定的旧版云端预设仍按预设执行。

| 模型或流程 | Mac | 云端下载与运行 |
| --- | --- | --- |
| [MOSS-Image SFT](https://huggingface.co/OpenMOSS-Team/MOSS-Image-SFT) | [MLX 8-bit](https://huggingface.co/VisualInference/MOSS-Image-SFT-MLX-8bit)，约 14.06 GB | 五种标准节点，官方 SFT BF16 约 27.22 GB。无需先安装 Mac 权重。文生图、排版 JSON、CFG、种子、步数和负面提示词。两种精度不保证像素一致。 |
| Qwen-Image 2.1 | MLX / mflux | 五种标准节点，原版 Diffusers 权重。自定义 MLX 模型不得自动换成原版。 |
| H3 Image | Metal | 五种标准节点或支持的原生 tela。人物设定图另需确认许可。 |
| Ideogram 4.6 dev | MPS | 已验证 SSH 节点的原生 tela。受控权重须由有权使用的用户在节点预置，验证通过后才能执行。 |
| H3 FL2VA / Ref2VA、HyperFlow、Singularity、Remix、pi-H3、Viggle | Metal / MPS，按模式匹配 | 标准节点按任务清单获取模型、文本编码器、VAE 与适配器。H3 Ref2VA 高清 BF16 专用组合仍要求 Hyperstack 标准 CUDA 与大容量临时盘。 |
| Sulphur-3 | FL2VA Q4_K_M | 标准节点可下载原 Q4_K_M 或所选 BF16。BF16 的 FL2VA 和 Ref2VA 按模式切换，需固定 80 GB 级 GPU。保留各项许可确认。 |
| [Wan 2.1 VACE 14B](VIDEO_MODELS.md#wan-21-vace-14b) | 可选，需完整权重和足够的统一内存 | 五种标准节点，首次按需下载 28 个文件共约 75.14 GB，支持首尾帧、参考图、引导和蒙版视频。建议 80 GB 级 GPU。 |
| Wan 2.1、LTX-Video | MPS | 标准节点按清单加载 Diffusers，至少 24 GB 级 BF16 GPU，保留 LTX 用途确认。 |
| HunyuanVideo | 无原版本机后端 | 标准节点，指定 80 GB 级 GPU 并确认地区和用途。 |
| MAGI-2 | QTIP 实验模式 | Hyperstack 专用运行环境下载并校验 INT8、W4A8 或 QTIP 分片。H3 精修须单独确认。 |
| SwiftVR、SeedVR2、RelayVSR、潜空间二采 | 支持本机版本 | 标准节点按相应清单下载。原生 tela 的专用规格按其模型清单执行。 |
| 人物设定图 | Qwen / H3 | 独立的 Hyperstack 标准 CUDA 配置。Mac 保留分栏检查、恢复和合成。 |

## 边界与验证

- DeepInfra 托管 API 与 DeepInfra SSH 是两个入口。托管服务只提供其已命名的模型（Wan 3.0、Qwen Image 3.0 Pro、LTX Upscale），不接受任意权重。要使用指定开源模型，选择兼容的标准节点。
- 本机自选文件、额外 LoRA 和私有衍生模型需要精确、可访问且可校验的云端来源。工作台不会将私有权重上传。模型选项中的参考图、换人、遮罩、控制、后处理和分镜能力仍由该模型及对应工作流决定。
- AI 助手有独立的本机 Glimmer、Qwen4、局域网和 DeepSeek 选择。Muse Video CLI、已有的模型 API、OCR/视觉检查、运动校准、深度、FFmpeg 剪辑与合成不是可任意部署到生成节点的模型选择器。图像和视频平台的切换不会复制会话或改变这些服务的凭据。
- 本次检查范围包括标准下载清单、主模型列表、节点选择、参数、任务打包、确认、缓存校验和结果导入。验证使用合成输入和模拟节点，没有为本次检查创建收费环境。离线测试不等同于真实 GPU 渲染成功。

## MOSS-Image 安装

在「图片生成」里选 MOSS-Image SFT 和运行环境。Mac 使用独立的 `moss-mlx` 环境与 [moss-image-mlx](https://github.com/felix-ab/moss-image-mlx)。从源码安装可运行 `bash app/setup_moss.sh /path/to/project [absolute-model-folder]`。云节点单独校验 [固定快照](app/moss_cuda.json) 和上游推理模块，无需运行此 Mac 安装脚本。
