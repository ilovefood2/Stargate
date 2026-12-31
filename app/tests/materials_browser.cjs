// Offline DOM test with mock materials and Finder bridges.
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
(async()=>{
  const ids=["mediaBrowse","mediaPick","imMedia","resultVideo","continueMovie","exportMovie","historyStrip"];
  const dom=new JSDOM('<html lang="en"><body>'+ids.map(id=>'<button id="'+id+'"></button>').join(""),{runScripts:"outside-only"});
  const w=dom.window, $=q=>w.document.querySelector(q),tick=()=>new Promise(r=>setImmediate(r));
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.webkit={messageHandlers:{folders:{postMessage:k=>w.folder=k}}};
  w.eval(`
    const $=id=>document.getElementById(id),API="/mock",state={refAssets:{videos:[]}},uploaded={},pathDialog={},imageStudio={};
    async function api(url,opts){
      if(opts?.body)window.last=JSON.parse(opts.body);
      return {groups:[],items:["a","b","c","d","e"].map((path,i)=>({path,name:path,kind:"image",groups:[],hidden:i>=3}))};
    }
  `+fs.readFileSync(path.join(__dirname,"..","ui","media_views.js"),"utf8")+"\n;"+fs.readFileSync(path.join(__dirname,"..","ui","materials.js"),"utf8"));
  $("#mediaBrowse").click();await tick();
  $("#maFolder").click();assert.equal(w.folder,"uploads");
  $(".maCard").click();$("#maInvert").click();
  assert.deepEqual([...w.document.querySelectorAll('.maCard[aria-pressed="true"]')].map(el=>el.dataset.id),["b","c"]);
  $("#maGroups button:nth-child(3)").click();$("#maAll").click();$("#maHide").click();await tick();
  assert.equal(w.last.op,"restore");assert.deepEqual([...w.last.paths],["d","e"]);
  dom.window.close();
  console.log("Materials offline UI passed");
})().catch(e=>{console.error(e);process.exitCode=1});
