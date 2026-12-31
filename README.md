<p align="center">
  <img src="app/ui/logo.svg" alt="Stargate logo" width="86" />
</p>

<h1 align="center">Stargate</h1>

<p align="center"><strong>Built on a Mac. For Mac users.</strong></p>

<p align="center">A local-first AI video and image studio, designed for Apple silicon.<br>From the first prompt to the final shot, create on your Mac.</p>

<p align="center"><a href="https://github.com/ilovefood2/Stargate/releases/latest"><strong>↓ Download for Mac</strong></a> &nbsp;·&nbsp; <a href="https://github.com/ilovefood2/Stargate/releases/tag/v2.39.7">v2.39.7 · Build 72</a> &nbsp;·&nbsp; <a href="README.zh-CN.md">中文使用指南</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Changelog</a></p>

<p align="center"><sub>Apple silicon · macOS 15+ · Metal / MLX · Optional cloud GPU</sub></p>

![Stargate 2.37 Mac video workbench with a Lake Line example frame, resource status, generation settings and gallery](docs/workbench-v2.37.jpg)

<sub>2.37 interface preview using the previously published Lake Line example. Resource readings and settings are illustrative, not benchmark results.</sub>

## What you can make

| Direct video | Design images and characters |
| --- | --- |
| Guide MiniMax H3 with text, first and last frames, reference images or video. Continue a take, refine a shot or replace a character. | Generate and edit images with supported local models such as Qwen-Image 2.1 and H3 Image. Build a linked four-view character sheet on this Mac or a verified Hyperstack CUDA node with stock Qwen-Image 2.1 or MiniMax H3 Image (subject to its separate model license). Full-body views are checked before and after framing. Use **Auto-fit wider panels** (default), or select wide/extra-wide panels for wings and broad costumes. Approved broad views retain the whole original frame with aspect-preserving scaling and neutral margins if needed; adaptive layout does not rerender approved views. Describe the character and outfit, not a multi-view layout. |
| **Build a short film** | **Keep control of the workflow** |
| Plan shots and presets, bulk-fill selected shots, confirm the frozen batch once on fixed SSH compute, continue from the actual previous frame and join/export clips. | Configure model paths, watch the queue, track actual sampling progress and inspect memory, disk and task logs. |

**Independent video families.** [Wan 2.1 1.3B, LTX-Video 2B v0.9 (academic/research only), original HunyuanVideo 13B and Sulphur-3](VIDEO_MODELS.md) each have their own verified snapshot, compatible runtime and license limits. The app includes no model weights; availability of the Mac app does not authorize use of a restricted model.

**AI assistant.** Stage and name image/video attachments in the draft, choose a compatible vision model, and review remote uploads before sending. DeepSeek V4 Pro is text-only; [DeepSeek Flash](https://api-docs.deepseek.com/guides/vision/) supports images. Videos are represented by up to six sampled frames per clip (16 images/frames total), without audio or original video uploads.

**Local first.** Local rendering uses your Mac rather than a cloud generation subscription. Model weights and compatible hardware are separate. Optional cloud GPUs and remote services require setup and can incur provider charges.

## Get started

1. On an Apple silicon Mac with **macOS 15 or later**, install the Xcode Command Line Tools and FFmpeg (including `ffprobe`).
2. [Download the latest Mac build](https://github.com/ilovefood2/Stargate/releases/latest), unzip it and open `Stargate.app`. Choose an existing writable project folder or create a new one. The app can live separately from the project.
3. In **Model Paths**, select compatible model weights. For the Lake Line example, configure H3 FL2VA and the pi-H3 1.5 four-step adapter.

The app is ad hoc signed and **not notarized**. The download does not contain model weights, optional Python environments or user project data.

## Make your first two-shot film · Lake Line

[**Watch the 6-second example**](https://github.com/ilovefood2/Stargate/releases/download/v2.38/Lake-Line-1080p.mp4) · [Download the storyboard](https://github.com/ilovefood2/Stargate/releases/download/v2.38/lake-line.md) · [Read the prompts](docs/lake-line.md)

| 01 · The crossing | 02 · The ripple |
| --- | --- |
| ![A red train crosses a stone viaduct above a turquoise lake](docs/crossing.webp) | ![A golden leaf floats on water as ripples spread across the surface](docs/ripple.webp) |
| Establish the valley with a wide shot. | Cut to a detail on the surface of the lake. |

This earlier demonstration was rendered on a Mac with H3 FL2VA, pi-H3 1.5, four Euler steps and seed 42. The two 3-second clips use a 1344 × 768 canvas and a 1080p export at 24 fps. It remains hosted with the v2.38 release; it is not a new release speed or quality benchmark.

1. **Render both shots.** In **Text to Video**, open **Shots & presets → Import shots**. Import the storyboard, select both shots, enable **Auto-join** and click **Queue shots**. Import is always visible in the storyboard header. Reopening after a completed or failed batch starts in the editor; select **View last batch** to review the record. Import is disabled with an explanation while a batch runs. A project-wide batch owned by another window is labelled as such and does not become a local queue item. Batch generation uses supported H3 workflows; other expert models can still import/edit a shot list but require their own single-shot submission.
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

## Credits

- Thank you to **小肥猴 (FX-FeiHou)** for [H3-tela Studio](https://github.com/FX-FeiHou/H3-tela-Studio). Its character swap and storyboard workflows helped shape Stargate’s Mac interface.
- Thank you to **Sfumato AI** for [tela](https://github.com/sfumato-ai/tela), the C++20/CUDA inference engine that powers Stargate’s optional native tela backend for MiniMax H3.

[Feature guide (Chinese)](FEATURES.md) · [tela setup (Chinese)](TELA.md) · [Engine license](engine/LICENSE) · [Third-party notices](engine/THIRD_PARTY_NOTICES.md)
