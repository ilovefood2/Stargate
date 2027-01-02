"""Explicit, isolated OpenAI-compatible endpoints for the Stargate prompt editor."""
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

import pipeline as g

KEYS = Path(__file__).resolve().parents[1] / "MacOS" / "StargateAssistantKeys"
DEEPSEEK = "https://api.deepseek.com"
MODELS = ("deepseek-flash", "deepseek-v4-pro")
# Provider supports up to 393216 output tokens; bound this app's manual
# requests to limit response memory and unexpected spend. Off by default.
DEEP_BUDGETS=(4096,8192,16384,32768)
DEEP_DEFAULT=8192
DEEP_EFFORTS=("none","low","high")
MAX_JSON=4*1024*1024
MAX_STREAM=32*1024*1024
MAX_EVENT=1024*1024
MAX_VISIBLE=200_000
FINISH=("stop","length","content_filter","tool_calls","insufficient_system_resource","aborted")
TRANSPORT=("timeout","disconnect","invalid_response","response_limit")
ALLOWED = tuple(ipaddress.ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
DEFAULTS = dict(provider="local", endpoint="", model="", deepModel=MODELS[0])
CONFIG = g.RUNTIME/"assistant-settings.json"


def require(valid, message):
    if not valid:
        raise ValueError(message)


def lan_url(raw):
    # Connect directly to literal private addresses. No DNS, system proxies, or redirects.
    error="请输入局域网 IPv4 地址和端口，支持 HTTPS 和 HTTP，路径可选 /v1"
    require(isinstance(raw,str) and len(raw)<120 and not re.search(r"[\s?#@\\]",raw),error)
    try:
        url=urlsplit(raw if "://" in raw else "http://"+raw)
        ip=ipaddress.IPv4Address(url.hostname)
        port=url.port if url.port is not None else 8082
    except (ValueError,TypeError):
        raise ValueError(error) from None
    require(url.scheme in ("https","http") and any(ip in net for net in ALLOWED) and
            1<=port<=65535 and not url.netloc.endswith(":") and url.path in ("","/","/v1","/v1/"),error)
    return f"{url.scheme}://{ip}:{port}/v1"


def account(settings):
    if settings["provider"]=="deepseek":
        return "deepseek"
    require(settings["provider"]=="lan" and settings["endpoint"],"请填写局域网地址")
    return "lan:"+lan_url(settings["endpoint"])


def credential(action,settings,key=""):
    require(isinstance(key,str) and (not key or re.fullmatch(r"[!-~]{1,1024}",key)),"API Key 格式无效")
    request=dict(action=action,account=account(settings),key=key)
    try:
        p=subprocess.run([KEYS],input=json.dumps(request).encode(),capture_output=True,timeout=45)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError("请检查 macOS 钥匙串访问权限") from None
    if p.returncode==3 and action in ("has","read"):
        return False if action=="has" else ""
    require(p.returncode==0,"请检查 macOS 钥匙串访问权限")
    return p.stdout.decode("ascii") if action=="read" else True


def parse(raw):
    require(isinstance(raw,dict),"助手设置无效")
    provider=raw.get("provider","local")
    if provider=="qwen":provider="local"  # migrate the old local choice without starting an engine
    require(provider in ("local","lan","deepseek"),"助手设置无效")
    endpoint=raw.get("endpoint","")
    model=raw.get("model","")
    deep=raw.get("deepModel",MODELS[0])
    require(isinstance(model,str) and re.fullmatch(r"[A-Za-z0-9_+./:@-]{0,160}",model) and deep in MODELS,
            "模型名称无效")
    return dict(provider=provider,endpoint=lan_url(endpoint) if endpoint or provider=="lan" else "",
                model=model,deepModel=deep)


def settings():
    try:
        if not CONFIG.is_symlink() and CONFIG.stat().st_size<4096:
            return parse(json.loads(CONFIG.read_text("utf8")))
    except (OSError,ValueError):
        pass
    return DEFAULTS.copy()


def save(body):
    config=parse(body)
    key=body.get("key","")
    require(isinstance(key,str),"API Key 格式无效")
    if key:
        credential("save",config,key)
    CONFIG.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=CONFIG.parent,delete=False) as f:
        json.dump(config,f)
    try:
        os.replace(f.name,CONFIG)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return config


def certificate(endpoint):
    url=urlsplit(lan_url(endpoint))
    return CONFIG.parent/f"glimmer-{url.hostname}-{url.port}.crt"


