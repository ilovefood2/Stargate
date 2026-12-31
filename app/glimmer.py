"""Prompt assistant. Local inference stays isolated from explicitly chosen services."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import assistant_remote as remote

ROOT = Path(os.getenv("STARGATE_GLIMMER_DIR", "/Volumes/Data/models/Muse-Glimmer-1.5-30B-Uncensored-GGUF"))
MODEL = "Muse-Glimmer-1.5-30B-Uncensored-Q4_K_M.gguf"
VISION = "mmproj-Muse-Glimmer-1.5-30B-Uncensored-F16.gguf"
BIN = "llama-b13815"
# Pin the server and its @rpath libraries because the removable volume can change.
FILES = ["llama-server", "libllama-server-impl.dylib"] + [
    "lib" + name + ".1.dylib" for name in ("ggml-base", "ggml-blas", "ggml-cpu", "ggml-metal",
                                             "ggml-rpc", "ggml", "llama-common", "llama", "mtmd")]
BUILD = "81564490e567beedf02d18463ee26d92f874a1cad8fe607d2a7b29832e2083b1"
MODES = {
    "video": "Write a concise video prompt. Use natural real-time movement unless asked otherwise. "
             "For each shot describe the opening composition, one motivated camera move or hold, and the final frame.",
    "swap": "Refine the character replacement instructions. Preserve source timing, gestures and camera motion.",
    "image": "Write a concise still image or image-edit prompt. Specify composition, light and details to preserve.",
    "sheet": "Write a consistent character description for a four-view sheet. Describe face, hair, proportions, clothes, shoes and accessories. Omit layout instructions.",
    "ask": "Answer the user's question directly and concisely.",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def available(name, size):
    try:
        path = ROOT / name
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


def runtime():
    folder = ROOT / BIN
    hashes = hashlib.sha256()
    for name in FILES:
        path = folder / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size < 16 << 20,
                "Glimmer 运行文件不完整")
        hashes.update(hashlib.sha256(path.read_bytes()).digest())
    require(hashes.hexdigest() == BUILD, "Glimmer 运行文件校验失败")
    return str(folder / "llama-server")


def messages(body):
    mode, text, image = (body.get(key, "") for key in ("mode", "text", "image"))
    require(isinstance(mode, str) and mode in MODES and isinstance(text, str) and
            len(text) <= 8000 and "\0" not in text and isinstance(image, str) and (text.strip() or image),
            "请输入问题、提示词或选择一张参考图")
    system = MODES[mode] + " Use the language of the user's text unless they request another language."
    if not text.strip():
        system += " Respond in English." if body.get("en") else " Respond in simplified Chinese."
    if mode != "ask":
        system += (" Return only the finished prompt, without commentary, headings or Markdown. "
                   "Preserve requested details, exact dialogue, existing media tags and all || segment boundaries. "
                   "Do not invent media tags.")
    parts = []
    if image:
        prefix = "data:image/jpeg;base64,"
        require(image.startswith(prefix) and len(image) <= 2500000, "参考图格式无效")
        try:
            data = base64.b64decode(image[len(prefix):], validate=True)
        except ValueError:
            raise ValueError("参考图格式无效") from None
        require(data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"), "参考图格式无效")
        parts.append(dict(type="image_url", image_url=dict(url=image)))
    parts.append(dict(type="text", text=text.strip() or "Describe this reference."))
    return [dict(role="system", content=system), dict(role="user", content=parts)]


class LocalConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def request(path, payload=None):
    conn = LocalConnection(path, 240 if payload else 2)
    try:
        if payload:
            conn.request("POST", "/v1/chat/completions", json.dumps(payload).encode(),
                         {"Content-Type": "application/json"})
        else:
            conn.request("GET", "/health")
        response = conn.getresponse()
        if not payload:
            return response.status == 200
        require(response.status == 200, "Glimmer 请求失败，请缩短输入后重试")
        choice = json.loads(response.read(256 * 1024))["choices"][0]
        require(choice.get("finish_reason") == "stop", "Glimmer 回复未完成，请缩短输入后重试")
        answer = choice["message"].get("content")
        require(isinstance(answer, str) and answer.strip(), "Glimmer 没有返回正文")
        return answer.strip()
    finally:
        conn.close()


class Assistant:
    def __init__(self):
        self.lock = threading.RLock()
        self.job = {}
        self.child = None
        self.thread = None
        self.cancelled = threading.Event()
        self.remote_socket = None

    def busy(self):
        with self.lock:
            return self.job.get("state") in ("loading", "writing", "stopping")

    def local_busy(self):
        with self.lock:
            return self.busy() and self.job.get("provider","local")=="local"

    def stop(self):
        with self.lock:
            if self.busy():
                self.cancelled.set()
                self.job["state"] = "stopping"
                if self.child and self.child.poll() is None:
                    self.child.kill()
                if self.remote_socket is not None:
                    try:
                        self.remote_socket.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

    def settings(self, body):
        # Called outside the render queue lock. Never send the key to the WebView.
        action=body.get("action")
        config=remote.settings()
        if action=="save":
            config=remote.save(body)
        elif action=="forget":
            require(config["provider"]!="local" and remote.parse(body)==config,"请先保存连接设置")
            remote.credential("forget",config)
        elif action=="test":
            require(config["provider"]!="local" and remote.parse(body)==config,"请先保存连接设置")
            return dict(connected=True,model=remote.run(config))
        else:
            require(action=="settings","助手设置无效")
        # Availability belongs to an account, independent of the selected model.
        # A locked or inaccessible inactive account must not disable the others.
        keys = {}
        for provider in ("deepseek", "lan"):
            if provider == "lan" and not config["endpoint"]:
                continue
            try:
                keys[provider] = remote.credential("has", dict(config, provider=provider))
            except ValueError:
                keys[provider] = None
        return dict(config,hasKey=bool(keys.get(config["provider"])),keys=keys)

    def handle(self, body, occupied):
        with self.lock:
            action = body.get("action")
            if action == "check":
                return dict(ready=available(MODEL, 16935316192) and (ROOT/BIN/"llama-server").is_file(),
                            vision=available(VISION, 3849174048), busy=self.busy())
            if action == "start":
                provider=body.get("provider","local")
                require(not self.busy() and (provider!="local" or not occupied), "请等待当前本机任务完成")
                chat = messages(body)
                vision = bool(body.get("image"))
                if provider=="local":
                    require(available(MODEL, 16935316192) and (not vision or available(VISION, 3849174048)),
                            "请连接 Data 磁盘并检查 Glimmer 模型")
                    target,args=self.run,(chat,vision)
                else:
                    config=remote.parse(body)
                    require(config==remote.settings(),"请先保存连接设置")
                    require(not (vision and provider=="deepseek" and config["deepModel"]=="deepseek-v4-pro"),
                            "DeepSeek Pro 仅支持文字，请改用 Flash")
                    target,args=self.remote_run,(config,chat)
                self.job = dict(id=secrets.token_hex(12), state="loading",provider=provider)
                self.cancelled.clear()
                self.thread = threading.Thread(target=target, args=args, daemon=True)
                self.thread.start()
            else:
                require(action in ("status", "stop") and self.job and body.get("id") == self.job["id"],
                        "Glimmer 请求已过期")
                if action == "stop":
                    self.stop()
            return dict(self.job)

    def remote_run(self,config,chat):
        result=dict(state="error",error="远程助手请求失败")
        try:
            with self.lock:
                if self.cancelled.is_set():return
                self.job["state"]="writing"
            result=dict(state="done",text=remote.run(config,chat,self))
        except ValueError as exc:
            if type(exc) is ValueError:result["error"]=str(exc)
        finally:
            with self.lock:
                self.job.update(dict(state="stopped") if self.cancelled.is_set() else result)

    def generate(self, path, chat, vision):
        args = [runtime(), "--offline", "--no-ui", "--host", path, "--model", str(ROOT/MODEL),
                "--alias", "glimmer", "--jinja", "--reasoning-effort", "low", "--ctx-size", "16384",
                "--parallel", "1", "--flash-attn", "on", "--gpu-layers", "all", "--cache-ram", "0"]
        args += ["--mmproj", str(ROOT/VISION), "--image-max-tokens", "2048"] if vision else ["--no-mmproj"]
        env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG", "USER") if k in os.environ}
        with self.lock:
            if self.cancelled.is_set():
                return
            self.child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, env=env, cwd=Path(path).parent)
        start = time.monotonic()
        while not self.cancelled.is_set():
            require(self.child.poll() is None, "Glimmer 启动失败，请检查模型和可用内存")
            require(time.monotonic() - start < 180, "Glimmer 加载超时")
            try:
                if request(path):
                    break
            except (OSError, http.client.HTTPException):
                pass
            self.cancelled.wait(.25)
        with self.lock:
            if self.cancelled.is_set():
                return
            self.job["state"] = "writing"
        return request(path, dict(model="glimmer", messages=chat, temperature=.4, max_tokens=1536))

    def run(self, chat, vision):
        result = dict(state="error", error="Glimmer 运行失败，请检查 Data 磁盘和可用内存")
        try:
            # Short path for macOS sockaddr_un. The directory is private to this request.
            with tempfile.TemporaryDirectory(prefix="sg-gl-", dir="/tmp") as folder:
                try:
                    answer = self.generate(folder + "/local.sock", chat, vision)
                    result = dict(state="done", text=answer)
                finally:
                    if self.child is not None:
                        if self.child.poll() is None:
                            self.child.terminate()
                        try:
                            self.child.wait(4)
                        except subprocess.TimeoutExpired:
                            self.child.kill()
                            self.child.wait()
        except ValueError as exc:
            if type(exc) is ValueError:
                result["error"] = str(exc)
        except (OSError, KeyError, IndexError, TypeError, http.client.HTTPException):
            pass
        finally:
            with self.lock:
                self.child = None
                self.job.update(dict(state="stopped") if self.cancelled.is_set() else result)
