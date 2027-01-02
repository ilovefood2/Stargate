"""Isolated provider clients. One child per job, with optional Colab runtime reuse."""
import asyncio
import base64
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sys
import time
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
from cloud_payload import render_packet
# Resolve local credentials from the project root before changing to the job directory.
import ssh_node
import colab_account
import colab_allocate
import colab_lease
import colab_public
import colab_web
from cuda_worker import matches_gpu
import cuda_diagnostics as diagnostic

CLI = Path(sys.executable).with_name("colab")
CACHE = "stargate-h3-cache"
REPORT = {}


class Failure(Exception):
    """Only messages generated here may be shown in the task log."""


def stage(message):
    print("STAGE "+message,file=sys.__stdout__,flush=True)


def record_compute(label):
    # Only controlled CUDA counters reach the usage summary. No prompts, URLs or client output.
    window=re.fullmatch(r"CUDA window (\d+) ([0-9]+\.[0-9]+)s peak ([0-9]+\.[0-9]+)GiB",label)
    if window:
        REPORT.setdefault("windows",[]).append(dict(index=int(window[1]),seconds=float(window[2]),
                                                    peak_allocated_gib=float(window[3])))
    elif re.fullmatch(r"CUDA (?:H3|Qwen|INT8|compute|SDPA|TF32|engine|native|low VRAM|window model|staged loading) [a-zA-Z0-9 /_.-]{1,48}",label):
        entries=REPORT.setdefault("cuda",[])
        if label not in entries and len(entries)<48:entries.append(label)


def retain_diagnostic(row,provider):
    if diagnostic.valid(row) is None:return
    entries=REPORT.setdefault("diagnostics",[])
    if row in entries or len(entries)>=4:return
    entries.append(row)
    for line in diagnostic.lines(row):
        with contextlib.suppress(OSError):stage(provider+" · "+line)


def worker_event(line,provider):
    if line.startswith(diagnostic.PREFIX):
        retain_diagnostic(diagnostic.parse(line),provider)
        return
    event = re.search(rb"SG_STAGE ([a-zA-Z0-9 /_.-]{1,60})",line)
    if event:
        label=event[1].decode().strip()
        if m:=re.fullmatch(r"tela window (\d+) ([0-9]+\.[0-9]+)s",label):
            REPORT.setdefault("windows",[]).append(dict(index=int(m[1]),seconds=float(m[2])))
        if m:=re.fullmatch(r"tela (H100|H200|A100) (SM80|SM90) (cache ready|checks passed) (\d+)s",label):
            REPORT.update(native_arch=m[2],build_cache_hit=m[3]=="cache ready",build_check_sec=int(m[4]))
        if label in ("tela engine warm","tela engine cold"):
            REPORT.setdefault("engine_sessions",[]).append(label.split()[-1])
        if label.startswith("CUDA "):
            record_compute(label)
        if re.fullmatch(r"step [0-9]+/[0-9]+",label):
            print("PROGRESS "+provider+" "+label[5:],file=sys.__stdout__,flush=True)
        else:stage(provider+" · "+label)
    preview = re.fullmatch(rb"SG_PREVIEW ([A-Za-z0-9+/=]{40,65536})",line)
    if preview:
        with contextlib.suppress(OSError,ValueError):
            jpg=base64.b64decode(preview[1],validate=True)
            if jpg.startswith(b"\xff\xd8") and jpg.endswith(b"\xff\xd9"):
                tmp=Path("../preview.jpg.part")
                tmp.write_bytes(jpg)
                tmp.replace("../preview.jpg")


async def command(*args, code=None, drive=False, stream=False):
    proc = await asyncio.create_subprocess_exec(*args,stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,start_new_session=True)
    try:
        if stream:
            proc.stdin.write(code.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            data = b""
            pending = b""
            while True:
                chunk = await proc.stdout.read(8192)
                if not chunk:break
                data = (data+chunk)[-65536:]
                lines = (pending+chunk).replace(b"\r",b"\n").split(b"\n")
                pending = lines.pop()[-65536:]
                for line in lines:
                    worker_event(line,"Colab")
            await proc.wait()
        elif drive:
            # The CLI opens Google consent then waits for Enter on stdin.
            data = b""
            while True:
                chunk = await proc.stdout.read(1024)
                if not chunk:
                    break
                data += chunk
                if b"Press Enter after" in data:
                    stage("Google Drive · 请在浏览器完成授权")
                    rc,_ = await command("/usr/bin/osascript","-e",
                        'display dialog "请在浏览器中完成 Google Drive 授权，再继续挂载模型缓存。" buttons {"取消","已授权"} default button "已授权" cancel button "取消"')
                    if rc:
                        raise Failure("已取消挂载 Google Drive")
                    proc.stdin.write(b"\n")
                    await proc.stdin.drain()
                    data = b""
            await proc.wait()
        else:
            data,_ = await proc.communicate(code.encode() if code is not None else b"")
            # Legacy single-clip Colab uses a non-streaming exec. Retain
            # only validated diagnostic markers, not its raw stdout.
            if code and "worker.py" in code:
                for line in data[-65536:].splitlines():
                    if line.startswith(diagnostic.PREFIX):worker_event(line,"Colab")
        return proc.returncode,data.decode("utf8","replace")
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid,signal.SIGTERM)
            try:
                await asyncio.wait_for(proc.wait(),4)
            except asyncio.TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid,signal.SIGKILL)
                await proc.wait()


