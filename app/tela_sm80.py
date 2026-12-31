"""Opt-in Ampere and Hopper source builds for Colab, Modal, RunPod and SSH. Use only v0.6.3 source verified by tela_worker.obtain."""
import hashlib
import json
import tempfile
import time
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
import tarfile

SOURCE="https://codeload.github.com/sfumato-ai/tela/tar.gz/refs/tags/v0.6.3"
PIN=dict(size=18993292,sha256="c0fea8cdd210babcd0b674833f61989ddb9f0293532dee6cb5578febffab3239")
TESTS=("test_gpu_pick","test_cli_pull","test_kernels_linear_int8","test_kernels_flash",
       "test_kernels_gqa_flash","test_kernels_int8_rope","test_kernels_spectral")


def preflight():
    if (platform.system(),platform.machine())!=("Linux","x86_64") or not hasattr(tarfile,"data_filter"):
        raise RuntimeError("Linux x86_64 and Python tar data filter required")
    def version(program,pattern):
        output=sp.check_output([program,"--version"],text=True,timeout=15)
        return tuple(map(int,re.search(pattern,output).groups()))
    cmake=shutil.which("cmake")
    nvcc=shutil.which("nvcc") or "/usr/local/cuda/bin/nvcc"
    if not cmake or version(cmake,r"cmake version (\d+)\.(\d+)")<(3,28):
        raise RuntimeError("CMake 3.28+ required")
    cuda=version(nvcc,r"release (\d+)\.(\d+)")
    if cuda<(12,8) or not (shutil.which("ninja") or shutil.which("make")):
        raise RuntimeError("CUDA 12.8+ and ninja or make required")
    if shutil.disk_usage(".").free < 10<<30:
        raise RuntimeError("Need 10 GiB of build space")
    for suffix in ("-13","-14",""):
        cxx,cc=shutil.which("g++"+suffix),shutil.which("gcc"+suffix)
        if not (cc and cxx):continue
        majors=[sp.check_output([p,"-dumpversion"],text=True,timeout=15).split(".")[0].strip() for p in (cc,cxx)]
        if majors[0]==majors[1] and majors[0] in ("13","14"):
            return cmake,nvcc,cc,cxx,cuda
    raise RuntimeError("GCC/G++ 13 or 14 required")


ARCH={"A100":80,"H100":90,"H200":90}


def patch_source(native,gpu="A100"):
    # The default Ampere INT8 path already has SM80 implementations. Keep
    # upstream's untested classification until hardware validation is available.
    def replace(file,old,new):
        path=native/file
        text=path.read_text()
        if text.count(old)!=1:raise RuntimeError("Unexpected tela source "+file)
        path.write_text(text.replace(old,new))
    if ARCH[gpu]==90:
        # W4A4 is rejected by the host picker on Hopper. Its shared library
        # still compiles both S4 intrinsics. Never assemble these on SM90.
        file="src/kernels/linear/int4_common.cuh"
        s4='#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ >= 800\n  asm volatile(\n      "mma.sync.aligned.m16n8k64.row.col.satfinite.s32.s4.s4.s32 "'
        path=native/file
        text=path.read_text()
        if text.count(s4)!=2:raise RuntimeError("Unexpected S4 primitives")
        path.write_text(text.replace(s4,'#if defined(__CUDA_ARCH__) && __CUDA_ARCH__ >= 900\n  __trap();\n#elif '+s4[4:]))
        # Upstream already picks FP8 attention and W4A8 on Hopper. Preserve
        # the untested support status and do not apply the Ampere overrides.
        rows="const std::vector<Row> rows = {"
        replace("tests/cpu/gpu/gpu_pick.cpp",rows,rows+"".join(
            '\n        {"%s", facts(90, 132, 50, %d), gpu::Support::untested, '
            '"int8.base.mma_fp8.mma_fp8", "int4.w4a8.mma_fp8.mma_fp8"},'%spec
            for spec in (("H100",80),("H200",141))))
        replace("apps/tela/main.cpp","#include <cstdio>","#include <cstdio>\n#include <iostream>\n#include <filesystem>")
        entry='    if (cmd == "render") return tela::cli::render::run(rest);'
        replace("apps/tela/main.cpp",entry,entry+LOOP)
        engine="  const Engine engine(engine_options, open_hud ? PreviewHud::callback : nullptr, open_hud.get());"
        replace("apps/tela/render.cpp",engine,REUSE)
        replace("apps/tela/render.cpp",'    engine_options.push_back("one-shot=on");',
                '    engine_options.push_back(os::env_var("SG_TELA_LOOP")=="1" ? "one-shot=off" : "one-shot=on");')
        return
    replace("src/gpu/profile_host.cpp","const bool unsupported = facts.cc == 80 || facts.cc < 75;",
            "const bool unsupported = facts.cc < 75;")
    replace("apps/tela/pull.cpp",'if (cc == 86) return "ampere";','if (cc == 80 || cc == 86) return "ampere";')
    pick="tests/cpu/gpu/gpu_pick.cpp"
    replace(pick,"facts(80, 108, 40, 40), {}).support == gpu::Support::unsupported",
            "facts(80, 108, 40, 40), {}).support == gpu::Support::untested")
    replace(pick,"sm_80 and < sm_75 report Support::unsupported","sm_80 untested and < sm_75 unsupported")
    rows="const std::vector<Row> rows = {"
    replace(pick,rows,rows+'\n        {"a100", facts(80, 108, 40, 80), gpu::Support::untested, '
            '"int8.base.mma_int8.mma_int8", "int4.w4a8.mma_int8.mma_int8"},')
    replace("tests/cpu/cli/cli_pull.cpp",'cli::pull::arch_name(80).empty(), "unsupported sm_80 keeps the default"',
            'cli::pull::arch_name(80) == "ampere", "sm_80 uses Ampere"')


