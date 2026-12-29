"""Isolated, non-retrying DeepInfra client. Only this process reads the API key."""
import base64
import getpass
import http.client
import json
import math
import os
from pathlib import Path
import ssl
import sys
import time
import urllib.parse

SERVICE="local.pih3.Stargate.DeepInfra"
ACCOUNT="api-key"
HOST="api.deepinfra.com"
MODELS={"Wan-AI/Wan3.0-Video","Qwen/Qwen-Image-3.0-Pro","Lightricks/LTX-Upscale"}


class APIError(Exception):
    pass


def request(key,model=None,body=None,timeout=30):
    if model is not None and model not in MODELS:raise APIError("Unsupported model")
    target="/v1/me" if model is None else "/v1/inference/"+model
    conn=http.client.HTTPSConnection(HOST,timeout=timeout,context=ssl.create_default_context())
    try:
        headers={"Authorization":"Bearer "+key,"Accept":"application/json","Content-Type":"application/json"}
        conn.request("GET" if model is None else "POST",target,
                     None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers)
        reply=conn.getresponse()
        if reply.status!=200:
            detail={401:"API Key 无效",403:"无访问权限",402:"余额不足",422:"模型参数或素材不符合要求",429:"达到限额"}.get(reply.status,"请求失败")
            raise APIError(f"DeepInfra HTTP {reply.status} · {detail}")
        return json.loads(reply.read(192*1024**2))
    finally:conn.close()


def write_output(url,dest):
    if url.startswith("data:"):
        kind,raw=url.split(",",1)
        if not kind.startswith(("data:image/","data:video/")) or not kind.endswith(";base64"):
            raise APIError("输出格式无效")
        dest.write_bytes(base64.b64decode(raw,validate=True))
        return
    # Do not attach the API authorization header to a signed result URL.
    for _ in range(4):
        if url.startswith("/") and not url.startswith("//"):url="https://"+HOST+url
        u=urllib.parse.urlsplit(url)
        name=u.hostname or ""
        suffixes=("deepinfra.com","deepinfra.net","deepinfra.ai","aliyuncs.com","amazonaws.com","cloudfront.net","storage.googleapis.com","r2.cloudflarestorage.com")
        if u.scheme!="https" or u.port not in (None,443) or u.username or not any(
                name==s or name.endswith("."+s) for s in suffixes):raise APIError("未识别的结果下载地址，已停止")
        conn=http.client.HTTPSConnection(name,timeout=120)
        try:
            conn.request("GET",u.path+("?"+u.query if u.query else ""))
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                url=urllib.parse.urljoin(url,res.getheader("Location",""))
                continue
            if res.status!=200:raise APIError("结果下载失败，请检查 DeepInfra 任务记录")
            with dest.open("xb") as f:
                while block:=res.read(1<<20):
                    f.write(block)
                    if f.tell()>1024**3:raise APIError("返回文件超出 1 GiB")
            return
        finally:conn.close()
    raise APIError("结果下载重定向次数过多")


def run(key):
    job=json.loads(Path("api.json").read_text())
    body=job["body"]
    def uri(name):
        p=Path(name)
        if p.name!=name:raise APIError("素材名称无效")
        mime={".png":"image/png",".mp4":"video/mp4",".wav":"audio/wav"}[p.suffix]
        return f"data:{mime};base64,"+base64.b64encode(p.read_bytes()).decode()
    if job["kind"]=="image":
        if job["media"]:body["image_urls"]=[uri(name) for _,name in job["media"]]
    elif job["kind"]=="scale":body["video"]=uri(job["media"][0][1])
    elif job["media"]:body["media"]=[dict(type=k,url=uri(name)) for k,name in job["media"]]
    print("STAGE DeepInfra · "+job["model"],flush=True)
    before=time.monotonic()
    data=request(key,job["model"],body,timeout=job["timeout"])
    status=data.get("inference_status") or {}
    if status.get("status","succeeded")!="succeeded":raise APIError("DeepInfra 未返回成功状态，请查看平台记录")
    report=dict(provider="deepinfra",model=job["model"],elapsed_sec=round(time.monotonic()-before,2))
    cost=status.get("cost")
    if type(cost) in (int,float) and math.isfinite(cost):
        report["cost_usd"]=cost
        print(f"STAGE DeepInfra · 平台估算 {cost:.5f} USD",flush=True)
    Path("../cloud-usage.json").write_text(json.dumps(report))
    flags=data.get("nsfw_content_detected")
    if flags is True or (isinstance(flags,list) and any(flags)):raise APIError("平台未提供可用图片")
    print("STAGE DeepInfra · 下载结果",flush=True)
    url=data["images"][0] if job["kind"]=="image" else data["video_url"]
    write_output(url,Path("response.bin"))


def main():
    from keyring.backends.macOS import Keyring
    keychain=Keyring()
    op=sys.argv[1]
    if op=="configure":
        if not sys.stdin.isatty():raise APIError("请在终端输入密钥")
        key=getpass.getpass("DeepInfra API Key（输入时不显示，回车保存到 macOS 钥匙串）: ").strip()
        if not (key.isascii() and key.isprintable() and 8<=len(key)<=1024 and " " not in key):
            raise APIError("API Key 格式无效")
        keychain.set_password(SERVICE,ACCOUNT,key)
        print("已保存。回到 Stargate 点击验证连接。")
        return
    if op=="forget":
        if input("输入 REMOVE 删除 Stargate 的本机 DeepInfra 密钥：")=="REMOVE":
            keychain.delete_password(SERVICE,ACCOUNT)
        return
    key=keychain.get_password(SERVICE,ACCOUNT)
    if not key:raise APIError("请先在计算资源里设置 DeepInfra API Key")
    if op=="check":
        request(key)
        print("CONNECTED")
    elif op=="run":
        os.chdir(sys.argv[2])
        run(key)
    else:raise APIError("未知操作")


if __name__=="__main__":
    try:main()
    except APIError as e:print("ERROR "+str(e));sys.exit(1)
    except Exception as exc:
        print("ERROR DeepInfra · "+type(exc).__name__+"，请核对登录、网络和平台记录。不会自动重试。")
        sys.exit(1)
