"""Fixture-only media removal tests. The fake mover never touches the Mac Trash."""
from pathlib import Path
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
import subprocess

import asset_trash as trash
import materials

EMPTY={"current":[],"saved":[]}

class MediaTrash(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.runtime=self.root/"StargateRuntime";self.uploads=self.runtime/"uploads";self.uploads.mkdir(parents=True)
        self.history=self.root/"outputs/Stargate";self.history.mkdir(parents=True)
        self.bin=self.root/"fixture-trash";self.bin.mkdir()
        self.library=materials.Library(self.uploads);self.moved=[]

    def put(self,key,data):
        name=key*32+".png";(self.uploads/name).write_bytes(data);return name

    def record(self,key,body):
        folder=self.history/("20261231-000000-"+key*8);folder.mkdir(exist_ok=True)
        (folder/"job.json").write_text(json.dumps(body));return folder

    def preview(self,paths,protected=EMPTY):return trash.preview(self.library,self.history,self.runtime,paths,protected)

    def move(self,name,sig):
        self.assertEqual(trash._signature(self.uploads/name),sig)
        (self.uploads/name).rename(self.bin/name);self.moved.append(name)

    def execute(self,paths,plan,protected=EMPTY,move=None):return trash.execute(self.library,self.history,self.runtime,paths,protected,plan["token"],move or self.move)

    def test_unreferenced_duplicate_copies_only_and_restore_metadata(self):
        a=self.put("a",b"same");b=self.put("b",b"same");c=self.put("c",b"referenced")
        original=self.root/"original.png";original.write_bytes(b"same")
        work=self.record("d",{"refs":{"images":[c]}});(work/"image.png").write_bytes(b"existing work")
        self.library.list();group=self.library.change({"op":"create","category":"project","name":"Demo"})["group"]
        self.library.change({"op":"add","paths":[a],"group":group});self.library.change({"op":"rename","paths":[a],"name":"Sample"})
        plan=self.preview([a,c]);self.assertEqual((plan["eligible_items"],plan["eligible_files"],plan["protected_items"]),(1,2,1))
        self.assertEqual(plan["items"][1]["refs"],{"works":1})
        result=self.execute([a,c],plan);self.assertEqual((result["moved_items"],result["moved_files"],result["protected_items"],result["failed_items"]),(1,2,1,0))
        self.assertCountEqual(self.moved,[a,b]);self.assertEqual(original.read_bytes(),b"same");self.assertEqual((work/"image.png").read_bytes(),b"existing work")
        self.assertTrue((self.uploads/c).is_file());self.assertEqual(len(self.library.list()["items"]),1)
        # Simulate Finder Put Back of only our synthetic project copies.
        for name in (a,b):(self.bin/name).rename(self.uploads/name)
        row=next(x for x in self.library.list()["items"] if x["path"]==a)
        self.assertEqual(row["name"],"Sample");self.assertEqual(row["groups"],[group]);self.assertEqual(row["copies"],2)

    def test_all_reference_categories_and_duplicate_alias(self):
        a=self.put("a",b"same");b=self.put("b",b"same");c=self.put("c",b"inspiration");d=self.put("d",b"preset");e=self.put("e",b"draft")
        folder=self.record("f",{"sources":[str(self.uploads/b)]});takes=folder/"takes";takes.mkdir();(takes/"index.json").write_text(json.dumps({"params":{"image_path":b}}))
        ui=self.runtime/"ui";ui.mkdir();(ui/"inspiration.json").write_text(json.dumps({"categories":[{"items":[{"preview":c}]}]}))
        with self.library.connect() as db:
            db.execute("CREATE TABLE shot_presets(title TEXT PRIMARY KEY,data TEXT)");db.execute("INSERT INTO shot_presets VALUES(?,?)",("Demo",json.dumps({"board":{"rows":[{"source":d}]}})))
        plan=self.preview([a,c,d,e],{"current":[e],"saved":[e]});self.assertEqual(plan["eligible_items"],0)
        self.assertEqual([row["refs"] for row in plan["items"]],[{"works":1},{"inspiration":1},{"presets":1},{"draft":2}])
        with self.assertRaises(ValueError):self.execute([a,c,d,e],plan,{"current":[e],"saved":[e]})
        self.assertEqual(self.moved,[])

    def test_all_live_physical_batch_refs_protected(self):
        a=self.put("a",b"legacy");b=self.put("b",b"independent");c=self.put("c",b"second node");d=self.put("d",b"terminal")
        root=self.runtime/"storyboard-batches";root.mkdir(mode=0o700)
        (self.runtime/"storyboard-batch.json").write_text(json.dumps(dict(schema=1,status="running",plans=[a])))
        for digit,media,status in (("1",b,"running"),("2",c,"queued"),("3",d,"done")):
            ident=digit*64
            (root/(ident+".json")).write_text(json.dumps(dict(schema=1,status=status,
                resource=dict(kind="ssh",key=ident,host=ident,gpu=ident),plans=[media])))
        plan=self.preview([a,b,c,d])
        self.assertEqual((plan["eligible_items"],plan["protected_items"]),(1,3))
        self.assertEqual(self.moved,[])
    def test_reference_or_file_change_invalidates_confirmation(self):
        a=self.put("a",b"sample");b=self.put("b",b"second");plan=self.preview([a,b]);self.record("c",{"image_path":a})
        with self.assertRaisesRegex(ValueError,"引用已变化"):self.execute([a,b],plan)
        plan=self.preview([b]);(self.uploads/b).write_bytes(b"changed!")
        with self.assertRaisesRegex(ValueError,"引用已变化"):self.execute([b],plan)
        self.assertEqual(self.moved,[]);self.assertTrue((self.uploads/a).is_file())

    def test_partial_batch_reports_and_keeps_failed_duplicate(self):
        a=self.put("a",b"same");b=self.put("b",b"same");c=self.put("c",b"other")
        def move(name,sig):
            if name==b:raise OSError("synthetic error")
            self.move(name,sig)
        result=self.execute([a,c],self.preview([a,c]),move=move)
        self.assertEqual((result["moved_items"],result["moved_files"],result["failed_items"]),(1,2,1))
        self.assertEqual(result["errors"][0]["path"],a);self.assertTrue((self.uploads/b).is_file())
        self.assertEqual(self.library.list()["items"][0]["path"],b)

    def test_path_shared_symlink_and_malformed_history_are_blocked(self):
        a=self.put("a",b"owned");outside=self.root/"origin.png";outside.write_bytes(b"external")
        b="b"*32+".png";os.link(outside,self.uploads/b)
        c="c"*32+".png";(self.uploads/c).symlink_to(outside)
        plan=self.preview([b]);self.assertTrue(plan["items"][0]["shared"]);self.assertEqual(plan["eligible_items"],0)
        for bad in ("../origin.png",str(outside),c):
            with self.assertRaises(ValueError):self.preview([bad])
        folder=self.record("d",{});(folder/"job.json").write_text("broken")
        with self.assertRaisesRegex(ValueError,"无法完整检查"):self.preview([a])
        self.assertEqual(outside.read_bytes(),b"external");self.assertEqual(self.moved,[])

    def test_session_and_access_exclusion(self):
        one=trash.SessionLease(self.runtime);two=trash.SessionLease(self.runtime)
        try:
            with self.assertRaisesRegex(ValueError,"其他 Stargate"):
                with one.exclusive():self.fail("should not acquire")
            two.close();two=None
            with one.exclusive():
                with self.assertRaises(ValueError):trash.SessionLease(self.runtime)
        finally:
            if two:two.close()
            one.close()
        with trash.access(self.runtime):
            with self.assertRaises(ValueError):
                with trash.access(self.runtime,exclusive=True):self.fail("should not acquire")
        with trash.access(self.runtime,exclusive=True):
            with self.assertRaises(ValueError):
                with trash.access(self.runtime):self.fail("should not acquire")

    def test_service_rechecks_idle_and_confirmation(self):
        import studio_server as server
        from contextlib import ExitStack
        a=self.put("a",b"synthetic")
        lease=trash.SessionLease(self.runtime);self.addCleanup(lease.close)
        with ExitStack() as stack:
            for key,val in {"asset_session":lease,"assets":self.library,"ROOT":self.root,"RT":self.runtime,"HISTORY":self.history,"UPLOADS":self.uploads,"tasks":{},"running":{}}.items():
                stack.enter_context(patch.object(server,key,val))
            stack.enter_context(patch.object(server.j.g,"HISTORY",self.history))
            stack.enter_context(patch.object(server.glimmer,"busy",return_value=False))
            stack.enter_context(patch.object(server.refmods,"busy",return_value=False))
            stack.enter_context(patch.object(server.mcp_local,"SESSION",None))
            stack.enter_context(patch.object(server.cloud,"PENDING",{}))
            stack.enter_context(patch.object(trash,"other_sessions",return_value=False))
            stack.enter_context(patch.object(trash,"move_native",side_effect=lambda folder,name,sig,helper:self.move(name,sig)))
            body={"paths":[a],"protected":EMPTY}
            with patch.object(server,"active",return_value=["active"]):
                with self.assertRaisesRegex(ValueError,"请等所有任务"):server.trash_assets(body)
            plan=server.trash_assets(body);self.assertTrue((self.uploads/a).exists())
            with patch.object(trash,"other_sessions",return_value=True):
                with self.assertRaisesRegex(ValueError,"其他 Stargate"):server.trash_assets({**body,"token":plan["token"]},confirmed=True)
            self.assertTrue((self.uploads/a).exists())
            result=server.trash_assets({**body,"token":plan["token"]},confirmed=True)
            self.assertEqual(result["moved_items"],1)
            self.assertFalse((self.uploads/a).exists())

    def test_legacy_server_or_worker_and_probe_failure(self):
        root=self.root;history=self.history
        for cmd in (f"99999 /usr/bin/python3 /Example.app/Contents/Resources/studio_server.py {root}",f"99999 /usr/bin/python3 /Example.app/Contents/Resources/jobs.py {history}/20261231-000000-aaaaaaaa"):
            with patch.object(trash.sys,"platform","darwin"),patch.object(trash.subprocess,"run",return_value=subprocess.CompletedProcess([],0,cmd+"\n","")):
                self.assertTrue(trash.other_sessions(root,history))
        with patch.object(trash.sys,"platform","darwin"),patch.object(trash.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"99999 /usr/bin/python3 /Example.app/Contents/Resources/studio_server.py /tmp/other-project\n","")):
            self.assertFalse(trash.other_sessions(root,history))
        with patch.object(trash.sys,"platform","darwin"),patch.object(trash.subprocess,"run",side_effect=OSError("probe failed")):
            self.assertTrue(trash.other_sessions(root,history))
