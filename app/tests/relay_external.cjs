// Offline test for the gallery file picker. Neither a local nor a paid job runs.
const {JSDOM}=require("jsdom"),fs=require("node:fs"),assert=require("node:assert/strict");
const src=fs.readFileSync(__dirname+"/../ui/workbench.js","utf8");
const w=new JSDOM('<html lang="en"><span id="histCount"></span></html>',{runScripts:"outside-only"}).window;
const id="b".repeat(32)+".mp4",jobs=[],imports=[],errors=[];
let approve=false,target="local",onImport=()=>{};
Object.assign(w,{
  $:key=>w.document.getElementById(key),state:{serviceReady:true,activeJobs:[]},
  confirm:()=>approve,toast:(s,k)=>{if(k==="error")errors.push(s)},
  addGenPlaceholder(){},startJobPolling(){},
  api:async(path,opts)=>{
    assert.equal(path,"/api/upload");
    imports.push(opts.body.get("file").name);onImport();return {path:id};
  },
  videoCloud:{selectionKey:()=>target,publicTarget:()=>({provider:target}),
    submit:async body=>{jobs.push([target,body.params]);return {job_id:"ok"}}}
});
w.eval(src.slice(src.indexOf("async function uploadRefFile"),src.indexOf("function acceptFor"))+
  src.slice(src.indexOf("async function queueRelayVideo"),src.indexOf('bindExternalRelay();')+20));
const button=w.$("relayExternal"),picker=button.nextElementSibling;
async function choose(name){
  Object.defineProperty(picker,"files",{configurable:true,value:[new w.File(["test"],name)]});
  await picker.onchange();
  assert.equal(button.disabled,false);
}
(async()=>{
  await choose("cancel.mp4");assert.equal(imports.length,0);
  approve=true;await choose("wrong.png");assert.equal(imports.length,0);
  await choose("外部.MP4");
  target="hyperstack";await choose("second.mov");
  assert.deepEqual(imports,["外部.MP4","second.mov"]);
  assert.deepEqual(JSON.parse(JSON.stringify(jobs)),["local","hyperstack"].map(t=>[t,{mode:"viggle_2x",source_video:id,seed:-1}]));
  const size=w.$("relayOutput");
  assert.deepEqual(Array.from(size.options,x=>x.value),["2x","1080p","2K","4K","8K"]);
  for(const preset of ["1080p","2K","4K","8K"]){
    size.value=preset;await choose("target.mp4");
    assert.equal(jobs.at(-1)[1].relay_output,preset);
    assert.equal(jobs.at(-1)[0],"hyperstack");
  }
  onImport=()=>target="local";await choose("race.mp4");
  assert.match(errors.at(-1),/Environment changed/);assert.equal(jobs.length,6);
  console.log("PASS external picker, cancel, validation, local/cloud and selection guard");
})().catch(e=>{console.error(e);process.exitCode=1});