async def account():
    try:
        rc,out=await asyncio.wait_for(command(*colab_account.helper(sys.executable)),35)
        info=colab_account.parse(rc,out)
    except (asyncio.TimeoutError,OSError,ValueError) as exc:
        raise Failure("无法查询 Colab 账号，请重新验证连接") from exc
    if not info.get("connected"):raise Failure("请先在计算资源中登录 Colab")
    stage(f"Colab · 账户余额 {info['balance']:.2f} CU")
    return info


async def verify_runtime(name,gpu,expected=None):
    for attempt in range(3):
        if attempt:await asyncio.sleep(attempt)
        try:
            rc,out=await asyncio.wait_for(command(*colab_account.helper(sys.executable,"shape",name)),20)
            current=colab_account.parse(rc,out)
        except (ValueError,OSError,asyncio.TimeoutError):
            continue
        shape=current.get("shape")
        if not shape:continue
        if expected and expected!=current.get("identity"):
            REPORT.update(allocation="checking",released=None)
            raise Failure("Colab 环境标识已变化，未上传、未申请或停止任何 GPU，请检查会话")
        REPORT["machine_shape"]=shape
        if current.get("gpu")!=gpu:
            raise Failure("Colab 分配的 GPU 与确认单不一致，未上传素材")
        if not colab_account.valid_shape(gpu,shape):
            if gpu in colab_account.HIGH_RAM:
                raise Failure(f"Colab 未分配 High-RAM（{gpu}），已停止上传。请检查高内存权限与容量")
            raise Failure(f"Colab 未返回有效的 {gpu} 内存规格，未上传素材")
        REPORT["high_ram_verified"]=shape=="HIGH_RAM"
        stage("Colab · 已核实 "+gpu+(" · High-RAM" if shape=="HIGH_RAM" else " · 固定内存规格"))
        return current
    if expected and REPORT.get("allocation")=="checking":raise Failure("无法连接原 Colab 环境，请检查账号或手动释放。未申请新 GPU")
    target="High-RAM" if gpu in colab_account.HIGH_RAM else "固定内存"
    raise Failure(f"无法确认 Colab 的 {target} 规格，未上传素材")


