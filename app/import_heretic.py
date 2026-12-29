"""Combine the H3 text encoder and the local vision tower without re-quantizing."""
from contextlib import ExitStack
from pathlib import Path
import os, struct, shutil, sys, tempfile, math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import import_weights as imp
import pipeline as g

NAME="Qwen3-VL-32B-Ultra-Heretic-H3-IQ2_XXS-vision.gguf"
TARGET=g.RUNTIME/"encoders"/NAME
from encoder_merge import header, merge

def main():
    if TARGET.is_file():
        print('Already installed',TARGET)
        return
    if len(sys.argv)!=2:raise SystemExit("Specify the path to models.zip.001")
    first=Path(sys.argv[1]).expanduser()
    TARGET.parent.mkdir(exist_ok=True,parents=True)
    g.room(TARGET.parent,21*g.GIB)
    with tempfile.TemporaryDirectory(dir=TARGET.parent,prefix=".import-") as td, ExitStack() as st:
        bundle=g.archive_entry(st,first,"iq")
        staged=Path(td)/NAME
        with (g.MODELS/"FL2VA/text_encoder/model.gguf").open('rb') as base,staged.open("xb") as out:
            merge(bundle,base,out)
        with staged.open("rb") as f:
            all_weights,offset=header(f)
            g.require(len(all_weights)==902 and 'visual.patch_embed.proj.weight' in all_weights,'写入失败')
        os.link(staged,TARGET)
        print(TARGET)
if __name__=='__main__':main()
