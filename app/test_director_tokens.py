"""Compile only the native tokenizer. No engine initialization, media, GPU or model weights."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"), "needs Foundation")
class TokenizerTest(unittest.TestCase):
    def test_h3_video_specials_are_scoped_and_verified(self):
        repo=Path(__file__).resolve().parents[1]
        io=repo/"engine/src/io"
        base=repo.parent/"models/FL2VA/tokenizer/tokenizer.json"
        tags=["<d>","</d>","<|cutoff|>","<|lyrics_start|>","<|lyrics_end|>",
              "<|caption_start|>","<|caption_end|>"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            main=tmp/"probe.c"
            main.write_text(r'''
#include "h3_tokenizer.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
int main(int argc,char** argv) {
    char err[512]={0};
    h3_tokenizer *t = argv[2][0]=='b' ? h3_tokenizer_load(argv[1],err,sizeof err)
        : h3_tokenizer_load_video(argv[1],err,sizeof err);
    if (argv[2][0]=='x') {assert(!t);return 0;}
    assert(t);
    const char *input="<d>[Chinese] 原来是你。</d>";
    uint32_t *ids=NULL; size_t n=0;
    assert(h3_tokenizer_encode(t,input,0,&ids,&n,err,sizeof err));
    assert(n>=3);
    if (argv[2][0]=='b') assert(ids[0]!=151669 && ids[n-1]!=151670);
    else assert(ids[0]==151669 && ids[n-1]==151670);
    char *decoded=h3_tokenizer_decode(t,ids,n,err,sizeof err);
    assert(decoded && !strcmp(decoded,input));
    free(decoded);h3_tokenizer_ids_free(ids);h3_tokenizer_free(t);
    return 0;
}
''')
            binary=tmp/"probe"
            subprocess.run(["clang","-fobjc-arc","-I",io,main,io/"h3_tokenizer.m","-framework",
                            "Foundation","-licucore","-o",binary],check=True)
            if not base.is_file():self.skipTest("Requires the local Qwen tokenizer.json")
            tok=tmp/"tokenizer.json"
            # Test the common base-only package, a complete package, and
            # an inconsistent sidecar. Never edit project files.
            data=json.loads(base.read_text())
            data["added_tokens"]=[t for t in data["added_tokens"] if t["id"]<151669]
            tok.write_text(json.dumps(data,ensure_ascii=False))
            def run(mode):subprocess.run([binary,tok,mode],check=True,cwd=tmp)
            run("base")
            run("video")
            config=tmp/"tokenizer_config.json"
            config.write_text(json.dumps({"additional_special_tokens":tags}))
            run("video")
            config.write_text(json.dumps({"extra_special_tokens":tags[::-1]}))
            run("x")
