"""Per-project director continuity and receipts. No credentials or authorization tickets."""
from contextlib import closing
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time

import jobs
import storyboard
import work_hold
from pipeline import require

LIMIT=32*1024**2
ID=re.compile("[0-9a-f]{32}")


def validate(data):
    require(type(data) is dict and set(data)<={"story","title","bible","episodes","summaries","usage","runtime","complete","provider","brief","sources"}
            and type(data.get("story")) is str and data["story"].strip() and type(data.get("episodes")) is list,
            "请检查长剧项目")
    def safe(value,depth):
        require(depth<20,"项目层级无效")
        if type(value) is dict:
            for k,v in value.items():
                require(k not in ("__proto__","constructor","prototype","authorization","approval","ticket","licenses","key","secret","api_key","cookie","token","password","cloud"),"不保存凭据或确认信息")
                safe(v,depth+1)
        if type(value) is list:
            for v in value:safe(v,depth+1)
    safe(data,0)
    for e in data["episodes"]:
        require(type(e) is dict and isinstance(e.get("title"),str) and isinstance(e.get("arc"),str),"分集信息无效")
        if e.get("batch"):require(ID.fullmatch(e["batch"]),"分集回执无效")
        for name in e.get("done",[])+([e["output"]] if e.get("output") else []):
            require(isinstance(name,str) and storyboard._NAME.fullmatch(name),"分集作品编号无效")


def command(rt,body):
    require(isinstance(body,dict),"无效长剧操作")
    op=body.get("op")
    dbfile=Path(rt)/"director-series.sqlite3"
    require(not dbfile.is_symlink(),"无效长剧目录")
    with closing(sqlite3.connect(dbfile,timeout=10)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS productions (id TEXT PRIMARY KEY, revision INTEGER, title TEXT, updated REAL, doc TEXT)")
        if op=="list":
            return {"items":[dict(id=k,revision=r,title=t,updated=u) for k,r,t,u in
                             db.execute("SELECT id, revision, title, updated FROM productions ORDER BY updated DESC")]}
        key=body.get("id")
        if op=="create":
            require(key is None,"新项目不能提供编号")
            key=secrets.token_hex(16)
        require(type(key) is str and ID.fullmatch(key),"项目编号无效")
        if op=="load":
            record=db.execute("SELECT revision,doc FROM productions WHERE id=?",(key,)).fetchone()
            require(record is not None,"找不到长剧项目")
            return dict(id=key,revision=record[0],data=json.loads(record[1]))
        require(op in ("create","save"),"未知长剧操作")
        data=body.get("data")
        validate(data)
        title=(data.get("title") or data["story"]).strip().splitlines()[0][:96]
        doc=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        now=time.time()
        if op=="create":
            db.execute("INSERT INTO productions VALUES(?,?,?,?,?)",(key,1,title,now,doc))
            return dict(id=key,revision=1)
        rev=body.get("revision")
        require(type(rev) is int and rev>0,"项目版本无效")
        count=db.execute("UPDATE productions SET revision=revision+1,title=?,updated=?,doc=? WHERE id=? AND revision=?",
                         (title,now,doc,key,rev)).rowcount
        require(count==1,"项目已在另一个窗口更新，请重新载入。")
        return dict(id=key,revision=rev+1)