async def reserve(name,cfg,info):
    """Use one idempotency key. A replacement requires confirmed non-allocation."""
    notebook=str(uuid.uuid4())
    preferred=cfg["gpu"]
    allowed=colab_account.allowed_gpus(info)
    cards=[preferred]
    if cfg.get("fallback") and info.get("eligible"):
        cards.extend(g for g in cfg["backups"] if g in allowed and g!=preferred)
    attempts=REPORT["attempts"]=[]
    for i,card in enumerate(cards):
        REPORT.update(allocation="unknown",released=False,high_ram_requested=card in colab_account.HIGH_RAM)
        stage(f"Colab · 申请 {i+1}/{len(cards)} · {card}"+(" · High-RAM" if card in colab_account.HIGH_RAM else " · 固定内存"))
        start=time.monotonic()
        rc,out=await allocate(command(*colab_allocate.helper(sys.executable,name,card,notebook,i>0)))
        try:
            result=json.loads(out)
            if rc or not isinstance(result,dict):raise ValueError()
        except ValueError:
            raise Failure("Colab 未返回有效的分配结果，停止申请并核对会话") from None
        status=result.get("status")
        code=result.get("http")
        phase=result.get("phase","allocate")
        attempts.append(dict(gpu=card,http=code,phase=phase,seconds=round(time.monotonic()-start,2)))
        for field in ("post_seconds","retry_after"):
            value=result.get(field)
            if type(value) in (int,float) and 0<=value<1e9:attempts[-1][field]=value
        if status=="created":
            actual=result.get("gpu",card)
            recovered=bool(result.get("recovered"))
            REPORT.update(allocation="created",recovered=recovered)
            REPORT.pop("allocation_http",None)
            # A previous request can finish during the next card's GET.
            # Only accept hardware this job has actually requested.
            if actual not in (cards[:i+1] if recovered else [card]):
                raise Failure("Colab 返回未申请的显卡，已停止上传")
            REPORT.update(gpu=actual,high_ram_requested=actual in colab_account.HIGH_RAM)
            if recovered:
                attempts[-1]["recovered_gpu"]=actual
                stage(f"Colab · 已找回同一申请分配的 {actual}，不重复申请")
            if actual!=preferred:stage(f"Colab · 已按确认单从 {preferred} 改用 {actual}")
            return actual,result["identity"]
        api_status=result.get("api_status")
        if api_status in colab_allocate.API_STATUS:
            attempts[-1]["api_status"]=api_status
            stage(f"Colab · {card} · {api_status}")
        if code:REPORT["allocation_http"]=code
        if status=="unavailable" and code==503 and phase=="allocate":
            REPORT.update(allocation="unavailable",released=None)
            stage(f"Colab · {card} 返回 HTTP 503，复查未分配 · {attempts[-1]['seconds']:.0f} s")
            retry=attempts[-1].get("retry_after",0)
            if retry:
                raise Failure(f"Colab 返回 HTTP 503，要求等待 {retry} 秒。已停止追加申请")
            if i+1<len(cards):
                await asyncio.sleep(1)
                continue
        elif status=="rejected":
            REPORT.update(allocation="rejected",released=None)
        hint={400:"请检查显卡与内存权限",401:"请重新登录",403:"账号权限不足",
              412:"请检查已有会话或并发限制",429:"请求受限，请稍后再试"}.get(code)
        if hint:
            reason=f"Colab 拒绝分配 {card}（HTTP {code}），{hint}"
            if code==412 and info.get("active"):reason+=" · 申请前已有 "+" / ".join(info["active"])
            raise Failure(reason)
        if code in (502,503,504):
            tried=" / ".join(a["gpu"] for a in attempts if a["http"]==code)
            reason=f"Colab 直接申请 {tried} 失败（HTTP {code}）"
            if REPORT["allocation"]=="unknown":
                reason+="，分配结果未确认，已停止尝试，请检查活动会话"
            others=[g for g in allowed if g not in cards] if info.get("eligible") else []
            if others:
                REPORT["alternatives"]=others
                reason+="，可在计算资源中手选 "+" / ".join(others)
            raise Failure(reason+"。也可在「计算资源 → 网页连接」核对并使用已有环境")
        if result.get("timeout"):raise Failure(f"Colab 申请 {card} 超时，请检查活动会话")
        if phase=="inventory":raise Failure("Colab 会话已变化，已停止追加申请，请检查网页环境")
        raise Failure("Colab 分配结果异常，请检查登录和活动会话")


async def finish(task):
    # The CLI records its session ID at the end of 'new'. Allow that write
    # and the release command to finish even on cancellation or timeout.
    pending = asyncio.create_task(task)
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        with contextlib.suppress(Exception):
            await pending
        raise


async def allocate(action):
    # The allocation helper rechecks the same notebook after a gateway error.
    # Keep it alive through cancellation long enough to save the scoped alias.
    pending=asyncio.create_task(action)
    started=time.monotonic()
    try:
        while not pending.done():
            done,_=await asyncio.wait([pending],timeout=30)
            if not done:stage(f"Colab · 等待分配或核对结果 · {time.monotonic()-started:.0f} s")
        return pending.result()
    except asyncio.CancelledError:
        # A cancel can race the CLI writing its session file. Bound the grace
        # period so the parent's termination window still covers cleanup.
        with contextlib.suppress(Exception):
            await asyncio.wait_for(pending,45)
        raise


