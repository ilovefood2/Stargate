"""Optional per-launch Stargate MCP bridge. Window control requires a separate opt-in."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import sqlite3
import sys
import tempfile
import threading

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import mcp_ops

MAX=512*1024
VERSIONS=("2025-11-25","2025-06-18","2025-03-26","2024-11-05")
LOCK=threading.RLock()
SESSION=None
FIELDS={
    "mode":{"type":"string","enum":["t2v","i2v","flf2v","ref2v"]},
    "prompt":{"type":"string","minLength":1,"maxLength":4000},
    "model":{"type":"string","description":"Optional available checkpoint ID returned by list_models"},
    "media":{"type":"array","maxItems":9,"uniqueItems":True,"items":{"type":"string"},
             "description":"Media IDs in order. First/last frames need images. References can mix images, videos and audio."},
    "seconds":{"type":"number","minimum":1,"maximum":15,"default":5.2},
    "width":{"type":"integer","multipleOf":32,"minimum":192,"maximum":1920,"default":960},
    "height":{"type":"integer","multipleOf":32,"minimum":192,"maximum":1920,"default":544},
    "seed":{"type":"integer","minimum":-1,"maximum":2147483647,"default":-1},
    "pika":{"type":"boolean","description":"Ref2VA 6-step Pika Euler only. Otherwise use native 20 steps."},
    "runtime":{"type":"string","enum":["local","hyperstack"],"description":"Explicit runtime request, never selects or rents a node."},
    "gpu":{"type":"string","maxLength":32,"description":"Required exact configured GPU for cloud draft, e.g. A6000."},
    "steps":{"type":"integer","minimum":4,"maximum":60,"description":"Wan 2.2 TI2V (default 50) or LTX 2.5 fixed 11 (8+3)."},
    "offload":{"type":"string","enum":["cpu","disk"],"description":"LTX 2.5 BF16 only; disk recommended for RAM-constrained servers."},
    "strength":{"type":"number","minimum":0.1,"maximum":1,"description":"LTX 2.5 timeline keyframe conditioning strength (default 0.8)."}
}
TOOLS={
    "list_models":"Available video checkpoints, LoRA IDs and encoders. No file paths.",
    "get_queue":"Active tasks with progress only. No prompts or logs.",
    "list_history":"Latest 50 completed videos. Technical metadata only.",
    "list_media":"Latest 100 visible items already indexed in the library, by opaque ID, type and size.",
    "stage_video":"Request one video draft for the user to review in Stargate. Never starts generation."
}


TOOLS.update({name:spec[0] for name,spec in mcp_ops.OPS.items()})

class InputError(ValueError):
    pass


def check(ok,message="Invalid arguments"):
    if not ok:raise InputError(message)


def indexed(app):
    """Use the existing index read-only. Never open the original media or refresh hashes."""
    path=app.assets.db
    if not path.is_file() or path.is_symlink():return {}
    result={}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        for name,size in db.execute("""
            SELECT min(f.path),max(f.bytes) FROM items i JOIN files f ON i.digest=f.digest
            WHERE i.hidden=0 GROUP BY i.digest ORDER BY max(i.added) DESC,i.digest LIMIT 100"""):
            if not isinstance(name,str) or not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{2,6}",name):continue
            try:kind=app.materials.content_type(name).split("/")[0]
            except ValueError:continue
            result[name]=dict(id=name,kind=kind,bytes=int(size))
    return result


def models(app):
    data=app.j.catalog_ui()
    remote=app.j.catalog_ui(remote=True)
    # Local rows keep their old meaning for callers; cloud-only models are
    # separately marked. Never return endpoints, paths, credentials or node IDs.
    def safe(m):
        return {k:m[k] for k in ("name","variant","family","preferred","remix","format","modes","fps","steps","local","size_gb","license","gated") if k in m}
    local=[safe(m) for m in data["models"] if m["available"]]
    cloud=[dict(safe(m),runtime="hyperstack",on_demand=not m.get("gated"))
           for m in remote["models"] if m["family"]=="video-diffusers" and m["available"]]
    return dict(models=local,cloud_models=cloud,
                loras=[{k:m.get(k) for k in ("name","variant","steps","pika","extra")}
                       for m in data["loras"] if m["available"]],
                encoders=data["text_encoders"])


def draft(app,args):
    check(set(args)<=FIELDS.keys())
    mode=args.get("mode")
    check(mode in FIELDS["mode"]["enum"])
    text=args.get("prompt")
    check(isinstance(text,str) and 0<len(text.strip())<=4000 and "\0" not in text)
    text.encode("utf-8")
    wan22=args.get("model")=="wan22_ti2v_5b"
    ltx25=args.get("model")=="ltx25_distilled_22b"
    if not ltx25:check(not {"offload","strength"}.intersection(args),"These fields are LTX 2.5 only")
    runtime=args.get("runtime","local")
    if ltx25:
        check(runtime=="hyperstack","LTX 2.5 requires explicitly selected Hyperstack standard CUDA")
        gpu=args.get("gpu")
        check(isinstance(gpu,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}",gpu),"Specify the exact configured GPU")
        check(args.get("pika",False) is False and args.get("steps",11)==11 and type(args.get("steps",11)) is int,"LTX 2.5 fixed 8+3 denoise")
        offload=args.get("offload","disk");strength=args.get("strength",0.8)
        check(offload in ("cpu","disk") and type(strength) in (int,float) and .1<=strength<=1,"Invalid LTX weight offload or strength")
        defaults=dict(width=1920,height=1088,seconds=2,seed=-1)
    elif wan22:
        check(runtime=="hyperstack" and mode in ("t2v","i2v"),"Wan 2.2 TI2V needs an explicitly selected Hyperstack standard CUDA runtime")
        gpu=args.get("gpu")
        check(isinstance(gpu,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}",gpu),"Specify the exact configured GPU")
        check(args.get("pika",False) is False,"TI2V does not support H3 Pika")
        steps=args.get("steps",50)
        check(type(steps) is int and 4<=steps<=60,"Invalid TI2V sampler steps")
        defaults=dict(width=1280,height=736,seconds=3,seed=-1)
    else:
        check(runtime=="local" and not {"gpu","steps"}.intersection(args),"Only native H3 local or explicit Wan 2.2 TI2V cloud staging is supported")
        defaults={k:FIELDS[k]["default"] for k in ("width","height","seconds","seed")}
    q={k:args.get(k,defaults[k]) for k in ("width","height","seconds","seed")}
    for key,n in q.items():
        f=FIELDS[key]
        check((type(n) is int or key=="seconds" and type(n) is float) and f["minimum"]<=n<=f["maximum"])
    if ltx25:check(q["width"]%64==q["height"]%64==0 and (max(q["width"],q["height"]),min(q["width"],q["height"])) in ((320,192),(832,512),(1280,768),(1920,1088)))
    else:check(q["width"]%32==q["height"]%32==0 and q["width"]*q["height"]<=1344*768 and (wan22 or min(q["width"],q["height"])>=256))
    ref=mode=="ref2v"
    selected=args.get("media",[])
    check(isinstance(selected,list) and len(selected)<=9 and all(isinstance(s,str) for s in selected)
          and len(set(selected))==len(selected))
    lookup=indexed(app) if selected else {}
    check(all(s in lookup for s in selected),"Choose visible library IDs from list_media")
    groups={k:[s for s in selected if lookup[s]["kind"]==k] for k in ("image","video","audio")}
    images,videos,audios=groups.values()
    if ref:
        if ltx25:check(2<=len(images)<=5 and not videos and not audios,"Choose 2–5 ordered timeline keyframe images")
        check((images or videos) and len(videos)<=4 and len(audios)<=3,"References need images or video")
        q["refs"]=dict(images=images,videos=[dict(video=v) for v in videos],audios=audios)
    else:
        check(len(selected)==len(images)=={"t2v":0,"i2v":1,"flf2v":2}[mode],"Incorrect number of frame images")
        if images:q["image_path"]=images[0]
        if len(images)==2:q["last_image_path"]=images[1]
    data=models(app)
    if ltx25:
        check(any(m["name"]==args["model"] for m in data["cloud_models"]),"LTX 2.5 unavailable")
        dims=(max(q["width"],q["height"]),min(q["width"],q["height"]))
        sizes={(320,192):"preview",(832,512):"480",(1280,768):"720",(1920,1088):"1080"}
        res=sizes[dims]
        check(q["seconds"]<=(3 if res=="1080" else 5),"LTX native 1080p up to 3s, other shapes up to 5s")
        q.update(model=args["model"],mode="diffusers_video",ltx25_mode=mode,ltx25_offload=offload,ltx25_strength=strength,
                 resolution=res,portrait=q["width"]<q["height"],quality=res if res in ("720","1080") else "native",
                 prompt=text.strip(),sampler_name="LTX Distilled 8+3",steps=11,duration_mode="manual",requested_runtime=runtime,requested_gpu=gpu)
        return q
    if wan22:
        check(any(m["name"]==args["model"] for m in data["cloud_models"]),"Wan 2.2 TI2V unavailable")
        dims=(max(q["width"],q["height"]),min(q["width"],q["height"]))
        sizes={(320,192):"preview",(832,480):"480",(1280,736):"720"}
        check(dims in sizes and q["seconds"]<=5,"TI2V single sampling pass: up to 5 seconds and a supported native canvas")
        q.update(model=args["model"],mode="diffusers_video",resolution=sizes[dims],portrait=q["width"]<q["height"],
                 quality="720" if sizes[dims]=="720" else "native",prompt=text.strip(),sampler_name="UniPC",steps=steps,duration_mode="manual",
                 requested_runtime=runtime,requested_gpu=gpu)
        return q
    options=[m for m in data["models"] if m["variant"]==("ref2va" if ref else "fl2va")
             and m["family"]=="minimax-h3" and ("model" not in args or m["name"]==args["model"])]
    check(options,"Choose an available native H3 checkpoint for this mode")
    model=next((m for m in options if m["preferred"]),options[0])
    pika=args.get("pika",False)
    check(type(pika) is bool and (not pika or ref and any(l["pika"] for l in data["loras"])),
          "Pika requires reference mode and an installed Pika adapter")
    q.update(model=model["name"],mode=mode,quality="native",prompt=text.strip(),sampler_name="euler",
             lora_name=app.j.PIKA if pika else None,lora_strength=1.0,steps=6 if pika else 20)
    return q


def read_tool(app,name):
    if name=="get_queue":
        with app.guard:
            return [dict(id=k,**{f:app.tasks[k].get(f) for f in ("status","image","progress","step","total")})
                    for k in app.active()]
    if name=="list_media":return list(indexed(app).values())
    if name=="list_models":return models(app)
    if name=="list_history":
        items=[]
        for item in app.history()["items"][:50]:
            data=item["settings"]
            mode=data.get("mode")
            fields={k:data[k] for k in ("width","height","seconds","steps","fps") if type(data.get(k)) in (int,float)}
            if isinstance(mode,str) and re.fullmatch(r"[a-z0-9_]{2,30}",mode):fields["mode"]=mode
            if re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}\.mp4",item["name"]):
                items.append(dict(id=item["name"],**fields))
        return items
    raise ValueError("Unknown tool")


def packet(data):
    return (json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(",",":"))+"\n").encode()


class LocalRequest(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        session=self.server.session
        try:
            raw=self.rfile.readline(MAX+1)
            check(len(raw)<=MAX)
            data=json.loads(raw)
            check(isinstance(data,dict) and isinstance(data.get("token"),str)
                  and secrets.compare_digest(data["token"],session.token),"Session unavailable")
            name,args=data.get("name"),data.get("arguments",{})
            check(isinstance(name,str) and name in TOOLS and isinstance(args,dict))
            check(name in mcp_ops.OPS or name=="stage_video" or not args)
            check(not session.closed,"Session expired")
            if name in mcp_ops.OPS:
                try:value=mcp_ops.execute(session,name,args,read_tool,indexed)
                except ValueError as exc:raise InputError(str(exc)) from exc
            else:
                value=draft(session.app,args) if name=="stage_video" else read_tool(session.app,name)
            with session.guard:
                check(not session.closed,"Session expired")
                if name=="stage_video":
                    check(session.pending is None,"A draft is already awaiting review")
                    session.pending=dict(id=secrets.token_hex(12),settings=value)
                    value={"status":"awaiting_user_review","generated":False}
                session.calls+=1
                session.last=name
            result=packet({"value":value})
        except InputError as exc:
            result=packet({"error":str(exc)})
        except Exception:
            result=packet({"error":"Request unavailable. Check the local catalog."})
        try:self.wfile.write(result)
        except OSError:pass


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True

class Session:
    def __init__(self,app):
        self.app=app
        self.token=secrets.token_urlsafe(32)
        self.guard=threading.Lock()
        self.closed=False
        self.pending=None
        self.control=False
        self.command=None
        self.calls=0
        self.last=""
        self.temp=tempfile.TemporaryDirectory(prefix="stargate-",dir="/tmp")
        self.path=self.temp.name+"/mcp"
        try:
            self.server=Server(self.path,LocalRequest)
            self.server.session=self
            os.chmod(self.path,0o600)
            threading.Thread(target=self.server.serve_forever,args=(0.1,),daemon=True).start()
        except Exception:
            if hasattr(self,"server"):self.server.server_close()
            self.temp.cleanup()
            raise

    def close(self):
        with self.guard:
            self.closed=True
            mcp_ops.revoke(self)
            self.pending=None
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()


def shutdown():
    global SESSION
    with LOCK:
        if SESSION:
            SESSION.close()
            SESSION=None


def panel(body,app):
    """Only callable by Stargate's authenticated local window, never by stdio."""
    global SESSION
    action=body.get("action","status")
    with LOCK:
        check(action in ("status","enable","disable","config","accept","reject","control","take","reply"))
        if action=="enable" and SESSION is None:SESSION=Session(app)
        if action=="disable":shutdown()
        session=SESSION
        if not session:
            check(action in ("status","disable"),"MCP 已关闭")
            return {"enabled":False}
        with session.guard:
            if action=="control":
                check(type(body.get("on")) is bool)
                if body["on"]:session.control=True
                else:mcp_ops.revoke(session)
            control=getattr(session,"control",False)
            if action=="take":
                if not control or not session.command or session.command[0].get("claimed"):return {}
                command=session.command[0]
                command["claimed"]=True
                return dict(command=command)
            if action=="reply":
                check(control and session.command and session.command[0]["id"]==body.get("id")
                      and isinstance(body.get("response"),dict),"Window request expired")
                call,event=session.command
                call["result"]=body["response"]
                session.command=None
                event.set()
                return {"ok":True}
            result=dict(enabled=True,calls=session.calls,last=session.last,control=control)
            if action=="config":
                result["config"]={"mcpServers":{"stargate":{
                    "command":sys.executable,"args":["-ISBu",str(Path(__file__).resolve())],
                    "env":{"STARGATE_SOCKET":session.path,"STARGATE_SESSION":session.token}}}}
            if action in ("accept","reject"):
                check(session.pending and session.pending["id"]==body.get("id"),"草稿已失效")
                if action=="accept":result["accepted"]=session.pending["settings"]
                session.pending=None
            result["pending"]=session.pending
            return result


