"""Offline persistence and migration checks. No user library or models needed."""
import copy
import io
import json
from email.message import Message
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import inspiration as lib


class LibraryTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.folder = Path(root.name) / "ui"
        self.folder.mkdir()
        self.seed = self.folder / "prompt-library.json"
        self.legacy = {"version":"2026.11.29", "sources":[{"name":"Test","license":"MIT","count":66}],
                       "categories":[{"name":"分类"+str(n),"id":str(n),
                       "items":[{"title":"镜头"+str(i),"prompt":"雨天 \n  海港 "+str(i),"desc":"测试","source":"demo"}
                                for i in range(n,66,8)]} for n in range(8)]}
        self.seed.write_text(json.dumps(self.legacy))
        self.current = lib.load(self.folder)
        self.preview = "a"*32+".mp4"

    def media(self,name):
        if name != self.preview:
            raise ValueError("Missing media")
        return name

    def change(self,action,**kw):
        self.current=lib.save(self.folder,dict(revision=self.current["revision"],action=action,**kw),self.media)
        self.assertNotIn("conflict",self.current)
        loaded=lib.load(self.folder)
        for k in ("revision","library"):
            self.assertEqual(loaded[k],self.current[k])
        return self.current

    def test_read_only_seed_and_restart(self):
        self.assertEqual(list(self.folder.iterdir()),[self.seed])
        before=self.seed.read_bytes()
        self.change("category",name="剧集")
        self.assertEqual(before,self.seed.read_bytes())
        self.assertEqual(self.current["library"]["sources"],self.legacy["sources"])
        got=self.current["library"]["categories"][:-1]
        self.assertEqual(len(got),8)
        self.assertEqual(sum(len(c["items"]) for c in got),66)
        clean=copy.deepcopy(got)
        for c in clean:
            for i in c["items"]:del i["id"]
        self.assertEqual(clean,self.legacy["categories"])

    def test_lifecycle(self):
        new=self.change("save",category="",newName="零点",
                        item={"title":"潮汐","prompt":"风起","preview":self.preview})
        cat,key=new["category"],new["id"]
        self.change("category",id=cat,name="短剧")
        self.change("favorite",id=key,**{"from":cat})
        item=self.current["library"]["categories"][-1]["items"][0]
        self.assertTrue(item["favorite"])
        self.assertEqual(item["preview"],self.preview)
        self.change("save",category="0",id=key,item=dict(item,prompt="潮起"),**{"from":cat})
        self.change("removeCategory",id=cat)
        self.assertEqual(self.current["library"]["categories"][0]["items"][0]["prompt"],"潮起")
        self.change("removeCategory",id="0",destination="1")
        self.change("delete",id=key,**{"from":"1"})
        self.assertEqual(sum(len(c["items"]) for c in self.current["library"]["categories"]),66)

    def test_import_round_trip(self):
        settings=dict(mode="ref2v",model="demo",steps=6,seed=42,lora_name="pika",lora_strength=.85,
                      extra_loras=[dict(name="portrait",strength=-.1)],negative_prompt="bad",provider="secret",
                      api_key="secret",refs=["secret"])
        items=[dict(title="晶晶",prompt="执剑",preview=self.preview,settings=settings,category="武侠",favorite=True),
               dict(name="临海",prompt="镜头",preview="b"*32+".jpg")]
        result=self.change("import",documents=[[items[0]],{"items":[items[1]]},self.legacy])
        self.assertEqual((result["added"],result["skipped"],result["missing"]),(2,66,1))
        data=result["library"]
        self.assertNotIn("secret",str(data))
        self.assertNotIn("preview",data["categories"][-1]["items"][0])
        entry=data["categories"][-2]["items"][0]
        self.assertTrue(entry["favorite"])
        self.assertEqual(entry["settings"]["extra_loras"],settings["extra_loras"])
        self.assertEqual(entry["preview"],self.preview)
        result=self.change("import",documents=[json.loads(json.dumps(data))])
        self.assertEqual((result["added"],result["skipped"]),(0,68))
        self.assertEqual(result["library"],data)

    def test_restore_favorites_on_legacy_entries(self):
        backup=copy.deepcopy(self.legacy)
        item=backup["categories"][0]["items"][0]
        item.update(favorite=True,preview=self.preview)
        result=self.change("import",documents=[backup])
        restored=result["library"]["categories"][0]["items"][0]
        self.assertTrue(restored["favorite"])
        self.assertEqual(restored["preview"],self.preview)
        self.assertEqual((result["added"],result["skipped"]),(0,66))

    def test_atomic_invalid_input(self):
        self.change("category",name="原作")
        path=self.folder/"inspiration.json"
        before=path.read_bytes()
        for bad in [{"preview":"../secret.jpg"},{"preview":"local.png"},{"title":""},{"prompt":""},
                    {"settings":{"mode":"t2v","model":"/tmp/private","steps":8}},
                    {"settings":{"model":"H3","mode":"t2v","seed":-4}}]:
            with self.assertRaises(ValueError):
                self.change("import",documents=[[dict(title="OK",prompt="OK")],
                                                [dict({"title":"bad","prompt":"bad"},**bad)]])
        with self.assertRaises(ValueError):self.change("category",name="原作")
        with self.assertRaises(ValueError):self.change("removeCategory",id="0")
        with self.assertRaises(ValueError):self.change("save",category="1",item=dict(title="t",prompt="p",preview="b"*32+".png"))
        self.assertEqual(path.read_bytes(),before)
        with patch("inspiration.os.replace",side_effect=OSError("Interrupted")), self.assertRaises(OSError):
            self.change("category",name="另外")
        self.assertEqual(path.read_bytes(),before)
        path.unlink()
        path.symlink_to(self.seed)
        with self.assertRaises(ValueError):lib.load(self.folder)

    def test_stale_window_and_broken_storage(self):
        stale=self.current["revision"]
        self.change("category",name="a")
        blocked=lib.save(self.folder,dict(revision=stale,action="category",name="b"),self.media)
        self.assertTrue(blocked["conflict"])
        self.assertEqual(blocked["library"],self.current["library"])
        path=self.folder/"inspiration.json"
        path.write_text("{")
        with self.assertRaises(ValueError):self.change("category",name="b")
        self.assertEqual(path.read_text(),"{")

    def test_loopback_api(self):
        import studio_server as server
        handler=object.__new__(server.Handler)
        handler.command="GET"
        with patch.object(server,"RT",self.folder.parent):
            data=handler.api("inspiration",{})
            self.assertEqual(data,self.current)
            handler.command="POST"
            handler.headers=Message()
            raw=lib.encoded(dict(action="category",revision=data["revision"],name="新建"))
            handler.headers["Content-Length"]=str(len(raw))
            handler.rfile=io.BytesIO(raw)
            with self.assertRaises(ValueError):handler.api("inspiration",{})
            handler.headers["Content-Type"]="application/json"
            new=handler.api("inspiration",{})
            self.assertEqual(new["library"]["categories"][-1]["name"],"新建")


if __name__ == "__main__":
    unittest.main()
