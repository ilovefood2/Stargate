#!/bin/bash
set -euo pipefail
umask 077
root=/ephemeral/data/stargate-magi2
models=/ephemeral/data/models/MAGI-2
test -d "$root" && test -O "$root" && test -O "$models"
cd "$root"
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 TMPDIR="$root/tmp" PIP_CACHE_DIR="$root/pipcache"
mkdir -p "$TMPDIR"
if ! test -f env/bin/python; then python3 -m venv --without-pip env;fi
py="$root/env/bin/python"
"$py" -I -c 'import sys;assert sys.prefix!=sys.base_prefix'
if ! "$py" -I -c 'import pip' 2>/dev/null; then python3 -m pip --python "$py" install --no-cache-dir -q pip;fi
fetch_code(){
 local dest=$1 repo=$2 sha=$3
 if [ ! -d "$dest/.git" ];then
  git init -q "$dest";git -C "$dest" remote add origin "https://github.com/$repo.git"
  git -C "$dest" fetch --depth=1 -q origin "$sha"
  git -C "$dest" checkout -q --detach "$sha"
 fi
 test "$(git -C "$dest" rev-parse HEAD)" = "$sha"
 git -C "$dest" diff --quiet HEAD --
}
fetch_code ComfyUI Comfy-Org/ComfyUI efec4b05cdedf766eaa4cb76135dc22fc35a6a48
fetch_code ComfyUI/custom_nodes/EasyMAGI2 FX-FeiHou/ComfyUI-FeiHou-Easy-MAGI2 8e9e5071d0f1359a78bb9d9f0d9f6d7134fe6cba
echo 'SG_STAGE MAGI-2 CUDA 12.8'
"$py" -I -m pip install --retries 4 --timeout 130 --progress-bar off 'torch==2.9.1' 'torchvision==0.24.1' 'torchaudio==2.9.1' --index-url https://download.pytorch.org/whl/cu128
echo 'SG_STAGE MAGI-2 headless runtime'
grep -v '^comfyui-' ComfyUI/requirements.txt > headless.txt
"$py" -I -m pip install --timeout 100 --progress-bar off -r headless.txt -r ComfyUI/custom_nodes/EasyMAGI2/requirements.txt gguf
"$py" -I -m pip check
"$py" -I -m pip freeze > requirements-installed.txt
"$py" -I -c 'import torch;print(torch.__version__,torch.cuda.get_device_name(),torch.cuda.get_device_capability())'
cat > extra_model_paths.yaml <<'YML'
magi2:
  base_path: /ephemeral/data/models/MAGI-2
  diffusion_models: diffusion_models
  text_encoders: text_encoders
  vae: vae
  loras: loras
YML
printf 'Environment ready\n'
