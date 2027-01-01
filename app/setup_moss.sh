#!/bin/bash
# Install the optional MOSS-Image runtime and public MLX weights, without inference.
set -euo pipefail
[[ "$(uname -m)" == arm64 && "$(uname -s)" == Darwin ]] || { echo 'Apple silicon Mac required.' >&2; exit 1; }
[[ $# == 1 || $# == 2 ]] || { echo 'Usage: setup_moss.sh PROJECT_DIR [MODEL_DIR]' >&2; exit 2; }
app="$(cd "$(dirname "$0")" && pwd -P)"
project="$(cd "$1" && pwd -P)"
cd "$project"
model="/Volumes/Data/models/MOSS-Image-SFT-MLX-8bit"
if [[ $# == 2 ]]; then
    model=$2
elif ! [[ -d /Volumes/Data/models ]]; then
    echo 'Connect the Data drive or specify a model directory.' >&2
    exit 1
fi
[[ "$model" = /* ]] || { echo 'Use an absolute model path.' >&2; exit 1; }
for tool in uv hf; do command -v "$tool" >/dev/null || { echo "Install $tool first." >&2; exit 1; }; done
runtime=$(/usr/bin/python3 -IB -c 'import sys;sys.path.insert(0,sys.argv[1]);import pipeline;print(pipeline.RUNTIME)' "$app")
envdir="$runtime/moss-mlx"
[[ ! -L "$envdir" ]] || { echo 'Invalid MLX environment.' >&2; exit 1; }
if ! [[ -x "$envdir/bin/python" ]]; then uv venv --python 3.12 "$envdir"; fi
uv pip install --only-binary :all: --python "$envdir/bin/python" \
    moss-image-mlx==0.2.0 mlx==0.33.0 mlx-lm==0.32.2 transformers==5.27.1
export HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
repo=$(/usr/bin/plutil -extract repo raw "$app/moss_image.json")
rev=$(/usr/bin/plutil -extract revision raw "$app/moss_image.json")
hf download "$repo" --revision "$rev" --local-dir "$model" --exclude 'assets/*' --max-workers 3
/usr/bin/python3 -IB - "$app" "$model" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
import moss_image as m
amount=m.verify_manifest(m.MODEL,Path(sys.argv[2]))
print(f"MOSS-Image SFT ready ({amount/1e9:.2f} GB). Select this folder in Model Paths if it is not the default.")
PY