def connection(endpoint):
    url=urlsplit(endpoint)
    if url.scheme=="https":
        cert=None if endpoint==DEEPSEEK else certificate(endpoint)
        # A private server certificate is trusted only for this exact IP and port.
        if cert and not cert.is_symlink() and cert.is_file():
            context=ssl.create_default_context(cafile=str(cert))
            if hasattr(ssl,"VERIFY_X509_PARTIAL_CHAIN"):
                context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        else:
            context=ssl.create_default_context()
            if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
                context.load_verify_locations("/etc/ssl/cert.pem")
        return http.client.HTTPSConnection(url.hostname,url.port,context=context,timeout=12)
    return http.client.HTTPConnection(url.hostname,url.port,timeout=12)


class RequestError(ValueError):
    """Only stable, user-safe codes/messages, never provider raw text or keys."""
    def __init__(self,code,message,retryable=False):
        super().__init__(message)
        self.code=code
        self.retryable=retryable


def output_options(body=None):
    body=body or {}
    budget=body.get("deep_max_tokens",DEEP_DEFAULT)
    effort=body.get("deep_reasoning","none")
    require(type(budget) is int and budget in DEEP_BUDGETS and effort in DEEP_EFFORTS,
            "DeepSeek 输出设置无效")
    return dict(deep_max_tokens=budget,deep_reasoning=effort)


def usage_stats(raw):
    if type(raw) is not dict:return {}
    out={k:raw[k] for k in ("prompt_tokens","completion_tokens","total_tokens","prompt_cache_hit_tokens","prompt_cache_miss_tokens")
         if type(raw.get(k)) is int and 0<=raw[k]<=10_000_000}
    details=raw.get("completion_tokens_details")
    if type(details) is dict and type(details.get("reasoning_tokens")) is int and 0<=details["reasoning_tokens"]<=10_000_000:
        out["reasoning_tokens"]=details["reasoning_tokens"]
    return out


def http_error(response):
    code=response.status
    if code in (400,413,422):
        # Only use well-known context-limit indicators; do not forward the
        # provider's raw error body, which can echo private prompt or metadata.
        try:
            body=json.loads(response.read(16384))
            err=body.get("error",{}) if type(body) is dict else {}
            tag=str(err.get("code", "")).lower() if type(err) is dict else ""
            message=str(err.get("message","")).lower() if type(err) is dict else ""
            context=(tag in ("context_length_exceeded","context_window_exceeded","max_context_length_exceeded")
                     or any(x in message for x in ("maximum context length","context length exceeded","context window exceeded",
                                                    "exceeds the maximum context","max context length","context_length_exceeded")))
        except (ValueError,TypeError,AttributeError,OSError,http.client.HTTPException):
            context=False
        if context or code==413:
            return RequestError("context","输入和输出预算超出服务可接受的长度，请减少文字或附件，或降低输出上限")
        return RequestError("bad_request","请求无效，请检查模型、输入格式和图片支持")
    messages={401:("auth","API Key 无效或未填写",False),403:("auth","服务拒绝访问，请检查 API Key 和权限",False),
              402:("balance","DeepSeek 余额不足",False),404:("model","找不到模型或接口，请核对地址和模型名称",False),
              429:("rate_limit","请求过于频繁，请稍后重试",True),
              503:("server","服务正在加载或繁忙，请稍后重试",True)}
    if code in messages:return RequestError(*messages[code])
    if code in (500,502,504):return RequestError("server","远程服务暂时出错，请稍后重试",True)
    return RequestError("request","远程助手请求失败")


