"""Assemble the Studio H3 text encoder and the local vision tower without re-quantizing."""
from contextlib import ExitStack
from pathlib import Path
import os, struct, shutil, sys, tempfile, math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import import_weights as imp
import pipeline as g

NAME="Qwen3-VL-32B-Ultra-Heretic-H3-IQ2_XXS-vision.gguf"
TARGET=g.RUNTIME/"encoders"/NAME
LAYER={
    "attn_norm":"input_layernorm", "attn_q":"self_attn.q_proj", "attn_k":"self_attn.k_proj",
    "attn_v":"self_attn.v_proj", "attn_output":"self_attn.o_proj","attn_q_norm":"self_attn.q_norm",
    "attn_k_norm":"self_attn.k_norm","ffn_norm":"post_attention_layernorm",
    "ffn_gate":"mlp.gate_proj","ffn_up":"mlp.up_proj","ffn_down":"mlp.down_proj",
}
BLOCK={0:(1,4),1:(1,2),30:(1,2),10:(256,84),12:(256,144),14:(256,210),16:(256,66)}
def align(x):return (x+31)&~31
def size(shape,kind):
    n=math.prod(shape)
    block,bytes_=BLOCK[kind]
    g.require(n%block==0 and 0<n<2**32,"无效的权重形状")
    return n//block*bytes_
def tensor_name(k):
    if k=="token_embd.weight":return "model.embed_tokens.weight"
    prefix,i,what,end=k.split(".")
    g.require(prefix=="blk" and end=="weight" and 0<=int(i)<50,"编码器键不匹配")
    return "model.layers."+i+"."+LAYER[what]+".weight"

def header(f):
    def read(n):
        g.require(0<=n<64<<20,"GGUF 字段过大")
        b=f.read(n)
        g.require(len(b)==n,"GGUF 文件不完整")
        return b
    def num(fmt):return struct.unpack("<"+fmt,read(struct.calcsize("<"+fmt)))[0]
    def text():return read(num('Q')).decode()
    def skip(t):
        if t==8:read(num("Q"))
        elif t==9:
            typ,count=num('I'),num("Q")
            g.require(typ!=9 and count<1000000,"GGUF 元数据不受支持")
            for _ in range(count):skip(typ)
        else:read((1,1,2,2,4,4,4,1,0,0,8,8,8)[t])
    g.require(read(4)==b'GGUF' and num('I')==3,'需要 GGUF v3 格式')
    count,fields=num("Q"),num("Q")
    g.require(0<count<5000 and fields<2048,"无效的权重数量")
    for _ in range(fields):
        key=text()
        typ=num("I")
        if key=='general.alignment':g.require(typ==4 and num('I')==32,'需要 32 字节对齐')
        else:skip(typ)
    tensors={}
    for i in range(count):
        k=text()
        dims=num("I")
        g.require(0<dims<7 and k not in tensors,'无效的权重索引')
        shape=tuple(num('Q') for _ in range(dims))
        tensors[k]=(shape,num("I"),num("Q"))
    read(align(f.tell())-f.tell())
    return tensors,f.tell()

def transfer(source,output,n):
    while n:
        b=source.read(min(n,4<<20))
        g.require(b,'读取模型失败')
        output.write(b)
        n-=len(b)

def merge(pack,base,out):
    lang,start=header(pack)
    ref,base_start=header(base)
    names={tensor_name(k):(shape,t,offset) for k,(shape,t,offset) in lang.items()}
    vision={k:v for k,v in ref.items() if k.startswith('visual.')}
    g.require(len(names)==551 and len(vision)>300 and names.keys()==ref.keys()-vision.keys(),
              '语言与视觉模块不匹配')
    g.require(all(v[0]==ref[k][0] for k,v in names.items()),'H3 层尺寸不符')
    g.require(sum(t==16 for _,t,_ in names.values())==292,'需要原版 IQ2_XXS 编码器')
    # Both releases store the tensor payloads as contiguous 32-byte aligned runs.
    def extent(items,offset):
        pos=offset
        for shape,typ,at in sorted(items.values(),key=lambda v:v[-1]):
            g.require(align(pos)==at,'权重分片偏移不符')
            pos=at+size(shape,typ)
        return pos
    lang_bytes=extent(names,0)
    first=min(v[-1] for v in vision.values())
    vision_bytes=extent(vision,first)-first
    g.require(start+lang_bytes==imp.names['iq'][1],'文本权重长度不符')
    g.require(base_start+first+vision_bytes==os.fstat(base.fileno()).st_size,'视觉权重长度不符')
    stream=bytearray(struct.pack('<4sIQQ',b'GGUF',3,len(ref),0))
    for k,(shape,t,at) in list(names.items())+list(vision.items()):
        if k in vision:at=at-first+align(lang_bytes)
        raw=k.encode()
        stream+=struct.pack('<Q',len(raw))+raw+struct.pack('<I'+'Q'*len(shape)+'IQ',len(shape),*shape,t,at)
    out.write(stream)
    out.write(bytes(align(len(stream))-len(stream)))
    transfer(pack,out,lang_bytes)
    g.require(pack.read(1)==b"","压缩包中的权重长度不符")
    out.write(bytes(align(lang_bytes)-lang_bytes))
    base.seek(base_start+first)
    transfer(base,out,vision_bytes)
    print('Merged',len(names),'language +',len(vision),'vision tensors,',out.tell(),'bytes',flush=True)

def main():
    if TARGET.is_file():
        print('Already installed',TARGET)
        return
    if len(sys.argv)!=2:raise SystemExit("Specify the path to models.zip.001")
    first=Path(sys.argv[1]).expanduser()
    TARGET.parent.mkdir(exist_ok=True,parents=True)
    g.room(TARGET.parent,21*g.GIB)
    with tempfile.TemporaryDirectory(dir=TARGET.parent,prefix=".import-") as td, ExitStack() as st:
        bundle=imp.gx.archive_entry(st,first,"iq")
        staged=Path(td)/NAME
        with (g.MODELS/"FL2VA/text_encoder/model.gguf").open('rb') as base,staged.open("xb") as out:
            merge(bundle,base,out)
        with staged.open("rb") as f:
            all_weights,offset=header(f)
            g.require(len(all_weights)==902 and 'visual.patch_embed.proj.weight' in all_weights,'写入失败')
        os.link(staged,TARGET)
        print(TARGET)
if __name__=='__main__':main()