async def check_gpu(call,cfg):
    gpu=cfg["gpu"]
    check = await call("exec","--timeout","120",code=
        "import subprocess,os\nprint('SG_GPU',subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader','-i','0'],text=True).strip())\n"
        "print('SG_DRIVE_READY' if os.path.isdir('/content/drive/MyDrive') else 'SG_NO_DRIVE')\n"
        "try:\n"
        "    vram=int(subprocess.check_output(['nvidia-smi','--query-gpu=memory.total','--format=csv,noheader,nounits','-i','0']))\n"
        "    print('SG_MEMORY',vram,os.sysconf('SC_PHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')//1048576)\n"
        "except (OSError,ValueError,subprocess.CalledProcessError):pass\n")
    device=re.search(r"SG_GPU ([^\r\n]+)",check)
    if not device or not matches_gpu(gpu,device[1]):
        raise Failure("Colab 显卡型号与请求不符，已停止上传")
    if cfg.get("tela"):
        from tela_worker import runtime
        spec=await call("exec","--timeout","120",code=
            "import subprocess\nprint('SG_CUDA',subprocess.check_output(['nvidia-smi','--query-gpu=compute_cap,driver_version','--format=csv,noheader','-i','0'],text=True).strip())\n")
        match=re.search(r"SG_CUDA (\d+\.\d+),\s*(\d+)\b",spec)
        try:
            if not match or (cfg["tela"].get("model")=="nvfp4" and match[1]!="12.0"):
                raise ValueError
            variant=runtime(match[1],int(match[2]),gpu=="A100" and cfg["tela"].get("sm80")=="build",
                            gpu in ("H100","H200") and cfg["tela"].get("sm90")=="build")
        except ValueError:
            raise Failure("tela 需要 SM 8.6、8.9、12.0 或 A100 / H100 / H200 实验编译 和 570 以上驱动，NVFP4 需 SM 12.0。未上传素材")
        if variant in ("sm80","sm90"):
            probe=Path(__file__).with_name("tela_sm80.py").read_text()+"\ntry:\n    preflight()\n    print('SG_SM80_READY')\nexcept Exception:\n    print('SG_SM80_FAILED')\n"
            probe=probe.replace("SG_SM80_","SG_"+variant.upper()+"_")
            if "SG_"+variant.upper()+"_READY" not in (await call("exec","--timeout","120",code=probe)).splitlines():
                raise Failure(gpu+" 编译环境未就绪，需要 CUDA 12.8+、CMake 3.28+、G++ 13/14、make 或 ninja 和 10 GiB 空间。未上传素材")
        stage(f"Colab · tela {variant} · SM {match[1]}")
    memory=re.search(r"SG_MEMORY (\d{1,8}) (\d{1,8})\b",check)
    if memory:
        vram,ram=map(int,memory.groups())
        REPORT.update(vram_mib=vram,ram_mib=ram)
        stage(f"Colab · {gpu} · 显存 {vram/1024:.1f} GiB · 系统内存 {ram/1024:.1f} GiB")
    if cfg["cache"] and "SG_DRIVE_READY" not in check:
        if cfg.get("web"):
            raise Failure("请先在网页挂载 Google Drive，或取消云盘缓存后重试。未上传素材")
        stage("Colab · 挂载 Google Drive")
        await call("drivemount",drive=True)


async def colab_browser(cfg):
    # The web path has no allocation or release call, even on cancellation.
    import colab_transfer
    ref,gpu=cfg["web"],cfg["gpu"]
    REPORT.update(allocation="web_check",session="web-"+ref[:10],high_ram_requested=False)
    await account()
    stage(f"Colab · 核对网页环境 {ref[:10]} · {gpu} · 不申请新 GPU")
    async def call(action,*args,**kwargs):
        rc,out=await command(*colab_web.helper(sys.executable,action,ref,gpu,*args),**kwargs)
        if rc:
            if "SG_STAGE failed OutOfMemoryError" in out:
                raise Failure(f"Colab {gpu} 显存不足，请换用显存更大的 GPU 或降低分辨率")
            try:reason=json.loads(out.strip().splitlines()[-1]).get("reason")
            except (IndexError,ValueError,AttributeError):reason=None
            raise Failure(colab_web.ERRORS.get(reason,"网页环境连接或传输失败，请在 Colab 检查运行时"))
        return out
    verification=json.loads(await call("probe"))["runtime"]
    if not colab_web.matches(cfg,verification):
        raise Failure("网页环境标识或 GPU 已改变，未上传素材")
    REPORT.update(machine_shape=verification["shape"],high_ram_verified=verification["shape"]=="HIGH_RAM")
    if colab_web.manual_ram(gpu,verification["shape"]):
        REPORT["web_ram_confirmed"]=True
        stage("Colab · A100 · 用户已确认网页 High-RAM 开关，接口返回 STANDARD")
    await check_gpu(call,cfg)
    REPORT.update(allocation="web_attached",retained=True)
    stage("Colab · 已连接网页环境 · "+gpu+" · 复用模型缓存")
    await colab_transfer.transfer(call,cfg,stage,Failure)
    REPORT["remote_cleanup"]="confirmed"


