#!/bin/bash
# Run only after the confirmed SSH job validates the mounted private cache.
# Stages are fixed codes; the transport never forwards raw pip/git output.
set -Eeuo pipefail
umask 077
phase=MAGI2_PATHS
trap 'printf "SG_STAGE failed %s\n" "$phase"' ERR
root=${SG_MAGI_HOME:-/ephemeral/data/stargate-magi2}
models=${SG_MAGI_MODELS:-/ephemeral/data/models/MAGI-2}
if ! test -d "$root" || ! test -O "$root" || test -L "$root" ||
   ! test -d "$models" || ! test -O "$models" || test -L "$models";then
 printf 'SG_STAGE failed MAGI2_PATHS\n'
 exit 1
fi
cd "$root"
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 TMPDIR="$root/tmp" PIP_CACHE_DIR="$root/pipcache"
ui_sha=efec4b05cdedf766eaa4cb76135dc22fc35a6a48
node_sha=8e9e5071d0f1359a78bb9d9f0d9f6d7134fe6cba
py="$root/env/bin/python"
valid_code(){
 local dest=$1 repo=$2 sha=$3
 test -d "$dest/.git" && test ! -L "$dest" && test ! -L "$dest/.git" &&
 test "$(git -C "$dest" remote get-url origin)" = "https://github.com/$repo.git" &&
 test "$(git -C "$dest" rev-parse HEAD)" = "$sha" &&
 git -C "$dest" diff --no-ext-diff --no-textconv --quiet HEAD --
}
verify_python(){
 "$py" -IB -c 'import sys,pip,importlib.metadata as m; assert sys.prefix!=sys.base_prefix; assert m.version("torch")=="2.9.1+cu128"; assert m.version("torchvision")=="0.24.1+cu128"; assert m.version("torchaudio")=="2.9.1+cu128"; m.version("gguf")'
 "$py" -I -m pip check
}
verify_environment(){
 test -x "$py"
 test -f requirements-installed.txt
 test -f extra_model_paths.yaml
 grep -Fxq "  base_path: $models" extra_model_paths.yaml
 valid_code ComfyUI Comfy-Org/ComfyUI "$ui_sha"
 valid_code ComfyUI/custom_nodes/EasyMAGI2 FX-FeiHou/ComfyUI-FeiHou-Easy-MAGI2 "$node_sha"
 verify_python
 "$py" -I -c 'import torch;assert torch.version.cuda=="12.8";assert torch.cuda.is_available()'
}
if [ "${1:-}" = --verify ];then
 phase=MAGI2_VERIFY
 verify_environment
 exit
fi
[[ $# = 0 ]]
phase=MAGI2_VENV
mkdir -p "$TMPDIR"
# The runner has already provided a private Python environment, using
# isolated pip or the pinned uv fallback if the system lacks ensurepip.
"$py" -I -c 'import sys,pip;assert sys.prefix!=sys.base_prefix'
fetch_code(){
 local dest=$1 repo=$2 sha=$3 url
 url="https://github.com/$repo.git"
 if valid_code "$dest" "$repo" "$sha" 2>/dev/null;then return;fi
 if [ ! -d "$dest/.git" ];then
  # Never initialize over an unrelated existing working tree.
  if [ -e "$dest" ];then test -d "$dest" && test ! -L "$dest" && test -z "$(ls -A "$dest")";fi
  git init -q "$dest"
 fi
 test ! -L "$dest" && test ! -L "$dest/.git"
 # Interrupted first fetch is resumable only while HEAD and other files
 # are absent. Do not overwrite a checkout with a different revision.
 if git -C "$dest" rev-parse --verify HEAD >/dev/null 2>&1;then
  valid_code "$dest" "$repo" "$sha"
  return
 fi
 test -z "$(find "$dest" -mindepth 1 -maxdepth 1 ! -name .git -print -quit)"
 if git -C "$dest" remote get-url origin >/dev/null 2>&1;then
  test "$(git -C "$dest" remote get-url origin)" = "$url"
 else
  git -C "$dest" remote add origin "$url"
 fi
 git -C "$dest" fetch --depth=1 -q origin "$sha"
 git -C "$dest" checkout -q --detach "$sha"
 valid_code "$dest" "$repo" "$sha"
}
phase=MAGI2_CODE
echo 'SG_STAGE MAGI-2 pinned code'
fetch_code ComfyUI Comfy-Org/ComfyUI "$ui_sha"
fetch_code ComfyUI/custom_nodes/EasyMAGI2 FX-FeiHou/ComfyUI-FeiHou-Easy-MAGI2 "$node_sha"
phase=MAGI2_TORCH
echo 'SG_STAGE MAGI-2 CUDA 12.8'
# This only imports package metadata, not CUDA. A verified cached wheel
# does not need to be installed again; no system CUDA changes.
if ! "$py" -IB -c 'import importlib.metadata as m; assert m.version("torch")=="2.9.1+cu128"; assert m.version("torchvision")=="0.24.1+cu128"; assert m.version("torchaudio")=="2.9.1+cu128"' 2>/dev/null; then
 "$py" -I -m pip install --retries 4 --timeout 130 --progress-bar off 'torch==2.9.1+cu128' 'torchvision==0.24.1+cu128' 'torchaudio==2.9.1+cu128' --index-url https://download.pytorch.org/whl/cu128
fi
phase=MAGI2_REQUIREMENTS
echo 'SG_STAGE MAGI-2 headless runtime'
grep -v '^comfyui-' ComfyUI/requirements.txt > headless.txt
# No --upgrade or forced reinstall: retain satisfied dependencies in the
# private cache after an interrupted setup.
"$py" -I -m pip install --retries 3 --timeout 100 --progress-bar off -r headless.txt -r ComfyUI/custom_nodes/EasyMAGI2/requirements.txt gguf
"$py" -I -m pip check
phase=MAGI2_VERIFY
verify_python
"$py" -I -c 'import torch;assert torch.version.cuda=="12.8";assert torch.cuda.is_available()'
# Do not publish readiness until dependencies, CUDA and paths are verified.
config_tmp=$(mktemp "$root/.model-paths.XXXXXX")
freeze_tmp=$(mktemp "$root/.requirements.XXXXXX")
trap 'rm -f -- "$config_tmp" "$freeze_tmp"' EXIT
cat > "$config_tmp" <<YML
magi2:
  base_path: $models
  diffusion_models: diffusion_models
  text_encoders: text_encoders
  vae: vae
  loras: loras
YML
mv -f -- "$config_tmp" extra_model_paths.yaml
"$py" -I -m pip freeze > "$freeze_tmp"
mv -f -- "$freeze_tmp" requirements-installed.txt
verify_environment
printf 'Environment ready\n'
