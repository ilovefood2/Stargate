# Exercise the actual signed bundle on a temporary project with disposable copies.
# Explicit opt-in native integration check; moves only a unique synthetic UUID and
# puts that exact fixture back if accessible. Usage: python3 asset_trash_bundle_smoke.py <app>
from pathlib import Path
import json,os,select,subprocess,sys,tempfile,time,urllib.request,urllib.parse,uuid
bundle=Path(sys.argv[1]).resolve();server=bundle/'Contents/Resources/studio_server.py'
with tempfile.TemporaryDirectory(prefix='sg-trash-bundle-fixture-') as tmp:
    base=Path(tmp).resolve();root=base/'project';home=base/'home';root.mkdir();home.mkdir()
    uploads=root/'StargateRuntime/uploads';uploads.mkdir(parents=True)
    a=uuid.uuid4().hex+'.png';b=uuid.uuid4().hex+'.png';payload=b'isolated disposable asset fixture'
    (uploads/a).write_bytes(payload);(uploads/b).write_bytes(b'referenced fixture')
    work=root/'outputs/Stargate/20261231-000000-aaaaaaaa';work.mkdir(parents=True);(work/'job.json').write_text(json.dumps({'refs':{'images':[b]}}));(work/'image.png').write_bytes(b'work retained')
    proc=subprocess.Popen(['/usr/bin/python3','-ISBu',str(server),str(root)],cwd=root,env={**os.environ,'HOME':str(home),'STARGATE_RAM':str(48*1024**3),'STARGATE_GPU':'Fixture'},stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    try:
        assert select.select([proc.stdout],[],[],12)[0];url=proc.stdout.readline().strip();assert url.startswith('http://127.0.0.1:')
        origin=urllib.parse.urlsplit(url);origin=f'{origin.scheme}://{origin.netloc}'
        def api(route,body=None):
            req=urllib.request.Request(url+'api/'+route,data=None if body is None else json.dumps(body).encode(),headers={} if body is None else {'Content-Type':'application/json','Origin':origin})
            with urllib.request.urlopen(req,timeout=15) as resp:return json.loads(resp.read())
        assert len(api('materials')['items'])==2
        args={'paths':[a,b],'protected':{'current':[],'saved':[]}};plan=api('materials/trash-plan',args)
        assert (plan['eligible_items'],plan['protected_items'])==(1,1),plan
        assert (uploads/a).is_file() and (uploads/b).is_file(),'plan must not move'
        final=api('materials/trash',{**args,'token':plan['token']});assert (final['moved_items'],final['protected_items'],final['failed_items'])==(1,1,0),final
        assert not (uploads/a).exists() and (uploads/b).is_file() and (work/'image.png').read_bytes()==b'work retained'
        assert len(api('materials')['items'])==1
        # Put Back only the unique disposable fixture, without listing user Trash.
        trashed=Path.home()/'.Trash'/a
        try:
            if trashed.is_file() and not trashed.is_symlink() and trashed.read_bytes()==payload:
                trashed.rename(uploads/a);assert len(api('materials')['items'])==2;print('PASS · actual bundle API moved unreferenced fixture, kept referenced copy/work, restored from Trash')
            else:print('PASS · actual bundle API moved unreferenced disposable fixture and kept referenced copy/work')
        except OSError:print('PASS · actual bundle API moved fixture, kept referenced copy/work; volume Trash inaccessible')
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