# The private SSH helper speaks one JSON request at a time over inherited
# pipes. tela itself has no network listener. No HUD callback outlives a job.
LOOP=r"""
    if (cmd == "sg-loop") {
      using namespace std::filesystem;
      const auto home = current_path();
      tela::os::set_env("SG_TELA_LOOP", "1");
      std::string line;
      while (std::getline(std::cin, line)) {
        const auto req = nlohmann::json::parse(line);
        const auto args_ = req.at("args").get<std::vector<std::string>>();
        const auto work = req.at("work").get<std::string>();
        current_path(work);
        for (const char* key : {"HOME","TMPDIR"})
          tela::os::set_env(key, work.c_str());
        for (const char* key : {"TELA_CACHE","XDG_CACHE_HOME"})
          tela::os::set_env(key, (work+"/runtime-cache").c_str());
        tela::os::set_env("PATH", req.at("path").get<std::string>().c_str());
        if (tela::cli::render::run(args_) != 0) return 1;
        current_path(home);
        std::fflush(nullptr);
        std::cout << "\nSG_RENDER_COMPLETE\n" << std::flush;
      }
      return 0;
    }
"""
REUSE=r"""
  const bool keep = os::env_var("SG_TELA_LOOP") == "1" && !open_hud;
  static std::unique_ptr<Engine> warm_engine;
  std::unique_ptr<Engine> single;
  auto& slot = keep ? warm_engine : single;
  if (!slot) {
    slot = std::make_unique<Engine>(engine_options, open_hud ? PreviewHud::callback : nullptr, open_hud.get());
  } else {
    engine_options.insert(engine_options.begin(), "reset=on");
    slot->set(engine_options);
  }
  const Engine& engine = *slot;
"""


