// Real media-library UI with only synthetic UUIDs and a mock local API.
const {JSDOM}=require("jsdom"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
(async()=>{
  const mounts=["mediaBrowse","mediaPick","imMedia","resultVideo","continueMovie","exportMovie","historyStrip"];
  const dom=new JSDOM('<html lang="en"><body>'+mounts.map(id=>'<button id="'+id+'"></button>').join("")+'</body></html>',{runScripts:"outside-only"});
  const w=dom.window,$=q=>w.document.querySelector(q),tick=()=>new Promise(r=>setImmediate(r));
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event("close"))};
  const a="a".repeat(32)+".png", b="b".repeat(32)+".png", c="c".repeat(32)+".png";
  w.webkit={messageHandlers:{folders:{postMessage:()=>{}},videoDraft:{postMessage:async()=>JSON.stringify({refs:{images:[c]},prompt:"Fixture private text must not be sent"})}}};
  w.confirm=()=>true;w.calls=[];
  w.eval(`
    const $=id=>document.getElementById(id),API="/mock",state={refAssets:{images:[{path:${JSON.stringify(b)}}],videos:[]}},uploaded={},pathDialog={},imageStudio={};
    const a=${JSON.stringify(a)},b=${JSON.stringify(b)},c=${JSON.stringify(c)};
    let items=[a,b,c].map((path,i)=>({path,name:"Fixture "+i,kind:"image",groups:[],size:1024,copies:1,hidden:false}));
    async function api(url,opts){
      const body=opts?.body?JSON.parse(opts.body):null;if(body)window.calls.push({url,body});
      if(url.endsWith("/materials/trash-plan")){
        const selected=body.paths;
        return {token:"f".repeat(64),eligible_items:selected.includes(a)?1:0,eligible_files:selected.includes(a)?1:0,eligible_bytes:selected.includes(a)?1024:0,protected_items:selected.filter(x=>x!==a).length,
          items:selected.map(path=>({path,name:"Fixture",copies:1,bytes:1024,refs:path===a?{}:{draft:1},shared:false,blocked:path!==a}))};
      }
      if(url.endsWith("/materials/trash")){
        items=items.filter(x=>x.path!==a);
        return {moved_items:1,moved_files:1,protected_items:1,failed_items:0,errors:[]};
      }
      return {items,groups:[]};
    }
  `+fs.readFileSync(path.join(__dirname,"..","ui","media_views.js"),"utf8")+"\n;"+fs.readFileSync(path.join(__dirname,"..","ui","materials.js"),"utf8"));
  $("#mediaBrowse").click();await tick();
  assert.ok($("#maTrash").disabled);
  $(`.maCard[data-id="${a}"]`).click();$(`.maCard[data-id="${b}"]`).click();
  assert.ok(!$("#maTrash").disabled);$("#maTrash").click();await tick();
  assert.ok($("#maTrashReview").open);assert.match($("#maTrashSummary").textContent,/1 protected/);
  assert.match($(".maTrashBlocked").textContent,/Keep.*Drafts 1/);
  assert.equal(w.calls.length,1);assert.equal(w.calls[0].url,"/api/materials/trash-plan");
  assert.deepEqual(Array.from(w.calls[0].body.protected.current),[b]);assert.deepEqual(Array.from(w.calls[0].body.protected.saved),[c]);
  assert.ok(!JSON.stringify(w.calls[0]).includes("Fixture private text"));
  $("#maTrashCancel").click();assert.equal(w.calls.length,1,"cancel cannot move a file");
  $("#maTrash").click();await tick();$("#maTrashConfirm").click();await tick();await tick();
  assert.equal(w.calls.at(-1).url,"/api/materials/trash");assert.ok(!$("#maTrashReview").open);assert.match($("#maStatus").textContent,/Moved 1 items/);
  assert.ok(!$(`.maCard[data-id="${a}"]`));assert.ok($(`.maCard[data-id="${b}"]`));
  $("#maTrash").click();await tick();assert.ok($("#maTrashConfirm").disabled,"all protected selection must not be movable");
  dom.window.close();console.log("PASS · explicit preview/cancel/confirm, protected drafts, mixed selection and retained references");
})().catch(e=>{console.error(e);process.exitCode=1});