def invoke(name,args):
    path=os.getenv("STARGATE_SOCKET","")
    check(re.fullmatch(r"/tmp/stargate-[A-Za-z0-9_-]+/mcp",path),"Invalid local socket")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(30)
        conn.connect(path)
        conn.sendall(packet(dict(name=name,arguments=args,token=os.getenv("STARGATE_SESSION",""))))
        with conn.makefile("rb") as incoming:return json.loads(incoming.readline(2**20))


def rpc(request,initialized):
    check(isinstance(request,dict) and request.get("jsonrpc")=="2.0")
    method=request.get("method")
    if "id" not in request:
        if method=="notifications/initialized" and initialized[0]:initialized[1]=True
        return
    ident=request["id"]
    check(type(ident) in (int,str))
    reply=dict(jsonrpc="2.0",id=ident)
    params=request.get("params",{})
    if method=="initialize" and isinstance(params,dict):
        version=params.get("protocolVersion")
        initialized[:]=[True,False]
        result=dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                    capabilities={"tools":{"listChanged":False}},serverInfo=dict(name="Stargate",version="1.0"))
    elif method=="ping":result={}
    elif not initialized[1]:return dict(reply,error=dict(code=-32002,message="Not initialized"))
    elif method=="tools/list":
        tools=[]
        for name,desc in TOOLS.items():
            write=name=="stage_video"
            schema=dict(type="object",properties=FIELDS if write else {},additionalProperties=False)
            if write:schema["required"]=["mode","prompt"]
            if name in mcp_ops.OPS:
                _,props,required,readonly=mcp_ops.OPS[name]
                schema["properties"]=props
                if required:schema["required"]=required
                write=not readonly
            tools.append(dict(name=name,description=desc,inputSchema=schema,
                              annotations=dict(readOnlyHint=not write,destructiveHint=name in ("cancel_job","cancel_all","engine_stop","library_remove","delete_history","cache_clean"),openWorldHint=False)))
        result=dict(tools=tools)
    elif method=="tools/call":
        if not isinstance(params,dict) or not isinstance(params.get("name"),str) or params.get("name") not in TOOLS or not isinstance(params.get("arguments",{}),dict):
            return dict(reply,error=dict(code=-32602,message="Invalid tool arguments"))
        try:response=invoke(params["name"],params.get("arguments",{}))
        except (OSError,ValueError):response={"error":"Enable MCP in Stargate and copy the new session configuration."}
        failed="error" in response
        value=response.get("error") if failed else json.dumps(response["value"],ensure_ascii=False)
        result=dict(content=[dict(type="text",text=value)],isError=failed)
    else:return dict(reply,error=dict(code=-32601,message="Method not found"))
    return dict(reply,result=result)


def main():
    initialized=[False,False]
    while True:
        line=sys.stdin.buffer.readline(MAX+1)
        if not line:return
        try:
            if len(line)>MAX:
                while line and not line.endswith(b"\n"):line=sys.stdin.buffer.readline(MAX+1)
                raise ValueError()
            reply=rpc(json.loads(line),initialized)
        except json.JSONDecodeError:reply=dict(jsonrpc="2.0",id=None,error=dict(code=-32700,message="Parse error"))
        except Exception:reply=dict(jsonrpc="2.0",id=None,error=dict(code=-32600,message="Invalid request"))
        if reply:sys.stdout.buffer.write(packet(reply));sys.stdout.buffer.flush()


if __name__=="__main__":main()
