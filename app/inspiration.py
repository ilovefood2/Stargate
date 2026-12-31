"""User-owned prompt collection. The legacy library is a read-only seed."""
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import uuid

LIMIT = 8 * 1024**2
CATEGORIES = 256
ITEMS = 5000
# A preset may contain generation controls only. Never replay arbitrary job payloads.
NAMES = {"clip_name", "vae_video", "vae_audio", "model", "mode", "quality", "sampler_name", "lora_name", "duration_mode",
         "aspect", "swEngine", "swGoal", "swPreset", "swExtra", "swMask", "swBlur", "ref_size", "tela_curve"}
RANGES = {"seed": (-1, 2147483647), "steps": (2, 40), "width": (256, 2048),
          "height": (256, 2048), "seconds": (0.01, 15.1), "frames": (5, 360),
          "lora_strength": (-1, 2), "cfg": (1, 6), "resolution": (352, 720),
          "fps": (12, 30), "magi_lora": (0.1, 1.5), "swStrength": (-3, 3),
          "swWindow": (5, 362), "swWeight": (-1, 2), "short_edge": (128, 2160)}
INTEGERS = {"seed", "steps", "width", "height", "frames", "resolution", "swWindow", "short_edge"}
PREVIEW = re.compile(r"[a-f0-9]{32}\.(?:jpe?g|png|webp|gif|bmp|heic|heif|tiff|mp4|mov|m4v|webm|mkv|avi)")


def check(ok, message="灵感库数据格式无效"):
    if not ok:
        raise ValueError(message)


def string(s, limit, optional=False):
    check(isinstance(s, str) and len(s) <= limit and (optional or s.strip()) and "\0" not in s,
          "请检查标题、分类或提示词是否为空或超长")
    return s


def settings(raw):
    check(isinstance(raw, dict))
    out = {}
    for k, v in raw.items():
        if k in NAMES:
            check(not re.search(r'[/\\\x00-\x1f]', string(v, 256, True)), "参数中不允许文件路径")
            out[k] = v
        elif k in RANGES:
            low, high = RANGES[k]
            check(type(v) in (int, float) and low <= v <= high and math.isfinite(v)
                  and (k not in INTEGERS or v == int(v)), "生成参数超出范围")
            out[k] = v
        elif k == "extra_loras":
            check(isinstance(v, list) and len(v) <= 7)
            stack = []
            for layer in v:
                check(isinstance(layer, dict))
                name = string(layer.get("name"), 256)
                check("/" not in name and "\\" not in name and not re.search(r"[\x00-\x1f]", name))
                power = layer.get("strength")
                check(type(power) in (int, float) and -3 <= power <= 3)
                stack.append(dict(name=name, strength=power))
            out[k] = stack
        elif k == "curve":
            check(re.fullmatch(r"[0-9eE,，.+\s-]*", string(v, 2048, True)), "请检查采样曲线")
            out[k] = v
        elif k == "negative_prompt":
            out[k] = string(v, 4000, True)
        elif k == "magi_second":
            check(isinstance(v, bool))
            out[k] = v
    if out:
        check(out.get("model") and out.get("mode") in {"t2v", "i2v", "flf2v", "ref2v", "viggle"},
              "请检查生成模式和模型")
    return out


def entry(raw):
    check(isinstance(raw, dict))
    item = dict(title=string(raw.get("title", raw.get("name")), 200),
                prompt=string(raw.get("prompt"), 32000))
    for key in ("desc", "source"):
        if key in raw:
            item[key] = string(raw[key], 2048, True)
    if raw.get("favorite") is True:
        item["favorite"] = True
    if raw.get("settings"):
        params = settings(raw["settings"])
        check(params, "请检查生成参数")
        item["settings"] = params
    preview = raw.get("preview")
    if preview:
        check(isinstance(preview, str) and PREVIEW.fullmatch(preview), "无效的预览素材编号")
        item["preview"] = preview
    return item


def source(raw):
    check(isinstance(raw, dict))
    out = dict(name=string(raw.get("name"), 512))
    for k in ("url", "license", "note"):
        if k in raw:
            out[k] = string(raw[k], 2048, True)
    if type(raw.get("count")) is int:
        out["count"] = raw["count"]
    return out


def uid():
    return uuid.uuid4().hex


def find(rows, key):
    result = next((r for r in rows if r["id"] == key), None)
    check(result is not None, "找不到分类或灵感，请刷新")
    return result


def validate(lib):
    cats = lib["categories"]
    check(len(cats) <= CATEGORIES and sum(len(c["items"]) for c in cats) <= ITEMS,
          "最多保存 256 个分类和 5000 条灵感")
    ids = [c["id"] for c in cats] + [i["id"] for c in cats for i in c["items"]]
    check(len(set(ids)) == len(ids), "灵感库编号重复")
    check(len({c["name"].strip().casefold() for c in cats}) == len(cats), "分类名称重复")


