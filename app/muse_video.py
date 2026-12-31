#!/usr/bin/env python3
"""Replay a Stargate character replacement or tracked face edit through Muse Video 2.

Run from this checkout on the Mac. Default = local preflight, no network.
--check only reads the model entitlement. --submit uploads the reference images,
prompt and silent video (full frame for replacement, crop for tracked face edits).
It may incur Meta charges. Repeat the command to resume the same video.
"""
import argparse
import base64
import fcntl
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import re
import sys
import tempfile
import time

if __name__ == "__main__":
    os.umask(0o077)
    os.chdir(Path(__file__).resolve().parents[2])
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import facefix
import jobs
import pipeline as g
import swap
from pipeline import require

API = "https://api.meta.ai/v1"
MODEL = "muse-video-2.0"
SIZES = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720),
         "3:4": (720, 960), "4:3": (960, 720), "21:9": (1680, 720)}


def video_ratio(plan):
    if plan.get("face_crop"):
        return "1:1"
    w, h = plan["width"], plan["height"]
    def coverage(ratio):
        a, b = SIZES[ratio]
        return min(a*h, b*w) / max(a*h, b*w)
    return max(SIZES, key=coverage)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def save(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def verify_clip(path, n, width, height, audio=None):
    video, _, sound = g.probe(path)
    require(video and (video["width"], video["height"]) == (width, height)
            and int(video["nb_frames"]) == n and Fraction(video["avg_frame_rate"]) == 24
            and not any(x.get("rotation", 0) for x in video.get("side_data_list", []))
            and (audio is None or audio == sound), "视频尺寸、帧数、方向或音轨与任务不符")


def muse_prompt(text, count, frames, *, replace=False):
    # Keep the visual instruction. Sound is restored locally from the source.
    text = re.split(r"(?im)^\s*(?:overall_soundscape|non_diegetic_music)\s*:", text)[0]
    text = re.sub(r"<Picture\s*(\d+)>", r"@Image\1", text, flags=re.I)
    text = re.sub(r"<Video\s*1>", "@Video1", text, flags=re.I)
    text = re.sub(r"<Subject\s*1>", "the lead performer", text, flags=re.I)
    text = text.replace("[video editing + audio reuse]", "").strip()
    require("||" not in text and not re.search(r"<(?:Picture|Audio|Video|Subject)\s*\d+>", text, re.I),
            "不支持其他素材标签或分窗提示词，无法无损合并")
    for kind, index in re.findall(r"@(Image|Video|Audio)(\d+)", text):
        require(1 <= int(index) <= {"Image": count, "Video": 1, "Audio": 0}[kind],
                "提示词引用了不存在的素材")
    refs = ", ".join(f"@Image{i+1}" for i in range(count))
    if replace:
        instruction = (
            f"Edit @Video1 from the first frame. Replace the entire lead performer with the person "
            f"shown in {refs}. Use @Image1 for identity, hairstyle, body proportions and clothing. "
            "Keep the original performance, exact timing, gestures, gaze, lip movements, occlusions "
            "and interactions with props. Preserve the background, other people, camera and lighting. ")
    else:
        instruction = (
            f"Edit the existing tracked close-up in @Video1. Use {refs} as views of one face, "
            "with @Image1 the primary identity. Replace only the visible face of the lead performer. "
            "Preserve the exact face position, size, head angle, gaze, blinks, expression, lip motion, "
            "lighting, occlusions and camera motion in every frame. ")
    prompt = (instruction + "Natural real-time movement at 1x. No reframing, new shots or additional people. "
              "Do not add music, dialogue or other sounds.\n" + text)
    hold = (-frames) % 24
    if hold:
        prompt += f"\nKeep the last {hold} padding frames still. Do not stretch the motion."
    require(len(prompt) <= 32000, "Muse 提示词过长")
    return prompt


def get_plan(job):
    d = json.loads(job.read_text())
    require(d.get("mode") == "viggle" and d.get("swap_engine") == "metal",
            "请选择 Stargate 的 Metal 人物替换或局部换脸任务")
    goal = d.get("swap_goal")
    if goal == "replace":
        require(not d.get("face_crop") and d.get("swap_mask", "off") == "off",
                "整个人物替换需要选择「全部画面」并关闭局部重绘")
    else:
        require(goal == "face" and d.get("face_crop") and d.get("swap_mask") == "faces",
                "支持整个人物替换或开启局部重绘和自动人脸蒙版的换脸任务")
    require(not d.get("face_blur") and not d.get("face_depth"), "暂不支持原脸模糊或深度白模")
    require(not d.get("swap_videos") and not d.get("swap_sounds") and not d.get("prompt_only_images"),
            "暂不支持附加视频、参考音频或仅提示词参考图")
    require(d.get("swap_audio", "source") in ("source", "mute"), "请选择保留原声或静音")
    plan = swap.plan(d, jobs.media)
    limit = 15 if plan.get("face_crop") else 30
    require(96 <= plan["count"] <= limit * 24, f"当前模式支持 4 到 {limit} 秒的选段")
    refs = [Path(jobs.media(v)) for v in d["ref_images"]]
    return d, plan, refs


def snapshot(job, plan, refs, out):
    """Pin source and references to this job. Only tracked edits need a crop and matte."""
    images = [out / f"input{i}.png" for i in range(len(refs))]
    cropped = plan.get("face_crop")
    detail = out / "detail-guide.mp4" if cropped else Path(plan["source"])
    local = [detail, out / "faces.gray", *images] if cropped else images
    files = [Path(plan["source"]), *refs, *local]
    marker = out / "snapshot.json"
    if not marker.exists():
        with tempfile.TemporaryDirectory(dir=out) as t:
            tmp = Path(t)
            if cropped:
                if not g.BIN.with_name("StargateFaces").is_file():
                    g.BIN = Path(__file__).resolve().parents[1] / "Stargate.app/Contents/MacOS/StargateRender"
                swap.prepare_guide(plan, tmp)
            for src, dst in zip(refs, images):
                g.ff("-protocol_whitelist", "file,pipe", "-i", src, "-map_metadata", "-1",
                     "-map_chapters", "-1", "-map", "0:v:0", "-frames:v", "1", "-an",
                     "-vf", "format=rgba", tmp / dst.name)
            for f in local:
                os.replace(tmp / f.name, f)
        save(marker, {"job": digest(job), "files": {p.name: digest(p) for p in files}})
    state = json.loads(marker.read_text())
    require(state["job"] == digest(job) and all(p.is_file() and not p.is_symlink()
            and state["files"].get(p.name) == digest(p) for p in files),
            "任务或素材已改变，已停止以避免提交错片")
    if cropped:
        verify_clip(detail, plan["count"], plan["crop_size"], plan["crop_size"], False)
    for f in images:
        v = g.probe(f)[0]
        require(v and all(16 <= v[k] <= 16384 for k in ("width", "height"))
                and f.stat().st_size <= 50_000_000, "参考图超出 Muse 限制")
    return detail, images


def track_for(plan, out):
    side, xs, ys = facefix.track(facefix.boxes(plan, out), plan["width"], plan["height"])
    return side, f"x='{facefix.expression(xs)}':y='{facefix.expression(ys)}'"


def prepare(job, out):
    d, plan, refs = get_plan(job)
    n = plan["count"]
    frames = ((n + 23) // 24) * 24
    ratio = video_ratio(plan)
    w, h = SIZES[ratio]
    cropped = plan.get("face_crop", False)
    params = dict(model=MODEL, duration=frames // 24, ratio=ratio, resolution="720p",
                  prompt=muse_prompt(d["prompt"], len(refs), n, replace=not cropped))
    detail, images = snapshot(job, plan, refs, out)
    track = track_for(plan, out) if cropped else None
    clip = out / ("face-720.mp4" if cropped else "full-720.mp4")
    # Pad to a supported canvas and whole seconds without changing playback speed.
    seek = [] if cropped else ["-ss", str(plan["start"]), "-t", str(n / 24)]
    vf = (f"fps=24,trim=end_frame={n},scale={w}:{h}:force_original_aspect_ratio=decrease:"
          f"force_divisible_by=2:reset_sar=1:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
          f"setsar=1,tpad=stop_mode=clone:stop={frames-n+2}")
    with tempfile.TemporaryDirectory(dir=out) as t:
        tmp = Path(t) / "guide.mp4"
        g.ff(*seek, "-i", detail, "-an", "-map", "0:v:0", "-map_metadata", "-1",
             "-map_chapters", "-1", "-vf", vf,
             "-frames:v", str(frames), "-c:v", "libx264", "-crf", "12", "-preset",
             "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp)
        verify_clip(tmp, frames, w, h, False)
        require(tmp.stat().st_size <= 50 * 1024**2, "参考视频超出 50 MiB，请缩短选段")
        os.replace(tmp, clip)
    mode = f"局部换脸 · {track[0]}×{track[0]} 跟踪框" if cropped else "整个人物替换 · 完整画面"
    print(f"{job.parent.name} · {mode} · {len(refs)} 张参考图 · 静音视频 {w}×{h} · "
          f"{n} + {frames-n} 帧 · 24 fps · {frames//24} 秒")
    print(f"本机合成 {plan['width']}×{plan['height']} · {n} 帧 · CRF {plan['crf']} · "
          f"声音 {plan['audio']}。H3 模型、LoRA、采样器、步数、种子和分窗不传给 Muse。")
    return plan, track, params, images, clip


def payload(params, images, clip):
    def uri(path, mime):
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return dict(params, reference_images=[{"image_url": uri(f, "image/png")} for f in images],
                reference_videos=[{"video_url": uri(clip, "video/mp4")}])


def finish(plan, track, out, raw, final):
    n, w, h = plan["count"], plan["width"], plan["height"]
    verify_clip(raw, (n + 23) // 24 * 24, *SIZES[video_ratio(plan)])
    with tempfile.TemporaryDirectory(dir=out) as t:
        tmp = Path(t)
        guide = Path(plan["source"])
        audio_input, sound = [], ["-map", "0:v:0", "-an"]
        if plan.get("face_crop"):
            require(track, "缺少人脸轨迹")
            try:
                require(plan["start"] == 0, "已选取区间")
                verify_clip(guide, n, w, h)
                v, _, _ = g.probe(guide)
                require(v.get("sample_aspect_ratio", "1:1") in ("1:1", "N/A"), "非方形像素")
            except ValueError:
                guide = swap.prepare_source(plan, tmp)
            swap.composite(plan, out, guide, raw, tmp / "edit.mp4", track)
            if plan["audio"] == "source":
                audio_input = ["-i", guide]
                sound = ["-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"]
            visual, video = tmp / "edit.mp4", ["-c:v", "copy"]
        else:
            # Remove the canvas padding, restore the Stargate dimensions, discard Muse audio.
            vf = (f"trim=end_frame={n},scale={w}:{h}:force_original_aspect_ratio=increase:"
                  f"force_divisible_by=2:reset_sar=1:flags=lanczos,crop={w}:{h},setsar=1")
            visual = raw
            video = ["-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-crf", str(plan["crf"]), "-preset", "fast"]
            if plan["audio"] == "source":
                audio_input = ["-ss", str(plan["start"]), "-i", guide]
                sound = ["-map", "0:v:0", "-map", "1:a:0",
                         "-af", "aresample=48000:async=1:first_pts=0,apad", "-c:a", "aac", "-b:a", "256k"]
        g.ff("-i", visual, *audio_input, *sound, *video, "-t", str(n / 24),
             "-map_metadata", "-1", "-map_chapters", "-1",
             "-movflags", "+faststart", tmp / "final.mp4")
        verify_clip(tmp / "final.mp4", n, w, h, plan["audio"] == "source")
        require(not final.exists(), "已存在同名成片")
        os.replace(tmp / "final.mp4", final)
    print("已保存", final)


def api_client():
    import requests
    home = Path.home()
    meta = json.loads((home / ".local/share/opencode/auth.json").read_text()).get("meta", {})
    require(meta.get("type") == "api" and meta.get("key"), "找不到 OpenCode 的 Meta API 凭据")
    session = requests.Session()
    session.headers.update({"Authorization": "Bearer " + meta["key"]})
    return session


class Rejected(ValueError):
    """A definitive rejection of a request before a job was created."""


def request(client, method, path, **kw):
    r = client.request(method, API + path, allow_redirects=False, timeout=(15, 240), **kw)
    if not 200 <= r.status_code < 300:
        code = ""
        try:
            code = str(r.json()["error"]["code"])
        except (KeyError, TypeError, ValueError):
            pass
        r.close()
        error = Rejected if r.status_code in (400, 401, 403, 404, 413, 422, 429) else ValueError
        raise error(f"Meta HTTP {r.status_code} " +
                    (code if re.fullmatch(r"[\w.-]{1,80}", code) else ""))
    return r


def check_access(client):
    info = request(client, "GET", "/models/" + MODEL).json()
    require(info.get("id") == MODEL, "当前 Meta 项目未返回 Muse Video 2")
    print("Meta 模型查询成功", MODEL, flush=True)


def job_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[\w-]{1,180}", value), "无效的 Muse 任务 ID")
    return value


def render(client, out, prepared, *, submit=False, resume=None):
    plan, track, params, images, clip = prepared
    state = out / "submission.json"
    raw, final = out / "muse.mp4", out / "result.mp4"
    if final.is_file():
        print("已有成片，未重复提交", final)
        return
    check_access(client)
    if state.exists():
        old = json.loads(state.read_text())
        require(not resume or old.get("id") in (None, resume), "该任务已绑定另一个 Muse ID")
        vid = old.get("id") or resume
        require(vid, "上次提交结果未知，已阻止重复扣费。请在 Meta 核对后用 --resume VIDEO_ID")
    elif resume:
        vid = resume
    else:
        require(submit, "需要 --submit 才能上传并计费")
        require(not raw.exists(), "已有视频但找不到提交记录，已阻止重复提交")
        body = payload(params, images, clip)
        # Reserve before sending. A dropped connection must never trigger a second paid POST.
        save(state, {"pending": True})
        try:
            created = request(client, "POST", "/videos", json=body).json()
        except Rejected:
            state.unlink()
            raise
        vid = job_id(created.get("id"))
        save(state, {"id": vid})
    path = "/videos/" + job_id(vid)
    print("Muse", vid, flush=True)
    if not raw.is_file():
        for _ in range(540):
            info = request(client, "GET", path).json()
            require(info.get("id") == vid and info.get("model", MODEL) == MODEL, "返回了其他任务")
            if resume:
                require(info.get("prompt") == params["prompt"] and
                        str(info.get("seconds")) == str(params["duration"]),
                        "恢复的任务与当前提示词或时长不符")
                save(state, {"id": vid})
            status = info["status"]
            print(time.strftime("%H:%M:%S"), status, flush=True)
            if status == "completed":
                break
            if status == "failed":
                error = info.get("error") or {}
                raise ValueError("Muse 生成失败 " + str(error.get("code", ""))[:80])
            require(status in ("queued", "in_progress"), "未知的任务状态")
            time.sleep(10)
        else:
            raise ValueError("本地轮询已超时。再次运行原命令继续查询，不重复提交。")
        with tempfile.TemporaryDirectory(dir=out) as t:
            temp = Path(t) / "download.mp4"
            with request(client, "GET", path + "/content", stream=True) as r, temp.open("xb") as f:
                for chunk in r.iter_content(1024 * 1024):
                    f.write(chunk)
                    require(f.tell() <= 256 * 1024**2, "视频超出预期大小")
            verify_clip(temp, params["duration"] * 24, *SIZES[params["ratio"]])
            os.replace(temp, raw)
    finish(plan, track, out, raw, final)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", help="Stargate 作品目录名，例如 YYYYMMDD-HHMMSS-xxxxxxxx")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="预检并查询访问权限，不上传")
    action.add_argument("--submit", action="store_true",
                        help="上传完整画面或人脸裁切视频、参考图和提示词到 Meta，并创建计费任务。已有 ID 则继续")
    action.add_argument("--resume", metavar="VIDEO_ID", help="从已有的 Meta 任务继续，不创建新任务")
    args = parser.parse_args()
    require(re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}", args.job), "无效的 Stargate 任务名")
    job = g.HISTORY / args.job / "job.json"
    require(job.is_file() and job.resolve() == job, "找不到本机 Stargate 任务")
    out = g.ROOT / "outputs" / "Muse" / args.job
    require(out.resolve() == out, "Muse 输出目录不能是链接")
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prepared = prepare(job, out)
        if not (args.check or args.submit or args.resume):
            print("本地预检通过，未联网。")
            return
        with api_client() as client:
            if args.check:
                check_access(client)
                print("预检通过，未上传素材，未提交生成。")
            else:
                render(client, out, prepared, submit=args.submit, resume=args.resume)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