async def colab_async_runtime(cfg):
    """Allocate through the public API, never via CLI new or a web notebook."""
    import colab_transfer,threading
    project,gpu=cfg["public_project"],cfg["gpu"]
    item=colab_public.receipt(project,gpu)
    name=item["name"]
    REPORT.update(allocation_api="public",session=name,allocation="checking")
    if (cfg.get("cache") or cfg.get("keep") or cfg.get("fallback") or cfg.get("web")
            or cfg.get("reuse") or cfg.get("profile")!="workbench" or gpu not in colab_account.SUPPORTED):
        raise Failure("公共 API 只接受一次已确认的指定显卡申请")

    async def call(action,*args,**kwargs):
        rc,out=await command(*colab_public.helper(sys.executable,action,project,name,gpu,*args),**kwargs)
        if rc:
            if "SG_STAGE failed OutOfMemoryError" in out:
                raise Failure(f"Colab {gpu} 显存不足，请降低分辨率或窗口长度")
            try:reason=json.loads(out.strip().splitlines()[-1]).get("reason")
            except (IndexError,ValueError,AttributeError):reason="TRANSFER"
            raise Failure(str(colab_public.Error(reason)))
        return out

    try:
        stage("Colab · 公共 API 核对配额项目和活动会话")
        api=await asyncio.to_thread(colab_public.Service,project)
        key=await asyncio.to_thread(api.selected,gpu)
        stop=threading.Event()
        started=time.monotonic()
        REPORT.update(allocation="unknown",released=False)
        stage("Colab · 公共 API 异步申请 "+gpu+(" · High-RAM" if cfg["high_ram"] else ""))
        task=asyncio.create_task(asyncio.to_thread(api.start,item,key,colab_lease.save,stage,stop))
        try:
            try:
                shape=await asyncio.shield(task)
            except asyncio.CancelledError:
                # Do not let a detached POST finish after cleanup has run.
                stop.set()
                with contextlib.suppress(Exception):await task
                raise
            REPORT.update(allocation="created",machine_shape=shape,high_ram_verified=shape=="HIGH_RAM",
                          allocation_seconds=round(time.monotonic()-started,2))
            stage(f"Colab · 已分配 {gpu} · {shape} · {REPORT['allocation_seconds']:.1f} s")
            await check_gpu(call,cfg)
            await colab_transfer.transfer(call,cfg,stage,Failure)
            REPORT["remote_cleanup"]="confirmed"
        finally:
            if item["operation"]=="rejected":
                REPORT.update(allocation="rejected",released=None)
                with contextlib.suppress(OSError,ValueError):colab_lease.clear(item)
            else:
                stage("Colab · 公共 API 核对并释放本次环境")
                # Failure to update the local receipt must not prevent DELETE.
                with contextlib.suppress(OSError,ValueError):colab_lease.save(item,"check")
                try:
                    result=await finish(asyncio.to_thread(api.release,item))
                    if result.get("released"):
                        REPORT["released"]=True
                        with contextlib.suppress(OSError,ValueError):colab_lease.clear(item)
                except (colab_public.Error,OSError) as exc:
                    stage("Colab · 释放未确认，请在计算资源中手动释放并检查管理会话")
                    if isinstance(exc,colab_public.Error):REPORT["release_error"]=exc.reason
    except colab_public.Error as exc:
        if REPORT["allocation"]=="checking":REPORT["allocation"]="rejected"
        REPORT["api_status"]=exc.reason
        if exc.code:REPORT["allocation_http"]=exc.code
        raise Failure("Colab 公共 API · "+str(exc)) from None


async def colab(cfg):
    REPORT.update(allocation="not_requested",released=None,high_ram_requested=cfg["gpu"] in colab_account.HIGH_RAM,
                  high_ram_verified=False,retained=False,keep_requested=bool(cfg.get("keep")))
    try:
        with colab_lease.exclusive():
            item=colab_lease.match(cfg,starting=True)
            if cfg.get("public_project"):
                await colab_async_runtime(cfg)
            elif cfg.get("web"):
                await colab_browser(cfg)
            else:
                await colab_locked(cfg,item)
    except ValueError as exc:
        raise Failure(str(exc)) from None


