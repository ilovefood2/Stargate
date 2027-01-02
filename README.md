<p align="center">
  <img src="app/ui/logo.svg" alt="Stargate logo" width="86" />
</p>

<h1 align="center">Stargate</h1>

<p align="center"><strong>Built on a Mac. For Mac users.</strong></p>

<p align="center">A local-first AI video and image studio, designed for Apple silicon.<br>From the first prompt to the final shot, create on your Mac.</p>

<p align="center"><a href="https://github.com/ilovefood2/Stargate/releases/latest"><strong>↓ Download for Mac</strong></a> &nbsp;·&nbsp; <a href="https://github.com/ilovefood2/Stargate/releases/tag/v2.53.4">v2.53.4 · Build 104</a> &nbsp;·&nbsp; <a href="README.zh-CN.md">中文使用指南</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Changelog</a></p>

<p align="center"><sub>Apple silicon · macOS 15+ · Metal / MLX · Optional cloud GPU</sub></p>

![Stargate 2.37 Mac video workbench with a Lake Line example frame, resource status, generation settings and gallery](docs/workbench-v2.37.jpg)

<sub>2.37 interface preview using the previously published Lake Line example. Resource readings and settings are illustrative, not benchmark results.</sub>

## What you can make

| Direct video | Design images and characters |
| --- | --- |
| Guide MiniMax H3 with text, first and last frames, reference images or video. Continue a take, refine a shot or replace a character. | Generate and edit images with supported local models such as Qwen-Image 2.1 and H3 Image. Licensed Ideogram 4.6 dev supports local text-to-image and native CUDA on a preloaded verified SSH node. Build a linked four-view character sheet on this Mac or a verified Hyperstack CUDA node with stock Qwen-Image 2.1 or MiniMax H3 Image (subject to its separate model license). Full-body views are checked before and after framing. Use **Auto-fit wider panels** (default), or select wide/extra-wide panels for wings and broad costumes. Approved broad views retain the whole original frame with aspect-preserving scaling and neutral margins if needed; adaptive layout does not rerender approved views. Describe the character and outfit, not a multi-view layout. If a view fails, explicitly review the locally retained approved panels and candidates. Continue only missing views with new seeds and a fresh cloud review. For a rear candidate with uncertain landmarks and no known framing/person error, visibly confirm complete rear anatomy to assemble a new sheet locally; the result is marked manually reviewed. |
| **Build a short film** | **Keep control of the workflow** |
| Plan shots and presets, bulk-fill selected shots, confirm the frozen batch once on fixed SSH compute, continue from the actual previous frame and join/export clips. | Configure model paths, watch the queue, track actual sampling progress and inspect memory, disk and task logs. |

**Automatic series.** Select Series to let the director choose the episode structure, duration, scene details and performance cues. The project stores the script and progress locally. Resume with the same model and media. Connect your own running loopback chat server (ports 8081 or 8082 by default), or choose a signed-in Codex or Antigravity CLI. Subscription requests require confirmation and can consume plan credits. No direct OpenAI or Gemini API keys are used. Apple Vision checks sampled motion, which cannot prove acting quality.

**MOSS-Image SFT.** Choose Mac MLX 8-bit or a compatible CUDA node for text-to-image generation. The node downloads and verifies the official BF16 weights after you confirm. [Setup and supported environments](MODEL_ROUTES.md)

**Independent video families.** [Wan 2.1/2.2, LTX-Video 2B v0.9 (academic/research only), LTX 2.5 22B Distilled, original HunyuanVideo 13B and Sulphur-3](VIDEO_MODELS.md) each have their own verified snapshot, compatible runtime and license limits. The app includes no model weights; availability of the Mac app does not authorize use of a restricted model.

**Director.** Paste a brief and choose **Direct & render**. A local assistant plans shots, action, framing, sound and transitions. Stargate renders and joins them at normal speed. This button authorizes a local batch with the current video setup. Online services, licences and paid compute retain separate reviews. **Shot editor** optionally exposes retakes, H3 image anchors, motion references and frame-by-frame digital cropping. The standard H3 Metal path needs no ComfyUI installation.

Automatic direction keeps acting notes, moment-to-moment camera cues and spoken lines separate. For H3, it prepares speaker and language tags before generation. Narration must be requested in the brief. [Directing method and example, in Chinese](DIRECTOR.md)

