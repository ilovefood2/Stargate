"""Import only selected model weights, with CRC and storage checks."""
from pathlib import Path
import sys, shutil, tempfile, struct, json, os
from contextlib import ExitStack
sys.path.insert(0, str(Path(__file__).parent.resolve()))
import pipeline
names={
"fl-int8":("minimax_h3_fl2va_pruned_int8_convrot.safetensors",20970379616),
"fl4":("minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",1956192992),
"fl8":("minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",1956193000),
"ref4":("minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",1956193000),
"relay":("relayvsr_x2_lightx2v_int8_convrot.safetensors",5163295248),
"decoder":("relayvsr_flash_vae_x2_fp32.safetensors",127759464),
"viggle":("viggle_remake_swap_comfyui.safetensors",3773044920),
"iq":("Qwen3-VL-32B-Ultra-Heretic-H3-L0-49-IQ2_XXS.gguf",6702231840)}
pipeline.FLASH.update(names)
def imported(folder, first, kinds):
    folder.mkdir(parents=True,exist_ok=True)
    for kind in kinds:
        name,size=pipeline.FLASH[kind]
        dest=folder/name
        if dest.exists():
            pipeline.require(dest.stat().st_size==size, "Existing model size mismatch: "+str(dest))
            continue
        pipeline.room(folder,size+6*pipeline.GIB)
        with ExitStack() as stack:
            source=pipeline.archive_entry(stack,first,kind)
            tmp=stack.enter_context(tempfile.TemporaryDirectory(dir=folder,prefix=".stargate-"))
            part=Path(tmp)/name
            with part.open("xb") as f:
                last=-1
                while True:
                    pipeline.check_stop()
                    block=source.read(8<<20)
                    if not block:break
                    f.write(block)
                    pct=f.tell()*100//size
                    if pct//5!=last:
                        pipeline.say(f'PROGRESS {kind} {pct}/100')
                        last=pct//5
                pipeline.require(f.tell()==size,'Model size error')
            with part.open('rb') as f:
                if name.endswith('.gguf'): pipeline.require(f.read(4)==b'GGUF','GGUF header error')
                else:
                    n=struct.unpack('<Q',f.read(8))[0]
                    pipeline.require(n<20<<20 and len(json.loads(f.read(n)))>10,'Weight header error')
            pipeline.check_stop()
            with dest.open('xb'):pass
            os.replace(part,dest)
            pipeline.say("Installed "+name)
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description="Extract selected local model weights for Stargate. Existing files are preserved.")
    default=pipeline.RUNTIME/"weights"
    parser.add_argument("--dest",type=Path,default=default)
    parser.add_argument("--packages",type=Path,required=True,help="Folder containing the selected split ZIP, starting at models.zip.001")
    parser.add_argument("weights",nargs="*",help=", ".join(pipeline.FLASH))
    a=parser.parse_args()
    dest=a.dest.expanduser().absolute()
    for kind in a.weights or ["decoder","relay","viggle"]:
        if kind not in pipeline.FLASH:parser.error("Unknown model: "+kind)
        first=a.packages.expanduser()/"models.zip.001"
        if not first.is_file():parser.error("Model package not found: "+str(a.packages))
        imported(dest,first,[kind])
        name,size=pipeline.FLASH[kind]
        if dest.resolve()!=default.resolve():
            print("Use 工作台 → 关联外置模型… to select "+str(dest/name))
