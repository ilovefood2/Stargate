#!/bin/zsh -f
# Run once from the project folder. No provider authentication or GPU allocation.
set -euo pipefail
repo="${0:A:h}"
runtime=$(/usr/bin/python3 -ISB -c 'import sys;sys.path.insert(0,sys.argv[1]);import pipeline;print(pipeline.RUNTIME)' "$repo")
envdir="$runtime/cloud-env"
if [[ ! -e "$envdir" ]]; then
    uv venv --python 3.12 "$envdir"
fi
[[ -f "$envdir/pyvenv.cfg" && ! -L "$envdir" && -x "$envdir/bin/python" ]] || {
    echo "Check $envdir before installing" >&2
    exit 1
}
uv pip install --python "$envdir/bin/python" google-colab-cli==0.8.1 modal==1.7.1 runpod==2.5.0 paramiko==5.1.0
echo "Stargate cloud clients · $envdir/bin"