def encoded(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def snapshot(lib, **result):
    raw = encoded(lib)
    check(len(raw) <= LIMIT, "灵感库超过 8 MiB")
    return dict(library=lib, revision=hashlib.sha256(raw).hexdigest(), **result)


def load(folder):
    check(not folder.is_symlink(), "灵感库目录异常")
    path = folder / "inspiration.json"
    check(not path.is_symlink(), "灵感库文件异常")
    if not path.exists():
        path = folder / "prompt-library.json"
        if path.is_symlink() or not path.exists():
            path = Path(__file__).with_name("ui") / path.name
    check(path.is_file() and path.stat().st_size <= LIMIT, "灵感库文件异常或超过 8 MiB")
    raw = json.loads(path.read_bytes())
    check(isinstance(raw, dict) and isinstance(raw.get("categories"), list))
    lib = dict(version=string(raw.get("version", "1"), 80), sources=[source(s) for s in raw.get("sources", [])],
               categories=[])
    for ci, c in enumerate(raw["categories"]):
        check(isinstance(c, dict) and isinstance(c.get("items"), list))
        cat = dict(id=string(c.get("id", "cat-"+str(ci)), 128), name=string(c.get("name"), 80), items=[])
        for ii, item in enumerate(c["items"]):
            record = entry(item)
            record["id"] = string(item.get("id", f"item-{ci}-{ii}"), 128)
            cat["items"].append(record)
        lib["categories"].append(cat)
    validate(lib)
    return snapshot(lib)


def merge(lib, documents, media):
    check(isinstance(documents, list) and documents, "请选择 JSON 文件")
    by_name = {c["name"].strip().casefold(): c for c in lib["categories"]}
    def signature(i):
        return (i["title"].strip(), i["prompt"].strip(), encoded(i.get("settings", {})))
    seen = {key: {signature(i): i for i in c["items"]} for key, c in by_name.items()}
    sources = {encoded(s) for s in lib["sources"]}
    added = skipped = missing = 0
    for doc in documents:
        if isinstance(doc, list):
            doc = {"items": doc}
        check(isinstance(doc, dict))
        groups = doc.get("categories")
        if groups is None and isinstance(doc.get("items"), list):
            flat = {}
            for item in doc["items"]:
                check(isinstance(item, dict))
                flat.setdefault(string(item.get("category", "导入"), 80), []).append(item)
            groups = [dict(name=k, items=v) for k, v in flat.items()]
        check(isinstance(groups, list) and groups, "JSON 需要包含分类或提示词列表")
        for s in doc.get("sources", []):
            row = source(s)
            if encoded(row) not in sources:
                lib["sources"].append(row)
                sources.add(encoded(row))
        for c in groups:
            check(isinstance(c, dict) and isinstance(c.get("items"), list))
            name = string(c.get("name"), 80).strip()
            key = name.casefold()
            if key not in by_name:
                by_name[key] = dict(name=name, id=uid(), items=[])
                lib["categories"].append(by_name[key])
                seen[key] = {}
                check(len(by_name) <= CATEGORIES, "分类数超过上限")
            for raw in c["items"]:
                item = entry(raw)
                sig = signature(item)
                if item.get("preview"):
                    try:
                        media(item["preview"])
                    except (ValueError, OSError, RuntimeError):
                        del item["preview"]
                        missing += 1
                if sig in seen[key]:
                    original = seen[key][sig]
                    # A backup may reference existing factory entries. Keep the user's
                    # stars and previews without replacing any local choices.
                    for field in ("favorite", "preview"):
                        if field in item:
                            original.setdefault(field, item[field])
                    skipped += 1
                    continue
                item["id"] = uid()
                seen[key][sig] = item
                by_name[key]["items"].append(item)
                added += 1
                check(added <= ITEMS, "导入数量超过上限")
    return dict(added=added, skipped=skipped, missing=missing)


def change(lib, body, media):
    cats, action = lib["categories"], body.get("action")
    if action == "import":
        return merge(lib, body.get("documents"), media)
    if action == "category":
        name = string(body.get("name"), 80).strip()
        if body.get("id"):
            cat = find(cats, body["id"])
            cat["name"] = name
        else:
            cat = dict(id=uid(), name=name, items=[])
            cats.append(cat)
        return dict(category=cat["id"])
    if action == "removeCategory":
        cat = find(cats, body.get("id"))
        if cat["items"]:
            dest = find(cats, body.get("destination"))
            check(cat is not dest, "请选择其他分类")
            dest["items"].extend(cat["items"])
        cats.remove(cat)
        return dict(category=body.get("destination"))
    check(action in ("save", "favorite", "delete"))
    previous = None
    if action != "save" or body.get("id"):
        cat = find(cats, body.get("from"))
        previous = find(cat["items"], body.get("id"))
        if action == "delete":
            cat["items"].remove(previous)
            return {}
        if action == "favorite":
            if not previous.pop("favorite", False):
                previous["favorite"] = True
            return {}
    if body.get("category"):
        dest = find(cats, body["category"])
    else:
        dest = dict(name=string(body.get("newName"), 80).strip(), items=[], id=uid())
        cats.append(dest)
    item = entry(body.get("item"))
    if item.get("preview") and item["preview"] != (previous or {}).get("preview"):
        media(item["preview"])
    item["id"] = previous["id"] if previous else uid()
    if previous and cat is dest:
        dest["items"][cat["items"].index(previous)] = item
    else:
        if previous:
            cat["items"].remove(previous)
        dest["items"].insert(0, item)
    return dict(category=dest["id"], id=item["id"])


def save(folder, body, media):
    check(isinstance(body, dict) and not folder.is_symlink())
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "inspiration.json"
    lock = os.open(folder / ".inspiration.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock, "r+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        current = load(folder)
        if current["revision"] != body.get("revision"):
            return dict(conflict=True, **current)
        lib = current["library"]
        result = change(lib, body, media)
        validate(lib)
        reply = snapshot(lib, **result)
        tmp = tempfile.NamedTemporaryFile(dir=folder, delete=False)
        try:
            with tmp:
                tmp.write(encoded(lib))
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return reply