async def colab_locked(cfg,item):
    name=item["name"] if item else "sg"+secrets.token_hex(6)
    keep=cfg.get("keep",False)
    info=await account()
    gpu=item["gpu"] if item else colab_account.choose(cfg["gpu"],info)
    if gpu!=cfg["gpu"] and gpu not in cfg.get("backups",[]):raise Failure("请重新确认 Colab 显卡")
    REPORT.update(requested_gpu=cfg["gpu"],gpu=gpu,high_ram_requested=gpu in colab_account.HIGH_RAM)
    if item:cfg=dict(cfg,gpu=gpu)
    before=info["balance"]
    if info.get("assignments"):
        stage(f"Colab · 已有 {info['assignments']} 个会话 · 账户 {info['hourly']:.2f} CU/h")
    async def call(action,*args,**kwargs):
        rc,out = await command(CLI,action,"-s",name,*args,**kwargs)
        if rc:
            stage_name = re.findall(r"SG_STAGE ([a-zA-Z0-9 /_.-]{1,60})",out)
            if "failed OutOfMemoryError" in stage_name:
                raise Failure(f"Colab {gpu} 显存不足，请换用显存更大的 GPU 或降低分辨率")
            detail = " / ".join(stage_name[-2:]) if stage_name else "请检查登录、GPU 配额和网络"
            raise Failure(f"Colab {action} · {detail}")
        return out

    high_ram=gpu in colab_account.HIGH_RAM
    stage("Colab · "+("复用 " if item else "分配计划 ")+name+" · "+gpu+(" · High-RAM" if high_ram else " · 固定内存规格"))
    REPORT["session"]=name
    async def release():
        stage("Colab · 释放 "+name)
        for _ in range(2):
            try:
                if item and keep:
                    result=await asyncio.wait_for(command(*colab_account.helper(
                        sys.executable,"release",name,item["identity"])),35)
                    reply=colab_account.parse(*result)
                    if reply.get("mismatch"):break
                    released=reply.get("released") is True
                else:
                    rc,_=await asyncio.wait_for(command(CLI,"stop","-s",name),25)
                    released=rc==0
                if released:
                    REPORT["released"]=True
                    if item:colab_lease.clear(item)
                    return
            except (ValueError,OSError,asyncio.TimeoutError):
                pass
        if item:colab_lease.save(item,"check")
    try:
        if item:
            # Do not release or upload through an unverified (possibly rebound)
            # CLI alias. The saved runtime remains accessible for manual review.
            REPORT["allocation"]="checking"
            await verify_runtime(name,gpu,item["identity"])
            REPORT.update(allocation="reused",released=False)
        else:
            gpu,identity=await reserve(name,cfg,info)
            cfg=dict(cfg,gpu=gpu,high_ram=gpu in colab_account.HIGH_RAM)
            current=await verify_runtime(name,gpu,identity)
            if current.get("identity"):
                item=dict(name=name,identity=current["identity"],gpu=gpu,cache=cfg["cache"])
            if keep and not item:raise Failure("无法保存 Colab 会话标识，未上传素材")
        if keep:colab_lease.save(item,"busy")
        await check_gpu(call,cfg)
        if cfg.get("profile")=="workbench":
            import colab_transfer
            await colab_transfer.transfer(call,cfg,stage,Failure)
            if keep:
                colab_lease.save(item,"ready")
                REPORT["retained"]=True
            return
        stage("Colab · 上传本次任务")
        await call("upload","input.zip","sg-input.zip")
        cache = "/content/drive/MyDrive/Stargate-H3/models" if cfg["cache"] else "/content/sg-models"
        stage("Colab · 加载权重并生成视频")
        # No user prompt, filenames or paths in notebook source or CLI arguments.
        code = (
            "import os,sys,subprocess,zipfile,pathlib\n"
            "pack=next(p for p in map(pathlib.Path, ['sg-input.zip','/content/sg-input.zip','/sg-input.zip']) if p.is_file())\n"
            "with zipfile.ZipFile(pack) as z: z.extractall('sg-job')\n"
            f"env=dict(os.environ,SG_MODEL_DIR={cache!r})\n"
            "subprocess.run([sys.executable,'-Iu','worker.py'],cwd='sg-job',check=True,env=env)\n"
            "pathlib.Path('sg-job/result.mp4').replace(pack.with_name('sg-result.mp4'))\n"
            "print('SG_RESULT_OK')\n")
        out = await call("exec","--timeout","0",code=code)
        if "SG_RESULT_OK" not in out:
            raise Failure("Colab 未返回完整视频")
        stage("Colab · 下载成片")
        await call("download","sg-result.mp4","result.mp4")
    finally:
        if REPORT["allocation"] in ("created","reused","unknown"):
            if not REPORT["retained"]:
                await finish(release())
            with contextlib.suppress(Failure):
                final=await account()
                after=final["balance"]
                REPORT["balance_change"]=round(before-after,2)
                stage(f"Colab · 账户余额变化 {before-after:.2f} CU（含其他会话，可能延迟）")
                if not REPORT["released"] and not REPORT["retained"] and final.get("assignments")==0:
                    REPORT["no_active_sessions"]=True
                    stage("Colab · 当前账号活动会话为 0")
                if REPORT["retained"]:
                    stage(f"Colab · 账户当前 {final['hourly']:.2f} CU/h（含其他会话）")
            if not REPORT["retained"] and not REPORT["released"] and not REPORT.get("no_active_sessions"):
                stage("警告 · 未确认释放，请在 Colab 检查 "+name)


def remote_input():
    return base64.b64encode(Path("input.zip").read_bytes()).decode("ascii")


