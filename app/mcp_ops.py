"""Local MCP operations. No arbitrary URLs, file paths, code or shell commands."""
import re
import secrets
import threading
import time

STRING={"type":"string","minLength":1}
INT={"type":"integer"}
BOOL={"type":"boolean"}
IDS={"type":"array","items":STRING,"minItems":1,"maxItems":100}
MODE={"enum":["t2v","i2v","flf2v","ref2v","viggle","image"]}
HISTORY={"id":STRING}
SLOT={"slot":{"enum":["images","videos","audios","first","last","source","portraits"]}}
FORM={"character_sheet":BOOL,"sheet_auto_fit":BOOL,"sheet_size":{"enum":["1152x864","1440x1088","1728x1280","2048x864","2048x640"]},
      "prompt":{"type":"string","maxLength":100000},"width":INT,"height":INT,"seed":INT,
      "seconds":{"type":"number"},"steps":INT,"model":STRING,"sampler_name":STRING,
      "lora_name":{"type":"string"},"lora_strength":{"type":"number"},
      "swap_goal":STRING,"swap_preset":STRING,"swap_audio":STRING,"swap_window":INT,
      "swap_start":{"type":"number"},"swap_end":{"type":"number"},"short_edge":INT,"swap_expand":BOOL}
SETTINGS={"theme":{"enum":["light","dark"]},"zoom":{"enum":[85,90,100,110,120]},
          "notify":BOOL,"metal":{"enum":["original","quality","int8"]},"live":BOOL,
          "reuse":{"enum":["","core","denoise"]},"crf":{"enum":[0,8,12,14,16,20]}}
# description, properties, required keys, read-only
OPS={}
def tool(name,desc,fields=None,required="",read=True):
    OPS[name]=(desc,fields or {},required.split(),read)

tool("app_status","Session permissions, queue and progress")
tool("describe_app","Supported tabs, settings, slot names, workflow IDs and limits")
tool("list_library","Visible media IDs. Use IDs from this list only.")
tool("wait_for_jobs","Poll selected job IDs, at most 15 seconds per call",{"job_ids":IDS,"timeout":INT},"job_ids")
tool("get_form","Read current form and shot list. Requires session control.")
tool("switch_tab","Open a video mode or image studio",{"tab":MODE},"tab",False)
tool("set_form","Patch the active form. For image sheets use character_sheet=true and optional sheet_size and sheet_auto_fit. For swap choose viggle first.",FORM,"",False)
tool("add_asset","Add one visible library ID to a slot",{**SLOT,"id":STRING},"slot id",False)
tool("remove_asset","Remove from a form slot, 1-based index. Omit index to clear slot.",{**SLOT,"index":INT},"slot",False)
tool("update_asset","Replace a single slot item by library ID, 1-based index",{**SLOT,"id":STRING,"index":INT},"slot id index",False)
for name in ("library_remove","library_restore"):
    tool(name,"Hide or restore library IDs without deleting originals",{"paths":IDS},"paths",False)
tool("load_storyboard_md","Load inline Markdown into storyboard. Does not generate.",{"text":STRING},"text",False)
tool("storyboard_md_set","Select one-based shot indices and merge or chain options",
     {"on":{"type":"array","items":INT},"merge":BOOL,"chain":BOOL},"",False)
tool("storyboard_md_exit","Close the shot editor without deleting the draft",read=False)
tool("preview_generation","Inspect the current draft or selected storyboard plans; no render",{"storyboard":BOOL})
tool("generate","Submit current local video, or request a paid review for an exact, already-selected Hyperstack Wan 2.2 TI2V task. Cloud work starts only after manual approval in Stargate.",
     {"storyboard":BOOL,"expected_provider":{"enum":["hyperstack"]},"expected_model":STRING,"expected_gpu":STRING},read=False)
tool("cancel_job","Cancel one local job",{"job_id":STRING},"job_id",False)
tool("cancel_all","Cancel all local jobs",read=False)
tool("engine_stop","Stop local inference by cancelling local jobs",read=False)
tool("get_history_item","Read parameters of a gallery video",HISTORY,"id")
tool("read_video_params","Read saved sidecar parameters by gallery video ID",HISTORY,"id")
tool("show_history_item","Preview a gallery video",HISTORY,"id",False)
tool("star_history","Change gallery favorite",{**HISTORY,"star":BOOL},"id star",False)
tool("delete_history","Request moving a video to Trash. Requires confirmation in Stargate.",HISTORY,"id",False)
tool("face_fix","Make a local face repair draft for a video",HISTORY,"id",False)
tool("upscale_history_item","Queue local super resolution for a gallery video",
     {**HISTORY,"model":{"enum":["swiftvr","seedvr2"]},"factor":{"enum":[1.5,2,3,4]},"window":{"enum":[5,9,17]}},"id model",False)
