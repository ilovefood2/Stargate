# Stargate

**Stargate is a video and image studio for Apple silicon Macs.** Direct shots with text, images or reference footage. Render MiniMax H3 locally with Metal or review a job before sending it to a cloud GPU.

[Download for Mac](https://github.com/ilovefood2/Stargate/releases/latest) · [Watch the 6-second demo](https://github.com/ilovefood2/Stargate/releases/download/v2.36/Lake-Line-1080p.mp4) · [Changelog / 更新日志](CHANGELOG.md) · [中文使用指南](README.zh-CN.md)

![Earlier Lake Line demonstration in Stargate 2.36](docs/workbench.jpg)

*The Lake Line demonstration above was captured in 2.36. The 2.37 release reorganizes the workbench controls.*

## Example film · Lake Line

| 01 · The crossing | 02 · The ripple |
| --- | --- |
| ![A red train crosses a stone viaduct above a turquoise lake](docs/crossing.webp) | ![A golden leaf floats on water as ripples spread across the surface](docs/ripple.webp) |
| Establish the valley with a wide shot. | Cut to a detail on the surface of the lake. |

Rendered on a Mac with H3 FL2VA, pi-H3 1.5, four Euler steps and seed 42. The two 3-second clips use a 1344 × 768 canvas and a 1080p export at 24 fps.

1. **Render both shots.** [Download the storyboard](https://github.com/ilovefood2/Stargate/releases/download/v2.36/lake-line.md) or [read the prompts](docs/lake-line.md). In **Text to Video**, open **Shots & presets → Import shots**. Select both shots, enable **Auto-join** and click **Queue shots**.
2. **Change the ending.** Edit just the second prompt. Try *A silver fish breaks the surface beside the leaf and disappears.* Select only that shot to render a new take.
3. **Continue the journey.** Open the train clip in **Gallery** and click **Continue from Last Frame**. Try *The camera holds as the last carriage leaves the bridge. Steam drifts across the empty tracks.*

## New in 2.37 · Workbench and project reliability

- A clearer workbench groups creation tools, task status, resource monitoring, model checks and export choices. MAGI-2 is selected through the expert video-model selector, with standalone drafts and H3 refinement still available.
- Character sheets generate four linked views automatically. Inspect the finished portrait, front, profile or back separately, without generating the image again or changing the full-sheet source.
- Select your existing project when opening an app from another location. The original project's model, settings, history and legacy Pi-H3 lock remain in use. New-version projects also share a local resource lock, including resident video renderers.
- Fixed native sampling fallback, unavailable adapters, model-setting refresh, media tag renumbering and task/log status. See the [bilingual changelog](CHANGELOG.md) for details.

## Features

- **Video** · Guide H3 with keyframes, extend a take or compare a character swap with the original. MAGI-2 is also available on Hyperstack.
- **Images** · Generate stills, edit with multiple references and build character sheets.
- **Prompts** · Save prompts with preview clips or ask the AI assistant to describe named references.
- **Batch jobs** · In **Gallery → Tasks**, filter runs, pause the queue, cancel selected jobs or retry with saved seeds. Each cloud retry requires confirmation.

## Get started

1. On **macOS 15 or later**, install the Xcode Command Line Tools and FFmpeg (including `ffprobe`).
2. Unzip the [Mac release](https://github.com/ilovefood2/Stargate/releases/latest). You can put `Stargate.app` beside `models/` in a writable project folder or keep the app elsewhere. When prompted, select your existing project folder to keep its models, settings and works.
3. Open **Model Paths** to configure your weights. For the demo, use H3 FL2VA and the pi-H3 1.5 four-step adapter.

The Mac build is ad hoc signed and unnotarized. Model weights and optional Python environments are separate.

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