**AI assistant.** Stage and name image/video attachments in the draft, choose a compatible vision model, and review remote uploads before sending. DeepSeek V4 Pro is text-only; [DeepSeek Flash](https://api-docs.deepseek.com/guides/vision/) supports images. Videos are represented by up to six sampled frames per clip (16 images/frames total), without audio or original video uploads.

**Local first.** Local rendering uses your Mac rather than a cloud generation subscription. Model weights and compatible hardware are separate. Optional cloud GPUs and remote services require setup and can incur provider charges.

## Get started

1. On an Apple silicon Mac with **macOS 15 or later**, install the Xcode Command Line Tools and FFmpeg (including `ffprobe`).
2. [Download the latest Mac build](https://github.com/ilovefood2/Stargate/releases/latest), unzip it and open `Stargate.app`. Choose an existing writable project folder or create a new one. The app can live separately from the project.
3. In **Model Paths**, select compatible model weights. For the Lake Line example, configure H3 FL2VA and the pi-H3 1.5 four-step adapter.

The app is ad hoc signed and **not notarized**. The download does not contain model weights, optional Python environments or user project data.

## Make your first two-shot film · Lake Line

[**Watch the 6-second example**](https://github.com/ilovefood2/Stargate/releases/download/v2.48.0/Lake-Line-1080p.mp4) · [Download the storyboard](https://github.com/ilovefood2/Stargate/releases/download/v2.48.0/lake-line.md) · [Read the prompts](docs/lake-line.md)

| 01 · The crossing | 02 · The ripple |
| --- | --- |
| ![A red train crosses a stone viaduct above a turquoise lake](docs/crossing.webp) | ![A golden leaf floats on water as ripples spread across the surface](docs/ripple.webp) |
| Establish the valley with a wide shot. | Cut to a detail on the surface of the lake. |

This earlier demonstration was rendered on a Mac with H3 FL2VA, pi-H3 1.5, four Euler steps and seed 42. The two 3-second clips use a 1344 × 768 canvas and a 1080p export at 24 fps. The example was first published with v2.38 and is included unchanged in v2.44.2.

1. **Render both shots.** In **Text to Video**, open **Shots & presets → Import shots**. Import the storyboard, select both shots, enable **Auto-join** and click **Queue shots**. Import is always visible in the storyboard header. Reopening after a completed or failed batch starts in the editor; select **View last batch** to review the record. Import is disabled with an explanation while a batch runs. A project-wide batch owned by another window is labelled as such and does not become a local queue item. Compatible generation models can queue selected shots on their verified runtime. Portable ZIP imports keep their original anchors separate from the current model: switch model and settings freely, review the actual conversion (timed guides, endpoint segments, or a deliberately lossy input strategy), then approve the batch once. Model license, runtime and hardware constraints remain in force.
2. **Change the ending.** Edit just the second prompt. Try *A silver fish breaks the surface beside the leaf and disappears.* Select only that shot to render a new take.
3. **Continue the journey.** Open the train clip in **Gallery** and click **Continue from Last Frame**. Try *The camera holds as the last carriage leaves the bridge. Steam drifts across the empty tracks.*

<details>
<summary>Local model paths, source build and optional cloud setup</summary>

The local H3 text-to-video example uses this layout. Keep the tokenizer in the project even when the weights live on an external drive.

```text
MyProject/
├── Stargate.app
└── models/
    ├── FL2VA/
    │   ├── tokenizer/tokenizer.json
    │   ├── transformer/model.gguf
    │   ├── text_encoder/model.gguf
    │   ├── video_vae/source/model.safetensors
    │   └── audio_vae/model.safetensors
    └── pi_h3_1_5_4step_adapter/diffusion_pytorch_model.safetensors
```

To build from source, run `./build.sh` at the repository root. Open the signed `Stargate.app` and select your existing writable project folder when prompted.

For cloud rendering, install `uv` and run [setup_cloud.sh](app/setup_cloud.sh) from your project folder. The script creates `StargateRuntime/cloud-env` there. Choose a provider under **Compute**. Rented SSH instances can keep billing after a job stops.

</details>

<details>
<summary>Model and compute compatibility</summary>

| Generation family | Cloud route | Notes |
| --- | --- | --- |
| MiniMax H3 FL2VA / Ref2VA, INT8, GGUF, Remix, Singularity, HyperFlow | Standard CUDA on supported cloud GPU nodes | Fixed downloadable sources must match; an arbitrary local checkpoint needs its own compatible, checksum-pinned public source. BF16 Ref2VA needs the matching BF16 text encoder and sufficient memory. |
| Sulphur-3 | Standard CUDA | Both local and cloud paths preserve the selected precision and the model licence checks. |
| Wan 2.1 1.3B, LTX-Video 2B v0.9 | Standard CUDA | Minimum 24 GB-class GPU; LTX checkpoint is academic/research only. |
| LTX 2.5 22B Distilled | Verified standard SSH CUDA, 48GB-class | Official 71.12 GB gated preloaded weights, BF16 disk/CPU offload, two-stage native 1080p crop-only, text/first/last/timeline keyframes. [Setup and license](VIDEO_MODELS.md#ltx-25-22b-distilled); live performance not yet verified. |
| HunyuanVideo, MAGI-2 | Standard CUDA | Local MPS paths are experimental. Check weights, runtime, memory and available storage. |
| Qwen-Image 2.1 / MiniMax H3 Image | Standard CUDA, including Hyperstack | Four-view character sheets use a fixed SSH node with cached models. H3 Image has separate use/location conditions. Custom MLX weights are not silently replaced. |
| Ideogram 4.6 dev | Native tela CUDA on verified Hyperstack or DeepInfra SSH | Text and reference editing; requires permitted non-commercial use or separate authorization and the three preloaded original licensed files. No automatic gated-weight upload/download. Local path is text-to-image. Automatic four-view character sheets remain Qwen/H3. |
| DeepInfra hosted API | Hosted Wan 3.0 Video / Qwen Image 3.0 Pro / LTX Upscale | Distinct hosted models, not execution of local checkpoints. |

For supported Hyperstack standard CUDA, attach an independently provisioned data volume to the VM and have its administrator prepare and mount it at **/ephemeral** by UUID. Merely attaching a blank volume in the browser does not mount it inside Linux. The app checks the mount, private data directory and capacity before upload; it never formats, mounts or guesses a disk. On a verified independent volume a missing private data subdirectory can be safely initialized after approval.

For Ideogram, read the [official pinned model card and gated license](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/tree/d93b2476272e07ca999f8931ed950b7d8691c2ac). Obtain the exact permitted files yourself and preload them, in the **same remote SSH user's private cache**, preserving the layout below; the app never transfers local gated weights automatically. The native tela SSH route uses its existing private cache, not the standard CUDA scratch layout. Select Ideogram → Runtime → Hyperstack or DeepInfra SSH → Configure. Enable native tela and caching, confirm the actual license and preloaded weights. The app checks cache file sizes before reviewing/submitting and again before reference upload; the worker verifies SHA-256 before rendering.

```text
~/.cache/stargate-ssh-v1/models/tela/d93b2476272e07ca999f8931ed950b7d8691c2ac/
├── diffusion_models/ideogram_4.6_int8_convrot.safetensors
├── text_encoders/qwen3vl_8b_int8_convrot.safetensors
└── vae/flux2-vae.safetensors
```

No model weights are bundled; availability is not permission to use a model. The cloud routes are implemented and tested with synthetic packets and offline UI, not live paid generation for every model.

</details>

[Model and runtime compatibility · MOSS-Image setup](MODEL_ROUTES.md)

## Credits

- Special thanks to **老路 (Lao Lu)**, whose [观星 (StarGazer Studio)](https://lusdaily.com/guanxing-2-character-replace-one-click-hd/) helped inspire Stargate.
- Thank you to **小肥猴 (FX-FeiHou)** for [H3-tela Studio](https://github.com/FX-FeiHou/H3-tela-Studio). Its character swap and storyboard workflows helped shape Stargate’s Mac interface.
- Thank you to **Sfumato AI** for [tela](https://github.com/sfumato-ai/tela), the C++20/CUDA inference engine that powers Stargate’s optional native tela backend for MiniMax H3.

[Feature guide (Chinese)](FEATURES.md) · [tela setup (Chinese)](TELA.md) · [Engine license](engine/LICENSE) · [Third-party notices](engine/THIRD_PARTY_NOTICES.md)