tool("get_window_template","24 fps long video window timing",{"seconds":{"type":"number"},"window":INT,"overlap":INT},"seconds")
tool("split_prompt_by_shots","Split current [Shot n] sections with ||",read=False)
tool("release_memory","Request local memory cleanup",read=False)
tool("get_settings","Read appearance, Metal and preview preferences")
tool("update_settings","Change selected app preferences",SETTINGS,read=False)
tool("cache_report","List managed SwiftVR caches")
tool("cache_clean","Trash a cache by exact version from cache_report",{"root":STRING,"name":STRING,"version":STRING},"root name version",False)
tool("list_refmods","List reference features")
tool("build_refmod","Extract local reference features from library IDs",{"name":STRING,"inputs":IDS,"compressed":BOOL},"name inputs",False)
tool("get_log","Read recent service log lines",{"lines":INT})
tool("list_skills","List bundled workflows and versions")
tool("get_skill","Read one bundled workflow and its example",HISTORY,"id")
PUBLIC={"app_status","describe_app","wait_for_jobs","list_library","list_skills","get_skill"}

def ensure(ok,message="Invalid arguments"):
    if not ok:raise ValueError(message)

def validate(value,schema):
    if "enum" in schema:
        ensure(any(type(x)==type(value) and x==value for x in schema["enum"]))
        return
    t=schema["type"]
    if t=="string":
        ensure(isinstance(value,str) and schema.get("minLength",0)<=len(value)<=schema.get("maxLength",65536) and "\x00" not in value)
    elif t=="array":
        ensure(isinstance(value,list) and schema.get("minItems",0)<=len(value)<=schema.get("maxItems",128))
        for v in value:validate(v,schema["items"])
    elif t=="number":ensure(type(value) in (int,float) and abs(value)<1e12)
    elif t=="integer":ensure(type(value) is int and abs(value)<1e12)
    elif t=="boolean":ensure(type(value) is bool)
    else:raise ValueError("Unsupported type")

def relay(s,name,args):
    event=threading.Event()
    call=dict(id=secrets.token_hex(12),name=name,args=args)
    with s.guard:
        ensure(s.control and not s.closed and not s.command,"Window busy or disabled")
        s.command=(call,event)
    if not event.wait(22):
        with s.guard:
            if s.command and s.command[1] is event:s.command=None
        raise ValueError("Window timed out. Check app status before retrying.")
    ensure("result" in call,"Control ended")
    response=call["result"]
    ensure("error" not in response,str(response.get("error",""))[:240])
    return response.get("value")

def revoke(s):
    s.control=False
    if getattr(s,"command",None):
        s.command[1].set()
        s.command=None

def execute(s,name,args,read,lookup):
    desc,fields,required,_=OPS[name]
    ensure(set(required)<=args.keys()<=fields.keys())
    for key,v in args.items():validate(v,fields[key])
    app=s.app
    ensure(name in PUBLIC or getattr(s,"control",False),"Enable session control in Stargate MCP")
    if name=="list_library":return read(app,"list_media")
    if name=="app_status":return dict(control=getattr(s,"control",False),queue=read(app,"get_queue"))
    if name in ("list_skills","describe_app","get_skill"):
        import creative
        if name=="get_skill":return creative.handle(dict(action="read",**args),app.RT)
        if name=="list_skills":return list(creative.CATALOG.values())
        return dict(modes=MODE["enum"],slots=SLOT["slot"]["enum"],fields=FORM,settings=SETTINGS,
                    skills=list(creative.CATALOG),fps=24,ref_seconds=15,metal_swap_seconds=120)
    if name=="wait_for_jobs":
        stop=time.monotonic()+max(0,min(15,args.get("timeout",1)))
        while True:
            statuses={}
            for job in args["job_ids"]:
                item=app.job_status(job)
                statuses[job]={k:item[k] for k in ("status","elapsed","step","total","progress") if k in item}
            if s.closed or time.monotonic()>=stop or all(v.get("status") not in ("running","queued") for v in statuses.values()):
                return statuses
            time.sleep(.25)
    if name in ("cancel_job","cancel_all","engine_stop"):
        with app.guard:
            ids=[args["job_id"]] if name=="cancel_job" else list(app.active())
            return dict(cancelled=[k for k in ids if k in app.tasks and not app.tasks[k].get("cloud") and app.cancel(k)])
    if name=="release_memory":return app.release_memory()
    if name=="get_log":return list(app.logs)[-min(100,max(1,args.get("lines",20))):]
    if name in ("cache_report","cache_clean"):
        import scale
        with app.guard:
            if name=="cache_clean":
                ensure(not app.active() and not app.running,"Queue busy")
                with app.j.g.model_lock():report=scale.manage_cache(args)
            else:report=scale.manage_cache({})
        return dict(items=report["items"],location=report["location"])
    if name=="list_refmods":return app.refmods.catalog()["items"]
    if name=="build_refmod":
        visible=lookup(app)
        ensure(all(p in visible for p in args["inputs"]))
        with app.guard:return app.refmods.handle(dict(action="extract",**args),app.j.media,app.active)
    if name in ("library_restore","library_remove"):
        return app.assets.change(dict(op="hide" if name=="library_remove" else "restore",paths=args["paths"]))
    if name in ("add_asset","update_asset"):
        source=lookup(app).get(args["id"])
        ensure(source,"Use a visible library ID")
        args=dict(args,kind=source["kind"])
    elif "id" in args:
        ensure(re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}\.mp4",args["id"]))
        app.j.video_file(args["id"])
        if name in ("get_history_item","read_video_params"):
            return next(i for i in app.history()["items"] if i["name"]==args["id"])
        if name=="star_history":
            return app.storyboard.handle(dict(op="star",name=args["id"],on=args["star"]),app.assets)
    return relay(s,name,args)
