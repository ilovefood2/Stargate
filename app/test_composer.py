import json
import shutil
import struct
import tempfile
import zlib
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js needed to run composer tests")
class TestComposer(unittest.TestCase):
    def test_composer_allowlist(self):
        path = Path(__file__).parent / "ui" / "composer.js"
        subprocess.run(["node", "--check", str(path)], check=True)
        source = path.read_text().split("\n(() => {")[0]
        subprocess.run(["node", "-"], check=True, text=True, input=source + r"""
const assert = require("node:assert/strict");
const {parse,compose,save}=sgComposerData;
assert.equal(compose(["  苹果 "," ","木桌","逆光 "]),"苹果\n木桌\n逆光");
assert.deepEqual(parse({job:{params:{prompt:" test ",width:960,height:544,seed:0,length:72,
  sampler_name:"heun",steps:12,images:["/tmp/secret"],mode:"swap",model:"/tmp/a",auto_submit:true}}}),
  {prompt:"test",settings:{width:960,height:544,seed:0,seconds:3,steps:12,sampler:"heun"}});
assert.deepEqual(parse({prompt:"x",width:960,height:544.2,seed:2147483648,seconds:90,
  steps:999,sampler_name:"__proto__",refs:{},image_path:"/tmp/f"}),{prompt:"x",settings:{}});
assert.deepEqual(parse({prompt:{
  "1":{class_type:"CLIPTextEncode",inputs:{text:"bad"}},
  "2":{class_type:"CLIPTextEncode",inputs:{text:"good"}},
  "3":{class_type:"KSampler",inputs:{positive:["2",0],negative:["1",0],steps:6,seed:123}}
}}),{prompt:"good",settings:{steps:6,seed:123}});
assert.deepEqual(parse({parameters:"cat\nNegative prompt: bad\nSteps: 20, Sampler: Euler, Seed: 1, Size: 512x512"}),
  {prompt:"cat",settings:{width:512,height:512,steps:20,sampler:"euler",seed:1}});
for(const invalid of [null,{},[],{prompt:"a\0b"},{prompt:"A".repeat(8001)},{prompt:[]},{prompt:101}])
  assert.equal(parse(invalid),null);
assert.deepEqual(save([{name:"x",prompt:"old"}]," x ","new"),[{name:"x",prompt:"new"}]);
assert.equal(save([],"","foo"),null);
assert.equal(save(Array.from({length:100},(_,i)=>({name:String(i),prompt:"q"})),"full","q"),null);
assert.equal(save(Array.from({length:10},(_,i)=>({name:String(i),prompt:"花".repeat(8000)})),"full","q"),null);
""")

    def test_metadata_parser_limits(self):
        source=(Path(__file__).parent/"ui"/"composer.js").read_text().split("\n(() => {")[0]
        subprocess.run(["node","-"],input=source+r"""
const assert = require("node:assert/strict");
const {parse,readMetadata}=sgComposerData;
assert.deepEqual(parse({tela_webui:{form:{sec:"5.2",prompt:"滑板",steps:"6",sampler:"Euler",
  image_path:"/nope",seed:-1},request:{size:"960x544",frames:156},result:{seed:23}}}),
  {prompt:"滑板",settings:{width:960,height:544,seconds:5.2,steps:6,sampler:"euler",seed:23}});
assert.deepEqual(parse({tela_webui:{form:{prompt:"",seed:123},request:{
  prompt:"Cloud",seed:0,size:[544,960],frames:72},tab:"ref2v"}}),
  {prompt:"Cloud",settings:{width:544,height:960,seconds:3,seed:0}});
assert.deepEqual(parse({tela_webui:{form:{prompt:"ok",sec:"1e3",steps:[10],seed:"-4"},
  request:{size:["960",{}],sampler:"malicious",model:"/tmp/x"}}}),{prompt:"ok",settings:{}});
const file=(name,bytes)=>Object.assign(new Blob([bytes]),{name});
const json=Buffer.from('{"prompt":"<img>","model":"/no"}');
const expected={prompt:"<img>",settings:{}};
const atom=(type,body)=>{const head=Buffer.alloc(8);head.writeUInt32BE(8+body.length);
  head.write(type,4,"latin1");return Buffer.concat([head,body])};
const data=atom("data",Buffer.concat([Buffer.from([0,0,0,1,0,0,0,0]),json]));
const meta=atom("meta",Buffer.concat([Buffer.alloc(4),atom("ilst",atom("\xa9cmt",data))]));
const moov=atom("moov",atom("udta",meta));
(async()=>{
  assert.deepEqual(await readMetadata(file("job.JSON",json)),expected);
  assert.equal(await readMetadata(file("fake.PNG",json)),null);
  assert.equal(await readMetadata(file("bad.mp4",moov.subarray(0,-1))),null);
  assert.equal(await readMetadata(file("unrelated.mp4",atom("mdat",moov))),null);
  assert.equal(await readMetadata(file("script.html",json)),null);
  assert.equal(await readMetadata(file("malformed.mp4",Buffer.from([0,0,0,1,109,111,111,118]))),null);
  let bytes=0;
  // Virtual 5 GiB extended-length mdat. Reading media bytes must be unnecessary.
  const offset=5*1024**3, head=Buffer.alloc(16);
  head.writeUInt32BE(1);head.write("mdat",4);head.writeBigUInt64BE(BigInt(offset),8);
  const sparse={name:"large.mp4",size:offset+moov.length,slice(start,end) {
    bytes+=end-start;
    if(start<offset) return new Blob([head.subarray(start,end)]);
    return new Blob([moov.subarray(start-offset,end-offset)]);
  }};
  assert.deepEqual(await readMetadata(sparse),expected);
  assert(bytes<256);
  assert.equal(await readMetadata({...sparse,name:"too-big.json"}),null);
  assert(bytes<256);
  let reads=0;
  const many={name:"many.mp4",size:2**30,slice(){reads++;return new Blob([atom("free",Buffer.alloc(0))])}};
  assert.equal(await readMetadata(many),null);assert(reads<=1024);
})().catch(e=>{console.error(e);process.exitCode=1});
""",check=True,text=True)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed to create sample media")
    def test_ffmpeg_media_metadata(self):
        source=(Path(__file__).parent/"ui"/"composer.js").read_text().split("\n(() => {")[0]
        doc={"tela_webui":{"form":{"prompt":"薄雾中的森林","sec":3,"steps":"6","sampler":"euler","seed":-1},
                           "request":{"prompt":"different","size":"960×544","frames":73,"seed":100,"model":"not-imported"},
                           "result":{"seed":108},"tab":"ref2v"}}
        note=json.dumps(doc,ensure_ascii=False)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            run=["ffmpeg","-nostdin","-loglevel","error","-f","lavfi","-i","color=white:size=32x32","-frames:v","1"]
            subprocess.run(run+["-c:v","mpeg4","-metadata","comment="+note,str(folder/"sample.mp4")],check=True)
            png=folder/"sample.png"
            subprocess.run(run+[str(png)],check=True)
            image=png.read_bytes()
            # Insert an uncompressed international text chunk just before IEND.
            payload=b"tela_webui\0\0\0\0\0"+note.encode()
            chunk=b"iTXt"+payload
            png.write_bytes(image[:-12]+struct.pack(">I",len(payload))+chunk+
                            struct.pack(">I",zlib.crc32(chunk))+image[-12:])
            subprocess.run(["node","-"],input=source+r"""
const assert=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
  for(const name of ["sample.mp4","sample.png"]) {
    const file=Object.assign(new Blob([fs.readFileSync(name)]),{name});
    assert.deepEqual(await sgComposerData.readMetadata(file),{prompt:"薄雾中的森林",
      settings:{width:960,height:544,seconds:3,steps:6,sampler:"euler",seed:108}});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
""",text=True,check=True,cwd=folder)
