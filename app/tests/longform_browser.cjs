// Long mode is opt-in. Renderers and host settings remain offline.
const {JSDOM}=require("jsdom");
const fs=require("node:fs"), path=require("node:path"),assert=require("node:assert/strict");
const dom=new JSDOM(`<html lang="en"><body>
 <div class="param-grid"><select id="duration"><option selected>auto</option><option>15</option></select></div>
 <textarea id="prompt">A scene</textarea></body></html>`,{runScripts:"outside-only"});
const w=dom.window,$=id=>w.document.getElementById(id);
Object.assign(w,{$,state:{mode:"ref2v"},scheduleTiming(){}});
w.eval(fs.readFileSync(path.join(__dirname,"..","ui","longform.js"),"utf8")+";window.lv=longVideo");
const p={mode:"ref2v",seconds:8,prompt:"Walk"};
w.lv.apply(p);
assert.equal(p.seconds,8);
$("lvOn").click();
assert.ok($("duration").disabled);
assert.match($("lvCount").textContent,/720 f/);
$("lvFollow").click();
w.lv.apply(p);
assert.equal(p.seconds,30);
assert.equal(p.longform.follow,true);
assert.throws(()=>w.lv.apply({...p,prompt:"Walk || Stop"}));
$("lvOn").click();
assert.equal($("duration").value,"auto");
w.lv.restore(p);
assert.equal($("lvSecs").value,"30");
assert.equal($("lvFollow").checked,true);
w.state.mode="flf2v";
const f={mode:"flf2v",prompt:"Arrive"};
w.lv.apply(f);
assert.equal(f.length%17,5);
assert.equal(f.longform.follow,false);
w.lv.restore({});
assert.equal($("duration").disabled,false);
assert.equal($("lvBody").hidden,true);
dom.window.close();
console.log("Long-form DOM passed");
