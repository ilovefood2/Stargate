"""Local media catalog. Existing upload IDs stay valid, even for duplicates."""
from contextlib import closing, contextmanager
from functools import lru_cache
import base64
import hashlib
import math
from pathlib import Path
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid

from pipeline import CLEAN, require, room, GIB, probe

MIME = dict(jpg="image/jpeg", jpeg="image/jpeg", heic="image/heic", heif="image/heif",
            png="image/png", bmp="image/bmp", tiff="image/tiff", webp="image/webp", gif="image/gif",
            mp4="video/mp4", m4v="video/mp4", mov="video/quicktime", avi="video/x-msvideo",
            webm="video/webm", mkv="video/x-matroska", mp3="audio/mpeg", flac="audio/flac",
            ogg="audio/ogg", wav="audio/wav", aac="audio/aac", m4a="audio/mp4", aiff="audio/aiff")
MEDIA_ID = re.compile(r"[0-9a-f]{32}\.([a-z0-9]{2,6})")


def label(value, limit):
    require(isinstance(value, str), "请输入名称")
    name = value.strip()
    require(0 < len(name) <= limit and not re.search(r"[\x00-\x1f/\\\x7f]", name), "名称为空、过长或含路径")
    return name


def content_type(name):
    m = MEDIA_ID.fullmatch(name) if isinstance(name, str) else None
    require(m and m[1] in MIME, "素材编号无效")
    return MIME[m[1]]


# Keep the gallery independent of WebKit's video player surfaces. Decode only
# visible covers, with bounded memory and CPU even during a fast horizontal scroll.
_cover_slots = threading.BoundedSemaphore(2)


def cover_version(path):
    stat = Path(path).stat()
    return f"{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}"


def video_cover(path):
    with _cover_slots:
        return _video_cover(str(path), cover_version(path))


def image_cover(path):
    with _cover_slots:
        return _video_cover(str(path), cover_version(path), image=True)


def asset_cover(path):
    kind = content_type(Path(path).name).split("/")[0]
    require(kind in ("image","video"), "不支持该封面类型")
    if kind=="image":return image_cover(path)
    with _cover_slots:
        return _video_cover(str(path), cover_version(path), fit=True)


@lru_cache(maxsize=192)
def _video_cover(path, version, image=False, fit=False):
    seconds = 0 if image else probe(path)[1]
    scale = ("scale=360:288:force_original_aspect_ratio=decrease" if image or fit else
             "scale=300:168:force_original_aspect_ratio=increase,crop=300:168")
    if not math.isfinite(seconds) or seconds < 0:
        seconds = 0
    # Match the old 0.1 s still, including clips too short for that offset.
    for offset in (["0.1", "0"] if seconds > 0.1 else ["0"]):
        result = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-threads", "1", *([] if image else ["-ss", offset]),
            "-i", path, "-map", "0:v:0", "-frames:v", "1", "-an", "-sn",
            "-map_metadata", "-1", "-vf", scale,
            "-threads", "1", "-q:v", "3", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1",
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=CLEAN, timeout=10)
        if result.returncode == 0 and result.stdout.startswith(b"\xff\xd8"):
            return dict(seconds=seconds, jpeg=base64.b64encode(result.stdout).decode("ascii"))
    raise ValueError("无法读取视频封面")


