"""Discover a user-run loopback chat server. This client owns no model processes."""
import http.client
import json
import re

from assistant_remote import completion, require, MAX_JSON

DEFAULT_PORTS=(8081,8082)
HOST="127.0.0.1"


def port_number(port):
    require(type(port) is int and 1024<=port<=65535,"本地 AI 端口应为 1024–65535")
    return port


def call(port,route,body=None,owner=None):
    # Literal loopback, fixed paths, no redirects, no proxies or credentials.
    require(route in ("/v1/models","/props","/v1/chat/completions"),"无效的本机服务路径")
    conn=http.client.HTTPConnection(HOST,port_number(port),timeout=2 if body else .8)
    try:
        conn.connect()
        if owner:
            with owner.lock:
                require(not owner.cancelled.is_set(),"已停止")
                owner.remote_socket=conn.sock
        if body:conn.sock.settimeout(1800)
        conn.request("POST" if body else "GET",route,
                     json.dumps(body,ensure_ascii=False).encode() if body else None,
                     headers={"Accept":"application/json","Content-Type":"application/json","Connection":"close"})
        response=conn.getresponse()
        require(response.status==200,"本地 AI 返回 HTTP "+str(response.status)+"，请检查服务、模型能力和上下文容量")
        data=response.read(MAX_JSON+1)
        require(len(data)<=MAX_JSON,"本地 AI 回复过长")
        return json.loads(data)
    except (OSError,http.client.HTTPException,UnicodeError,json.JSONDecodeError):
        raise ValueError(f"无法连接本地 AI · {HOST}:{port}，请先手动启动服务") from None
    finally:
        if owner:
            with owner.lock:owner.remote_socket=None
        conn.close()


def discover(port=0):
    require(type(port) is int,"端口无效")
    ports=(port_number(port),) if port else DEFAULT_PORTS
    found=[]
    for number in ports:
        try:listing=call(number,"/v1/models")
        except ValueError as e:
            if port:return dict(ready=False,vision=False,message=str(e))
            continue
        rows=listing.get("data") if isinstance(listing,dict) else None
        if not isinstance(rows,list) or not rows:continue
        ids=[r["id"] for r in rows if isinstance(r,dict) and type(r.get("id")) is str
             and re.fullmatch(r"[^\x00-\x1f\x7f]{1,240}",r["id"])]
        if len(rows)!=1 or len(ids)!=1:
            return dict(ready=False,vision=False,message=f"端口 {number} 未提供唯一模型，请在本机服务中指定当前模型")
        vision=True
        try:
            props=call(number,"/props")
            if isinstance(props,dict) and isinstance(props.get("modalities"),dict):
                vision=props["modalities"].get("vision",True) is not False
        except ValueError:pass
        found.append(dict(ready=True,port=number,model=ids[0],vision=vision))
    if len(found)==1:return found[0]
    return dict(ready=False,vision=False,message="检测到多个本机服务，请指定端口" if found else
                "未连接本地 AI。请手动启动服务，再点检查连接。")


def target(body):
    port=body.get("port",0)
    machine=discover(port)
    require(machine.get("ready"),machine.get("message","请先启动本地 AI"))
    expected=body.get("local_target")
    require(expected is None or expected=={"port":machine["port"],"model":machine["model"]},
            "本地 AI 已切换，请重新检查连接。当前请求未发送。")
    return machine


def run(machine,chat,owner):
    # Verify again before sending any text, especially between long-form stages.
    endpoint=target(dict(port=machine["port"],local_target=dict(port=machine["port"],model=machine["model"])))
    parts=chat[1]["content"]
    if len(parts)==1:chat=[chat[0],dict(role="user",content=parts[0]["text"])]
    else:require(endpoint["vision"],"当前本地 AI 不支持视觉")
    body=dict(model=endpoint["model"],messages=chat,stream=False)
    data=call(endpoint["port"],"/v1/chat/completions",body,owner)
    result=completion(data)
    if result.get("state")=="done":result["model"]=endpoint["model"]
    return result