# Compile against the exact same pinned MMA primitive as the inference kernels.
# A full warp fills a 16x8 output tile. All 128 dot products must equal 32.
PROBE=r'''
#include <cuda_runtime.h>
#include <cstdio>
#include <cstring>
#include "kernels/common/mma.cuh"
#if SG_SM == 90
#include "kernels/attn/common/ptx.cuh"
#endif

__global__ void sg_check_mma(int *result) {
    const uint32_t ones=0x01010101u;
    const uint32_t a[4]={ones,ones,ones,ones};
    int32_t d[4]={};
    tela::kernels::mma_m16n8k32_s8(d,a,ones,ones);
    for (int i=0;i<4;i++) result[threadIdx.x*4+i]=d[i];
#if SG_SM == 90
    // E4M3 ones, packed FP16 output lanes each equal to 32.
    const uint32_t one=0x38383838u;
    const uint32_t x[4]={one,one,one,one};
    uint32_t y[2]={};
    tela::attn::ptx::mma_e4m3_f16(y,x,one,one);
    if(y[0]!=0x50005000u || y[1]!=0x50005000u) result[threadIdx.x*4]=-1;
#endif
}
int main() {
    cudaDeviceProp gpu{};
    if(cudaGetDeviceProperties(&gpu,0)!=cudaSuccess || gpu.major!=SG_SM/10 ||
       gpu.minor!=0 || !std::strstr(gpu.name,SG_GPU)) return 2;
    int *output=nullptr, host[128]={};
    if (cudaMalloc(&output,sizeof(host))!=cudaSuccess) return 3;
    sg_check_mma<<<1,32>>>(output);
    if (cudaGetLastError()!=cudaSuccess ||
        cudaMemcpy(host,output,sizeof(host),cudaMemcpyDeviceToHost)!=cudaSuccess) return 4;
    cudaFree(output);
    for(int i:host) if(i!=32) return 5;
    std::printf("MMA OK on %s\n",gpu.name);
    return 0;
}
'''


def check_mma(native,root,nvcc,cxx,gpu):
    source=root/"mma.cu"
    exe=root/"mma-check"
    source.write_text(PROBE)
    sm=str(ARCH[gpu])
    sp.run([nvcc,"-arch=sm_"+sm,"-DSG_SM="+sm,'-DSG_GPU="'+gpu+'"',"-std=c++20","-O2","-ccbin",cxx,"-I",native/"src",
            "-I",native/"include",source,"-o",exe],check=True,timeout=120)
    sp.run([exe],check=True,timeout=45)


def verify_device(report,expected="A100"):
    sm=ARCH[expected]
    gpu=report["gpu"]
    if not (report["build"]["cuda_architectures"]==str(sm) and gpu["cc"]==sm and gpu["ok"] is True
            and expected in gpu["name"].upper() and gpu["kernel_image_ok"] is True and gpu["support"]=="untested"):
        raise RuntimeError(f"tela SM{sm} device self-test failed")


def activate(prefix):
    for key,sub in (("LD_LIBRARY_PATH","lib"),("PATH","bin")):
        os.environ[key]=(str(prefix/sub)+":"+os.environ.get(key,"")).rstrip(":")


def doctor(prefix,gpu):
    # Missing model weights can make doctor exit nonzero before downloading them.
    result=sp.run([prefix/"bin"/"tela","doctor","--json"],text=True,stdout=sp.PIPE,timeout=90)
    verify_device(json.loads(result.stdout),gpu)


def cache_slot(gpu,driver,tools):
    # Only provided by the SSH runner, which holds the node's exclusive render
    # lock. Never use a model directory or a mounted Drive for executable code.
    base=os.environ.get("SG_TELA_BUILD_ROOT")
    if not base or ARCH[gpu]!=90:return None
    root=Path(base)
    if not root.is_absolute() or root.is_symlink() or root.stat().st_uid!=os.getuid() or root.stat().st_mode&0o077:
        raise RuntimeError("Invalid native build cache")
    key=hashlib.sha256(Path(__file__).read_bytes())
    key.update(json.dumps([PIN,gpu,ARCH[gpu],driver,platform.libc_ver()]).encode())
    for path in tools:
        key.update(os.fsencode(os.path.realpath(path)))
        key.update(sp.check_output([path,"--version"],timeout=15))
    return root/key.hexdigest()


def manifest(prefix):
    hashes={}
    for path in sorted(prefix.rglob("*")):
        if path.is_symlink():raise ValueError("Unexpected symlink")
        if path.is_dir():continue
        if not path.is_file():raise ValueError("Unexpected build artifact")
        digest=hashlib.sha256()
        with path.open("rb") as src:
            for chunk in iter(lambda:src.read(1<<20),b""):digest.update(chunk)
        hashes[path.relative_to(prefix).as_posix()]=digest.hexdigest()
    if not {"bin/tela","bin/mma-check"}<=hashes.keys():raise ValueError("Incomplete build")
    return hashes