def stream_response(response,owner=None):
    """Parse OpenAI-style SSE, bounded, collecting visible content only.

    The final usage chunk has an empty choices array. Keep the text if the
    network or stream terminates early; never present partial text as final.
    """
    chunks=[];size=length=0;usage={};finish=None;pending=[];pending_size=0;done=False;problem=None
    started=last_update=time.monotonic()
    def event(lines):
        nonlocal finish,usage,done,length,last_update
        data="\n".join(lines)
        if data=="[DONE]":done=True;return
        obj=json.loads(data)
        if type(obj) is not dict:raise ValueError("chunk")
        if obj.get("error"):raise ValueError("chunk error")
        usage.update(usage_stats(obj.get("usage")))
        choices=obj.get("choices",[])
        if type(choices) is not list:raise ValueError("choices")
        for choice in choices:
            if type(choice) is not dict:raise ValueError("choice")
            if choice.get("index",0)!=0:continue
            delta=choice.get("delta") or {}
            if type(delta) is not dict:raise ValueError("delta")
            content=delta.get("content")
            if content is not None:
                if type(content) is not str:raise ValueError("content")
                if length+len(content)>MAX_VISIBLE:
                    chunks.append(content[:MAX_VISIBLE-length]);length=MAX_VISIBLE
                    raise OverflowError()
                chunks.append(content);length+=len(content)
            # reasoning_content and tool arguments are never collected or
            # published. Only the provider's visible answer is returned.
            reason=choice.get("finish_reason")
            if reason is not None:finish=reason if isinstance(reason,str) and reason in FINISH else "other"
        now=time.monotonic()
        if owner and chunks and now-last_update>=.5:
            owner.publish_partial("".join(chunks))
            last_update=now
    try:
        while not done:
            if time.monotonic()-started>900:raise TimeoutError()
            raw=response.readline(MAX_EVENT+1)
            if not raw:
                # [DONE] is required for a confirmed complete stream. A
                # truncated final line is never parsed as a successful reply.
                if pending==["[DONE]"]:
                    event(pending)
                else:
                    problem="disconnect"
                break
            size+=len(raw)
            if len(raw)>MAX_EVENT or size>MAX_STREAM:raise OverflowError()
            line=raw.decode("utf-8").rstrip("\r\n")
            if not line:
                if pending:event(pending);pending=[];pending_size=0
            elif line.startswith("data:"):
                value=line[5:].lstrip(" ");pending.append(value);pending_size+=len(raw)
                if pending_size>MAX_EVENT:raise OverflowError()
            elif line.startswith(":"):
                continue
    except OverflowError:problem="response_limit"
    except (TimeoutError,socket.timeout):problem="timeout"
    except (OSError,http.client.HTTPException):problem="disconnect"
    except (ValueError,UnicodeError,TypeError,KeyError):problem="invalid_response"
    if done and finish is None:problem="invalid_response"
    return dict(choices=[dict(message=dict(content="".join(chunks)),finish_reason=finish)],
                usage=usage,transport_error=problem)


def completion(data):
    try:
        choice=data["choices"][0]
        answer=choice["message"]["content"]
        finish=choice.get("finish_reason")
    except (TypeError,KeyError,IndexError,AttributeError):
        raise RequestError("invalid_response","远程助手返回格式无效",True) from None
    if not isinstance(answer,str):answer=""
    over_limit=len(answer)>MAX_VISIBLE
    answer=answer[:MAX_VISIBLE].strip()
    usage=usage_stats(data.get("usage"))
    # stream_response uses a normalized reasoning token count; retain it.
    if type(data.get("usage")) is dict and type(data["usage"].get("reasoning_tokens")) is int and 0<=data["usage"]["reasoning_tokens"]<=10_000_000:
        usage["reasoning_tokens"]=data["usage"]["reasoning_tokens"]
    reason=finish if isinstance(finish,str) and finish in FINISH else "other"
    transport=data.get("transport_error")
    if transport not in TRANSPORT:transport=None
    if over_limit:transport="response_limit"
    if reason=="stop" and answer and not transport:
        return dict(state="done",text=answer,finish_reason="stop",usage=usage,retryable=False)
    # Content filtering and unrequested tools are not resumable; do not
    # reconstruct hidden content or execute model-proposed actions.
    errors={
        "length":"回复达到输出上限或上下文限制，已保留收到的正文。可提高输出预算、缩短输入或手动继续",
        "content_filter":"服务因内容审核停止，未执行任何额外请求",
        "insufficient_system_resource":"服务系统资源不足，回复未完成，可稍后手动重试",
        "aborted":"服务中断了生成，回复未完成",
        "tool_calls":"服务返回了未请求的工具调用，未执行",
        "stop":"助手没有返回正文",
        "other":"服务未确认完成回复，请检查模型或手动重试",
        "timeout":"等待远程回复超时，已保留收到的正文",
        "disconnect":"远程连接中断，已保留收到的正文",
        "invalid_response":"远程助手返回格式不完整，已保留收到的正文",
        "response_limit":"达到本机回复大小保护上限，已保留收到的正文"
    }
    code=reason if reason in ("content_filter","tool_calls") else transport or reason
    retryable=code in ("length","insufficient_system_resource","aborted","timeout","disconnect","invalid_response","other")
    return dict(state="partial" if answer else "error",text=answer,finish_reason=code,
                usage=usage,error=errors[code],retryable=retryable)


