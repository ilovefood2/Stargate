"""Check the shared catalog and exercise the bundled UI in an offline JS runtime."""
import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

import webui


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels=set()

    def handle_data(self, text):
        if any("\u3400"<=c<="\u9fff" for c in text):
            self.labels.add(text.strip())

    def handle_starttag(self, tag, attrs):
        for key,text in attrs:
            if key in ("aria-label","title","placeholder","alt") and text:
                self.handle_data(text)


class LanguageTests(unittest.TestCase):
    def test_static_labels_and_menu(self):
        parser=Labels()
        parser.feed(webui.page("index.html").decode())
        words=json.loads((webui.UI/"en.json").read_text())
        self.assertEqual(parser.labels.difference(words,{"简体中文","界面语言 / Language"}),set())
        for label in ("关于 Stargate","视频另存为…","任务日志","图片生成","模型路径","素材库"):
            self.assertTrue(words[label])
        self.assertLess(webui.script().index(b"const studioLocale"),webui.script().index(b"function toast("))

    @unittest.skipUnless(shutil.which("node"),"node is needed for offline JS checks")
    def test_dynamic_labels_preserve_drafts_and_parameters(self):
        language=(webui.UI/"language.js").read_text()
        bundle=webui.script().decode()
        prefix=bundle[:bundle.index(language)+len(language)]
        check=r"""
const assert = require("node:assert/strict");
const Node={TEXT_NODE:3,ELEMENT_NODE:1};
let post, change, observe;
const window={studioPreferences:{language:"zh-Hans",version:"9.1"},
  webkit:{messageHandlers:{folders:{postMessage:value=>post=value}}},confirm:m=>m};
class MutationObserver {
  constructor(fn){observe=fn}
  observe(){}
  disconnect(){}
}
const element=(tag="div",blocked=false)=>({nodeType:1,childNodes:[],
  matches:selector=>selector.split(",").includes(tag), closest:()=>blocked,hasAttribute:()=>false});
const root=element();
const add=(text,parent=element())=>{
  const n={nodeType:3,parentElement:parent,data:text,isConnected:true};
  parent.childNodes.push(n);
  root.childNodes.push(parent);
  return n;
};
const selector={addEventListener:(name,cb)=>change=cb,setAttribute(){}};
const badge={};
const document={documentElement:root,body:root,getElementById:()=>selector,querySelector:()=>badge};
const prompt=element("textarea");
prompt.value="图片生成";
const user=add("图片生成",prompt), name=add("素材库",element("span",true));
const option=element("option");
option.value="auto";
const duration=add("自动 · 8 秒",option), label=add("图片生成"), progress=add("采样 12 / 40 步 · 30%");
const missing=add("文件不可用 · FL2VA、视频文本编码器。请检查模型路径或连接外置盘。");
"""
        checks=r"""
assert.equal(badge.textContent,"9.1 · Mac");
assert.equal(selector.value,"zh-Hans");
selector.value="en";
change();
assert.equal(post,"language:en");
assert.equal(label.data,"Images");
assert.equal(progress.data,"Sampling 12 / 40 steps · 30%");
assert.equal(duration.data,"Auto · 8 s");
assert.equal(option.value,"auto");
assert.equal(user.data,"图片生成");
assert.equal(prompt.value,"图片生成");
assert.equal(name.data,"素材库");
assert.match(missing.data,/FL2VA, Video Text Encoder/);
const added=add("运行用时 01:00 · 采样约剩 00:05");
observe([{type:"childList",addedNodes:[added]}]);
assert.equal(added.data,"Elapsed 01:00 · Sampling ETA 00:05");
progress.data="解码图片";
observe([{type:"characterData",target:progress}]);
assert.equal(progress.data,"Decoding image");
const trash="将这件作品移到废纸篓？\nfile.mp4";
assert.equal(studioLocale.confirm(trash),trash);
window.setInterfaceLanguage("zh-Hans");
assert.equal(progress.data,"解码图片");
assert.equal(label.data,"图片生成");
assert.equal(duration.data,"自动 · 8 秒");
assert.equal(added.data,"运行用时 01:00 · 采样约剩 00:05");
"""
        run=subprocess.run(["node"],input=check+prefix+"\n"+checks,capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)