def verified(slot):
    try:
        return (slot.is_dir() and not slot.is_symlink() and not (slot/"install").is_symlink()
                and not (slot/"manifest.json").is_symlink()
                and manifest(slot/"install")==json.loads((slot/"manifest.json").read_text()))
    except (OSError,ValueError):return False


def publish(prefix,slot):
    with tempfile.TemporaryDirectory(dir=slot.parent) as temp:
        staging=Path(temp)/"entry"
        shutil.copytree(prefix,staging/"install")
        (staging/"manifest.json").write_text(json.dumps(manifest(staging/"install")))
        if slot.is_symlink() or slot.exists():
            # Only replace this exact build id under the private, locked cache.
            slot.rename(Path(temp)/"invalid")
        staging.rename(slot)


def build(cache,obtain,stage,gpu="A100",driver=""):
    start=time.monotonic()
    sm=ARCH[gpu]
    label=f"tela {gpu} SM{sm} "
    cmake,nvcc,cc,cxx,cuda=preflight()
    slot=cache_slot(gpu,driver,(cmake,nvcc,cc,cxx))
    if slot and verified(slot):
        prefix=slot/"install"
        stage(label+"cache hit - MMA and doctor")
        activate(prefix)
        sp.run([prefix/"bin"/"mma-check"],check=True,timeout=45)
        doctor(prefix,gpu)
        stage(label+"cache ready %ds"%(time.monotonic()-start))
        return prefix/"bin"/"tela"
    stage(label+"verify source v0.6.3")
    archive=obtain(cache/"sources"/"tela-0.6.3.tar.gz",PIN,SOURCE)
    root=Path(f"sm{sm}").resolve()
    root.mkdir(mode=0o700)
    with tarfile.open(archive,"r:gz") as src:
        src.extractall(root,filter="data")
    native=root/"tela-0.6.3"/"native"
    patch_source(native,gpu)
    stage(label+("INT8 FP8" if sm==90 else "INT8")+" Tensor Core self-test")
    check_mma(native,root,nvcc,cxx,gpu)
    out,prefix=root/"build",root/"install"
    stage(label+"configure CUDA %d.%d"%cuda)
    sp.run([cmake,"-S",native,"-B",out,"-G","Ninja" if shutil.which("ninja") else "Unix Makefiles",
            "-DCMAKE_BUILD_TYPE=Release","-DCMAKE_CUDA_ARCHITECTURES="+str(sm),"-DTELA_TESTS=ON",
            "-DTELA_ROOFLINE_BENCH=OFF","-DCMAKE_CUDA_COMPILER="+nvcc,"-DCMAKE_CUDA_HOST_COMPILER="+cxx,
            "-DCMAKE_CXX_COMPILER="+cxx,"-DCMAKE_C_COMPILER="+cc],check=True)
    tests=TESTS+("test_kernels_linear_w4a8",) if sm==90 else TESTS
    stage(label+"build")
    sp.run([cmake,"--build",out,"--parallel",str(min(os.cpu_count() or 2,4)),"--target",
            "tela-cli","tela","tela_w4a4",*tests],check=True)
    sp.run([cmake,"--install",out,"--prefix",prefix],check=True)
    activate(prefix)
    for test in tests:
        stage(label+test)
        sp.run([out/test,*(["--fast"] if test in ("test_kernels_linear_int8","test_kernels_flash","test_kernels_linear_w4a8") else [])],check=True,cwd=out)
    doctor(prefix,gpu)
    if slot:
        shutil.copy2(root/"mma-check",prefix/"bin"/"mma-check")
        try:
            publish(prefix,slot)
            # Use stable paths for a retained engine on the first job too.
            activate(slot/"install")
            prefix=slot/"install"
        except (OSError,ValueError):stage(label+"cache write skipped")
    stage(label+"checks passed %ds"%(time.monotonic()-start))
    return prefix/"bin"/"tela"
