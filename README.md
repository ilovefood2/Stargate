# Stargate

Stargate 是一款在 Apple Silicon 上运行的本地视频和图片工作台。Swift 和 WebKit 负责窗口、文件选择和任务日志。视频使用 MiniMax-H3 和 Metal，图片由本机 mflux 处理。工作台只监听本机回环地址。

## 构建与启动

需要 Apple Silicon、macOS 15 或更高版本、Xcode 命令行工具、Python 3.9 或更高版本以及可用的 ffmpeg、ffprobe。构建会从源代码编译引擎、生成图标并在本机签名。应用未做公证。

```sh
./build.sh
```

将构建好的 Stargate.app 放在生成项目的根目录，与 models 文件夹同级。第一次启动时选择该目录。更换版本前先让队列清空，退出旧应用，再替换应用程序。升级时保留模型和输出目录。

## 本机资源

仓库提供源码、界面和构建脚本。模型、输入素材和推理环境需要在 Mac 上单独准备。工作台的「模型路径」可以设置外置盘上的主模型、编码器、VAE 和加速权重。

| 资源 | 新项目中的默认位置 |
| --- | --- |
| 词表 | `models/FL2VA/tokenizer/tokenizer.json` |
| 文生视频、首帧和首尾帧 | `models/FL2VA/transformer/model.gguf` |
| 参考生成 | `models/Ref2VA/transformer/model.safetensors` |
| 含视觉模块的 H3 编码器 | `models/FL2VA/text_encoder/model.gguf` |
| 视频和音频 VAE | `models/FL2VA/video_vae/source/model.safetensors` 和 `models/FL2VA/audio_vae/model.safetensors` |
| 可选模型和 LoRA | `StargateRuntime/weights/` |
| 生成结果和日志 | `outputs/Stargate/` |

使用默认目录时无需配置。自定义目录名可写入项目根目录下仅保存在本机的 `.stargate-layout.json`。如果移动已有目录，请退出应用，并同步更新 `model-paths.json` 和历史任务中指向旧目录的绝对路径。以下示例使用默认值。

```json
{"runtime": "StargateRuntime", "library": "Stargate"}
```

### 两种 4 步配置

- 文生视频、首帧或首尾帧模式下，选 FL2VA INT8 和 FL2V Turbo 4 步。也可以保留 Q4_K，并按需要在专家模式切换。采样器选 Euler。
- 参考生成模式下，选 Ref2VA 和 Ref2V Turbo 4 步。需要原生采样时，在专家模式选「不使用 LoRA」并设置 20 步。两类 Turbo 权重对应不同任务。
- 在模型目录中加入权重后重新打开应用。「工作台」菜单里的 FL2VA INT8 和 Ref2V Turbo 测试使用合成输入，每项生成一秒视频。两项测试会写入本机作品库，恢复最近一次视频参数时会跳过测试任务。

以下文件按名称自动识别。分卷导入工具可以从指定的本地压缩包提取选定权重，保留已有文件。命令需要在生成项目目录中执行，脚本路径按实际位置填写。

```sh
python3 app/import_weights.py --packages "/path/to/folder-containing-models.zip.001" fl-int8 ref4
```

- `minimax_h3_fl2va_pruned_int8_convrot.safetensors`
- `minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors`
- `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors`

### 其他功能

- 按 ⌘L 查看实时阶段、步数、用时、最后更新时间和原始日志。进度百分比对应当前阶段。Metal 引擎显示「已提交」时，后续还有解码和封装。按 ⌘W 关闭日志不会停止生成。
- 自动时长会优先使用提示词指定的时长和参考音视频长度。可选的本机 Qwen3 估时使用 llama-completion 和资源目录下的 `duration/Qwen3-0.6B-GGUF/Qwen3-0.6B-Q8_0.gguf`，不可用时按动作估时。
- 按 ⌘I 打开图片生成。使用通过 uv 安装的 mflux 和本机 Qwen-Image 2.1 目录，入口为 `mflux-generate-qwen-2.1-edit`。选取参考图可做编辑。
- 高级采样、角色替换及放大使用可选的 PyTorch MPS 环境。将 Python 环境放在资源目录的 `.venv`，或者设置 `STARGATE_PYTHON`。需要本地 ComfyUI 源码目录 `core/`、配套依赖及使用到的 ComfyUI-GGUF、ComfyUI-HyperFlow-Flash、ComfyUI-Viggle-Remake 节点。可选依赖未随仓库分发。
- 项目的模型配置、上传素材、历史任务、日志和自定义灵感库均放在本地。仓库内只提供合成测试输入和界面示例。

## 测试

以下命令需要 Node.js 和 ffmpeg。缺少本机权重的检查会自动跳过。测试使用临时目录，实际的 GPU 推理由「工作台」菜单单独触发。

```sh
/usr/bin/python3 -B -m unittest discover -s app -v
swiftc -swift-version 5 app/TaskLog.swift app/tests/TestTaskLog.swift -o "$TMPDIR/StargateLogTests"
"$TMPDIR/StargateLogTests"
```

## 第三方组件

StargateRender 使用 H3 引擎加载模型、应用 LoRA 并在 Metal 上生成视频。Metal 矩阵运算采用了 ccv 的部分分块调度和 INT8 量化设计。当前构建没有链接独立的 ccv 库，也没有打包 Real-ESRGAN 权重。工作台的 2× 视频放大使用本机 RelayVSR。

构建时会原样保留 [H3 引擎许可](engine/LICENSE) 与 [上游第三方声明](engine/THIRD_PARTY_NOTICES.md)。声明也涵盖上游应用的可选组件。外部模型和可选组件适用各自的许可。