class Library:
    def __init__(self, uploads):
        self.folder = Path(uploads)
        self.db = self.folder.parent / "materials.sqlite3"
        self.lock = threading.RLock()
        self.indexed = False

    @contextmanager
    def connect(self):
        require(not self.db.is_symlink() and not self.folder.is_symlink(), "素材库路径异常")
        with self.lock, closing(sqlite3.connect(self.db, timeout=25)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS files (
                  path TEXT PRIMARY KEY, bytes INTEGER, stamp INTEGER, digest TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS digest_idx ON files(digest);
                CREATE TABLE IF NOT EXISTS items (
                  digest TEXT PRIMARY KEY, title TEXT, added INTEGER, hidden INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS groups_ (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, name TEXT,
                  UNIQUE(category,name));
                CREATE TABLE IF NOT EXISTS members (
                  digest TEXT, group_id INTEGER, PRIMARY KEY(digest,group_id));
            """)
            yield db

    def sync(self, db):
        cached = dict((p, (s, t)) for p, s, t in db.execute("SELECT path,bytes,stamp FROM files"))
        for p in sorted(self.folder.iterdir()):
            m = MEDIA_ID.fullmatch(p.name)
            if not m or m[1] not in MIME or p.is_symlink() or not p.is_file():
                continue
            stat = p.stat()
            if not stat.st_size:
                continue
            if cached.pop(p.name, None) == (stat.st_size, stat.st_mtime_ns):
                continue
            h = hashlib.sha256()
            with p.open("rb") as stream:
                for block in iter(lambda: stream.read(1024*1024), b""):
                    h.update(block)
            digest = h.hexdigest()
            db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)",
                       (p.name, stat.st_size, stat.st_mtime_ns, digest))
            db.execute("INSERT OR IGNORE INTO items(digest,added) VALUES(?,?)", (digest, stat.st_mtime_ns))
        db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in cached])

    def list(self):
        with self.connect() as db:
            self.sync(db)
            self.indexed = True
            groups = [dict(id=i, category=c, name=n)
                      for i, c, n in db.execute("SELECT * FROM groups_ ORDER BY id")]
            memberships = {}
            for d, g in db.execute("SELECT * FROM members"):
                memberships.setdefault(d, []).append(g)
            items = []
            for d, name, size, title, added, hidden, copies in db.execute("""
                SELECT i.digest,min(f.path),max(f.bytes),i.title,i.added,i.hidden,count(*)
                FROM items i JOIN files f ON i.digest=f.digest
                GROUP BY i.digest ORDER BY i.added DESC,i.digest
            """):
                kind = content_type(name).split("/")[0]
                prefix = dict(image="图片", video="视频", audio="音频")[kind]
                fallback = prefix + " " + time.strftime("%m-%d %H.%M", time.localtime(added/1e9))
                items.append(dict(path=name, size=size, kind=kind, cover_version=d, name=title or fallback+" · "+name[:5],
                                  added=added//1000000, groups=memberships.get(d, []),
                                  hidden=bool(hidden), copies=copies))
            return dict(items=items, groups=groups)

    def change(self, body):
        require(isinstance(body, dict), "无效操作")
        op = body.get("op")
        group = body.get("group")
        with self.connect() as db:
            if op == "create":
                category = body.get("category")
                require(category in ("character", "project"), "请选择角色或项目")
                name = label(body.get("name"), 40)
                try:
                    cur = db.execute("INSERT INTO groups_(category,name) VALUES(?,?)", (category, name))
                except sqlite3.IntegrityError:
                    raise ValueError("同名分组已经存在")
                return dict(group=cur.lastrowid)
            if op in ("add", "remove", "drop", "renameGroup"):
                require(type(group) is int and db.execute("SELECT 1 FROM groups_ WHERE id=?",(group,)).fetchone(),
                        "分组不存在，请刷新")
                if op == "drop":
                    db.execute("DELETE FROM members WHERE group_id=?", (group,))
                    db.execute("DELETE FROM groups_ WHERE id=?", (group,))
                    return dict(ok=True)
                if op == "renameGroup":
                    try:
                        db.execute("UPDATE groups_ SET name=? WHERE id=?", (label(body.get("name"),40), group))
                    except sqlite3.IntegrityError:
                        raise ValueError("同名分组已经存在")
                    return dict(ok=True)
            paths = body.get("paths")
            require(isinstance(paths,list) and 0 < len(paths) <= 500, "请选择 1 到 500 个素材")
            require(op in ("add","remove","rename","hide","restore"), "无效操作")
            if op == "rename":
                require(len(paths) == 1, "一次只能重命名一个素材")
            for path in paths:
                content_type(path)
                row = db.execute("SELECT digest FROM files WHERE path=?", (path,)).fetchone()
                require(row, "素材已变更，请刷新")
                if op == "add":
                    db.execute("INSERT OR IGNORE INTO members VALUES(?,?)", (row[0],group))
                elif op == "remove":
                    db.execute("DELETE FROM members WHERE digest=? AND group_id=?", (row[0],group))
                elif op == "rename":
                    db.execute("UPDATE items SET title=? WHERE digest=?", (label(body.get("name"),160),row[0]))
                else:
                    db.execute("UPDATE items SET hidden=? WHERE digest=?", (op=="hide",row[0]))
            return dict(ok=True)

    def receive(self, stream, size, ext, original="", group=None):
        require(ext in MIME, "不支持的媒体类型")
        require(0 < size <= 2*GIB, "文件为空或超过 2 GiB")
        require(not self.folder.is_symlink(), "素材库路径异常")
        room(self.folder, size + 4*GIB)
        name = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", original)[-1])[:160].strip()
        h = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.folder, prefix=".incoming-") as f:
            left = size
            while left:
                data = stream.read(min(1<<20, left))
                require(data, "素材传输中断")
                left -= len(data)
                f.write(data)
                h.update(data)
            f.flush()
            digest = h.hexdigest()
            with self.connect() as db:
                # Serialize lookup and insert across instances. A refresh reconciles
                # files added externally; a batch doesn't rescan for every upload.
                db.execute("BEGIN IMMEDIATE")
                if not self.indexed:
                    self.sync(db)
                if group is not None:
                    require(type(group) is int and db.execute("SELECT 1 FROM groups_ WHERE id=?", (group,)).fetchone(),
                            "所选分组不存在")
                db.execute("INSERT OR IGNORE INTO items(digest,added) VALUES(?,?)", (digest, time.time_ns()))
                duplicate=False
                for path,stored,stamp in db.execute("SELECT path,bytes,stamp FROM files WHERE digest=? ORDER BY path",(digest,)).fetchall():
                    candidate=self.folder/path
                    try:
                        st=candidate.lstat()
                        if (MEDIA_ID.fullmatch(path) and not candidate.is_symlink() and candidate.is_file()
                                and (stored,stamp)==(st.st_size,st.st_mtime_ns)):
                            duplicate=True
                            break
                    except OSError:
                        pass
                    db.execute("DELETE FROM files WHERE path=?",(path,))
                if not duplicate:
                    path = uuid.uuid4().hex+"."+ext
                    os.link(f.name, self.folder/path)
                    db.execute("INSERT INTO files VALUES(?,?,?,?)",
                               (path,size,os.fstat(f.fileno()).st_mtime_ns,digest))
                db.execute("UPDATE items SET hidden=0,title=coalesce(title,?) WHERE digest=?", (name or None,digest))
                if group is not None:
                    db.execute("INSERT OR IGNORE INTO members VALUES(?,?)", (digest,group))
            self.indexed=True
            return dict(path=path, duplicate=duplicate)

    def last_frame(self, video, title):
        # Keep only the last decoded frame. Seeking by rounded duration can
        # lose a frame with B-frames, a non-zero start time, or VFR.
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            out = Path(tmp)/"frame.png"
            for seek in (["-sseof","-1"], []):
                r = subprocess.run(["ffmpeg","-v","error","-y","-nostdin","-threads","2",*seek,
                                    "-i",str(video),"-map","0:v:0","-an","-fps_mode","passthrough",
                                    "-threads","2","-update","1",str(out)],
                                   env=CLEAN, capture_output=True, timeout=60)
                if r.returncode == 0 and out.is_file() and out.stat().st_size:
                    with out.open("rb") as f:
                        return self.receive(f,out.stat().st_size,"png",title)
            raise ValueError("无法提取视频尾帧")
