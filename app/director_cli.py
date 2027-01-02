"""Text-only subscription clients. No API keys, web sessions or renderer tools."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import tempfile
import time
import pipeline as g
from pipeline import require

CODEX=("codex",)
MODELS={"codex":"gpt-6.3-astra","antigravity":"gemini-4-carbon-high"}
GOOGLE_SETTINGS=json.dumps(dict(modelProvider="",allowNonWorkspaceAccess=False,
    toolPermission="request-review",disableSlashCommands=True,
    permissions={"deny":["read_file(*)","write_file(*)","command(*)","mcp(*)","read_url(*)","execute_url(*)"]}))
def obj(**fields):
    return dict(type="object",properties=fields,required=list(fields),additionalProperties=False)


def schema(kind):
    text={"type":"string"}
    def rows(**fields):return dict(type="array",items=obj(**fields))
    if kind=="synopsis":return obj(summary=text)
    if kind=="series":return obj(title=text,bible=text,episodes=rows(title=text,arc=text))
    if kind=="episode":return obj(scenes=rows(title=text,setting=text,beat=text,handoff=text))
    require(kind in ("auto","shots"),"分镜格式无效")
    fields=dict(title=text,seconds={"type":"number"},action=text,camera=text,sound=text)
    if kind=="auto":
        def choice(*values):return dict(type="string",enum=list(values))
        # Keep the human-readable script out of the video encoder. The app,
        # not the assistant, builds speech delimiters and camera instructions.
        capture=obj(focus=choice("space","action","insert","reaction"),frame=text,cue=text,
                    cast=rows(look=text,appearance=text),light=text,
                    move=choice("hold","push","pull","pan_left","pan_right","truck_left","truck_right",
                                "tilt_up","tilt_down","track","arc","rise","descend","handheld","zoom_in","zoom_out","rack_focus"),
                    pace=choice("slow","normal","fast"),landing=text,response=text,ambience=text,
                    lines=rows(id=text,speaker=text,kind=choice("dialogue","offscreen","voiceover"),
                               language=text,text=text,when=choice("cue","response")))
        fields.update(event=text,place=text,take=text,details=text,performance=text,micro=text,
                      continuityOut=text,link=choice("cut","match"),capture=capture)
    return obj(continuity=text,shots=rows(**fields))


def client(provider):
    require(provider in MODELS,"选择订阅客户端")
    name="codex" if provider in CODEX else "agy"
    paths=[Path.home()/".local/bin"/name,Path("/opt/homebrew/bin")/name,Path("/usr/local/bin")/name]
    if name=="agy":
        paths.append(g.RUNTIME/"director-tools/agy")
    elif name=="codex":paths.append(Path("/Applications/Codex.app/Contents/Resources/codex"))
    for path in paths:
        if path.is_file() and os.access(path,os.X_OK):
            if path==g.RUNTIME/"director-tools/agy":
                verified=subprocess.run(["/usr/bin/codesign","--verify","--strict",
                    '-R=anchor apple generic and certificate leaf[subject.OU] = "EQHXZ8M8AV"',str(path)],
                    capture_output=True,timeout=12)
                require(verified.returncode==0,"项目内的 Google CLI 签名验证失败")
            return str(path)
    raise ValueError("未安装 "+name+" 订阅客户端")


def environment():
    # Both clients must use their own signed-in session, never inherited API keys.
    env={k:os.environ[k] for k in ("HOME","USER","TMPDIR","LANG","LOGNAME") if k in os.environ}
    env.update(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin",NO_COLOR="1")
    return env


def command(provider):
    exe=client(provider)
    if provider in CODEX:return [exe,"-c",'forced_login_method="chatgpt"']
    return [exe,"--no-server","--settings",GOOGLE_SETTINGS]


def verify(provider,base,cwd):
    args=["login","status"] if provider in CODEX else ["login","--status"]
    check=subprocess.run([*base,*args],cwd=cwd,env=environment(),stdin=subprocess.DEVNULL,
                         timeout=25,capture_output=True)
    text=(check.stdout+check.stderr).decode("utf-8","replace")
    proof="Logged in using ChatGPT" if provider in CODEX else "(Google OAuth)"
    require(check.returncode==0 and proof in text,
            "请先用 ChatGPT 账号运行 codex login" if provider in CODEX else "请先用 Google 账号运行 agy login")


def status(provider):
    try:
        with tempfile.TemporaryDirectory(prefix="sg-account-") as folder:
            verify(provider,command(provider),folder)
        return dict(ready=True,model=MODELS[provider])
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        return dict(ready=False,message=str(e) if type(e) is ValueError else "无法确认订阅登录状态")


def _google_error(data):
    # Never forward the client's stderr, which can include user text or account details.
    text=data.lower()
    for keys,reason in (
        ((b"quota",b"rate_limit",b"resource_exhausted",b"rate limit"),"Gemini 订阅额度不足或被限流"),
        ((b"oauth",b"login",b"unauthenticated",b"unauthorized"),"请检查 agy 的 Google 账号登录"),
        ((b"unknown model",b"unsupported model",b"model not found"),"当前 Google 账号没有提供所选模型"),
        ((b"invalid schema",b"json-schema",b"invalid argument"),"Gemini 客户端不接受当前参数或分镜格式"),
        ((b"timed out",b"timeout",b"deadline exceeded"),"Gemini 订阅请求超时"),
        ((b"permission denied",b"permission_denied"),"Gemini 客户端没有完成请求所需的权限"),
    ):
        if any(k in text for k in keys):return ValueError(reason+"，未自动重试。")
    return ValueError("Gemini 客户端未返回有效的最终结果，未自动重试。")


def _google_turn(proc,data,cancelled,*,startup=45,idle=480,total=600):
    """One stream-json turn. Keep stdin open until the terminal result, not process exit."""
    deadline=time.monotonic()+total
    progress=time.monotonic()+startup
    started=False
    pending=bytearray()
    errors=b""
    remaining=memoryview(data)
    try:
        with selectors.DefaultSelector() as handles:
            for pipe in (proc.stdin,proc.stdout,proc.stderr):
                os.set_blocking(pipe.fileno(),False)
                handles.register(pipe,selectors.EVENT_WRITE if pipe is proc.stdin else selectors.EVENT_READ)
            while True:
                require(not cancelled.is_set(),"已停止")
                left=min(deadline,progress)-time.monotonic()
                if left<=0:
                    if errors:raise _google_error(errors)
                    raise ValueError("Gemini 等待分镜超时，未自动重试。" if started else "Gemini 客户端启动超时，未自动重试。")
                for key,_ in handles.select(min(left,0.25)):
                    pipe=key.fileobj
                    try:
                        if pipe is proc.stdin:
                            remaining=remaining[os.write(key.fd,remaining):]
                            if not remaining:handles.unregister(pipe)
                            continue
                        block=os.read(key.fd,65536)
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        handles.unregister(pipe)
                        continue
                    if not block:handles.unregister(pipe)
                    if pipe is proc.stderr:
                        errors=(errors+block)[-8192:]
                    else:
                        pending.extend(block)
                        while pending:
                            newline=pending.find(b"\n")
                            if newline<0 and block:break
                            size=newline+1 if newline>=0 else len(pending)
                            line=bytes(pending[:size])
                            del pending[:size]
                            try:event=json.loads(line)
                            except (ValueError,UnicodeError):continue
                            if type(event) is not dict:continue
                            kind=event.get("event")
                            if kind=="result":
                                require(not cancelled.is_set(),"已停止")
                                return line
                            if kind=="error":raise _google_error(line)
                            if kind in ("init","step_update"):
                                started=True
                                progress=time.monotonic()+idle
                        require(len(pending)<=8*1024**2,"Gemini 单条事件过大，已停止。")
                    if proc.stdout not in handles.get_map() and proc.stderr not in handles.get_map():
                        raise _google_error(errors)
    finally:
        # This process is always launched with --no-server. Never stop a shared CLI.
        proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:proc.wait(timeout=1)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        proc.stdout.close()
        proc.stderr.close()


def read_reply(provider,raw,folder):
    # Read only the final structured reply and counters. No transcript, tool output or private reasoning.
    reply=None
    usage={}
    for line in raw.splitlines():
        try:item=json.loads(line)
        except ValueError:continue
        if type(item) is not dict:continue
        if provider in CODEX and item.get("type")=="turn.completed":
            counts=item.get("usage") or {}
            for k,n in (("input_tokens","prompt_tokens"),("output_tokens","completion_tokens"),("reasoning_output_tokens","reasoning_tokens")):
                if type(counts.get(k)) is int and counts[k]>=0:usage[n]=counts[k]
            if "prompt_tokens" in usage and "completion_tokens" in usage:
                usage["total_tokens"]=usage["prompt_tokens"]+usage["completion_tokens"]
        if provider=="antigravity" and item.get("event")=="result":
            end=item.get("result",item)
            if (not isinstance(end,dict) or end.get("is_error") or end.get("error")
                    or end.get("status","SUCCESS")!="SUCCESS"):
                raise _google_error(line if isinstance(line,bytes) else line.encode())
            obj=end.get("structured_output")
            reply=json.dumps(obj,ensure_ascii=False) if isinstance(obj,dict) else end.get("response")
            u=end.get("usage") or {}
            if type(u) is not dict:u={}
            for old,new in (("input_tokens","prompt_tokens"),("output_tokens","completion_tokens"),
                            ("total_tokens","total_tokens"),("thinking_tokens","reasoning_tokens")):
                if type(u.get(old)) is int and u[old]>=0:usage[new]=u[old]
    if provider in CODEX:
        out=Path(folder)/"answer.json"
        require(out.is_file() and not out.is_symlink() and out.stat().st_size<=2<<20,"未收到 Codex 分镜")
        reply=out.read_text("utf8")
    require(isinstance(reply,str) and len(reply)<=500000,"订阅助手未返回完整的分镜对象")
    try:obj=json.loads(reply)
    except ValueError:raise ValueError("订阅助手回复格式无效") from None
    require(type(obj) is dict,"订阅助手分镜不是完整对象")
    return dict(state="done",text=reply,usage=usage,model=MODELS[provider])


def google_deadline(task,kind):
    # Waiting on an existing request consumes no additional requests. Long
    # scene breakdowns can produce no visible delta until the whole JSON is ready.
    return 1800 if len(task)>7000 or kind in ("series","episode","auto") else 900


def run(provider,chat,kind,owner):
    with tempfile.TemporaryDirectory(prefix="sg-director-") as folder:
        base=command(provider)
        verify(provider,base,folder)
        task=chat[0]["content"]+"\nReturn only JSON. Do not use any tools or read files.\n"+chat[1]["content"][0]["text"]
        spec=Path(folder)/"shape.json"
        spec.write_text(json.dumps(schema(kind)),"utf8")
        if provider in CODEX:
            args=[*base,"exec","--ignore-user-config","--ephemeral","--skip-git-repo-check",
                  "--sandbox","read-only","-c",'approval_policy="never"',"-c",'web_search="disabled"',
                  "-c",'model_reasoning_effort="max"',"-c",'model_provider="openai"',
                  "--disable","apps","--disable","hooks","--disable","multi_agent","--disable","shell_tool",
                  "--model",MODELS[provider],"--output-schema",str(spec),
                  "--output-last-message",str(Path(folder)/"answer.json"),"--json","-"]
            data=task.encode()
        else:
            deadline=google_deadline(task,kind)
            args=[*base,"--sandbox","--disable-slash-commands","--model",MODELS[provider],
                  "--effort","high","--print-timeout",f"{deadline}s","--input-format","stream-json","--output-format","stream-json","--json-schema",str(spec)]
            data=(json.dumps(dict(event="user",message=dict(content=task)))+"\n").encode()
        with owner.lock:
            require(not owner.cancelled.is_set(),"已停止")
            proc=owner.child=subprocess.Popen(args,cwd=folder,env=environment(),stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE,stderr=subprocess.PIPE if provider=="antigravity" else subprocess.DEVNULL)
        if provider=="antigravity":
            return read_reply(provider,_google_turn(proc,data,owner.cancelled,idle=deadline+15,total=deadline+60),folder)
        try:raw,_=proc.communicate(data,timeout=600)
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
        if proc.returncode:
            message=raw.lower()
            for key,why in [(b"unsupported model","当前账号不支持所选模型"),(b"not supported","当前配置或账号不支持该模型"),
                            (b"schema","服务不接受当前分镜格式"),(b"rate_limit","本次订阅额度已用完"),(b"not found","找不到所选模型或客户端组件"),
                            (b"quota","客户端可用额度不足"),(b"login","订阅登录已失效"),(b"error sending request","无法连接订阅服务"),
                            (b"stream disconnected","订阅连接已断开"),(b"unauthorized","未获得模型访问权限")]:
                if key in message:raise ValueError(why+"，未切换 API 或重试。")
            raise ValueError("订阅客户端没有完成请求。请检查模型可用性、登录和额度，未切换 API 或重试。")
        return read_reply(provider,raw,folder)


def project_choice(provider=None):
    # A preference is never authorization to use a subscription. Keep it
    # separate from the prompt assistant, video compute and any credentials.
    valid=(*MODELS,"local")
    path=g.RUNTIME/"director-provider.json"
    if provider is None:
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_size<1024:
                value=json.loads(path.read_text(encoding="utf8"))
                if value in valid:return value
        except (OSError,ValueError):pass
        return "local"
    require(provider in valid,"导演服务不可用")
    require(not path.is_symlink(),"导演设置文件无效")
    with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf8",delete=False) as f:
        json.dump(provider,f)
    try:os.replace(f.name,path)
    finally:Path(f.name).unlink(missing_ok=True)
    return provider
