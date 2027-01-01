# Additional video models

Expert mode in the existing Video workbench shows these model families. Choose **Text to video** for any family, or **First frame** for Wan 2.2 TI2V, VACE, LTX 0.9/2.5 or Sulphur. All families share the [storyboard queue](MODEL_ROUTES.md#分镜排队--storyboards). Durations below are per sampling pass. Enter a positive duration in seconds, including fractions. Stargate rounds to native frames, splits long shots for review and rejoins each shot at normal speed. Independent Diffusers models produce silent video and keep their own controls.

| Model | local Mac | Standard CUDA nodes |
|---|---|---|
| [Wan 2.1 T2V 1.3B](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers) | MPS, preview / 480p, up to 3 s | preview / 480p, up to 5 s |
| [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers/tree/b8fff7315c768468a5333511427288870b2e9635) | Not integrated locally | preview / 480p / native 1280×736 HD, 24 fps, text / first frame, 5 s per pass |
| [Wan 2.1 VACE 14B](https://huggingface.co/Wan-AI/Wan2.1-VACE-14B-diffusers/tree/db79b90c60bbb45ceec9e41b9d5a4df934538ac4) | Optional MPS, preview / 480p, up to 3 s, substantial memory required | Preview / 480p / 720p, up to 5 s, text, keyframes or references |
| [LTX-Video 2B v0.9](https://huggingface.co/Lightricks/LTX-Video/tree/8984fa25007f376c1a299016d0957a37a2f797bb) · academic/research only | MPS, T2V/I2V, preview / 480p, up to 3 s | T2V/I2V, preview / 480p / 720-class, up to 5 s |
| [LTX 2.5 22B Distilled](https://huggingface.co/Lightricks/LTX-2.5/tree/69ecadd4932572caf956135d41cbcdbd697aa442) | Not integrated locally | Existing Hyperstack standard CUDA (48GB-class, driver 570+); 2-stage native 1080p, up to 3s, other sizes up to 5s; gated preloaded weights only |
| [Original HunyuanVideo 13B](https://github.com/Tencent-Hunyuan/HunyuanVideo) | Not supported in this release | T2V, verified 80GB-class A100/H100/H200, up to 5 s |
| [Sulphur-3](https://huggingface.co/SulphurAI/Sulphur-3) | H3 FL2VA, [Q4_K_M GGUF conversion](https://huggingface.co/Abiray/Sulphur-3-GGUF) | H3 FL2VA and Ref2VA, upstream BF16, verified 80GB-class GPU |

Wan / LTX / Hunyuan videos are silent (no integrated audio). Their output is 16 / 24 / 24 fps respectively. Local MPS and full H3 require sufficient unified memory, free disk and verified models; a compatible architecture is not a speed or quality guarantee. The initial integration is validated by offline packet, UI, model integrity and pipeline import checks, not paid cloud generation.

## Wan 2.2 TI2V 5B
Select **Wan 2.2 · TI2V 5B** in expert mode; choose Text to video or First frame, a verified standard CUDA node (no native tela), and native HD. The original 1280×704 example is 720-class; Stargate uses a valid 1280×736 canvas divisible by the 32-pixel VAE/transformer stride and optionally crops to exact 1280×720 (no upscaling). The requested output is 24 fps, silent. The approved node downloads and SHA-verifies 20 official pinned Diffusers files (~34.20 GB) into the existing guarded model workspace. No model weights on the Mac are needed. The worker uses the actual `WanImageToVideoPipeline` for I2V, `WanPipeline` for T2V, BF16, FP32 VAE, CFG 5 and automatic model CPU offload for GPUs below 55 GiB. Requires a supported BF16 24 GB-class or larger GPU and sufficient node RAM/disk; real throughput and headroom depend on the selected hardware.

中文：选择 Wan 2.2 · TI2V 5B、首帧或文生视频、标准 CUDA；默认采样高清选项为 1280×736，选择「720p · 无缩放裁剪」可导出 1280×720，24fps，无音轨。提示词工具 → 导入参数 / 应用完整参数 / 导出完整参数… 是所有视频和图片模型通用的版本化 JSON 参数工具，旧 Wan2.2 专用 JSON 仍可导入。导入后为待应用预览：先点「应用完整参数」并确认，或「放弃预览」；两者均未执行时不会开始新生成。图片工作台也提供同名入口。模型/模式、采样参数、适用控制项及通用运行环境提示可保存，不含媒体路径、节点地址、密钥或历史费用授权。首帧与 GPU 仍需单独选择。MCP 需在当前 app 启用并明确授权控制，list_models 的 cloud_models 列出按需模型；stage_video 指定 model、runtime=hyperstack、gpu，人工载入后 generate 指定 expected_model、expected_provider、expected_gpu 仅打开真实费用与上传核对，不能代按确认。Cloud runtime and node never switch automatically.

Official Apache-2.0 weights are pinned at the linked [snapshot](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers/tree/b8fff7315c768468a5333511427288870b2e9635); the [upstream license](https://github.com/Wan-Video/Wan2.2/blob/1ea34ff48f87168174e12956e200b1d908b1c5ff/LICENSE.txt) is byte-identical to the bundled Wan 2.1 Apache license. These are not VACE or H3 weights. No claim of live quality or inference timing is made.

## Portable timed storyboards

Select **Shots & presets → Import shots… → ZIP**. A bounded uncompressed ZIP holds a UTF-8 `manifest.json` and referenced still PNGs under `anchors/`; no node address, credential, executable, absolute path, extra member or symlink. Preview before importing to the local library and applying the exact model settings. The file format uses the v2 full-settings preset under `preset`, `stargate_storyboard: "timeline"`, `version: 1`, `title`, `fps`, and ordered `shots`. Each shot has `title`, `frames` (exact output count), `seed`, `prompt`, and `keyframes: [{"frame": 0, "file": "anchors/start.png"}, ...]`. Distinct frames begin at 0 and end at `frames-1`. H3 and VACE accept two endpoints; LTX 2.5 accepts up to five explicit anchors. The last output offset maps to the final native frame; other offsets retain their original position. Native sampling dimensions can exceed the output canvas; LTX 2.5 720p (1280×768 → 1280×720) fits the source inside the output canvas and pads to native size before inference. This is temporal conditioning rather than exact pixel reproduction. A single batch review covers all selected shots and assets, with the normal license and compute approval. LTX 2.5 remains silent; local original sound can be muxed separately after the verified exact-frame merge.

## LTX 2.5 22B Distilled

This is the official **native** Lightricks DistilledPipeline, not LTX-Video 0.9, a renamed Wan or a Diffusers substitute. [Pinned inference source v1.6.3](https://github.com/Lightricks/LTX-2/tree/c3a7efb18256cba2d76cc32f5b47811d7c9ad642), Apache-2.0 code; [pinned model](https://huggingface.co/Lightricks/LTX-2.5/tree/69ecadd4932572caf956135d41cbcdbd697aa442), separate [LTX-2.x Community model license](app/model_notices/LTX-2.x-Community.txt), including use restrictions and commercial-license conditions. Commercial entities with annual revenue of at least USD 10 million need a commercial license for commercial use. The app includes **no weights or credentials**, cannot accept the model terms on your behalf, and does not automatically fetch protected gated files.

1. In Expert mode select **LTX 2.5 · 22B Distilled**. Expand **First-time license & node setup** and open the official model terms. Personally sign into Hugging Face and select Agree and Access if you accept their terms, including the disclosed sharing of contact details with Lightricks.
2. Select and verify your already rented **Hyperstack standard CUDA** node with cache enabled and a mounted user-owned independent disk at `/ephemeral`. In its private SSH terminal log in using the official HF CLI interactively with a **Read** token permitted to access gated repositories. Do not paste tokens into commands, chat, presets or Stargate. Do not add a Git credential. The app can copy an interactive login command for the existing A6000 environment, open official token settings, and perform an explicit metadata-only access check using the node's own session (no file download, no upload).
3. After authorizing the storage/time required, personally run the app's guarded **Copy manual preload command** in that node's terminal. It checks the mounted private model folder, refuses symlinks, checks at least 100 GiB initial space and stops after 60 minutes (+30 seconds termination grace). Existing partial data can be retained. If that node has no HF CLI, install it per the [official Hugging Face CLI guide](https://huggingface.co/docs/huggingface_hub/guides/cli) before using the exact model revision and five components. The required layout is under `/ephemeral/data/stargate-ssh-v1/models/69ecadd4932572caf956135d41cbcdbd697aa442/`, corresponding to the pinned repo:
   - `diffusion_models/ltx-2.5-22b-distilled-transformer-bf16.safetensors`
   - `text_encoders/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors`
   - `vae/ltx-2.5-video-vae-bf16.safetensors`
   - `vae/ltx-2.5-audio-vae-bf16.safetensors`
   - `latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors`

   Total: **71,114,917,404 bytes**. Preflight checks the exact paths and sizes before upload; the worker verifies every SHA-256 before loading. It will never silently retrieve gated weights. Preserve the independent storage; the VM's system disk is not a fallback.
4. Select text, first image, first/last images or 2–5 ordered timeline keyframes; late frames guide rather than guarantee pixel-identical matches. Choose **1080** sampling (native two-stage 960×544 → 1920×1088), **1080p · crop only** (final 1920×1080 without external upscaling), 24fps, 2s, seed 42, BF16 **Disk offload**, keyframe strength 0.8. Distilled uses the fixed upstream 8+3 denoising schedule (11 updates, no CFG slider); the model's first-stage latent is refined by the second at full canvas. Generated audio is discarded. For a 2s export, synthesize 49 native frames and export 48. A 3s 1080p pass is the current tested software limit; longer shots must be expressly planned as separate rows, not silently repeated or billed. Portrait uses transposed dimensions. Neither input conditioning nor resolution guarantees visual fidelity.
5. Select **Check official access & preload** to see whether the SSH node's existing read session can access the official metadata and whether all five files are present by size. Read and confirm model-license scope yourself, review the actual upload and rental estimate, and click the ordinary paid confirmation only if you approve. Use the universal complete preset route or MCP `stage_video` with explicit `model=ltx25_distilled_22b`, `runtime=hyperstack`, exact `gpu`, mode, 1920×1088, seconds, seed, `offload=disk`, `strength=0.8`; the app requires the same model and node and never clicks the paid approval or accepts the license via MCP.

The isolated native runtime pins Torch 2.9.1 matching the verified CUDA 12.8/13.0 driver branch, Transformers 5.14.1, official LTX source, no optional NATTEN kernels and no FP8 hardware-kernel assumption. Disk offload requires at least 24 GiB available system RAM; CPU offload requires 64 GiB. At least 44 GiB visible GPU memory and 40 GiB free before packet upload. These conservative thresholds and the formal tests are not live inference performance guarantees. First-time installed code/dependencies and SHA checks run within the reviewed job timeout; disk-offloaded 22B models can be slow. No actual gated weights, paid inference, or 1080p generation have been exercised in B83's release tests.

中文：专家模式 → LTX 2.5 → 首次授权与服务器准备。先本人在官方网站接受条款，再在已验证 GPU 的 SSH 终端交互登录 Read token（不把 token 输入应用或聊天），核对挂载存储与费用后再手动预置权重。磁盘 offload 为 RAM 受限设备的推荐起点；参数导入/导出不包含许可确认、节点标识、媒体或密钥。模型生成、上传与费用仍需用户确认。

## Wan 2.1 VACE 14B

在专家模式选择「Wan 2.1 · VACE 14B」。使用 Hyperstack 时选择标准 CUDA，关闭原生 tela。无需 Mac 权重。提交前核对所选节点、素材和下载量。初次需要约 75.14 GB 模型空间，另需运行环境和临时空间。建议使用 80 GB 级显卡，在同一节点启用缓存。下载和校验会占用节点时间。

Select **Wan 2.1 · VACE 14B** in expert mode. The model uses the existing [standard CUDA routes](MODEL_ROUTES.md). Selecting the model does not contact a GPU node. The approved job downloads and checks 28 pinned files on the selected node. Reserve space for the 75.14 GB checkpoint, environment and scratch data. Enable caching on the same node for reuse.

- Text to video accepts a prompt. First frame and first/last frame use the workbench image slots. Input images are center-cropped to the chosen aspect ratio.
- References accept up to three stills and two clips. Clip 1 is a control sequence such as motion, depth or edges. Optional clip 2 is its aligned mask. White regions regenerate and black regions condition on the original. See the [Diffusers VACE reference](https://huggingface.co/docs/diffusers/main/api/pipelines/wan).
- The guide and mask start at zero, use the same center crop and cover the requested duration. Remove attached audio first. Output is silent at 16 fps. The internal extra frame required by the sampler is removed on export, preserving both generated endpoints in first/last mode.
- Defaults are 50 UniPC steps, CFG 5 and conditioning scale 1. Try a short 480p clip before a longer generation. The optional local verification key is wan_vace_14b. The model uses the [Wan-AI Apache 2.0 release](https://huggingface.co/Wan-AI/Wan2.1-VACE-14B-diffusers).

## Local setup

By default, the app looks for these paths on the mounted Data volume. Model Paths lets you choose another existing location without moving the originals:

- `/Volumes/Data/models/Wan2.1-T2V-1.3B-Diffusers` (~28.93 GB)
- `/Volumes/Data/models/LTX-Video` (~28.42 GB)
- `/Volumes/Data/models/Sulphur-3/Sulphur-3-Q4_K_M.gguf` (~11.56 GB)

For Wan/LTX, create the separate `StargateRuntime/video-mps` Python environment in the **selected project root** if it does not already exist. The tested import combination is macOS ARM64 Python with torch 2.9.1, Diffusers 0.43.0, transformers 5.27.1, huggingface-hub 2.9.0, accelerate, sentencepiece, protobuf, ftfy, Pillow, safetensors and imageio-ffmpeg. Do not replace your H3 or Qwen environments. Refer to the upstream packages for current platform support.

Fixed revisions and every component size/SHA256 are recorded in `app/video_models.json`. Download those exact files from the listed public repositories (no entire repository with alternate weights). Use the bundled verifier from a Terminal, with the **model directory** as its argument. This reads and hashes the existing files and does not launch any renderer:

```sh
python3 "/path/to/Stargate.app/Contents/Resources/video_models.py" --verify wan21 "/Volumes/Data/models/Wan2.1-T2V-1.3B-Diffusers"
python3 "/path/to/Stargate.app/Contents/Resources/video_models.py" --verify ltx "/Volumes/Data/models/LTX-Video"
```

In expert mode, choose **Sulphur-3 · BF16** once. The selector follows the generation mode. Text, first frame and first/last frame use FL2VA. Reference generation and H3 character replacement use [the publisher’s Ref2VA variant](https://huggingface.co/SulphurAI/Sulphur-3/blob/988224b9913740d60ee54b5a53c7a892467edc76/README.md). The publisher marks this variant as not separately trained. Test a short clip first. Entering character replacement from Sulphur BF16 selects the H3 engine. Viggle uses its own model choices.

The two pinned checkpoints are about 40.2 GB each and download independently to the selected standard CUDA node after review. The local Mac can display and select this series for setup. Use the setup button to select an eligible GPU and leave native tela off. Changing model or mode never starts a download or a job. The local GGUF remains FL2VA only.

For Sulphur, the exact GGUF revision/file and SHA256 are in `app/video_models.py`. The H3 encoder, video/audio VAEs remain required. Refresh the model list after installation. The original H3 adapters are not automatically enabled for Sulphur; it defaults to Euler, 20 steps.

## Cloud and license

See [model execution](MODEL_ROUTES.md) for supported nodes. After confirmation the selected CUDA node downloads and verifies matching weights. Hyperstack checks its dedicated scratch volume before upload. Cache persistence and charges depend on the selected provider.

## Exact sources and terms

Stargate’s publicly downloadable app contains code and model manifests, **no model weights**. Software availability does not grant model rights. Obtain weights directly through each verified upstream source in a permitted location and use. In the app, restricted model jobs require explicit acceptance of the applicable complete license and declared actual user and cloud-node countries where territorial restrictions apply. Unknown and excluded countries fail closed. LTX v0.9 additionally requires declared academic or research use. Acceptance and country choices are not saved in history/drafts and are reset when compute changes. No geolocation service is contacted; users must verify the actual locations against the original terms, including the provider console.

- **Wan 2.1 T2V 1.3B:** [official Diffusers weights](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers/tree/0fad780a534b6463e45facd96134c9f345acfa5b), Apache 2.0. The [original project license](https://github.com/Wan-Video/Wan2.1/blob/main/LICENSE.txt) is included.
- **LTX-Video 2B v0.9:** [exact pinned Diffusers snapshot](https://huggingface.co/Lightricks/LTX-Video/tree/8984fa25007f376c1a299016d0957a37a2f797bb), official [December 11, 2024 conversion](https://huggingface.co/Lightricks/LTX-Video/commit/05be24f065a268e3b7881b63a114dbf52ce68fd1). Its VAE config matches the [Diffusers v0.32.0 converter's 0.9.0 configuration](https://github.com/huggingface/diffusers/blob/v0.32.0/scripts/convert_ltx_to_diffusers.py), not 0.9.1 or 0.9.8. Its exact [LTX Video 0.9 RAIL-M license](https://huggingface.co/Lightricks/LTX-Video/blob/8984fa25007f376c1a299016d0957a37a2f797bb/ltx-video-2b-v0.9.license.txt) permits academic or research purposes only and prohibits commercial use. Do not claim commercial generation rights or substitute a later checkpoint.
- **Sulphur-3:** [exact upstream s3.safetensors BF16 checkpoint](https://huggingface.co/SulphurAI/Sulphur-3/tree/988224b9913740d60ee54b5a53c7a892467edc76) and [exact Abiray Q4_K_M GGUF conversion](https://huggingface.co/Abiray/Sulphur-3-GGUF/tree/2ee414b2804c73c1d249499c0a666ecf66182baa) of the same original checkpoint. Both upstream repositories supply the identical [MiniMax H3 Community License](https://huggingface.co/SulphurAI/Sulphur-3/blob/988224b9913740d60ee54b5a53c7a892467edc76/LICENSE). The EU, UK, US and South Korea are excluded under this license; actual user and compute location, intended use, and output use must be permitted. Separate prior written authorization is required above the license's yearly-revenue threshold (USD 20 million), and the original Acceptable Use Policy and safeguards apply. Do not use generic model paths to bypass these requirements. The optional corrector and experimental Ref2VA are not integrated.
- **Original HunyuanVideo 13B:** [pinned community Diffusers conversion](https://huggingface.co/hunyuanvideo-community/HunyuanVideo/tree/e8c2aaa66fe3742a32c11a6766aecbf07c56e773) of [original Tencent HunyuanVideo](https://github.com/Tencent-Hunyuan/HunyuanVideo). The [Tencent Hunyuan Community License](https://github.com/Tencent-Hunyuan/HunyuanVideo/blob/main/LICENSE.txt) excludes the EU, UK and South Korea. User and compute location, use and output use must comply; an additional license is required above the specified 100-million monthly-active-user threshold. This is not HunyuanVideo 1.5.

The original license texts, source links and attribution notices are in [app/model_notices](app/model_notices) and included in the application Resources. Check the full terms, including the original Acceptable Use Policies, before obtaining or using weights. For suspected app compliance or security defects use [the repository's issue reporting](https://github.com/ilovefood2/Stargate/issues); do not upload private clips, prompts, keys or network details. The public download includes no licensed model artifacts.

Local memory use in 2.39.11

The Mac worker loads the Wan and LTX text encoders one transformer block at a time. The positive and empty negative prompt share a batch. The stored model files stay unchanged. The cloud worker retains its separate CUDA loader. If macOS reports memory pressure, the local worker can still stop to protect other applications.
