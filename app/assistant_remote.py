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
from urllib.parse import urlsplit

import pipeline as g

KEYS = Path(__file__).resolve().parents[1] / "MacOS" / "StargateAssistantKeys"
DEEPSEEK = "https://api.deepseek.com"
MODELS = ("deepseek-flash", "deepseek-v4-pro")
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
    require(provider in ("local","qwen","lan","deepseek"),"助手设置无效")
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


def exchange(endpoint,key,payload,owner=None):
    path=urlsplit(endpoint).path+("/models" if payload is None else "/chat/completions")
    headers={"Accept":"application/json","Content-Type":"application/json","Connection":"close"}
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
        if response.status!=200:
            reason={401:"API Key 无效或未填写",403:"服务拒绝访问，请检查 API Key 和权限",
                    402:"DeepSeek 余额不足",404:"找不到模型或接口，请核对地址和模型名称",
                    429:"请求过于频繁，请稍后重试",503:"服务正在加载或繁忙，请稍后重试",
                    400:"请求无效，请检查模型、上下文长度和图片支持"}.get(response.status,"远程助手请求失败")
            raise ValueError(reason)
        data=response.read(1048577)
        require(len(data)<=1048576,"助手返回内容过长")
        return json.loads(data)
    except ssl.SSLCertVerificationError:
        raise ValueError("服务器证书不受信任或已过期") from None
    except (TimeoutError,socket.timeout):
        raise ValueError("远程助手响应超时") from None
    except (OSError,http.client.HTTPException):
        raise ValueError("无法连接助手，请检查地址、服务及网络") from None
    except (json.JSONDecodeError,UnicodeError):
        raise ValueError("远程助手返回格式无效") from None
    finally:
        if owner:
            with owner.lock:owner.remote_socket=None
        if conn:conn.close()


def run(config,chat=None,owner=None):
    require(config["provider"] in ("lan","deepseek"),"助手设置无效")
    deep=config["provider"]=="deepseek"
    endpoint=DEEPSEEK if deep else lan_url(config["endpoint"])
    key=credential("read",config)
    require(key or not deep,"请先保存 DeepSeek API Key")
    model=config["deepModel"] if deep else config["model"]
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
        chat=[chat[0],dict(role="user",content=parts[0]["text"])]
    else:
        require(model!="deepseek-v4-pro" or not deep,"DeepSeek Pro 仅支持文字，请改用 Flash")
    payload=dict(model=model,messages=chat,stream=False,max_tokens=1536)
    if deep:payload["thinking"]={"type":"disabled"}
    else:payload["reasoning_effort"]="low"
    data=exchange(endpoint,key,payload,owner)
    try:
        choice=data["choices"][0]
        answer=choice["message"]["content"]
        finish=choice["finish_reason"]
    except (TypeError,KeyError,IndexError):
        raise ValueError("远程助手返回格式无效") from None
    require(finish=="stop","回复未完成，请缩短输入后重试")
    require(isinstance(answer,str) and answer.strip(),"助手没有返回正文")
    return answer.strip()