def exchange(endpoint,key,payload,owner=None):
    path=urlsplit(endpoint).path+("/models" if payload is None else "/chat/completions")
    streaming=bool(payload and payload.get("stream"))
    headers={"Accept":"text/event-stream" if streaming else "application/json","Content-Type":"application/json","Connection":"close"}
    if key:headers["Authorization"]="Bearer "+key
    conn=None
    try:
        conn=connection(endpoint)
        conn.connect()
        if owner:
            with owner.lock:
                require(not owner.cancelled.is_set(),"已停止")
                owner.remote_socket=conn.sock
        conn.sock.settimeout(15 if payload is None else 180 if endpoint==DEEPSEEK else 1200)
        conn.request("GET" if payload is None else "POST",path,
                     None if payload is None else json.dumps(payload,ensure_ascii=False).encode(),headers)
        response=conn.getresponse()
        if response.status!=200:raise http_error(response)
        if streaming:
            content_type=response.getheader("Content-Type","") or ""
            if "application/json" not in content_type.lower():
                return stream_response(response,owner)
        data=response.read(MAX_JSON+1)
        require(len(data)<=MAX_JSON,"助手返回内容过长")
        return json.loads(data)
    except ssl.SSLCertVerificationError:
        raise RequestError("certificate","服务器证书不受信任或已过期") from None
    except (TimeoutError,socket.timeout):
        raise RequestError("timeout","远程助手响应超时",True) from None
    except (OSError,http.client.HTTPException):
        raise RequestError("disconnect","无法连接助手，请检查地址、服务及网络",True) from None
    except (json.JSONDecodeError,UnicodeError):
        raise RequestError("invalid_response","远程助手返回格式无效",True) from None
    finally:
        if owner:
            with owner.lock:owner.remote_socket=None
        if conn:conn.close()


def run(config,chat=None,owner=None,options=None,details=False):
    require(config["provider"] in ("lan","deepseek"),"助手设置无效")
    deep=config["provider"]=="deepseek"
    endpoint=DEEPSEEK if deep else lan_url(config["endpoint"])
    model=config["deepModel"] if deep else config["model"]
    # Defense in depth: never read a credential or contact the API for
    # a vision request that the exact selected Pro model cannot process.
    if deep and model=="deepseek-v4-pro" and chat is not None:
        require(not any(p.get("type")=="image_url" for p in chat[1]["content"]),
                "DeepSeek Pro 仅支持文字，请改用 Flash")
    key=credential("read",config)
    require(key or not deep,"请先保存 DeepSeek API Key")
    if chat is None or not model:
        data=exchange(endpoint,key,None,owner)
        require(isinstance(data,dict) and isinstance(data.get("data"),list),"远程助手返回格式无效")
        ids=[m["id"] for m in data["data"] if isinstance(m,dict) and isinstance(m.get("id"),str)
             and re.fullmatch(r"[A-Za-z0-9_+./:@-]{1,160}",m["id"])]
        require(ids,"服务器没有可用模型")
        require(model or len(ids)==1,"服务器有多个模型，请填写模型名称")
        model=model or ids[0]
        require(model in ids,"服务器未提供所选模型")
        if chat is None:return model
    parts=chat[1]["content"]
    if len(parts)==1:
        chat=[chat[0],dict(role="user",content=parts[0]["text"]),*chat[2:]]
    else:
        require(model!="deepseek-v4-pro" or not deep,"DeepSeek Pro 仅支持文字，请改用 Flash")
    if deep:
        opt=output_options(options)
        effort=opt["deep_reasoning"]
        payload=dict(model=model,messages=chat,stream=True,max_tokens=opt["deep_max_tokens"],
                     stream_options={"include_usage":True},thinking={"type":"disabled" if effort=="none" else "enabled"})
        if effort!="none":payload["reasoning_effort"]=effort
    else:
        # The LAN server's negotiated model and previous context/output
        # assumptions are unchanged, but it also gets honest finish reasons.
        payload=dict(model=model,messages=chat,stream=False,max_tokens=1536,reasoning_effort="low")
    data=exchange(endpoint,key,payload,owner)
    result=completion(data)
    if details:return result
    if result["state"]!="done":raise RequestError(result["finish_reason"],result["error"],result["retryable"])
    return result["text"]