def save(response):
    if "failed" in response:
        row=diagnostic.valid(response.get("diagnostic"))
        if row:
            retain_diagnostic(row,"CUDA")
            raise Failure("CUDA 生成失败 · "+diagnostic.summary(row))
        phase=response["failed"]
        # Legacy provider failures may not include a diagnostic. Never
        # forward arbitrary response text as an exception message.
        if isinstance(phase,str) and phase.startswith("failed ") and phase[7:] in diagnostic.CLASSES:
            label=phase
        elif isinstance(phase,str) and phase in ("GPU check","CUDA setup","CUDA dependencies","image","sampling","decoding"):
            label=phase
        else:label="未知阶段 / unknown stage"
        raise Failure("CUDA 生成失败 · "+label)
    if "bundle" in response:
        Path("result.zip").write_bytes(base64.b64decode(response["bundle"],validate=True))
        return
    Path("result.mp4").write_bytes(base64.b64decode(response["result"],validate=True))


SOURCE_BASE="nvidia/cuda:12.8.1-devel-ubuntu24.04"
SOURCE_TOOLS=("gcc-13","g++-13","cmake","ninja-build","ffmpeg","ca-certificates","python3")

def source_requested(cfg):
    key={"A100":"sm80","H100":"sm90","H200":"sm90"}.get(cfg.get("gpu"))
    return bool(key and (cfg.get("tela") or {}).get(key)=="build")


def pod_task(cfg):
    import runpod
    mounts = {}
    disk=120
    if cfg.get("magi_model"):
        from magi_fetch import manifest
        disk=40+sum(row["size"] for row in manifest(cfg["magi_model"]))//10**9
    if cfg["cache"]:
        mounts["/sg-models"] = runpod.NetworkVolume(CACHE,size=disk)
    app = runpod.App("stargate-video")
    build=dict(image=SOURCE_BASE,min_cuda_version="12.8",system_dependencies=list(SOURCE_TOOLS)) if source_requested(cfg) else {}
    if cfg.get("magi_model"):
        build.update(image=SOURCE_BASE,min_cuda_version="12.8",system_dependencies=[*SOURCE_TOOLS,"git","python3-venv"])
    return app.task(gpu=cfg["gpu"],mounts=mounts,container_disk_gb=120 if cfg["cache"] else disk,**build)(render_packet)


async def runpod_job(cfg):
    task = pod_task(cfg)
    limit = cfg["minutes"]*60
    stage("RunPod · 申请临时 GPU")
    job = await task.spawn.aio(remote_input(),cfg["cache"],limit)
    REPORT["session"] = job.pod_id
    stage("RunPod · "+job.pod_id+" · 加载模型并生成视频")
    # SDK 2.5 TaskJob.wait owns termination on success, failure and cancellation.
    try:
        response = await job.wait.aio(timeout=limit)
    except BaseException:
        await job.cancel.aio()
        REPORT["released"] = True
        raise
    REPORT["released"] = True
    save(response)


def modal_task(cfg):
    import modal
    app = modal.App("stargate-video")
    if source_requested(cfg):
        image=modal.Image.from_registry(SOURCE_BASE,add_python="3.12").apt_install(*SOURCE_TOOLS)
    else:
        image = (modal.Image.debian_slim(python_version="3.12")
                 .apt_install("libglib2.0-0","libgl1","ffmpeg","ca-certificates"))
    if cfg.get("magi_model"):
        image=image.apt_install("git","build-essential")
    elif not cfg.get("tela"):
        image=image.pip_install("torch==2.9.1","torchvision==0.24.1")
    image=image.add_local_python_source("cloud_payload")
    volumes = {}
    if cfg["cache"]:
        volumes["/sg-models"] = modal.Volume.from_name(CACHE,create_if_missing=True)
    gpu = "A100-80GB" if cfg["gpu"]=="A100" else cfg["gpu"]
    fn = app.function(image=image,gpu=gpu,serialized=True,include_source=False,
                      volumes=volumes,max_containers=1,min_containers=0,retries=0,
                      single_use_containers=True,timeout=cfg["minutes"]*60)(render_packet)
    return app,fn


async def modal_job(cfg):
    app,fn = modal_task(cfg)
    stage("Modal · 准备临时应用")
    error = None
    async with app.run.aio():
        call = await fn.spawn.aio(remote_input(),cfg["cache"],cfg["minutes"]*60)
        REPORT["session"] = call.object_id
        stage("Modal · "+call.object_id+" · 加载模型并生成视频")
        try:
            response = await call.get.aio()
        except BaseException as exc:
            await call.cancel.aio(terminate_containers=True)
            error = exc
    REPORT["released"] = True
    if error is not None:
        raise error
    save(response)


