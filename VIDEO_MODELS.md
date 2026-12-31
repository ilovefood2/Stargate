# Additional video models (development)

Expert mode in the existing Video workbench shows these model families. Choose **Text to video** for all four, or **First frame** for LTX or Sulphur. The separate model parameters do not apply H3-specific LoRAs, audio, long-video extensions or storyboard rendering to the independent Diffusers models. Existing H3 settings remain intact.

| Model | local Mac | Hyperstack standard CUDA |
|---|---|---|
| [Wan 2.1 T2V 1.3B](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers) | MPS, preview / 480p, 1–3 s | preview / 480p, 1–5 s |
| [LTX-Video 2B](https://huggingface.co/Lightricks/LTX-Video) | MPS, T2V/I2V, preview / 480p, 1–3 s | T2V/I2V, preview / 480p / 720-class, 1–5 s |
| [Original HunyuanVideo 13B](https://github.com/Tencent-Hunyuan/HunyuanVideo) | Not supported in this release | T2V, verified 80GB-class A100/H100/H200, 1–5 s |
| [Sulphur-3](https://huggingface.co/SulphurAI/Sulphur-3) | H3 FL2VA, [Q4_K_M GGUF conversion](https://huggingface.co/Abiray/Sulphur-3-GGUF) | H3 FL2VA, upstream BF16, verified 80GB-class GPU |

Wan / LTX / Hunyuan videos are silent (no integrated audio). Their output is 16 / 24 / 24 fps respectively. Local MPS and full H3 require sufficient unified memory, free disk and verified models; a compatible architecture is not a speed or quality guarantee. The initial integration is validated by offline packet, UI, model integrity and pipeline import checks, not paid cloud generation.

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

For Sulphur, the exact GGUF revision/file and SHA256 are in `app/video_models.py`. The H3 encoder, video/audio VAEs remain required. Refresh the model list after installation. The original H3 adapters are not automatically enabled for Sulphur; it defaults to Euler, 20 steps.

## Cloud and license

Only a user-confirmed Hyperstack standard CUDA submission can download independent models to that node's verified dedicated ephemeral volume. The selected GPU must have the required VRAM; no cloud instance is created, replaced, started or stopped by selecting a model. The first-use download/installation is included in the job timeout, may take substantial time, and uses leased compute; the cloud confirmation shows the pinned model size. Time spent on uncached downloads or failures still costs compute. Cache content is not promised to survive instance hibernation or release. Never put these weights on the small system disk.

Review original upstream licensing, even for redistributed conversions. Wan is Apache 2.0. LTX is subject to its [LTX Video 0.9 license](https://huggingface.co/Lightricks/LTX-Video/blob/8984fa25007f376c1a299016d0957a37a2f797bb/LICENSE). Sulphur inherits [MiniMax H3 Community License](https://huggingface.co/SulphurAI/Sulphur-3/blob/988224b9913740d60ee54b5a53c7a892467edc76/LICENSE); user and runtime must be in permitted territories (EU, UK, US and South Korea excluded). Original HunyuanVideo inherits [Tencent Hunyuan Community License](https://huggingface.co/tencent/HunyuanVideo/blob/main/LICENSE) (EU, UK and South Korea excluded). Separate commercial-license thresholds apply; check the original terms. Stargate cannot infer future cloud-node geolocation. The user explicitly confirms licensed locations before submission; this is not stored with reusable settings. Hunyuan 1.5 and experimental Sulphur Ref2VA are not substituted for these models.