def persist_report():
    import tempfile
    path=Path("../cloud-usage.json")
    partial=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",prefix=".usage-",dir=path.parent,delete=False) as file:
            partial=Path(file.name)
            json.dump(REPORT,file,indent=2)
        partial.replace(path)
    except (OSError,ValueError,TypeError):
        with contextlib.suppress(OSError):
            if partial:partial.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            stage("无法保存云端诊断摘要；已收到的安全阶段日志仍保留")

async def dispatch(cfg):
    provider = cfg["provider"]
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    def cancel():
        loop.remove_signal_handler(signal.SIGTERM)
        task.cancel()
    loop.add_signal_handler(signal.SIGTERM,cancel)
    start = time.monotonic()
    REPORT.update(provider=provider,gpu=cfg["gpu"],engine="tela" if cfg.get("tela") else "CUDA")
    if provider in ssh_node.PROVIDERS and cfg.get("comparison"):
        REPORT["comparison"]=cfg["comparison"]
    if provider not in ssh_node.PROVIDERS:REPORT["released"]=False
    stage(provider+" · "+cfg["gpu"]+" · "+str(cfg["minutes"])+" min")
    try:
        if provider in ssh_node.PROVIDERS:
            import deepinfra_ssh
            return await asyncio.wait_for(deepinfra_ssh.render(cfg,stage,worker_event,REPORT,Failure),cfg["minutes"]*60)
        run = {"colab":colab,"runpod":runpod_job,"modal":modal_job}[provider]
        await asyncio.wait_for(run(cfg),cfg["minutes"]*60)
    finally:
        elapsed = time.monotonic()-start
        REPORT["elapsed_sec"] = round(elapsed,2)
        line = f"{provider} · {elapsed:.0f} s"
        if cfg["rate"] and not (provider=="colab" and (REPORT.get("allocation") in ("unavailable","rejected") or
                                                       REPORT.get("gpu")!=cfg["gpu"])):
            unit = "CU" if provider=="colab" else "USD"
            REPORT["estimate"] = round(elapsed*cfg["rate"]/3600,4)
            REPORT["unit"] = unit
            line += f" · 按输入费率估算 {REPORT['estimate']} {unit}"
        stage(line)
        if provider in ssh_node.PROVIDERS:
            REPORT["node_rate_usd_h"]=cfg["rate"]
            if REPORT.get("remote_cleanup")!="confirmed":stage("远端任务清理未确认，请检查节点")
            stage(ssh_node.LABELS[provider]+" · 节点仍在租用，费用按整机租期计算")
        elif provider=="colab" and cfg.get("web"):
            if REPORT.get("allocation")=="web_attached" and not REPORT.get("remote_cleanup"):
                stage("Colab · 任务或文件清理未确认，请在网页检查并终止本次运行时")
            stage("Colab · 网页环境由你管理，可能继续计费，请在网页释放")
        elif provider=="colab" and REPORT.get("gpu")!=cfg["gpu"] and REPORT.get("released"):
            stage("Colab · 备用显卡已释放，费用按平台实际费率计算")
        elif provider=="colab" and REPORT.get("retained"):
            stage("Colab · 已保留 "+REPORT["session"]+" · 空闲可能继续计费，请在计算资源中手动释放")
        elif provider=="colab" and cfg.get("public_project") and REPORT.get("released") is False:
            stage("公共 API 释放未确认，请在计算资源中手动释放并检查 Colab 会话")
        elif provider=="colab" and REPORT.get("allocation")=="checking":
            stage("Colab · 未核实原环境，已保留记录，请在计算资源中检查")
        elif provider=="colab" and REPORT.get("no_active_sessions"):
            if REPORT.get("allocation")=="unknown":
                stage("Colab · 分配未完成，尚未上传素材，复查时账户无活动会话")
            else:stage("Colab · 释放请求未确认，复查时账户无活动会话")
        elif provider=="colab" and REPORT.get("released") is None:
            stage("Colab · 未创建 GPU 会话，无需释放")
        else:stage("已完成释放流程" if REPORT["released"] else "未确认释放，请检查云平台控制台")
        persist_report()


if __name__=="__main__":
    os.chdir(sys.argv[1])
    with open(os.devnull,"w") as quiet, contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
        try:
            asyncio.run(dispatch(json.loads(Path("options.json").read_text())))
        except BaseException as exc:
            if isinstance(exc,Failure):
                reason = str(exc)
            elif isinstance(exc,asyncio.TimeoutError):
                reason = ("Colab 分配 GPU 时达到本次任务时限" if REPORT.get("allocation")=="unknown"
                          else "超过云端任务总时限")
            elif isinstance(exc,asyncio.CancelledError):
                reason = "已取消云端任务"
            else:
                reason = type(exc).__name__+" · 请检查云平台登录、资源配额与任务日志"
            print(reason,file=sys.__stdout__,flush=True)
            sys.exit(1)
